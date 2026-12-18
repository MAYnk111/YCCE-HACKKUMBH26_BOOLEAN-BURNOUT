import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/widgets/cedalion_bottom_nav.dart';
import '../../features/care_board/care_board_screen.dart';
import '../../features/consultation/consult_screen.dart';
import '../../features/consultation/live_consultation_screen.dart';
import '../../features/emergency/emergency_sos_screen.dart';
import '../../features/health_hub/health_hub_screen.dart';
import '../../features/home/home_screen.dart';
import '../../features/medical_records/medical_records_screen.dart';
import '../../features/notifications/notifications_screen.dart';
import '../../features/onboarding/splash_screen.dart';
import '../../features/pain_mapping/pain_map_screen.dart';
import '../../features/profile/profile_screen.dart';
import '../../shared/providers/app_providers.dart';

final _rootNavigatorKey = GlobalKey<NavigatorState>(debugLabel: 'root');

final appRouterProvider = Provider<GoRouter>((ref) {
  final reducedMotion = ref.watch(
    accessibilityProvider.select((s) => s.reducedMotion),
  );

  return GoRouter(
    navigatorKey: _rootNavigatorKey,
    initialLocation: '/',
    routes: [
      GoRoute(
        path: '/',
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const SplashScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) {
          return _CedalionNavShell(navigationShell: navigationShell);
        },
        branches: [
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/home',
                builder: (context, state) => const HomeScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/consult',
                builder: (context, state) {
                  final tab = state.uri.queryParameters['tab'];
                  return ConsultScreen(
                    initialTab: tab == 'appointments' ? 1 : 0,
                  );
                },
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/care-board',
                builder: (context, state) => const CareBoardScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/health-hub',
                builder: (context, state) => const HealthHubScreen(),
              ),
            ],
          ),
        ],
      ),
      GoRoute(
        path: '/profile',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const ProfileScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/notifications',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const NotificationsScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/live-consultation',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const LiveConsultationScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/medical-records',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const MedicalRecordsScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/pain-map',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const PainMapScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/emergency',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const EmergencySosScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
    ],
  );
});

class _CedalionNavShell extends ConsumerWidget {
  const _CedalionNavShell({required this.navigationShell});
  final StatefulNavigationShell navigationShell;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final a11y = ref.watch(accessibilityProvider);

    return Scaffold(
      body: navigationShell,
      bottomNavigationBar: CedalionBottomNavBar(
        currentIndex: navigationShell.currentIndex,
        reducedMotion: a11y.reducedMotion,
        hapticEnabled: a11y.hapticAlerts,
        onTap: (idx) {
          navigationShell.goBranch(
            idx,
            initialLocation: idx == navigationShell.currentIndex,
          );
        },
      ),
    );
  }
}
