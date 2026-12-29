import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/providers/app_providers.dart';

class ConsultScreen extends ConsumerStatefulWidget {
  const ConsultScreen({super.key, this.initialTab = 0});
  final int initialTab;

  @override
  ConsumerState<ConsultScreen> createState() => _ConsultScreenState();
}

class _ConsultScreenState extends ConsumerState<ConsultScreen>
    with SingleTickerProviderStateMixin {
  late final TabController _tabController;
  String _searchQuery = '';
  String _selectedSpecialty = 'All';

  @override
  void initState() {
    super.initState();
    _tabController = TabController(
      length: 2,
      vsync: this,
      initialIndex: widget.initialTab.clamp(0, 1),
    );
  }

  @override
  void didUpdateWidget(covariant ConsultScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialTab != widget.initialTab) {
      _tabController.animateTo(widget.initialTab.clamp(0, 1));
    }
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  void _openDoctorBookingSheet(VerifiedDoctorSummary doctor) {
    AppointmentSlotModel? selectedSlot;
    final reasonCtrl = TextEditingController();
    final a11y = ref.read(accessibilityProvider);

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Consumer(
        builder: (ctx, ref, _) {
          final slotsAsync =
              ref.watch(doctorAvailableSlotsProvider(doctor.userId));
          return StatefulBuilder(
            builder: (ctx, setSheetState) {
              return SingleChildScrollView(
                padding: EdgeInsets.fromLTRB(
                  20,
                  14,
                  20,
                  MediaQuery.of(ctx).viewInsets.bottom + 26,
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        doctor.signedAvatarUrl != null
                            ? CircleAvatar(
                                radius: 32,
                                backgroundImage:
                                    NetworkImage(doctor.signedAvatarUrl!),
                              )
                            : CedalionPortraitAvatar(
                                initials: doctor.initials,
                                size: 64,
                                isDoctor: true,
                              ),
                        const SizedBox(width: 14),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                doctor.fullName,
                                style: CedalionTypography.serifTitle(
                                  fontSize: 22,
                                  color: CedalionColors.cream,
                                ),
                              ),
                              Text(
                                '${doctor.specialization} • ${doctor.experienceYears} yrs',
                                style: const TextStyle(
                                  color: CedalionColors.goldAccent,
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              Text(
                                '${doctor.qualifications} • ${doctor.hospital}',
                                style: const TextStyle(
                                  color: CedalionColors.textOnDarkMuted,
                                  fontSize: 12,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                    if (doctor.consultationDetails.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Text(
                        doctor.consultationDetails,
                        style: const TextStyle(
                          color: CedalionColors.cream,
                          fontSize: 13.5,
                        ),
                      ),
                    ],
                    const SizedBox(height: 14),
                    Text(
                      'Real-Time Available Slots',
                      style: CedalionTypography.serifTitle(
                        fontSize: 17,
                        color: CedalionColors.cream,
                      ),
                    ),
                    const SizedBox(height: 8),
                    slotsAsync.when(
                      loading: () => const Padding(
                        padding: EdgeInsets.all(12),
                        child: CircularProgressIndicator(),
                      ),
                      error: (e, _) => Text(
                        'Unable to load slots: $e',
                        style: const TextStyle(
                          color: CedalionColors.emergencyRed,
                        ),
                      ),
                      data: (slots) {
                        if (slots.isEmpty) {
                          return const Text(
                            'No open slots currently published by this doctor.',
                            style: TextStyle(
                              color: CedalionColors.textOnDarkMuted,
                            ),
                          );
                        }
                        selectedSlot ??= slots.first;
                        return Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            for (final slot in slots)
                              ChoiceChip(
                                label: Text(
                                  DateFormat('EEE, d MMM • h:mm a')
                                      .format(slot.startsAt),
                                ),
                                selected: selectedSlot?.id == slot.id,
                                selectedColor: CedalionColors.cardSurface,
                                labelStyle: TextStyle(
                                  color: selectedSlot?.id == slot.id
                                      ? CedalionColors.textOnLight
                                      : CedalionColors.cream,
                                  fontWeight: FontWeight.w600,
                                ),
                                onSelected: (_) =>
                                    setSheetState(() => selectedSlot = slot),
                              ),
                          ],
                        );
                      },
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: reasonCtrl,
                      decoration: const InputDecoration(
                        labelText: 'Reason / Symptoms (optional)',
                      ),
                    ),
                    const SizedBox(height: 16),
                    SizedBox(
                      width: double.infinity,
                      child: ElevatedButton.icon(
                        onPressed: selectedSlot == null
                            ? null
                            : () async {
                                try {
                                  await ref
                                      .read(appointmentsControllerProvider
                                          .notifier)
                                      .bookSlot(
                                        slotId: selectedSlot!.id,
                                        accessibilityMode: a11y.mode.label,
                                        reason: reasonCtrl.text.trim(),
                                      );
                                  if (ctx.mounted) Navigator.pop(ctx);
                                  _tabController.animateTo(1);
                                  if (mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      SnackBar(
                                        content: Text(
                                          'Booked ${doctor.fullName} successfully.',
                                        ),
                                      ),
                                    );
                                  }
                                } catch (e) {
                                  if (mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      SnackBar(
                                        backgroundColor:
                                            CedalionColors.emergencyRed,
                                        content: Text('Booking failed: $e'),
                                      ),
                                    );
                                  }
                                }
                              },
                        icon: const Icon(Icons.event_available_rounded),
                        label: const Text('Confirm Atomic Slot Booking'),
                      ),
                    ),
                  ],
                ),
              );
            },
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final doctorsAsync = ref.watch(verifiedDoctorsProvider);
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
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Consult',
                    style: CedalionTypography.serifTitle(
                      fontSize: 30,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const Text(
                    'Verified doctors, AI intake & live consultations',
                    style: TextStyle(
                      color: CedalionColors.textOnDarkMuted,
                      fontSize: 13,
                    ),
                  ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 0, 18, 12),
              child: Material(
                color: CedalionColors.darkSurface,
                borderRadius: BorderRadius.circular(16),
                child: InkWell(
                  borderRadius: BorderRadius.circular(16),
                  onTap: () => context.push('/ai-assistant'),
                  child: Container(
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(16),
                      border: Border.all(
                        color: CedalionColors.primary,
                        width: 1.4,
                      ),
                    ),
                    child: Row(
                      children: [
                        Container(
                          width: 44,
                          height: 44,
                          decoration: BoxDecoration(
                            color: CedalionColors.primary
                                .withValues(alpha: 0.35),
                            shape: BoxShape.circle,
                          ),
                          child: const Icon(
                            Icons.sign_language_rounded,
                            color: CedalionColors.goldAccent,
                          ),
                        ),
                        const SizedBox(width: 12),
                        const Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                'AI Patient Assistant (ISL Intake)',
                                style: TextStyle(
                                  color: CedalionColors.cream,
                                  fontWeight: FontWeight.w700,
                                  fontSize: 15,
                                ),
                              ),
                              SizedBox(height: 2),
                              Text(
                                '24-keyword sign input • ISL avatar replies • AI memo',
                                style: TextStyle(
                                  color: CedalionColors.textOnDarkMuted,
                                  fontSize: 12,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const Icon(
                          Icons.chevron_right_rounded,
                          color: CedalionColors.goldAccent,
                        ),
                      ],
                    ),
                  ),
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
                    Tab(text: 'Find Doctor'),
                    Tab(text: 'Appointments'),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            Expanded(
              child: TabBarView(
                controller: _tabController,
                children: [
                  doctorsAsync.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (e, _) => Center(
                      child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Text(
                          'Could not fetch verified doctors: $e',
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: CedalionColors.textOnDarkMuted,
                          ),
                        ),
                      ),
                    ),
                    data: (doctors) {
                      final specialties = {
                        'All',
                        for (final d in doctors) d.specialization,
                      }.toList();
                      final filtered = doctors.where((d) {
                        final specOk = _selectedSpecialty == 'All' ||
                            d.specialization == _selectedSpecialty;
                        final q = _searchQuery.trim().toLowerCase();
                        final queryOk = q.isEmpty ||
                            d.fullName.toLowerCase().contains(q) ||
                            d.specialization.toLowerCase().contains(q);
                        return specOk && queryOk;
                      }).toList();

                      return RefreshIndicator(
                        onRefresh: () async =>
                            ref.invalidate(verifiedDoctorsProvider),
                        child: ListView(
                          padding: const EdgeInsets.fromLTRB(18, 0, 18, 28),
                          children: [
                            TextField(
                              onChanged: (v) =>
                                  setState(() => _searchQuery = v),
                              decoration: const InputDecoration(
                                prefixIcon: Icon(Icons.search_rounded),
                                hintText: 'Search verified doctors or specialty...',
                              ),
                            ),
                            const SizedBox(height: 10),
                            SizedBox(
                              height: 38,
                              child: ListView.separated(
                                scrollDirection: Axis.horizontal,
                                itemCount: specialties.length,
                                separatorBuilder: (_, _) =>
                                    const SizedBox(width: 8),
                                itemBuilder: (_, i) {
                                  final s = specialties[i];
                                  return ChoiceChip(
                                    label: Text(s),
                                    selected: _selectedSpecialty == s,
                                    selectedColor: CedalionColors.primary,
                                    onSelected: (_) => setState(
                                      () => _selectedSpecialty = s,
                                    ),
                                  );
                                },
                              ),
                            ),
                            const SizedBox(height: 14),
                            if (filtered.isEmpty)
                              const Padding(
                                padding: EdgeInsets.all(20),
                                child: Text(
                                  'No verified doctors match your filter yet.',
                                  textAlign: TextAlign.center,
                                  style: TextStyle(
                                    color: CedalionColors.textOnDarkMuted,
                                  ),
                                ),
                              )
                            else
                              for (final doc in filtered)
                                Padding(
                                  padding: const EdgeInsets.only(bottom: 12),
                                  child: CedalionTapScale(
                                    onTap: () => _openDoctorBookingSheet(doc),
                                    child: CedalionCreamCard(
                                      padding: const EdgeInsets.all(14),
                                      child: Row(
                                        children: [
                                          doc.signedAvatarUrl != null
                                              ? CircleAvatar(
                                                  radius: 26,
                                                  backgroundImage: NetworkImage(
                                                    doc.signedAvatarUrl!,
                                                  ),
                                                )
                                              : CedalionPortraitAvatar(
                                                  initials: doc.initials,
                                                  size: 52,
                                                  isDoctor: true,
                                                ),
                                          const SizedBox(width: 12),
                                          Expanded(
                                            child: Column(
                                              crossAxisAlignment:
                                                  CrossAxisAlignment.start,
                                              children: [
                                                Text(
                                                  doc.fullName,
                                                  style: CedalionTypography
                                                      .bodySans(
                                                    fontSize: 15.5,
                                                    fontWeight: FontWeight.w700,
                                                  ),
                                                ),
                                                Text(
                                                  '${doc.specialization} • ${doc.experienceYears} yrs',
                                                  style: CedalionTypography
                                                      .bodySans(
                                                    fontSize: 12.5,
                                                    color: CedalionColors
                                                        .textOnLightMuted,
                                                  ),
                                                ),
                                              ],
                                            ),
                                          ),
                                          CedalionStatusPill(
                                            label: doc.isAcceptingConsultations
                                                ? 'View Slots'
                                                : 'Paused',
                                            backgroundColor:
                                                CedalionColors.primary,
                                            foregroundColor:
                                                CedalionColors.cream,
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                          ],
                        ),
                      );
                    },
                  ),
                  apptsAsync.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (e, _) => Center(
                      child: Text(
                        'Error loading appointments: $e',
                        style: const TextStyle(
                          color: CedalionColors.textOnDarkMuted,
                        ),
                      ),
                    ),
                    data: (all) {
                      if (all.isEmpty) {
                        return const Center(
                          child: Text(
                            'No appointments booked yet.',
                            style: TextStyle(
                              color: CedalionColors.textOnDarkMuted,
                            ),
                          ),
                        );
                      }
                      return ListView.separated(
                        padding: const EdgeInsets.fromLTRB(18, 0, 18, 28),
                        itemCount: all.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 12),
                        itemBuilder: (_, idx) {
                          final apt = all[idx];
                          return CedalionCreamCard(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Row(
                                  children: [
                                    Expanded(
                                      child: Text(
                                        apt.doctorName ?? 'Doctor',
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
                                  '${apt.doctorSpecialty ?? ''} • ${DateFormat('EEE, d MMM • h:mm a').format(apt.scheduledStart)}',
                                  style: CedalionTypography.bodySans(
                                    fontSize: 12.5,
                                    color: CedalionColors.textOnLightMuted,
                                  ),
                                ),
                                if (apt.isActiveUpcoming) ...[
                                  const SizedBox(height: 12),
                                  Row(
                                    children: [
                                      Expanded(
                                        child: OutlinedButton(
                                          style: OutlinedButton.styleFrom(
                                            foregroundColor:
                                                CedalionColors.emergencyRed,
                                            side: const BorderSide(
                                              color:
                                                  CedalionColors.emergencyRed,
                                            ),
                                          ),
                                          onPressed: () => ref
                                              .read(
                                                  appointmentsControllerProvider
                                                      .notifier)
                                              .updateStatus(
                                                appointmentId: apt.id,
                                                newStatus: 'cancelled',
                                              ),
                                          child: const Text('Cancel'),
                                        ),
                                      ),
                                      const SizedBox(width: 10),
                                      Expanded(
                                        child: ElevatedButton.icon(
                                          onPressed: () => context.push(
                                            '/waiting-room',
                                            extra: apt,
                                          ),
                                          icon: const Icon(
                                            Icons.videocam_rounded,
                                            size: 18,
                                          ),
                                          label: const Text('Join Room'),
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
                    },
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
