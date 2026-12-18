import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'core/routing/app_router.dart';
import 'core/theme/cedalion_theme.dart';
import 'shared/providers/app_providers.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  SystemChrome.setSystemUIOverlayStyle(
    const SystemUiOverlayStyle(
      statusBarColor: Colors.transparent,
      statusBarIconBrightness: Brightness.light,
      systemNavigationBarColor: Color(0xFF0D1713),
      systemNavigationBarIconBrightness: Brightness.light,
    ),
  );
  runApp(const ProviderScope(child: CedalionApp()));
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
