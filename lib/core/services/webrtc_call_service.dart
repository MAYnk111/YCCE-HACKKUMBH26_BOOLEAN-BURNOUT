import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import '../config/app_env.dart';
import '../../shared/models/backend_models.dart';

enum WebRtcConnectionPhase {
  initializingPermissions,
  awaitingPeer,
  negotiating,
  connected,
  reconnecting,
  ended,
  error,
}

class WebRtcCallState {
  const WebRtcCallState({
    this.phase = WebRtcConnectionPhase.initializingPermissions,
    this.micEnabled = true,
    this.cameraEnabled = true,
    this.isFrontCamera = true,
    this.remoteVideoReady = false,
    this.localVideoReady = false,
    this.statusLabel = 'Requesting camera & mic permissions...',
    this.errorMessage,
  });

  final WebRtcConnectionPhase phase;
  final bool micEnabled;
  final bool cameraEnabled;
  final bool isFrontCamera;
  final bool remoteVideoReady;
  final bool localVideoReady;
  final String statusLabel;
  final String? errorMessage;

  WebRtcCallState copyWith({
    WebRtcConnectionPhase? phase,
    bool? micEnabled,
    bool? cameraEnabled,
    bool? isFrontCamera,
    bool? remoteVideoReady,
    bool? localVideoReady,
    String? statusLabel,
    String? errorMessage,
  }) {
    return WebRtcCallState(
      phase: phase ?? this.phase,
      micEnabled: micEnabled ?? this.micEnabled,
      cameraEnabled: cameraEnabled ?? this.cameraEnabled,
      isFrontCamera: isFrontCamera ?? this.isFrontCamera,
      remoteVideoReady: remoteVideoReady ?? this.remoteVideoReady,
      localVideoReady: localVideoReady ?? this.localVideoReady,
      statusLabel: statusLabel ?? this.statusLabel,
      errorMessage: errorMessage ?? this.errorMessage,
    );
  }
}

/// Real bidirectional WebRTC video/audio engine using `flutter_webrtc` and
/// authenticated Supabase Realtime channels for SDP & buffered ICE signaling.
class WebRtcCallController extends ChangeNotifier {
  WebRtcCallController({
    required SupabaseClient supabase,
    required this.session,
    required this.currentUserId,
  }) : _supabase = supabase;

  final SupabaseClient _supabase;
  final CallSessionModel session;
  final String currentUserId;

  final RTCVideoRenderer localRenderer = RTCVideoRenderer();
  final RTCVideoRenderer remoteRenderer = RTCVideoRenderer();

  RTCPeerConnection? _peerConnection;
  MediaStream? _localStream;
  MediaStream? _remoteFallbackStream;
  RealtimeChannel? _signalingChannel;
  RealtimeChannel? _sessionDbChannel;

  final List<RTCIceCandidate> _pendingIceCandidates = [];
  Future<void> _signalQueue = Future.value();
  Timer? _iceRestartTimer;
  RTCSessionDescription? _lastLocalOffer;
  bool _hasRemoteDescription = false;
  bool _offerSent = false;
  bool _started = false;
  bool _disposed = false;

  WebRtcCallState _state = const WebRtcCallState();
  WebRtcCallState get state => _state;

  bool get isInitiator => session.initiatorId == currentUserId;

  void _updateState(WebRtcCallState next) {
    if (_disposed) return;
    _state = next;
    notifyListeners();
  }

  Future<void> _enqueueSignal(Future<void> Function() task) {
    _signalQueue = _signalQueue.then((_) async {
      if (_disposed) return;
      try {
        await task();
      } catch (e) {
        debugPrint('[CedalionWebRTC] signaling step error: $e');
      }
    });
    return _signalQueue;
  }

  Future<void> start() async {
    if (_started || _disposed) return;
    _started = true;
    try {
      await localRenderer.initialize();
      await remoteRenderer.initialize();
      if (_disposed) return;

      // 1. Android & iOS camera/microphone permissions
      if (!kIsWeb) {
        final statuses = await [
          Permission.camera,
          Permission.microphone,
        ].request();
        if (_disposed) return;
        final camOk = statuses[Permission.camera]?.isGranted ?? false;
        final micOk = statuses[Permission.microphone]?.isGranted ?? false;
        if (!camOk || !micOk) {
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.error,
              statusLabel: 'Camera & Microphone permissions required',
              errorMessage:
                  'Please grant Camera and Microphone access in device settings to join live video consultations.',
            ),
          );
          return;
        }
      }

      // 2. Capture genuine local camera + mic MediaStream (with Web webcam fallback)
      MediaStream captured;
      try {
        captured = await navigator.mediaDevices.getUserMedia({
          'audio': {
            'echoCancellation': true,
            'noiseSuppression': true,
            'autoGainControl': true,
          },
          'video': {
            'facingMode': 'user',
            'width': {'ideal': 960},
            'height': {'ideal': 720},
            'frameRate': {'ideal': 24},
          },
        });
      } catch (_) {
        captured = await navigator.mediaDevices.getUserMedia({
          'audio': true,
          'video': true,
        });
      }

      if (_disposed) {
        for (final track in captured.getTracks()) {
          await track.stop();
        }
        await captured.dispose();
        return;
      }

      _localStream = captured;
      localRenderer.srcObject = _localStream;

      if (!kIsWeb) {
        try {
          await Helper.setSpeakerphoneOn(true);
        } catch (_) {}
      }

      _updateState(
        _state.copyWith(
          localVideoReady: true,
          phase: WebRtcConnectionPhase.awaitingPeer,
          statusLabel: isInitiator
              ? 'Waiting for participant to join...'
              : 'Connecting to consultation room...',
        ),
      );

      // 3. Build RTCPeerConnection with Google STUN + optional TURN
      await _createPeerConnection();
      if (_disposed) return;

      // 4. Join authenticated Supabase Realtime signaling channel
      _subscribeSignaling();
      _subscribeCallSessionRow();
    } catch (e) {
      debugPrint('[CedalionWebRTC] start() error: $e');
      _updateState(
        _state.copyWith(
          phase: WebRtcConnectionPhase.error,
          statusLabel: 'Media setup failed',
          errorMessage: 'Could not initialize WebRTC media: $e',
        ),
      );
    }
  }

  Map<String, dynamic> _iceConfig() {
    final servers = <Map<String, dynamic>>[
      {'urls': 'stun:stun.l.google.com:19302'},
      {'urls': 'stun:stun1.l.google.com:19302'},
    ];
    final env = AppEnv.instance;
    if (env.hasTurnConfigured) {
      servers.add({
        'urls': env.turnServerUrl,
        if (env.turnUsername.isNotEmpty) 'username': env.turnUsername,
        if (env.turnCredential.isNotEmpty) 'credential': env.turnCredential,
      });
    }
    return {
      'iceServers': servers,
      'sdpSemantics': 'unified-plan',
      'iceTransportPolicy': 'all',
      'bundlePolicy': 'max-bundle',
      'rtcpMuxPolicy': 'require',
    };
  }

  Future<void> _createPeerConnection() async {
    final pc = await createPeerConnection(_iceConfig());
    if (_disposed) {
      await pc.close();
      await pc.dispose();
      return;
    }
    _peerConnection = pc;

    final stream = _localStream;
    if (stream != null) {
      for (final track in stream.getTracks()) {
        await pc.addTrack(track, stream);
      }
    }

    pc.onTrack = (RTCTrackEvent event) async {
      if (_disposed) return;
      debugPrint('[CedalionWebRTC] onTrack kind=${event.track.kind}');
      if (event.streams.isNotEmpty) {
        final stream = event.streams.first;
        if (remoteRenderer.srcObject?.id != stream.id) {
          remoteRenderer.srcObject = stream;
        }
      } else {
        _remoteFallbackStream ??= await createLocalMediaStream('remote_media');
        await _remoteFallbackStream!.addTrack(event.track);
        if (remoteRenderer.srcObject?.id != _remoteFallbackStream!.id) {
          remoteRenderer.srcObject = _remoteFallbackStream;
        }
      }
      if (_disposed) return;
      final hasVideo = event.track.kind == 'video' ||
          (remoteRenderer.srcObject?.getVideoTracks().isNotEmpty ?? false);
      _updateState(
        _state.copyWith(
          remoteVideoReady: hasVideo || _state.remoteVideoReady,
          phase: WebRtcConnectionPhase.connected,
          statusLabel: 'Live Encrypted Media Connected',
        ),
      );
    };

    pc.onIceCandidate = (RTCIceCandidate candidate) {
      if (_disposed) return;
      if (candidate.candidate == null || candidate.candidate!.isEmpty) return;
      _sendSignal('ice', {
        'candidate': candidate.candidate,
        'sdpMid': candidate.sdpMid,
        'sdpMLineIndex': candidate.sdpMLineIndex,
      });
    };

    pc.onConnectionState = (RTCPeerConnectionState connState) {
      if (_disposed) return;
      debugPrint('[CedalionWebRTC] connectionState=$connState');
      switch (connState) {
        case RTCPeerConnectionState.RTCPeerConnectionStateConnected:
          _iceRestartTimer?.cancel();
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.connected,
              statusLabel: 'Connected',
            ),
          );
          _markSessionActive();
        case RTCPeerConnectionState.RTCPeerConnectionStateDisconnected:
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.reconnecting,
              statusLabel: 'Connection interrupted — attempting recovery...',
            ),
          );
          _scheduleIceRestart();
        case RTCPeerConnectionState.RTCPeerConnectionStateFailed:
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.reconnecting,
              statusLabel: 'Reconnecting media path...',
            ),
          );
          _scheduleIceRestart(immediate: true);
        case RTCPeerConnectionState.RTCPeerConnectionStateClosed:
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.ended,
              statusLabel: 'Call ended',
            ),
          );
        default:
          break;
      }
    };
  }

  void _subscribeSignaling() {
    _signalingChannel = _supabase.channel(
      session.channelName,
      opts: const RealtimeChannelConfig(self: false),
    );

    _signalingChannel!
        .onBroadcast(
          event: 'webrtc_signal',
          callback: (payload) => _enqueueSignal(
            () => _handleIncomingSignal(payload),
          ),
        )
        .subscribe((status, [error]) {
      if (_disposed) return;
      debugPrint('[CedalionWebRTC] channel=${session.channelName} status=$status');
      if (status == RealtimeSubscribeStatus.subscribed) {
        // Announce presence so caller sends or resends SDP offer cleanly
        _sendSignal('peer_ready', {'user_id': currentUserId});
        if (isInitiator && !_offerSent) {
          _enqueueSignal(() => _createAndSendOffer());
        }
      }
    });
  }

  void _subscribeCallSessionRow() {
    _sessionDbChannel = _supabase
        .channel('call_session_db_${session.id}')
        .onPostgresChanges(
          event: PostgresChangeEvent.update,
          schema: 'public',
          table: 'call_sessions',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'id',
            value: session.id,
          ),
          callback: (payload) {
            if (_disposed) return;
            final newStatus = payload.newRecord['status'] as String?;
            if (newStatus == 'ended' || newStatus == 'declined') {
              _updateState(
                _state.copyWith(
                  phase: WebRtcConnectionPhase.ended,
                  statusLabel: newStatus == 'declined'
                      ? 'Call declined'
                      : 'Call ended by participant',
                ),
              );
            }
          },
        )
        .subscribe();
  }

  Future<void> _sendSignal(String type, Map<String, dynamic> data) async {
    final ch = _signalingChannel;
    if (ch == null || _disposed) return;
    await ch.sendBroadcastMessage(
      event: 'webrtc_signal',
      payload: {
        'type': type,
        'sender_id': currentUserId,
        'call_session_id': session.id,
        'data': data,
      },
    );
  }

  Future<void> _handleIncomingSignal(Map<String, dynamic> payload) async {
    if (_disposed) return;
    if (payload['sender_id'] == currentUserId) return;
    if (payload['call_session_id'] != session.id) return;

    final type = payload['type'] as String?;
    final data = (payload['data'] as Map?)?.cast<String, dynamic>() ?? {};
    debugPrint('[CedalionWebRTC] recv signal=$type');

    switch (type) {
      case 'peer_ready':
        if (isInitiator) {
          // Resend existing local offer if callee missed initial broadcast,
          // without triggering an unnecessary ICE restart during setup.
          if (_offerSent && !_hasRemoteDescription && _lastLocalOffer != null) {
            await _sendSignal('offer', {
              'sdp': _lastLocalOffer!.sdp,
              'type': _lastLocalOffer!.type,
            });
          } else if (!_offerSent) {
            await _createAndSendOffer();
          }
        }
      case 'offer':
        await _handleOffer(data);
      case 'answer':
        await _handleAnswer(data);
      case 'ice':
        await _handleRemoteIce(data);
      case 'hangup':
        _updateState(
          _state.copyWith(
            phase: WebRtcConnectionPhase.ended,
            statusLabel: 'Participant ended the call',
          ),
        );
    }
  }

  Future<void> _createAndSendOffer({bool iceRestart = false}) async {
    final pc = _peerConnection;
    if (pc == null || _disposed) return;
    _offerSent = true;
    _updateState(
      _state.copyWith(
        phase: WebRtcConnectionPhase.negotiating,
        statusLabel: 'Negotiating encrypted WebRTC media...',
      ),
    );
    final offer = await pc.createOffer({
      'offerToReceiveAudio': true,
      'offerToReceiveVideo': true,
      if (iceRestart) 'iceRestart': true,
    });
    if (_disposed) return;
    await pc.setLocalDescription(offer);
    if (_disposed) return;
    _lastLocalOffer = offer;
    await _sendSignal('offer', {
      'sdp': offer.sdp,
      'type': offer.type,
    });
  }

  Future<void> _handleOffer(Map<String, dynamic> data) async {
    final pc = _peerConnection;
    final sdp = data['sdp'] as String?;
    final type = data['type'] as String?;
    if (pc == null || _disposed || sdp == null || sdp.isEmpty || type == null) {
      return;
    }

    _updateState(
      _state.copyWith(
        phase: WebRtcConnectionPhase.negotiating,
        statusLabel: 'Accepting media stream...',
      ),
    );

    if (pc.signalingState ==
        RTCSignalingState.RTCSignalingStateHaveLocalOffer) {
      await pc.setLocalDescription(RTCSessionDescription('', 'rollback'));
      if (_disposed) return;
    }

    final desc = RTCSessionDescription(sdp, type);
    await pc.setRemoteDescription(desc);
    if (_disposed) return;
    _hasRemoteDescription = true;
    await _flushBufferedIceCandidates();
    if (_disposed) return;

    final answer = await pc.createAnswer();
    if (_disposed) return;
    await pc.setLocalDescription(answer);
    if (_disposed) return;
    await _sendSignal('answer', {
      'sdp': answer.sdp,
      'type': answer.type,
    });
  }

  Future<void> _handleAnswer(Map<String, dynamic> data) async {
    final pc = _peerConnection;
    final sdp = data['sdp'] as String?;
    final type = data['type'] as String?;
    if (pc == null || _disposed || sdp == null || sdp.isEmpty || type == null) {
      return;
    }
    if (pc.signalingState !=
        RTCSignalingState.RTCSignalingStateHaveLocalOffer) {
      return;
    }

    final desc = RTCSessionDescription(sdp, type);
    await pc.setRemoteDescription(desc);
    if (_disposed) return;
    _hasRemoteDescription = true;
    await _flushBufferedIceCandidates();
  }

  Future<void> _handleRemoteIce(Map<String, dynamic> data) async {
    if (_disposed) return;
    final candidateStr = data['candidate'] as String?;
    if (candidateStr == null || candidateStr.isEmpty) return;
    final candidate = RTCIceCandidate(
      candidateStr,
      data['sdpMid'] as String?,
      (data['sdpMLineIndex'] as num?)?.toInt(),
    );
    if (!_hasRemoteDescription || _peerConnection == null) {
      _pendingIceCandidates.add(candidate);
      return;
    }
    try {
      await _peerConnection!.addCandidate(candidate);
    } catch (e) {
      debugPrint('[CedalionWebRTC] addCandidate ignored: $e');
    }
  }

  Future<void> _flushBufferedIceCandidates() async {
    if (_peerConnection == null || _disposed) return;
    final buffered = List<RTCIceCandidate>.from(_pendingIceCandidates);
    _pendingIceCandidates.clear();
    for (final c in buffered) {
      if (_disposed) return;
      try {
        await _peerConnection!.addCandidate(c);
      } catch (e) {
        debugPrint('[CedalionWebRTC] buffered addCandidate ignored: $e');
      }
    }
  }

  void _scheduleIceRestart({bool immediate = false}) {
    if (!isInitiator || _disposed) return;
    _iceRestartTimer?.cancel();
    _iceRestartTimer = Timer(
      Duration(milliseconds: immediate ? 600 : 2500),
      () {
        if (_disposed) return;
        if (_state.phase == WebRtcConnectionPhase.reconnecting) {
          _enqueueSignal(() => _createAndSendOffer(iceRestart: true));
        }
      },
    );
  }

  Future<void> _markSessionActive() async {
    try {
      await _supabase
          .from('call_sessions')
          .update({
            'status': 'active',
            'started_at': DateTime.now().toUtc().toIso8601String(),
          })
          .eq('id', session.id)
          .neq('status', 'ended');
    } catch (_) {}
  }

  void toggleMic() {
    final next = !_state.micEnabled;
    for (final track in _localStream?.getAudioTracks() ?? const []) {
      track.enabled = next;
    }
    _updateState(_state.copyWith(micEnabled: next));
  }

  void toggleCamera() {
    final next = !_state.cameraEnabled;
    for (final track in _localStream?.getVideoTracks() ?? const []) {
      track.enabled = next;
    }
    _updateState(_state.copyWith(cameraEnabled: next));
  }

  Future<void> switchCamera() async {
    final videoTracks = _localStream?.getVideoTracks() ?? const [];
    if (videoTracks.isEmpty) return;
    try {
      await Helper.switchCamera(videoTracks.first);
      _updateState(_state.copyWith(isFrontCamera: !_state.isFrontCamera));
    } catch (_) {
      // Desktop browsers with a single webcam do not support camera switching.
    }
  }

  Future<void> endCall() async {
    try {
      await _sendSignal('hangup', {'ended_by': currentUserId});
      await _supabase.from('call_sessions').update({
        'status': 'ended',
        'ended_at': DateTime.now().toUtc().toIso8601String(),
        'ended_by': currentUserId,
      }).eq('id', session.id);
    } catch (_) {}
    _updateState(
      _state.copyWith(
        phase: WebRtcConnectionPhase.ended,
        statusLabel: 'Call ended',
      ),
    );
  }

  @override
  Future<void> dispose() async {
    _disposed = true;
    _iceRestartTimer?.cancel();
    final pc = _peerConnection;
    _peerConnection = null;
    if (pc != null) {
      pc.onTrack = null;
      pc.onIceCandidate = null;
      pc.onConnectionState = null;
    }
    try {
      await _signalingChannel?.unsubscribe();
    } catch (_) {}
    try {
      await _sessionDbChannel?.unsubscribe();
    } catch (_) {}
    for (final track in _localStream?.getTracks() ?? const []) {
      try {
        await track.stop();
      } catch (_) {}
    }
    try {
      await _localStream?.dispose();
    } catch (_) {}
    try {
      await _remoteFallbackStream?.dispose();
    } catch (_) {}
    try {
      await pc?.close();
      await pc?.dispose();
    } catch (_) {}
    try {
      localRenderer.srcObject = null;
      remoteRenderer.srcObject = null;
    } catch (_) {}
    try {
      await localRenderer.dispose();
    } catch (_) {}
    try {
      await remoteRenderer.dispose();
    } catch (_) {}
    super.dispose();
  }
}
