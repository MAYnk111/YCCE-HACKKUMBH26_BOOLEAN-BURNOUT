import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_backgrounds.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../authentication/auth_provider.dart';

/// Gate displayed to Doctor accounts whose `verification_status` is still
/// `pending` or `rejected` in PostgreSQL. Prevents unverified users from
/// accessing clinical doctor portal endpoints or self-verifying.
class DoctorVerificationScreen extends ConsumerWidget {
  const DoctorVerificationScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final isRejected =
        auth.doctorVerificationStatus == DoctorVerificationStatus.rejected;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: Stack(
        children: [
          const HealthHubBackdrop(),
          SafeArea(
            child: Center(
              child: Padding(
                padding: const EdgeInsets.all(22),
                child: CedalionCreamCard(
                  padding: const EdgeInsets.all(22),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        isRejected
                            ? Icons.gpp_bad_outlined
                            : Icons.verified_user_outlined,
                        size: 56,
                        color: isRejected
                            ? CedalionColors.emergencyRed
                            : CedalionColors.primary,
                      ),
                      const SizedBox(height: 14),
                      Text(
                        isRejected
                            ? 'Doctor Verification Declined'
                            : 'Doctor Verification Pending',
                        textAlign: TextAlign.center,
                        style: CedalionTypography.serifTitle(
                          fontSize: 23,
                          color: CedalionColors.textOnLight,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        isRejected
                            ? 'Your medical credential submission (${auth.doctorRegNumber}) was not approved. Please contact Cedalion clinical administration.'
                            : 'Welcome, ${auth.fullName}. Your registration (${auth.doctorRegNumber} • ${auth.doctorSpecialization}) is awaiting admin verification in Supabase before you can publish slots or join patient consultations.',
                        textAlign: TextAlign.center,
                        style: CedalionTypography.bodySans(
                          fontSize: 13.5,
                          color: CedalionColors.textOnLightMuted,
                        ),
                      ),
                      const SizedBox(height: 14),
                      CedalionStatusPill(
                        label: auth.doctorVerificationStatus.label,
                        backgroundColor: isRejected
                            ? CedalionColors.emergencyRed
                            : CedalionColors.primary,
                        foregroundColor: CedalionColors.cream,
                      ),
                      const SizedBox(height: 18),
                      SizedBox(
                        width: double.infinity,
                        child: ElevatedButton.icon(
                          onPressed: () => ref
                              .read(authControllerProvider.notifier)
                              .refreshProfile(),
                          icon: const Icon(Icons.refresh_rounded),
                          label: const Text('Check Verification Status'),
                        ),
                      ),
                      const SizedBox(height: 10),
                      SizedBox(
                        width: double.infinity,
                        child: OutlinedButton(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: CedalionColors.primary,
                            side: const BorderSide(color: CedalionColors.primary),
                          ),
                          onPressed: () =>
                              ref.read(authControllerProvider.notifier).signOut(),
                          child: const Text('Sign Out'),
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
}
