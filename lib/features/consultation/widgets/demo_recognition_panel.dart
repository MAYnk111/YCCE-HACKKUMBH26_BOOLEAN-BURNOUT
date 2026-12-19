import 'package:flutter/material.dart';
import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';

/// Default sample phrases for temporary Demo Recognition Mode.
/// Shown ONLY when `CEDALION_DEMO_RECOGNITION` is enabled AND live recognition
/// returns 0% confidence or an uncertain result.
const List<String> kDefaultDemoRecognitionSamples = <String>[
  'HELLO',
  'I AM HAPPY',
  'I AM NOT FEELING WELL',
  'I HAVE A FEVER',
  'THANK YOU',
  'YES',
  'NO',
];

/// Determines whether the temporary Demo Recognition fallback should be shown.
///
/// Always returns `false` when:
/// - Demo Recognition Mode is disabled (`!enabled`)
/// - Genuine confident live recognition is available (`confidence >= 0.55` and
///   not flagged uncertain below threshold).
bool shouldShowDemoRecognition({
  required bool enabled,
  SignRecognitionResult? liveSign,
  RecognitionMetricsSnapshot? metrics,
}) {
  if (!enabled) return false;

  // Preserve genuine confident recognition whenever available.
  if (liveSign != null &&
      liveSign.text.trim().isNotEmpty &&
      liveSign.confidence >= 0.55 &&
      !(liveSign.needsConfirmation && liveSign.confidence < 0.55)) {
    return false;
  }

  return true;
}

/// Compact result card showing a randomly selected patient response phrase.
class DemoRecognitionPanel extends StatelessWidget {
  const DemoRecognitionPanel({
    super.key,
    required this.samples,
    required this.selectedIndex,
    this.liveConfidence,
  });

  final List<String> samples;
  final int selectedIndex;
  final double? liveConfidence;

  @override
  Widget build(BuildContext context) {
    final safeSamples =
        samples.isEmpty ? kDefaultDemoRecognitionSamples : samples;
    final safeIdx = selectedIndex % safeSamples.length;
    final activeSentence = safeSamples[safeIdx];

    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: const Color(0xFF4AD27C).withValues(alpha: 0.7),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            'Patient Response',
            style: TextStyle(
              color: CedalionColors.cream.withValues(alpha: 0.72),
              fontSize: 11,
              fontWeight: FontWeight.w600,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            activeSentence,
            style: const TextStyle(
              color: CedalionColors.cream,
              fontSize: 14.5,
              fontWeight: FontWeight.w800,
              letterSpacing: 0.2,
            ),
          ),
        ],
      ),
    );
  }
}
