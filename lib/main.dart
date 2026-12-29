import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'core/config/app_env.dart';
import 'core/services/cedalion_fcm_service.dart';
import 'core/services/cedalion_notifications.dart';
import 'core/routing/app_router.dart';
import 'core/theme/cedalion_colors.dart';
import 'core/theme/cedalion_theme.dart';
import 'core/theme/cedalion_typography.dart';
import 'shared/models/backend_models.dart';
import 'shared/providers/app_providers.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(
    const SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      statusBarIconBrightness: Brightness.light,
      systemNavigationBarColor: Color(0xFF0D1713),
      systemNavigationBarIconBrightness: Brightness.light,
    ),
  );

  final env = await AppEnv.load();
  await CedalionNotificationService.initialize();
  await CedalionFcmService.initialize();
  if (env.isSupabaseConfigured) {
    await Supabase.initialize(
      url: env.supabaseUrl,
      anonKey: env.supabasePublishableKey,
    );
  }

  runApp(
    ProviderScope(
      child: env.isSupabaseConfigured
          ? const CedalionApp()
          : const _MissingSupabaseConfigApp(),
    ),
  );
}

class CedalionApp extends ConsumerWidget {
  const CedalionApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final a11y = ref.watch(accessibilityProvider);
    final router = ref.watch(appRouterProvider);
    // Direct doctor-to-patient incoming call -> join the EXACT existing WebRTC
    // call_sessions record on /live-consultation (NEVER /ai-assistant).
    CedalionNotificationService.onAnswerDoctorCall = (callId) async {
      try {
        final client = Supabase.instance.client;
        final row = await client
            .from('call_sessions')
            .select()
            .eq('id', callId)
            .maybeSingle();
        if (row == null) return;
        final session = CallSessionModel.fromMap(
          Map<String, dynamic>.from(row),
        );
        try {
          await ref.read(clinicalRepoProvider).updateCallSessionStatus(
                callSessionId: session.id,
                status: 'accepted',
              );
        } catch (_) {}
        ref.read(incomingCallProvider.notifier).dismiss();
        router.push('/live-consultation', extra: session);
      } catch (e) {
        debugPrint('[CedalionCall] Failed to join doctor call $callId: $e');
      }
    };

    CedalionNotificationService.onDeclineDoctorCall = (callId) async {
      try {
        final uid = Supabase.instance.client.auth.currentUser?.id;
        await ref.read(clinicalRepoProvider).updateCallSessionStatus(
              callSessionId: callId,
              status: 'declined',
              endedBy: uid,
            );
        ref.read(incomingCallProvider.notifier).dismiss();
      } catch (e) {
        debugPrint('[CedalionCall] Failed to decline doctor call $callId: $e');
      }
    };

    // Separate AI check-in call callback (only triggered for type='ai_incoming_call').
    CedalionNotificationService.onAnswerAiCall = (callId) {
      router.push('/ai-assistant?session=${Uri.encodeComponent(callId)}');
    };

    return MaterialApp.router(
      title: 'Cedalion — Healthcare Without Barriers',
      debugShowCheckedModeBanner: false,
      theme: CedalionTheme.build(
        highContrast: a11y.highContrast,
        fontScale: a11y.fontScale,
        warmTheme: a11y.warmTheme,
      ),
      routerConfig: router,
      builder: (context, child) {
        if (child == null) return const SizedBox.shrink();
        return _RouteAwareDesktopShell(router: router, child: child);
      },
    );
  }
}

class _RouteAwareDesktopShell extends StatefulWidget {
  const _RouteAwareDesktopShell({required this.router, required this.child});

  final dynamic router;
  final Widget child;

  @override
  State<_RouteAwareDesktopShell> createState() =>
      _RouteAwareDesktopShellState();
}

class _RouteAwareDesktopShellState extends State<_RouteAwareDesktopShell> {
  String _path = '';

  @override
  void initState() {
    super.initState();
    _path = _readPath();
    widget.router.routerDelegate.addListener(_onRouteChange);
  }

  @override
  void dispose() {
    widget.router.routerDelegate.removeListener(_onRouteChange);
    super.dispose();
  }

  String _readPath() {
    try {
      return widget.router.routerDelegate.currentConfiguration.uri.path
          as String;
    } catch (_) {
      return '';
    }
  }

  void _onRouteChange() {
    final next = _readPath();
    if (next == _path) return;
    if (SchedulerBinding.instance.schedulerPhase ==
        SchedulerPhase.persistentCallbacks) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && next != _path) {
          setState(() => _path = next);
        }
      });
    } else if (mounted) {
      setState(() => _path = next);
    }
  }

  @override
  Widget build(BuildContext context) {
    return _CedalionResponsiveDesktopShell(
      isWideConsultation: _path == '/live-consultation',
      child: widget.child,
    );
  }
}

class _CedalionResponsiveDesktopShell extends StatelessWidget {
  const _CedalionResponsiveDesktopShell({
    required this.child,
    this.isWideConsultation = false,
  });

  final Widget child;
  final bool isWideConsultation;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final isWideViewport = constraints.maxWidth > 520;
        if (!isWideViewport) {
          return child;
        }

        final targetMaxWidth = (isWideConsultation && constraints.maxWidth >= 820)
            ? 1060.0
            : 460.0;
        final frameWidth = constraints.maxWidth.clamp(0.0, targetMaxWidth);
        final useVerticalPadding = constraints.maxHeight > 780;
        final frameHeight = useVerticalPadding
            ? (constraints.maxHeight - 28).clamp(640.0, 920.0)
            : constraints.maxHeight;
        final mq = MediaQuery.of(context);

        return DecoratedBox(
          decoration: const BoxDecoration(
            gradient: RadialGradient(
              center: Alignment(0, -0.35),
              radius: 1.15,
              colors: [
                Color(0xFF13261F),
                Color(0xFF0A130F),
                Color(0xFF060B09),
              ],
            ),
          ),
          child: Center(
            child: Container(
              width: frameWidth,
              height: frameHeight,
              decoration: BoxDecoration(
                color: CedalionColors.darkBackground,
                borderRadius: BorderRadius.circular(useVerticalPadding ? 28 : 0),
                border: useVerticalPadding
                    ? Border.all(
                        color: const Color(0xFF284338),
                        width: 1.2,
                      )
                    : null,
                boxShadow: [
                  BoxShadow(
                    color: Colors.black.withValues(alpha: 0.65),
                    blurRadius: 48,
                    offset: const Offset(0, 20),
                  ),
                ],
              ),
              clipBehavior: Clip.antiAlias,
              child: MediaQuery(
                data: mq.copyWith(
                  size: Size(frameWidth, frameHeight),
                  padding: EdgeInsets.zero,
                  viewPadding: EdgeInsets.zero,
                ),
                child: child,
              ),
            ),
          ),
        );
      },
    );
  }
}

class _MissingSupabaseConfigApp extends StatefulWidget {
  const _MissingSupabaseConfigApp();

  @override
  State<_MissingSupabaseConfigApp> createState() =>
      _MissingSupabaseConfigAppState();
}

class _MissingSupabaseConfigAppState extends State<_MissingSupabaseConfigApp> {
  final _urlCtrl = TextEditingController();
  final _keyCtrl = TextEditingController();
  bool _ready = false;
  String? _error;

  @override
  void dispose() {
    _urlCtrl.dispose();
    _keyCtrl.dispose();
    super.dispose();
  }

  Future<void> _connect() async {
    try {
      AppEnv.configureRuntime(
        supabaseUrl: _urlCtrl.text.trim(),
        supabasePublishableKey: _keyCtrl.text.trim(),
      );
      await Supabase.initialize(
        url: _urlCtrl.text.trim(),
        anonKey: _keyCtrl.text.trim(),
      );
      if (mounted) setState(() => _ready = true);
    } catch (e) {
      if (mounted) setState(() => _error = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_ready) return const CedalionApp();

    return MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: CedalionTheme.build(),
      home: Scaffold(
        backgroundColor: CedalionColors.darkBackground,
        body: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: Container(
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                color: CedalionColors.darkSurface,
                borderRadius: BorderRadius.circular(22),
                border: Border.all(color: CedalionColors.goldBorderSubtle),
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Connect Supabase Backend',
                    style: CedalionTypography.serifTitle(
                      fontSize: 22,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Launch with --dart-define-from-file=.env or enter your Supabase URL and publishable key below.',
                    style: TextStyle(color: CedalionColors.textOnDarkMuted),
                  ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: _urlCtrl,
                    decoration: const InputDecoration(labelText: 'SUPABASE_URL'),
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: _keyCtrl,
                    decoration: const InputDecoration(
                      labelText: 'SUPABASE_PUBLISHABLE_KEY',
                    ),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      _error!,
                      style: const TextStyle(color: CedalionColors.emergencyRed),
                    ),
                  ],
                  const SizedBox(height: 14),
                  SizedBox(
                    width: double.infinity,
                    child: ElevatedButton(
                      onPressed: _connect,
                      child: const Text('Initialize Supabase'),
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
}
