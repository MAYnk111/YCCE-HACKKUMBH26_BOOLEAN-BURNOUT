import 'dart:async';
import 'dart:convert';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import 'ws_transport.dart';
import 'ws_transport_stub.dart'
    if (dart.library.js_interop) 'ws_transport_web.dart'
    if (dart.library.io) 'ws_transport_io.dart';

/// DTO emitted by the AI team's FastAPI / WebSocket sign-to-text pipeline.
class SignRecognitionResult {
  const SignRecognitionResult({
    required this.text,
    required this.confidence,
    required this.dialect,
    required this.receivedAt,
    this.needsConfirmation = false,
    this.glossSequence = const [],
    this.clarificationPrompt,
    this.isPartial = false,
    this.isStable = false,
    this.isIsolatedBaseline = true,
    this.modelMode = 'isolated',
    this.inferenceLatencyMs,
    this.clinicalMappingStatus,
    this.messageId,
    this.topPredictions = const [],
  });

  final String text;
  final double confidence;
  final String dialect;
  final DateTime receivedAt;
  final bool needsConfirmation;
  final List<String> glossSequence;
  final String? clarificationPrompt;
  final bool isPartial;
  final bool isStable;
  final bool isIsolatedBaseline;
  final String modelMode;
  final double? inferenceLatencyMs;
  final String? clinicalMappingStatus;
  final String? messageId;
  final List<Map<String, dynamic>> topPredictions;

  factory SignRecognitionResult.fromJson(
    Map<String, dynamic> json, {
    bool isPartial = false,
  }) {
    final english = (json['clinical_english'] as String?) ??
        (json['english_text'] as String?) ??
        (json['text'] as String?) ??
        '';
    final partialGloss = (json['partial_gloss'] as String?) ??
        (json['recognized_sign'] as String?) ??
        '';
    final rawList = (json['gloss_sequence'] as List?) ??
        (json['isl_glosses'] as List?) ??
        (partialGloss.isNotEmpty ? [partialGloss] : const []);
    final glosses = rawList.map((e) => e.toString()).toList();
    final predsRaw = (json['top_predictions'] as List?) ?? const [];
    final topPreds = predsRaw
        .whereType<Map>()
        .map((m) => m.cast<String, dynamic>())
        .toList();
    final resolvedText = english.isNotEmpty
        ? english
        : (glosses.isNotEmpty ? glosses.join(' ') : partialGloss);
    return SignRecognitionResult(
      text: resolvedText,
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      dialect: (json['dialect'] as String?) ?? 'ISL',
      receivedAt: DateTime.now(),
      needsConfirmation: (json['needs_confirmation'] as bool?) ?? true,
      glossSequence: glosses,
      clarificationPrompt: json['clarification_prompt'] as String?,
      isPartial: isPartial,
      isStable: (json['is_stable'] as bool?) ?? !isPartial,
      isIsolatedBaseline: (json['is_isolated_baseline'] as bool?) ?? true,
      modelMode: (json['model_mode'] as String?) ?? 'isolated',
      inferenceLatencyMs: (json['inference_latency_ms'] as num?)?.toDouble() ??
          (json['latency_ms'] as num?)?.toDouble(),
      clinicalMappingStatus: json['clinical_mapping_status'] as String?,
      messageId: json['message_id'] as String?,
      topPredictions: topPreds,
    );
  }
}

/// Real-time runtime telemetry snapshot from Patient landmark + OpenHands pipeline.
class RecognitionMetricsSnapshot {
  const RecognitionMetricsSnapshot({
    this.stage = 'idle',
    this.handsDetected,
    this.leftHandLandmarks,
    this.rightHandLandmarks,
    this.poseLandmarks,
    this.poseDetected,
    this.poseUpperBodyOk,
    this.landmarkCompletenessPct,
    this.handTrackingState,
    this.detectionSource,
    this.failureReason,
    this.qualityOk,
    this.processedFps,
    this.captureFps,
    this.frameAgeMs,
    this.brightness,
    this.blurScore,
    this.extractionLatencyMs,
    this.inferenceLatencyMs,
    this.bufferDepth,
    this.windowSize,
    this.windowFillPct,
    this.stabilityProgress,
    this.stablePredictionsCount,
    this.framesReceived,
    this.droppedFrames,
    this.frameWidth,
    this.frameHeight,
    this.orientationDeg,
    this.lastRawGloss,
    this.lastStableGloss,
    this.confidence,
    this.modelName,
    this.modelMode,
    this.ctcStatus = 'untrained_disabled',
    this.topPredictions = const [],
    this.skeletonOverlay,
    this.lastInferenceUtc,
    this.lastError,
  });

  final String stage;
  final int? handsDetected;
  final int? leftHandLandmarks;
  final int? rightHandLandmarks;
  final int? poseLandmarks;
  final bool? poseDetected;
  final bool? poseUpperBodyOk;
  final double? landmarkCompletenessPct;
  final String? handTrackingState;
  final String? detectionSource;
  final String? failureReason;
  final bool? qualityOk;
  final double? processedFps;
  final double? captureFps;
  final double? frameAgeMs;
  final double? brightness;
  final double? blurScore;
  final double? extractionLatencyMs;
  final double? inferenceLatencyMs;
  final int? bufferDepth;
  final int? windowSize;
  final double? windowFillPct;
  final String? stabilityProgress;
  final int? stablePredictionsCount;
  final int? framesReceived;
  final int? droppedFrames;
  final int? frameWidth;
  final int? frameHeight;
  final int? orientationDeg;
  final String? lastRawGloss;
  final String? lastStableGloss;
  final double? confidence;
  final String? modelName;
  final String? modelMode;
  final String ctcStatus;
  final List<Map<String, dynamic>> topPredictions;
  final Map<String, dynamic>? skeletonOverlay;
  final String? lastInferenceUtc;
  final String? lastError;

  factory RecognitionMetricsSnapshot.fromJson(Map<String, dynamic> json) {
    final backend = (json['backend'] as Map?)?.cast<String, dynamic>();
    final rawTop = (json['top_predictions'] as List?) ?? const [];
    final topList = rawTop
        .whereType<Map>()
        .map((m) => m.cast<String, dynamic>())
        .toList();
    final rawOverlay = json['skeleton_overlay'];
    final overlayMap = rawOverlay is Map ? rawOverlay.cast<String, dynamic>() : null;
    return RecognitionMetricsSnapshot(
      stage: (json['stage'] as String?) ??
          ((json['dropped_backpressure'] == true) ? 'collecting_window' : 'collecting_window'),
      handsDetected: (json['hands_detected'] as num?)?.toInt(),
      leftHandLandmarks: (json['left_hand_landmarks'] as num?)?.toInt(),
      rightHandLandmarks: (json['right_hand_landmarks'] as num?)?.toInt(),
      poseLandmarks: (json['pose_landmarks'] as num?)?.toInt(),
      poseDetected: json['pose_detected'] as bool?,
      poseUpperBodyOk: json['pose_upper_body_ok'] as bool?,
      landmarkCompletenessPct: (json['landmark_completeness_pct'] as num?)?.toDouble(),
      handTrackingState: json['hand_tracking_state'] as String?,
      detectionSource: json['detection_source'] as String?,
      failureReason: json['failure_reason'] as String?,
      qualityOk: json['quality_ok'] as bool?,
      processedFps: (json['processed_fps'] as num?)?.toDouble(),
      captureFps: (json['capture_fps'] as num?)?.toDouble(),
      frameAgeMs: (json['frame_age_ms'] as num?)?.toDouble(),
      brightness: (json['brightness'] as num?)?.toDouble(),
      blurScore: (json['blur_score'] as num?)?.toDouble(),
      extractionLatencyMs: (json['extraction_latency_ms'] as num?)?.toDouble(),
      inferenceLatencyMs: (json['inference_latency_ms'] as num?)?.toDouble(),
      bufferDepth: (json['buffer_depth'] as num?)?.toInt(),
      windowSize: (json['window_size'] as num?)?.toInt(),
      windowFillPct: (json['window_fill_pct'] as num?)?.toDouble(),
      stabilityProgress: json['stability_progress'] as String?,
      stablePredictionsCount: (json['stable_predictions_count'] as num?)?.toInt(),
      framesReceived: (json['frames_received'] as num?)?.toInt(),
      droppedFrames: (json['dropped_frames'] as num?)?.toInt() ??
          (json['frames_dropped_backpressure'] as num?)?.toInt(),
      frameWidth: (json['frame_width'] as num?)?.toInt(),
      frameHeight: (json['frame_height'] as num?)?.toInt(),
      orientationDeg: (json['orientation_deg'] as num?)?.toInt(),
      lastRawGloss: json['last_raw_gloss'] as String?,
      lastStableGloss: json['last_stable_gloss'] as String?,
      confidence: (json['confidence'] as num?)?.toDouble(),
      modelName: (json['model_name'] as String?) ??
          (backend?['backend_name'] as String?),
      modelMode: (json['model_mode'] as String?) ??
          (backend?['model_mode'] as String?),
      ctcStatus: (json['ctc_status'] as String?) ?? 'untrained_disabled',
      topPredictions: topList,
      skeletonOverlay: overlayMap,
      lastInferenceUtc: json['last_inference_utc'] as String?,
      lastError: json['last_error'] as String?,
    );
  }
}

/// DTO for Doctor-confirmed signed/fingerspelled broadcast events.
class DoctorSignedEvent {
  const DoctorSignedEvent({
    required this.messageId,
    required this.englishText,
    required this.playbackPlanJson,
    this.glossTokens = const [],
    this.hasFingerspelling = false,
    this.warnings = const [],
  });

  final String messageId;
  final String englishText;
  final Map<String, dynamic>? playbackPlanJson;
  final List<String> glossTokens;
  final bool hasFingerspelling;
  final List<String> warnings;
}

/// DTO for Sign Kit 3D avatar / WebView gloss playback.
class SigningAvatarCommand {
  const SigningAvatarCommand({
    required this.sourceText,
    required this.glossTokens,
    required this.dialect,
    required this.speedMultiplier,
    this.playbackPlanJson,
    this.hasFingerspelling = false,
    this.missingTokens = const [],
    this.messageId,
    this.warnings = const [],
  });

  final String sourceText;
  final List<String> glossTokens;
  final String dialect;
  final double speedMultiplier;
  final Map<String, dynamic>? playbackPlanJson;
  final bool hasFingerspelling;
  final List<String> missingTokens;
  final String? messageId;
  final List<String> warnings;
}

/// DTO for Patient touch-to-report pain events delivered over consultation WS.
class PatientPainReportEvent {
  const PatientPainReportEvent({
    required this.messageId,
    required this.bodyRegion,
    required this.bodyRegionLabel,
    required this.side,
    required this.symptom,
    required this.view,
    required this.transcriptText,
    required this.receivedAt,
    this.intensity,
    this.duration = '',
    this.note = '',
    this.regions = const [],
  });

  final String messageId;
  final String bodyRegion;
  final String bodyRegionLabel;
  final String side;
  final String symptom;
  final int? intensity;
  final String duration;
  final String view;
  final String note;
  final String transcriptText;
  final DateTime receivedAt;
  final List<Map<String, dynamic>> regions;

  factory PatientPainReportEvent.fromJson(
    Map<String, dynamic> json, {
    String? fallbackMessageId,
  }) {
    final rawRegions = (json['regions'] as List?) ?? const [];
    final regionMaps = rawRegions
        .whereType<Map>()
        .map((m) => m.cast<String, dynamic>())
        .toList();
    return PatientPainReportEvent(
      messageId: (json['message_id'] as String?) ?? fallbackMessageId ?? '',
      bodyRegion: (json['body_region'] as String?) ?? 'abdomen',
      bodyRegionLabel: (json['body_region_label'] as String?) ??
          ((json['body_region'] as String?) ?? 'Body Area')
              .replaceAll('_', ' '),
      side: (json['side'] as String?) ?? 'center',
      symptom: (json['symptom'] as String?) ?? 'pain',
      intensity: (json['intensity'] as num?)?.toInt(),
      duration: (json['duration'] as String?) ?? '',
      view: (json['view'] as String?) ?? 'front',
      note: (json['note'] as String?) ?? '',
      transcriptText: (json['transcript_text'] as String?) ?? '',
      receivedAt: DateTime.tryParse((json['timestamp_utc'] as String?) ?? '') ??
          DateTime.now(),
      regions: regionMaps,
    );
  }
}

/// Typed WebSocket contract for real-time Sign-to-Text recognition (FastAPI).
/// Never fabricates recognition when disconnected.
abstract class SignTranslationWebSocketClient {
  bool get isConnected;
  String get endpointUrl;
  Stream<SignRecognitionResult> get recognitionStream;
  Future<void> connect({
    required String callSessionId,
    required String dialect,
    required String authJwt,
  });
  Future<void> sendVideoLandmarkFrame(Map<String, dynamic> landmarkPayload);
  Future<void> disconnect();
}

/// Typed HTTP/WebView contract for Text/Speech -> 3D Signing Avatar (Sign Kit / FastAPI).
abstract class SigningAvatarGenerationService {
  bool get isConfigured;
  String get signKitEndpointUrl;
  Future<SigningAvatarCommand?> synthesizeSigningGloss({
    required String text,
    required String dialect,
    double speedMultiplier = 1.0,
  });
}

/// Typed FastAPI + RAG contract for Smart Care Memo extraction.
abstract class SmartMemoRagService {
  bool get isConfigured;
  Future<List<Map<String, dynamic>>> extractActionItems({
    required String callSessionId,
    required List<String> transcriptLines,
  });
}

/// Production-ready FastAPI AI/Sign-Kit gateway wired to Cedalion `/api/v1/ai/*`.
class FastApiAiGateway
    implements
        SignTranslationWebSocketClient,
        SigningAvatarGenerationService,
        SmartMemoRagService {
  FastApiAiGateway({
    required String httpBaseUrl,
    required String wsBaseUrl,
  })  : _httpBaseUrl = _trimTrailingSlash(httpBaseUrl.trim()),
        _wsBaseUrl = _trimTrailingSlash(wsBaseUrl.trim()),
        _dio = Dio(
          BaseOptions(
            baseUrl: _trimTrailingSlash(httpBaseUrl.trim()),
            connectTimeout: const Duration(seconds: 15),
            receiveTimeout: const Duration(seconds: 30),
          ),
        );

  static String _trimTrailingSlash(String s) =>
      s.endsWith('/') ? s.substring(0, s.length - 1) : s;

  final String _httpBaseUrl;
  final String _wsBaseUrl;
  final Dio _dio;
  final StreamController<SignRecognitionResult> _controller =
      StreamController<SignRecognitionResult>.broadcast();
  final StreamController<DoctorSignedEvent> _doctorSignedController =
      StreamController<DoctorSignedEvent>.broadcast();
  final StreamController<Map<String, dynamic>> _presenceController =
      StreamController<Map<String, dynamic>>.broadcast();
  final StreamController<Map<String, dynamic>> _mediaStateController =
      StreamController<Map<String, dynamic>>.broadcast();
  final StreamController<Map<String, dynamic>> _webrtcSignalController =
      StreamController<Map<String, dynamic>>.broadcast();
  final StreamController<bool> _wsStatusController =
      StreamController<bool>.broadcast();
  final StreamController<RecognitionMetricsSnapshot> _metricsController =
      StreamController<RecognitionMetricsSnapshot>.broadcast();
  final StreamController<PatientPainReportEvent> _painReportController =
      StreamController<PatientPainReportEvent>.broadcast();

  final Set<String> _seenMessageIds = <String>{};
  final List<String> _seenMessageOrder = <String>[];
  String? _activeConsultationId;

  CedalionWsChannel? _wsChannel;
  StreamSubscription<String>? _wsSub;
  bool _connected = false;

  @override
  bool get isConfigured => _httpBaseUrl.isNotEmpty;

  @override
  bool get isConnected => _connected && (_wsChannel?.isOpen ?? false);

  @override
  String get endpointUrl => _wsBaseUrl;

  @override
  String get signKitEndpointUrl => _httpBaseUrl;

  String get httpBaseUrl => _httpBaseUrl;

  @override
  Stream<SignRecognitionResult> get recognitionStream => _controller.stream;

  Stream<DoctorSignedEvent> get doctorSignedStream =>
      _doctorSignedController.stream;

  Stream<Map<String, dynamic>> get presenceStream =>
      _presenceController.stream;

  Stream<Map<String, dynamic>> get mediaStateStream =>
      _mediaStateController.stream;

  Stream<Map<String, dynamic>> get webrtcSignalStream =>
      _webrtcSignalController.stream;

  Stream<bool> get wsStatusStream => _wsStatusController.stream;

  Stream<RecognitionMetricsSnapshot> get metricsStream =>
      _metricsController.stream;

  Stream<PatientPainReportEvent> get painReportStream =>
      _painReportController.stream;

  String buildAvatarEmbedUrl({
    required String consultationId,
    required double speedMultiplier,
    String avatarId = 'ybot',
    bool clean = false,
  }) {
    if (_httpBaseUrl.isEmpty) return '';
    return Uri.parse('$_httpBaseUrl/api/v1/ai/signkit/avatar-embed')
        .replace(
          queryParameters: {
            'consultation_id': consultationId,
            'speed': speedMultiplier.toStringAsFixed(2),
            'avatar': avatarId,
            if (clean) 'clean': '1',
          },
        )
        .toString();
  }

  String buildConsultationWsUrl({
    required String consultationId,
    required String role,
    String? authJwt,
  }) {
    String rootWs = _wsBaseUrl;
    if (rootWs.isEmpty && _httpBaseUrl.isNotEmpty) {
      rootWs = _httpBaseUrl
          .replaceFirst('https://', 'wss://')
          .replaceFirst('http://', 'ws://');
    }
    if (rootWs.endsWith('/api/v1/ai/ws')) {
      rootWs = rootWs.substring(0, rootWs.length - '/api/v1/ai/ws'.length);
    } else if (rootWs.endsWith('/ws')) {
      rootWs = rootWs.substring(0, rootWs.length - '/ws'.length);
    }
    final qp = <String, String>{'role': role};
    if (authJwt != null && authJwt.trim().isNotEmpty) {
      qp['token'] = authJwt.trim();
    }
    return Uri.parse('$rootWs/api/v1/ai/ws/consultation/$consultationId')
        .replace(queryParameters: qp)
        .toString();
  }

  @override
  Future<void> connect({
    required String callSessionId,
    required String dialect,
    required String authJwt,
    String role = 'patient',
  }) async {
    await disconnect();
    if (_activeConsultationId != callSessionId) {
      _activeConsultationId = callSessionId;
      _seenMessageIds.clear();
      _seenMessageOrder.clear();
    }
    if (_wsBaseUrl.isEmpty && _httpBaseUrl.isEmpty) {
      throw StateError('FASTAPI_WS_URL / FASTAPI_BASE_URL is not configured.');
    }
    final url = buildConsultationWsUrl(
      consultationId: callSessionId,
      role: role,
      authJwt: authJwt,
    );
    _wsChannel = await connectCedalionWs(url);
    _connected = true;
    _wsStatusController.add(true);
    _wsSub = _wsChannel!.messages.listen(
      _handleWsMessage,
      onError: (_) {
        _connected = false;
        _wsStatusController.add(false);
      },
      onDone: () {
        _connected = false;
        _wsStatusController.add(false);
      },
    );
  }

  void handleRawWsMessage(String raw) => _handleWsMessage(raw);

  bool _markMessageUnseen(String messageId) {
    if (messageId.isEmpty) return true;
    if (_seenMessageIds.contains(messageId)) return false;
    _seenMessageIds.add(messageId);
    _seenMessageOrder.add(messageId);
    if (_seenMessageOrder.length > 500) {
      final evicted = _seenMessageOrder.removeAt(0);
      _seenMessageIds.remove(evicted);
    }
    return true;
  }

  void _emitConsultationRecord(Map<String, dynamic> msg) {
    final msgId = (msg['message_id'] as String?) ?? '';
    if (!_markMessageUnseen(msgId)) return;

    final eventKind = (msg['event_kind'] as String?) ?? '';
    final sourceRole = (msg['sender_role'] as String?) ??
        (msg['source_role'] as String?) ??
        '';
    final payload = (msg['payload'] as Map?)?.cast<String, dynamic>() ?? msg;

    if (eventKind == 'patient_pain_report') {
      _painReportController.add(
        PatientPainReportEvent.fromJson(payload, fallbackMessageId: msgId),
      );
      return;
    }

    if (eventKind == 'patient_recognition' || sourceRole == 'patient') {
      final enriched = <String, dynamic>{
        ...payload,
        if (msgId.isNotEmpty) 'message_id': msgId,
      };
      _controller.add(SignRecognitionResult.fromJson(enriched));
    } else if (eventKind == 'doctor_signed_response' ||
        sourceRole == 'doctor') {
      final dp = (msg['doctor_payload'] as Map?)?.cast<String, dynamic>() ??
          payload;
      final plan = (dp['playback_plan'] as Map?)?.cast<String, dynamic>();
      final steps = (plan?['steps'] as List?) ?? const [];
      final hasSpell = steps.any(
        (s) =>
            s is Map &&
            s['step_kind'] == 'alphabet' &&
            s['available'] == true,
      );
      final english = (dp['transcript'] as String?) ??
          (dp['english_text'] as String?) ??
          (msg['english_text'] as String?) ??
          '';
      _doctorSignedController.add(
        DoctorSignedEvent(
          messageId: msgId,
          englishText: english,
          playbackPlanJson: plan,
          glossTokens: List<String>.from(
            (dp['isl_glosses'] as List?) ?? const [],
          ),
          hasFingerspelling: hasSpell,
          warnings: List<String>.from((dp['warnings'] as List?) ?? const []),
        ),
      );
    }
  }

  void _handleWsMessage(String raw) {
    try {
      final map = (jsonDecode(raw) as Map).cast<String, dynamic>();
      final type = map['type'] as String? ?? '';
      if (type == 'consultation_message') {
        final msg = (map['message'] as Map?)?.cast<String, dynamic>() ?? {};
        _emitConsultationRecord(msg);
      } else if (type == 'partial_recognition') {
        _controller.add(SignRecognitionResult.fromJson(map, isPartial: true));
      } else if (type == 'uncertainty_confirmation') {
        final gloss = map['recognized_sign'] as String?;
        _controller.add(
          SignRecognitionResult(
            text: (map['clarification_prompt'] as String?) ??
                (gloss != null
                    ? 'Uncertain isolated sign: $gloss (confirm?)'
                    : 'Uncertain sign prediction; please repeat clearly.'),
            confidence: (map['confidence'] as num?)?.toDouble() ?? 0.0,
            dialect: 'ISL',
            receivedAt: DateTime.now(),
            needsConfirmation: true,
            glossSequence: gloss != null ? [gloss] : const [],
            clarificationPrompt: map['clarification_prompt'] as String?,
            isPartial: true,
            isStable: false,
          ),
        );
      } else if (type == 'recognition_status' || type == 'patient_frame_ack') {
        _metricsController.add(RecognitionMetricsSnapshot.fromJson(map));
      } else if (type == 'room_sync') {
        _presenceController.add(map);
        final history = (map['history'] as List?) ?? const [];
        for (final item in history) {
          if (item is Map) {
            _emitConsultationRecord(item.cast<String, dynamic>());
          }
        }
      } else if (type == 'consultation_reset') {
        _seenMessageIds.clear();
        _seenMessageOrder.clear();
        _presenceController.add(map);
      } else if (type == 'presence_update') {
        _presenceController.add(map);
      } else if (type == 'media_state') {
        _mediaStateController.add(map);
        _webrtcSignalController.add(map);
      } else if (type == 'webrtc_ready' ||
          type == 'webrtc_offer' ||
          type == 'webrtc_answer' ||
          type == 'webrtc_ice' ||
          type == 'webrtc_hangup') {
        _webrtcSignalController.add(map);
      }
    } catch (_) {}
  }

  Future<bool> sendConsultationEvent(Map<String, dynamic> event) async {
    final ch = _wsChannel;
    if (ch == null || !ch.isOpen) return false;
    ch.send(jsonEncode(event));
    return true;
  }

  Future<bool> sendVideoFrameB64({
    required String imageB64,
    required int timestampMs,
    required int frameIndex,
    double? captureFps,
    bool? mirroredPreview,
    bool debug = false,
  }) {
    return sendConsultationEvent({
      'type': 'video_frame',
      'image_b64': imageB64,
      'timestamp_ms': timestampMs,
      'frame_index': frameIndex,
      'capture_fps': ?captureFps,
      'mirrored_preview': ?mirroredPreview,
      if (debug) 'debug': true,
    });
  }

  Future<bool> sendDeveloperDebugMode(bool enabled) {
    return sendConsultationEvent({
      'type': 'developer_debug_mode',
      'enabled': enabled,
    });
  }

  String? get activeConsultationId => _activeConsultationId;

  Future<bool> sendPainReport({
    required String messageId,
    required String bodyRegion,
    required String bodyRegionLabel,
    required String side,
    required String view,
    required String symptom,
    int? intensity,
    String duration = '',
    String note = '',
    List<Map<String, dynamic>> regions = const [],
  }) {
    return sendConsultationEvent({
      'type': 'patient_pain_report',
      'message_id': messageId,
      'body_region': bodyRegion,
      'body_region_label': bodyRegionLabel,
      'side': side,
      'view': view,
      'symptom': symptom,
      'intensity': ?intensity,
      if (duration.isNotEmpty) 'duration': duration,
      'note': note,
      'regions': regions,
      'confirmed': true,
    });
  }

  Future<bool> submitPainReportHttp({
    required String callSessionId,
    required String messageId,
    required String bodyRegion,
    required String bodyRegionLabel,
    required String side,
    required String view,
    required String symptom,
    int? intensity,
    String duration = '',
    String note = '',
    List<Map<String, dynamic>> regions = const [],
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty) return false;
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/ai/demo/consultation/$callSessionId/pain-report',
        data: {
          'message_id': messageId,
          'body_region': bodyRegion,
          'body_region_label': bodyRegionLabel,
          'side': side,
          'view': view,
          'symptom': symptom,
          'intensity': ?intensity,
          'duration': duration,
          'note': note,
          'regions': regions,
          'confirmed': true,
        },
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      return res.data?['accepted'] == true;
    } catch (_) {
      return false;
    }
  }

  Future<List<Map<String, dynamic>>> fetchPatientReminders({
    required String patientId,
    String? consultationId,
    bool approvedOnly = true,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || patientId.isEmpty) return const [];
    final res = await _dio.get<List<dynamic>>(
      '/api/v1/agents/reminders',
      queryParameters: {
        'patient_id': patientId,
        if (consultationId != null && consultationId.trim().isNotEmpty)
          'consultation_id': consultationId.trim(),
        'approved_only': approvedOnly,
      },
      options: Options(headers: _authHeaders(authJwt)),
    );
    return (res.data ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
  }

  Future<List<Map<String, dynamic>>> fetchPatientFollowups({
    required String patientId,
    String? consultationId,
    bool approvedOnly = true,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || patientId.isEmpty) return const [];
    final res = await _dio.get<List<dynamic>>(
      '/api/v1/agents/followups',
      queryParameters: {
        'patient_id': patientId,
        if (consultationId != null && consultationId.trim().isNotEmpty)
          'consultation_id': consultationId.trim(),
        'approved_only': approvedOnly,
      },
      options: Options(headers: _authHeaders(authJwt)),
    );
    return (res.data ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
  }

  Future<Map<String, dynamic>?> approveAgentRun({
    required String runId,
    required String doctorId,
    bool approveReminders = true,
    bool approveFollowups = true,
    bool approveMemo = true,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || runId.isEmpty) return null;
    final res = await _dio.post<Map<String, dynamic>>(
      '/api/v1/agents/runs/$runId/approve',
      data: {
        'doctor_id': doctorId,
        'approve_reminders': approveReminders,
        'approve_followups': approveFollowups,
        'approve_memo': approveMemo,
      },
      options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
    );
    return res.data;
  }

  /// Formats FastAPI validation (422) and Dio timeout/network errors cleanly
  /// without exposing raw exception URLs or internal stack details.
  static String formatApiError(Object error) {
    if (error is ArgumentError) {
      return 'Invalid request: ${error.message}';
    }
    if (error is DioException) {
      if (error.type == DioExceptionType.connectionTimeout) {
        return 'Connection to AI backend timed out. Verify the backend is running and reachable.';
      }
      if (error.type == DioExceptionType.sendTimeout ||
          error.type == DioExceptionType.receiveTimeout) {
        return 'AI assistant took too long to respond. Please retry in a moment.';
      }
      if (error.type == DioExceptionType.connectionError) {
        return 'Cannot reach AI backend. Check network connectivity and server status.';
      }
      final status = error.response?.statusCode;
      final data = error.response?.data;
      if (status == 422 && data is Map) {
        final errors = <String>[];
        final details = data['details'];
        if (details is Map && details['errors'] is List) {
          for (final item in details['errors'] as List) {
            if (item is Map) {
              final loc = item['loc'] is List
                  ? (item['loc'] as List).join('.')
                  : '';
              final msg = (item['msg'] ?? '').toString().trim();
              if (msg.isNotEmpty) {
                errors.add(loc.isNotEmpty ? '$loc: $msg' : msg);
              }
            }
          }
        } else if (data['detail'] is List) {
          for (final item in data['detail'] as List) {
            if (item is Map) {
              final loc = item['loc'] is List
                  ? (item['loc'] as List).join('.')
                  : '';
              final msg = (item['msg'] ?? '').toString().trim();
              if (msg.isNotEmpty) {
                errors.add(loc.isNotEmpty ? '$loc: $msg' : msg);
              }
            }
          }
        }
        if (errors.isNotEmpty) {
          return 'Validation error (422): ${errors.join('; ')}';
        }
        final topMsg = (data['message'] ?? '').toString().trim();
        if (topMsg.isNotEmpty) return 'Validation error (422): $topMsg';
      }
      if (status != null) {
        if (data is Map) {
          final topMsg = (data['message'] ?? data['detail'] ?? '')
              .toString()
              .trim();
          if (topMsg.isNotEmpty) return 'AI backend error ($status): $topMsg';
        }
        return 'AI backend returned HTTP $status.';
      }
      return 'AI backend request failed.';
    }
    return error.toString();
  }

  Future<Map<String, dynamic>?> processConsultationWithAgent({
    required String consultationId,
    required String patientId,
    required String doctorId,
    required List<Map<String, dynamic>> transcriptSegments,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty) return null;
    if (consultationId.trim().isEmpty) {
      throw ArgumentError('consultation_id is required.');
    }
    if (patientId.trim().isEmpty) {
      throw ArgumentError('patient_id is required.');
    }
    if (doctorId.trim().isEmpty) {
      throw ArgumentError('doctor_id is required.');
    }
    if (transcriptSegments.isEmpty) {
      throw ArgumentError('At least one transcript segment is required.');
    }
    final res = await _dio.post<Map<String, dynamic>>(
      '/api/v1/agents/process-consultation',
      data: {
        'consultation_id': consultationId.trim(),
        'patient_id': patientId.trim(),
        'doctor_id': doctorId.trim(),
        'segments': transcriptSegments,
      },
      options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 60),
      ),
    );
    return res.data;
  }

  Future<Map<String, dynamic>?> fetchDemoRecognitionMode({
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty) return null;
    try {
      final res = await _dio.get<Map<String, dynamic>>(
        '/api/v1/ai/demo/recognition-mode',
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      return res.data;
    } catch (_) {
      return null;
    }
  }

  Future<Map<String, dynamic>?> fetchConsultationState({
    required String callSessionId,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || callSessionId.isEmpty) return null;
    try {
      final res = await _dio.get<Map<String, dynamic>>(
        '/api/v1/ai/demo/consultation/$callSessionId/state',
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      return res.data;
    } catch (_) {
      return null;
    }
  }

  Future<bool> sendDoctorTextWs({
    required String text,
    String? messageId,
    String sourceMode = 'typed',
    String fallbackMode = 'english_fingerspelling',
  }) {
    return sendConsultationEvent({
      'type': 'doctor_text_send',
      'text': text,
      'message_id': ?messageId,
      'source_mode': sourceMode,
      'fallback_mode': fallbackMode,
      'avatar_id': 'ybot',
    });
  }

  Future<bool> finalizePatientStream({String? messageId}) {
    return sendConsultationEvent({
      'type': 'patient_stream_stop',
      if (messageId != null && messageId.isNotEmpty) 'message_id': messageId,
    });
  }

  @override
  Future<void> sendVideoLandmarkFrame(
    Map<String, dynamic> landmarkPayload,
  ) async {
    await sendConsultationEvent({
      'type': 'landmark_frame',
      'frame': landmarkPayload,
    });
  }

  @override
  Future<void> disconnect() async {
    _connected = false;
    _wsStatusController.add(false);
    await _wsSub?.cancel();
    _wsSub = null;
    try {
      await _wsChannel?.close();
    } catch (_) {}
    _wsChannel = null;
  }

  Map<String, String>? _authHeaders(String? authJwt) {
    if (authJwt == null || authJwt.trim().isEmpty) return null;
    return {'Authorization': 'Bearer ${authJwt.trim()}'};
  }

  @override
  Future<SigningAvatarCommand?> synthesizeSigningGloss({
    required String text,
    required String dialect,
    double speedMultiplier = 1.0,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || text.trim().isEmpty) return null;
    final clampedSpeed = (0.12 * speedMultiplier).clamp(0.05, 0.50);
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/ai/signkit/phrase-fingerspell',
        data: {
          'text': text.trim(),
          'avatar_id': 'ybot',
          'speed': clampedSpeed,
          'pause_ms': 450,
          'letter_pause_ms': 200,
        },
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      final data = res.data;
      if (data == null) return null;
      final steps = (data['steps'] as List?) ?? const [];
      final hasFingerspelling = steps.any(
        (s) => s is Map && s['step_kind'] == 'alphabet' && s['available'] == true,
      );
      return SigningAvatarCommand(
        sourceText: text,
        glossTokens: List<String>.from((data['glosses'] as List?) ?? const []),
        dialect: dialect,
        speedMultiplier: speedMultiplier,
        playbackPlanJson: data,
        hasFingerspelling: hasFingerspelling,
        missingTokens: List<String>.from(
          (data['missing_glosses'] as List?) ?? const [],
        ),
      );
    } catch (_) {
      return null;
    }
  }

  /// Reuses the working demo's patient-recognition broadcast endpoint so
  /// confirmed patient ISL sentences are delivered in real time over the
  /// consultation WebSocket room to the doctor.
  Future<bool> broadcastPatientRecognition({
    required String consultationId,
    required String messageId,
    required String clinicalEnglish,
    List<String> keywords = const [],
    double confidence = 1.0,
    bool needsConfirmation = false,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty ||
        consultationId.trim().isEmpty ||
        clinicalEnglish.trim().isEmpty) {
      return false;
    }
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/ai/demo/consultation/${Uri.encodeComponent(consultationId)}/patient-recognition',
        data: {
          'message_id': messageId.trim().length > 64
              ? messageId.trim().substring(0, 64)
              : messageId.trim(),
          'recognized_sign': keywords.isNotEmpty ? keywords.join(' ') : null,
          'confidence': confidence.clamp(0.0, 1.0),
          'confidence_level': confidence >= 0.8
              ? 'high'
              : (confidence >= 0.55 ? 'medium' : 'low'),
          'clinical_mapping_status': 'patient_confirmed',
          'clinical_english': clinicalEnglish.trim(),
          'needs_confirmation': needsConfirmation,
          'backend': 'sign_ds_isolated_p1_to_p2',
        },
        options: Options(
          headers: _authHeaders(authJwt),
          sendTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(seconds: 20),
        ),
      );
      return res.statusCode != null &&
          res.statusCode! >= 200 &&
          res.statusCode! < 300;
    } catch (_) {
      return false;
    }
  }

  /// Immediately triggers a high-priority FCM incoming-call push on the
  /// backend so the patient's phone rings without waiting for WebRTC setup.
  Future<bool> sendIncomingCallPush({
    required String targetUserId,
    required String callId,
    String? consultationId,
    String callType = 'incoming_call',
    String callerLabel = 'Cedalion Doctor Call',
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty ||
        targetUserId.trim().isEmpty ||
        callId.trim().isEmpty) {
      return false;
    }
    final sw = Stopwatch()..start();
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/ai/notifications/fcm/send-incoming-call',
        data: {
          'target_user_id': targetUserId.trim(),
          'call_id': callId.trim(),
          'consultation_id': (consultationId ?? callId).trim(),
          'call_type': callType,
          'caller_label': callerLabel.trim().isNotEmpty
              ? callerLabel.trim()
              : 'Cedalion Doctor Call',
        },
        options: Options(
          headers: _authHeaders(authJwt),
          sendTimeout: const Duration(seconds: 6),
          receiveTimeout: const Duration(seconds: 8),
        ),
      );
      sw.stop();
      debugPrint(
        '[CedalionFCM] sendIncomingCallPush call_id=$callId '
        'status=${res.statusCode} elapsed_ms=${sw.elapsedMilliseconds}',
      );
      return res.statusCode != null &&
          res.statusCode! >= 200 &&
          res.statusCode! < 300;
    } catch (e) {
      sw.stop();
      debugPrint(
        '[CedalionFCM] sendIncomingCallPush failed call_id=$callId '
        'elapsed_ms=${sw.elapsedMilliseconds}: $e',
      );
      return false;
    }
  }

  Future<bool> confirmAndBroadcastDoctorResponse({
    required String consultationId,
    required String text,
    String sourceMode = 'typed',
    double? sttConfidence,
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || text.trim().isEmpty) return false;
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/ai/demo/consultation/$consultationId/doctor-response',
        data: {
          'text': text.trim(),
          'source_mode': sourceMode,
          'stt_confidence': sttConfidence,
          'doctor_confirmed': true,
          'fallback_mode': 'english_fingerspelling',
          'avatar_id': 'ybot',
        },
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      return res.statusCode != null &&
          res.statusCode! >= 200 &&
          res.statusCode! < 300;
    } catch (_) {
      return false;
    }
  }

  Future<String?> transcribeDoctorAudio({
    required List<int> audioBytes,
    String filename = 'doctor_speech.wav',
    String? authJwt,
  }) async {
    if (_httpBaseUrl.isEmpty || audioBytes.isEmpty) return null;
    try {
      final form = FormData.fromMap({
        'audio': MultipartFile.fromBytes(audioBytes, filename: filename),
      });
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/ai/speech/transcribe',
        data: form,
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      return res.data?['transcript'] as String?;
    } catch (_) {
      return null;
    }
  }

  Future<List<Map<String, dynamic>>> fetchIceConfig({String? authJwt}) async {
    if (_httpBaseUrl.isEmpty) return const [];
    try {
      final res = await _dio.get<Map<String, dynamic>>(
        '/api/v1/ai/webrtc/ice-config',
        options: Options(
        headers: _authHeaders(authJwt),
        sendTimeout: const Duration(seconds: 30),
        receiveTimeout: const Duration(seconds: 45),
      ),
      );
      return List<Map<String, dynamic>>.from(
        (res.data?['ice_servers'] as List?) ?? const [],
      );
    } catch (_) {
      return const [];
    }
  }

  @override
  Future<List<Map<String, dynamic>>> extractActionItems({
    required String callSessionId,
    required List<String> transcriptLines,
  }) async {
    if (_httpBaseUrl.isEmpty) return const [];
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/memos/extract',
        data: {
          'call_session_id': callSessionId,
          'transcript': transcriptLines,
        },
      );
      return List<Map<String, dynamic>>.from(
        (res.data?['items'] as List?) ?? const [],
      );
    } catch (_) {
      return const [];
    }
  }
}
