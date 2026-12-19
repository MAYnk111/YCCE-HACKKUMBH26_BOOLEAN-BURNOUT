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
    this.remoteMicEnabled = true,
    this.remoteCameraEnabled = true,
    this.statusLabel = 'Requesting camera & mic permissions...',
    this.errorMessage,
  });

  final WebRtcConnectionPhase phase;
  final bool micEnabled;
  final bool cameraEnabled;
  final bool isFrontCamera;
  final bool remoteVideoReady;
  final bool localVideoReady;
  final bool remoteMicEnabled;
  final bool remoteCameraEnabled;
  final String statusLabel;
  final String? errorMessage;

  WebRtcCallState copyWith({
    WebRtcConnectionPhase? phase,
    bool? micEnabled,
    bool? cameraEnabled,
    bool? isFrontCamera,
    bool? remoteVideoReady,
    bool? localVideoReady,
    bool? remoteMicEnabled,
    bool? remoteCameraEnabled,
    String? statusLabel,
    Object? errorMessage = _sentinel,
  }) {
    return WebRtcCallState(
      phase: phase ?? this.phase,
      micEnabled: micEnabled ?? this.micEnabled,
      cameraEnabled: cameraEnabled ?? this.cameraEnabled,
      isFrontCamera: isFrontCamera ?? this.isFrontCamera,
      remoteVideoReady: remoteVideoReady ?? this.remoteVideoReady,
      localVideoReady: localVideoReady ?? this.localVideoReady,
      remoteMicEnabled: remoteMicEnabled ?? this.remoteMicEnabled,
      remoteCameraEnabled: remoteCameraEnabled ?? this.remoteCameraEnabled,
      statusLabel: statusLabel ?? this.statusLabel,
      errorMessage:
          identical(errorMessage, _sentinel) ? this.errorMessage : errorMessage as String?,
    );
  }
}

const Object _sentinel = Object();

/// Real bidirectional WebRTC video/audio engine using `flutter_webrtc` and
/// authenticated Supabase Realtime channels for SDP & buffered ICE signaling.
class WebRtcCallController extends ChangeNotifier {
  WebRtcCallController({
    required SupabaseClient supabase,
    required this.session,
    required this.currentUserId,
    this.extraIceServers = const [],
  }) : _supabase = supabase;

  final SupabaseClient _supabase;
  final CallSessionModel session;
  final String currentUserId;
  final List<Map<String, dynamic>> extraIceServers;

  final RTCVideoRenderer localRenderer = RTCVideoRenderer();
  final RTCVideoRenderer remoteRenderer = RTCVideoRenderer();

  RTCPeerConnection? _peerConnection;
  MediaStream? _localStream;
  MediaStream? _remoteFallbackStream;
  RealtimeChannel? _signalingChannel;
  RealtimeChannel? _sessionDbChannel;

  final List<RTCIceCandidate> _pendingIceCandidates = [];
  final List<Map<String, dynamic>> _localIceCandidates = [];
  final Set<String> _localCandidateTypes = {};
  final Set<String> _remoteCandidateTypes = {};
  Future<void> _signalQueue = Future.value();
  Timer? _iceRestartTimer;
  Timer? _handshakeRetryTimer;
  Timer? _connectTimeoutTimer;
  RTCSessionDescription? _lastLocalOffer;
  String? _lastReceivedOfferSdp;
  bool _signalingSubscribed = false;
  bool _hasRemoteDescription = false;
  bool _offerSent = false;
  bool _offerReceived = false;
  bool _answerSent = false;
  bool _answerReceived = false;
  int _localIceCount = 0;
  int _remoteIceCount = 0;
  String? _lastSignalingState;
  String? _lastIceGatheringState;
  String? _lastIceConnectionState;
  String? _lastPeerConnectionState;
  bool _started = false;
  bool _disposed = false;

  WebRtcCallState _state = const WebRtcCallState();
  WebRtcCallState get state => _state;

  bool get isInitiator => session.doctorId == currentUserId;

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

  String _extractCandidateType(String candidateLine) {
    final match = RegExp(r'\btyp\s+(\w+)').firstMatch(candidateLine);
    return match?.group(1) ?? 'unknown';
  }

  Future<void> start() async {
    if (_started || _disposed) return;
    _started = true;
    debugPrint(
      '[CedalionWebRTC] start() appointment=${session.appointmentId} '
      'session=${session.id} channel=${session.channelName} '
      'doctor=${session.doctorId} patient=${session.patientId} '
      'initiator=${session.initiatorId} currentUser=$currentUserId '
      'isDoctorInitiator=$isInitiator turnConfigured=${AppEnv.instance.hasTurnConfigured}',
    );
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
      if (_localStream == null) {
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
        debugPrint(
          '[CedalionWebRTC] local media ready tracks=${_localStream!.getTracks().length}',
        );
      }

      if (!kIsWeb) {
        try {
          await Helper.setSpeakerphoneOn(true);
        } catch (_) {}
      }

      _updateState(
        _state.copyWith(
          localVideoReady: true,
          phase: WebRtcConnectionPhase.awaitingPeer,
          statusLabel: 'Subscribing to consultation channel...',
          errorMessage: null,
        ),
      );

      // 3. Subscribe to Supabase Realtime signaling channel BEFORE creating/exchanging offers
      _subscribeCallSessionRow();
      final subscribed = await _subscribeSignaling();
      if (_disposed) return;
      if (!subscribed) {
        _updateState(
          _state.copyWith(
            phase: WebRtcConnectionPhase.error,
            statusLabel: 'Signaling channel failed',
            errorMessage:
                'Could not subscribe to Supabase Realtime channel ${session.channelName}. Check internet connectivity and tap Retry.',
          ),
        );
        return;
      }

      _updateState(
        _state.copyWith(
          phase: WebRtcConnectionPhase.awaitingPeer,
          statusLabel: isInitiator
              ? 'Waiting for participant to join...'
              : 'Connecting to consultation room...',
          errorMessage: null,
        ),
      );

      // 4. Build single RTCPeerConnection with Google STUN + optional TURN
      await _createPeerConnection();
      if (_disposed) return;

      // 5. Start 30-second connection timeout and patient-ready handshake
      _startConnectionTimeout();
      _startHandshakeHeartbeat();

      if (isInitiator) {
        debugPrint(
          '[CedalionWebRTC] doctor subscribed; waiting for patient peer_ready before creating offer',
        );
        await _sendSignal('doctor_ready', {'user_id': currentUserId});
      } else {
        await _sendSignal('peer_ready', {
          'user_id': currentUserId,
          'role': 'patient',
        });
      }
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

  /// Retries peer signaling and WebRTC negotiation without leaving the screen.
  Future<void> retryConnection() async {
    if (_disposed) return;
    debugPrint('[CedalionWebRTC] retryConnection() triggered');
    _connectTimeoutTimer?.cancel();
    _handshakeRetryTimer?.cancel();
    _iceRestartTimer?.cancel();

    final oldPc = _peerConnection;
    _peerConnection = null;
    if (oldPc != null) {
      oldPc.onTrack = null;
      oldPc.onIceCandidate = null;
      oldPc.onConnectionState = null;
      oldPc.onIceConnectionState = null;
      oldPc.onIceGatheringState = null;
      oldPc.onSignalingState = null;
      try {
        await oldPc.close();
        await oldPc.dispose();
      } catch (_) {}
    }

    try {
      await _signalingChannel?.unsubscribe();
    } catch (_) {}
    _signalingChannel = null;
    _signalingSubscribed = false;

    _pendingIceCandidates.clear();
    _localIceCandidates.clear();
    _localCandidateTypes.clear();
    _remoteCandidateTypes.clear();
    _lastLocalOffer = null;
    _lastReceivedOfferSdp = null;
    _hasRemoteDescription = false;
    _offerSent = false;
    _offerReceived = false;
    _answerSent = false;
    _answerReceived = false;
    _localIceCount = 0;
    _remoteIceCount = 0;
    _started = false;

    _updateState(
      WebRtcCallState(
        phase: WebRtcConnectionPhase.awaitingPeer,
        micEnabled: _state.micEnabled,
        cameraEnabled: _state.cameraEnabled,
        isFrontCamera: _state.isFrontCamera,
        localVideoReady: _localStream != null,
        remoteVideoReady: false,
        statusLabel: 'Reconnecting consultation channel...',
        errorMessage: null,
      ),
    );

    await start();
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
    } else {
      for (final extra in extraIceServers) {
        if (extra['urls'] != null &&
            extra['urls'].toString().contains('turn:')) {
          servers.add(extra);
        }
      }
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
    final senders = await pc.getSenders();
    debugPrint(
      '[CedalionWebRTC] PeerConnection created; local senders=${senders.length}',
    );

    pc.onSignalingState = (RTCSignalingState s) {
      _lastSignalingState = s.name;
      debugPrint('[CedalionWebRTC] signalingState=$s');
    };

    pc.onIceGatheringState = (RTCIceGatheringState s) {
      _lastIceGatheringState = s.name;
      debugPrint(
        '[CedalionWebRTC] iceGatheringState=$s localTypes=$_localCandidateTypes count=$_localIceCount',
      );
    };

    pc.onIceConnectionState = (RTCIceConnectionState s) {
      if (_disposed) return;
      _lastIceConnectionState = s.name;
      debugPrint(
        '[CedalionWebRTC] iceConnectionState=$s localTypes=$_localCandidateTypes remoteTypes=$_remoteCandidateTypes',
      );
      if (s == RTCIceConnectionState.RTCIceConnectionStateConnected ||
          s == RTCIceConnectionState.RTCIceConnectionStateCompleted) {
        _connectTimeoutTimer?.cancel();
        _handshakeRetryTimer?.cancel();
        _updateState(
          _state.copyWith(
            phase: WebRtcConnectionPhase.connected,
            statusLabel: 'Live Encrypted Media Connected',
            errorMessage: null,
          ),
        );
        _markSessionActive();
      } else if (s == RTCIceConnectionState.RTCIceConnectionStateFailed) {
        final noTurnNote = !AppEnv.instance.hasTurnConfigured
            ? ' No TURN server is configured in .env; cross-network (Cellular/Wi-Fi) calls require TURN or same Wi-Fi.'
            : '';
        _updateState(
          _state.copyWith(
            phase: WebRtcConnectionPhase.reconnecting,
            statusLabel: 'ICE media path failed — retrying...',
            errorMessage:
                'Direct ICE path failed (local=$_localCandidateTypes, remote=$_remoteCandidateTypes).$noTurnNote',
          ),
        );
        _scheduleIceRestart(immediate: true);
      }
    };

    pc.onTrack = (RTCTrackEvent event) async {
      if (_disposed) return;
      debugPrint(
        '[CedalionWebRTC] onTrack kind=${event.track.kind} id=${event.track.id} streams=${event.streams.length}',
      );
      if (event.streams.isNotEmpty) {
        final stream = event.streams.first;
        // On Web, assigning srcObject again when the video track arrives on an
        // existing stream ensures HTMLVideoElement picks up both video & audio.
        if (remoteRenderer.srcObject?.id != stream.id ||
            event.track.kind == 'video') {
          remoteRenderer.srcObject = stream;
        }
      } else {
        _remoteFallbackStream ??= await createLocalMediaStream('remote_media');
        await _remoteFallbackStream!.addTrack(event.track);
        remoteRenderer.srcObject = _remoteFallbackStream;
      }
      if (kIsWeb) {
        try {
          remoteRenderer.muted = false;
        } catch (_) {}
      }
      if (_disposed) return;
      _connectTimeoutTimer?.cancel();
      final hasVideo = event.track.kind == 'video' ||
          (remoteRenderer.srcObject?.getVideoTracks().isNotEmpty ?? false);
      _updateState(
        _state.copyWith(
          remoteVideoReady: hasVideo || _state.remoteVideoReady,
          phase: WebRtcConnectionPhase.connected,
          statusLabel: 'Live Encrypted Media Connected',
          errorMessage: null,
        ),
      );
    };

    pc.onIceCandidate = (RTCIceCandidate candidate) {
      if (_disposed) return;
      final candStr = candidate.candidate;
      if (candStr == null || candStr.isEmpty) return;
      final typ = _extractCandidateType(candStr);
      _localCandidateTypes.add(typ);
      _localIceCount++;
      final payload = <String, dynamic>{
        'candidate': candStr,
        'sdpMid': candidate.sdpMid,
        'sdpMLineIndex': candidate.sdpMLineIndex,
      };
      _localIceCandidates.add(payload);
      debugPrint(
        '[CedalionWebRTC] send ice #$_localIceCount typ=$typ sdpMid=${candidate.sdpMid}',
      );
      _sendSignal('ice', payload);
    };

    pc.onConnectionState = (RTCPeerConnectionState connState) {
      if (_disposed) return;
      _lastPeerConnectionState = connState.name;
      debugPrint('[CedalionWebRTC] connectionState=$connState');
      switch (connState) {
        case RTCPeerConnectionState.RTCPeerConnectionStateConnected:
          _connectTimeoutTimer?.cancel();
          _handshakeRetryTimer?.cancel();
          _iceRestartTimer?.cancel();
          _updateState(
            _state.copyWith(
              phase: WebRtcConnectionPhase.connected,
              statusLabel: 'Connected',
              errorMessage: null,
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

  Future<bool> _subscribeSignaling() async {
    final completer = Completer<bool>();
    _signalingChannel = _supabase.channel(
      session.channelName,
      opts: const RealtimeChannelConfig(self: false, ack: true),
    );

    _signalingChannel!
        .onBroadcast(
          event: 'webrtc_signal',
          callback: (payload) => _enqueueSignal(
            () => _handleIncomingSignal(payload),
          ),
        )
        .subscribe((status, [error]) {
      debugPrint(
        '[CedalionWebRTC] channel=${session.channelName} status=$status error=$error',
      );
      if (status == RealtimeSubscribeStatus.subscribed) {
        _signalingSubscribed = true;
        if (!completer.isCompleted) completer.complete(true);
      } else if (status == RealtimeSubscribeStatus.channelError ||
          status == RealtimeSubscribeStatus.timedOut) {
        _signalingSubscribed = false;
        if (!completer.isCompleted) completer.complete(false);
      }
    });

    return completer.future.timeout(
      const Duration(seconds: 10),
      onTimeout: () {
        debugPrint('[CedalionWebRTC] signaling subscribe timed out after 10s');
        return false;
      },
    );
  }

  void _startHandshakeHeartbeat() {
    _handshakeRetryTimer?.cancel();
    _handshakeRetryTimer = Timer.periodic(
      const Duration(milliseconds: 2000),
      (timer) {
        if (_disposed ||
            _hasRemoteDescription ||
            _state.phase == WebRtcConnectionPhase.connected ||
            _state.phase == WebRtcConnectionPhase.ended ||
            _state.phase == WebRtcConnectionPhase.error) {
          timer.cancel();
          return;
        }
        if (isInitiator) {
          if (_offerSent && !_answerReceived) {
            _enqueueSignal(() => _resendOfferAndIce());
          } else if (!_offerSent) {
            _sendSignal('doctor_ready', {'user_id': currentUserId});
          }
        } else if (!_offerReceived) {
          _sendSignal('peer_ready', {
            'user_id': currentUserId,
            'role': 'patient',
          });
        }
      },
    );
  }

  void _startConnectionTimeout() {
    _connectTimeoutTimer?.cancel();
    _connectTimeoutTimer = Timer(const Duration(seconds: 30), () {
      if (_disposed) return;
      if (_state.phase == WebRtcConnectionPhase.connected ||
          _state.phase == WebRtcConnectionPhase.ended) {
        return;
      }
      _handshakeRetryTimer?.cancel();
      final diag = _buildTimeoutDiagnosticMessage();
      debugPrint(
        '[CedalionWebRTC] 30s timeout! signaling=$_lastSignalingState '
        'iceGathering=$_lastIceGatheringState iceConn=$_lastIceConnectionState '
        'conn=$_lastPeerConnectionState offerSent=$_offerSent offerRecv=$_offerReceived '
        'ansSent=$_answerSent ansRecv=$_answerReceived localIce=$_localIceCount '
        'remoteIce=$_remoteIceCount localTypes=$_localCandidateTypes remoteTypes=$_remoteCandidateTypes',
      );
      _updateState(
        _state.copyWith(
          phase: WebRtcConnectionPhase.error,
          statusLabel: 'Connection timed out (30s)',
          errorMessage: diag,
        ),
      );
    });
  }

  String _buildTimeoutDiagnosticMessage() {
    if (!_signalingSubscribed) {
      return 'Failed to subscribe to signaling channel (${session.channelName}). Check your internet connection and tap Retry.';
    }
    if (isInitiator && !_answerReceived) {
      return 'Joined room & sent offer, but no response arrived from the patient within 30s. Ensure both devices opened this exact consultation, then tap Retry.';
    }
    if (!isInitiator && !_offerReceived) {
      return 'Connected to signaling room, but no call offer arrived from the doctor within 30s. Ensure the doctor started the call for this appointment, then tap Retry.';
    }
    if (!AppEnv.instance.hasTurnConfigured) {
      return 'SDP & ICE exchanged (local=$_localCandidateTypes, remote=$_remoteCandidateTypes), but peer media could not connect in 30s. No TURN server is configured in .env; connect both devices to the same Wi-Fi or add TURN credentials.';
    }
    return 'WebRTC media timed out after 30s (ICE=$_lastIceConnectionState, PC=$_lastPeerConnectionState). Tap Retry to reconnect.';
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

  Future<void> _sendSignal(String signalType, Map<String, dynamic> data) async {
    final ch = _signalingChannel;
    if (ch == null || _disposed || !_signalingSubscribed) return;
    // Note: realtime_client overwrites payload['type'] with 'broadcast' and
    // payload['event'] with the event name, so use 'signal_type'.
    final res = await ch.sendBroadcastMessage(
      event: 'webrtc_signal',
      payload: {
        'signal_type': signalType,
        'sender_id': currentUserId,
        'call_session_id': session.id,
        'data': data,
      },
    );
    if (res != ChannelResponse.ok) {
      debugPrint('[CedalionWebRTC] sendBroadcast($signalType) returned $res');
    }
  }

  Future<void> _handleIncomingSignal(Map<String, dynamic> payload) async {
    if (_disposed) return;
    if (payload['sender_id'] == currentUserId) return;
    if (payload['call_session_id'] != session.id) return;

    final signalType = payload['signal_type'] as String?;
    final data = (payload['data'] as Map?)?.cast<String, dynamic>() ?? {};
    debugPrint('[CedalionWebRTC] recv signal=$signalType');

    switch (signalType) {
      case 'doctor_ready':
        if (!isInitiator && !_offerReceived) {
          await _sendSignal('peer_ready', {
            'user_id': currentUserId,
            'role': 'patient',
          });
        }
      case 'peer_ready':
        if (isInitiator) {
          if (_offerSent && !_hasRemoteDescription) {
            await _resendOfferAndIce();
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
      case 'media_state':
        _updateState(
          _state.copyWith(
            remoteMicEnabled: (data['mic_enabled'] as bool?) ?? _state.remoteMicEnabled,
            remoteCameraEnabled:
                (data['camera_enabled'] as bool?) ?? _state.remoteCameraEnabled,
          ),
        );
      case 'hangup':
        _updateState(
          _state.copyWith(
            phase: WebRtcConnectionPhase.ended,
            statusLabel: 'Participant ended the call',
          ),
        );
    }
  }

  Future<void> _resendOfferAndIce() async {
    final pc = _peerConnection;
    if (pc == null || _disposed || _hasRemoteDescription) return;
    final currentDesc = await pc.getLocalDescription() ?? _lastLocalOffer;
    if (currentDesc == null || currentDesc.sdp == null) return;
    debugPrint(
      '[CedalionWebRTC] resending offer (sdpLen=${currentDesc.sdp!.length}) + ${_localIceCandidates.length} cached ICE candidates',
    );
    await _sendSignal('offer', {
      'sdp': currentDesc.sdp,
      'type': currentDesc.type,
    });
    for (final ice in List<Map<String, dynamic>>.from(_localIceCandidates)) {
      if (_disposed || _hasRemoteDescription) break;
      await _sendSignal('ice', ice);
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
        errorMessage: null,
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
    debugPrint(
      '[CedalionWebRTC] send offer type=${offer.type} sdpLen=${offer.sdp?.length ?? 0} iceRestart=$iceRestart',
    );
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
    if (isInitiator) {
      debugPrint('[CedalionWebRTC] ignoring offer on doctor initiator');
      return;
    }
    if (_answerSent && _lastReceivedOfferSdp == sdp) {
      final localAnswer = await pc.getLocalDescription();
      if (localAnswer != null && localAnswer.sdp != null) {
        debugPrint('[CedalionWebRTC] duplicate offer received; resending answer + ${_localIceCandidates.length} ICE');
        await _sendSignal('answer', {
          'sdp': localAnswer.sdp,
          'type': localAnswer.type,
        });
        for (final ice in List<Map<String, dynamic>>.from(_localIceCandidates)) {
          if (_disposed) break;
          await _sendSignal('ice', ice);
        }
      }
      return;
    }

    _lastReceivedOfferSdp = sdp;
    _offerReceived = true;
    debugPrint(
      '[CedalionWebRTC] recv offer type=$type sdpLen=${sdp.length}',
    );
    _updateState(
      _state.copyWith(
        phase: WebRtcConnectionPhase.negotiating,
        statusLabel: 'Accepting media stream...',
        errorMessage: null,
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
    _answerSent = true;
    debugPrint(
      '[CedalionWebRTC] send answer type=${answer.type} sdpLen=${answer.sdp?.length ?? 0}',
    );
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
      debugPrint(
        '[CedalionWebRTC] ignoring answer in state=${pc.signalingState}',
      );
      return;
    }

    _answerReceived = true;
    debugPrint(
      '[CedalionWebRTC] recv answer type=$type sdpLen=${sdp.length}',
    );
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
    final typ = _extractCandidateType(candidateStr);
    _remoteCandidateTypes.add(typ);
    _remoteIceCount++;
    final candidate = RTCIceCandidate(
      candidateStr,
      data['sdpMid'] as String?,
      (data['sdpMLineIndex'] as num?)?.toInt(),
    );
    if (!_hasRemoteDescription || _peerConnection == null) {
      _pendingIceCandidates.add(candidate);
      debugPrint(
        '[CedalionWebRTC] buffered remote ice #$_remoteIceCount typ=$typ (totalBuffered=${_pendingIceCandidates.length})',
      );
      return;
    }
    try {
      await _peerConnection!.addCandidate(candidate);
      debugPrint('[CedalionWebRTC] added remote ice #$_remoteIceCount typ=$typ');
    } catch (e) {
      debugPrint('[CedalionWebRTC] addCandidate ignored: $e');
    }
  }

  Future<void> _flushBufferedIceCandidates() async {
    if (_peerConnection == null || _disposed) return;
    final buffered = List<RTCIceCandidate>.from(_pendingIceCandidates);
    _pendingIceCandidates.clear();
    debugPrint(
      '[CedalionWebRTC] flushing ${buffered.length} buffered remote ICE candidates',
    );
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
    _sendSignal('media_state', {
      'mic_enabled': next,
      'camera_enabled': _state.cameraEnabled,
    });
  }

  void toggleCamera() {
    final next = !_state.cameraEnabled;
    for (final track in _localStream?.getVideoTracks() ?? const []) {
      track.enabled = next;
    }
    _updateState(_state.copyWith(cameraEnabled: next));
    _sendSignal('media_state', {
      'mic_enabled': _state.micEnabled,
      'camera_enabled': next,
    });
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
    _connectTimeoutTimer?.cancel();
    _handshakeRetryTimer?.cancel();
    _iceRestartTimer?.cancel();
    final pc = _peerConnection;
    _peerConnection = null;
    if (pc != null) {
      pc.onTrack = null;
      pc.onIceCandidate = null;
      pc.onConnectionState = null;
      pc.onIceConnectionState = null;
      pc.onIceGatheringState = null;
      pc.onSignalingState = null;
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
