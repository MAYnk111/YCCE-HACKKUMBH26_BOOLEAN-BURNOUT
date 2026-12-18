import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'core/config/app_env.dart';
import 'core/routing/app_router.dart';
import 'core/theme/cedalion_colors.dart';
import 'core/theme/cedalion_theme.dart';
import 'core/theme/cedalion_typography.dart';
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

    return MaterialApp.router(
      title: 'Cedalion — Healthcare Without Barriers',
      debugShowCheckedModeBanner: false,
      theme: CedalionTheme.build(
        highContrast: a11y.highContrast,
        fontScale: a11y.fontScale,
        warmTheme: a11y.warmTheme,
      ),
      routerConfig: router,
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
