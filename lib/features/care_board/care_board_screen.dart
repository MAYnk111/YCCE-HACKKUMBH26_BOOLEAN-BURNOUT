import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_backgrounds.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/care_task.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class CareBoardScreen extends ConsumerStatefulWidget {
  const CareBoardScreen({super.key});

  @override
  ConsumerState<CareBoardScreen> createState() => _CareBoardScreenState();
}

class _CareBoardScreenState extends ConsumerState<CareBoardScreen> {
  final PageController _pageController = PageController();
  int _activeColumnIndex = 0;
  CareTaskSource? _sourceFilter;
  final Set<String> _expandedIds = {};
  final Set<String> _acknowledgedAgentIds = {};
  List<Map<String, dynamic>> _agentReminders = const [];
  List<Map<String, dynamic>> _agentFollowups = const [];
  bool _agentSyncing = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _syncBackendAgentTasks();
    });
  }

  Future<void> _syncBackendAgentTasks() async {
    if (_agentSyncing) return;
    final auth = ref.read(authControllerProvider);
    final gw = ref.read(fastApiGatewayProvider);
    final patientId = auth.user?.id ?? '';
    if (patientId.isEmpty || !gw.isConfigured) return;

    setState(() => _agentSyncing = true);
    try {
      final token =
          ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
      final reminders = await gw.fetchPatientReminders(
        patientId: patientId,
        approvedOnly: true,
        authJwt: token,
      );
      final followups = await gw.fetchPatientFollowups(
        patientId: patientId,
        approvedOnly: true,
        authJwt: token,
      );
      if (!mounted) return;
      setState(() {
        _agentReminders = reminders;
        _agentFollowups = followups;
        _agentSyncing = false;
      });
      await _showPendingConfirmationPopups(reminders, followups);
    } catch (_) {
      if (mounted) setState(() => _agentSyncing = false);
    }
  }

  Future<void> _showPendingConfirmationPopups(
    List<Map<String, dynamic>> reminders,
    List<Map<String, dynamic>> followups,
  ) async {
    for (final r in reminders) {
      final id = r['id']?.toString() ?? '';
      if (id.isEmpty || _acknowledgedAgentIds.contains(id) || !mounted) continue;
      _acknowledgedAgentIds.add(id);
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          backgroundColor: CedalionColors.darkSurfaceElevated,
          title: const Text(
            'Doctor-Approved Medicine Reminder',
            style: TextStyle(color: CedalionColors.cream, fontSize: 16),
          ),
          content: Text(
            '${r['medication_name'] ?? r['title'] ?? 'Medication'} '
            '${r['dose'] ?? ''}${r['unit'] ?? ''}\n'
            'Frequency: ${r['frequency'] ?? 'As directed'}\n'
            'Time: ${r['time_of_day'] ?? 'To be confirmed'}',
            style: const TextStyle(color: CedalionColors.cream, fontSize: 13),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Acknowledge'),
            ),
          ],
        ),
      );
    }
    for (final f in followups) {
      final id = f['id']?.toString() ?? '';
      if (id.isEmpty || _acknowledgedAgentIds.contains(id) || !mounted) continue;
      _acknowledgedAgentIds.add(id);
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          backgroundColor: CedalionColors.darkSurfaceElevated,
          title: const Text(
            'Doctor-Approved Follow-up',
            style: TextStyle(color: CedalionColors.cream, fontSize: 16),
          ),
          content: Text(
            'Date: ${f['resolved_date'] ?? f['target_date_expression'] ?? 'TBD'}\n'
            'Details: ${f['checkin_prompt'] ?? f['purpose'] ?? ''}',
            style: const TextStyle(color: CedalionColors.cream, fontSize: 13),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Acknowledge'),
            ),
          ],
        ),
      );
    }
  }

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  void _selectColumn(int index) {
    setState(() => _activeColumnIndex = index);
    _pageController.animateToPage(
      index,
      duration: const Duration(milliseconds: 280),
      curve: Curves.easeOutCubic,
    );
  }

  Future<void> _openMedicationSheet(CareTask task) async {
    String selectedTime = task.scheduledTimeLabel ?? '8:00 PM';
    final times = ['8:00 AM', '1:30 PM', '8:00 PM', '9:30 PM'];

    await showCedalionBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => Padding(
          padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Medication Schedule & Confirmation',
                style: CedalionTypography.serifTitle(
                  fontSize: 20,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                task.description,
                style: const TextStyle(color: CedalionColors.textOnDarkMuted),
              ),
              const SizedBox(height: 14),
              const Text(
                'Select Reminder Time',
                style: TextStyle(
                  color: CedalionColors.goldAccent,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final t in times)
                    ChoiceChip(
                      label: Text(t),
                      selected: selectedTime == t,
                      selectedColor: CedalionColors.cardSurface,
                      labelStyle: TextStyle(
                        color: selectedTime == t
                            ? CedalionColors.textOnLight
                            : CedalionColors.cream,
                        fontWeight: FontWeight.w700,
                      ),
                      onSelected: (_) =>
                          setSheetState(() => selectedTime = t),
                    ),
                ],
              ),
              const SizedBox(height: 18),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () async {
                        final ok = await _confirmAction(
                          ctx,
                          title: 'Confirm Reminder Time',
                          message:
                              'Schedule medication reminder at $selectedTime daily?',
                        );
                        if (ok && ctx.mounted) {
                          ref
                              .read(careBoardProvider.notifier)
                              .confirmMedicationSchedule(task.id, selectedTime);
                          Navigator.pop(ctx);
                        }
                      },
                      child: const Text('Schedule Time'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: ElevatedButton(
                      onPressed: () async {
                        final ok = await _confirmAction(
                          ctx,
                          title: 'Confirm Medication Taken',
                          message:
                              'Record today\'s dose for "${task.title}" as completed?',
                        );
                        if (ok && ctx.mounted) {
                          ref
                              .read(careBoardProvider.notifier)
                              .confirmMedicationTaken(task.id);
                          Navigator.pop(ctx);
                        }
                      },
                      child: const Text('Mark Taken'),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<void> _openFollowUpSlotSheet(CareTask task) async {
    String selectedSlot = 'Tomorrow, 10:30 AM';
    final slots = [
      'Tomorrow, 10:30 AM',
      'Tomorrow, 4:00 PM',
      'Thu, 11:15 AM',
      'Fri, 2:30 PM',
    ];

    await showCedalionBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => Padding(
          padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Follow-up Appointment Slot',
                style: CedalionTypography.serifTitle(
                  fontSize: 20,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                task.description,
                style: const TextStyle(color: CedalionColors.textOnDarkMuted),
              ),
              const SizedBox(height: 14),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final s in slots)
                    ChoiceChip(
                      label: Text(s),
                      selected: selectedSlot == s,
                      selectedColor: CedalionColors.cardSurface,
                      labelStyle: TextStyle(
                        color: selectedSlot == s
                            ? CedalionColors.textOnLight
                            : CedalionColors.cream,
                        fontWeight: FontWeight.w700,
                      ),
                      onSelected: (_) =>
                          setSheetState(() => selectedSlot = s),
                    ),
                ],
              ),
              const SizedBox(height: 18),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton.icon(
                  onPressed: () async {
                    final ok = await _confirmAction(
                      ctx,
                      title: 'Confirm Follow-up Booking',
                      message:
                          'Confirm follow-up consultation slot "$selectedSlot"? (Demo booking)',
                    );
                    if (ok && ctx.mounted) {
                      ref
                          .read(careBoardProvider.notifier)
                          .confirmFollowUpSlot(task.id, selectedSlot);
                      Navigator.pop(ctx);
                    }
                  },
                  icon: const Icon(Icons.event_available_rounded),
                  label: const Text('Confirm Follow-up Slot'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Future<bool> _confirmAction(
    BuildContext context, {
    required String title,
    required String message,
  }) async {
    final res = await showDialog<bool>(
      context: context,
      builder: (dCtx) => AlertDialog(
        backgroundColor: CedalionColors.darkSurface,
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dCtx, false),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            onPressed: () => Navigator.pop(dCtx, true),
            child: const Text('Confirm'),
          ),
        ],
      ),
    );
    return res ?? false;
  }

  void _openAddTaskSheet() {
    final titleCtrl = TextEditingController();
    final descCtrl = TextEditingController();
    CareTaskType type = CareTaskType.doctorInstruction;

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => Padding(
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
                'Add Care Board Action',
                style: CedalionTypography.serifTitle(
                  fontSize: 20,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: titleCtrl,
                decoration: const InputDecoration(labelText: 'Action Title'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: descCtrl,
                maxLines: 2,
                decoration: const InputDecoration(labelText: 'Instruction'),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final t in CareTaskType.values)
                    ChoiceChip(
                      label: Text(t.label),
                      selected: type == t,
                      selectedColor: CedalionColors.primary,
                      onSelected: (_) => setSheetState(() => type = t),
                    ),
                ],
              ),
              const SizedBox(height: 16),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton(
                  onPressed: () {
                    if (titleCtrl.text.trim().isEmpty) return;
                    ref.read(careBoardProvider.notifier).addCustomTask(
                          title: titleCtrl.text.trim(),
                          description: descCtrl.text.trim().isEmpty
                              ? 'Added from Care Board'
                              : descCtrl.text.trim(),
                          type: type,
                        );
                    Navigator.pop(ctx);
                  },
                  child: const Text('Add to Care Board'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tasks = ref.watch(careBoardProvider);
    final total = tasks.length;
    final doneCount =
        tasks.where((t) => t.column == CareColumn.completed).length;
    final progress = total == 0 ? 0.0 : doneCount / total;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      floatingActionButton: FloatingActionButton(
        heroTag: 'care-board-fab',
        backgroundColor: CedalionColors.primary,
        foregroundColor: CedalionColors.cream,
        shape: CircleBorder(
          side: BorderSide(
            color: CedalionColors.goldAccent.withValues(alpha: 0.45),
          ),
        ),
        onPressed: _openAddTaskSheet,
        child: const Icon(Icons.add_rounded, size: 28),
      ),
      body: Stack(
        children: [
          const CareBoardHeaderBackdrop(),
          SafeArea(
            bottom: false,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Editorial Header matching Reference Screen 3
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 18, 20, 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Care Board',
                        style: CedalionTypography.serifTitle(
                          fontSize: 32,
                          color: CedalionColors.cream,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Your post-consultation care, in action.',
                        style: CedalionTypography.bodySans(
                          fontSize: 14,
                          color: CedalionColors.cream.withValues(alpha: 0.9),
                        ),
                      ),
                    ],
                  ),
                ),

                // Progress & source filter strip
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 20),
                  child: Column(
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: ClipRRect(
                              borderRadius: BorderRadius.circular(999),
                              child: LinearProgressIndicator(
                                value: progress,
                                minHeight: 6,
                                backgroundColor: CedalionColors.darkSurface,
                                color: CedalionColors.goldAccent,
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Text(
                            '$doneCount/$total done',
                            style: const TextStyle(
                              color: CedalionColors.goldAccent,
                              fontSize: 11.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      SingleChildScrollView(
                        scrollDirection: Axis.horizontal,
                        child: Row(
                          children: [
                            _SourceChip(
                              label: 'All Tasks',
                              selected: _sourceFilter == null,
                              onTap: () =>
                                  setState(() => _sourceFilter = null),
                            ),
                            const SizedBox(width: 8),
                            _SourceChip(
                              label: 'Doctor Approved',
                              selected:
                                  _sourceFilter == CareTaskSource.doctorApproved,
                              onTap: () => setState(() => _sourceFilter =
                                  CareTaskSource.doctorApproved),
                            ),
                            const SizedBox(width: 8),
                            _SourceChip(
                              label: 'AI-Extracted',
                              selected:
                                  _sourceFilter == CareTaskSource.aiExtracted,
                              onTap: () => setState(() =>
                                  _sourceFilter = CareTaskSource.aiExtracted),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),

                const SizedBox(height: 12),

                // 3-Column Tab Selector with DragTarget support
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 18),
                  child: Container(
                    padding: const EdgeInsets.all(4),
                    decoration: BoxDecoration(
                      color: CedalionColors.darkSurface.withValues(alpha: 0.9),
                      borderRadius: BorderRadius.circular(24),
                      border: Border.all(color: CedalionColors.darkBorder),
                    ),
                    child: Row(
                      children: List.generate(CareColumn.values.length, (i) {
                        final col = CareColumn.values[i];
                        final active = _activeColumnIndex == i;
                        final count = tasks
                            .where((t) =>
                                t.column == col &&
                                (_sourceFilter == null ||
                                    t.source == _sourceFilter))
                            .length;
                        return Expanded(
                          child: DragTarget<CareTask>(
                            onAcceptWithDetails: (details) {
                              ref
                                  .read(careBoardProvider.notifier)
                                  .moveTask(details.data.id, col);
                              _selectColumn(i);
                            },
                            builder: (context, candidate, _) {
                              final hovering = candidate.isNotEmpty;
                              return InkWell(
                                borderRadius: BorderRadius.circular(20),
                                onTap: () => _selectColumn(i),
                                child: AnimatedContainer(
                                  duration: const Duration(milliseconds: 200),
                                  padding:
                                      const EdgeInsets.symmetric(vertical: 9),
                                  decoration: BoxDecoration(
                                    color: active
                                        ? CedalionColors.cardSurface
                                        : (hovering
                                            ? CedalionColors.primary
                                            : Colors.transparent),
                                    borderRadius: BorderRadius.circular(20),
                                  ),
                                  child: Text(
                                    '${col.label} ($count)',
                                    textAlign: TextAlign.center,
                                    style: TextStyle(
                                      color: active
                                          ? CedalionColors.textOnLight
                                          : CedalionColors.cream,
                                      fontWeight: FontWeight.w700,
                                      fontSize: 12.5,
                                    ),
                                  ),
                                ),
                              );
                            },
                          ),
                        );
                      }),
                    ),
                  ),
                ),

                const SizedBox(height: 12),

                if (_agentReminders.isNotEmpty || _agentFollowups.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
                    child: Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: CedalionColors.darkSurfaceElevated,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(color: CedalionColors.goldAccent),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Row(
                            children: [
                              const Expanded(
                                child: Text(
                                  'Doctor-Approved Schedule',
                                  style: TextStyle(
                                    color: CedalionColors.goldAccent,
                                    fontSize: 12.5,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              InkWell(
                                onTap: _syncBackendAgentTasks,
                                child: const Icon(
                                  Icons.refresh_rounded,
                                  size: 16,
                                  color: CedalionColors.goldAccent,
                                ),
                              ),
                            ],
                          ),
                          for (final r in _agentReminders) ...[
                            const SizedBox(height: 4),
                            Text(
                              '• Med: ${r['medication_name'] ?? r['title'] ?? 'Medication'} '
                              '${r['dose'] ?? ''}${r['unit'] ?? ''} '
                              '(${r['frequency'] ?? ''}) @ ${r['time_of_day'] ?? 'TBD'}',
                              style: const TextStyle(color: CedalionColors.cream, fontSize: 12),
                            ),
                          ],
                          for (final f in _agentFollowups) ...[
                            const SizedBox(height: 4),
                            Text(
                              '• Follow-up: ${f['resolved_date'] ?? f['target_date_expression'] ?? 'TBD'} '
                              '— ${f['checkin_prompt'] ?? f['purpose'] ?? ''}',
                              style: const TextStyle(color: CedalionColors.cream, fontSize: 12),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),

                // Swipeable Kanban Columns
                Expanded(
                  child: PageView.builder(
                    controller: _pageController,
                    onPageChanged: (idx) =>
                        setState(() => _activeColumnIndex = idx),
                    itemCount: CareColumn.values.length,
                    itemBuilder: (_, colIdx) {
                      final col = CareColumn.values[colIdx];
                      final colTasks = tasks
                          .where((t) =>
                              t.column == col &&
                              (_sourceFilter == null ||
                                  t.source == _sourceFilter))
                          .toList();
                      if (colTasks.isEmpty) {
                        return Center(
                          child: Padding(
                            padding: const EdgeInsets.all(28),
                            child: Text(
                              'No tasks in ${col.label}.\nSwipe or long-press a card to move it between columns.',
                              textAlign: TextAlign.center,
                              style: const TextStyle(
                                color: CedalionColors.textOnDarkMuted,
                              ),
                            ),
                          ),
                        );
                      }

                      return ListView.separated(
                        padding: const EdgeInsets.fromLTRB(18, 2, 18, 88),
                        itemCount: colTasks.length,
                        separatorBuilder: (_, _) => const SizedBox(height: 12),
                        itemBuilder: (_, idx) {
                          final task = colTasks[idx];
                          final isExpanded = _expandedIds.contains(task.id);
                          return LongPressDraggable<CareTask>(
                            data: task,
                            feedback: Material(
                              color: Colors.transparent,
                              child: SizedBox(
                                width: MediaQuery.of(context).size.width - 36,
                                child: Opacity(
                                  opacity: 0.92,
                                  child: _CareTaskCard(
                                    task: task,
                                    isExpanded: false,
                                    onToggleExpand: () {},
                                    onPrimaryAction: () {},
                                    onCheckToggle: () {},
                                  ),
                                ),
                              ),
                            ),
                            childWhenDragging: Opacity(
                              opacity: 0.35,
                              child: _CareTaskCard(
                                task: task,
                                isExpanded: isExpanded,
                                onToggleExpand: () {},
                                onPrimaryAction: () {},
                                onCheckToggle: () {},
                              ),
                            ),
                            child: _CareTaskCard(
                              task: task,
                              isExpanded: isExpanded,
                              onToggleExpand: () {
                                setState(() {
                                  if (isExpanded) {
                                    _expandedIds.remove(task.id);
                                  } else {
                                    _expandedIds.add(task.id);
                                  }
                                });
                              },
                              onPrimaryAction: () =>
                                  _handleContextualAction(task),
                              onCheckToggle: () async {
                                if (task.column == CareColumn.completed) {
                                  ref
                                      .read(careBoardProvider.notifier)
                                      .moveTask(task.id, CareColumn.toDo);
                                  return;
                                }
                                if (task.type == CareTaskType.medication) {
                                  await _openMedicationSheet(task);
                                } else {
                                  ref
                                      .read(careBoardProvider.notifier)
                                      .moveTask(task.id, CareColumn.completed);
                                }
                              },
                            ),
                          );
                        },
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  void _handleContextualAction(CareTask task) {
    switch (task.type) {
      case CareTaskType.medication:
        _openMedicationSheet(task);
      case CareTaskType.followUp:
        _openFollowUpSlotSheet(task);
      case CareTaskType.symptomMonitoring:
        context.push('/pain-map');
      case CareTaskType.uploadReport:
        context.push('/medical-records');
      case CareTaskType.labTest:
      case CareTaskType.doctorInstruction:
        setState(() {
          if (_expandedIds.contains(task.id)) {
            _expandedIds.remove(task.id);
          } else {
            _expandedIds.add(task.id);
          }
        });
    }
  }
}

class _SourceChip extends StatelessWidget {
  const _SourceChip({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 6),
        decoration: BoxDecoration(
          color: selected
              ? CedalionColors.primary
              : CedalionColors.darkSurface.withValues(alpha: 0.85),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: selected
                ? CedalionColors.goldAccent
                : CedalionColors.darkBorder,
          ),
        ),
        child: Text(
          label,
          style: TextStyle(
            color: selected
                ? CedalionColors.cream
                : CedalionColors.textOnDarkMuted,
            fontSize: 11.5,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
    );
  }
}

class _CareTaskCard extends StatelessWidget {
  const _CareTaskCard({
    required this.task,
    required this.isExpanded,
    required this.onToggleExpand,
    required this.onPrimaryAction,
    required this.onCheckToggle,
  });

  final CareTask task;
  final bool isExpanded;
  final VoidCallback onToggleExpand;
  final VoidCallback onPrimaryAction;
  final VoidCallback onCheckToggle;

  IconData _iconFor(CareTaskType type) {
    return switch (type) {
      CareTaskType.medication => Icons.medication_rounded,
      CareTaskType.followUp => Icons.calendar_month_rounded,
      CareTaskType.labTest => Icons.science_outlined,
      CareTaskType.symptomMonitoring => Icons.monitor_heart_outlined,
      CareTaskType.uploadReport => Icons.note_add_outlined,
      CareTaskType.doctorInstruction => Icons.medical_information_outlined,
    };
  }

  @override
  Widget build(BuildContext context) {
    final isAi = task.source == CareTaskSource.aiExtracted;
    final isDone = task.column == CareColumn.completed;

    return InkWell(
      borderRadius: BorderRadius.circular(20),
      onTap: onToggleExpand,
      child: CedalionCreamCard(
        padding: const EdgeInsets.all(14),
        borderRadius: 20,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(
                    color: CedalionColors.cream,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: CedalionColors.primary.withValues(alpha: 0.14),
                    ),
                  ),
                  child: Icon(
                    _iconFor(task.type),
                    color: CedalionColors.primary,
                    size: 22,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        task.title,
                        style: CedalionTypography.bodySans(
                          fontSize: 15.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        task.description,
                        style: CedalionTypography.bodySans(
                          fontSize: 12.8,
                          color: CedalionColors.textOnLightMuted,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 6,
                        runSpacing: 6,
                        children: [
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 8,
                              vertical: 3,
                            ),
                            decoration: BoxDecoration(
                              color: isAi
                                  ? const Color(0xFFEBD9BC)
                                  : const Color(0xFFDCE8DF),
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Text(
                              isAi
                                  ? 'AI-Extracted Suggestion'
                                  : 'Doctor Approved',
                              style: TextStyle(
                                fontSize: 10.5,
                                fontWeight: FontWeight.w700,
                                color: isAi
                                    ? const Color(0xFF7D5318)
                                    : CedalionColors.primary,
                              ),
                            ),
                          ),
                          if (task.scheduledSlotLabel != null)
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 8,
                                vertical: 3,
                              ),
                              decoration: BoxDecoration(
                                color: CedalionColors.primary,
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: Text(
                                task.scheduledSlotLabel!,
                                style: const TextStyle(
                                  fontSize: 10.5,
                                  fontWeight: FontWeight.w700,
                                  color: CedalionColors.cream,
                                ),
                              ),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    if (task.type == CareTaskType.medication &&
                        task.scheduledTimeLabel != null)
                      InkWell(
                        onTap: onPrimaryAction,
                        child: Container(
                          margin: const EdgeInsets.only(bottom: 8),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 4,
                          ),
                          decoration: BoxDecoration(
                            color: const Color(0xFFF0D49B),
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              const Icon(
                                Icons.notifications_active_outlined,
                                size: 13,
                                color: CedalionColors.primary,
                              ),
                              const SizedBox(width: 4),
                              Text(
                                task.scheduledTimeLabel!,
                                style: const TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w800,
                                  color: CedalionColors.textOnLight,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    if (task.type == CareTaskType.followUp &&
                        task.column == CareColumn.toDo)
                      ElevatedButton(
                        style: ElevatedButton.styleFrom(
                          minimumSize: const Size(78, 34),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 12,
                            vertical: 6,
                          ),
                          backgroundColor: CedalionColors.primary,
                          shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(18),
                          ),
                        ),
                        onPressed: onPrimaryAction,
                        child: const Text(
                          'Book Slot',
                          style: TextStyle(fontSize: 11.5),
                        ),
                      )
                    else
                      InkWell(
                        borderRadius: BorderRadius.circular(20),
                        onTap: onCheckToggle,
                        child: Padding(
                          padding: const EdgeInsets.all(6),
                          child: Icon(
                            isDone
                                ? Icons.check_circle_rounded
                                : Icons.radio_button_unchecked_rounded,
                            color: isDone
                                ? CedalionColors.primary
                                : CedalionColors.textOnLightMuted,
                            size: 24,
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ),
            AnimatedCrossFade(
              firstChild: const SizedBox.shrink(),
              secondChild: Padding(
                padding: const EdgeInsets.only(top: 10),
                child: Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: CedalionColors.cream.withValues(alpha: 0.72),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (task.clinicalNotes != null)
                        Text(
                          task.clinicalNotes!,
                          style: CedalionTypography.bodySans(
                            fontSize: 12,
                            color: CedalionColors.textOnLightMuted,
                          ),
                        ),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          if (task.dueDateLabel != null)
                            Text(
                              'Timeline: ${task.dueDateLabel}',
                              style: CedalionTypography.bodySans(
                                fontSize: 11.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          const Spacer(),
                          TextButton(
                            onPressed: onPrimaryAction,
                            child: Text(
                              switch (task.type) {
                                CareTaskType.medication => 'Adjust Time',
                                CareTaskType.followUp => 'Select Slot',
                                CareTaskType.symptomMonitoring =>
                                  'Open Pain Map →',
                                CareTaskType.uploadReport =>
                                  'Select Document →',
                                _ => 'Collapse',
                              },
                              style: const TextStyle(
                                color: CedalionColors.primary,
                                fontWeight: FontWeight.w700,
                                fontSize: 12,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
              ),
              crossFadeState: isExpanded
                  ? CrossFadeState.showSecond
                  : CrossFadeState.showFirst,
              duration: const Duration(milliseconds: 220),
            ),
          ],
        ),
      ),
    );
  }
}
