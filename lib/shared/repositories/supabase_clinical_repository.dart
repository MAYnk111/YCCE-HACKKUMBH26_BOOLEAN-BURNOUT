import 'package:flutter/material.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';
import '../models/accessibility_settings.dart';
import '../models/backend_models.dart';
import '../models/care_task.dart';
import '../models/doctor.dart';
import '../models/family_member.dart';
import '../models/medical_record.dart';
import '../models/pain_entry.dart';
import '../models/user_profile.dart';
import '../../core/services/interfaces.dart';

const _uuid = Uuid();

class SupabaseClinicalRepository {
  SupabaseClinicalRepository(this._client);

  final SupabaseClient _client;

  String? get currentUserId => _client.auth.currentUser?.id;

  // --------------------------------------------------------------------------
  // Doctor Discovery & Real-Time Slots
  // --------------------------------------------------------------------------

  Future<List<VerifiedDoctorSummary>> fetchVerifiedDoctors() async {
    final rows = await _client
        .from('public_verified_doctors')
        .select()
        .order('full_name');

    final list = <VerifiedDoctorSummary>[];
    for (final raw in rows) {
      final doc = VerifiedDoctorSummary.fromMap(raw);
      String? signedUrl;
      if (doc.avatarPath != null && doc.avatarPath!.isNotEmpty) {
        try {
          signedUrl = await _client.storage
              .from('profile-pictures')
              .createSignedUrl(doc.avatarPath!, 3600);
        } catch (_) {}
      }
      list.add(
        VerifiedDoctorSummary(
          userId: doc.userId,
          fullName: doc.fullName,
          specialization: doc.specialization,
          qualifications: doc.qualifications,
          experienceYears: doc.experienceYears,
          consultationDetails: doc.consultationDetails,
          consultationFee: doc.consultationFee,
          hospital: doc.hospital,
          languages: doc.languages,
          accessibilitySupport: doc.accessibilitySupport,
          isAcceptingConsultations: doc.isAcceptingConsultations,
          avatarPath: doc.avatarPath,
          signedAvatarUrl: signedUrl,
        ),
      );
    }
    return list;
  }

  Future<List<AppointmentSlotModel>> fetchDoctorAvailableSlots(
    String doctorId,
  ) async {
    final nowIso = DateTime.now().toUtc().toIso8601String();
    final rows = await _client
        .from('appointment_slots')
        .select()
        .eq('doctor_id', doctorId)
        .eq('status', 'available')
        .gt('starts_at', nowIso)
        .order('starts_at');
    return rows.map(AppointmentSlotModel.fromMap).toList();
  }

  Future<List<AppointmentSlotModel>> fetchDoctorOwnSlots(String doctorId) async {
    final rows = await _client
        .from('appointment_slots')
        .select()
        .eq('doctor_id', doctorId)
        .order('starts_at');
    return rows.map(AppointmentSlotModel.fromMap).toList();
  }

  Future<void> createDoctorSlots({
    required String doctorId,
    required List<DateTime> startTimes,
    required int durationMinutes,
  }) async {
    final payload = startTimes.map((start) {
      final end = start.add(Duration(minutes: durationMinutes));
      return {
        'doctor_id': doctorId,
        'starts_at': start.toUtc().toIso8601String(),
        'ends_at': end.toUtc().toIso8601String(),
        'duration_minutes': durationMinutes,
        'status': 'available',
      };
    }).toList();

    await _client.from('appointment_slots').upsert(
          payload,
          onConflict: 'doctor_id,starts_at',
          ignoreDuplicates: true,
        );
  }

  Future<void> deleteUnbookedSlot(String slotId) async {
    await _client
        .from('appointment_slots')
        .delete()
        .eq('id', slotId)
        .neq('status', 'booked');
  }

  Future<void> blockDoctorDate({
    required String doctorId,
    required DateTime date,
    String? note,
  }) async {
    final dateStr =
        '${date.year.toString().padLeft(4, '0')}-${date.month.toString().padLeft(2, '0')}-${date.day.toString().padLeft(2, '0')}';
    await _client.from('doctor_availability').insert({
      'doctor_id': doctorId,
      'is_blocked': true,
      'blocked_date': dateStr,
      'note': note ?? 'Unavailable',
    });

    final dayStart = DateTime(date.year, date.month, date.day).toUtc();
    final dayEnd = dayStart.add(const Duration(days: 1));
    await _client
        .from('appointment_slots')
        .update({'status': 'blocked'})
        .eq('doctor_id', doctorId)
        .eq('status', 'available')
        .gte('starts_at', dayStart.toIso8601String())
        .lt('starts_at', dayEnd.toIso8601String());
  }

  Future<List<String>> fetchBlockedDates(String doctorId) async {
    final rows = await _client
        .from('doctor_availability')
        .select('blocked_date')
        .eq('doctor_id', doctorId)
        .eq('is_blocked', true);
    return rows
        .map((e) => e['blocked_date'] as String?)
        .whereType<String>()
        .toList();
  }

  // --------------------------------------------------------------------------
  // Atomic Booking & Appointments
  // --------------------------------------------------------------------------

  Future<String> bookSlotAtomically({
    required String slotId,
    required String accessibilityMode,
    String? reason,
  }) async {
    final id = await _client.rpc<String>(
      'book_appointment_slot',
      params: {
        'p_slot_id': slotId,
        'p_accessibility_mode': accessibilityMode,
        'p_reason': reason,
      },
    );
    return id;
  }

  Future<void> updateAppointmentStatus({
    required String appointmentId,
    required String newStatus,
  }) async {
    await _client.rpc<void>(
      'update_appointment_status',
      params: {
        'p_appointment_id': appointmentId,
        'p_new_status': newStatus,
      },
    );
  }

  Future<List<AppointmentRecord>> fetchAppointmentsForUser({
    required String userId,
    required bool isDoctor,
  }) async {
    final col = isDoctor ? 'doctor_id' : 'patient_id';
    final rows = await _client
        .from('appointments')
        .select(
          '*, doctor:doctor_profiles!appointments_doctor_id_fkey(full_name, specialization), patient:profiles!appointments_patient_id_fkey(full_name, phone)',
        )
        .eq(col, userId)
        .order('scheduled_start', ascending: false);

    return rows.map(AppointmentRecord.fromMap).toList();
  }

  // --------------------------------------------------------------------------
  // Doctor Care-Relationship Patients & Consent Access Requests
  // --------------------------------------------------------------------------

  Future<List<CareRelationshipPatient>> fetchDoctorCarePatients(
    String doctorId,
  ) async {
    final appts = await _client
        .from('appointments')
        .select('patient_id')
        .eq('doctor_id', doctorId)
        .inFilter('status', ['pending', 'confirmed', 'completed']);

    final patientIds = {
      for (final a in appts) a['patient_id'] as String,
    }.toList();
    if (patientIds.isEmpty) return const [];

    final profiles = await _client
        .from('profiles')
        .select()
        .inFilter('id', patientIds);
    final patProfiles = await _client
        .from('patient_profiles')
        .select()
        .inFilter('user_id', patientIds);
    final accessReqs = await _client
        .from('medical_access_requests')
        .select()
        .eq('doctor_id', doctorId)
        .inFilter('patient_id', patientIds);

    final patMap = {for (final p in patProfiles) p['user_id'] as String: p};
    final reqMap = {for (final r in accessReqs) r['patient_id'] as String: r};

    return profiles.map((prof) {
      final pid = prof['id'] as String;
      final pp = patMap[pid];
      final req = reqMap[pid];
      return CareRelationshipPatient(
        patientId: pid,
        fullName: (prof['full_name'] as String?) ?? 'Patient',
        email: (prof['email'] as String?) ?? '',
        phone: (prof['phone'] as String?) ?? '',
        accessibilityMode:
            (pp?['accessibility_mode'] as String?) ?? 'combined',
        bloodGroup: (pp?['blood_group'] as String?) ?? 'Unknown',
        allergies: List<String>.from((pp?['allergies'] as List?) ?? const []),
        chronicConditions: List<String>.from(
          (pp?['chronic_conditions'] as List?) ?? const [],
        ),
        accessStatus: (req?['status'] as String?) ?? 'none',
        dateOfBirth: pp?['date_of_birth'] as String?,
        consentFamilyShare: (pp?['consent_family_share'] as bool?) ?? true,
      );
    }).toList();
  }

  Future<void> requestPatientRecordAccess({
    required String doctorId,
    required String patientId,
    required String doctorName,
  }) async {
    await _client.from('medical_access_requests').upsert(
      {
        'doctor_id': doctorId,
        'patient_id': patientId,
        'status': 'pending',
        'scope_summary':
            'Medical records, lab reports, pain logs & consented family history',
      },
      onConflict: 'patient_id,doctor_id',
    );

    await _client.from('notifications').insert({
      'user_id': patientId,
      'category': 'doctor_access',
      'title': 'Medical Record Access Request',
      'body':
          '$doctorName requested consent to view your medical records and family history.',
      'action_route': '/health-hub',
      'metadata': {'doctor_id': doctorId},
    });
  }

  Future<List<DoctorAccessPermission>> fetchPatientAccessRequests(
    String patientId,
  ) async {
    final rows = await _client
        .from('medical_access_requests')
        .select(
          '*, doctor:doctor_profiles!medical_access_requests_doctor_id_fkey(full_name, specialization)',
        )
        .eq('patient_id', patientId)
        .order('updated_at', ascending: false);

    return rows.map((r) {
      final doc = r['doctor'] as Map<String, dynamic>?;
      final status = (r['status'] as String?) ?? 'pending';
      return DoctorAccessPermission(
        id: r['id'] as String,
        doctorName: (doc?['full_name'] as String?) ?? 'Doctor',
        specialty: (doc?['specialization'] as String?) ?? 'Specialist',
        hasAccess: status == 'approved',
        expiresLabel: status == 'approved'
            ? 'Consent approved'
            : (status == 'pending' ? 'Pending your approval' : 'Access $status'),
        scopeSummary: (r['scope_summary'] as String?) ?? 'Medical Records',
      );
    }).toList();
  }

  Future<void> setDoctorAccessConsent({
    required String requestId,
    required bool approve,
  }) async {
    await _client.from('medical_access_requests').update({
      'status': approve ? 'approved' : 'revoked',
      'expires_at': approve
          ? DateTime.now().add(const Duration(days: 14)).toUtc().toIso8601String()
          : null,
    }).eq('id', requestId);
  }

  // --------------------------------------------------------------------------
  // Call Sessions & Consultation Transcripts
  // --------------------------------------------------------------------------

  Future<CallSessionModel?> fetchActiveCallForAppointment(
    String appointmentId,
  ) async {
    final cutoff =
        DateTime.now().toUtc().subtract(const Duration(minutes: 30)).toIso8601String();
    final rows = await _client
        .from('call_sessions')
        .select(
          '*, doctor:profiles!call_sessions_doctor_id_fkey(full_name), patient:profiles!call_sessions_patient_id_fkey(full_name)',
        )
        .eq('appointment_id', appointmentId)
        .inFilter('status', ['ringing', 'accepted', 'active'])
        .gt('created_at', cutoff)
        .order('created_at', ascending: false)
        .limit(1);
    if (rows.isEmpty) return null;
    return CallSessionModel.fromMap(rows.first);
  }

  Future<CallSessionModel> createCallInvitation({
    required String doctorId,
    required String patientId,
    required String initiatorId,
    String? appointmentId,
    String? doctorName,
  }) async {
    // Reuse an already-live session for this appointment so Doctor and Patient
    // always converge onto the exact same consultation_id and WebRTC channel.
    if (appointmentId != null) {
      try {
        final existing = await fetchActiveCallForAppointment(appointmentId);
        if (existing != null) {
          return existing;
        }
      } catch (_) {}
    }

    // Close older stale/abandoned sessions for this appointment or care pair.
    try {
      var closeQuery = _client
          .from('call_sessions')
          .update({
            'status': 'ended',
            'ended_at': DateTime.now().toUtc().toIso8601String(),
            'ended_by': initiatorId,
          })
          .inFilter('status', ['ringing', 'accepted', 'active']);
      if (appointmentId != null) {
        closeQuery = closeQuery.eq('appointment_id', appointmentId);
      } else {
        closeQuery = closeQuery
            .eq('doctor_id', doctorId)
            .eq('patient_id', patientId);
      }
      await closeQuery;
    } catch (_) {}

    final channelName = 'cedalion_call_${_uuid.v4().replaceAll('-', '')}';
    final row = await _client
        .from('call_sessions')
        .insert({
          'appointment_id': appointmentId,
          'doctor_id': doctorId,
          'patient_id': patientId,
          'initiator_id': initiatorId,
          'channel_name': channelName,
          'status': 'ringing',
        })
        .select(
          '*, doctor:profiles!call_sessions_doctor_id_fkey(full_name), patient:profiles!call_sessions_patient_id_fkey(full_name)',
        )
        .single();

    final recipientId = initiatorId == doctorId ? patientId : doctorId;
    await _client.from('notifications').insert({
      'user_id': recipientId,
      'category': 'call',
      'title': 'Incoming Video Consultation',
      'body': '${doctorName ?? "Your doctor"} is inviting you to join the live video consultation.',
      'action_route': '/consult',
      'metadata': {'call_session_id': row['id']},
    });

    return CallSessionModel.fromMap(row);
  }

  Future<CallSessionModel?> fetchCallSessionById(String callSessionId) async {
    final row = await _client
        .from('call_sessions')
        .select(
          '*, doctor:profiles!call_sessions_doctor_id_fkey(full_name), patient:profiles!call_sessions_patient_id_fkey(full_name)',
        )
        .eq('id', callSessionId)
        .maybeSingle();
    if (row == null) return null;
    return CallSessionModel.fromMap(row);
  }

  Future<CallSessionModel?> fetchLatestRingingCallForUser(String userId) async {
    final row = await _client
        .from('call_sessions')
        .select(
          '*, doctor:profiles!call_sessions_doctor_id_fkey(full_name), patient:profiles!call_sessions_patient_id_fkey(full_name)',
        )
        .or('doctor_id.eq.$userId,patient_id.eq.$userId')
        .inFilter('status', ['ringing', 'accepted'])
        .neq('initiator_id', userId)
        .order('created_at', ascending: false)
        .limit(1)
        .maybeSingle();
    if (row == null) return null;
    return CallSessionModel.fromMap(row);
  }

  Future<void> updateCallSessionStatus({
    required String callSessionId,
    required String status,
    String? endedBy,
  }) async {
    final patch = <String, dynamic>{'status': status};
    if (status == 'active') {
      patch['started_at'] = DateTime.now().toUtc().toIso8601String();
    } else if (status == 'ended' || status == 'declined') {
      patch['ended_at'] = DateTime.now().toUtc().toIso8601String();
      if (endedBy != null) patch['ended_by'] = endedBy;
    }
    await _client.from('call_sessions').update(patch).eq('id', callSessionId);
  }

  Future<List<TranscriptEntry>> fetchTranscripts(String callSessionId) async {
    final rows = await _client
        .from('consultation_transcripts')
        .select()
        .eq('call_session_id', callSessionId)
        .order('created_at');
    return rows.map((r) {
      final isDoc = r['speaker_role'] == 'doctor';
      final dt = DateTime.parse(r['created_at'] as String).toLocal();
      final hh = dt.hour.toString().padLeft(2, '0');
      final mm = dt.minute.toString().padLeft(2, '0');
      return TranscriptEntry(
        id: r['id'] as String,
        isDoctor: isDoc,
        speakerLabel: isDoc ? 'Doctor' : 'Patient',
        timestampLabel: '$hh:$mm',
        text: r['text'] as String,
        translationLabel: r['translation_label'] as String?,
        confidence: (r['confidence'] as num?)?.toDouble() ?? 1.0,
        isConfirmedByPatient: (r['is_confirmed_by_patient'] as bool?) ?? true,
      );
    }).toList();
  }

  Future<void> insertTranscript({
    required String callSessionId,
    required String speakerId,
    required String speakerRole,
    required String text,
    String? translationLabel,
    double confidence = 1.0,
    bool isConfirmedByPatient = true,
  }) async {
    await _client.from('consultation_transcripts').insert({
      'call_session_id': callSessionId,
      'speaker_id': speakerId,
      'speaker_role': speakerRole,
      'text': text,
      'translation_label': translationLabel,
      'confidence': confidence,
      'is_confirmed_by_patient': isConfirmedByPatient,
    });
  }

  Future<void> confirmOrEditTranscript({
    required String entryId,
    String? correctedText,
  }) async {
    final patch = <String, dynamic>{'is_confirmed_by_patient': true};
    if (correctedText != null) {
      patch['text'] = correctedText;
      patch['confidence'] = 1.0;
    }
    await _client
        .from('consultation_transcripts')
        .update(patch)
        .eq('id', entryId);
  }

  // --------------------------------------------------------------------------
  // Care Board (consultation_memos)
  // --------------------------------------------------------------------------

  Future<List<CareTask>> fetchCareMemos(String patientId) async {
    final rows = await _client
        .from('consultation_memos')
        .select()
        .eq('patient_id', patientId)
        .order('created_at', ascending: false);

    return rows.map((r) {
      return CareTask(
        id: r['id'] as String,
        title: r['title'] as String,
        description: r['description'] as String,
        type: _mapTaskType(r['task_type'] as String?),
        column: _mapColumn(r['column_status'] as String?),
        source: (r['source'] == 'ai_extracted')
            ? CareTaskSource.aiExtracted
            : CareTaskSource.doctorApproved,
        scheduledTimeLabel: r['scheduled_time_label'] as String?,
        scheduledSlotLabel: r['scheduled_slot_label'] as String?,
        dueDateLabel: r['due_date_label'] as String?,
        isConfirmed: (r['is_confirmed'] as bool?) ?? false,
        clinicalNotes: r['clinical_notes'] as String?,
        isDemoData: false,
      );
    }).toList();
  }

  Future<void> insertCareMemo({
    required String patientId,
    required String title,
    required String description,
    required CareTaskType type,
    CareTaskSource source = CareTaskSource.doctorApproved,
    String? doctorId,
    String? appointmentId,
    String? callSessionId,
    String? scheduledTimeLabel,
    String? dueDateLabel,
    String? clinicalNotes,
  }) async {
    await _client.from('consultation_memos').insert({
      'patient_id': patientId,
      'doctor_id': doctorId,
      'appointment_id': appointmentId,
      'call_session_id': callSessionId,
      'title': title,
      'description': description,
      'task_type': _dbTaskType(type),
      'column_status': 'to_do',
      'source': source == CareTaskSource.aiExtracted
          ? 'ai_extracted'
          : 'doctor_approved',
      'scheduled_time_label': scheduledTimeLabel,
      'due_date_label': dueDateLabel,
      'clinical_notes': clinicalNotes,
    });

    await _client.from('notifications').insert({
      'user_id': patientId,
      'category': 'smart_memo',
      'title': 'New Care Memo: $title',
      'body': description,
      'action_route': '/care-board',
    });
  }

  Future<void> updateCareMemo(
    String id, {
    CareColumn? column,
    String? scheduledTimeLabel,
    String? scheduledSlotLabel,
    bool? isConfirmed,
  }) async {
    final patch = <String, dynamic>{};
    if (column != null) {
      patch['column_status'] = _dbColumn(column);
      if (column == CareColumn.completed) {
        patch['completed_at'] = DateTime.now().toUtc().toIso8601String();
      }
    }
    if (scheduledTimeLabel != null) {
      patch['scheduled_time_label'] = scheduledTimeLabel;
    }
    if (scheduledSlotLabel != null) {
      patch['scheduled_slot_label'] = scheduledSlotLabel;
    }
    if (isConfirmed != null) patch['is_confirmed'] = isConfirmed;

    if (patch.isNotEmpty) {
      await _client.from('consultation_memos').update(patch).eq('id', id);
    }
  }

  // --------------------------------------------------------------------------
  // Notifications
  // --------------------------------------------------------------------------

  Future<List<AppNotificationItem>> fetchNotifications(String userId) async {
    final rows = await _client
        .from('notifications')
        .select()
        .eq('user_id', userId)
        .order('created_at', ascending: false)
        .limit(40);

    return rows.map((r) {
      final dt = DateTime.parse(r['created_at'] as String).toLocal();
      final cat = switch (r['category'] as String?) {
        'smart_memo' => NotificationCategory.smartMemo,
        'medication' => NotificationCategory.medication,
        'doctor_access' => NotificationCategory.doctorAccess,
        _ => NotificationCategory.appointment,
      };
      return AppNotificationItem(
        id: r['id'] as String,
        title: r['title'] as String,
        body: r['body'] as String,
        category: cat,
        timeLabel: '${dt.hour.toString().padLeft(2, '0')}:${dt.minute.toString().padLeft(2, '0')}',
        isRead: (r['is_read'] as bool?) ?? false,
        actionRoute: r['action_route'] as String?,
      );
    }).toList();
  }

  Future<void> markNotificationRead(String id) async {
    await _client.from('notifications').update({'is_read': true}).eq('id', id);
  }

  Future<void> markAllNotificationsRead(String userId) async {
    await _client
        .from('notifications')
        .update({'is_read': true})
        .eq('user_id', userId)
        .eq('is_read', false);
  }

  // --------------------------------------------------------------------------
  // Medical Records, Pain Logs, Family Tree, Emergency Contacts, Patient Prefs
  // --------------------------------------------------------------------------

  Future<List<MedicalRecordItem>> fetchMedicalRecords(String patientId) async {
    final rows = await _client
        .from('medical_records')
        .select()
        .eq('patient_id', patientId)
        .order('created_at', ascending: false);

    return rows.map((r) {
      final dt = DateTime.parse(r['created_at'] as String).toLocal();
      final mime = (r['mime_type'] as String?) ?? '';
      return MedicalRecordItem(
        id: r['id'] as String,
        fileName: r['file_name'] as String,
        fileSizeBytes: (r['file_size_bytes'] as num).toInt(),
        category: DocumentCategory.values.firstWhere(
          (c) => c.label == r['category'],
          orElse: () => DocumentCategory.other,
        ),
        dateLabel: '${dt.day}/${dt.month}/${dt.year}',
        doctorName: r['bucket_id'] as String,
        localPath: '${r['bucket_id']}::${r['storage_path']}',
        isImage: mime.startsWith('image/'),
        isPdf: mime == 'application/pdf',
        isLocalDemoFile: false,
        uploadStage: UploadStage.readyLocalDemo,
        summary: r['summary'] as String?,
      );
    }).toList();
  }

  Future<List<PainLogEntry>> fetchPainLogs(String patientId) async {
    final rows = await _client
        .from('pain_logs')
        .select()
        .eq('patient_id', patientId)
        .order('created_at', ascending: false);
    return rows.map((r) {
      final dt = DateTime.parse(r['created_at'] as String).toLocal();
      return PainLogEntry(
        id: r['id'] as String,
        regionId: r['region_id'] as String,
        regionLabel: r['region_label'] as String,
        side: r['body_side'] == 'back' ? BodySide.back : BodySide.front,
        intensity: (r['intensity'] as num).toInt(),
        painType: r['pain_type'] as String,
        duration: r['duration'] as String,
        timestampLabel:
            '${dt.day}/${dt.month} ${dt.hour.toString().padLeft(2, '0')}:${dt.minute.toString().padLeft(2, '0')}',
        detectedByCamera: (r['detected_by_camera'] as bool?) ?? false,
      );
    }).toList();
  }

  Future<void> insertPainLog({
    required String patientId,
    required PainRegion region,
    required int intensity,
    required String painType,
    required String duration,
    bool detectedByCamera = false,
  }) async {
    await _client.from('pain_logs').insert({
      'patient_id': patientId,
      'region_id': region.id,
      'region_label': region.label,
      'body_side': region.side == BodySide.back ? 'back' : 'front',
      'intensity': intensity,
      'pain_type': painType,
      'duration': duration,
      'detected_by_camera': detectedByCamera,
    });
  }

  Future<List<FamilyMember>> fetchFamilyMembers(String patientId) async {
    final rows = await _client
        .from('family_members')
        .select()
        .eq('owner_patient_id', patientId)
        .order('generation');

    return rows.map((r) {
      final name = (r['full_name'] as String?) ?? 'Member';
      final initials = name
          .trim()
          .split(RegExp(r'\s+'))
          .where((e) => e.isNotEmpty)
          .take(2)
          .map((e) => e[0].toUpperCase())
          .join();
      final catName = (r['condition_category'] as String?) ?? 'none';
      return FamilyMember(
        id: r['id'] as String,
        name: name,
        relation: (r['relation'] as String?) ?? 'Relative',
        generation: (r['generation'] as num?)?.toInt() ?? 2,
        age: (r['age'] as num?)?.toInt() ?? 0,
        bloodGroup: (r['blood_group'] as String?) ?? 'Unknown',
        reportedConditions: List<String>.from(
          (r['reported_conditions'] as List?) ?? const [],
        ),
        conditionCategory: ConditionCategory.values.firstWhere(
          (c) => c.name == catName,
          orElse: () => ConditionCategory.none,
        ),
        consentVisible: (r['consent_visible'] as bool?) ?? true,
        initials: initials.isEmpty ? 'FM' : initials,
        avatarBg: const Color(0xFF2B5243),
        notes: r['notes'] as String?,
        isSelf: (r['is_self'] as bool?) ?? false,
        isDemoData: false,
      );
    }).toList();
  }

  Future<void> addFamilyMember({
    required String ownerPatientId,
    required String fullName,
    required String relation,
    required int generation,
    required int age,
    required String bloodGroup,
    required List<String> conditions,
    required ConditionCategory category,
    required bool consentVisible,
  }) async {
    await _client.from('family_members').insert({
      'owner_patient_id': ownerPatientId,
      'full_name': fullName,
      'relation': relation,
      'generation': generation,
      'age': age,
      'blood_group': bloodGroup,
      'reported_conditions': conditions,
      'condition_category': category.name,
      'consent_visible': consentVisible,
    });
  }

  Future<void> toggleFamilyMemberConsent({
    required String memberId,
    required bool consentVisible,
  }) async {
    await _client
        .from('family_members')
        .update({'consent_visible': consentVisible})
        .eq('id', memberId);
  }

  Future<List<EmergencyContact>> fetchEmergencyContacts(
    String patientId,
  ) async {
    final rows = await _client
        .from('emergency_contacts')
        .select()
        .eq('patient_id', patientId)
        .order('created_at');
    return rows
        .map(
          (r) => EmergencyContact(
            id: r['id'] as String,
            name: r['name'] as String,
            relation: r['relation'] as String,
            phone: r['phone'] as String,
            notifyOnSos: (r['notify_on_sos'] as bool?) ?? true,
          ),
        )
        .toList();
  }

  Future<void> addEmergencyContact({
    required String patientId,
    required String name,
    required String relation,
    required String phone,
  }) async {
    await _client.from('emergency_contacts').insert({
      'patient_id': patientId,
      'name': name,
      'relation': relation,
      'phone': phone,
    });
  }

  Future<void> toggleEmergencyContactNotify({
    required String contactId,
    required bool notify,
  }) async {
    await _client
        .from('emergency_contacts')
        .update({'notify_on_sos': notify})
        .eq('id', contactId);
  }

  Future<void> updatePatientAccessibility(
    String userId,
    AccessibilitySettings s,
  ) async {
    await _client.from('patient_profiles').update({
      'accessibility_mode': s.mode.name,
      'high_contrast': s.highContrast,
      'font_scale': s.fontScale,
      'reduced_motion': s.reducedMotion,
      'haptic_alerts': s.hapticAlerts,
      'visual_flash_alerts': s.visualFlashAlerts,
      'live_captions_enabled': s.liveCaptionsEnabled,
      'avatar_speed': s.avatarSpeed,
      'avatar_style': s.avatarStyle.name,
      'sign_language_dialect': s.signLanguageDialect,
    }).eq('user_id', userId);
  }

  Future<void> updatePatientProfileInfo({
    required String userId,
    required String fullName,
    required String phone,
    required String bloodGroup,
  }) async {
    await _client.from('profiles').update({
      'full_name': fullName,
      'phone': phone,
    }).eq('id', userId);
    await _client.from('patient_profiles').update({
      'blood_group': bloodGroup,
    }).eq('user_id', userId);
  }

  CareTaskType _mapTaskType(String? raw) {
    return switch (raw) {
      'medication' => CareTaskType.medication,
      'follow_up' => CareTaskType.followUp,
      'lab_test' => CareTaskType.labTest,
      'symptom_monitoring' => CareTaskType.symptomMonitoring,
      'upload_report' => CareTaskType.uploadReport,
      _ => CareTaskType.doctorInstruction,
    };
  }

  String _dbTaskType(CareTaskType type) {
    return switch (type) {
      CareTaskType.medication => 'medication',
      CareTaskType.followUp => 'follow_up',
      CareTaskType.labTest => 'lab_test',
      CareTaskType.symptomMonitoring => 'symptom_monitoring',
      CareTaskType.uploadReport => 'upload_report',
      CareTaskType.doctorInstruction => 'doctor_instruction',
    };
  }

  CareColumn _mapColumn(String? raw) {
    return switch (raw) {
      'scheduled' => CareColumn.scheduled,
      'completed' => CareColumn.completed,
      _ => CareColumn.toDo,
    };
  }

  String _dbColumn(CareColumn col) {
    return switch (col) {
      CareColumn.toDo => 'to_do',
      CareColumn.scheduled => 'scheduled',
      CareColumn.completed => 'completed',
    };
  }
}
