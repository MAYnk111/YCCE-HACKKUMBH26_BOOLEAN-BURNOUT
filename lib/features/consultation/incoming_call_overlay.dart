import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

/// In-app real-time incoming call banner/dialog triggered by Supabase Realtime
/// when the counterpart inserts a `call_sessions` invitation.
class IncomingCallBanner extends ConsumerWidget {
  const IncomingCallBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final incoming = ref.watch(incomingCallProvider);
    if (incoming == null) return const SizedBox.shrink();

    final callerName = incoming.doctorName ?? 'Clinician';
    return SafeArea(
      child: Align(
        alignment: Alignment.topCenter,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 0),
          child: Material(
            color: Colors.transparent,
            child: CedalionCreamCard(
              borderColor: CedalionColors.goldAccent,
              padding: const EdgeInsets.all(14),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    children: [
                      const CedalionPortraitAvatar(
                        initials: 'DR',
                        size: 46,
                        isDoctor: true,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Text(
                              'INCOMING VIDEO CONSULTATION',
                              style: TextStyle(
                                color: CedalionColors.primary,
                                fontSize: 10.5,
                                fontWeight: FontWeight.w800,
                                letterSpacing: 0.6,
                              ),
                            ),
                            Text(
                              callerName,
                              style: CedalionTypography.serifTitle(
                                fontSize: 18,
                                color: CedalionColors.textOnLight,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: CedalionColors.emergencyRed,
                            side: const BorderSide(
                              color: CedalionColors.emergencyRed,
                            ),
                          ),
                          onPressed: () async {
                            HapticFeedback.mediumImpact();
                            final uid = ref.read(authControllerProvider).user?.id;
                            await ref
                                .read(clinicalRepoProvider)
                                .updateCallSessionStatus(
                                  callSessionId: incoming.id,
                                  status: 'declined',
                                  endedBy: uid,
                                );
                            ref.read(incomingCallProvider.notifier).dismiss();
                          },
                          icon: const Icon(Icons.call_end_rounded),
                          label: const Text('Decline'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: ElevatedButton.icon(
                          onPressed: () async {
                            HapticFeedback.heavyImpact();
                            await ref
                                .read(clinicalRepoProvider)
                                .updateCallSessionStatus(
                                  callSessionId: incoming.id,
                                  status: 'accepted',
                                );
                            ref.read(incomingCallProvider.notifier).dismiss();
                            if (context.mounted) {
                              context.push('/live-consultation', extra: incoming);
                            }
                          },
                          icon: const Icon(Icons.videocam_rounded),
                          label: const Text('Accept'),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Patient Waiting Room for an upcoming confirmed/pending appointment.
/// Listens in real time for the doctor's call invitation (`call_sessions`)
/// and navigates straight into the live WebRTC call when invited.
class ConsultationWaitingRoomScreen extends ConsumerStatefulWidget {
  const ConsultationWaitingRoomScreen({
    super.key,
    required this.appointment,
  });

  final AppointmentRecord appointment;

  @override
  ConsumerState<ConsultationWaitingRoomScreen> createState() =>
      _ConsultationWaitingRoomScreenState();
}

class _ConsultationWaitingRoomScreenState
    extends ConsumerState<ConsultationWaitingRoomScreen> {
  RealtimeChannel? _channel;
  Timer? _pollTimer;
  CallSessionModel? _activeCall;
  bool _navigated = false;

  @override
  void initState() {
    super.initState();
    _checkExistingAndSubscribe();
  }

  Future<void> _checkExisting() async {
    if (_navigated || !mounted) return;
    final cutoff =
        DateTime.now().toUtc().subtract(const Duration(minutes: 30)).toIso8601String();
    final client = ref.read(supabaseClientProvider);
    final rows = await client
        .from('call_sessions')
        .select()
        .eq('appointment_id', widget.appointment.id)
        .inFilter('status', ['ringing', 'accepted', 'active'])
        .gt('created_at', cutoff)
        .order('created_at', ascending: false)
        .limit(1);

    if (rows.isNotEmpty && mounted) {
      final session = CallSessionModel.fromMap(rows.first);
      debugPrint(
        '[CedalionWaitingRoom] joining call_session=${session.id} channel=${session.channelName} initiator=${session.initiatorId}',
      );
      _joinCall(session);
    }
  }

  Future<void> _checkExistingAndSubscribe() async {
    await _checkExisting();
    if (_navigated || !mounted) return;

    final client = ref.read(supabaseClientProvider);
    _channel = client
        .channel('waiting_room_${widget.appointment.id}')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'call_sessions',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'appointment_id',
            value: widget.appointment.id,
          ),
          callback: (payload) {
            final rec = payload.newRecord;
            if (rec.isEmpty) return;
            final session = CallSessionModel.fromMap(rec);
            if (session.isLiveOrRinging && mounted) {
              debugPrint(
                '[CedalionWaitingRoom] realtime event joining call_session=${session.id} channel=${session.channelName}',
              );
              _joinCall(session);
            }
          },
        )
        .subscribe();

    _pollTimer = Timer.periodic(
      const Duration(seconds: 3),
      (_) => _checkExisting(),
    );
  }

  Future<void> _joinCall(CallSessionModel session) async {
    if (_navigated) return;
    _navigated = true;
    _pollTimer?.cancel();
    ref.read(incomingCallProvider.notifier).dismiss();
    setState(() => _activeCall = session);
    await ref.read(clinicalRepoProvider).updateCallSessionStatus(
          callSessionId: session.id,
          status: 'accepted',
        );
    if (mounted) {
      context.pushReplacement('/live-consultation', extra: session);
    }
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _channel?.unsubscribe();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(title: const Text('Consultation Waiting Room')),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: CedalionCreamCard(
            padding: const EdgeInsets.all(22),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const CedalionPortraitAvatar(
                  initials: 'DR',
                  size: 72,
                  isDoctor: true,
                ),
                const SizedBox(height: 14),
                Text(
                  widget.appointment.doctorName ?? 'Your Doctor',
                  style: CedalionTypography.serifTitle(
                    fontSize: 22,
                    color: CedalionColors.textOnLight,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  'Waiting for your doctor to start the live consultation (${widget.appointment.accessibilityMode}).',
                  textAlign: TextAlign.center,
                  style: CedalionTypography.bodySans(
                    fontSize: 13.5,
                    color: CedalionColors.textOnLightMuted,
                  ),
                ),
                const SizedBox(height: 18),
                if (_activeCall == null)
                  const CircularProgressIndicator(color: CedalionColors.primary),
                const SizedBox(height: 14),
                const CedalionStatusPill(
                  label: 'Realtime Channel Active • Auto-joins when doctor starts',
                  icon: Icons.wifi_tethering_rounded,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
