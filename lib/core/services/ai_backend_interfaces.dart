import 'dart:async';
import 'dart:convert';
import 'package:dio/dio.dart';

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
  });

  final String text;
  final double confidence;
  final String dialect;
  final DateTime receivedAt;
  final bool needsConfirmation;
  final List<String> glossSequence;
  final String? clarificationPrompt;
  final bool isPartial;

  factory SignRecognitionResult.fromJson(
    Map<String, dynamic> json, {
    bool isPartial = false,
  }) {
    final english = (json['clinical_english'] as String?) ??
        (json['english_text'] as String?) ??
        (json['text'] as String?) ??
        '';
    final glosses = List<String>.from(
      (json['gloss_sequence'] as List?) ??
          (json['isl_glosses'] as List?) ??
          const [],
    );
    return SignRecognitionResult(
      text: english.isNotEmpty ? english : glosses.join(' '),
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      dialect: (json['dialect'] as String?) ?? 'ISL',
      receivedAt: DateTime.now(),
      needsConfirmation: (json['needs_confirmation'] as bool?) ?? false,
      glossSequence: glosses,
      clarificationPrompt: json['clarification_prompt'] as String?,
      isPartial: isPartial,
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
  });

  final String messageId;
  final String englishText;
  final Map<String, dynamic>? playbackPlanJson;
  final List<String> glossTokens;
  final bool hasFingerspelling;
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
  });

  final String sourceText;
  final List<String> glossTokens;
  final String dialect;
  final double speedMultiplier;
  final Map<String, dynamic>? playbackPlanJson;
  final bool hasFingerspelling;
  final List<String> missingTokens;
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
            connectTimeout: const Duration(seconds: 8),
            receiveTimeout: const Duration(seconds: 15),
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

  String buildAvatarEmbedUrl({
    required String consultationId,
    required double speedMultiplier,
    String avatarId = 'ybot',
  }) {
    if (_httpBaseUrl.isEmpty) return '';
    return Uri.parse('$_httpBaseUrl/api/v1/ai/signkit/avatar-embed')
        .replace(
          queryParameters: {
            'consultation_id': consultationId,
            'speed': speedMultiplier.toStringAsFixed(2),
            'avatar': avatarId,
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
    _wsSub = _wsChannel!.messages.listen(
      _handleWsMessage,
      onError: (_) => _connected = false,
      onDone: () => _connected = false,
    );
  }

  void _handleWsMessage(String raw) {
    try {
      final map = (jsonDecode(raw) as Map).cast<String, dynamic>();
      final type = map['type'] as String? ?? '';
      if (type == 'consultation_message') {
        final msg = (map['message'] as Map?)?.cast<String, dynamic>() ?? {};
        final sourceRole = msg['source_role'] as String?;
        if (sourceRole == 'patient') {
          _controller.add(SignRecognitionResult.fromJson(msg));
        } else if (sourceRole == 'doctor') {
          final dp = (msg['doctor_payload'] as Map?)?.cast<String, dynamic>();
          final plan = (dp?['playback_plan'] as Map?)?.cast<String, dynamic>();
          final steps = (plan?['steps'] as List?) ?? const [];
          final hasSpell = steps.any(
            (s) => s is Map && s['step_kind'] == 'alphabet' && s['available'] == true,
          );
          _doctorSignedController.add(
            DoctorSignedEvent(
              messageId: (msg['message_id'] as String?) ?? '',
              englishText: (msg['english_text'] as String?) ?? '',
              playbackPlanJson: plan,
              glossTokens: List<String>.from(
                (dp?['isl_glosses'] as List?) ?? const [],
              ),
              hasFingerspelling: hasSpell,
            ),
          );
        }
      } else if (type == 'partial_recognition') {
        _controller.add(SignRecognitionResult.fromJson(map, isPartial: true));
      } else if (type == 'presence_update' || type == 'room_sync') {
        _presenceController.add(map);
      } else if (type == 'media_state') {
        _mediaStateController.add(map);
      }
    } catch (_) {}
  }

  Future<bool> sendConsultationEvent(Map<String, dynamic> event) async {
    final ch = _wsChannel;
    if (ch == null || !ch.isOpen) return false;
    ch.send(jsonEncode(event));
    return true;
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
        options: Options(headers: _authHeaders(authJwt)),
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
        options: Options(headers: _authHeaders(authJwt)),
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
        options: Options(headers: _authHeaders(authJwt)),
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
        options: Options(headers: _authHeaders(authJwt)),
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
