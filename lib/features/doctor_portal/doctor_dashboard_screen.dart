import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../core/widgets/cedalion_backgrounds.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class DoctorDashboardScreen extends ConsumerWidget {
  const DoctorDashboardScreen({super.key});

  static bool _startingCall = false;

  Future<void> _startLiveCall(
    BuildContext context,
    WidgetRef ref,
    AppointmentRecord apt,
  ) async {
    if (_startingCall) return;
    _startingCall = true;
    try {
      final auth = ref.read(authControllerProvider);
      final call = await ref.read(clinicalRepoProvider).createCallInvitation(
            appointmentId: apt.id,
            doctorId: apt.doctorId,
            patientId: apt.patientId,
            initiatorId: auth.user!.id,
            doctorName: auth.fullName,
          );
      // Fire high-priority FCM push immediately in parallel with navigation
      // so the patient rings right away without waiting for WebRTC setup.
      final token =
          ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
      unawaited(
        ref.read(fastApiGatewayProvider).sendIncomingCallPush(
              targetUserId: apt.patientId,
              callId: call.id,
              consultationId: call.id,
              callType: 'incoming_call',
              callerLabel: auth.fullName.isNotEmpty
                  ? 'Dr. ${auth.fullName}'
                  : 'Cedalion Doctor Call',
              authJwt: token,
            ),
      );
      if (context.mounted) {
        context.push('/live-consultation', extra: call);
      }
    } finally {
      _startingCall = false;
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final apptsAsync = ref.watch(appointmentsControllerProvider);
    final unreadCount = ref.watch(unreadNotificationsCountProvider);
    final appointments = apptsAsync.valueOrNull ?? const <AppointmentRecord>[];

    final now = DateTime.now();
    final todayCount = appointments.where((a) {
      final d = a.scheduledStart;
      return d.year == now.year &&
          d.month == now.month &&
          d.day == now.day &&
          a.status != 'cancelled' &&
          a.status != 'declined';
    }).length;
    final pendingCount =
        appointments.where((a) => a.status == 'pending').length;
    final completedCount =
        appointments.where((a) => a.status == 'completed').length;
    final upcoming = appointments
        .where((a) => a.status == 'confirmed' || a.status == 'pending')
        .toList()
      ..sort((a, b) => a.scheduledStart.compareTo(b.scheduledStart));
    final nextApt = upcoming.firstOrNull;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: Stack(
        children: [
          const HomeHeroBackdrop(),
          SafeArea(
            bottom: false,
            child: RefreshIndicator(
              onRefresh: () =>
                  ref.read(appointmentsControllerProvider.notifier).refresh(),
              child: ListView(
                padding: const EdgeInsets.fromLTRB(18, 12, 18, 28),
                children: [
                  Row(
                    children: [
                      const CedalionLogoMark(size: 34),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Cedalion Clinician',
                              style: CedalionTypography.serifTitle(
                                fontSize: 21,
                                color: CedalionColors.cream,
                              ),
                            ),
                            Text(
                              auth.doctorSpecialization,
                              style: const TextStyle(
                                color: CedalionColors.goldAccent,
                                fontSize: 11.5,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      ),
                      IconButton(
                        tooltip: 'Notifications',
                        onPressed: () => context.push('/notifications'),
                        icon: Stack(
                          children: [
                            const Icon(
                              Icons.notifications_none_rounded,
                              color: CedalionColors.cream,
                              size: 25,
                            ),
                            if (unreadCount > 0)
                              Positioned(
                                right: 0,
                                top: 0,
                                child: Container(
                                  width: 8,
                                  height: 8,
                                  decoration: const BoxDecoration(
                                    color: CedalionColors.emergencyRed,
                                    shape: BoxShape.circle,
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
                      InkWell(
                        borderRadius: BorderRadius.circular(24),
                        onTap: () => context.push('/profile'),
                        child: auth.signedAvatarUrl != null
                            ? CircleAvatar(
                                radius: 20,
                                backgroundImage:
                                    NetworkImage(auth.signedAvatarUrl!),
                              )
                            : const CedalionPortraitAvatar(
                                initials: 'DR',
                                size: 40,
                                isDoctor: true,
                              ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 18),
                  Text(
                    'Welcome, ${auth.fullName}',
                    style: CedalionTypography.serifTitle(
                      fontSize: 28,
                      color: CedalionColors.cream,
                    ),
                  ),
                  if (!auth.isVerifiedDoctor) ...[
                    const SizedBox(height: 6),
                    const CedalionStatusPill(
                      label: 'Hackathon Demo Mode • Unverified Doctor Access',
                      icon: Icons.science_outlined,
                    ),
                  ],
                  const SizedBox(height: 10),

                  // Doctor Availability Toggle
                  CedalionCreamCard(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 14,
                      vertical: 10,
                    ),
                    child: SwitchListTile.adaptive(
                      contentPadding: EdgeInsets.zero,
                      title: Text(
                        auth.doctorAccepting
                            ? 'Available for Consultations'
                            : 'Availability Paused',
                        style: CedalionTypography.bodySans(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      subtitle: Text(
                        'Synced live with the Patient Discovery portal',
                        style: CedalionTypography.bodySans(
                          fontSize: 12,
                          color: CedalionColors.textOnLightMuted,
                        ),
                      ),
                      value: auth.doctorAccepting,
                      activeTrackColor: CedalionColors.primary,
                      onChanged: (v) => ref
                          .read(authControllerProvider.notifier)
                          .toggleDoctorAvailability(v),
                    ),
                  ),
                  const SizedBox(height: 14),

                  // Metrics Row
                  Row(
                    children: [
                      _MetricCard(label: "Today's", value: '$todayCount'),
                      const SizedBox(width: 10),
                      _MetricCard(label: 'Pending', value: '$pendingCount'),
                      const SizedBox(width: 10),
                      _MetricCard(label: 'Completed', value: '$completedCount'),
                    ],
                  ),
                  const SizedBox(height: 16),

                  // Upcoming Consultation Card + Start Call CTA
                  if (nextApt != null)
                    CedalionCreamCard(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              CedalionStatusPill(
                                label: nextApt.status.toUpperCase(),
                                backgroundColor: CedalionColors.primary,
                                foregroundColor: CedalionColors.cream,
                              ),
                              const Spacer(),
                              Text(
                                DateFormat('EEE, d MMM • h:mm a')
                                    .format(nextApt.scheduledStart),
                                style: CedalionTypography.bodySans(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 10),
                          Text(
                            nextApt.patientName ?? 'Patient Consultation',
                            style: CedalionTypography.serifTitle(
                              fontSize: 21,
                              color: CedalionColors.textOnLight,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Accessibility: ${nextApt.accessibilityMode}',
                            style: CedalionTypography.bodySans(
                              fontSize: 12.5,
                              color: CedalionColors.textOnLightMuted,
                            ),
                          ),
                          if (nextApt.reason != null &&
                              nextApt.reason!.isNotEmpty) ...[
                            const SizedBox(height: 4),
                            Text(
                              'Note: ${nextApt.reason}',
                              style: CedalionTypography.bodySans(fontSize: 12.5),
                            ),
                          ],
                          const SizedBox(height: 14),
                          SizedBox(
                            width: double.infinity,
                            child: ElevatedButton.icon(
                              onPressed: () =>
                                  _startLiveCall(context, ref, nextApt),
                              icon: const Icon(Icons.videocam_rounded),
                              label: const Text('Start Live Consultation'),
                            ),
                          ),
                        ],
                      ),
                    )
                  else
                    Container(
                      padding: const EdgeInsets.all(18),
                      decoration: BoxDecoration(
                        color: CedalionColors.darkSurface,
                        borderRadius: BorderRadius.circular(20),
                        border: Border.all(color: CedalionColors.darkBorder),
                      ),
                      child: Column(
                        children: [
                          const Text(
                            'No upcoming consultations yet. Publish open time slots in Schedule so patients can book.',
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              color: CedalionColors.textOnDarkMuted,
                            ),
                          ),
                          const SizedBox(height: 12),
                          ElevatedButton(
                            onPressed: () => context.go('/doctor/schedule'),
                            child: const Text('Create Availability Slots'),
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

class _MetricCard extends StatelessWidget {
  const _MetricCard({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: CedalionCreamCard(
        padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 10),
        child: Column(
          children: [
            Text(
              value,
              style: CedalionTypography.serifTitle(
                fontSize: 26,
                color: CedalionColors.primary,
              ),
            ),
            const SizedBox(height: 2),
            Text(
              label,
              style: CedalionTypography.bodySans(
                fontSize: 12,
                color: CedalionColors.textOnLightMuted,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
