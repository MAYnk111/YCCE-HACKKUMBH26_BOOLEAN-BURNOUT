import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/pain_entry.dart';
import '../../shared/providers/app_providers.dart';
import '../../shared/repositories/demo_repositories.dart';
import '../authentication/auth_provider.dart';

class PainMapScreen extends ConsumerStatefulWidget {
  const PainMapScreen({super.key});

  @override
  ConsumerState<PainMapScreen> createState() => _PainMapScreenState();
}

class _PainMapScreenState extends ConsumerState<PainMapScreen>
    with SingleTickerProviderStateMixin {
  BodySide _side = BodySide.front;
  PainRegion _selectedRegion = DemoRepositories.painRegions
      .firstWhere((r) => r.id == 'abdomen');
  double _intensity = 4;
  String _painType = 'Dull / Cramping';
  String _duration = '1–3 days';
  bool _detectingCamera = false;
  bool _detectedByCamera = false;

  late final AnimationController _pulseController;

  static const _painTypes = [
    'Dull / Cramping',
    'Sharp / Stabbing',
    'Burning',
    'Throbbing',
    'Tingling',
  ];

  static const _durations = [
    'Today',
    '1–3 days',
    '1 week',
    '> 2 weeks',
  ];

  @override
  void initState() {
    super.initState();
    _pulseController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _pulseController.dispose();
    super.dispose();
  }

  Future<void> _runCameraPointingPlaceholder() async {
    setState(() => _detectingCamera = true);
    final regionId = await ref
        .read(bodyPointingServiceProvider)
        .detectPointedRegionFromCameraFrame();
    if (!mounted) return;
    setState(() {
      _detectingCamera = false;
      if (regionId != null) {
        final match = DemoRepositories.painRegions
            .where((r) => r.id == regionId)
            .firstOrNull;
        if (match != null) {
          _side = match.side;
          _selectedRegion = match;
          _detectedByCamera = true;
        }
      }
    });
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          'MediaPipe Body-Pointing Placeholder detected: ${_selectedRegion.label}',
        ),
      ),
    );
  }

  Color _colorForIntensity(int value) {
    if (value <= 3) return CedalionColors.goldAccent;
    if (value <= 6) return CedalionColors.terracotta;
    return CedalionColors.emergencyRed;
  }

  @override
  Widget build(BuildContext context) {
    final logs = ref.watch(painLogsProvider);
    final a11y = ref.watch(accessibilityProvider);
    final sideRegions = DemoRepositories.painRegions
        .where((r) => r.side == _side)
        .toList();

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(
        title: const Text('Interactive Pain Map'),
        actions: [
          TextButton.icon(
            onPressed: _detectingCamera ? null : _runCameraPointingPlaceholder,
            icon: Icon(
              _detectingCamera
                  ? Icons.hourglass_top_rounded
                  : Icons.camera_alt_outlined,
              color: CedalionColors.goldAccent,
              size: 18,
            ),
            label: Text(
              _detectingCamera ? 'Scanning...' : 'Camera Point',
              style: const TextStyle(color: CedalionColors.goldAccent),
            ),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(18, 6, 18, 32),
        children: [
          // Front / Back Body Switcher
          Container(
            padding: const EdgeInsets.all(4),
            decoration: BoxDecoration(
              color: CedalionColors.darkSurface,
              borderRadius: BorderRadius.circular(24),
              border: Border.all(color: CedalionColors.darkBorder),
            ),
            child: Row(
              children: [
                for (final side in BodySide.values)
                  Expanded(
                    child: InkWell(
                      borderRadius: BorderRadius.circular(20),
                      onTap: () {
                        setState(() {
                          _side = side;
                          _selectedRegion = DemoRepositories.painRegions
                              .firstWhere((r) => r.side == side);
                        });
                      },
                      child: Container(
                        padding: const EdgeInsets.symmetric(vertical: 10),
                        decoration: BoxDecoration(
                          color: _side == side
                              ? CedalionColors.cardSurface
                              : Colors.transparent,
                          borderRadius: BorderRadius.circular(20),
                        ),
                        child: Text(
                          side.label,
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            color: _side == side
                                ? CedalionColors.textOnLight
                                : CedalionColors.cream,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),

          const SizedBox(height: 14),

          // Anatomical Interactive Canvas
          Container(
            height: 310,
            decoration: BoxDecoration(
              color: CedalionColors.darkSurface,
              borderRadius: BorderRadius.circular(24),
              border: Border.all(color: CedalionColors.darkBorder),
            ),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final w = constraints.maxWidth;
                final h = constraints.maxHeight;
                return Stack(
                  children: [
                    // Anatomical Body CustomPainter
                    CustomPaint(
                      size: Size(w, h),
                      painter: _AnatomicalBodyPainter(
                        isBack: _side == BodySide.back,
                      ),
                    ),

                    // Tappable & Animated Highlight Regions
                    for (final region in sideRegions)
                      _PainRegionHotspot(
                        region: region,
                        canvasSize: Size(w, h),
                        isSelected: _selectedRegion.id == region.id,
                        highlightColor:
                            _colorForIntensity(_intensity.round()),
                        pulse: a11y.reducedMotion
                            ? const AlwaysStoppedAnimation(0.5)
                            : _pulseController,
                        onTap: () => setState(() {
                          _selectedRegion = region;
                          _detectedByCamera = false;
                        }),
                      ),

                    Positioned(
                      left: 14,
                      top: 12,
                      child: CedalionStatusPill(
                        label: _detectedByCamera
                            ? 'MediaPipe Camera Point (Demo)'
                            : 'Tap body region',
                        icon: Icons.touch_app_outlined,
                      ),
                    ),
                  ],
                );
              },
            ),
          ),

          const SizedBox(height: 14),

          // Selected Region + Pain Intensity, Type, Duration Form
          CedalionCreamCard(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            _selectedRegion.label,
                            style: CedalionTypography.serifTitle(
                              fontSize: 20,
                              color: CedalionColors.textOnLight,
                            ),
                          ),
                          Text(
                            _selectedRegion.anatomicalHint,
                            style: CedalionTypography.bodySans(
                              fontSize: 12.5,
                              color: CedalionColors.textOnLightMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 6,
                      ),
                      decoration: BoxDecoration(
                        color: _colorForIntensity(_intensity.round()),
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: Text(
                        '${_intensity.round()} / 10',
                        style: const TextStyle(
                          color: Colors.white,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Text(
                  'Pain Intensity (0 = None, 10 = Severe)',
                  style: CedalionTypography.bodySans(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                Slider(
                  value: _intensity,
                  min: 0,
                  max: 10,
                  divisions: 10,
                  activeColor: _colorForIntensity(_intensity.round()),
                  onChanged: (v) => setState(() => _intensity = v),
                ),
                const SizedBox(height: 6),
                Text(
                  'Pain Type',
                  style: CedalionTypography.bodySans(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final type in _painTypes)
                      ChoiceChip(
                        label: Text(type),
                        selected: _painType == type,
                        selectedColor: CedalionColors.primary,
                        labelStyle: TextStyle(
                          fontSize: 12,
                          color: _painType == type
                              ? CedalionColors.cream
                              : CedalionColors.textOnLight,
                        ),
                        onSelected: (_) => setState(() => _painType = type),
                      ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  'Duration',
                  style: CedalionTypography.bodySans(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    for (final d in _durations)
                      ChoiceChip(
                        label: Text(d),
                        selected: _duration == d,
                        selectedColor: CedalionColors.primary,
                        labelStyle: TextStyle(
                          fontSize: 12,
                          color: _duration == d
                              ? CedalionColors.cream
                              : CedalionColors.textOnLight,
                        ),
                        onSelected: (_) => setState(() => _duration = d),
                      ),
                  ],
                ),
                const SizedBox(height: 16),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton.icon(
                    onPressed: () async {
                      ref.read(painLogsProvider.notifier).addPainEntry(
                            region: _selectedRegion,
                            intensity: _intensity.round(),
                            painType: _painType,
                            duration: _duration,
                            detectedByCamera: _detectedByCamera,
                          );
                      final gw = ref.read(fastApiGatewayProvider);
                      final activeCid = gw.activeConsultationId;
                      if (activeCid != null &&
                          activeCid.isNotEmpty &&
                          gw.isConfigured) {
                        final msgId = 'pain-${const Uuid().v4().substring(0, 12)}';
                        final viewStr = _selectedRegion.side == BodySide.back ? 'back' : 'front';
                        final regionsPayload = [
                          {
                            'body_region': _selectedRegion.id,
                            'body_region_label': _selectedRegion.label,
                            'side': _selectedRegion.laterality,
                            'view': viewStr,
                            'symptom': 'pain',
                            'intensity': _intensity.round(),
                            'duration': _duration,
                            'note': _painType,
                          },
                        ];
                        final wsOk = await gw.sendPainReport(
                          messageId: msgId,
                          bodyRegion: _selectedRegion.id,
                          bodyRegionLabel: _selectedRegion.label,
                          side: _selectedRegion.laterality,
                          view: viewStr,
                          symptom: 'pain',
                          intensity: _intensity.round(),
                          duration: _duration,
                          note: _painType,
                          regions: regionsPayload,
                        );
                        if (!wsOk) {
                          final token = ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
                          await gw.submitPainReportHttp(
                            callSessionId: activeCid,
                            messageId: msgId,
                            bodyRegion: _selectedRegion.id,
                            bodyRegionLabel: _selectedRegion.label,
                            side: _selectedRegion.laterality,
                            view: viewStr,
                            symptom: 'pain',
                            intensity: _intensity.round(),
                            duration: _duration,
                            note: _painType,
                            regions: regionsPayload,
                            authJwt: token,
                          );
                        }
                      }
                      if (!context.mounted) return;
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(
                          content: Text(
                            'Confirmed ${_selectedRegion.label} pain (${_intensity.round()}/10) to log.',
                          ),
                        ),
                      );
                    },
                    icon: const Icon(Icons.check_circle_outline),
                    label: const Text('Confirm Pain Region'),
                  ),
                ),
              ],
            ),
          ),

          const SizedBox(height: 16),

          Text(
            'Recent Pain Entries (${logs.length})',
            style: CedalionTypography.serifTitle(
              fontSize: 18,
              color: CedalionColors.cream,
            ),
          ),
          const SizedBox(height: 8),
          for (final log in logs)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: CedalionColors.darkSurface,
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(color: CedalionColors.darkBorder),
                ),
                child: Row(
                  children: [
                    CircleAvatar(
                      backgroundColor: _colorForIntensity(log.intensity),
                      radius: 18,
                      child: Text(
                        '${log.intensity}',
                        style: const TextStyle(
                          color: Colors.white,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${log.regionLabel} (${log.side.label})',
                            style: const TextStyle(
                              color: CedalionColors.cream,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            '${log.painType} • ${log.duration} • ${log.timestampLabel}',
                            style: const TextStyle(
                              color: CedalionColors.textOnDarkMuted,
                              fontSize: 12,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _AnatomicalBodyPainter extends CustomPainter {
  _AnatomicalBodyPainter({required this.isBack});
  final bool isBack;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;
    final cx = w * 0.50;

    final bodyFill = Paint()
      ..color = CedalionColors.sage.withValues(alpha: 0.16);
    final bodyStroke = Paint()
      ..color = CedalionColors.sage.withValues(alpha: 0.72)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..strokeJoin = StrokeJoin.round;

    // Head
    final headRect = Rect.fromCenter(
      center: Offset(cx, h * 0.115),
      width: w * 0.11,
      height: h * 0.125,
    );
    canvas.drawOval(headRect, bodyFill);
    canvas.drawOval(headRect, bodyStroke);

    // Torso & Arms & Legs continuous anatomical silhouette
    final path = Path()
      ..moveTo(cx - w * 0.035, h * 0.18) // left neck
      ..lineTo(cx - w * 0.15, h * 0.22) // left shoulder
      ..lineTo(cx - w * 0.22, h * 0.48) // left hand
      ..lineTo(cx - w * 0.17, h * 0.49) // left inner arm
      ..lineTo(cx - w * 0.11, h * 0.31) // left underarm
      ..lineTo(cx - w * 0.095, h * 0.52) // left hip
      ..lineTo(cx - w * 0.09, h * 0.89) // left ankle
      ..lineTo(cx - w * 0.035, h * 0.89)
      ..lineTo(cx, h * 0.56) // center groin
      ..lineTo(cx + w * 0.035, h * 0.89)
      ..lineTo(cx + w * 0.09, h * 0.89) // right ankle
      ..lineTo(cx + w * 0.095, h * 0.52) // right hip
      ..lineTo(cx + w * 0.11, h * 0.31) // right underarm
      ..lineTo(cx + w * 0.17, h * 0.49) // right inner arm
      ..lineTo(cx + w * 0.22, h * 0.48) // right hand
      ..lineTo(cx + w * 0.15, h * 0.22) // right shoulder
      ..lineTo(cx + w * 0.035, h * 0.18)
      ..close();

    canvas.drawPath(path, bodyFill);
    canvas.drawPath(path, bodyStroke);

    // Center anatomical axis (sternum or spine)
    final axisPaint = Paint()
      ..color = CedalionColors.goldAccent.withValues(alpha: 0.28)
      ..strokeWidth = isBack ? 2.4 : 1.2;
    canvas.drawLine(
      Offset(cx, h * 0.20),
      Offset(cx, h * 0.49),
      axisPaint,
    );
  }

  @override
  bool shouldRepaint(covariant _AnatomicalBodyPainter old) =>
      old.isBack != isBack;
}

class _PainRegionHotspot extends StatelessWidget {
  const _PainRegionHotspot({
    required this.region,
    required this.canvasSize,
    required this.isSelected,
    required this.highlightColor,
    required this.pulse,
    required this.onTap,
  });

  final PainRegion region;
  final Size canvasSize;
  final bool isSelected;
  final Color highlightColor;
  final Animation<double> pulse;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final center = Offset(
      region.centerNormalized.dx * canvasSize.width,
      region.centerNormalized.dy * canvasSize.height,
    );
    const touchSize = 52.0;

    return Positioned(
      left: center.dx - touchSize / 2,
      top: center.dy - touchSize / 2,
      child: Semantics(
        label: '${region.label} region',
        selected: isSelected,
        button: true,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: onTap,
          child: SizedBox(
            width: touchSize,
            height: touchSize,
            child: AnimatedBuilder(
              animation: pulse,
              builder: (_, _) {
                final glowRadius =
                    isSelected ? 16.0 + (pulse.value * 7.0) : 10.0;
                return Center(
                  child: Container(
                    width: glowRadius * 2,
                    height: glowRadius * 2,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: isSelected
                          ? highlightColor.withValues(alpha: 0.36)
                          : CedalionColors.cream.withValues(alpha: 0.14),
                      border: Border.all(
                        color: isSelected
                            ? highlightColor
                            : CedalionColors.goldAccent.withValues(alpha: 0.5),
                        width: isSelected ? 2.2 : 1.1,
                      ),
                    ),
                    child: Center(
                      child: Container(
                        width: isSelected ? 10 : 6,
                        height: isSelected ? 10 : 6,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          color: isSelected
                              ? highlightColor
                              : CedalionColors.cream.withValues(alpha: 0.75),
                        ),
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}
