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
  RealtimeChannel? _signalingChannel;
  RealtimeChannel? _sessionDbChannel;

  final List<RTCIceCandidate> _pendingIceCandidates = [];
  bool _hasRemoteDescription = false;
  bool _offerSent = false;
  bool _disposed = false;

  WebRtcCallState _state = const WebRtcCallState();
  WebRtcCallState get state => _state;

  bool get isInitiator => session.initiatorId == currentUserId;

  void _updateState(WebRtcCallState next) {
    if (_disposed) return;
    _state = next;
    notifyListeners();
  }

  Future<void> start() async {
    try {
      await localRenderer.initialize();
      await remoteRenderer.initialize();

      // 1. Android & iOS camera/microphone permissions
      if (!kIsWeb) {
        final statuses = await [
          Permission.camera,
          Permission.microphone,
        ].request();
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
      try {
        _localStream = await navigator.mediaDevices.getUserMedia({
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
        _localStream = await navigator.mediaDevices.getUserMedia({
          'audio': true,
          'video': true,
        });
      }
      localRenderer.srcObject = _localStream;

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

      // 4. Join authenticated Supabase Realtime signaling channel
      _subscribeSignaling();
      _subscribeCallSessionRow();
    } catch (e) {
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
    };
  }

  Future<void> _createPeerConnection() async {
    _peerConnection = await createPeerConnection(_iceConfig());

    final stream = _localStream;
    if (stream != null) {
      for (final track in stream.getTracks()) {
        await _peerConnection!.addTrack(track, stream);
      }
    }

    _peerConnection!.onTrack = (RTCTrackEvent event) {
      if (event.streams.isNotEmpty) {
        remoteRenderer.srcObject = event.streams.first;
        _updateState(
          _state.copyWith(
            remoteVideoReady: true,
            phase: WebRtcConnectionPhase.connected,
            statusLabel: 'Live Encrypted Media Connected',
          ),
        );
      }
    };

    _peerConnection!.onIceCandidate = (RTCIceCandidate candidate) {
      if (candidate.candidate == null) return;
      _sendSignal('ice', {
        'candidate': candidate.candidate,
        'sdpMid': candidate.sdpMid,
        'sdpMLineIndex': candidate.sdpMLineIndex,
      });
    };

    _peerConnection!.onConnectionState = (RTCPeerConnectionState connState) {
      if (_disposed) return;
      switch (connState) {
        case RTCPeerConnectionState.RTCPeerConnectionStateConnected:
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
          _attemptIceRestart();
        case RTCPeerConnectionState.RTCPeerConnectionStateFailed:
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.reconnecting,
              statusLabel: 'Reconnecting media path...',
            ),
          );
          _attemptIceRestart();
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
          callback: (payload) => _handleIncomingSignal(payload),
        )
        .subscribe((status, [error]) {
      if (status == RealtimeSubscribeStatus.subscribed) {
        // Announce presence so caller sends or resends SDP offer cleanly
        _sendSignal('peer_ready', {'user_id': currentUserId});
        if (isInitiator && !_offerSent) {
          _createAndSendOffer();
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
    if (ch == null) return;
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

    switch (type) {
      case 'peer_ready':
        if (isInitiator) {
          await _createAndSendOffer(iceRestart: _offerSent);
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
    if (pc == null) return;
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
    await pc.setLocalDescription(offer);
    await _sendSignal('offer', {
      'sdp': offer.sdp,
      'type': offer.type,
    });
  }

  Future<void> _handleOffer(Map<String, dynamic> data) async {
    final pc = _peerConnection;
    if (pc == null) return;
    _updateState(
      _state.copyWith(
        phase: WebRtcConnectionPhase.negotiating,
        statusLabel: 'Accepting media stream...',
      ),
    );
    final desc = RTCSessionDescription(
      data['sdp'] as String?,
      data['type'] as String?,
    );
    await pc.setRemoteDescription(desc);
    _hasRemoteDescription = true;
    await _flushBufferedIceCandidates();

    final answer = await pc.createAnswer();
    await pc.setLocalDescription(answer);
    await _sendSignal('answer', {
      'sdp': answer.sdp,
      'type': answer.type,
    });
  }

  Future<void> _handleAnswer(Map<String, dynamic> data) async {
    final pc = _peerConnection;
    if (pc == null) return;
    final desc = RTCSessionDescription(
      data['sdp'] as String?,
      data['type'] as String?,
    );
    await pc.setRemoteDescription(desc);
    _hasRemoteDescription = true;
    await _flushBufferedIceCandidates();
  }

  Future<void> _handleRemoteIce(Map<String, dynamic> data) async {
    final candidate = RTCIceCandidate(
      data['candidate'] as String?,
      data['sdpMid'] as String?,
      (data['sdpMLineIndex'] as num?)?.toInt(),
    );
    if (!_hasRemoteDescription || _peerConnection == null) {
      _pendingIceCandidates.add(candidate);
      return;
    }
    await _peerConnection!.addCandidate(candidate);
  }

  Future<void> _flushBufferedIceCandidates() async {
    if (_peerConnection == null) return;
    final buffered = List<RTCIceCandidate>.from(_pendingIceCandidates);
    _pendingIceCandidates.clear();
    for (final c in buffered) {
      await _peerConnection!.addCandidate(c);
    }
  }

  Future<void> _attemptIceRestart() async {
    if (isInitiator && _peerConnection != null) {
      try {
        await _createAndSendOffer(iceRestart: true);
      } catch (_) {}
    }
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
      await _peerConnection?.close();
      await _peerConnection?.dispose();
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
