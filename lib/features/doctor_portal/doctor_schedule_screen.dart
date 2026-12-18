import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:table_calendar/table_calendar.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class DoctorScheduleScreen extends ConsumerStatefulWidget {
  const DoctorScheduleScreen({super.key});

  @override
  ConsumerState<DoctorScheduleScreen> createState() =>
      _DoctorScheduleScreenState();
}

class _DoctorScheduleScreenState extends ConsumerState<DoctorScheduleScreen> {
  DateTime _selectedDay = DateTime.now();
  DateTime _focusedDay = DateTime.now();
  int _durationMinutes = 30;
  TimeOfDay _startTime = const TimeOfDay(hour: 10, minute: 0);
  TimeOfDay _endTime = const TimeOfDay(hour: 13, minute: 0);
  bool _creating = false;

  Future<void> _generateSlotsForDay() async {
    final docId = ref.read(authControllerProvider).user?.id;
    if (docId == null) return;

    final startDt = DateTime(
      _selectedDay.year,
      _selectedDay.month,
      _selectedDay.day,
      _startTime.hour,
      _startTime.minute,
    );
    final endDt = DateTime(
      _selectedDay.year,
      _selectedDay.month,
      _selectedDay.day,
      _endTime.hour,
      _endTime.minute,
    );

    if (!endDt.isAfter(startDt)) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('End time must be after start time.')),
      );
      return;
    }

    final starts = <DateTime>[];
    var cursor = startDt;
    while (cursor
            .add(Duration(minutes: _durationMinutes))
            .compareTo(endDt) <=
        0) {
      if (cursor.isAfter(DateTime.now())) {
        starts.add(cursor);
      }
      cursor = cursor.add(Duration(minutes: _durationMinutes));
    }

    if (starts.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('No future slots fit inside that time window.'),
        ),
      );
      return;
    }

    setState(() => _creating = true);
    try {
      await ref.read(clinicalRepoProvider).createDoctorSlots(
            doctorId: docId,
            startTimes: starts,
            durationMinutes: _durationMinutes,
          );
      ref.invalidate(doctorOwnSlotsProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Published ${starts.length} live slot(s).')),
        );
      }
    } finally {
      if (mounted) setState(() => _creating = false);
    }
  }

  Future<void> _blockSelectedDay() async {
    final docId = ref.read(authControllerProvider).user?.id;
    if (docId == null) return;
    await ref.read(clinicalRepoProvider).blockDoctorDate(
          doctorId: docId,
          date: _selectedDay,
        );
    ref.invalidate(doctorOwnSlotsProvider);
    ref.invalidate(doctorBlockedDatesProvider);
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Date marked unavailable.')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final slotsAsync = ref.watch(doctorOwnSlotsProvider);
    final blockedDates = ref.watch(doctorBlockedDatesProvider).valueOrNull ?? const [];
    final selectedStr = DateFormat('yyyy-MM-dd').format(_selectedDay);
    final isBlocked = blockedDates.contains(selectedStr);

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        bottom: false,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(18, 14, 18, 28),
          children: [
            Text(
              'Schedule & Availability',
              style: CedalionTypography.serifTitle(
                fontSize: 28,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 10),

            // Calendar
            Container(
              decoration: BoxDecoration(
                color: CedalionColors.darkSurface,
                borderRadius: BorderRadius.circular(20),
                border: Border.all(color: CedalionColors.darkBorder),
              ),
              child: TableCalendar<dynamic>(
                firstDay: DateTime.now().subtract(const Duration(days: 7)),
                lastDay: DateTime.now().add(const Duration(days: 90)),
                focusedDay: _focusedDay,
                selectedDayPredicate: (d) => isSameDay(d, _selectedDay),
                onDaySelected: (sel, foc) => setState(() {
                  _selectedDay = sel;
                  _focusedDay = foc;
                }),
                headerStyle: const HeaderStyle(
                  formatButtonVisible: false,
                  titleCentered: true,
                  titleTextStyle: TextStyle(
                    color: CedalionColors.cream,
                    fontWeight: FontWeight.w700,
                  ),
                  leftChevronIcon: Icon(
                    Icons.chevron_left,
                    color: CedalionColors.goldAccent,
                  ),
                  rightChevronIcon: Icon(
                    Icons.chevron_right,
                    color: CedalionColors.goldAccent,
                  ),
                ),
                calendarStyle: const CalendarStyle(
                  selectedDecoration: BoxDecoration(
                    color: CedalionColors.primary,
                    shape: BoxShape.circle,
                  ),
                  todayDecoration: BoxDecoration(
                    color: CedalionColors.goldMuted,
                    shape: BoxShape.circle,
                  ),
                  defaultTextStyle: TextStyle(color: CedalionColors.cream),
                  weekendTextStyle: TextStyle(color: CedalionColors.goldAccent),
                ),
              ),
            ),

            const SizedBox(height: 14),

            // Slot Builder Card
            CedalionCreamCard(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          DateFormat('EEEE, d MMM').format(_selectedDay),
                          style: CedalionTypography.serifTitle(
                            fontSize: 19,
                            color: CedalionColors.textOnLight,
                          ),
                        ),
                      ),
                      if (isBlocked)
                        const CedalionStatusPill(
                          label: 'Date Blocked',
                          backgroundColor: CedalionColors.emergencyRed,
                          foregroundColor: Colors.white,
                        ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 8,
                    children: [
                      for (final d in [15, 20, 30, 45, 60])
                        ChoiceChip(
                          label: Text('$d min'),
                          selected: _durationMinutes == d,
                          selectedColor: CedalionColors.primary,
                          labelStyle: TextStyle(
                            color: _durationMinutes == d
                                ? CedalionColors.cream
                                : CedalionColors.textOnLight,
                          ),
                          onSelected: (_) =>
                              setState(() => _durationMinutes = d),
                        ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: CedalionColors.primary,
                            side: const BorderSide(color: CedalionColors.primary),
                          ),
                          onPressed: () async {
                            final picked = await showTimePicker(
                              context: context,
                              initialTime: _startTime,
                            );
                            if (picked != null) {
                              setState(() => _startTime = picked);
                            }
                          },
                          child: Text('Start: ${_startTime.format(context)}'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: OutlinedButton(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: CedalionColors.primary,
                            side: const BorderSide(color: CedalionColors.primary),
                          ),
                          onPressed: () async {
                            final picked = await showTimePicker(
                              context: context,
                              initialTime: _endTime,
                            );
                            if (picked != null) {
                              setState(() => _endTime = picked);
                            }
                          },
                          child: Text('End: ${_endTime.format(context)}'),
                        ),
                      ),
                    ],
                  ),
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
                          onPressed: _blockSelectedDay,
                          child: const Text('Block Date'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: ElevatedButton(
                          onPressed: _creating ? null : _generateSlotsForDay,
                          child: Text(
                            _creating ? 'Saving...' : 'Create Slots',
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),

            const SizedBox(height: 16),

            Text(
              'Slots for ${DateFormat('d MMM').format(_selectedDay)}',
              style: CedalionTypography.serifTitle(
                fontSize: 18,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 8),

            slotsAsync.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (e, _) => Text(
                'Error loading slots: $e',
                style: const TextStyle(color: CedalionColors.textOnDarkMuted),
              ),
              data: (allSlots) {
                final daySlots = allSlots
                    .where((s) => isSameDay(s.startsAt, _selectedDay))
                    .toList();
                if (daySlots.isEmpty) {
                  return const Text(
                    'No slots created for this date yet.',
                    style: TextStyle(color: CedalionColors.textOnDarkMuted),
                  );
                }
                return Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final slot in daySlots)
                      Chip(
                        backgroundColor: slot.status == 'booked'
                            ? CedalionColors.primary
                            : CedalionColors.darkSurfaceElevated,
                        label: Text(
                          '${DateFormat('h:mm a').format(slot.startsAt)} (${slot.status})',
                          style: const TextStyle(color: CedalionColors.cream),
                        ),
                        deleteIcon: slot.status == 'booked'
                            ? null
                            : const Icon(
                                Icons.close,
                                size: 16,
                                color: CedalionColors.goldAccent,
                              ),
                        onDeleted: slot.status == 'booked'
                            ? null
                            : () async {
                                await ref
                                    .read(clinicalRepoProvider)
                                    .deleteUnbookedSlot(slot.id);
                                ref.invalidate(doctorOwnSlotsProvider);
                              },
                      ),
                  ],
                );
              },
            ),
          ],
        ),
      ),
    );
  }
}
