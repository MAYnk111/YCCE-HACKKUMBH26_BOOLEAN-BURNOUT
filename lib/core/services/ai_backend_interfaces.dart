import 'dart:async';
import 'package:dio/dio.dart';

/// DTO emitted by the AI team's FastAPI / WebSocket sign-to-text pipeline.
class SignRecognitionResult {
  const SignRecognitionResult({
    required this.text,
    required this.confidence,
    required this.dialect,
    required this.receivedAt,
  });

  final String text;
  final double confidence;
  final String dialect;
  final DateTime receivedAt;

  factory SignRecognitionResult.fromJson(Map<String, dynamic> json) {
    return SignRecognitionResult(
      text: (json['text'] as String?) ?? '',
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      dialect: (json['dialect'] as String?) ?? 'ISL',
      receivedAt: DateTime.now(),
    );
  }
}

/// DTO for Sign Kit 3D avatar / WebView gloss playback.
class SigningAvatarCommand {
  const SigningAvatarCommand({
    required this.sourceText,
    required this.glossTokens,
    required this.dialect,
    required this.speedMultiplier,
  });

  final String sourceText;
  final List<String> glossTokens;
  final String dialect;
  final double speedMultiplier;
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

/// Unconfigured FastAPI integration stub that reports honest disconnected state
/// until the AI team's FastAPI service URL is provided.
class FastApiAiGateway
    implements
        SignTranslationWebSocketClient,
        SigningAvatarGenerationService,
        SmartMemoRagService {
  FastApiAiGateway({
    required String httpBaseUrl,
    required String wsBaseUrl,
  })  : _httpBaseUrl = httpBaseUrl.trim(),
        _wsBaseUrl = wsBaseUrl.trim(),
        _dio = Dio(
          BaseOptions(
            baseUrl: httpBaseUrl.trim(),
            connectTimeout: const Duration(seconds: 8),
            receiveTimeout: const Duration(seconds: 15),
          ),
        );

  final String _httpBaseUrl;
  final String _wsBaseUrl;
  final Dio _dio;
  final StreamController<SignRecognitionResult> _controller =
      StreamController<SignRecognitionResult>.broadcast();
  bool _connected = false;

  @override
  bool get isConfigured =>
      _httpBaseUrl.isNotEmpty && !_httpBaseUrl.contains('localhost');

  @override
  bool get isConnected => _connected;

  @override
  String get endpointUrl => _wsBaseUrl;

  @override
  String get signKitEndpointUrl => _httpBaseUrl;

  @override
  Stream<SignRecognitionResult> get recognitionStream => _controller.stream;

  @override
  Future<void> connect({
    required String callSessionId,
    required String dialect,
    required String authJwt,
  }) async {
    if (_wsBaseUrl.isEmpty) {
      throw StateError('FASTAPI_WS_URL is not configured.');
    }
    // Ready for WebSocketChannel handshake with FastAPI `/ws/sign-translate`.
    _connected = false;
  }

  @override
  Future<void> sendVideoLandmarkFrame(Map<String, dynamic> landmarkPayload) async {
    if (!_connected) return;
  }

  @override
  Future<void> disconnect() async {
    _connected = false;
  }

  @override
  Future<SigningAvatarCommand?> synthesizeSigningGloss({
    required String text,
    required String dialect,
    double speedMultiplier = 1.0,
  }) async {
    if (_httpBaseUrl.isEmpty) return null;
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/api/v1/sign/gloss',
        data: {
          'text': text,
          'dialect': dialect,
          'speed': speedMultiplier,
        },
      );
      final data = res.data;
      if (data == null) return null;
      return SigningAvatarCommand(
        sourceText: text,
        glossTokens: List<String>.from((data['gloss_tokens'] as List?) ?? []),
        dialect: dialect,
        speedMultiplier: speedMultiplier,
      );
    } catch (_) {
      return null;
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
