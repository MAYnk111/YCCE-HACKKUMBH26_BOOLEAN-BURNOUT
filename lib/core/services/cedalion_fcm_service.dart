import 'dart:async';

import 'package:dio/dio.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';

import '../config/app_env.dart';
import 'cedalion_notifications.dart';

/// Top-level FCM background/terminated message handler.
/// Must remain a top-level function annotated with `@pragma('vm:entry-point')`.
@pragma('vm:entry-point')
Future<void> cedalionFcmBackgroundHandler(RemoteMessage message) async {
  try {
    await Firebase.initializeApp();
  } catch (_) {}
  await CedalionNotificationService.initialize();
  await CedalionFcmService.handleIncomingCallMessage(message);
}

/// Firebase Cloud Messaging integration for native Android incoming-call pushes.
/// Reuses `CedalionNotificationService` (`cedalion_ai_calls_v2`) for ringtone,
/// vibration, full-screen intent, and Answer/Decline handling.
class CedalionFcmService {
  CedalionFcmService._();

  static bool _initialized = false;
  static String? _currentToken;
  static String? _activeUserId;
  static String? _activeAuthJwt;
  static final Set<String> _recentCallIds = <String>{};
  static final List<String> _recentCallOrder = <String>[];

  static bool get isInitialized => _initialized;
  static String? get currentToken => _currentToken;

  /// Prevents duplicate incoming-call notifications for the same `call_id`.
  static bool markCallSeen(String callId) {
    final clean = callId.trim();
    if (clean.isEmpty) return false;
    if (_recentCallIds.contains(clean)) return false;
    _recentCallIds.add(clean);
    _recentCallOrder.add(clean);
    if (_recentCallOrder.length > 100) {
      _recentCallIds.remove(_recentCallOrder.removeAt(0));
    }
    return true;
  }

  /// Displays a privacy-safe native incoming-call notification when an FCM
  /// push arrives with `data['type']` equal to `ai_incoming_call` or `incoming_call`.
  static Future<void> handleIncomingCallMessage(RemoteMessage message) async {
    final data = message.data;
    final type = (data['type'] ?? '').toString().trim().toLowerCase();
    debugPrint(
      '[CedalionFCM] Incoming message received msg_id=${message.messageId ?? "none"} type=$type',
    );
    if (type != 'ai_incoming_call' && type != 'incoming_call') return;

    final callId =
        (data['call_id'] ?? data['consultation_id'] ?? '').toString().trim();
    if (callId.isEmpty) return;
    if (!markCallSeen(callId)) {
      debugPrint('[CedalionFCM] Duplicate incoming call suppressed call_id=$callId');
      return;
    }

    final callerLabel = (data['caller_label'] ?? 'Cedalion Video Consultation')
        .toString()
        .trim();
    debugPrint(
      '[CedalionFCM] Triggering native notification call_id=$callId type=$type',
    );
    await CedalionNotificationService.showIncomingAiCallNotification(
      callId: callId,
      callType: type,
      callerLabel: callerLabel.isNotEmpty
          ? callerLabel
          : 'Cedalion Video Consultation',
    );
  }

  /// Initializes Firebase Core + Messaging on mobile (safe no-op on Web).
  static Future<void> initialize() async {
    if (kIsWeb || _initialized) return;
    try {
      await Firebase.initializeApp();
      FirebaseMessaging.onBackgroundMessage(cedalionFcmBackgroundHandler);

      final messaging = FirebaseMessaging.instance;
      await messaging.requestPermission(
        alert: true,
        badge: true,
        sound: true,
        criticalAlert: true,
      );

      // Foreground incoming-call messages -> native CallStyle notification
      FirebaseMessaging.onMessage.listen((RemoteMessage message) {
        unawaited(handleIncomingCallMessage(message));
      });

      // Background notification tap -> route doctor calls to /live-consultation,
      // AI check-ins only to /ai-assistant.
      FirebaseMessaging.onMessageOpenedApp.listen((RemoteMessage message) {
        final type =
            (message.data['type'] ?? '').toString().trim().toLowerCase();
        final callId =
            (message.data['call_id'] ?? message.data['consultation_id'] ?? '')
                .toString()
                .trim();
        if (callId.isEmpty) return;
        unawaited(CedalionNotificationService.cancelAiCall(callId));
        if (type == 'incoming_call') {
          CedalionNotificationService.onAnswerDoctorCall?.call(callId);
        } else if (type == 'ai_incoming_call') {
          CedalionNotificationService.onAnswerAiCall?.call(callId);
        }
      });

      // Terminated-app launch from FCM notification
      final initial = await messaging.getInitialMessage();
      if (initial != null) {
        final type =
            (initial.data['type'] ?? '').toString().trim().toLowerCase();
        final callId =
            (initial.data['call_id'] ?? initial.data['consultation_id'] ?? '')
                .toString()
                .trim();
        if (callId.isNotEmpty) {
          unawaited(CedalionNotificationService.cancelAiCall(callId));
          if (type == 'incoming_call') {
            CedalionNotificationService.onAnswerDoctorCall?.call(callId);
          } else if (type == 'ai_incoming_call') {
            CedalionNotificationService.onAnswerAiCall?.call(callId);
          }
        }
      }

      // Fetch and refresh FCM token safely (never log raw token value)
      try {
        final token = await messaging.getToken();
        if (token != null && token.isNotEmpty) {
          _currentToken = token;
          debugPrint('[CedalionFCM] Token obtained (len=${token.length}).');
          await _syncTokenIfReady();
        }
      } catch (e) {
        debugPrint('[CedalionFCM] getToken warning: $e');
      }

      messaging.onTokenRefresh.listen((String nextToken) {
        _currentToken = nextToken;
        debugPrint('[CedalionFCM] Token refreshed (len=${nextToken.length}).');
        unawaited(_syncTokenIfReady());
      });

      _initialized = true;
      debugPrint('[CedalionFCM] Initialized successfully.');
    } catch (e) {
      debugPrint('[CedalionFCM] Init unavailable (app continues normally): $e');
    }
  }

  /// Associates the authenticated user with the current device FCM token and
  /// registers it with the Cedalion FastAPI backend.
  static Future<bool> registerForUser({
    required String userId,
    String? authJwt,
  }) async {
    if (kIsWeb) return false;
    _activeUserId = userId.trim();
    _activeAuthJwt = authJwt;
    if (!_initialized) {
      await initialize();
    }
    return _syncTokenIfReady();
  }

  static Future<bool> _syncTokenIfReady() async {
    final userId = _activeUserId;
    final token = _currentToken;
    if (userId == null || userId.isEmpty || token == null || token.isEmpty) {
      return false;
    }
    final configuredBase = AppEnv.instance.fastApiBaseUrl.trim();
    final baseUrl =
        configuredBase.isNotEmpty ? configuredBase : 'http://127.0.0.1:18769';
    try {
      final dio = Dio(
        BaseOptions(
          baseUrl: baseUrl.endsWith('/')
              ? baseUrl.substring(0, baseUrl.length - 1)
              : baseUrl,
          connectTimeout: const Duration(seconds: 8),
          receiveTimeout: const Duration(seconds: 10),
        ),
      );
      final res = await dio.post<Map<String, dynamic>>(
        '/api/v1/ai/notifications/fcm/register',
        data: {
          'user_id': userId,
          'fcm_token': token,
          'platform': 'android',
        },
        options: Options(
          headers: (_activeAuthJwt != null && _activeAuthJwt!.trim().isNotEmpty)
              ? {'Authorization': 'Bearer ${_activeAuthJwt!.trim()}'}
              : null,
        ),
      );
      final ok = res.statusCode != null &&
          res.statusCode! >= 200 &&
          res.statusCode! < 300;
      debugPrint(
        '[CedalionFCM] Backend token register user=$userId status=${res.statusCode} ok=$ok',
      );
      return ok;
    } catch (e) {
      debugPrint('[CedalionFCM] Backend token register skipped: $e');
      return false;
    }
  }
}
