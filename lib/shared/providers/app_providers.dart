import 'dart:async';
import 'dart:typed_data';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import '../../core/config/app_env.dart';
import '../../core/services/ai_backend_interfaces.dart';
import '../../core/services/interfaces.dart';
import '../../core/services/supabase_storage_service.dart';
import '../../features/authentication/auth_provider.dart';
import '../models/accessibility_settings.dart';
import '../models/backend_models.dart';
import '../models/care_task.dart';
import '../models/family_member.dart';
import '../models/medical_record.dart';
import '../models/pain_entry.dart';
import '../models/user_profile.dart';
import '../repositories/demo_repositories.dart';
import '../repositories/supabase_clinical_repository.dart';

final clinicalRepoProvider = Provider<SupabaseClinicalRepository>(
  (ref) => SupabaseClinicalRepository(ref.watch(supabaseClientProvider)),
);

final supabaseStorageProvider = Provider<SupabaseMedicalStorageService>(
  (ref) => SupabaseMedicalStorageService(ref.watch(supabaseClientProvider)),
);

final fastApiGatewayProvider = Provider<FastApiAiGateway>(
  (ref) => FastApiAiGateway(
    httpBaseUrl: AppEnv.instance.fastApiBaseUrl,
    wsBaseUrl: AppEnv.instance.fastApiWsUrl,
  ),
);

final bodyPointingServiceProvider = Provider<MediaPipeBodyPointingService>(
  (ref) => DemoMediaPipeBodyPointingService(),
);

class AccessibilityNotifier extends StateNotifier<AccessibilitySettings> {
  AccessibilityNotifier(this._ref) : super(const AccessibilitySettings());
  final Ref _ref;

  void _sync() {
    final auth = _ref.read(authControllerProvider);
    if (auth.user != null && auth.role == UserRole.patient) {
      _ref
          .read(clinicalRepoProvider)
          .updatePatientAccessibility(auth.user!.id, state)
          .catchError((_) {});
    }
  }

  void setMode(AccessibilityMode mode) {
    state = switch (mode) {
      AccessibilityMode.standard =>
        state.copyWith(mode: mode, liveCaptionsEnabled: false),
      AccessibilityMode.deaf || AccessibilityMode.combined => state.copyWith(
          mode: mode,
          liveCaptionsEnabled: true,
          visualFlashAlerts: true,
        ),
      AccessibilityMode.speechImpaired =>
        state.copyWith(mode: mode, liveCaptionsEnabled: true),
      AccessibilityMode.custom => state.copyWith(mode: mode),
    };
    _sync();
  }

  void setHighContrast(bool value) {
    state = state.copyWith(highContrast: value);
    _sync();
  }

  void setFontScale(double value) {
    state = state.copyWith(fontScale: value.clamp(0.85, 1.45));
    _sync();
  }

  void setReducedMotion(bool value) {
    state = state.copyWith(reducedMotion: value);
    _sync();
  }

  void setHapticAlerts(bool value) {
    state = state.copyWith(hapticAlerts: value);
    _sync();
  }

  void setVisualFlashAlerts(bool value) {
    state = state.copyWith(visualFlashAlerts: value);
    _sync();
  }

  void setLiveCaptions(bool value) {
    state = state.copyWith(liveCaptionsEnabled: value);
    _sync();
  }

  void setAvatarSpeed(double speed) {
    state = state.copyWith(avatarSpeed: speed);
    _sync();
  }

  void setAvatarStyle(SigningAvatarStyle style) {
    state = state.copyWith(avatarStyle: style);
    _sync();
  }

  void setSignDialect(String dialect) {
    state = state.copyWith(signLanguageDialect: dialect);
    _sync();
  }

  void setWarmTheme(bool value) => state = state.copyWith(warmTheme: value);
}

final accessibilityProvider =
    StateNotifierProvider<AccessibilityNotifier, AccessibilitySettings>(
  (ref) => AccessibilityNotifier(ref),
);

class UserProfileNotifier extends StateNotifier<UserProfile> {
  UserProfileNotifier(this._ref)
      : super(
          const UserProfile(
            name: '',
            age: 0,
            bloodGroup: 'Unknown',
            phone: '',
            email: '',
            allergies: [],
            chronicConditions: [],
            emergencyContacts: [],
          ),
        ) {
    load();
  }

  final Ref _ref;

  Future<void> load() async {
    final auth = _ref.watch(authControllerProvider);
    if (auth.user == null) return;
    List<EmergencyContact> contacts = const [];
    try {
      contacts = await _ref
          .read(clinicalRepoProvider)
          .fetchEmergencyContacts(auth.user!.id);
    } catch (_) {}

    int age = 0;
    if (auth.patientDob != null && auth.patientDob!.isNotEmpty) {
      final dob = DateTime.tryParse(auth.patientDob!);
      if (dob != null) {
        age = DateTime.now().difference(dob).inDays ~/ 365;
      }
    }

    if (!mounted) return;
    state = UserProfile(
      name: auth.fullName,
      age: age,
      bloodGroup: auth.patientBloodGroup,
      phone: auth.phone,
      email: auth.email,
      allergies: auth.patientAllergies,
      chronicConditions: auth.patientConditions,
      emergencyContacts: contacts,
    );
  }

  Future<void> updatePersonalInfo({
    String? name,
    String? bloodGroup,
    String? phone,
  }) async {
    final auth = _ref.read(authControllerProvider);
    if (auth.user == null) return;
    final nextName = name ?? state.name;
    final nextPhone = phone ?? state.phone;
    final nextBlood = bloodGroup ?? state.bloodGroup;
    await _ref.read(clinicalRepoProvider).updatePatientProfileInfo(
          userId: auth.user!.id,
          fullName: nextName,
          phone: nextPhone,
          bloodGroup: nextBlood,
        );
    state = state.copyWith(
      name: nextName,
      phone: nextPhone,
      bloodGroup: nextBlood,
    );
    await _ref.read(authControllerProvider.notifier).refreshProfile();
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

  Future<void> addEmergencyContact({
    required String name,
    required String relation,
    required String phone,
  }) async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    await _ref.read(clinicalRepoProvider).addEmergencyContact(
          patientId: uid,
          name: name,
          relation: relation,
          phone: phone,
        );
    await load();
  }

  Future<void> toggleEmergencyContactNotify(String id) async {
    final current =
        state.emergencyContacts.where((c) => c.id == id).firstOrNull;
    if (current == null) return;
    await _ref.read(clinicalRepoProvider).toggleEmergencyContactNotify(
          contactId: id,
          notify: !current.notifyOnSos,
        );
    await load();
  }
}

final userProfileProvider =
    StateNotifierProvider<UserProfileNotifier, UserProfile>(
  (ref) => UserProfileNotifier(ref),
);

final verifiedDoctorsProvider =
    FutureProvider<List<VerifiedDoctorSummary>>((ref) async {
  final auth = ref.watch(authControllerProvider);
  if (auth.user == null) return const [];
  return ref.watch(clinicalRepoProvider).fetchVerifiedDoctors();
});

final doctorAvailableSlotsProvider = FutureProvider.family<
    List<AppointmentSlotModel>, String>((ref, doctorId) async {
  final client = ref.watch(supabaseClientProvider);
  final channel = client
      .channel('slots_watch_$doctorId')
      .onPostgresChanges(
        event: PostgresChangeEvent.all,
        schema: 'public',
        table: 'appointment_slots',
        filter: PostgresChangeFilter(
          type: PostgresChangeFilterType.eq,
          column: 'doctor_id',
          value: doctorId,
        ),
        callback: (_) => ref.invalidateSelf(),
      )
      .subscribe();
  ref.onDispose(() => channel.unsubscribe());

  return ref.watch(clinicalRepoProvider).fetchDoctorAvailableSlots(doctorId);
});

class AppointmentsController
    extends StateNotifier<AsyncValue<List<AppointmentRecord>>> {
  AppointmentsController(this._ref) : super(const AsyncValue.loading()) {
    _init();
  }

  final Ref _ref;
  RealtimeChannel? _channel;

  Future<void> _init() async {
    final auth = _ref.watch(authControllerProvider);
    final user = auth.user;
    if (user == null) {
      state = const AsyncValue.data([]);
      return;
    }

    await refresh();

    final col = auth.role == UserRole.doctor ? 'doctor_id' : 'patient_id';
    _channel?.unsubscribe();
    _channel = _ref
        .read(supabaseClientProvider)
        .channel('appointments_${user.id}')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'appointments',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: col,
            value: user.id,
          ),
          callback: (_) => refresh(),
        )
        .subscribe();
  }

  Future<void> refresh() async {
    final auth = _ref.read(authControllerProvider);
    final user = auth.user;
    if (user == null) return;
    try {
      final list = await _ref.read(clinicalRepoProvider).fetchAppointmentsForUser(
            userId: user.id,
            isDoctor: auth.role == UserRole.doctor,
          );
      if (!mounted) return;
      state = AsyncValue.data(list);
    } catch (e, st) {
      if (!mounted) return;
      state = AsyncValue.error(e, st);
    }
  }

  Future<void> bookSlot({
    required String slotId,
    required String accessibilityMode,
    String? reason,
  }) async {
    await _ref.read(clinicalRepoProvider).bookSlotAtomically(
          slotId: slotId,
          accessibilityMode: accessibilityMode,
          reason: reason,
        );
    await refresh();
  }

  Future<void> updateStatus({
    required String appointmentId,
    required String newStatus,
  }) async {
    await _ref.read(clinicalRepoProvider).updateAppointmentStatus(
          appointmentId: appointmentId,
          newStatus: newStatus,
        );
    await refresh();
  }

  @override
  void dispose() {
    _channel?.unsubscribe();
    super.dispose();
  }
}

final appointmentsControllerProvider = StateNotifierProvider<
    AppointmentsController, AsyncValue<List<AppointmentRecord>>>(
  (ref) => AppointmentsController(ref),
);

final upcomingAppointmentProvider = Provider<AppointmentRecord?>((ref) {
  final list = ref.watch(appointmentsControllerProvider).valueOrNull ?? const [];
  for (final apt in list) {
    if (apt.isActiveUpcoming) return apt;
  }
  return null;
});

final doctorOwnSlotsProvider =
    FutureProvider<List<AppointmentSlotModel>>((ref) async {
  final auth = ref.watch(authControllerProvider);
  if (auth.user == null || auth.role != UserRole.doctor) return const [];
  final uid = auth.user!.id;

  final ch = _subscribeSlots(ref, uid);
  ref.onDispose(() => ch.unsubscribe());

  return ref.watch(clinicalRepoProvider).fetchDoctorOwnSlots(uid);
});

RealtimeChannel _subscribeSlots(Ref ref, String uid) {
  return ref
      .watch(supabaseClientProvider)
      .channel('doc_own_slots_$uid')
      .onPostgresChanges(
        event: PostgresChangeEvent.all,
        schema: 'public',
        table: 'appointment_slots',
        filter: PostgresChangeFilter(
          type: PostgresChangeFilterType.eq,
          column: 'doctor_id',
          value: uid,
        ),
        callback: (_) => ref.invalidateSelf(),
      )
      .subscribe();
}

final doctorBlockedDatesProvider = FutureProvider<List<String>>((ref) async {
  final auth = ref.watch(authControllerProvider);
  if (auth.user == null || auth.role != UserRole.doctor) return const [];
  return ref.watch(clinicalRepoProvider).fetchBlockedDates(auth.user!.id);
});

final doctorCarePatientsProvider =
    FutureProvider<List<CareRelationshipPatient>>((ref) async {
  final auth = ref.watch(authControllerProvider);
  if (auth.user == null || auth.role != UserRole.doctor) return const [];
  ref.watch(appointmentsControllerProvider);
  return ref.watch(clinicalRepoProvider).fetchDoctorCarePatients(auth.user!.id);
});

class IncomingCallNotifier extends StateNotifier<CallSessionModel?> {
  IncomingCallNotifier(this._ref) : super(null) {
    _init();
  }

  final Ref _ref;
  RealtimeChannel? _channel;

  Future<void> _init() async {
    final user = _ref.watch(authControllerProvider).user;
    if (user == null) {
      state = null;
      return;
    }

    try {
      final latest = await _ref
          .read(clinicalRepoProvider)
          .fetchLatestRingingCallForUser(user.id);
      if (latest != null) state = latest;
    } catch (_) {}

    _channel?.unsubscribe();
    _channel = _ref
        .read(supabaseClientProvider)
        .channel('incoming_calls_${user.id}')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'call_sessions',
          callback: (payload) async {
            final row = payload.newRecord;
            if (row.isEmpty) return;
            final isParticipant =
                row['doctor_id'] == user.id || row['patient_id'] == user.id;
            if (!isParticipant) return;
            final status = row['status'] as String?;
            if (status == 'ringing' && row['initiator_id'] != user.id) {
              final hydrated = await _ref
                  .read(clinicalRepoProvider)
                  .fetchCallSessionById(row['id'] as String);
              state = hydrated;
            } else if (state != null &&
                row['id'] == state!.id &&
                (status == 'accepted' ||
                    status == 'active' ||
                    status == 'ended' ||
                    status == 'declined' ||
                    status == 'missed')) {
              state = null;
            }
          },
        )
        .subscribe();
  }

  void dismiss() => state = null;

  @override
  void dispose() {
    _channel?.unsubscribe();
    super.dispose();
  }
}

final incomingCallProvider =
    StateNotifierProvider<IncomingCallNotifier, CallSessionModel?>(
  (ref) => IncomingCallNotifier(ref),
);

class NotificationsNotifier extends StateNotifier<List<AppNotificationItem>> {
  NotificationsNotifier(this._ref) : super(const []) {
    _init();
  }

  final Ref _ref;
  RealtimeChannel? _channel;

  Future<void> _init() async {
    final user = _ref.watch(authControllerProvider).user;
    if (user == null) {
      state = const [];
      return;
    }
    await refresh();
    _channel?.unsubscribe();
    _channel = _ref
        .read(supabaseClientProvider)
        .channel('notifications_${user.id}')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'notifications',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'user_id',
            value: user.id,
          ),
          callback: (_) => refresh(),
        )
        .subscribe();
  }

  Future<void> refresh() async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    try {
      final items = await _ref.read(clinicalRepoProvider).fetchNotifications(uid);
      if (!mounted) return;
      state = items;
    } catch (_) {}
  }

  Future<void> markAsRead(String id) async {
    await _ref.read(clinicalRepoProvider).markNotificationRead(id);
    state = [
      for (final n in state)
        if (n.id == id) n.copyWith(isRead: true) else n,
    ];
  }

  Future<void> markAllRead() async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    await _ref.read(clinicalRepoProvider).markAllNotificationsRead(uid);
    state = [for (final n in state) n.copyWith(isRead: true)];
  }

  @override
  void dispose() {
    _channel?.unsubscribe();
    super.dispose();
  }
}

final notificationsProvider =
    StateNotifierProvider<NotificationsNotifier, List<AppNotificationItem>>(
  (ref) => NotificationsNotifier(ref),
);

final unreadNotificationsCountProvider = Provider<int>(
  (ref) => ref.watch(notificationsProvider).where((n) => !n.isRead).length,
);

class CareBoardNotifier extends StateNotifier<List<CareTask>> {
  CareBoardNotifier(this._ref) : super(const []) {
    _init();
  }

  final Ref _ref;
  RealtimeChannel? _channel;

  Future<void> _init() async {
    final auth = _ref.watch(authControllerProvider);
    final user = auth.user;
    if (user == null || auth.role != UserRole.patient) {
      state = const [];
      return;
    }
    await refresh();
    _channel?.unsubscribe();
    _channel = _ref
        .read(supabaseClientProvider)
        .channel('care_memos_${user.id}')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'consultation_memos',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'patient_id',
            value: user.id,
          ),
          callback: (_) => refresh(),
        )
        .subscribe();
  }

  Future<void> refresh() async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    try {
      final memos = await _ref.read(clinicalRepoProvider).fetchCareMemos(uid);
      if (!mounted) return;
      state = memos;
    } catch (_) {}
  }

  Future<void> moveTask(String id, CareColumn targetColumn) async {
    await _ref
        .read(clinicalRepoProvider)
        .updateCareMemo(id, column: targetColumn);
    await refresh();
  }

  Future<void> confirmMedicationSchedule(String id, String timeLabel) async {
    await _ref.read(clinicalRepoProvider).updateCareMemo(
          id,
          column: CareColumn.scheduled,
          scheduledTimeLabel: timeLabel,
          isConfirmed: true,
        );
    await refresh();
  }

  Future<void> confirmMedicationTaken(String id) async {
    await _ref.read(clinicalRepoProvider).updateCareMemo(
          id,
          column: CareColumn.completed,
          isConfirmed: true,
        );
    await refresh();
  }

  Future<void> confirmFollowUpSlot(String id, String slotLabel) async {
    await _ref.read(clinicalRepoProvider).updateCareMemo(
          id,
          column: CareColumn.scheduled,
          scheduledSlotLabel: slotLabel,
          isConfirmed: true,
        );
    await refresh();
  }

  Future<void> addCustomTask({
    required String title,
    required String description,
    required CareTaskType type,
    CareTaskSource source = CareTaskSource.doctorApproved,
  }) async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    await _ref.read(clinicalRepoProvider).insertCareMemo(
          patientId: uid,
          title: title,
          description: description,
          type: type,
          source: source,
          dueDateLabel: 'Added today',
        );
    await refresh();
  }

  @override
  void dispose() {
    _channel?.unsubscribe();
    super.dispose();
  }
}

final careBoardProvider =
    StateNotifierProvider<CareBoardNotifier, List<CareTask>>(
  (ref) => CareBoardNotifier(ref),
);

class FamilyTreeNotifier extends StateNotifier<List<FamilyMember>> {
  FamilyTreeNotifier(this._ref) : super(const []) {
    refresh();
  }
  final Ref _ref;

  Future<void> refresh() async {
    final auth = _ref.watch(authControllerProvider);
    if (auth.user == null || auth.role != UserRole.patient) return;
    try {
      final members = await _ref
          .read(clinicalRepoProvider)
          .fetchFamilyMembers(auth.user!.id);
      if (!mounted) return;
      state = members;
    } catch (_) {}
  }

  Future<void> toggleConsentVisibility(String id) async {
    final m = state.where((e) => e.id == id).firstOrNull;
    if (m == null) return;
    await _ref.read(clinicalRepoProvider).toggleFamilyMemberConsent(
          memberId: id,
          consentVisible: !m.consentVisible,
        );
    await refresh();
  }

  Future<void> addMember({
    required String name,
    required String relation,
    required int generation,
    required int age,
    required String bloodGroup,
    required List<String> conditions,
    required ConditionCategory category,
    required bool consentVisible,
  }) async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    await _ref.read(clinicalRepoProvider).addFamilyMember(
          ownerPatientId: uid,
          fullName: name,
          relation: relation,
          generation: generation,
          age: age,
          bloodGroup: bloodGroup,
          conditions: conditions,
          category: category,
          consentVisible: consentVisible,
        );
    await refresh();
  }
}

final familyTreeProvider =
    StateNotifierProvider<FamilyTreeNotifier, List<FamilyMember>>(
  (ref) => FamilyTreeNotifier(ref),
);

class MedicalRecordsNotifier extends StateNotifier<List<MedicalRecordItem>> {
  MedicalRecordsNotifier(this._ref) : super(const []) {
    refresh();
  }
  final Ref _ref;

  Future<void> refresh() async {
    final uid = _ref.watch(authControllerProvider).user?.id;
    if (uid == null) return;
    try {
      final records = await _ref.read(clinicalRepoProvider).fetchMedicalRecords(uid);
      if (!mounted) return;
      state = records;
    } catch (_) {}
  }

  Future<DocumentUploadProgress?> uploadDocument({
    required String fileName,
    required Uint8List bytes,
    required DocumentCategory category,
    String? summary,
  }) async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return null;
    DocumentUploadProgress? finalUpdate;
    await for (final update in _ref.read(supabaseStorageProvider).uploadMedicalDocument(
          patientId: uid,
          fileName: fileName,
          bytes: bytes,
          category: category,
          summary: summary,
        )) {
      finalUpdate = update;
    }
    await refresh();
    return finalUpdate;
  }

  Future<String> getSignedUrl(MedicalRecordItem item) async {
    final raw = item.localPath ?? '';
    final parts = raw.split('::');
    if (parts.length != 2) {
      throw StateError('Missing storage reference.');
    }
    return _ref.read(supabaseStorageProvider).createShortLivedSignedUrl(
          bucketId: parts[0],
          storagePath: parts[1],
        );
  }

  Future<void> deleteRecord(MedicalRecordItem item) async {
    final raw = item.localPath ?? '';
    final parts = raw.split('::');
    if (parts.length == 2) {
      await _ref.read(supabaseStorageProvider).deleteMedicalDocument(
            recordId: item.id,
            bucketId: parts[0],
            storagePath: parts[1],
          );
    }
    await refresh();
  }
}

final medicalRecordsProvider =
    StateNotifierProvider<MedicalRecordsNotifier, List<MedicalRecordItem>>(
  (ref) => MedicalRecordsNotifier(ref),
);

class DoctorAccessNotifier extends StateNotifier<List<DoctorAccessPermission>> {
  DoctorAccessNotifier(this._ref) : super(const []) {
    _init();
  }
  final Ref _ref;
  RealtimeChannel? _ch;

  Future<void> _init() async {
    final uid = _ref.watch(authControllerProvider).user?.id;
    if (uid == null) return;
    await refresh();
    _ch?.unsubscribe();
    _ch = _ref
        .read(supabaseClientProvider)
        .channel('access_req_$uid')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'medical_access_requests',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'patient_id',
            value: uid,
          ),
          callback: (_) => refresh(),
        )
        .subscribe();
  }

  Future<void> refresh() async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    try {
      final reqs =
          await _ref.read(clinicalRepoProvider).fetchPatientAccessRequests(uid);
      if (!mounted) return;
      state = reqs;
    } catch (_) {}
  }

  Future<void> toggleAccess(String id) async {
    final current = state.where((p) => p.id == id).firstOrNull;
    if (current == null) return;
    await _ref.read(clinicalRepoProvider).setDoctorAccessConsent(
          requestId: id,
          approve: !current.hasAccess,
        );
    await refresh();
  }

  @override
  void dispose() {
    _ch?.unsubscribe();
    super.dispose();
  }
}

final doctorAccessProvider =
    StateNotifierProvider<DoctorAccessNotifier, List<DoctorAccessPermission>>(
  (ref) => DoctorAccessNotifier(ref),
);

class PainMapNotifier extends StateNotifier<List<PainLogEntry>> {
  PainMapNotifier(this._ref) : super(const []) {
    refresh();
  }
  final Ref _ref;

  Future<void> refresh() async {
    final uid = _ref.watch(authControllerProvider).user?.id;
    if (uid == null) return;
    try {
      final logs = await _ref.read(clinicalRepoProvider).fetchPainLogs(uid);
      if (!mounted) return;
      state = logs;
    } catch (_) {}
  }

  Future<void> addPainEntry({
    required PainRegion region,
    required int intensity,
    required String painType,
    required String duration,
    bool detectedByCamera = false,
  }) async {
    final uid = _ref.read(authControllerProvider).user?.id;
    if (uid == null) return;
    await _ref.read(clinicalRepoProvider).insertPainLog(
          patientId: uid,
          region: region,
          intensity: intensity,
          painType: painType,
          duration: duration,
          detectedByCamera: detectedByCamera,
        );
    await refresh();
  }
}

final painLogsProvider =
    StateNotifierProvider<PainMapNotifier, List<PainLogEntry>>(
  (ref) => PainMapNotifier(ref),
);

List<PainRegion> get anatomicalPainRegions => DemoRepositories.painRegions;
