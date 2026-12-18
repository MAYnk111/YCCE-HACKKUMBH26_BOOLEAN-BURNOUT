import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_backgrounds.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/family_member.dart';
import '../../shared/providers/app_providers.dart';
import '../family_tree/family_tree_canvas.dart';

class HealthHubScreen extends ConsumerStatefulWidget {
  const HealthHubScreen({super.key});

  @override
  ConsumerState<HealthHubScreen> createState() => _HealthHubScreenState();
}

class _HealthHubScreenState extends ConsumerState<HealthHubScreen> {
  ConditionCategory? _filter;

  void _openMemberProfileSheet(FamilyMember member) {
    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Consumer(
        builder: (ctx, ref, _) {
          final current = ref
              .watch(familyTreeProvider)
              .firstWhere((m) => m.id == member.id, orElse: () => member);
          return Padding(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    CircleAvatar(
                      radius: 26,
                      backgroundColor: current.avatarBg,
                      child: Text(
                        current.initials,
                        style: const TextStyle(
                          color: CedalionColors.cream,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    const SizedBox(width: 14),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            current.name,
                            style: CedalionTypography.serifTitle(
                              fontSize: 21,
                              color: CedalionColors.cream,
                            ),
                          ),
                          Text(
                            '${current.relation} • ${current.age} yrs • Blood ${current.bloodGroup}',
                            style: const TextStyle(
                              color: CedalionColors.goldAccent,
                              fontSize: 13,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 14),
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Consent-Based Record Visibility'),
                  subtitle: const Text(
                    'Controls whether reported conditions appear in clinical tree views',
                  ),
                  value: current.consentVisible,
                  activeTrackColor: CedalionColors.goldAccent,
                  onChanged: (_) => ref
                      .read(familyTreeProvider.notifier)
                      .toggleConsentVisibility(current.id),
                ),
                const Divider(),
                if (current.consentVisible) ...[
                  const Text(
                    'Reported Conditions (Self-Reported Only)',
                    style: TextStyle(
                      color: CedalionColors.cream,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final cond in current.reportedConditions)
                        CedalionStatusPill(
                          label: cond,
                          backgroundColor: current.conditionCategory.color
                              .withValues(alpha: 0.22),
                          foregroundColor: CedalionColors.cream,
                        ),
                    ],
                  ),
                  if (current.notes != null) ...[
                    const SizedBox(height: 10),
                    Text(
                      current.notes!,
                      style: const TextStyle(
                        color: CedalionColors.textOnDarkMuted,
                        fontSize: 12.5,
                      ),
                    ),
                  ],
                ] else
                  const Text(
                    'Health details are hidden per member privacy consent.',
                    style: TextStyle(color: CedalionColors.textOnDarkMuted),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }

  void _openAddFamilyMemberSheet() {
    final nameCtrl = TextEditingController();
    final relationCtrl = TextEditingController(text: 'Sibling');
    final conditionCtrl = TextEditingController();
    int generation = 2;
    ConditionCategory category = ConditionCategory.none;
    bool consent = true;

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => SingleChildScrollView(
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
                'Add Family Member',
                style: CedalionTypography.serifTitle(
                  fontSize: 21,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: nameCtrl,
                decoration: const InputDecoration(labelText: 'Member Name'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: relationCtrl,
                decoration: const InputDecoration(
                  labelText: 'Relationship (e.g. Sister, Uncle)',
                ),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: conditionCtrl,
                decoration: const InputDecoration(
                  labelText: 'Reported Condition (optional)',
                ),
              ),
              const SizedBox(height: 12),
              const Text(
                'Generation Tier',
                style: TextStyle(
                  color: CedalionColors.goldAccent,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 8,
                children: [
                  ChoiceChip(
                    label: const Text('Grandparents'),
                    selected: generation == 0,
                    onSelected: (_) => setSheetState(() => generation = 0),
                  ),
                  ChoiceChip(
                    label: const Text('Parents'),
                    selected: generation == 1,
                    onSelected: (_) => setSheetState(() => generation = 1),
                  ),
                  ChoiceChip(
                    label: const Text('Current Gen'),
                    selected: generation == 2,
                    onSelected: (_) => setSheetState(() => generation = 2),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final cat in ConditionCategory.values)
                    ChoiceChip(
                      label: Text(cat.label),
                      selected: category == cat,
                      onSelected: (_) => setSheetState(() => category = cat),
                    ),
                ],
              ),
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Consent Granted to Display Conditions'),
                value: consent,
                onChanged: (v) => setSheetState(() => consent = v),
              ),
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton(
                  onPressed: () {
                    if (nameCtrl.text.trim().isEmpty) return;
                    ref.read(familyTreeProvider.notifier).addMember(
                          name: nameCtrl.text.trim(),
                          relation: relationCtrl.text.trim(),
                          generation: generation,
                          age: 28,
                          bloodGroup: 'O+',
                          conditions: [
                            if (conditionCtrl.text.trim().isNotEmpty)
                              conditionCtrl.text.trim()
                            else
                              'No reported conditions',
                          ],
                          category: category,
                          consentVisible: consent,
                        );
                    Navigator.pop(ctx);
                  },
                  child: const Text('Add to Family Tree'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _openFullscreenFamilyTree() {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => _FullscreenFamilyTreePage(
          onMemberTap: _openMemberProfileSheet,
          onAddMember: _openAddFamilyMemberSheet,
        ),
      ),
    );
  }

  void _openDoctorAccessSheet() {
    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Consumer(
        builder: (ctx, ref, _) {
          final permissions = ref.watch(doctorAccessProvider);
          return Padding(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Doctor Access & Consent',
                  style: CedalionTypography.serifTitle(
                    fontSize: 21,
                    color: CedalionColors.cream,
                  ),
                ),
                const SizedBox(height: 6),
                const Text(
                  'Manage which clinicians can view your medical records and family health history.',
                  style: TextStyle(color: CedalionColors.textOnDarkMuted),
                ),
                const SizedBox(height: 12),
                for (final doc in permissions)
                  SwitchListTile.adaptive(
                    contentPadding: EdgeInsets.zero,
                    title: Text('${doc.doctorName} (${doc.specialty})'),
                    subtitle: Text('${doc.scopeSummary} • ${doc.expiresLabel}'),
                    value: doc.hasAccess,
                    activeTrackColor: CedalionColors.goldAccent,
                    onChanged: (_) => ref
                        .read(doctorAccessProvider.notifier)
                        .toggleAccess(doc.id),
                  ),
              ],
            ),
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final members = ref.watch(familyTreeProvider);
    final a11y = ref.watch(accessibilityProvider);
    final reduce =
        shouldReduceMotion(context, appReducedMotion: a11y.reducedMotion);

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: Stack(
        children: [
          const HealthHubBackdrop(),
          SafeArea(
            bottom: false,
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(18, 14, 18, 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // Header matching Reference Screen 4
                  Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Health Hub',
                              style: CedalionTypography.serifTitle(
                                fontSize: 32,
                                color: CedalionColors.cream,
                              ),
                            ),
                            const SizedBox(height: 3),
                            const Text(
                              'Your complete health profile.',
                              style: TextStyle(
                                color: CedalionColors.cream,
                                fontSize: 13.5,
                              ),
                            ),
                          ],
                        ),
                      ),
                      IconButton(
                        tooltip: 'Add family member',
                        style: IconButton.styleFrom(
                          backgroundColor:
                              CedalionColors.darkSurface.withValues(alpha: 0.72),
                        ),
                        icon: const Icon(
                          Icons.person_add_alt_1_outlined,
                          color: CedalionColors.cream,
                        ),
                        onPressed: _openAddFamilyMemberSheet,
                      ),
                      const SizedBox(width: 8),
                      IconButton(
                        tooltip: 'Open accessibility & profile settings',
                        style: IconButton.styleFrom(
                          backgroundColor:
                              CedalionColors.darkSurface.withValues(alpha: 0.72),
                        ),
                        icon: const Icon(
                          Icons.settings_outlined,
                          color: CedalionColors.cream,
                        ),
                        onPressed: () => context.push('/profile'),
                      ),
                    ],
                  ),

                  const SizedBox(height: 8),

                  // Condition filter & legend row
                  SizedBox(
                    height: 34,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      children: [
                        _ConditionLegendPill(
                          label: 'All',
                          color: CedalionColors.goldAccent,
                          selected: _filter == null,
                          onTap: () => setState(() => _filter = null),
                        ),
                        for (final cat in ConditionCategory.values)
                          Padding(
                            padding: const EdgeInsets.only(left: 6),
                            child: _ConditionLegendPill(
                              label: cat.label,
                              color: cat.color,
                              selected: _filter == cat,
                              onTap: () => setState(() => _filter = cat),
                            ),
                          ),
                      ],
                    ),
                  ),

                  // Interactive Family Tree centerpiece
                  FamilyHealthTreeCanvas(
                    members: members,
                    activeFilter: _filter,
                    reducedMotion: reduce,
                    onMemberTap: _openMemberProfileSheet,
                  ),

                  const SizedBox(height: 4),

                  // Centered "Family Health Tree ->" pill button
                  Center(
                    child: CedalionTapScale(
                      onTap: _openFullscreenFamilyTree,
                      reducedMotion: reduce,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 20,
                          vertical: 11,
                        ),
                        decoration: BoxDecoration(
                          color: CedalionColors.cardSurface,
                          borderRadius: BorderRadius.circular(24),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(alpha: 0.35),
                              blurRadius: 14,
                              offset: const Offset(0, 6),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(
                              'Family Health Tree',
                              style: CedalionTypography.bodySans(
                                fontSize: 13.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(width: 8),
                            const Icon(
                              Icons.arrow_forward_rounded,
                              size: 17,
                              color: CedalionColors.primary,
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),

                  const SizedBox(height: 18),

                  // 4 Premium Quick-Access Cards (2x2) matching Reference Screen 4
                  GridView.count(
                    crossAxisCount: 2,
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    mainAxisSpacing: 12,
                    crossAxisSpacing: 12,
                    childAspectRatio: 1.24,
                    children: [
                      _HubCard(
                        icon: Icons.create_new_folder_outlined,
                        title: 'Medical Records',
                        subtitle: 'Consultations, prescriptions & reports',
                        onTap: () => context.push('/medical-records'),
                      ),
                      _HubCard(
                        icon: Icons.person_outline_rounded,
                        title: 'Personal Profile',
                        subtitle: 'Basic info, allergies & conditions',
                        onTap: () => context.push('/profile'),
                      ),
                      _HubCard(
                        icon: Icons.verified_user_outlined,
                        title: 'Doctor Access',
                        subtitle: 'Manage record access & consent',
                        onTap: _openDoctorAccessSheet,
                      ),
                      _HubCard(
                        icon: Icons.notifications_none_rounded,
                        title: 'Reminders',
                        subtitle: 'Medication, follow-ups & tests',
                        onTap: () => context.go('/care-board'),
                      ),
                    ],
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

class _ConditionLegendPill extends StatelessWidget {
  const _ConditionLegendPill({
    required this.label,
    required this.color,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final Color color;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          color: selected
              ? CedalionColors.primary
              : CedalionColors.darkSurface.withValues(alpha: 0.78),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: selected
                ? CedalionColors.goldAccent
                : CedalionColors.darkBorder,
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(color: color, shape: BoxShape.circle),
            ),
            const SizedBox(width: 6),
            Text(
              label,
              style: const TextStyle(
                color: CedalionColors.cream,
                fontSize: 11,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _HubCard extends StatelessWidget {
  const _HubCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return CedalionTapScale(
      semanticLabel: '$title, $subtitle',
      onTap: onTap,
      child: CedalionCreamCard(
        padding: const EdgeInsets.all(14),
        borderRadius: 20,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, size: 28, color: CedalionColors.primary),
            const Spacer(),
            Text(
              title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: CedalionTypography.bodySans(
                fontSize: 14.5,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 3),
            Text(
              subtitle,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: CedalionTypography.bodySans(
                fontSize: 11.2,
                color: CedalionColors.textOnLightMuted,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _FullscreenFamilyTreePage extends ConsumerWidget {
  const _FullscreenFamilyTreePage({
    required this.onMemberTap,
    required this.onAddMember,
  });

  final ValueChanged<FamilyMember> onMemberTap;
  final VoidCallback onAddMember;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final members = ref.watch(familyTreeProvider);

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(
        title: const Text('Family Health Tree'),
        actions: [
          TextButton.icon(
            onPressed: onAddMember,
            icon: const Icon(Icons.person_add_alt_1_outlined,
                color: CedalionColors.goldAccent),
            label: const Text(
              'Add',
              style: TextStyle(color: CedalionColors.goldAccent),
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          const Padding(
            padding: EdgeInsets.symmetric(horizontal: 16, vertical: 6),
            child: CedalionStatusPill(
              label:
                  'Pinch to zoom & pan • Self-reported history only (no unsupported predictions)',
              icon: Icons.pinch_outlined,
            ),
          ),
          Expanded(
            child: FamilyHealthTreeCanvas(
              members: members,
              onMemberTap: onMemberTap,
              height: 480,
              interactive: true,
            ),
          ),
        ],
      ),
    );
  }
}
