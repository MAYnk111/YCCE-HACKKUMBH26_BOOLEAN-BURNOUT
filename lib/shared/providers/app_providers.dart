import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';
import '../../core/services/interfaces.dart';
import '../models/accessibility_settings.dart';
import '../models/care_task.dart';
import '../models/doctor.dart';
import '../models/family_member.dart';
import '../models/medical_record.dart';
import '../models/pain_entry.dart';
import '../models/user_profile.dart';
import '../repositories/demo_repositories.dart';

const _uuid = Uuid();

// ---------------------------------------------------------------------------
// Service Providers (Dependency Injection Ready)
// ---------------------------------------------------------------------------

final documentStorageServiceProvider = Provider<DocumentStorageService>(
  (ref) => LocalDemoDocumentStorageService(),
);

final webRtcServiceProvider = Provider<WebRtcSignalingService>(
  (ref) => DemoWebRtcSignalingService(),
);

final signAiServiceProvider = Provider<SignLanguageAiService>(
  (ref) => DemoSignLanguageAiService(),
);

final bodyPointingServiceProvider = Provider<MediaPipeBodyPointingService>(
  (ref) => DemoMediaPipeBodyPointingService(),
);

final firebaseGatewayProvider = Provider<FirebaseSyncGateway>(
  (ref) => UnconfiguredFirebaseSyncGateway(),
);

// ---------------------------------------------------------------------------
// Accessibility State
// ---------------------------------------------------------------------------

class AccessibilityNotifier extends StateNotifier<AccessibilitySettings> {
  AccessibilityNotifier() : super(const AccessibilitySettings());

  void setMode(AccessibilityMode mode) {
    switch (mode) {
      case AccessibilityMode.standard:
        state = state.copyWith(
          mode: mode,
          liveCaptionsEnabled: false,
        );
      case AccessibilityMode.deaf:
      case AccessibilityMode.combined:
        state = state.copyWith(
          mode: mode,
          liveCaptionsEnabled: true,
          visualFlashAlerts: true,
        );
      case AccessibilityMode.speechImpaired:
        state = state.copyWith(
          mode: mode,
          liveCaptionsEnabled: true,
        );
      case AccessibilityMode.custom:
        state = state.copyWith(mode: mode);
    }
  }

  void setHighContrast(bool value) => state = state.copyWith(highContrast: value);
  void setFontScale(double value) =>
      state = state.copyWith(fontScale: value.clamp(0.85, 1.45));
  void setReducedMotion(bool value) =>
      state = state.copyWith(reducedMotion: value);
  void setHapticAlerts(bool value) => state = state.copyWith(hapticAlerts: value);
  void setVisualFlashAlerts(bool value) =>
      state = state.copyWith(visualFlashAlerts: value);
  void setLiveCaptions(bool value) =>
      state = state.copyWith(liveCaptionsEnabled: value);
  void setAvatarSpeed(double speed) =>
      state = state.copyWith(avatarSpeed: speed);
  void setAvatarStyle(SigningAvatarStyle style) =>
      state = state.copyWith(avatarStyle: style);
  void setSignDialect(String dialect) =>
      state = state.copyWith(signLanguageDialect: dialect);
  void setWarmTheme(bool value) => state = state.copyWith(warmTheme: value);
}

final accessibilityProvider =
    StateNotifierProvider<AccessibilityNotifier, AccessibilitySettings>(
  (ref) => AccessibilityNotifier(),
);

// ---------------------------------------------------------------------------
// User Profile & Authentication Demo State
// ---------------------------------------------------------------------------

class UserProfileNotifier extends StateNotifier<UserProfile> {
  UserProfileNotifier() : super(DemoRepositories.initialUserProfile);

  void updatePersonalInfo({
    String? name,
    int? age,
    String? bloodGroup,
    String? phone,
  }) {
    state = state.copyWith(
      name: name,
      age: age,
      bloodGroup: bloodGroup,
      phone: phone,
    );
  }

  void toggleConsent({
    bool? cloudSync,
    bool? aiCaptions,
    bool? familyShare,
  }) {
    state = state.copyWith(
      consentCloudSync: cloudSync,
      consentAiCaptions: aiCaptions,
      consentFamilyShare: familyShare,
    );
  }

  void addEmergencyContact({
    required String name,
    required String relation,
    required String phone,
  }) {
    final updated = [
      ...state.emergencyContacts,
      EmergencyContact(
        id: _uuid.v4(),
        name: name,
        relation: relation,
        phone: phone,
      ),
    ];
    state = state.copyWith(emergencyContacts: updated);
  }

  void toggleEmergencyContactNotify(String id) {
    final updated = [
      for (final c in state.emergencyContacts)
        if (c.id == id) c.copyWith(notifyOnSos: !c.notifyOnSos) else c,
    ];
    state = state.copyWith(emergencyContacts: updated);
  }
}

final userProfileProvider =
    StateNotifierProvider<UserProfileNotifier, UserProfile>(
  (ref) => UserProfileNotifier(),
);

// ---------------------------------------------------------------------------
// Notifications State
// ---------------------------------------------------------------------------

class NotificationsNotifier extends StateNotifier<List<AppNotificationItem>> {
  NotificationsNotifier() : super(DemoRepositories.initialNotifications);

  void markAsRead(String id) {
    state = [
      for (final n in state)
        if (n.id == id) n.copyWith(isRead: true) else n,
    ];
  }

  void markAllRead() {
    state = [for (final n in state) n.copyWith(isRead: true)];
  }
}

final notificationsProvider =
    StateNotifierProvider<NotificationsNotifier, List<AppNotificationItem>>(
  (ref) => NotificationsNotifier(),
);

final unreadNotificationsCountProvider = Provider<int>(
  (ref) => ref.watch(notificationsProvider).where((n) => !n.isRead).length,
);

// ---------------------------------------------------------------------------
// Appointments & Live Consultation State
// ---------------------------------------------------------------------------

class AppointmentsNotifier extends StateNotifier<List<ConsultationAppointment>> {
  AppointmentsNotifier() : super(DemoRepositories.initialAppointments);

  void bookAppointment({
    required Doctor doctor,
    required String slot,
    required String accessibilityModeLabel,
  }) {
    final parts = slot.split(',');
    final datePart = parts.isNotEmpty ? parts[0].trim() : 'Upcoming';
    final timePart = parts.length > 1 ? parts[1].trim() : slot;

    final newApt = ConsultationAppointment(
      id: _uuid.v4(),
      doctor: doctor,
      dateLabel: datePart,
      timeLabel: timePart,
      status: ConsultationStatus.upcoming,
      accessibilityModeLabel: accessibilityModeLabel,
      summaryNotes: 'Booked via Cedalion Consult (Demo scheduling).',
    );
    state = [newApt, ...state];
  }

  void cancelAppointment(String id) {
    state = [
      for (final apt in state)
        if (apt.id == id)
          apt.copyWith(status: ConsultationStatus.cancelled)
        else
          apt,
    ];
  }
}

final appointmentsProvider =
    StateNotifierProvider<AppointmentsNotifier, List<ConsultationAppointment>>(
  (ref) => AppointmentsNotifier(),
);

final upcomingConsultationProvider = Provider<ConsultationAppointment?>((ref) {
  final list = ref.watch(appointmentsProvider);
  for (final apt in list) {
    if (apt.status == ConsultationStatus.upcoming) return apt;
  }
  return null;
});

class TranscriptNotifier extends StateNotifier<List<TranscriptEntry>> {
  TranscriptNotifier() : super(DemoRepositories.initialTranscript);

  void addPatientSignMessage(String text) {
    state = [
      ...state,
      TranscriptEntry(
        id: _uuid.v4(),
        isDoctor: false,
        speakerLabel: 'Patient (ISL → Text)',
        timestampLabel: 'Now',
        text: text,
        translationLabel: 'ISL → English',
        confidence: 0.93,
        isConfirmedByPatient: false,
      ),
    ];
  }

  void addDoctorMessage(String text) {
    state = [
      ...state,
      TranscriptEntry(
        id: _uuid.v4(),
        isDoctor: true,
        speakerLabel: 'Doctor (Dr. Arjun Mehta)',
        timestampLabel: 'Now',
        text: text,
        translationLabel: 'Speech → 3D ISL Avatar',
        confidence: 0.98,
        isConfirmedByPatient: true,
      ),
    ];
  }

  void confirmEntry(String id) {
    state = [
      for (final entry in state)
        if (entry.id == id)
          entry.copyWith(isConfirmedByPatient: true, confidence: 1.0)
        else
          entry,
    ];
  }

  void correctEntry(String id, String correctedText) {
    state = [
      for (final entry in state)
        if (entry.id == id)
          entry.copyWith(
            text: correctedText,
            isConfirmedByPatient: true,
            confidence: 1.0,
          )
        else
          entry,
    ];
  }
}

final liveTranscriptProvider =
    StateNotifierProvider<TranscriptNotifier, List<TranscriptEntry>>(
  (ref) => TranscriptNotifier(),
);

// ---------------------------------------------------------------------------
// Care Board State (Kanban)
// ---------------------------------------------------------------------------

class CareBoardNotifier extends StateNotifier<List<CareTask>> {
  CareBoardNotifier() : super(DemoRepositories.initialCareTasks);

  void moveTask(String id, CareColumn targetColumn) {
    state = [
      for (final t in state)
        if (t.id == id)
          t.copyWith(
            column: targetColumn,
            completedAtLabel:
                targetColumn == CareColumn.completed ? 'Just now' : null,
          )
        else
          t,
    ];
  }

  void confirmMedicationSchedule(String id, String timeLabel) {
    state = [
      for (final t in state)
        if (t.id == id)
          t.copyWith(
            column: CareColumn.scheduled,
            scheduledTimeLabel: timeLabel,
            isConfirmed: true,
          )
        else
          t,
    ];
  }

  void confirmMedicationTaken(String id) {
    state = [
      for (final t in state)
        if (t.id == id)
          t.copyWith(
            column: CareColumn.completed,
            isConfirmed: true,
            completedAtLabel: 'Confirmed today',
          )
        else
          t,
    ];
  }

  void confirmFollowUpSlot(String id, String slotLabel) {
    state = [
      for (final t in state)
        if (t.id == id)
          t.copyWith(
            column: CareColumn.scheduled,
            scheduledSlotLabel: slotLabel,
            isConfirmed: true,
          )
        else
          t,
    ];
  }

  void addCustomTask({
    required String title,
    required String description,
    required CareTaskType type,
    CareTaskSource source = CareTaskSource.doctorApproved,
  }) {
    state = [
      CareTask(
        id: _uuid.v4(),
        title: title,
        description: description,
        type: type,
        column: CareColumn.toDo,
        source: source,
        dueDateLabel: 'Added today',
      ),
      ...state,
    ];
  }
}

final careBoardProvider =
    StateNotifierProvider<CareBoardNotifier, List<CareTask>>(
  (ref) => CareBoardNotifier(),
);

// ---------------------------------------------------------------------------
// Family Tree State
// ---------------------------------------------------------------------------

class FamilyTreeNotifier extends StateNotifier<List<FamilyMember>> {
  FamilyTreeNotifier() : super(DemoRepositories.initialFamilyMembers);

  void toggleConsentVisibility(String id) {
    state = [
      for (final m in state)
        if (m.id == id) m.copyWith(consentVisible: !m.consentVisible) else m,
    ];
  }

  void addMember({
    required String name,
    required String relation,
    required int generation,
    required int age,
    required String bloodGroup,
    required List<String> conditions,
    required ConditionCategory category,
    required bool consentVisible,
  }) {
    final initials = name
        .trim()
        .split(RegExp(r'\s+'))
        .where((s) => s.isNotEmpty)
        .take(2)
        .map((s) => s[0].toUpperCase())
        .join();
    state = [
      ...state,
      FamilyMember(
        id: _uuid.v4(),
        name: name,
        relation: relation,
        generation: generation,
        age: age,
        bloodGroup: bloodGroup,
        reportedConditions: conditions,
        conditionCategory: category,
        consentVisible: consentVisible,
        initials: initials.isEmpty ? 'FM' : initials,
        avatarBg: const Color(0xFF2B5243),
        notes: 'Added locally by user (Self-reported, consent-controlled).',
      ),
    ];
  }
}

final familyTreeProvider =
    StateNotifierProvider<FamilyTreeNotifier, List<FamilyMember>>(
  (ref) => FamilyTreeNotifier(),
);

// ---------------------------------------------------------------------------
// Medical Records & Doctor Access State
// ---------------------------------------------------------------------------

class MedicalRecordsNotifier extends StateNotifier<List<MedicalRecordItem>> {
  MedicalRecordsNotifier(this._storage)
      : super(DemoRepositories.initialMedicalRecords);

  final DocumentStorageService _storage;

  Future<void> addLocalDocument({
    required String fileName,
    required int fileSizeBytes,
    required DocumentCategory category,
    String? localPath,
    bool isImage = false,
    bool isPdf = false,
    bool simulateFailureFirst = false,
  }) async {
    final id = _uuid.v4();
    final initial = MedicalRecordItem(
      id: id,
      fileName: fileName,
      fileSizeBytes: fileSizeBytes,
      category: category,
      dateLabel: 'Today (Local Demo)',
      doctorName: 'Self-Staged Locally',
      localPath: localPath,
      isImage: isImage,
      isPdf: isPdf,
      isLocalDemoFile: true,
      uploadStage: UploadStage.validating,
      uploadProgress: 0.15,
      summary: 'Locally selected demonstration file — not uploaded to cloud.',
    );
    state = [initial, ...state];

    if (simulateFailureFirst && _storage is LocalDemoDocumentStorageService) {
      _storage.simulateTransientFailureOnce = true;
    }

    await for (final update in _storage.stageOrUploadDocument(
      documentId: id,
      fileName: fileName,
      byteSize: fileSizeBytes,
      category: category.label,
      localPath: localPath,
    )) {
      if (!mounted) return;
      state = [
        for (final item in state)
          if (item.id == id)
            item.copyWith(
              uploadStage: update.stage,
              uploadProgress: update.progress,
              errorMessage: update.error,
              clearError: update.error == null,
            )
          else
            item,
      ];
    }
  }

  Future<void> retryDocument(String id) async {
    final existing = state.where((e) => e.id == id).firstOrNull;
    if (existing == null) return;
    await for (final update in _storage.stageOrUploadDocument(
      documentId: existing.id,
      fileName: existing.fileName,
      byteSize: existing.fileSizeBytes,
      category: existing.category.label,
      localPath: existing.localPath,
    )) {
      if (!mounted) return;
      state = [
        for (final item in state)
          if (item.id == id)
            item.copyWith(
              uploadStage: update.stage,
              uploadProgress: update.progress,
              errorMessage: update.error,
              clearError: update.error == null,
            )
          else
            item,
      ];
    }
  }

  Future<void> deleteRecord(String id) async {
    await _storage.deleteDocument(documentId: id);
    state = state.where((r) => r.id != id).toList();
  }
}

final medicalRecordsProvider =
    StateNotifierProvider<MedicalRecordsNotifier, List<MedicalRecordItem>>(
  (ref) => MedicalRecordsNotifier(ref.watch(documentStorageServiceProvider)),
);

class DoctorAccessNotifier extends StateNotifier<List<DoctorAccessPermission>> {
  DoctorAccessNotifier() : super(DemoRepositories.initialDoctorAccess);

  void toggleAccess(String id) {
    state = [
      for (final p in state)
        if (p.id == id)
          p.copyWith(
            hasAccess: !p.hasAccess,
            expiresLabel: !p.hasAccess ? 'Expires in 7 days' : 'Access paused',
          )
        else
          p,
    ];
  }
}

final doctorAccessProvider =
    StateNotifierProvider<DoctorAccessNotifier, List<DoctorAccessPermission>>(
  (ref) => DoctorAccessNotifier(),
);

// ---------------------------------------------------------------------------
// Pain Map State
// ---------------------------------------------------------------------------

class PainMapNotifier extends StateNotifier<List<PainLogEntry>> {
  PainMapNotifier() : super(DemoRepositories.initialPainLogs);

  void addPainEntry({
    required PainRegion region,
    required int intensity,
    required String painType,
    required String duration,
    bool detectedByCamera = false,
  }) {
    state = [
      PainLogEntry(
        id: _uuid.v4(),
        regionId: region.id,
        regionLabel: region.label,
        side: region.side,
        intensity: intensity,
        painType: painType,
        duration: duration,
        timestampLabel: 'Just now',
        detectedByCamera: detectedByCamera,
      ),
      ...state,
    ];
  }
}

final painLogsProvider =
    StateNotifierProvider<PainMapNotifier, List<PainLogEntry>>(
  (ref) => PainMapNotifier(),
);
