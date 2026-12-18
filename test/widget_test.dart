import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:cedalion/core/config/app_env.dart';
import 'package:cedalion/core/theme/cedalion_theme.dart';
import 'package:cedalion/features/authentication/auth_provider.dart';
import 'package:cedalion/features/authentication/auth_screen.dart';
import 'package:cedalion/shared/models/backend_models.dart';

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    const channel = MethodChannel('plugins.flutter.io/shared_preferences');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(channel, (call) async {
      if (call.method == 'getAll') return <String, Object>{};
      return true;
    });
    await Supabase.initialize(
      url: 'https://example.supabase.co',
      anonKey: 'test-publishable-key',
    );
  });

  testWidgets(
      'Cedalion AuthScreen supports Patient and Doctor registration modes cleanly',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1170, 2532);
    tester.view.devicePixelRatio = 3.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          theme: CedalionTheme.build(),
          home: const AuthScreen(),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('Cedalion'), findsOneWidget);
    expect(find.text('Sign In'), findsWidgets);

    await tester.tap(find.text('Register'));
    await tester.pump();
    expect(find.text('Create Patient Account'), findsOneWidget);

    await tester.tap(find.text('Doctor'));
    await tester.pump();
    expect(find.text('Create Doctor Account'), findsOneWidget);
    expect(find.text('Medical Registration Number'), findsOneWidget);
  });

  test('Doctor portal gate bypasses pending verification only in hackathon demo mode',
      () {
    const pendingDoctor = AuthSessionState(
      status: AuthGateStatus.authenticated,
      role: UserRole.doctor,
      doctorVerificationStatus: DoctorVerificationStatus.pending,
    );

    AppEnv.configureRuntime(
      supabaseUrl: 'https://example.supabase.co',
      supabasePublishableKey: 'test',
      hackathonDemoMode: true,
    );
    expect(pendingDoctor.canAccessDoctorPortal, isTrue);

    AppEnv.configureRuntime(
      supabaseUrl: 'https://example.supabase.co',
      supabasePublishableKey: 'test',
      hackathonDemoMode: false,
    );
    expect(pendingDoctor.canAccessDoctorPortal, isFalse);
  });
}
