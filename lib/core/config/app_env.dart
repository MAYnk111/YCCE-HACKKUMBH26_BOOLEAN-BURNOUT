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

    _instance = AppEnv._(
      supabaseUrl: url.trim(),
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
      supabaseUrl: supabaseUrl.trim(),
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
