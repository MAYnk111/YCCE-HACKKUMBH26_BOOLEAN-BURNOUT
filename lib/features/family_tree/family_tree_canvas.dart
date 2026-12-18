import 'package:flutter/material.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../shared/models/family_member.dart';

/// Interactive multi-generation Family Health Tree canvas with animated
/// connecting branches, pinch-to-zoom/pan support, condition badges, and consent masking.
class FamilyHealthTreeCanvas extends StatefulWidget {
  const FamilyHealthTreeCanvas({
    super.key,
    required this.members,
    required this.onMemberTap,
    this.activeFilter,
    this.reducedMotion = false,
    this.height = 295,
    this.interactive = true,
  });

  final List<FamilyMember> members;
  final ValueChanged<FamilyMember> onMemberTap;
  final ConditionCategory? activeFilter;
  final bool reducedMotion;
  final double height;
  final bool interactive;

  @override
  State<FamilyHealthTreeCanvas> createState() => _FamilyHealthTreeCanvasState();
}

class _FamilyHealthTreeCanvasState extends State<FamilyHealthTreeCanvas>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 900),
    );
    if (widget.reducedMotion) {
      _controller.value = 1.0;
    } else {
      _controller.forward();
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final treeContent = LayoutBuilder(
      builder: (context, constraints) {
        final w = constraints.maxWidth;
        final h = widget.height;
        final positions = _computePositions(widget.members, w, h);

        return SizedBox(
          width: w,
          height: h,
          child: Stack(
            children: [
              // Animated branch lines
              AnimatedBuilder(
                animation: _controller,
                builder: (_, _) => CustomPaint(
                  size: Size(w, h),
                  painter: _TreeBranchPainter(
                    members: widget.members,
                    positions: positions,
                    progress: _controller.value,
                  ),
                ),
              ),
              // Circular nodes
              for (final member in widget.members)
                if (positions[member.id] != null)
                  _FamilyNodeWidget(
                    member: member,
                    center: positions[member.id]!,
                    dimmed: widget.activeFilter != null &&
                        member.conditionCategory != widget.activeFilter,
                    onTap: () => widget.onMemberTap(member),
                  ),
            ],
          ),
        );
      },
    );

    if (!widget.interactive) return treeContent;

    return SizedBox(
      height: widget.height,
      child: InteractiveViewer(
        minScale: 0.75,
        maxScale: 2.4,
        boundaryMargin: const EdgeInsets.all(36),
        child: treeContent,
      ),
    );
  }

  Map<String, Offset> _computePositions(
    List<FamilyMember> members,
    double w,
    double h,
  ) {
    final Map<int, List<FamilyMember>> byGen = {0: [], 1: [], 2: []};
    for (final m in members) {
      (byGen[m.generation.clamp(0, 2)] ??= []).add(m);
    }

    final Map<String, Offset> out = {};
    final genY = {
      0: h * 0.19,
      1: h * 0.50,
      2: h * 0.80,
    };

    for (final entry in byGen.entries) {
      final list = entry.value;
      if (list.isEmpty) continue;
      final y = genY[entry.key]!;
      if (list.length == 1) {
        out[list.first.id] = Offset(w * 0.50, y);
      } else {
        final span = entry.key == 0 ? w * 0.44 : w * 0.60;
        final startX = (w - span) / 2;
        final step = span / (list.length - 1);
        for (int i = 0; i < list.length; i++) {
          out[list[i].id] = Offset(startX + step * i, y);
        }
      }
    }
    return out;
  }
}

class _TreeBranchPainter extends CustomPainter {
  _TreeBranchPainter({
    required this.members,
    required this.positions,
    required this.progress,
  });

  final List<FamilyMember> members;
  final Map<String, Offset> positions;
  final double progress;

  @override
  void paint(Canvas canvas, Size size) {
    final linePaint = Paint()
      ..color = CedalionColors.cream.withValues(alpha: 0.72 * progress)
      ..strokeWidth = 2.0
      ..style = PaintingStyle.stroke
      ..strokeCap = StrokeCap.round;

    final gen0 = members.where((m) => m.generation == 0).toList();
    final gen1 = members.where((m) => m.generation == 1).toList();
    final gen2 = members.where((m) => m.generation == 2).toList();

    // Connect grandparents -> horizontal bar -> drop to parents
    if (gen0.length >= 2 && gen1.isNotEmpty) {
      final p0 = positions[gen0[0].id]!;
      final p1 = positions[gen0[1].id]!;
      final mid0 = Offset((p0.dx + p1.dx) / 2, p0.dy);
      canvas.drawLine(p0, p1, linePaint);

      final parentY = positions[gen1.first.id]!.dy;
      final midDrop = Offset(mid0.dx, (mid0.dy + parentY) / 2);
      canvas.drawLine(mid0, midDrop, linePaint);

      for (final p in gen1) {
        final pp = positions[p.id]!;
        canvas.drawLine(midDrop, Offset(pp.dx, midDrop.dy), linePaint);
        canvas.drawLine(Offset(pp.dx, midDrop.dy), pp, linePaint);
      }
    }

    // Connect parents -> center trunk -> patient / self
    if (gen1.length >= 2 && gen2.isNotEmpty) {
      final a = positions[gen1[0].id]!;
      final b = positions[gen1[1].id]!;
      final mid1 = Offset((a.dx + b.dx) / 2, a.dy);
      canvas.drawLine(a, b, linePaint);

      for (final c in gen2) {
        final cp = positions[c.id]!;
        canvas.drawLine(mid1, cp, linePaint);
      }
    } else if (gen1.isNotEmpty && gen2.isNotEmpty) {
      for (final c in gen2) {
        canvas.drawLine(positions[gen1.first.id]!, positions[c.id]!, linePaint);
      }
    }
  }

  @override
  bool shouldRepaint(covariant _TreeBranchPainter old) =>
      old.progress != progress || old.members != members;
}

class _FamilyNodeWidget extends StatelessWidget {
  const _FamilyNodeWidget({
    required this.member,
    required this.center,
    required this.dimmed,
    required this.onTap,
  });

  final FamilyMember member;
  final Offset center;
  final bool dimmed;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final radius = member.isSelf ? 35.0 : 28.0;
    return Positioned(
      left: center.dx - radius - 8,
      top: center.dy - radius - 8,
      child: Opacity(
        opacity: dimmed ? 0.32 : 1.0,
        child: Semantics(
          label:
              '${member.name}, ${member.relation}, ${member.consentVisible ? member.conditionCategory.label : "Consent hidden"}',
          button: true,
          child: InkWell(
            borderRadius: BorderRadius.circular(radius + 10),
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: Stack(
                clipBehavior: Clip.none,
                children: [
                  if (member.isSelf)
                    ClipOval(
                      child: Container(
                        width: radius * 2,
                        height: radius * 2,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: CedalionColors.goldAccent,
                            width: 2.5,
                          ),
                        ),
                        child: ClipOval(
                          child: Image.asset(
                            'assets/avatars/patient_jivendra.jpg',
                            fit: BoxFit.cover,
                          ),
                        ),
                      ),
                    )
                  else
                    CedalionPortraitAvatar(
                      initials: member.initials,
                      size: radius * 2,
                      backgroundColor: member.avatarBg,
                      ringColor: member.consentVisible
                          ? CedalionColors.cream.withValues(alpha: 0.8)
                          : CedalionColors.textOnDarkMuted,
                      ringWidth: 2,
                      isElderly: member.generation == 0,
                      isFemale: member.relation.toLowerCase().contains('mother') ||
                          member.relation.toLowerCase().contains('sister'),
                    ),
                  // Reported condition badge or consent lock badge
                  Positioned(
                    right: -2,
                    bottom: -2,
                    child: Container(
                      width: 22,
                      height: 22,
                      decoration: BoxDecoration(
                        color: member.consentVisible
                            ? member.conditionCategory.color
                            : CedalionColors.darkSurface,
                        shape: BoxShape.circle,
                        border: Border.all(
                          color: CedalionColors.cream,
                          width: 1.4,
                        ),
                      ),
                      child: Icon(
                        member.consentVisible
                            ? _iconForCondition(member.conditionCategory)
                            : Icons.lock_outline_rounded,
                        size: 12,
                        color: Colors.white,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  IconData _iconForCondition(ConditionCategory c) {
    return switch (c) {
      ConditionCategory.cardiac => Icons.favorite_rounded,
      ConditionCategory.metabolic => Icons.eco_rounded,
      ConditionCategory.hematology => Icons.water_drop_rounded,
      ConditionCategory.respiratory => Icons.air_rounded,
      ConditionCategory.none => Icons.check_rounded,
    };
  }
}
