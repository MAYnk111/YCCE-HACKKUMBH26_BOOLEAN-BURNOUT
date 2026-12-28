import 'package:awesome_notifications/awesome_notifications.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

/// Local Android/iOS scheduled notifications for doctor-approved reminders & follow-ups.
class CedalionNotificationService {
  CedalionNotificationService._();

  static const String channelKey = 'cedalion_reminders';
  static bool _initialized = false;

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
      ],
      debug: false,
    );
    final allowed = await AwesomeNotifications().isNotificationAllowed();
    if (!allowed) {
      await AwesomeNotifications().requestPermissionToSendNotifications();
    }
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
}
