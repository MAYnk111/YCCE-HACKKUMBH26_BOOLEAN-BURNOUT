enum UserRole {
  patient('patient'),
  doctor('doctor');

  const UserRole(this.dbValue);
  final String dbValue;

  static UserRole fromDb(String? raw) =>
      raw == 'doctor' ? UserRole.doctor : UserRole.patient;
}

enum DoctorVerificationStatus {
  pending('pending', 'Pending Verification'),
  verified('verified', 'Verified Doctor'),
  rejected('rejected', 'Verification Declined');

  const DoctorVerificationStatus(this.dbValue, this.label);
  final String dbValue;
  final String label;

  static DoctorVerificationStatus fromDb(String? raw) {
    return switch (raw) {
      'verified' => DoctorVerificationStatus.verified,
      'rejected' => DoctorVerificationStatus.rejected,
      _ => DoctorVerificationStatus.pending,
    };
  }
}

class VerifiedDoctorSummary {
  const VerifiedDoctorSummary({
    required this.userId,
    required this.fullName,
    required this.specialization,
    required this.qualifications,
    required this.experienceYears,
    required this.consultationDetails,
    required this.consultationFee,
    required this.hospital,
    required this.languages,
    required this.accessibilitySupport,
    required this.isAcceptingConsultations,
    this.avatarPath,
    this.signedAvatarUrl,
  });

  final String userId;
  final String fullName;
  final String specialization;
  final String qualifications;
  final int experienceYears;
  final String consultationDetails;
  final double consultationFee;
  final String hospital;
  final List<String> languages;
  final List<String> accessibilitySupport;
  final bool isAcceptingConsultations;
  final String? avatarPath;
  final String? signedAvatarUrl;

  String get initials {
    final parts = fullName
        .replaceFirst(RegExp(r'^Dr\.?\s+', caseSensitive: false), '')
        .trim()
        .split(RegExp(r'\s+'))
        .where((e) => e.isNotEmpty)
        .take(2)
        .toList();
    if (parts.isEmpty) return 'DR';
    return parts.map((e) => e[0].toUpperCase()).join();
  }

  factory VerifiedDoctorSummary.fromMap(Map<String, dynamic> map) {
    return VerifiedDoctorSummary(
      userId: map['user_id'] as String,
      fullName: (map['full_name'] as String?) ?? 'Doctor',
      specialization: (map['specialization'] as String?) ?? 'General Physician',
      qualifications: (map['qualifications'] as String?) ?? 'MBBS',
      experienceYears: (map['experience_years'] as num?)?.toInt() ?? 0,
      consultationDetails: (map['consultation_details'] as String?) ?? '',
      consultationFee: (map['consultation_fee'] as num?)?.toDouble() ?? 0,
      hospital: (map['hospital'] as String?) ?? 'Cedalion Tele-Clinic',
      languages: List<String>.from(
        (map['languages'] as List?) ?? const ['English'],
      ),
      accessibilitySupport: List<String>.from(
        (map['accessibility_support'] as List?) ??
            const ['Live Captions', '3D Avatar'],
      ),
      isAcceptingConsultations:
          (map['is_accepting_consultations'] as bool?) ?? true,
      avatarPath: map['avatar_path'] as String?,
    );
  }
}

class AppointmentSlotModel {
  const AppointmentSlotModel({
    required this.id,
    required this.doctorId,
    required this.startsAt,
    required this.endsAt,
    required this.durationMinutes,
    required this.status,
  });

  final String id;
  final String doctorId;
  final DateTime startsAt;
  final DateTime endsAt;
  final int durationMinutes;
  final String status; // available, booked, blocked, cancelled

  bool get isAvailable =>
      status == 'available' && startsAt.isAfter(DateTime.now());

  factory AppointmentSlotModel.fromMap(Map<String, dynamic> map) {
    return AppointmentSlotModel(
      id: map['id'] as String,
      doctorId: map['doctor_id'] as String,
      startsAt: DateTime.parse(map['starts_at'] as String).toLocal(),
      endsAt: DateTime.parse(map['ends_at'] as String).toLocal(),
      durationMinutes: (map['duration_minutes'] as num?)?.toInt() ?? 30,
      status: (map['status'] as String?) ?? 'available',
    );
  }
}

class AppointmentRecord {
  const AppointmentRecord({
    required this.id,
    required this.doctorId,
    required this.patientId,
    required this.scheduledStart,
    required this.scheduledEnd,
    required this.status,
    required this.accessibilityMode,
    this.slotId,
    this.reason,
    this.summaryNotes,
    this.doctorName,
    this.doctorSpecialty,
    this.patientName,
    this.patientPhone,
  });

  final String id;
  final String? slotId;
  final String doctorId;
  final String patientId;
  final DateTime scheduledStart;
  final DateTime scheduledEnd;
  final String status; // pending, confirmed, declined, completed, cancelled
  final String accessibilityMode;
  final String? reason;
  final String? summaryNotes;
  final String? doctorName;
  final String? doctorSpecialty;
  final String? patientName;
  final String? patientPhone;

  bool get isActiveUpcoming =>
      (status == 'pending' || status == 'confirmed') &&
      scheduledEnd.isAfter(DateTime.now().subtract(const Duration(hours: 2)));

  factory AppointmentRecord.fromMap(Map<String, dynamic> map) {
    final doctorJoin = map['doctor'] as Map<String, dynamic>?;
    final patientJoin = map['patient'] as Map<String, dynamic>?;
    return AppointmentRecord(
      id: map['id'] as String,
      slotId: map['slot_id'] as String?,
      doctorId: map['doctor_id'] as String,
      patientId: map['patient_id'] as String,
      scheduledStart: DateTime.parse(map['scheduled_start'] as String).toLocal(),
      scheduledEnd: DateTime.parse(map['scheduled_end'] as String).toLocal(),
      status: (map['status'] as String?) ?? 'pending',
      accessibilityMode: (map['accessibility_mode'] as String?) ?? 'Deaf + Speech',
      reason: map['reason'] as String?,
      summaryNotes: map['summary_notes'] as String?,
      doctorName: doctorJoin?['full_name'] as String?,
      doctorSpecialty: doctorJoin?['specialization'] as String?,
      patientName: patientJoin?['full_name'] as String?,
      patientPhone: patientJoin?['phone'] as String?,
    );
  }
}

class CallSessionModel {
  const CallSessionModel({
    required this.id,
    required this.doctorId,
    required this.patientId,
    required this.initiatorId,
    required this.channelName,
    required this.status,
    this.appointmentId,
    this.startedAt,
    this.endedAt,
    this.endedBy,
    this.doctorName,
    this.patientName,
  });

  final String id;
  final String? appointmentId;
  final String doctorId;
  final String patientId;
  final String initiatorId;
  final String channelName;
  final String status; // ringing, accepted, declined, active, ended, missed
  final DateTime? startedAt;
  final DateTime? endedAt;
  final String? endedBy;
  final String? doctorName;
  final String? patientName;

  bool get isLiveOrRinging =>
      status == 'ringing' || status == 'accepted' || status == 'active';

  factory CallSessionModel.fromMap(Map<String, dynamic> map) {
    return CallSessionModel(
      id: map['id'] as String,
      appointmentId: map['appointment_id'] as String?,
      doctorId: map['doctor_id'] as String,
      patientId: map['patient_id'] as String,
      initiatorId: map['initiator_id'] as String,
      channelName: map['channel_name'] as String,
      status: (map['status'] as String?) ?? 'ringing',
      startedAt: map['started_at'] != null
          ? DateTime.parse(map['started_at'] as String).toLocal()
          : null,
      endedAt: map['ended_at'] != null
          ? DateTime.parse(map['ended_at'] as String).toLocal()
          : null,
      endedBy: map['ended_by'] as String?,
      doctorName: (map['doctor'] as Map<String, dynamic>?)?['full_name'] as String?,
      patientName: (map['patient'] as Map<String, dynamic>?)?['full_name'] as String?,
    );
  }
}

class CareRelationshipPatient {
  const CareRelationshipPatient({
    required this.patientId,
    required this.fullName,
    required this.email,
    required this.phone,
    required this.accessibilityMode,
    required this.bloodGroup,
    required this.allergies,
    required this.chronicConditions,
    required this.accessStatus,
    this.dateOfBirth,
    this.consentFamilyShare = true,
  });

  final String patientId;
  final String fullName;
  final String email;
  final String phone;
  final String accessibilityMode;
  final String bloodGroup;
  final List<String> allergies;
  final List<String> chronicConditions;
  final String accessStatus; // none, pending, approved, revoked, declined
  final String? dateOfBirth;
  final bool consentFamilyShare;
}
