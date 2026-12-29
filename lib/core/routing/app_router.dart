import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/widgets/cedalion_bottom_nav.dart';
import '../../features/authentication/auth_provider.dart';
import '../../features/authentication/auth_screen.dart';
import '../../features/care_board/care_board_screen.dart';
import '../../features/ai_assistant/ai_assistant_screen.dart';
import '../../features/consultation/consult_screen.dart';
import '../../features/consultation/incoming_call_overlay.dart';
import '../../features/consultation/live_consultation_screen.dart';
import '../../features/doctor_portal/doctor_appointments_screen.dart';
import '../../features/doctor_portal/doctor_dashboard_screen.dart';
import '../../features/doctor_portal/doctor_patients_screen.dart';
import '../../features/doctor_portal/doctor_schedule_screen.dart';
import '../../features/doctor_portal/doctor_verification_screen.dart';
import '../../features/emergency/emergency_sos_screen.dart';
import '../../features/health_hub/health_hub_screen.dart';
import '../../features/home/home_screen.dart';
import '../../features/medical_records/medical_records_screen.dart';
import '../../features/notifications/notifications_screen.dart';
import '../../features/onboarding/splash_screen.dart';
import '../../features/pain_mapping/pain_map_screen.dart';
import '../../features/profile/profile_screen.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/providers/app_providers.dart';

final _rootNavigatorKey = GlobalKey<NavigatorState>(debugLabel: 'root');

final appRouterProvider = Provider<GoRouter>((ref) {
  final reducedMotion = ref.watch(
    accessibilityProvider.select((s) => s.reducedMotion),
  );
  final auth = ref.watch(authControllerProvider);

  return GoRouter(
    navigatorKey: _rootNavigatorKey,
    initialLocation: '/',
    redirect: (context, state) {
      final loc = state.matchedLocation;
      if (loc == '/') return null;

      if (auth.status == AuthGateStatus.loading) return null;

      if (auth.status == AuthGateStatus.unauthenticated ||
          auth.status == AuthGateStatus.emailVerificationRequired) {
        return loc == '/auth' ? null : '/auth';
      }

      // Authenticated role-based routing
      if (auth.role == UserRole.doctor) {
        if (!auth.canAccessDoctorPortal) {
          return loc == '/doctor/verify' ? null : '/doctor/verify';
        }
        if (loc == '/auth' || loc == '/doctor/verify' || loc == '/home') {
          return '/doctor/dashboard';
        }
      } else {
        if (loc == '/auth' || loc.startsWith('/doctor')) {
          return '/home';
        }
      }
      return null;
    },
    routes: [
      GoRoute(
        path: '/',
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const SplashScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/auth',
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const AuthScreen(),
          reducedMotion: reducedMotion,
        ),
      ),
      GoRoute(
        path: '/doctor/verify',
        pageBuilder: (context, state) => buildCedalionTransitionPage(
          key: state.pageKey,
          child: const DoctorVerificationScreen(),
          reducedMotion: reducedMotion,
        ),
      ),

      // ----------------------------------------------------------------------
      // Patient Portal (4 persistent tabs)
      // ----------------------------------------------------------------------
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) {
          return _CedalionRoleShell(
            navigationShell: navigationShell,
            destinations: CedalionBottomNavBar.patientDestinations,
          );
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

      // ----------------------------------------------------------------------
      // Doctor Portal (4 persistent tabs)
      // ----------------------------------------------------------------------
      StatefulShellRoute.indexedStack(
        builder: (context, state, navigationShell) {
          return _CedalionRoleShell(
            navigationShell: navigationShell,
            destinations: CedalionBottomNavBar.doctorDestinations,
          );
        },
        branches: [
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/doctor/dashboard',
                builder: (context, state) => const DoctorDashboardScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/doctor/appointments',
                builder: (context, state) => const DoctorAppointmentsScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/doctor/patients',
                builder: (context, state) => const DoctorPatientsScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: '/doctor/schedule',
                builder: (context, state) => const DoctorScheduleScreen(),
              ),
            ],
          ),
        ],
      ),

      // ----------------------------------------------------------------------
      // Shared Sub-Routes
      // ----------------------------------------------------------------------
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
        path: '/waiting-room',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) {
          final apt = state.extra as AppointmentRecord;
          return buildCedalionTransitionPage(
            key: state.pageKey,
            child: ConsultationWaitingRoomScreen(appointment: apt),
            reducedMotion: reducedMotion,
          );
        },
      ),
      GoRoute(
        path: '/ai-assistant',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) {
          final sid = state.uri.queryParameters['session'];
          return buildCedalionTransitionPage(
            key: state.pageKey,
            child: AiAssistantScreen(sessionId: sid),
            reducedMotion: reducedMotion,
          );
        },
      ),
      GoRoute(
        path: '/live-consultation',
        parentNavigatorKey: _rootNavigatorKey,
        pageBuilder: (context, state) {
          final session = state.extra as CallSessionModel?;
          return buildCedalionTransitionPage(
            key: state.pageKey,
            child: LiveConsultationScreen(callSession: session),
            reducedMotion: reducedMotion,
          );
        },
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

class _CedalionRoleShell extends ConsumerWidget {
  const _CedalionRoleShell({
    required this.navigationShell,
    required this.destinations,
  });

  final StatefulNavigationShell navigationShell;
  final List<CedalionNavDestination> destinations;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final a11y = ref.watch(accessibilityProvider);

    return Scaffold(
      body: Stack(
        children: [
          navigationShell,
          const IncomingCallBanner(),
        ],
      ),
      bottomNavigationBar: CedalionBottomNavBar(
        currentIndex: navigationShell.currentIndex,
        destinations: destinations,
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
