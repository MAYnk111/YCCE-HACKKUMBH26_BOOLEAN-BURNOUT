import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import '../../core/config/app_env.dart';
import '../../core/services/cedalion_fcm_service.dart';
import '../../core/services/supabase_storage_service.dart';
import '../../shared/models/backend_models.dart';

enum AuthGateStatus {
  loading,
  unauthenticated,
  emailVerificationRequired,
  authenticated,
}

class AuthSessionState {
  const AuthSessionState({
    this.status = AuthGateStatus.loading,
    this.user,
    this.role = UserRole.patient,
    this.fullName = '',
    this.email = '',
    this.phone = '',
    this.avatarPath,
    this.signedAvatarUrl,
    this.doctorVerificationStatus = DoctorVerificationStatus.pending,
    this.doctorSpecialization = '',
    this.doctorRegNumber = '',
    this.doctorExperienceYears = 0,
    this.doctorHospital = 'Cedalion Tele-Clinic',
    this.doctorAccepting = true,
    this.patientBloodGroup = 'Unknown',
    this.patientDob,
    this.patientAllergies = const [],
    this.patientConditions = const [],
    this.errorMessage,
    this.pendingEmail,
  });

  final AuthGateStatus status;
  final User? user;
  final UserRole role;
  final String fullName;
  final String email;
  final String phone;
  final String? avatarPath;
  final String? signedAvatarUrl;

  // Doctor fields
  final DoctorVerificationStatus doctorVerificationStatus;
  final String doctorSpecialization;
  final String doctorRegNumber;
  final int doctorExperienceYears;
  final String doctorHospital;
  final bool doctorAccepting;

  // Patient fields
  final String patientBloodGroup;
  final String? patientDob;
  final List<String> patientAllergies;
  final List<String> patientConditions;

  final String? errorMessage;
  final String? pendingEmail;

  bool get isVerifiedDoctor =>
      role == UserRole.doctor &&
      doctorVerificationStatus == DoctorVerificationStatus.verified;

  /// In Hackathon Demo Mode (`HACKATHON_DEMO_MODE=true`), authenticated doctors
  /// enter their Doctor Dashboard immediately after signup/login without
  /// waiting for admin approval. Production builds keep `isVerifiedDoctor` required.
  bool get canAccessDoctorPortal =>
      role == UserRole.doctor &&
      (isVerifiedDoctor || AppEnv.instance.hackathonDemoMode);

  AuthSessionState copyWith({
    AuthGateStatus? status,
    User? user,
    bool clearUser = false,
    UserRole? role,
    String? fullName,
    String? email,
    String? phone,
    String? avatarPath,
    String? signedAvatarUrl,
    DoctorVerificationStatus? doctorVerificationStatus,
    String? doctorSpecialization,
    String? doctorRegNumber,
    int? doctorExperienceYears,
    String? doctorHospital,
    bool? doctorAccepting,
    String? patientBloodGroup,
    String? patientDob,
    List<String>? patientAllergies,
    List<String>? patientConditions,
    String? errorMessage,
    bool clearError = false,
    String? pendingEmail,
  }) {
    return AuthSessionState(
      status: status ?? this.status,
      user: clearUser ? null : (user ?? this.user),
      role: role ?? this.role,
      fullName: fullName ?? this.fullName,
      email: email ?? this.email,
      phone: phone ?? this.phone,
      avatarPath: avatarPath ?? this.avatarPath,
      signedAvatarUrl: signedAvatarUrl ?? this.signedAvatarUrl,
      doctorVerificationStatus:
          doctorVerificationStatus ?? this.doctorVerificationStatus,
      doctorSpecialization: doctorSpecialization ?? this.doctorSpecialization,
      doctorRegNumber: doctorRegNumber ?? this.doctorRegNumber,
      doctorExperienceYears:
          doctorExperienceYears ?? this.doctorExperienceYears,
      doctorHospital: doctorHospital ?? this.doctorHospital,
      doctorAccepting: doctorAccepting ?? this.doctorAccepting,
      patientBloodGroup: patientBloodGroup ?? this.patientBloodGroup,
      patientDob: patientDob ?? this.patientDob,
      patientAllergies: patientAllergies ?? this.patientAllergies,
      patientConditions: patientConditions ?? this.patientConditions,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      pendingEmail: pendingEmail ?? this.pendingEmail,
    );
  }
}

class AuthController extends StateNotifier<AuthSessionState> {
  AuthController(this._client) : super(const AuthSessionState()) {
    _init();
  }

  final SupabaseClient _client;

  Future<void> _init() async {
    _client.auth.onAuthStateChange.listen((data) {
      final session = data.session;
      if (session == null) {
        if (state.status != AuthGateStatus.emailVerificationRequired) {
          state = const AuthSessionState(status: AuthGateStatus.unauthenticated);
        }
      } else {
        loadCurrentUserProfile(session.user);
      }
    });

    final current = _client.auth.currentSession;
    if (current == null) {
      state = const AuthSessionState(status: AuthGateStatus.unauthenticated);
    } else {
      await loadCurrentUserProfile(current.user);
    }
  }

  String _sanitizeEmail(String raw) => raw
      .replaceAll(RegExp(r'[\u200B-\u200D\uFEFF\u00A0]'), '')
      .trim()
      .toLowerCase();

  String _formatAuthError(AuthException e, String email) =>
      formatAuthErrorMessage(e, email);

  /// Formats Supabase Auth exceptions cleanly without leaking API keys, tokens,
  /// or credentials in logs or UI messages.
  static String formatAuthErrorMessage(AuthException e, String email) {
    debugPrint(
      'Supabase AuthException: code=${e.code}, status=${e.statusCode}, message=${e.message}',
    );
    final code = (e.code ?? '').toLowerCase();
    final msg = e.message.toLowerCase();
    if (e.statusCode == '404' || msg.contains('status code 404')) {
      return 'Authentication endpoint returned HTTP 404. Verify SUPABASE_URL is the project root URL (without /auth/v1) and that the project is active.';
    }
    if (code == 'email_address_invalid' || msg.contains('is invalid')) {
      return 'Supabase rejected "$email" (${e.code ?? 'invalid_email'}). Use a valid real email domain (avoid reserved/test domains like example.com or test.com).';
    }
    if (code == 'over_email_send_rate_limit' || e.statusCode == '429') {
      return 'Supabase email rate limit reached (429). Wait a few minutes, or disable "Confirm email" / configure custom SMTP in Supabase Auth settings.';
    }
    if (code == 'user_already_exists' || msg.contains('already registered')) {
      return 'An account with $email already exists. Please sign in instead.';
    }
    if (msg.contains('database error saving new user')) {
      return 'Database signup trigger error. Ensure SQL migrations 0001 & 0002 are applied in Supabase SQL Editor.';
    }
    return '${e.message}${e.code != null ? ' (${e.code})' : ''}';
  }

  Future<void> _ensureProfileProvisioned(User user) async {
    final role = UserRole.fromDb(user.userMetadata?['role'] as String?);
    final name = (user.userMetadata?['full_name'] as String?)?.trim();
    final safeName = (name != null && name.isNotEmpty)
        ? name
        : (user.email?.split('@').first ?? 'Cedalion User');
    final phone = (user.userMetadata?['phone'] as String?)?.trim();

    try {
      await _client.from('profiles').insert({
        'id': user.id,
        'role': role.dbValue,
        'full_name': safeName,
        'email': user.email ?? '',
        if (phone != null && phone.isNotEmpty) 'phone': phone,
      });
    } catch (_) {}

    if (role == UserRole.doctor) {
      final exp = int.tryParse(
            '${user.userMetadata?['experience_years'] ?? '0'}',
          ) ??
          0;
      final regNo =
          (user.userMetadata?['medical_registration_number'] as String?)
              ?.trim();
      try {
        await _client.from('doctor_profiles').insert({
          'user_id': user.id,
          'full_name': safeName,
          'specialization':
              (user.userMetadata?['specialization'] as String?) ??
                  'General Physician',
          'qualifications':
              (user.userMetadata?['qualifications'] as String?) ?? 'MBBS',
          'medical_registration_number': (regNo != null && regNo.isNotEmpty)
              ? regNo
              : 'PENDING-${user.id.substring(0, 8)}',
          'experience_years': exp < 0 ? 0 : exp,
          'consultation_details':
              (user.userMetadata?['consultation_details'] as String?) ?? '',
        });
      } catch (_) {}
    } else {
      final dob = (user.userMetadata?['date_of_birth'] as String?)?.trim();
      try {
        await _client.from('patient_profiles').insert({
          'user_id': user.id,
          if (dob != null && dob.isNotEmpty) 'date_of_birth': dob,
          'accessibility_mode':
              (user.userMetadata?['accessibility_mode'] as String?) ??
                  'combined',
        });
      } catch (_) {}
    }
  }

  Future<void> loadCurrentUserProfile(User user) async {
    try {
      var profileRow = await _client
          .from('profiles')
          .select()
          .eq('id', user.id)
          .maybeSingle();

      if (profileRow == null) {
        await _ensureProfileProvisioned(user);
        profileRow = await _client
            .from('profiles')
            .select()
            .eq('id', user.id)
            .maybeSingle();
      }

      if (profileRow == null) {
        final fallbackRole =
            UserRole.fromDb(user.userMetadata?['role'] as String?);
        state = AuthSessionState(
          status: AuthGateStatus.authenticated,
          user: user,
          role: fallbackRole,
          fullName: (user.userMetadata?['full_name'] as String?) ??
              (user.email ?? 'User'),
          email: user.email ?? '',
          phone: (user.userMetadata?['phone'] as String?) ?? '',
        );
        return;
      }

      final role = UserRole.fromDb(profileRow['role'] as String?);
      // Register device FCM token against authenticated user for incoming calls (Android no-op on Web).
      unawaited(
        CedalionFcmService.registerForUser(
          userId: user.id,
          authJwt: _client.auth.currentSession?.accessToken,
        ),
      );
      final avatarPath = profileRow['avatar_path'] as String?;
      String? signedAvatar;
      if (avatarPath != null && avatarPath.isNotEmpty) {
        try {
          signedAvatar = await _client.storage
              .from('profile-pictures')
              .createSignedUrl(avatarPath, 3600);
        } catch (_) {}
      }

      if (role == UserRole.doctor) {
        final docRow = await _client
            .from('doctor_profiles')
            .select()
            .eq('user_id', user.id)
            .maybeSingle();
        state = AuthSessionState(
          status: AuthGateStatus.authenticated,
          user: user,
          role: UserRole.doctor,
          fullName: (profileRow['full_name'] as String?) ?? '',
          email: (profileRow['email'] as String?) ?? (user.email ?? ''),
          phone: (profileRow['phone'] as String?) ?? '',
          avatarPath: avatarPath,
          signedAvatarUrl: signedAvatar,
          doctorVerificationStatus: DoctorVerificationStatus.fromDb(
            docRow?['verification_status'] as String?,
          ),
          doctorSpecialization:
              (docRow?['specialization'] as String?) ?? 'General Physician',
          doctorRegNumber:
              (docRow?['medical_registration_number'] as String?) ?? '',
          doctorExperienceYears:
              (docRow?['experience_years'] as num?)?.toInt() ?? 0,
          doctorHospital:
              (docRow?['hospital'] as String?) ?? 'Cedalion Tele-Clinic',
          doctorAccepting:
              (docRow?['is_accepting_consultations'] as bool?) ?? true,
        );
      } else {
        final patRow = await _client
            .from('patient_profiles')
            .select()
            .eq('user_id', user.id)
            .maybeSingle();
        state = AuthSessionState(
          status: AuthGateStatus.authenticated,
          user: user,
          role: UserRole.patient,
          fullName: (profileRow['full_name'] as String?) ?? '',
          email: (profileRow['email'] as String?) ?? (user.email ?? ''),
          phone: (profileRow['phone'] as String?) ?? '',
          avatarPath: avatarPath,
          signedAvatarUrl: signedAvatar,
          patientBloodGroup:
              (patRow?['blood_group'] as String?) ?? 'Unknown',
          patientDob: patRow?['date_of_birth'] as String?,
          patientAllergies: List<String>.from(
            (patRow?['allergies'] as List?) ?? const [],
          ),
          patientConditions: List<String>.from(
            (patRow?['chronic_conditions'] as List?) ?? const [],
          ),
        );
      }
    } catch (e) {
      state = AuthSessionState(
        status: AuthGateStatus.authenticated,
        user: user,
        role: UserRole.fromDb(user.userMetadata?['role'] as String?),
        fullName: (user.userMetadata?['full_name'] as String?) ??
            (user.email ?? 'Cedalion User'),
        email: user.email ?? '',
        errorMessage: 'Profile sync pending DB migration: $e',
      );
    }
  }

  Future<void> signIn({
    required String email,
    required String password,
  }) async {
    final cleanEmail = _sanitizeEmail(email);
    state = state.copyWith(clearError: true);
    try {
      final res = await _client.auth.signInWithPassword(
        email: cleanEmail,
        password: password,
      );
      if (res.user != null) {
        await loadCurrentUserProfile(res.user!);
      }
    } on AuthException catch (e) {
      if (e.message.toLowerCase().contains('email not confirmed')) {
        state = state.copyWith(
          status: AuthGateStatus.emailVerificationRequired,
          pendingEmail: cleanEmail,
          errorMessage: 'Please verify your email address before signing in.',
        );
      } else {
        state = state.copyWith(errorMessage: _formatAuthError(e, cleanEmail));
      }
    } catch (e) {
      state = state.copyWith(errorMessage: _formatUnexpectedError(e, 'Sign-in failed'));
    }
  }

  String _formatUnexpectedError(Object e, String prefix) {
    final msg = e.toString().toLowerCase();
    if (msg.contains('failed to fetch') ||
        msg.contains('socketexception') ||
        msg.contains('clientexception') ||
        msg.contains('network') ||
        msg.contains('host lookup')) {
      return 'Unable to reach the authentication server. Please check your internet connection and try again.';
    }
    return '$prefix. Please try again.';
  }

  Future<void> registerPatient({
    required String fullName,
    required String email,
    required String password,
    required String dateOfBirth,
    required String phone,
    required String accessibilityMode,
  }) async {
    final cleanEmail = _sanitizeEmail(email);
    state = state.copyWith(clearError: true);
    try {
      final res = await _client.auth.signUp(
        email: cleanEmail,
        password: password,
        data: {
          'role': 'patient',
          'full_name': fullName.trim(),
          if (dateOfBirth.trim().isNotEmpty)
            'date_of_birth': dateOfBirth.trim(),
          if (phone.trim().isNotEmpty) 'phone': phone.trim(),
          'accessibility_mode': accessibilityMode,
        },
      );

      final user = res.user;
      if (user == null) {
        state = state.copyWith(
          status: AuthGateStatus.unauthenticated,
          errorMessage:
              'Registration could not be confirmed by Supabase. Please try again.',
        );
        return;
      }

      if (user.identities != null && user.identities!.isEmpty) {
        state = state.copyWith(
          status: AuthGateStatus.unauthenticated,
          errorMessage:
              'An account with $cleanEmail already exists. Please sign in or reset your password.',
        );
        return;
      }

      if (res.session == null) {
        state = state.copyWith(
          status: AuthGateStatus.emailVerificationRequired,
          pendingEmail: cleanEmail,
          clearError: true,
        );
      } else {
        await loadCurrentUserProfile(user);
      }
    } on AuthException catch (e) {
      state = state.copyWith(
        status: AuthGateStatus.unauthenticated,
        errorMessage: _formatAuthError(e, cleanEmail),
      );
    } catch (e) {
      state = state.copyWith(
        status: AuthGateStatus.unauthenticated,
        errorMessage: 'Registration failed: $e',
      );
    }
  }

  Future<void> registerDoctor({
    required String fullName,
    required String email,
    required String password,
    required String specialization,
    required String qualifications,
    required String registrationNumber,
    required int experienceYears,
    required String consultationDetails,
    Uint8List? profilePhotoBytes,
    String? profilePhotoName,
  }) async {
    final cleanEmail = _sanitizeEmail(email);
    state = state.copyWith(clearError: true);
    try {
      final res = await _client.auth.signUp(
        email: cleanEmail,
        password: password,
        data: {
          'role': 'doctor',
          'full_name': fullName.trim(),
          'specialization': specialization.trim(),
          'qualifications': qualifications.trim(),
          'medical_registration_number': registrationNumber.trim(),
          'experience_years': experienceYears.toString(),
          'consultation_details': consultationDetails.trim(),
        },
      );

      final user = res.user;
      if (user == null) {
        state = state.copyWith(
          status: AuthGateStatus.unauthenticated,
          errorMessage:
              'Doctor registration could not be confirmed by Supabase. Please try again.',
        );
        return;
      }

      if (user.identities != null && user.identities!.isEmpty) {
        state = state.copyWith(
          status: AuthGateStatus.unauthenticated,
          errorMessage:
              'An account with $cleanEmail already exists. Please sign in or reset your password.',
        );
        return;
      }

      if (res.session != null &&
          profilePhotoBytes != null &&
          profilePhotoName != null) {
        try {
          final storage = SupabaseMedicalStorageService(_client);
          final path = await storage.uploadProfilePicture(
            userId: user.id,
            fileName: profilePhotoName,
            bytes: profilePhotoBytes,
          );
          await _client
              .from('doctor_profiles')
              .update({'avatar_path': path}).eq('user_id', user.id);
        } catch (_) {
          // Non-fatal if storage bucket not yet configured; doctor can upload later.
        }
      }

      if (res.session == null) {
        state = state.copyWith(
          status: AuthGateStatus.emailVerificationRequired,
          pendingEmail: cleanEmail,
          clearError: true,
        );
      } else {
        await loadCurrentUserProfile(user);
      }
    } on AuthException catch (e) {
      state = state.copyWith(
        status: AuthGateStatus.unauthenticated,
        errorMessage: _formatAuthError(e, cleanEmail),
      );
    } catch (e) {
      state = state.copyWith(
        status: AuthGateStatus.unauthenticated,
        errorMessage: 'Doctor registration failed: $e',
      );
    }
  }

  void clearError() {
    if (state.errorMessage != null) {
      state = state.copyWith(clearError: true);
    }
  }

  Future<void> resendVerificationEmail() async {
    final target = state.pendingEmail;
    if (target == null || target.isEmpty) return;
    try {
      await _client.auth.resend(type: OtpType.signup, email: target);
    } catch (e) {
      state = state.copyWith(errorMessage: 'Could not resend email: $e');
    }
  }

  Future<void> sendPasswordReset(String email) async {
    await _client.auth.resetPasswordForEmail(email.trim());
  }

  Future<void> refreshProfile() async {
    final user = _client.auth.currentUser;
    if (user == null) {
      state = const AuthSessionState(status: AuthGateStatus.unauthenticated);
      return;
    }
    await loadCurrentUserProfile(user);
  }

  Future<void> toggleDoctorAvailability(bool accepting) async {
    final user = state.user;
    if (user == null || state.role != UserRole.doctor) return;
    await _client
        .from('doctor_profiles')
        .update({'is_accepting_consultations': accepting})
        .eq('user_id', user.id);
    state = state.copyWith(doctorAccepting: accepting);
  }

  void returnToLogin() {
    state = const AuthSessionState(status: AuthGateStatus.unauthenticated);
  }

  Future<void> signOut() async {
    await _client.auth.signOut();
    state = const AuthSessionState(status: AuthGateStatus.unauthenticated);
  }
}

final supabaseClientProvider = Provider<SupabaseClient>(
  (ref) => Supabase.instance.client,
);

final authControllerProvider =
    StateNotifierProvider<AuthController, AuthSessionState>(
  (ref) => AuthController(ref.watch(supabaseClientProvider)),
);
