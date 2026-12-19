import 'package:flutter/material.dart';
import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';

/// Collapsible, responsive Doctor-side telemetry card for live sign recognition.
///
/// Displays only measured runtime values from [metrics] (showing `N/A` when a
/// metric has not been observed yet) and explicitly labels OpenHands SL-GCN as
/// isolated-sign only while Continuous CTC remains disabled/untrained.
class RecognitionMetricsDashboard extends StatelessWidget {
  const RecognitionMetricsDashboard({
    super.key,
    required this.metrics,
    required this.wsConnected,
    required this.expanded,
    required this.onToggleExpanded,
  });

  final RecognitionMetricsSnapshot? metrics;
  final bool wsConnected;
  final bool expanded;
  final VoidCallback onToggleExpanded;

  String _stageLabel(RecognitionMetricsSnapshot? m) {
    if (!wsConnected && m == null) return 'WS Disconnected';
    if (m == null) return 'Awaiting Patient Frames';
    switch (m.stage) {
      case 'no_hands_detected':
        return 'No Hands Detected';
      case 'collecting_window':
        return 'Collecting Window (${m.bufferDepth ?? 0}/${m.windowSize ?? 16})';
      case 'uncertain_low_confidence':
        return 'Uncertain / Low Confidence';
      case 'isolated_candidate':
        return 'Isolated Candidate Ready';
      case 'error':
        return 'Pipeline Error';
      default:
        return 'Idle';
    }
  }

  Color _stageColor(RecognitionMetricsSnapshot? m) {
    if (m == null) return CedalionColors.textOnDarkMuted;
    switch (m.stage) {
      case 'isolated_candidate':
        return const Color(0xFF4AD27C);
      case 'no_hands_detected':
      case 'uncertain_low_confidence':
        return CedalionColors.goldAccent;
      case 'error':
        return CedalionColors.emergencyRed;
      default:
        return CedalionColors.cream;
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = metrics;
    final stageText = _stageLabel(m);
    final stageColor = _stageColor(m);
    final handsText = m?.handsDetected != null ? '${m!.handsDetected}' : 'N/A';
    final fpsText = m?.processedFps != null
        ? m!.processedFps!.toStringAsFixed(1)
        : 'N/A';
    final latText = m?.inferenceLatencyMs != null
        ? '${m!.inferenceLatencyMs!.toStringAsFixed(1)} ms'
        : 'N/A';
    final extLatText = m?.extractionLatencyMs != null
        ? '${m!.extractionLatencyMs!.toStringAsFixed(1)} ms'
        : 'N/A';
    final captureFpsText = m?.captureFps != null
        ? m!.captureFps!.toStringAsFixed(1)
        : 'N/A';
    final confText = m?.confidence != null && (m!.framesReceived ?? 0) > 0
        ? '${(m.confidence! * 100).round()}%'
        : 'N/A';
    final lhCount = m?.leftHandLandmarks;
    final rhCount = m?.rightHandLandmarks;
    final poseCount = m?.poseLandmarks;
    final lhText = lhCount != null ? '$lhCount/21' : ((m?.handsDetected ?? 0) > 0 ? 'Present' : '0/21');
    final rhText = rhCount != null ? '$rhCount/21' : ((m?.handsDetected ?? 0) > 0 ? 'Present' : '0/21');
    final poseText = poseCount != null
        ? '$poseCount/33${m?.poseUpperBodyOk == true ? " (Upper OK)" : ""}'
        : (m?.poseDetected == true ? 'Detected' : 'Not Detected');
    final landmarksText = m == null
        ? 'N/A'
        : 'Pose:$poseText · L:$lhText · R:$rhText'
            '${m.landmarkCompletenessPct != null ? " (${m.landmarkCompletenessPct!.toStringAsFixed(0)}%)" : ""}';
    final dimsText = (m?.frameWidth != null && (m?.frameWidth ?? 0) > 0)
        ? '${m!.frameWidth}x${m.frameHeight ?? 0}@${m.orientationDeg ?? 0}°'
        : 'N/A';
    final sourceText = m?.detectionSource ?? 'N/A';
    final failureText = m?.failureReason ?? 'None';
    final modelText = (m?.modelName != null && m!.modelName!.isNotEmpty)
        ? '${m.modelName} (Isolated Only)'
        : 'OpenHands SL-GCN (Isolated Baseline)';
    final stableCountText = m?.stablePredictionsCount != null
        ? '${m!.stablePredictionsCount}'
        : 'N/A';
    final droppedText =
        m?.droppedFrames != null ? '${m!.droppedFrames}' : 'N/A';
    final windowText = m?.bufferDepth != null
        ? '${m?.bufferDepth}/${m?.windowSize ?? 16} (${m?.stabilityProgress ?? "0/2"})'
        : 'N/A';
    final lastTsText = (m?.lastInferenceUtc != null && m!.lastInferenceUtc!.isNotEmpty)
        ? _formatShortUtc(m.lastInferenceUtc!)
        : 'N/A';
    final errorText = (m?.lastError != null && m!.lastError!.isNotEmpty)
        ? m.lastError!
        : 'None';

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: CedalionColors.darkBorder),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          InkWell(
            onTap: onToggleExpanded,
            borderRadius: BorderRadius.circular(8),
            child: Row(
              children: [
                Icon(Icons.analytics_outlined, size: 16, color: stageColor),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    'Developer Diagnostics · $stageText',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: CedalionColors.cream,
                      fontSize: 11.5,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                Text(
                  'H:$handsText · FPS:$fpsText · $latText',
                  style: TextStyle(
                    color: stageColor,
                    fontSize: 10.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(width: 4),
                Icon(
                  expanded
                      ? Icons.expand_less_rounded
                      : Icons.expand_more_rounded,
                  size: 18,
                  color: CedalionColors.textOnDarkMuted,
                ),
              ],
            ),
          ),
          if (expanded) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 6,
              children: [
                _MetricChip(label: 'Capture FPS', value: captureFpsText),
                _MetricChip(label: 'Processed FPS', value: fpsText),
                _MetricChip(label: 'Infer Latency', value: latText),
                _MetricChip(label: 'Extract Latency', value: extLatText),
                _MetricChip(label: 'Hands (0/1/2)', value: handsText),
                _MetricChip(label: 'L Hand', value: lhText),
                _MetricChip(label: 'R Hand', value: rhText),
                _MetricChip(label: 'Pose', value: poseText),
                _MetricChip(label: 'Frame', value: dimsText),
                _MetricChip(label: 'Source', value: sourceText),
                _MetricChip(label: 'WS', value: wsConnected ? 'Connected' : 'Reconnecting'),
                _MetricChip(label: 'Confidence', value: confText),
                _MetricChip(label: 'Window/Stab', value: windowText),
                _MetricChip(label: 'Stable Count', value: stableCountText),
                _MetricChip(label: 'Dropped', value: droppedText),
                _MetricChip(label: 'Last Infer', value: lastTsText),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              'Landmarks: $landmarksText · Status: $failureText',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: CedalionColors.textOnDarkMuted,
                fontSize: 10.5,
              ),
            ),
            if (m != null && m.topPredictions.isNotEmpty) ...[
              const SizedBox(height: 4),
              Text(
                'Top-5: ${m.topPredictions.take(5).map((p) => "${p['gloss'] ?? '?'} (${((p['confidence'] as num?)?.toDouble() ?? 0) * 100 ~/ 1}%)").join(" · ")}',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: CedalionColors.cream,
                  fontSize: 10.5,
                ),
              ),
            ],
            Text(
              'Active Model: $modelText · Continuous CTC: Disabled (Untrained)',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: CedalionColors.goldAccent,
                fontSize: 10.5,
                fontWeight: FontWeight.w600,
              ),
            ),
            if (errorText != 'None')
              Text(
                'Error: $errorText',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: CedalionColors.emergencyRed,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
          ],
        ],
      ),
    );
  }

  String _formatShortUtc(String iso) {
    final dt = DateTime.tryParse(iso)?.toLocal();
    if (dt == null) return iso;
    final hh = dt.hour.toString().padLeft(2, '0');
    final mm = dt.minute.toString().padLeft(2, '0');
    final ss = dt.second.toString().padLeft(2, '0');
    return '$hh:$mm:$ss';
  }
}

class _MetricChip extends StatelessWidget {
  const _MetricChip({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurfaceElevated,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: CedalionColors.darkBorder),
      ),
      child: RichText(
        text: TextSpan(
          style: const TextStyle(fontSize: 10.5),
          children: [
            TextSpan(
              text: '$label: ',
              style: const TextStyle(color: CedalionColors.textOnDarkMuted),
            ),
            TextSpan(
              text: value,
              style: const TextStyle(
                color: CedalionColors.cream,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
