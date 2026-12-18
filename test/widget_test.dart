import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:cedalion/main.dart';

void main() {
  testWidgets('Cedalion navigates across all primary tabs and subpages without overflow',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1170, 2532);
    tester.view.devicePixelRatio = 3.0;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(const ProviderScope(child: CedalionApp()));
    expect(find.text('Cedalion'), findsOneWidget);
    expect(find.text('Healthcare Without Barriers'), findsOneWidget);

    // Advance past splash screen timer
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();

    // Home assertions
    expect(find.text('Start Consultation'), findsOneWidget);
    expect(find.text('Find Doctor'), findsOneWidget);
    expect(find.text('SOS'), findsOneWidget);

    // Navigate to Consult
    await tester.tap(find.text('Consult'));
    await tester.pumpAndSettle();
    expect(find.text('Dr. Arjun Mehta'), findsOneWidget);

    // Navigate to Care Board
    await tester.tap(find.text('Care Board'));
    await tester.pumpAndSettle();
    expect(find.text('Your post-consultation care, in action.'), findsOneWidget);
    expect(find.text('Medication'), findsOneWidget);

    // Navigate to Health Hub
    await tester.tap(find.text('Health Hub'));
    await tester.pumpAndSettle();
    expect(find.text('Your complete health profile.'), findsOneWidget);
    expect(find.text('Family Health Tree'), findsOneWidget);

    // Return to Home and open Pain Map (has continuous pulse animation, so use pump)
    await tester.tap(find.text('Home'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Pain Map'));
    await tester.tap(find.text('Pain Map'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.text('Interactive Pain Map'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();

    // Open Start Consultation -> Live Consultation
    await tester.ensureVisible(find.text('Start Consultation'));
    await tester.tap(find.text('Start Consultation'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.text('Consultation'), findsOneWidget);
    expect(find.text('Live Transcript'), findsOneWidget);
  });
}
