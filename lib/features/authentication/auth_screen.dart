import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_backgrounds.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/accessibility_settings.dart';
import '../../shared/models/backend_models.dart';
import 'auth_provider.dart';

class AuthScreen extends ConsumerStatefulWidget {
  const AuthScreen({super.key});

  @override
  ConsumerState<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends ConsumerState<AuthScreen> {
  bool _isRegisterMode = false;
  bool _submitting = false;
  UserRole _registerRole = UserRole.patient;
  AccessibilityMode _patientA11y = AccessibilityMode.combined;

  final _emailCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  final _nameCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  final _dobCtrl = TextEditingController(text: '2000-01-15');

  // Doctor registration fields
  final _specCtrl = TextEditingController(text: 'General Physician');
  final _qualCtrl = TextEditingController(text: 'MBBS, MD');
  final _regNoCtrl = TextEditingController();
  final _expCtrl = TextEditingController(text: '5');
  final _consultDetailsCtrl = TextEditingController(
    text: 'Inclusive video & sign-assisted primary consultations.',
  );

  Uint8List? _doctorPhotoBytes;
  String? _doctorPhotoName;

  @override
  void dispose() {
    _emailCtrl.dispose();
    _passwordCtrl.dispose();
    _nameCtrl.dispose();
    _phoneCtrl.dispose();
    _dobCtrl.dispose();
    _specCtrl.dispose();
    _qualCtrl.dispose();
    _regNoCtrl.dispose();
    _expCtrl.dispose();
    _consultDetailsCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickDoctorPhoto() async {
    try {
      final picker = ImagePicker();
      final file = await picker.pickImage(source: ImageSource.gallery);
      if (file == null) return;
      final bytes = await file.readAsBytes();
      if (!mounted) return;
      setState(() {
        _doctorPhotoBytes = bytes;
        _doctorPhotoName = file.name;
      });
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not pick photo: $e')),
      );
    }
  }

  Future<void> _submit() async {
    final email = _emailCtrl.text
        .replaceAll(RegExp(r'[\u200B-\u200D\uFEFF\u00A0]'), '')
        .trim()
        .toLowerCase();
    final password = _passwordCtrl.text;
    if (email.isEmpty ||
        !email.contains('@') ||
        !email.contains('.') ||
        password.length < 6) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Enter a valid email and password (min 6 characters).'),
        ),
      );
      return;
    }

    setState(() => _submitting = true);
    final auth = ref.read(authControllerProvider.notifier);

    if (!_isRegisterMode) {
      await auth.signIn(email: email, password: password);
    } else if (_registerRole == UserRole.patient) {
      await auth.registerPatient(
        fullName: _nameCtrl.text.trim().isEmpty
            ? email.split('@').first
            : _nameCtrl.text.trim(),
        email: email,
        password: password,
        dateOfBirth: _dobCtrl.text.trim(),
        phone: _phoneCtrl.text.trim(),
        accessibilityMode: _patientA11y.name,
      );
    } else {
      if (_regNoCtrl.text.trim().isEmpty) {
        setState(() => _submitting = false);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Medical registration number is required for doctors.'),
          ),
        );
        return;
      }
      await auth.registerDoctor(
        fullName: _nameCtrl.text.trim().isEmpty
            ? 'Dr. ${email.split('@').first}'
            : _nameCtrl.text.trim(),
        email: email,
        password: password,
        specialization: _specCtrl.text.trim(),
        qualifications: _qualCtrl.text.trim(),
        registrationNumber: _regNoCtrl.text.trim(),
        experienceYears: int.tryParse(_expCtrl.text.trim()) ?? 0,
        consultationDetails: _consultDetailsCtrl.text.trim(),
        profilePhotoBytes: _doctorPhotoBytes,
        profilePhotoName: _doctorPhotoName,
      );
    }

    if (mounted) setState(() => _submitting = false);
  }

  Future<void> _openForgotPassword() async {
    final resetCtrl = TextEditingController(text: _emailCtrl.text.trim());
    await showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          14,
          20,
          MediaQuery.of(ctx).viewInsets.bottom + 24,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Reset Password',
              style: CedalionTypography.serifTitle(
                fontSize: 21,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 8),
            const Text(
              'We will send a password recovery link via Supabase Auth.',
              style: TextStyle(color: CedalionColors.textOnDarkMuted),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: resetCtrl,
              keyboardType: TextInputType.emailAddress,
              decoration: const InputDecoration(labelText: 'Email Address'),
            ),
            const SizedBox(height: 14),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () async {
                  if (resetCtrl.text.trim().isEmpty) return;
                  try {
                    await ref
                        .read(authControllerProvider.notifier)
                        .sendPasswordReset(resetCtrl.text.trim());
                    if (ctx.mounted) Navigator.pop(ctx);
                    if (mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(
                          content: Text('Password reset email sent.'),
                        ),
                      );
                    }
                  } catch (e) {
                    if (mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text('Reset failed: $e')),
                      );
                    }
                  }
                },
                child: const Text('Send Reset Link'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final authState = ref.watch(authControllerProvider);

    if (authState.status == AuthGateStatus.emailVerificationRequired) {
      return Scaffold(
        backgroundColor: CedalionColors.darkBackground,
        body: Stack(
          children: [
            const HomeHeroBackdrop(),
            SafeArea(
              child: Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: CedalionCreamCard(
                    padding: const EdgeInsets.all(22),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(
                          Icons.mark_email_unread_outlined,
                          size: 52,
                          color: CedalionColors.primary,
                        ),
                        const SizedBox(height: 14),
                        Text(
                          'Verify Your Email',
                          style: CedalionTypography.serifTitle(
                            fontSize: 24,
                            color: CedalionColors.textOnLight,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          'We sent a verification link to ${authState.pendingEmail ?? "your email"}. Verify your inbox, then sign in.',
                          textAlign: TextAlign.center,
                          style: CedalionTypography.bodySans(
                            fontSize: 13.5,
                            color: CedalionColors.textOnLightMuted,
                          ),
                        ),
                        if (authState.errorMessage != null) ...[
                          const SizedBox(height: 10),
                          Text(
                            authState.errorMessage!,
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              color: CedalionColors.emergencyRed,
                              fontSize: 12.5,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ],
                        const SizedBox(height: 18),
                        SizedBox(
                          width: double.infinity,
                          child: ElevatedButton(
                            onPressed: () => ref
                                .read(authControllerProvider.notifier)
                                .returnToLogin(),
                            child: const Text('Back to Sign In'),
                          ),
                        ),
                        const SizedBox(height: 8),
                        TextButton(
                          onPressed: () => ref
                              .read(authControllerProvider.notifier)
                              .resendVerificationEmail(),
                          child: const Text(
                            'Resend Verification Email',
                            style: TextStyle(color: CedalionColors.primary),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      );
    }

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: Stack(
        children: [
          const HomeHeroBackdrop(),
          SafeArea(
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 32),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      const CedalionLogoMark(size: 38),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Cedalion',
                              style: CedalionTypography.serifTitle(
                                fontSize: 24,
                                color: CedalionColors.cream,
                              ),
                            ),
                            Text(
                              'Healthcare Without Barriers',
                              style: CedalionTypography.bodySans(
                                fontSize: 11.5,
                                color: CedalionColors.textOnDarkMuted,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 24),
                  Text(
                    _isRegisterMode
                        ? 'Create your\nCedalion account'
                        : 'Welcome back to\nCedalion Care',
                    style: CedalionTypography.serifTitle(
                      fontSize: 31,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    _isRegisterMode
                        ? 'Register as a Patient or Doctor with secure Supabase authentication.'
                        : 'Sign in to access your inclusive consultations, Care Board, or Doctor Portal.',
                    style: const TextStyle(
                      color: CedalionColors.textOnDarkMuted,
                      fontSize: 13.5,
                    ),
                  ),
                  const SizedBox(height: 18),

                  // Sign In / Register Switcher
                  Container(
                    padding: const EdgeInsets.all(4),
                    decoration: BoxDecoration(
                      color: CedalionColors.darkSurface,
                      borderRadius: BorderRadius.circular(24),
                      border: Border.all(color: CedalionColors.darkBorder),
                    ),
                    child: Row(
                      children: [
                        Expanded(
                          child: InkWell(
                            borderRadius: BorderRadius.circular(20),
                            onTap: () {
                              ref
                                  .read(authControllerProvider.notifier)
                                  .clearError();
                              setState(() => _isRegisterMode = false);
                            },
                            child: Container(
                              padding: const EdgeInsets.symmetric(vertical: 10),
                              decoration: BoxDecoration(
                                color: !_isRegisterMode
                                    ? CedalionColors.cardSurface
                                    : Colors.transparent,
                                borderRadius: BorderRadius.circular(20),
                              ),
                              child: Text(
                                'Sign In',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  color: !_isRegisterMode
                                      ? CedalionColors.textOnLight
                                      : CedalionColors.cream,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                          ),
                        ),
                        Expanded(
                          child: InkWell(
                            borderRadius: BorderRadius.circular(20),
                            onTap: () {
                              ref
                                  .read(authControllerProvider.notifier)
                                  .clearError();
                              setState(() => _isRegisterMode = true);
                            },
                            child: Container(
                              padding: const EdgeInsets.symmetric(vertical: 10),
                              decoration: BoxDecoration(
                                color: _isRegisterMode
                                    ? CedalionColors.cardSurface
                                    : Colors.transparent,
                                borderRadius: BorderRadius.circular(20),
                              ),
                              child: Text(
                                'Register',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  color: _isRegisterMode
                                      ? CedalionColors.textOnLight
                                      : CedalionColors.cream,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: 16),

                  if (authState.errorMessage != null)
                    Container(
                      margin: const EdgeInsets.only(bottom: 14),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: CedalionColors.sosCardBg,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(color: CedalionColors.emergencyRed),
                      ),
                      child: Row(
                        children: [
                          const Icon(
                            Icons.error_outline_rounded,
                            color: CedalionColors.emergencyRed,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              authState.errorMessage!,
                              style: const TextStyle(
                                color: CedalionColors.textOnLight,
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),

                  Container(
                    padding: const EdgeInsets.all(18),
                    decoration: BoxDecoration(
                      color: CedalionColors.darkSurface.withValues(alpha: 0.94),
                      borderRadius: BorderRadius.circular(22),
                      border: Border.all(color: CedalionColors.darkBorder),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (_isRegisterMode) ...[
                          const Text(
                            'Account Role',
                            style: TextStyle(
                              color: CedalionColors.goldAccent,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Row(
                            children: [
                              Expanded(
                                child: ChoiceChip(
                                  label: const Text('Patient'),
                                  selected: _registerRole == UserRole.patient,
                                  selectedColor: CedalionColors.primary,
                                  onSelected: (_) => setState(
                                    () => _registerRole = UserRole.patient,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 10),
                              Expanded(
                                child: ChoiceChip(
                                  label: const Text('Doctor'),
                                  selected: _registerRole == UserRole.doctor,
                                  selectedColor: CedalionColors.primary,
                                  onSelected: (_) => setState(
                                    () => _registerRole = UserRole.doctor,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          TextField(
                            controller: _nameCtrl,
                            decoration: InputDecoration(
                              labelText: _registerRole == UserRole.doctor
                                  ? 'Full Name (e.g. Dr. Arjun Mehta)'
                                  : 'Full Name',
                            ),
                          ),
                          const SizedBox(height: 10),
                        ],
                        TextField(
                          controller: _emailCtrl,
                          keyboardType: TextInputType.emailAddress,
                          autocorrect: false,
                          enableSuggestions: false,
                          textInputAction: TextInputAction.next,
                          autofillHints: const [AutofillHints.email],
                          decoration: const InputDecoration(
                            labelText: 'Email Address',
                          ),
                        ),
                        const SizedBox(height: 10),
                        TextField(
                          controller: _passwordCtrl,
                          obscureText: true,
                          decoration: const InputDecoration(
                            labelText: 'Password',
                          ),
                        ),
                        if (_isRegisterMode &&
                            _registerRole == UserRole.patient) ...[
                          const SizedBox(height: 10),
                          TextField(
                            controller: _dobCtrl,
                            decoration: const InputDecoration(
                              labelText: 'Date of Birth (YYYY-MM-DD)',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _phoneCtrl,
                            keyboardType: TextInputType.phone,
                            decoration: const InputDecoration(
                              labelText: 'Phone Number',
                            ),
                          ),
                          const SizedBox(height: 12),
                          const Text(
                            'Accessibility Preference',
                            style: TextStyle(
                              color: CedalionColors.goldAccent,
                              fontWeight: FontWeight.w700,
                              fontSize: 12.5,
                            ),
                          ),
                          const SizedBox(height: 6),
                          Wrap(
                            spacing: 8,
                            runSpacing: 6,
                            children: [
                              for (final mode in AccessibilityMode.values)
                                ChoiceChip(
                                  label: Text(mode.label),
                                  selected: _patientA11y == mode,
                                  selectedColor: CedalionColors.primary,
                                  onSelected: (_) =>
                                      setState(() => _patientA11y = mode),
                                ),
                            ],
                          ),
                        ],
                        if (_isRegisterMode &&
                            _registerRole == UserRole.doctor) ...[
                          const SizedBox(height: 10),
                          TextField(
                            controller: _specCtrl,
                            decoration: const InputDecoration(
                              labelText: 'Specialization',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _qualCtrl,
                            decoration: const InputDecoration(
                              labelText: 'Qualifications (e.g. MBBS, MD)',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _regNoCtrl,
                            decoration: const InputDecoration(
                              labelText: 'Medical Registration Number',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _expCtrl,
                            keyboardType: TextInputType.number,
                            decoration: const InputDecoration(
                              labelText: 'Years of Experience',
                            ),
                          ),
                          const SizedBox(height: 10),
                          TextField(
                            controller: _consultDetailsCtrl,
                            maxLines: 2,
                            decoration: const InputDecoration(
                              labelText: 'Consultation Details',
                            ),
                          ),
                          const SizedBox(height: 12),
                          OutlinedButton.icon(
                            onPressed: _pickDoctorPhoto,
                            icon: const Icon(Icons.photo_camera_outlined),
                            label: Text(
                              _doctorPhotoName == null
                                  ? 'Select Profile Photograph (Optional)'
                                  : 'Photo: $_doctorPhotoName',
                            ),
                          ),
                          const SizedBox(height: 8),
                          const CedalionStatusPill(
                            label:
                                'Doctor accounts require admin verification before listing',
                            icon: Icons.verified_user_outlined,
                          ),
                        ],
                        if (!_isRegisterMode) ...[
                          const SizedBox(height: 6),
                          Align(
                            alignment: Alignment.centerRight,
                            child: TextButton(
                              onPressed: _openForgotPassword,
                              child: const Text(
                                'Forgot Password?',
                                style: TextStyle(color: CedalionColors.goldAccent),
                              ),
                            ),
                          ),
                        ] else
                          const SizedBox(height: 16),
                        SizedBox(
                          width: double.infinity,
                          height: 50,
                          child: ElevatedButton(
                            onPressed: _submitting ? null : _submit,
                            child: _submitting
                                ? const SizedBox(
                                    width: 20,
                                    height: 20,
                                    child: CircularProgressIndicator(
                                      strokeWidth: 2,
                                      color: CedalionColors.cream,
                                    ),
                                  )
                                : Text(
                                    _isRegisterMode
                                        ? 'Create ${_registerRole.name[0].toUpperCase()}${_registerRole.name.substring(1)} Account'
                                        : 'Sign In',
                                  ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
