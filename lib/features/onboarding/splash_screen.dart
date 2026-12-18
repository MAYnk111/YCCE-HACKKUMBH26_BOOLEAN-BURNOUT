import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_animate/flutter_animate.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class SplashScreen extends ConsumerStatefulWidget {
  const SplashScreen({super.key});

  @override
  ConsumerState<SplashScreen> createState() => _SplashScreenState();
}

class _SplashScreenState extends ConsumerState<SplashScreen> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer(const Duration(milliseconds: 1400), _navigateNext);
  }

  void _navigateNext() {
    if (!mounted) return;
    final auth = ref.read(authControllerProvider);
    if (auth.status == AuthGateStatus.authenticated) {
      if (auth.role == UserRole.doctor) {
        context.go(
          auth.canAccessDoctorPortal ? '/doctor/dashboard' : '/doctor/verify',
        );
      } else {
        context.go('/home');
      }
    } else {
      context.go('/auth');
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final reduce = shouldReduceMotion(
      context,
      appReducedMotion: ref.watch(accessibilityProvider).reducedMotion,
    );

    Widget logo = Container(
      width: 108,
      height: 108,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: CedalionColors.primaryDeep,
        border: Border.all(
          color: CedalionColors.goldAccent.withValues(alpha: 0.45),
          width: 1.5,
        ),
        boxShadow: [
          BoxShadow(
            color: CedalionColors.botanicalGreen.withValues(alpha: 0.25),
            blurRadius: 34,
            spreadRadius: 4,
          ),
        ],
      ),
      child: const Center(child: CedalionLogoMark(size: 58)),
    );

    if (!reduce) {
      logo = logo
          .animate()
          .scale(
            begin: const Offset(0.75, 0.75),
            end: const Offset(1, 1),
            duration: 650.ms,
            curve: Curves.easeOutBack,
          )
          .fadeIn(duration: 500.ms);
    }

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: Stack(
        fit: StackFit.expand,
        children: [
          DecoratedBox(
            decoration: BoxDecoration(
              gradient: RadialGradient(
                center: const Alignment(0, -0.15),
                radius: 1.05,
                colors: [
                  CedalionColors.primary.withValues(alpha: 0.55),
                  CedalionColors.darkBackground,
                ],
              ),
            ),
          ),
          SafeArea(
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                const Spacer(flex: 3),
                logo,
                const SizedBox(height: 24),
                Text(
                  'Cedalion',
                  style: CedalionTypography.serifTitle(
                    fontSize: 40,
                    color: CedalionColors.cream,
                  ),
                )
                    .animate(target: reduce ? 0 : 1)
                    .fadeIn(delay: 200.ms, duration: 450.ms),
                const SizedBox(height: 8),
                Text(
                  'Healthcare Without Barriers',
                  style: CedalionTypography.bodySans(
                    fontSize: 15,
                    color: CedalionColors.goldAccent,
                    fontWeight: FontWeight.w500,
                  ),
                )
                    .animate(target: reduce ? 0 : 1)
                    .fadeIn(delay: 320.ms, duration: 450.ms),
                const Spacer(flex: 2),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 40),
                  child: Column(
                    children: [
                      CedalionStatusPill(
                        label: 'Supabase & WebRTC Tele-Health',
                        icon: Icons.verified_user_outlined,
                        backgroundColor:
                            CedalionColors.primary.withValues(alpha: 0.65),
                      ),
                      const SizedBox(height: 18),
                      TextButton(
                        onPressed: () {
                          _timer?.cancel();
                          _navigateNext();
                        },
                        child: const Text(
                          'Continue →',
                          style: TextStyle(color: CedalionColors.cream),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 28),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
