import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../core/widgets/cedalion_backgrounds.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/accessibility_settings.dart';
import '../../shared/providers/app_providers.dart';

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  final ScrollController _scrollController = ScrollController();
  double _scrollOffset = 0;

  @override
  void initState() {
    super.initState();
    _scrollController.addListener(() {
      if (!mounted) return;
      setState(() => _scrollOffset = _scrollController.offset);
    });
  }

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  String _timeGreeting() {
    final hour = DateTime.now().hour;
    if (hour < 12) return 'Good morning,';
    if (hour < 17) return 'Good afternoon,';
    return 'Good evening,';
  }

  void _openAccessibilityModeSheet() {
    final current = ref.read(accessibilityProvider).mode;
    showCedalionBottomSheet(
      context: context,
      builder: (ctx) {
        return Padding(
          padding: const EdgeInsets.fromLTRB(20, 14, 20, 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Accessibility Mode',
                style: CedalionTypography.serifTitle(
                  fontSize: 22,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                'Choose how Cedalion adapts consultations, captions, and 3D sign interpretation.',
                style: Theme.of(ctx).textTheme.bodyMedium,
              ),
              const SizedBox(height: 16),
              for (final mode in AccessibilityMode.values)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: CedalionTapScale(
                    onTap: () {
                      ref.read(accessibilityProvider.notifier).setMode(mode);
                      Navigator.of(ctx).pop();
                    },
                    child: Container(
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: current == mode
                            ? CedalionColors.primary
                            : CedalionColors.darkSurfaceElevated,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(
                          color: current == mode
                              ? CedalionColors.goldAccent
                              : CedalionColors.darkBorder,
                          width: current == mode ? 1.4 : 1,
                        ),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            _iconForMode(mode),
                            color: current == mode
                                ? CedalionColors.goldAccent
                                : CedalionColors.sage,
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  mode.label,
                                  style: const TextStyle(
                                    color: CedalionColors.cream,
                                    fontWeight: FontWeight.w700,
                                    fontSize: 14.5,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  mode.description,
                                  style: const TextStyle(
                                    color: CedalionColors.textOnDarkMuted,
                                    fontSize: 12,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          if (current == mode)
                            const Icon(
                              Icons.check_circle_rounded,
                              color: CedalionColors.goldAccent,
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
    );
  }

  IconData _iconForMode(AccessibilityMode mode) {
    return switch (mode) {
      AccessibilityMode.standard => Icons.hearing_rounded,
      AccessibilityMode.deaf => Icons.closed_caption_rounded,
      AccessibilityMode.speechImpaired => Icons.sign_language_rounded,
      AccessibilityMode.combined => Icons.accessibility_new_rounded,
      AccessibilityMode.custom => Icons.tune_rounded,
    };
  }

  @override
  Widget build(BuildContext context) {
    final profile = ref.watch(userProfileProvider);
    final a11y = ref.watch(accessibilityProvider);
    final unreadCount = ref.watch(unreadNotificationsCountProvider);
    final upcoming = ref.watch(upcomingConsultationProvider);
    final reduce = shouldReduceMotion(context, appReducedMotion: a11y.reducedMotion);
    final firstName = profile.name.split(' ').first;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: Stack(
        children: [
          HomeHeroBackdrop(scrollOffset: _scrollOffset),
          SafeArea(
            bottom: false,
            child: SingleChildScrollView(
              controller: _scrollController,
              physics: const BouncingScrollPhysics(),
              padding: const EdgeInsets.fromLTRB(18, 10, 18, 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // Top Header: Cedalion logo + tagline left, Bell + Profile avatar right
                  CedalionStaggerEntrance(
                    index: 0,
                    reducedMotion: reduce,
                    child: Row(
                      children: [
                        const CedalionLogoMark(size: 36),
                        const SizedBox(width: 10),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                'Cedalion',
                                style: CedalionTypography.serifTitle(
                                  fontSize: 23,
                                  color: CedalionColors.cream,
                                ),
                              ),
                              Text(
                                'Healthcare Without Barriers',
                                style: CedalionTypography.bodySans(
                                  fontSize: 11,
                                  color: CedalionColors.textOnDarkMuted,
                                ),
                              ),
                            ],
                          ),
                        ),
                        // Notification bell
                        Semantics(
                          label: 'Notifications, $unreadCount unread',
                          button: true,
                          child: InkWell(
                            borderRadius: BorderRadius.circular(24),
                            onTap: () => context.push('/notifications'),
                            child: SizedBox(
                              width: 48,
                              height: 48,
                              child: Stack(
                                alignment: Alignment.center,
                                children: [
                                  const Icon(
                                    Icons.notifications_none_rounded,
                                    color: CedalionColors.cream,
                                    size: 25,
                                  ),
                                  if (unreadCount > 0)
                                    Positioned(
                                      top: 10,
                                      right: 10,
                                      child: Container(
                                        width: 9,
                                        height: 9,
                                        decoration: const BoxDecoration(
                                          color: CedalionColors.emergencyRed,
                                          shape: BoxShape.circle,
                                        ),
                                      ),
                                    ),
                                ],
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(width: 2),
                        // Profile photo with shared Hero transition
                        Semantics(
                          label: 'Open profile and settings',
                          button: true,
                          child: CedalionTapScale(
                            onTap: () => context.push('/profile'),
                            reducedMotion: reduce,
                            child: Hero(
                              tag: 'cedalion-user-avatar',
                              child: Container(
                                width: 42,
                                height: 42,
                                decoration: BoxDecoration(
                                  shape: BoxShape.circle,
                                  border: Border.all(
                                    color: CedalionColors.goldAccent
                                        .withValues(alpha: 0.75),
                                    width: 1.6,
                                  ),
                                ),
                                child: ClipOval(
                                  child: Image.asset(
                                    'assets/avatars/patient_jivendra.jpg',
                                    fit: BoxFit.cover,
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: 22),

                  // Personalized Serif Greeting
                  CedalionStaggerEntrance(
                    index: 1,
                    reducedMotion: reduce,
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '${_timeGreeting()}\n$firstName 👋',
                          style: CedalionTypography.serifTitle(
                            fontSize: 32 * a11y.fontScale.clamp(0.95, 1.25),
                            color: CedalionColors.cream,
                          ),
                        ),
                        const SizedBox(height: 10),
                        Text(
                          "Let's take care of your\nhealth today.",
                          style: CedalionTypography.bodySans(
                            fontSize: 15.5,
                            color: CedalionColors.cream.withValues(alpha: 0.92),
                            fontWeight: FontWeight.w400,
                            height: 1.35,
                          ),
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: 16),

                  // Accessibility Mode Selector Pill
                  CedalionStaggerEntrance(
                    index: 2,
                    reducedMotion: reduce,
                    child: CedalionTapScale(
                      semanticLabel:
                          'Accessibility Mode: ${a11y.mode.label}. Tap to change.',
                      onTap: _openAccessibilityModeSheet,
                      reducedMotion: reduce,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 10,
                        ),
                        decoration: BoxDecoration(
                          color: CedalionColors.cardSurface
                              .withValues(alpha: 0.94),
                          borderRadius: BorderRadius.circular(18),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(alpha: 0.25),
                              blurRadius: 14,
                              offset: const Offset(0, 6),
                            ),
                          ],
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Container(
                              width: 30,
                              height: 30,
                              decoration: BoxDecoration(
                                color: CedalionColors.primary
                                    .withValues(alpha: 0.12),
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: const Icon(
                                Icons.accessibility_new_rounded,
                                color: CedalionColors.primary,
                                size: 18,
                              ),
                            ),
                            const SizedBox(width: 10),
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Accessibility Mode',
                                  style: CedalionTypography.bodySans(
                                    fontSize: 10.5,
                                    color: CedalionColors.textOnLightMuted,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                Row(
                                  children: [
                                    Text(
                                      a11y.mode.label,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 13.5,
                                        color: CedalionColors.textOnLight,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    const SizedBox(width: 4),
                                    const Icon(
                                      Icons.keyboard_arrow_down_rounded,
                                      size: 18,
                                      color: CedalionColors.textOnLight,
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),

                  const SizedBox(height: 54),

                  // Primary Start Consultation Card
                  CedalionStaggerEntrance(
                    index: 3,
                    reducedMotion: reduce,
                    child: CedalionTapScale(
                      semanticLabel: 'Start Consultation, Connect with a doctor now',
                      onTap: () => context.push('/live-consultation'),
                      reducedMotion: reduce,
                      child: CedalionCreamCard(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 14,
                        ),
                        borderRadius: 22,
                        child: Row(
                          children: [
                            Container(
                              width: 52,
                              height: 44,
                              decoration: BoxDecoration(
                                color: CedalionColors.primary,
                                borderRadius: BorderRadius.circular(14),
                              ),
                              child: const Icon(
                                Icons.videocam_rounded,
                                color: CedalionColors.cream,
                                size: 24,
                              ),
                            ),
                            const SizedBox(width: 14),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'Start Consultation',
                                    style: CedalionTypography.bodySans(
                                      fontSize: 16.5,
                                      color: CedalionColors.textOnLight,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    'Connect with a doctor now',
                                    style: CedalionTypography.bodySans(
                                      fontSize: 12.5,
                                      color: CedalionColors.textOnLightMuted,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            Container(
                              width: 38,
                              height: 38,
                              decoration: const BoxDecoration(
                                color: CedalionColors.primary,
                                shape: BoxShape.circle,
                              ),
                              child: const Icon(
                                Icons.arrow_forward_rounded,
                                color: CedalionColors.cream,
                                size: 20,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),

                  const SizedBox(height: 14),

                  // 6 Quick-Access Tiles (3x2 grid)
                  CedalionStaggerEntrance(
                    index: 4,
                    reducedMotion: reduce,
                    child: GridView.count(
                      crossAxisCount: 3,
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      mainAxisSpacing: 10,
                      crossAxisSpacing: 10,
                      childAspectRatio: 1.06,
                      children: [
                        _QuickAccessTile(
                          label: 'Find Doctor',
                          icon: Icons.medical_services_outlined,
                          onTap: () => context.go('/consult'),
                          reducedMotion: reduce,
                        ),
                        _QuickAccessTile(
                          label: 'Appointments',
                          icon: Icons.calendar_month_outlined,
                          onTap: () => context.go('/consult?tab=appointments'),
                          reducedMotion: reduce,
                        ),
                        _QuickAccessTile(
                          label: 'Pain Map',
                          icon: Icons.accessibility_rounded,
                          iconColor: CedalionColors.terracotta,
                          onTap: () => context.push('/pain-map'),
                          reducedMotion: reduce,
                        ),
                        _QuickAccessTile(
                          label: 'Health Records',
                          icon: Icons.folder_open_rounded,
                          onTap: () => context.push('/medical-records'),
                          reducedMotion: reduce,
                        ),
                        _QuickAccessTile(
                          label: 'Family Tree',
                          icon: Icons.account_tree_outlined,
                          onTap: () => context.go('/health-hub'),
                          reducedMotion: reduce,
                        ),
                        _QuickAccessTile(
                          label: 'SOS',
                          icon: Icons.emergency_share_rounded,
                          backgroundColor: CedalionColors.sosCardBg,
                          iconColor: CedalionColors.emergencyRed,
                          labelColor: CedalionColors.textOnLight,
                          isBold: true,
                          onTap: () => context.push('/emergency'),
                          reducedMotion: reduce,
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(height: 14),

                  // Upcoming Consultation Card
                  if (upcoming != null)
                    CedalionStaggerEntrance(
                      index: 5,
                      reducedMotion: reduce,
                      child: CedalionTapScale(
                        semanticLabel:
                            'Upcoming Consultation with ${upcoming.doctor.name}, ${upcoming.dateLabel} at ${upcoming.timeLabel}',
                        onTap: () => context.go('/consult?tab=appointments'),
                        reducedMotion: reduce,
                        child: CedalionCreamCard(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 12,
                          ),
                          borderRadius: 20,
                          child: Row(
                            children: [
                              upcoming.doctor.id == 'doc-arjun'
                                  ? ClipOval(
                                      child: Image.asset(
                                        'assets/avatars/doctor_arjun.jpg',
                                        width: 46,
                                        height: 46,
                                        fit: BoxFit.cover,
                                      ),
                                    )
                                  : CedalionPortraitAvatar(
                                      initials: upcoming.doctor.initials,
                                      size: 46,
                                      isDoctor: true,
                                      backgroundColor: const Color(0xFF28443A),
                                    ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      'Upcoming Consultation',
                                      style: CedalionTypography.bodySans(
                                        fontSize: 11,
                                        color: CedalionColors.textOnLightMuted,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                    const SizedBox(height: 1),
                                    Text(
                                      upcoming.doctor.name,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 15,
                                        color: CedalionColors.textOnLight,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    Text(
                                      upcoming.doctor.specialty,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 12,
                                        color: CedalionColors.textOnLightMuted,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                  vertical: 6,
                                ),
                                decoration: BoxDecoration(
                                  color: CedalionColors.warmBeigePill,
                                  borderRadius: BorderRadius.circular(12),
                                ),
                                child: Column(
                                  children: [
                                    Text(
                                      upcoming.dateLabel,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 11,
                                        color: CedalionColors.textOnLight,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    Text(
                                      upcoming.timeLabel,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 11,
                                        color: CedalionColors.textOnLight,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              const SizedBox(width: 8),
                              Container(
                                width: 28,
                                height: 28,
                                decoration: BoxDecoration(
                                  color: CedalionColors.warmBeigePill,
                                  shape: BoxShape.circle,
                                ),
                                child: const Icon(
                                  Icons.arrow_forward_rounded,
                                  size: 16,
                                  color: CedalionColors.primary,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),

                  const SizedBox(height: 12),
                  const Center(
                    child: CedalionStatusPill(
                      label: 'Demonstration Data • Local Frontend Preview',
                      icon: Icons.info_outline_rounded,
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

class _QuickAccessTile extends StatelessWidget {
  const _QuickAccessTile({
    required this.label,
    required this.icon,
    required this.onTap,
    required this.reducedMotion,
    this.backgroundColor,
    this.iconColor,
    this.labelColor,
    this.isBold = false,
  });

  final String label;
  final IconData icon;
  final VoidCallback onTap;
  final bool reducedMotion;
  final Color? backgroundColor;
  final Color? iconColor;
  final Color? labelColor;
  final bool isBold;

  @override
  Widget build(BuildContext context) {
    return CedalionTapScale(
      semanticLabel: label,
      onTap: onTap,
      reducedMotion: reducedMotion,
      child: Container(
        constraints: const BoxConstraints(minHeight: 48, minWidth: 48),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 12),
        decoration: BoxDecoration(
          color: backgroundColor ?? CedalionColors.cardSurface,
          borderRadius: BorderRadius.circular(18),
          boxShadow: [
            BoxShadow(
              color: Colors.black.withValues(alpha: 0.22),
              blurRadius: 12,
              offset: const Offset(0, 4),
            ),
          ],
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(
              icon,
              size: 28,
              color: iconColor ?? CedalionColors.primary,
            ),
            const SizedBox(height: 8),
            Text(
              label,
              textAlign: TextAlign.center,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: CedalionTypography.bodySans(
                fontSize: 12,
                color: labelColor ?? CedalionColors.textOnLight,
                fontWeight: isBold ? FontWeight.w800 : FontWeight.w700,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
