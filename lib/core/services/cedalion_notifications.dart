import 'dart:typed_data';
import 'package:awesome_notifications/awesome_notifications.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Local Android/iOS scheduled notifications for doctor-approved reminders & follow-ups.
class CedalionNotificationService {
  CedalionNotificationService._();

  static const String channelKey = 'cedalion_reminders';
  // Versioned channel ID so Android re-registers ringtone + repeating vibration
  // instead of reusing a stale cached channel configuration.
  static const String legacyAiCallChannelKey = 'cedalion_ai_calls';
  static const String aiCallChannelKey = 'cedalion_ai_calls_v2';
  static final Int64List incomingCallVibrationPattern =
      Int64List.fromList([0, 700, 400, 700, 400, 700, 400, 700]);
  static bool _initialized = false;
  static void Function(String callId)? onAnswerDoctorCall;
  static void Function(String callId)? onDeclineDoctorCall;
  static void Function(String callId)? onAnswerAiCall;
  static void Function(String callId)? onDeclineAiCall;

  @pragma('vm:entry-point')
  static Future<void> onActionReceivedMethod(ReceivedAction action) async {
    final callId = action.payload?['call_id'] ?? '';
    if (callId.isEmpty) return;
    final type = (action.payload?['type'] ?? '').toString().trim().toLowerCase();
    // Strict direct WebRTC default: only an explicit 'ai_incoming_call' is treated
    // as an AI call; every other/doctor call routes straight to /live-consultation.
    final isExplicitAiCall = type == 'ai_incoming_call';

    if (action.buttonKeyPressed == 'DECLINE_CALL' ||
        action.buttonKeyPressed == 'DECLINE_AI_CALL') {
      debugPrint('[CedalionNotify] DECLINE pressed type=$type call_id=$callId');
      await cancelAiCall(callId);
      if (isExplicitAiCall) {
        onDeclineAiCall?.call(callId);
      } else {
        onDeclineDoctorCall?.call(callId);
      }
      return;
    }

    if (action.buttonKeyPressed == 'ANSWER_CALL' ||
        action.buttonKeyPressed == 'ANSWER_AI_CALL' ||
        type == 'incoming_call' ||
        isExplicitAiCall) {
      debugPrint('[CedalionNotify] ANSWER/TAP type=$type call_id=$callId');
      await cancelAiCall(callId);
      if (isExplicitAiCall) {
        onAnswerAiCall?.call(callId);
      } else {
        onAnswerDoctorCall?.call(callId);
      }
    }
  }

  static int stableId(String recordId) => recordId.hashCode & 0x7FFFFFFF;

  static Future<void> initialize() async {
    if (kIsWeb || _initialized) return;
    await AwesomeNotifications().initialize(
      null,
      [
        NotificationChannel(
          channelKey: channelKey,
          channelName: 'Cedalion Care Reminders',
          channelDescription:
              'Doctor-approved medicine reminders and follow-up appointments.',
          defaultColor: const Color(0xFF1B4D3E),
          ledColor: const Color(0xFFD4AF37),
          importance: NotificationImportance.High,
          channelShowBadge: true,
        ),
        NotificationChannel(
          channelKey: aiCallChannelKey,
          channelName: 'Cedalion AI Check-in Calls',
          channelDescription:
              'Patient-approved incoming AI assistant video check-in calls with ringtone and vibration.',
          defaultColor: const Color(0xFF059669),
          ledColor: const Color(0xFF34D399),
          importance: NotificationImportance.Max,
          playSound: true,
          defaultRingtoneType: DefaultRingtoneType.Ringtone,
          enableVibration: true,
          vibrationPattern: incomingCallVibrationPattern,
          locked: true,
          channelShowBadge: true,
          criticalAlerts: true,
        ),
      ],
      debug: false,
    );
    try {
      await AwesomeNotifications().removeChannel(legacyAiCallChannelKey);
    } catch (_) {}
    final allowed = await AwesomeNotifications().isNotificationAllowed();
    if (!allowed) {
      await AwesomeNotifications().requestPermissionToSendNotifications();
    }
    AwesomeNotifications().setListeners(
      onActionReceivedMethod: onActionReceivedMethod,
    );
    _initialized = true;
  }

  static Future<void> scheduleMedicineReminder({
    required String recordId,
    required String medicationName,
    required String dosage,
    required DateTime scheduledAtLocal,
  }) async {
    if (kIsWeb) return;
    await initialize();
    await AwesomeNotifications().createNotification(
      content: NotificationContent(
        id: stableId(recordId),
        channelKey: channelKey,
        title: 'Time to take your medicine',
        body: 'Your doctor has reminded you to take $medicationName $dosage.',
        payload: {'type': 'medication', 'record_id': recordId},
        notificationLayout: NotificationLayout.Default,
      ),
      schedule: NotificationCalendar.fromDate(
        date: scheduledAtLocal,
        allowWhileIdle: true,
        preciseAlarm: true,
      ),
    );
  }

  static Future<void> scheduleFollowUpReminder({
    required String recordId,
    required String description,
    required DateTime scheduledAtLocal,
  }) async {
    if (kIsWeb) return;
    await initialize();
    await AwesomeNotifications().createNotification(
      content: NotificationContent(
        id: stableId(recordId),
        channelKey: channelKey,
        title: 'Upcoming doctor follow-up',
        body: description,
        payload: {'type': 'followup', 'record_id': recordId},
        notificationLayout: NotificationLayout.Default,
      ),
      schedule: NotificationCalendar.fromDate(
        date: scheduledAtLocal,
        allowWhileIdle: true,
        preciseAlarm: true,
      ),
    );
  }

  static Future<void> cancel(String recordId) async {
    if (kIsWeb) return;
    await initialize();
    await AwesomeNotifications().cancel(stableId(recordId));
  }

  /// Trigger a native Android CallStyle incoming call notification.
  /// Direct doctor calls carry `callType='incoming_call'` so Answer always
  /// joins the existing `/live-consultation` WebRTC room (never `/ai-assistant`).
  /// Privacy invariant: lock-screen text NEVER includes medical symptoms, diagnoses, or medications.
  static Future<void> showIncomingAiCallNotification({
    required String callId,
    String callType = 'incoming_call',
    String callerLabel = 'Cedalion Video Consultation',
    DateTime? scheduledAtLocal,
  }) async {
    if (kIsWeb) return;
    await initialize();
    final isDoctorCall = callType != 'ai_incoming_call';
    debugPrint(
      '[CedalionNotify] Showing incoming call notification call_id=$callId type=$callType channel=$aiCallChannelKey',
    );
    await HapticFeedback.vibrate();
    await AwesomeNotifications().createNotification(
      content: NotificationContent(
        id: stableId('aicall_$callId'),
        channelKey: aiCallChannelKey,
        title: isDoctorCall ? callerLabel : 'Cedalion AI Check-in Call',
        body: isDoctorCall
            ? 'Incoming video consultation call.'
            : 'Incoming patient-approved wellness check-in.',
        category: NotificationCategory.Call,
        fullScreenIntent: true,
        wakeUpScreen: true,
        autoDismissible: false,
        locked: true,
        payload: {'type': callType, 'call_id': callId},
      ),
      actionButtons: [
        NotificationActionButton(
          key: isDoctorCall ? 'ANSWER_CALL' : 'ANSWER_AI_CALL',
          label: 'Answer',
          actionType: ActionType.Default,
          color: const Color(0xFF16A34A),
        ),
        NotificationActionButton(
          key: isDoctorCall ? 'DECLINE_CALL' : 'DECLINE_AI_CALL',
          label: 'Decline',
          actionType: ActionType.DismissAction,
          isDangerousOption: true,
        ),
      ],
      schedule: scheduledAtLocal != null
          ? NotificationCalendar.fromDate(
              date: scheduledAtLocal,
              allowWhileIdle: true,
              preciseAlarm: true,
            )
          : null,
    );
  }

  /// Show ongoing call notification while the AI check-in video call is active.
  static Future<void> showOngoingAiCallNotification({
    required String callId,
  }) async {
    if (kIsWeb) return;
    await initialize();
    await AwesomeNotifications().createNotification(
      content: NotificationContent(
        id: stableId('aicall_ongoing_$callId'),
        channelKey: aiCallChannelKey,
        title: 'Ongoing AI Check-in Call',
        body: 'Tap to return to your Cedalion AI Assistant call.',
        category: NotificationCategory.Call,
        locked: true,
        autoDismissible: false,
        payload: {'type': 'ai_ongoing_call', 'call_id': callId},
      ),
    );
  }

  static Future<void> cancelAiCall(String callId) async {
    if (kIsWeb) return;
    await initialize();
    await AwesomeNotifications().cancel(stableId('aicall_$callId'));
    await AwesomeNotifications().cancel(stableId('aicall_ongoing_$callId'));
  }
}
