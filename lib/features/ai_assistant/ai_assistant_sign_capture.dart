import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';

import '../../core/services/ai_backend_interfaces.dart';
import '../../core/services/webrtc_frame_capture.dart';

/// AI Assistant-scoped sign-language camera & WebSocket streaming adapter.
///
/// Reuses existing working components (`FastApiAiGateway` and
/// `captureFrameFromWebRtcTrack`) WITHOUT modifying any shared file, keeping
/// camera lifecycle and WS session completely isolated to the AI Assistant's
/// own `sessionId`.
class AiAssistantSignCapture {
  AiAssistantSignCapture({
    required this.httpBaseUrl,
    required this.wsBaseUrl,
    required this.sessionId,
    required this.authJwt,
    this.onStatusChanged,
  }) : _gateway = FastApiAiGateway(
          httpBaseUrl: httpBaseUrl,
          wsBaseUrl: wsBaseUrl,
        );

  final String httpBaseUrl;
  final String wsBaseUrl;
  final String sessionId;
  final String authJwt;
  final void Function(String status, int framesSent)? onStatusChanged;

  final FastApiAiGateway _gateway;
  final RTCVideoRenderer renderer = RTCVideoRenderer();

  MediaStream? _localStream;
  Timer? _frameTimer;
  bool _rendererInitialized = false;
  bool _active = false;
  bool _disposed = false;
  bool _frameInFlight = false;
  int _frameIndex = 0;
  int _framesSent = 0;
  int _streamStartMs = 0;
  int _lastRelativeTsMs = -1;
  DateTime? _lastFrameSentAt;
  String _status = 'Camera off';

  bool get isActive => _active;
  bool get hasVideo => _localStream != null && _rendererInitialized;
  int get framesSent => _framesSent;
  String get status => _status;

  void _emitStatus(String next) {
    _status = next;
    onStatusChanged?.call(next, _framesSent);
  }

  Future<bool> start() async {
    if (_disposed || _active) return _active;
    if (!_gateway.isConfigured) {
      _emitStatus('Backend URL not configured');
      return false;
    }

    _emitStatus('Starting camera...');
    try {
      if (!_rendererInitialized) {
        await renderer.initialize();
        _rendererInitialized = true;
      }

      final stream = await navigator.mediaDevices.getUserMedia({
        'video': {
          'facingMode': 'user',
          'width': {'ideal': 640},
          'height': {'ideal': 480},
        },
        'audio': false,
      });
      if (_disposed) {
        for (final t in stream.getTracks()) {
          t.stop();
        }
        await stream.dispose();
        return false;
      }

      _localStream = stream;
      renderer.srcObject = stream;
      _active = true;
      _frameIndex = 0;
      _framesSent = 0;
      _frameInFlight = false;
      _streamStartMs = DateTime.now().millisecondsSinceEpoch;
      _lastRelativeTsMs = -1;
      _lastFrameSentAt = null;

      _emitStatus('Connecting sign recognition...');
      unawaited(
        _gateway
            .connect(
              callSessionId: sessionId,
              dialect: 'isl',
              authJwt: authJwt,
              role: 'patient',
            )
            .then((_) {
          if (_active && !_disposed) {
            _emitStatus('Live sign recognition active');
          }
        }).catchError((Object err) {
          debugPrint('[AI-SignDS] WS connect failed (session=$sessionId): $err');
          if (_active && !_disposed) {
            _emitStatus('Recognition WS unavailable (manual selector active)');
          }
        }),
      );

      _frameTimer?.cancel();
      _frameTimer = Timer.periodic(const Duration(milliseconds: 220), (_) {
        if (!_active || _disposed || _frameInFlight || !_gateway.isConnected) {
          return;
        }
        final tracks = _localStream?.getVideoTracks();
        if (tracks == null || tracks.isEmpty) return;

        _frameInFlight = true;
        unawaited(() async {
          try {
            final bytes = await captureFrameFromWebRtcTrack(tracks.first);
            if (!_active ||
                _disposed ||
                bytes == null ||
                bytes.isEmpty ||
                !_gateway.isConnected) {
              return;
            }
            final now = DateTime.now();
            double? capFps;
            final prev = _lastFrameSentAt;
            if (prev != null) {
              final dtMs = now.difference(prev).inMilliseconds;
              if (dtMs > 0) {
                capFps = double.parse((1000.0 / dtMs).toStringAsFixed(2));
              }
            }
            _lastFrameSentAt = now;

            // Relative monotonic ms matches the working demo and prevents
            // 32-bit C `long` OverflowError on Windows Python MediaPipe.
            var relTs = now.millisecondsSinceEpoch - _streamStartMs;
            if (relTs <= _lastRelativeTsMs) {
              relTs = _lastRelativeTsMs + 1;
            }
            _lastRelativeTsMs = relTs;

            final ok = await _gateway.sendVideoFrameB64(
              imageB64: base64Encode(bytes),
              timestampMs: relTs,
              frameIndex: _frameIndex++,
              captureFps: capFps,
              mirroredPreview: true,
            );
            if (ok) {
              _framesSent++;
              if (_framesSent == 1 || _framesSent % 10 == 0) {
                _emitStatus('Live sign recognition active');
              }
            }
          } catch (e) {
            debugPrint('[AI-SignDS] frame error: $e');
          } finally {
            _frameInFlight = false;
          }
        }());
      });

      return true;
    } catch (e) {
      debugPrint('[AI-SignDS] camera start failed: $e');
      _emitStatus('Camera permission denied or unavailable');
      return false;
    }
  }

  Future<void> stop() async {
    _active = false;
    _frameTimer?.cancel();
    _frameTimer = null;
    _frameInFlight = false;
    await _gateway.disconnect();

    final stream = _localStream;
    _localStream = null;
    if (_rendererInitialized) {
      renderer.srcObject = null;
    }
    if (stream != null) {
      for (final t in stream.getTracks()) {
        try {
          t.stop();
        } catch (_) {}
      }
      try {
        await stream.dispose();
      } catch (_) {}
    }
    if (!_disposed) {
      _emitStatus('Camera off');
    }
  }

  Future<void> dispose() async {
    _disposed = true;
    await stop();
    if (_rendererInitialized) {
      try {
        await renderer.dispose();
      } catch (_) {}
      _rendererInitialized = false;
    }
  }
}
