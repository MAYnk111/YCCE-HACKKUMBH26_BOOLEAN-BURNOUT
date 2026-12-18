import 'package:flutter/material.dart';
import 'package:flutter/physics.dart';
import 'package:flutter/services.dart';
import 'package:flutter_animate/flutter_animate.dart';
import 'package:go_router/go_router.dart';
import '../theme/cedalion_colors.dart';

/// Checks whether animations should be suppressed due to app setting or OS preference.
bool shouldReduceMotion(BuildContext context, {bool appReducedMotion = false}) {
  if (appReducedMotion) return true;
  final mq = MediaQuery.maybeOf(context);
  return (mq?.disableAnimations ?? false) || (mq?.accessibleNavigation ?? false);
}

/// Staggered entrance wrapper that gracefully becomes static when reduced motion is enabled.
class CedalionStaggerEntrance extends StatelessWidget {
  const CedalionStaggerEntrance({
    super.key,
    required this.child,
    this.index = 0,
    this.reducedMotion = false,
    this.slideOffset = 14,
  });

  final Widget child;
  final int index;
  final bool reducedMotion;
  final double slideOffset;

  @override
  Widget build(BuildContext context) {
    if (shouldReduceMotion(context, appReducedMotion: reducedMotion)) {
      return child;
    }

    final delay = Duration(milliseconds: (index * 45).clamp(0, 320));
    return child
        .animate(delay: delay)
        .fadeIn(duration: 360.ms, curve: Curves.easeOutCubic)
        .slideY(
          begin: slideOffset / 100,
          end: 0,
          duration: 380.ms,
          curve: Curves.easeOutCubic,
        );
  }
}

/// Subtle tactile scale-down & haptic feedback on tap for premium buttons and cards.
class CedalionTapScale extends StatefulWidget {
  const CedalionTapScale({
    super.key,
    required this.child,
    this.onTap,
    this.onLongPress,
    this.reducedMotion = false,
    this.enableHaptics = true,
    this.semanticLabel,
    this.isButton = true,
  });

  final Widget child;
  final VoidCallback? onTap;
  final VoidCallback? onLongPress;
  final bool reducedMotion;
  final bool enableHaptics;
  final String? semanticLabel;
  final bool isButton;

  @override
  State<CedalionTapScale> createState() => _CedalionTapScaleState();
}

class _CedalionTapScaleState extends State<CedalionTapScale> {
  bool _pressed = false;

  void _setPressed(bool value) {
    if (!mounted || _pressed == value) return;
    setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final reduce =
        shouldReduceMotion(context, appReducedMotion: widget.reducedMotion);

    Widget content = GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: widget.onTap != null ? (_) => _setPressed(true) : null,
      onTapUp: widget.onTap != null ? (_) => _setPressed(false) : null,
      onTapCancel: () => _setPressed(false),
      onTap: widget.onTap == null
          ? null
          : () {
              if (widget.enableHaptics) {
                HapticFeedback.selectionClick();
              }
              widget.onTap?.call();
            },
      onLongPress: widget.onLongPress,
      child: AnimatedScale(
        scale: (_pressed && !reduce) ? 0.972 : 1.0,
        duration: reduce ? Duration.zero : const Duration(milliseconds: 110),
        curve: Curves.easeOutCubic,
        child: widget.child,
      ),
    );

    if (widget.semanticLabel != null) {
      content = Semantics(
        label: widget.semanticLabel,
        button: widget.isButton,
        child: content,
      );
    }

    return content;
  }
}

/// Spring-physics modal bottom sheet matching Cedalion's warm dark surface aesthetic.
Future<T?> showCedalionBottomSheet<T>({
  required BuildContext context,
  required WidgetBuilder builder,
  bool isScrollControlled = true,
}) {
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: isScrollControlled,
    backgroundColor: Colors.transparent,
    barrierColor: Colors.black.withValues(alpha: 0.65),
    sheetAnimationStyle: AnimationStyle(
      duration: const Duration(milliseconds: 360),
      reverseDuration: const Duration(milliseconds: 240),
    ),
    builder: (ctx) => _SpringSheetContainer(child: builder(ctx)),
  );
}

class _SpringSheetContainer extends StatefulWidget {
  const _SpringSheetContainer({required this.child});
  final Widget child;

  @override
  State<_SpringSheetContainer> createState() => _SpringSheetContainerState();
}

class _SpringSheetContainerState extends State<_SpringSheetContainer>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController.unbounded(vsync: this);
    const spring = SpringDescription(mass: 1, stiffness: 320, damping: 28);
    _controller.animateWith(SpringSimulation(spring, 0.08, 0.0, -1.8));
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final reduce = shouldReduceMotion(context);
    final inner = Container(
      decoration: const BoxDecoration(
        color: CedalionColors.darkSurface,
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
        border: Border(
          top: BorderSide(color: CedalionColors.goldBorderSubtle, width: 1.2),
        ),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const SizedBox(height: 10),
            Container(
              width: 44,
              height: 4,
              decoration: BoxDecoration(
                color: CedalionColors.goldAccent.withValues(alpha: 0.45),
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            Flexible(child: widget.child),
          ],
        ),
      ),
    );

    if (reduce) return inner;
    return AnimatedBuilder(
      animation: _controller,
      builder: (_, child) => Transform.translate(
        offset: Offset(0, _controller.value * 160),
        child: child,
      ),
      child: inner,
    );
  }
}

/// Smooth custom page transition for GoRouter subpages.
CustomTransitionPage<T> buildCedalionTransitionPage<T>({
  required LocalKey key,
  required Widget child,
  bool reducedMotion = false,
}) {
  return CustomTransitionPage<T>(
    key: key,
    child: child,
    transitionDuration:
        reducedMotion ? Duration.zero : const Duration(milliseconds: 280),
    reverseTransitionDuration:
        reducedMotion ? Duration.zero : const Duration(milliseconds: 220),
    transitionsBuilder: (context, animation, secondaryAnimation, child) {
      if (reducedMotion || shouldReduceMotion(context)) return child;
      final curved = CurvedAnimation(
        parent: animation,
        curve: Curves.easeOutCubic,
      );
      return FadeTransition(
        opacity: curved,
        child: SlideTransition(
          position: Tween<Offset>(
            begin: const Offset(0, 0.03),
            end: Offset.zero,
          ).animate(curved),
          child: child,
        ),
      );
    },
  );
}
