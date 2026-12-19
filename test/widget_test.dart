import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:cedalion/core/config/app_env.dart';
import 'package:cedalion/core/services/ai_backend_interfaces.dart';
import 'package:cedalion/core/theme/cedalion_theme.dart';
import 'package:cedalion/features/authentication/auth_provider.dart';
import 'package:cedalion/features/authentication/auth_screen.dart';
import 'package:cedalion/features/consultation/live_consultation_screen.dart';
import 'package:cedalion/features/consultation/widgets/signkit_avatar_panel.dart';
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

  test('FastApiAiGateway accepts localhost and builds Sign-Kit / consultation URLs',
      () {
    final gateway = FastApiAiGateway(
      httpBaseUrl: 'http://localhost:8000',
      wsBaseUrl: 'ws://localhost:8000/ws',
    );
    expect(gateway.isConfigured, isTrue);
    expect(
      gateway.buildAvatarEmbedUrl(
        consultationId: 'consult-123',
        speedMultiplier: 1.25,
      ),
      'http://localhost:8000/api/v1/ai/signkit/avatar-embed?consultation_id=consult-123&speed=1.25&avatar=ybot',
    );
    expect(
      gateway.buildConsultationWsUrl(
        consultationId: 'consult-123',
        role: 'doctor',
        authJwt: 'jwt-tok',
      ),
      'ws://localhost:8000/api/v1/ai/ws/consultation/consult-123?role=doctor&token=jwt-tok',
    );
  });

  testWidgets('LiveConsultationScreen fallback renders cleanly on mobile viewport',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          theme: CedalionTheme.build(),
          home: const LiveConsultationScreen(),
        ),
      ),
    );
    await tester.pump();
    expect(find.text('No Active Call Session'), findsOneWidget);
  });

  testWidgets('SignKitAvatarPanel displays English Fingerspelling label honestly on mobile',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);

    var speedTapped = false;
    await tester.pumpWidget(
      MaterialApp(
        theme: CedalionTheme.build(),
        home: Scaffold(
          body: SizedBox(
            height: 150,
            child: SignKitAvatarPanel(
              embedUrl: 'http://127.0.0.1:8000/api/v1/ai/signkit/avatar-embed?consultation_id=c1',
              latestCommand: const SigningAvatarCommand(
                sourceText: 'Take fever medicine',
                glossTokens: ['MEDICINE', 'FEVER'],
                dialect: 'ISL',
                speedMultiplier: 1.0,
                hasFingerspelling: true,
              ),
              speedMultiplier: 1.0,
              dialectLabel: 'ISL',
              onCycleSpeed: () => speedTapped = true,
            ),
          ),
        ),
      ),
    );
    await tester.pump();
    expect(find.text('3D Avatar (English Fingerspelling)'), findsOneWidget);
    expect(find.text('Take fever medicine'), findsOneWidget);
    await tester.tap(find.text('1.0x'));
    expect(speedTapped, isTrue);
  });
}
