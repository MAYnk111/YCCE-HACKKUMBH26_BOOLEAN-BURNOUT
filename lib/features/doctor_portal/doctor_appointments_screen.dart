import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class DoctorAppointmentsScreen extends ConsumerStatefulWidget {
  const DoctorAppointmentsScreen({super.key});

  @override
  ConsumerState<DoctorAppointmentsScreen> createState() =>
      _DoctorAppointmentsScreenState();
}

class _DoctorAppointmentsScreenState
    extends ConsumerState<DoctorAppointmentsScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 3, vsync: this);
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  bool _startingCall = false;

  Future<void> _startCall(AppointmentRecord apt) async {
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
      if (mounted) {
        context.push('/live-consultation', extra: call);
      }
    } finally {
      _startingCall = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final apptsAsync = ref.watch(appointmentsControllerProvider);

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 14, 18, 10),
              child: Text(
                'Appointments',
                style: CedalionTypography.serifTitle(
                  fontSize: 30,
                  color: CedalionColors.cream,
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 18),
              child: Container(
                height: 44,
                padding: const EdgeInsets.all(4),
                decoration: BoxDecoration(
                  color: CedalionColors.darkSurface,
                  borderRadius: BorderRadius.circular(24),
                  border: Border.all(color: CedalionColors.darkBorder),
                ),
                child: TabBar(
                  controller: _tabController,
                  indicatorSize: TabBarIndicatorSize.tab,
                  dividerColor: Colors.transparent,
                  indicator: BoxDecoration(
                    color: CedalionColors.cardSurface,
                    borderRadius: BorderRadius.circular(20),
                  ),
                  labelColor: CedalionColors.textOnLight,
                  unselectedLabelColor: CedalionColors.textOnDarkMuted,
                  tabs: const [
                    Tab(text: 'Requests'),
                    Tab(text: 'Upcoming'),
                    Tab(text: 'History'),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Expanded(
              child: apptsAsync.when(
                loading: () => const Center(child: CircularProgressIndicator()),
                error: (e, _) => Center(
                  child: Text(
                    'Could not load appointments: $e',
                    style: const TextStyle(color: CedalionColors.textOnDarkMuted),
                  ),
                ),
                data: (all) {
                  final requests =
                      all.where((a) => a.status == 'pending').toList();
                  final upcoming =
                      all.where((a) => a.status == 'confirmed').toList();
                  final history = all
                      .where((a) =>
                          a.status == 'completed' ||
                          a.status == 'declined' ||
                          a.status == 'cancelled')
                      .toList();

                  return TabBarView(
                    controller: _tabController,
                    children: [
                      _List(
                        items: requests,
                        emptyText: 'No pending appointment requests.',
                        onConfirm: (id) => ref
                            .read(appointmentsControllerProvider.notifier)
                            .updateStatus(
                                appointmentId: id, newStatus: 'confirmed'),
                        onDecline: (id) => ref
                            .read(appointmentsControllerProvider.notifier)
                            .updateStatus(
                                appointmentId: id, newStatus: 'declined'),
                        onStartCall: _startCall,
                      ),
                      _List(
                        items: upcoming,
                        emptyText: 'No confirmed upcoming consultations.',
                        onConfirm: (_) {},
                        onDecline: (id) => ref
                            .read(appointmentsControllerProvider.notifier)
                            .updateStatus(
                                appointmentId: id, newStatus: 'cancelled'),
                        onStartCall: _startCall,
                      ),
                      _List(
                        items: history,
                        emptyText: 'No past consultations yet.',
                        onConfirm: (_) {},
                        onDecline: (_) {},
                        onStartCall: _startCall,
                      ),
                    ],
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _List extends StatelessWidget {
  const _List({
    required this.items,
    required this.emptyText,
    required this.onConfirm,
    required this.onDecline,
    required this.onStartCall,
  });

  final List<AppointmentRecord> items;
  final String emptyText;
  final ValueChanged<String> onConfirm;
  final ValueChanged<String> onDecline;
  final ValueChanged<AppointmentRecord> onStartCall;

  @override
  Widget build(BuildContext context) {
    if (items.isEmpty) {
      return Center(
        child: Text(
          emptyText,
          style: const TextStyle(color: CedalionColors.textOnDarkMuted),
        ),
      );
    }

    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(18, 0, 18, 28),
      itemCount: items.length,
      separatorBuilder: (_, _) => const SizedBox(height: 12),
      itemBuilder: (_, idx) {
        final apt = items[idx];
        return CedalionCreamCard(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      apt.patientName ?? 'Patient',
                      style: CedalionTypography.bodySans(
                        fontSize: 15.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  CedalionStatusPill(
                    label: apt.status.toUpperCase(),
                    backgroundColor: CedalionColors.primary,
                    foregroundColor: CedalionColors.cream,
                  ),
                ],
              ),
              const SizedBox(height: 4),
              Text(
                '${DateFormat('EEE, d MMM • h:mm a').format(apt.scheduledStart)} • ${apt.accessibilityMode}',
                style: CedalionTypography.bodySans(
                  fontSize: 12.5,
                  color: CedalionColors.textOnLightMuted,
                ),
              ),
              if (apt.reason != null && apt.reason!.isNotEmpty) ...[
                const SizedBox(height: 6),
                Text(
                  apt.reason!,
                  style: CedalionTypography.bodySans(fontSize: 12.5),
                ),
              ],
              if (apt.status == 'pending') ...[
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton(
                        style: OutlinedButton.styleFrom(
                          foregroundColor: CedalionColors.emergencyRed,
                          side: const BorderSide(
                              color: CedalionColors.emergencyRed),
                        ),
                        onPressed: () => onDecline(apt.id),
                        child: const Text('Decline'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: ElevatedButton(
                        onPressed: () => onConfirm(apt.id),
                        child: const Text('Confirm'),
                      ),
                    ),
                  ],
                ),
              ] else if (apt.status == 'confirmed') ...[
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton(
                        style: OutlinedButton.styleFrom(
                          foregroundColor: CedalionColors.emergencyRed,
                          side: const BorderSide(
                              color: CedalionColors.emergencyRed),
                        ),
                        onPressed: () => onDecline(apt.id),
                        child: const Text('Cancel'),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: ElevatedButton.icon(
                        onPressed: () => onStartCall(apt),
                        icon: const Icon(Icons.videocam_rounded, size: 18),
                        label: const Text('Start Call'),
                      ),
                    ),
                  ],
                ),
              ],
            ],
          ),
        );
      },
    );
  }
}
