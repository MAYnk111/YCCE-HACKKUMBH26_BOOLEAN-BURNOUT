import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'env_loader_stub.dart' if (dart.library.io) 'env_loader_io.dart';

/// Runtime environment configuration for Supabase, TURN, Demo Mode, and FastAPI AI services.
/// Web-safe: uses conditional import so `dart:io` is never compiled into Web builds.
class AppEnv {
  AppEnv._({
    required this.supabaseUrl,
    required this.supabasePublishableKey,
    this.hackathonDemoMode = false,
    this.demoRecognition = false,
    this.turnServerUrl = '',
    this.turnUsername = '',
    this.turnCredential = '',
    this.fastApiBaseUrl = '',
    this.fastApiWsUrl = '',
  });

  final String supabaseUrl;
  final String supabasePublishableKey;
  final bool hackathonDemoMode;
  final bool demoRecognition;
  final String turnServerUrl;
  final String turnUsername;
  final String turnCredential;
  final String fastApiBaseUrl;
  final String fastApiWsUrl;

  bool get isSupabaseConfigured =>
      supabaseUrl.trim().isNotEmpty &&
      supabasePublishableKey.trim().isNotEmpty;

  bool get hasTurnConfigured => turnServerUrl.trim().isNotEmpty;

  static const String _defineSupabaseUrl =
      String.fromEnvironment('SUPABASE_URL');
  static const String _defineSupabaseKey =
      String.fromEnvironment('SUPABASE_PUBLISHABLE_KEY');
  static const String _defineDemoMode =
      String.fromEnvironment('HACKATHON_DEMO_MODE');
  static const String _defineDemoRecognition =
      String.fromEnvironment('CEDALION_DEMO_RECOGNITION');
  static const String _defineTurnUrl =
      String.fromEnvironment('TURN_SERVER_URL');
  static const String _defineTurnUser =
      String.fromEnvironment('TURN_USERNAME');
  static const String _defineTurnCred =
      String.fromEnvironment('TURN_CREDENTIAL');
  static const String _defineFastApiHttp =
      String.fromEnvironment('FASTAPI_BASE_URL');
  static const String _defineFastApiWs =
      String.fromEnvironment('FASTAPI_WS_URL');

  static AppEnv? _instance;
  static AppEnv get instance => _instance ??= AppEnv._(
        supabaseUrl: _defineSupabaseUrl,
        supabasePublishableKey: _defineSupabaseKey,
        hackathonDemoMode: _defineDemoMode.toLowerCase() == 'true',
        demoRecognition: _defineDemoRecognition.toLowerCase() == 'true',
        turnServerUrl: _defineTurnUrl,
        turnUsername: _defineTurnUser,
        turnCredential: _defineTurnCred,
        fastApiBaseUrl: _defineFastApiHttp,
        fastApiWsUrl: _defineFastApiWs,
      );

  /// Normalizes a Supabase project URL to its root origin (no trailing slash,
  /// no surrounding quotes, and no accidental `/auth/v1` or `/rest/v1` suffix
  /// that would cause double-path HTTP 404 responses in GoTrue).
  static String normalizeSupabaseUrl(String raw) {
    var cleaned = raw.trim();
    if ((cleaned.startsWith('"') && cleaned.endsWith('"')) ||
        (cleaned.startsWith("'") && cleaned.endsWith("'"))) {
      cleaned = cleaned.substring(1, cleaned.length - 1).trim();
    }
    while (cleaned.endsWith('/')) {
      cleaned = cleaned.substring(0, cleaned.length - 1);
    }
    for (final suffix in const ['/auth/v1', '/rest/v1', '/storage/v1']) {
      if (cleaned.toLowerCase().endsWith(suffix)) {
        cleaned = cleaned.substring(0, cleaned.length - suffix.length);
      }
    }
    while (cleaned.endsWith('/')) {
      cleaned = cleaned.substring(0, cleaned.length - 1);
    }
    return cleaned;
  }

  static Future<AppEnv> load() async {
    String url = _defineSupabaseUrl;
    String key = _defineSupabaseKey;
    String demoRaw = _defineDemoMode;
    String demoRecogRaw = _defineDemoRecognition;
    String turnUrl = _defineTurnUrl;
    String turnUser = _defineTurnUser;
    String turnCred = _defineTurnCred;
    String fastHttp = _defineFastApiHttp;
    String fastWs = _defineFastApiWs;

    if (!kIsWeb && (url.isEmpty || key.isEmpty || demoRaw.isEmpty)) {
      final envMap = await loadLocalEnvMap();
      url = url.isEmpty ? (envMap['SUPABASE_URL'] ?? '') : url;
      key = key.isEmpty ? (envMap['SUPABASE_PUBLISHABLE_KEY'] ?? '') : key;
      demoRaw =
          demoRaw.isEmpty ? (envMap['HACKATHON_DEMO_MODE'] ?? '') : demoRaw;
      demoRecogRaw = demoRecogRaw.isEmpty
          ? (envMap['CEDALION_DEMO_RECOGNITION'] ?? '')
          : demoRecogRaw;
      turnUrl = turnUrl.isEmpty ? (envMap['TURN_SERVER_URL'] ?? '') : turnUrl;
      turnUser = turnUser.isEmpty ? (envMap['TURN_USERNAME'] ?? '') : turnUser;
      turnCred = turnCred.isEmpty ? (envMap['TURN_CREDENTIAL'] ?? '') : turnCred;
      fastHttp =
          fastHttp.isEmpty ? (envMap['FASTAPI_BASE_URL'] ?? '') : fastHttp;
      fastWs = fastWs.isEmpty ? (envMap['FASTAPI_WS_URL'] ?? '') : fastWs;
    }

    // Safe runtime fallback for Chrome & Android when --dart-define-from-file=.env
    // was omitted: fetch ONLY public Supabase URL + publishable/anon key from backend.
    if (url.trim().isEmpty || key.trim().isEmpty) {
      final candidateBase =
          fastHttp.trim().isNotEmpty ? fastHttp.trim() : 'http://127.0.0.1:18769';
      try {
        final dio = Dio(
          BaseOptions(
            connectTimeout: const Duration(seconds: 4),
            receiveTimeout: const Duration(seconds: 4),
          ),
        );
        final res = await dio.get('$candidateBase/api/v1/ai/public-config');
        if (res.data is Map) {
          final map = Map<String, dynamic>.from(res.data as Map);
          final pubUrl = (map['supabase_url'] ?? '').toString().trim();
          final pubKey =
              (map['supabase_publishable_key'] ?? '').toString().trim();
          if (url.trim().isEmpty && pubUrl.isNotEmpty) url = pubUrl;
          if (key.trim().isEmpty && pubKey.isNotEmpty) key = pubKey;
        }
      } catch (e) {
        debugPrint('AppEnv public-config fallback unavailable: $e');
      }
    }

    _instance = AppEnv._(
      supabaseUrl: normalizeSupabaseUrl(url),
      supabasePublishableKey: key.trim(),
      hackathonDemoMode: demoRaw.trim().toLowerCase() == 'true',
      demoRecognition: demoRecogRaw.trim().toLowerCase() == 'true',
      turnServerUrl: turnUrl.trim(),
      turnUsername: turnUser.trim(),
      turnCredential: turnCred.trim(),
      fastApiBaseUrl: fastHttp.trim(),
      fastApiWsUrl: fastWs.trim(),
    );
    return _instance!;
  }

  /// Allows runtime overrides (e.g. tests or unconfigured launch dialog).
  static void configureRuntime({
    required String supabaseUrl,
    required String supabasePublishableKey,
    bool hackathonDemoMode = false,
    bool demoRecognition = false,
    String turnServerUrl = '',
    String turnUsername = '',
    String turnCredential = '',
  }) {
    _instance = AppEnv._(
      supabaseUrl: normalizeSupabaseUrl(supabaseUrl),
      supabasePublishableKey: supabasePublishableKey.trim(),
      hackathonDemoMode: hackathonDemoMode,
      demoRecognition: demoRecognition,
      turnServerUrl: turnServerUrl.trim(),
      turnUsername: turnUsername.trim(),
      turnCredential: turnCredential.trim(),
      fastApiBaseUrl: _defineFastApiHttp,
      fastApiWsUrl: _defineFastApiWs,
    );
  }
}
