import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/doctor.dart';
import '../../shared/providers/app_providers.dart';
import '../../shared/repositories/demo_repositories.dart';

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

  static const _specialties = [
    'All',
    'General Physician',
    'ENT & Audiology',
    'Cardiology',
    'Gastroenterology',
  ];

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

  void _openDoctorProfileSheet(Doctor doctor) {
    String selectedSlot = doctor.availableSlots.first;
    final a11y = ref.read(accessibilityProvider);

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) {
        return StatefulBuilder(
          builder: (ctx, setSheetState) {
            return SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(20, 14, 20, 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Hero(
                        tag: 'doctor-avatar-${doctor.id}',
                        child: _DoctorAvatarImage(doctor: doctor, size: 68),
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              doctor.name,
                              style: CedalionTypography.serifTitle(
                                fontSize: 22,
                                color: CedalionColors.cream,
                              ),
                            ),
                            Text(
                              '${doctor.specialty} • ${doctor.experienceYears} yrs exp',
                              style: const TextStyle(
                                color: CedalionColors.goldAccent,
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              doctor.hospital,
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
                  const SizedBox(height: 16),
                  Text(
                    doctor.bio,
                    style: const TextStyle(
                      color: CedalionColors.cream,
                      fontSize: 13.5,
                      height: 1.45,
                    ),
                  ),
                  const SizedBox(height: 14),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final badge in doctor.accessibilitySupport)
                        CedalionStatusPill(
                          label: badge,
                          icon: Icons.accessibility_new_rounded,
                        ),
                    ],
                  ),
                  const SizedBox(height: 18),
                  Text(
                    'Select Appointment Slot',
                    style: CedalionTypography.serifTitle(
                      fontSize: 17,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final slot in doctor.availableSlots)
                        ChoiceChip(
                          label: Text(slot),
                          selected: selectedSlot == slot,
                          selectedColor: CedalionColors.cardSurface,
                          labelStyle: TextStyle(
                            color: selectedSlot == slot
                                ? CedalionColors.textOnLight
                                : CedalionColors.cream,
                            fontWeight: FontWeight.w600,
                          ),
                          onSelected: (_) =>
                              setSheetState(() => selectedSlot = slot),
                        ),
                    ],
                  ),
                  const SizedBox(height: 20),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: () {
                            Navigator.pop(ctx);
                            context.push('/live-consultation');
                          },
                          icon: const Icon(Icons.videocam_rounded),
                          label: const Text('Demo Live Call'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: ElevatedButton.icon(
                          onPressed: () async {
                            final confirmed = await showDialog<bool>(
                              context: ctx,
                              builder: (dCtx) => AlertDialog(
                                backgroundColor: CedalionColors.darkSurface,
                                title: const Text('Confirm Appointment?'),
                                content: Text(
                                  'Book consultation with ${doctor.name} for $selectedSlot using ${a11y.mode.label} mode? (Demonstration booking)',
                                ),
                                actions: [
                                  TextButton(
                                    onPressed: () => Navigator.pop(dCtx, false),
                                    child: const Text('Cancel'),
                                  ),
                                  ElevatedButton(
                                    onPressed: () => Navigator.pop(dCtx, true),
                                    child: const Text('Confirm Booking'),
                                  ),
                                ],
                              ),
                            );
                            if (confirmed == true && ctx.mounted) {
                              ref
                                  .read(appointmentsProvider.notifier)
                                  .bookAppointment(
                                    doctor: doctor,
                                    slot: selectedSlot,
                                    accessibilityModeLabel: a11y.mode.label,
                                  );
                              Navigator.pop(ctx);
                              _tabController.animateTo(1);
                              if (!mounted) return;
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(
                                  content: Text(
                                    'Booked ${doctor.name} • $selectedSlot (Demo)',
                                  ),
                                ),
                              );
                            }
                          },
                          icon: const Icon(Icons.check_circle_outline),
                          label: const Text('Book Slot'),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            );
          },
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final appointments = ref.watch(appointmentsProvider);
    final filteredDoctors = DemoRepositories.doctors.where((doc) {
      final matchesSpecialty = _selectedSpecialty == 'All' ||
          doc.specialty == _selectedSpecialty;
      final q = _searchQuery.trim().toLowerCase();
      final matchesQuery = q.isEmpty ||
          doc.name.toLowerCase().contains(q) ||
          doc.specialty.toLowerCase().contains(q) ||
          doc.languages.any((l) => l.toLowerCase().contains(q));
      return matchesSpecialty && matchesQuery;
    }).toList();

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // Header
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 14, 18, 10),
              child: Row(
                children: [
                  Expanded(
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
                        const SizedBox(height: 2),
                        const Text(
                          'Accessible specialists & live sign-assisted care',
                          style: TextStyle(
                            color: CedalionColors.textOnDarkMuted,
                            fontSize: 13,
                          ),
                        ),
                      ],
                    ),
                  ),
                  ElevatedButton.icon(
                    onPressed: () => context.push('/live-consultation'),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: CedalionColors.goldAccent,
                      foregroundColor: CedalionColors.textOnLight,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 10,
                      ),
                    ),
                    icon: const Icon(Icons.videocam_rounded, size: 18),
                    label: const Text('Join Live'),
                  ),
                ],
              ),
            ),

            // Segmented Tab Bar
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
                  labelStyle: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 13,
                  ),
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
                  // Tab 1: Find Doctor
                  ListView(
                    padding: const EdgeInsets.fromLTRB(18, 0, 18, 28),
                    children: [
                      TextField(
                        onChanged: (v) => setState(() => _searchQuery = v),
                        decoration: const InputDecoration(
                          prefixIcon: Icon(Icons.search_rounded),
                          hintText:
                              'Search doctor, specialty, or ISL / language...',
                        ),
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        height: 38,
                        child: ListView.separated(
                          scrollDirection: Axis.horizontal,
                          itemCount: _specialties.length,
                          separatorBuilder: (_, _) => const SizedBox(width: 8),
                          itemBuilder: (_, idx) {
                            final spec = _specialties[idx];
                            final selected = _selectedSpecialty == spec;
                            return ChoiceChip(
                              label: Text(spec),
                              selected: selected,
                              selectedColor: CedalionColors.primary,
                              backgroundColor: CedalionColors.darkSurface,
                              labelStyle: TextStyle(
                                color: selected
                                    ? CedalionColors.cream
                                    : CedalionColors.textOnDarkMuted,
                                fontWeight: FontWeight.w600,
                                fontSize: 12.5,
                              ),
                              onSelected: (_) =>
                                  setState(() => _selectedSpecialty = spec),
                            );
                          },
                        ),
                      ),
                      const SizedBox(height: 14),
                      for (final doc in filteredDoctors)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 12),
                          child: CedalionTapScale(
                            onTap: () => _openDoctorProfileSheet(doc),
                            child: CedalionCreamCard(
                              padding: const EdgeInsets.all(14),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Row(
                                    children: [
                                      Hero(
                                        tag: 'doctor-avatar-${doc.id}',
                                        child: _DoctorAvatarImage(
                                          doctor: doc,
                                          size: 54,
                                        ),
                                      ),
                                      const SizedBox(width: 12),
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            Row(
                                              children: [
                                                Expanded(
                                                  child: Text(
                                                    doc.name,
                                                    style: CedalionTypography
                                                        .bodySans(
                                                      fontSize: 15.5,
                                                      fontWeight:
                                                          FontWeight.w700,
                                                    ),
                                                  ),
                                                ),
                                                Icon(
                                                  Icons.star_rounded,
                                                  size: 16,
                                                  color: CedalionColors
                                                      .warningAmber,
                                                ),
                                                const SizedBox(width: 2),
                                                Text(
                                                  doc.rating.toStringAsFixed(1),
                                                  style: CedalionTypography
                                                      .bodySans(
                                                    fontSize: 12.5,
                                                    fontWeight: FontWeight.w700,
                                                  ),
                                                ),
                                              ],
                                            ),
                                            Text(
                                              '${doc.specialty} • ${doc.experienceYears} yrs',
                                              style:
                                                  CedalionTypography.bodySans(
                                                fontSize: 12.5,
                                                color: CedalionColors
                                                    .textOnLightMuted,
                                              ),
                                            ),
                                            const SizedBox(height: 4),
                                            Text(
                                              'Next: ${doc.nextSlot}',
                                              style:
                                                  CedalionTypography.bodySans(
                                                fontSize: 12,
                                                color: CedalionColors.primary,
                                                fontWeight: FontWeight.w700,
                                              ),
                                            ),
                                          ],
                                        ),
                                      ),
                                    ],
                                  ),
                                  const SizedBox(height: 10),
                                  Wrap(
                                    spacing: 6,
                                    runSpacing: 6,
                                    children: [
                                      for (final tag
                                          in doc.accessibilitySupport)
                                        Container(
                                          padding: const EdgeInsets.symmetric(
                                            horizontal: 8,
                                            vertical: 4,
                                          ),
                                          decoration: BoxDecoration(
                                            color: CedalionColors.warmBeigePill,
                                            borderRadius:
                                                BorderRadius.circular(10),
                                          ),
                                          child: Text(
                                            tag,
                                            style: CedalionTypography.bodySans(
                                              fontSize: 11,
                                              fontWeight: FontWeight.w600,
                                            ),
                                          ),
                                        ),
                                      if (doc.isAvailableNow)
                                        Container(
                                          padding: const EdgeInsets.symmetric(
                                            horizontal: 8,
                                            vertical: 4,
                                          ),
                                          decoration: BoxDecoration(
                                            color: CedalionColors.primary,
                                            borderRadius:
                                                BorderRadius.circular(10),
                                          ),
                                          child: Text(
                                            'Available Now',
                                            style: CedalionTypography.bodySans(
                                              fontSize: 11,
                                              color: CedalionColors.cream,
                                              fontWeight: FontWeight.w700,
                                            ),
                                          ),
                                        ),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      const Center(
                        child: CedalionStatusPill(
                          label: 'Demo Physician Directory • Sample Slots',
                        ),
                      ),
                    ],
                  ),

                  // Tab 2: Appointments
                  ListView(
                    padding: const EdgeInsets.fromLTRB(18, 0, 18, 28),
                    children: [
                      _AppointmentGroup(
                        title: 'Upcoming Consultations',
                        items: appointments
                            .where(
                                (a) => a.status == ConsultationStatus.upcoming)
                            .toList(),
                        isUpcoming: true,
                        onJoinLive: () => context.push('/live-consultation'),
                        onCancel: (id) => ref
                            .read(appointmentsProvider.notifier)
                            .cancelAppointment(id),
                      ),
                      const SizedBox(height: 16),
                      _AppointmentGroup(
                        title: 'Previous & Cancelled',
                        items: appointments
                            .where(
                                (a) => a.status != ConsultationStatus.upcoming)
                            .toList(),
                        isUpcoming: false,
                        onJoinLive: () => context.push('/live-consultation'),
                        onCancel: (_) {},
                      ),
                    ],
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

class _DoctorAvatarImage extends StatelessWidget {
  const _DoctorAvatarImage({required this.doctor, required this.size});
  final Doctor doctor;
  final double size;

  @override
  Widget build(BuildContext context) {
    if (doctor.id == 'doc-arjun') {
      return ClipOval(
        child: Image.asset(
          'assets/avatars/doctor_arjun.jpg',
          width: size,
          height: size,
          fit: BoxFit.cover,
        ),
      );
    }
    return CedalionPortraitAvatar(
      initials: doctor.initials,
      size: size,
      isDoctor: true,
      isFemale: doctor.id == 'doc-kavya' || doctor.id == 'doc-ananya',
      backgroundColor: const Color(0xFF28483C),
    );
  }
}

class _AppointmentGroup extends StatelessWidget {
  const _AppointmentGroup({
    required this.title,
    required this.items,
    required this.isUpcoming,
    required this.onJoinLive,
    required this.onCancel,
  });

  final String title;
  final List<ConsultationAppointment> items;
  final bool isUpcoming;
  final VoidCallback onJoinLive;
  final ValueChanged<String> onCancel;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: CedalionTypography.serifTitle(
            fontSize: 18,
            color: CedalionColors.cream,
          ),
        ),
        const SizedBox(height: 10),
        if (items.isEmpty)
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: CedalionColors.darkSurface,
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: CedalionColors.darkBorder),
            ),
            child: const Text(
              'No consultations in this list yet.',
              style: TextStyle(color: CedalionColors.textOnDarkMuted),
            ),
          )
        else
          for (final apt in items)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: CedalionCreamCard(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        _DoctorAvatarImage(doctor: apt.doctor, size: 46),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                apt.doctor.name,
                                style: CedalionTypography.bodySans(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              Text(
                                '${apt.doctor.specialty} • ${apt.dateLabel}, ${apt.timeLabel}',
                                style: CedalionTypography.bodySans(
                                  fontSize: 12.5,
                                  color: CedalionColors.textOnLightMuted,
                                ),
                              ),
                            ],
                          ),
                        ),
                        CedalionStatusPill(
                          label: apt.accessibilityModeLabel,
                          backgroundColor: CedalionColors.primary,
                          foregroundColor: CedalionColors.cream,
                        ),
                      ],
                    ),
                    if (apt.summaryNotes != null) ...[
                      const SizedBox(height: 10),
                      Text(
                        apt.summaryNotes!,
                        style: CedalionTypography.bodySans(
                          fontSize: 12.5,
                          color: CedalionColors.textOnLightMuted,
                        ),
                      ),
                    ],
                    if (isUpcoming) ...[
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: OutlinedButton(
                              style: OutlinedButton.styleFrom(
                                foregroundColor: CedalionColors.emergencyRed,
                                side: BorderSide(
                                  color: CedalionColors.emergencyRed
                                      .withValues(alpha: 0.45),
                                ),
                              ),
                              onPressed: () => onCancel(apt.id),
                              child: const Text('Cancel'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: ElevatedButton.icon(
                              onPressed: onJoinLive,
                              icon: const Icon(Icons.videocam_rounded, size: 18),
                              label: const Text('Start Video'),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
            ),
      ],
    );
  }
}
