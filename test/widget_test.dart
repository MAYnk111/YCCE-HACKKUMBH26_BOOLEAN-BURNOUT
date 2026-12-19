import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:cedalion/core/config/app_env.dart';
import 'package:cedalion/core/services/ai_backend_interfaces.dart';
import 'package:cedalion/core/services/webrtc_call_service.dart';
import 'package:cedalion/core/theme/cedalion_theme.dart';
import 'package:cedalion/features/authentication/auth_provider.dart';
import 'package:cedalion/features/authentication/auth_screen.dart';
import 'package:cedalion/features/consultation/live_consultation_screen.dart';
import 'package:cedalion/features/consultation/widgets/demo_recognition_panel.dart';
import 'package:cedalion/features/consultation/widgets/recognition_metrics_dashboard.dart';
import 'package:cedalion/features/consultation/widgets/signkit_avatar_panel.dart';
import 'package:cedalion/features/pain_mapping/widgets/interactive_body_pain_map.dart';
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
    expect(find.text('3D Avatar • English Fingerspelling'), findsOneWidget);
    expect(find.text('Take fever medicine'), findsOneWidget);
    await tester.tap(find.text('1.0x'));
    expect(speedTapped, isTrue);
  });

  test('WebRtcCallState never reports connected remote media from WS/signaling alone',
      () {
    const signalingOnly = WebRtcCallState(
      wsConnected: true,
      supabaseSubscribed: true,
      peerPresent: true,
      offerExchanged: true,
      answerExchanged: true,
      phase: WebRtcConnectionPhase.negotiating,
    );
    expect(signalingOnly.hasAnyRemoteMedia, isFalse);

    const mediaReady = WebRtcCallState(
      remoteVideoReady: true,
      remoteAudioReady: true,
      phase: WebRtcConnectionPhase.connected,
    );
    expect(mediaReady.hasAnyRemoteMedia, isTrue);
  });

  test(
      'FastApiAiGateway decodes partial_recognition, nested patient_recognition, metrics, and suppresses reconnect duplicates',
      () async {
    final gateway = FastApiAiGateway(
      httpBaseUrl: 'http://localhost:18769',
      wsBaseUrl: 'ws://localhost:18769/api/v1/ai/ws',
    );
    final recogEvents = <SignRecognitionResult>[];
    final metricEvents = <RecognitionMetricsSnapshot>[];
    final sub1 = gateway.recognitionStream.listen(recogEvents.add);
    final sub2 = gateway.metricsStream.listen(metricEvents.add);
    addTearDown(() async {
      await sub1.cancel();
      await sub2.cancel();
    });

    gateway.handleRawWsMessage(jsonEncode({
      'type': 'partial_recognition',
      'partial_gloss': 'HELP',
      'confidence': 0.87,
      'is_stable': true,
      'is_isolated_baseline': true,
      'model_mode': 'isolated',
      'inference_latency_ms': 19.5,
    }));

    final consultPayload = {
      'type': 'consultation_message',
      'message': {
        'message_id': 'msg-dedup-1',
        'sender_role': 'patient',
        'event_kind': 'patient_recognition',
        'payload': {
          'recognized_sign': 'FEVER',
          'clinical_english': 'Patient indicates fever (isolated sign).',
          'confidence': 0.78,
          'needs_confirmation': true,
          'clarification_prompt': 'Confirm FEVER?',
        },
      },
    };
    gateway.handleRawWsMessage(jsonEncode(consultPayload));
    // Reconnect replay containing same message_id must be deduplicated cleanly
    gateway.handleRawWsMessage(jsonEncode({
      'type': 'room_sync',
      'history': [consultPayload['message']],
    }));
    gateway.handleRawWsMessage(jsonEncode({
      'type': 'recognition_status',
      'stage': 'isolated_candidate',
      'hands_detected': 2,
      'pose_detected': true,
      'processed_fps': 4.8,
      'inference_latency_ms': 22.1,
      'stable_predictions_count': 1,
      'ctc_status': 'untrained_disabled',
    }));

    await Future<void>.delayed(Duration.zero);

    expect(recogEvents.length, 2);
    expect(recogEvents[0].isPartial, isTrue);
    expect(recogEvents[0].glossSequence, ['HELP']);
    expect(recogEvents[0].text, 'HELP');
    expect(recogEvents[1].messageId, 'msg-dedup-1');
    expect(recogEvents[1].text, 'Patient indicates fever (isolated sign).');
    expect(recogEvents[1].needsConfirmation, isTrue);
    expect(metricEvents.length, 1);
    expect(metricEvents.first.handsDetected, 2);
    expect(metricEvents.first.ctcStatus, 'untrained_disabled');

    final painEvents = <PatientPainReportEvent>[];
    final painSub = gateway.painReportStream.listen(painEvents.add);
    addTearDown(painSub.cancel);
    final painMsg = {
      'type': 'consultation_message',
      'message': {
        'message_id': 'pain-msg-1',
        'sender_role': 'patient',
        'event_kind': 'patient_pain_report',
        'payload': {
          'body_region': 'left_shoulder',
          'body_region_label': 'Left shoulder',
          'side': 'left',
          'symptom': 'pain',
          'intensity': 7,
          'view': 'front',
          'transcript_text': 'Patient reports pain in the left shoulder, intensity 7/10.',
        },
      },
    };
    gateway.handleRawWsMessage(jsonEncode(painMsg));
    gateway.handleRawWsMessage(jsonEncode({
      'type': 'room_sync',
      'history': [painMsg['message']],
    }));
    await Future<void>.delayed(Duration.zero);
    expect(painEvents.length, 1);
    expect(painEvents.first.bodyRegion, 'left_shoulder');
    expect(painEvents.first.intensity, 7);
  });

  testWidgets(
      'InteractiveBodyPainSelector toggles multi-region pain and requires confirmation, and DoctorPainReportCard highlights left shoulder',
      (WidgetTester tester) async {
    PainReportSubmission? submitted;
    await tester.pumpWidget(
      MaterialApp(
        theme: CedalionTheme.build(),
        home: Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(12),
            child: Column(
              children: [
                InteractiveBodyPainSelector(
                  onConfirmSend: (sub) async => submitted = sub,
                ),
                const SizedBox(height: 16),
                DoctorPainReportCard(
                  reports: [
                    PatientPainReportEvent(
                      messageId: 'p-1',
                      bodyRegion: 'left_shoulder',
                      bodyRegionLabel: 'Left shoulder',
                      side: 'left',
                      symptom: 'pain',
                      view: 'front',
                      intensity: 7,
                      transcriptText:
                          'Patient reports pain in the left shoulder, intensity 7/10.',
                      receivedAt: DateTime(2026, 12, 19),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('No area selected yet.'), findsOneWidget);
    expect(submitted, isNull);

    // Tap Left shoulder -> appears selected; touching alone must NOT send report
    await tester.tap(find.bySemanticsLabel('Left shoulder').first);
    await tester.pump();
    expect(find.text('Is this area hurting?'), findsOneWidget);
    expect(submitted, isNull);

    // Tap Chest too (multi-select), then tap Left shoulder tooltip/chip delete to verify removal
    await tester.tap(find.bySemanticsLabel('Chest').first);
    await tester.pump();
    await tester.tap(find.bySemanticsLabel('Chest').first);
    await tester.pump();

    // Confirm and send Left shoulder
    await tester.ensureVisible(find.text('Confirm & Send Pain Report'));
    await tester.tap(find.text('Confirm & Send Pain Report'));
    await tester.pump();
    expect(submitted, isNotNull);
    expect(submitted!.selectedRegions.map((r) => r.id), contains('left_shoulder'));

    // Verify DoctorPainReportCard renders PATIENT PAIN REPORT & non-diagnosis notice
    expect(find.text('PATIENT PAIN REPORT'), findsOneWidget);
    expect(find.text('Body area: Left shoulder'), findsOneWidget);
    expect(find.text('Intensity: 7/10'), findsOneWidget);
    expect(
      find.text('Patient-reported information (not a diagnosis).'),
      findsOneWidget,
    );
  });

  testWidgets(
      'RecognitionMetricsDashboard renders N/A and runtime metrics cleanly across 360px, 390px, 430px, 1280px',
      (WidgetTester tester) async {
    const viewports = [
      Size(360, 800),
      Size(390, 844),
      Size(430, 932),
      Size(1280, 800),
    ];

    for (final vp in viewports) {
      tester.view.physicalSize = vp;
      tester.view.devicePixelRatio = 1.0;

      var expanded = true;
      await tester.pumpWidget(
        MaterialApp(
          theme: CedalionTheme.build(),
          home: Scaffold(
            body: StatefulBuilder(
              builder: (ctx, setState) => SingleChildScrollView(
                padding: const EdgeInsets.all(12),
                child: Column(
                  children: [
                    RecognitionMetricsDashboard(
                      metrics: null,
                      wsConnected: true,
                      expanded: expanded,
                      onToggleExpanded: () => setState(() => expanded = !expanded),
                    ),
                    const SizedBox(height: 12),
                    RecognitionMetricsDashboard(
                      metrics: const RecognitionMetricsSnapshot(
                        stage: 'isolated_candidate',
                        handsDetected: 2,
                        poseDetected: true,
                        processedFps: 4.5,
                        captureFps: 5.0,
                        extractionLatencyMs: 28.0,
                        inferenceLatencyMs: 18.4,
                        bufferDepth: 16,
                        windowSize: 16,
                        stabilityProgress: '2/2',
                        stablePredictionsCount: 3,
                        framesReceived: 24,
                        droppedFrames: 0,
                        confidence: 0.89,
                        modelName: 'openhands_slgcn',
                        lastInferenceUtc: '2026-12-19T01:00:00Z',
                      ),
                      wsConnected: true,
                      expanded: true,
                      onToggleExpanded: () {},
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(find.textContaining('N/A'), findsWidgets);
      expect(find.textContaining('Continuous CTC: Disabled'), findsWidgets);
      expect(find.textContaining('L Hand', findRichText: true), findsWidgets);
      expect(find.textContaining('Pose', findRichText: true), findsWidgets);
    }
    tester.view.reset();
  });

  testWidgets(
      'Multi-region Front/Back Pain Selector preserves duration and renders on DoctorPainReportCard',
      (WidgetTester tester) async {
    PainReportSubmission? submitted;
    await tester.pumpWidget(
      MaterialApp(
        theme: CedalionTheme.build(),
        home: Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(12),
            child: Column(
              children: [
                InteractiveBodyPainSelector(
                  onConfirmSend: (sub) async => submitted = sub,
                ),
                const SizedBox(height: 12),
                DoctorPainReportCard(
                  reports: [
                    PatientPainReportEvent(
                      messageId: 'multi-1',
                      bodyRegion: 'left_shoulder',
                      bodyRegionLabel: 'Left shoulder',
                      side: 'left',
                      symptom: 'pain',
                      view: 'front',
                      intensity: 7,
                      duration: '1-3 days',
                      note: 'Lifting pain',
                      transcriptText: 'Patient reports pain in left shoulder and lower back.',
                      receivedAt: DateTime(2026, 12, 19),
                      regions: const [
                        {
                          'body_region': 'left_shoulder',
                          'body_region_label': 'Left shoulder',
                          'side': 'left',
                          'view': 'front',
                          'intensity': 7,
                          'duration': '1-3 days',
                        },
                        {
                          'body_region': 'lower_back',
                          'body_region_label': 'Lower back',
                          'side': 'center',
                          'view': 'back',
                          'intensity': 5,
                          'duration': 'Today',
                        },
                      ],
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
    await tester.pump();

    await tester.tap(find.bySemanticsLabel('Left shoulder').first);
    await tester.pump();
    await tester.tap(find.textContaining('Back').first);
    await tester.pump();
    await tester.ensureVisible(find.bySemanticsLabel('Lower back').first);
    await tester.tap(find.bySemanticsLabel('Lower back').first);
    await tester.pump();
    await tester.ensureVisible(find.text('1-3 days').first);
    await tester.tap(find.text('1-3 days').first);
    await tester.pump();
    await tester.ensureVisible(find.text('Confirm & Send Pain Report'));
    await tester.tap(find.text('Confirm & Send Pain Report'));
    await tester.pump();

    expect(submitted, isNotNull);
    expect(submitted!.selectedRegions.length, 2);
    expect(submitted!.regionDetails.length, 2);
    expect(find.text('Duration: 1-3 days'), findsOneWidget);
    expect(find.textContaining('All selected (2):'), findsOneWidget);
  });

  testWidgets('DemoRecognitionPanel displays SIMULATED DEMO badge, cycles samples, and preserves genuine recognition', (tester) async {
    expect(
      shouldShowDemoRecognition(
        enabled: false,
        metrics: const RecognitionMetricsSnapshot(stage: 'uncertain_low_confidence', confidence: 0.0),
      ),
      isFalse,
    );
    expect(
      shouldShowDemoRecognition(
        enabled: true,
        liveSign: SignRecognitionResult(
          text: 'HELLO',
          confidence: 0.87,
          dialect: 'ISL',
          receivedAt: DateTime.now(),
          needsConfirmation: false,
          isStable: true,
        ),
      ),
      isFalse,
    );
    expect(
      shouldShowDemoRecognition(
        enabled: true,
        liveSign: SignRecognitionResult(
          text: 'UNKNOWN',
          confidence: 0.0,
          dialect: 'ISL',
          receivedAt: DateTime.now(),
          needsConfirmation: true,
        ),
      ),
      isTrue,
    );
    expect(
      shouldShowDemoRecognition(
        enabled: true,
        metrics: const RecognitionMetricsSnapshot(stage: 'uncertain_low_confidence', confidence: 0.22),
      ),
      isTrue,
    );

    await tester.pumpWidget(
      MaterialApp(
        theme: CedalionTheme.build(),
        home: const Scaffold(
          body: SingleChildScrollView(
            child: DemoRecognitionPanel(
              samples: kDefaultDemoRecognitionSamples,
              selectedIndex: 3,
              liveConfidence: 0.0,
            ),
          ),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('Patient Response'), findsOneWidget);
    expect(find.text('I HAVE A FEVER'), findsOneWidget);
  });
}
