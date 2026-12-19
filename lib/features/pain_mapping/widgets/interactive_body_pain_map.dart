import 'package:flutter/material.dart';
import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';
import '../../../core/theme/cedalion_typography.dart';
import '../../../shared/models/pain_entry.dart';
import '../../../shared/repositories/demo_repositories.dart';

class PainReportSubmission {
  const PainReportSubmission({
    required this.selectedRegions,
    required this.view,
    required this.symptom,
    this.intensity,
    this.duration = '',
    this.note = '',
    this.regionDetails = const [],
  });

  final List<PainRegion> selectedRegions;
  final BodySide view;
  final String symptom;
  final int? intensity;
  final String duration;
  final String note;
  final List<Map<String, dynamic>> regionDetails;
}

class _RegionPainDetail {
  _RegionPainDetail({
    this.symptom = 'pain',
    this.includeIntensity = true,
    this.intensity = 5,
    this.duration = '',
    this.note = '',
  });

  String symptom;
  bool includeIntensity;
  double intensity;
  String duration;
  String note;
}

/// Interactive Front/Back anatomical body map for Patient touch-to-report pain.
class InteractiveBodyPainSelector extends StatefulWidget {
  const InteractiveBodyPainSelector({
    super.key,
    required this.onConfirmSend,
  });

  final Future<void> Function(PainReportSubmission submission) onConfirmSend;

  @override
  State<InteractiveBodyPainSelector> createState() =>
      _InteractiveBodyPainSelectorState();
}

class _InteractiveBodyPainSelectorState
    extends State<InteractiveBodyPainSelector> {
  BodySide _view = BodySide.front;
  final List<PainRegion> _selected = <PainRegion>[];
  final Map<String, _RegionPainDetail> _regionDetails = <String, _RegionPainDetail>{};
  String? _activeRegionId;
  String _symptom = 'pain';
  bool _includeIntensity = false;
  double _intensity = 5;
  String _duration = '';
  final TextEditingController _noteCtrl = TextEditingController();
  bool _sending = false;

  static const _durations = <String>[
    '',
    'Today',
    '1-3 days',
    '1 week',
    '> 2 weeks',
  ];

  static const _symptoms = <(String, String)>[
    ('pain', 'Pain'),
    ('discomfort', 'Discomfort'),
    ('numbness', 'Numbness'),
    ('swelling', 'Swelling'),
    ('burning_sensation', 'Burning sensation'),
    ('other', 'Other'),
  ];

  @override
  void dispose() {
    _noteCtrl.dispose();
    super.dispose();
  }

  void _syncControlsFromRegion(String regionId) {
    final detail = _regionDetails[regionId];
    if (detail == null) return;
    _activeRegionId = regionId;
    _symptom = detail.symptom;
    _includeIntensity = detail.includeIntensity;
    _intensity = detail.intensity;
    _duration = detail.duration;
    _noteCtrl.text = detail.note;
  }

  void _saveControlsToActiveRegion() {
    final id = _activeRegionId;
    if (id == null) return;
    final detail = _regionDetails[id];
    if (detail == null) return;
    detail.symptom = _symptom;
    detail.includeIntensity = _includeIntensity;
    detail.intensity = _intensity;
    detail.duration = _duration;
    detail.note = _noteCtrl.text.trim();
  }

  void _toggleRegion(PainRegion region) {
    setState(() {
      _saveControlsToActiveRegion();
      final idx = _selected.indexWhere((r) => r.id == region.id);
      if (idx >= 0) {
        _selected.removeAt(idx);
        _regionDetails.remove(region.id);
        if (_selected.isNotEmpty) {
          _syncControlsFromRegion(_selected.last.id);
        } else {
          _activeRegionId = null;
        }
      } else {
        _selected.add(region);
        _regionDetails[region.id] = _RegionPainDetail(
          symptom: _symptom,
          includeIntensity: _includeIntensity,
          intensity: _intensity,
          duration: _duration,
          note: '',
        );
        _syncControlsFromRegion(region.id);
      }
    });
  }

  Future<void> _submit() async {
    if (_selected.isEmpty || _sending) return;
    _saveControlsToActiveRegion();
    setState(() => _sending = true);
    try {
      final serializedRegions = _selected.map((r) {
        final d = _regionDetails[r.id];
        return <String, dynamic>{
          'body_region': r.id,
          'body_region_label': r.label,
          'side': r.laterality,
          'view': r.side == BodySide.back ? 'back' : 'front',
          'symptom': d?.symptom ?? _symptom,
          if ((d?.includeIntensity ?? _includeIntensity))
            'intensity': (d?.intensity ?? _intensity).round(),
          if ((d?.duration ?? _duration).isNotEmpty)
            'duration': d?.duration ?? _duration,
          if ((d?.note ?? '').isNotEmpty) 'note': d!.note,
        };
      }).toList();
      final primary = _selected.first;
      final primaryDetail = _regionDetails[primary.id];
      await widget.onConfirmSend(
        PainReportSubmission(
          selectedRegions: List<PainRegion>.from(_selected),
          view: primary.side,
          symptom: primaryDetail?.symptom ?? _symptom,
          intensity: (primaryDetail?.includeIntensity ?? _includeIntensity)
              ? (primaryDetail?.intensity ?? _intensity).round()
              : null,
          duration: primaryDetail?.duration ?? _duration,
          note: (primaryDetail?.note.isNotEmpty == true)
              ? primaryDetail!.note
              : _noteCtrl.text.trim(),
          regionDetails: serializedRegions,
        ),
      );
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final visibleRegions =
        DemoRepositories.painRegions.where((r) => r.side == _view).toList();
    final selectedIds = _selected.map((r) => r.id).toSet();

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          'Touch Where It Hurts',
          style: CedalionTypography.serifTitle(
            fontSize: 20,
            color: CedalionColors.cream,
          ),
        ),
        const SizedBox(height: 4),
        const Text(
          'Tap a body area to select it. Tap again to remove. Confirm before sending.',
          style: TextStyle(color: CedalionColors.textOnDarkMuted, fontSize: 12),
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            for (final side in BodySide.values)
              Expanded(
                child: Padding(
                  padding: EdgeInsets.only(
                    right: side == BodySide.front ? 6 : 0,
                  ),
                  child: OutlinedButton(
                    onPressed: () => setState(() => _view = side),
                    style: OutlinedButton.styleFrom(
                      backgroundColor: _view == side
                          ? CedalionColors.primary
                          : CedalionColors.darkSurface,
                      foregroundColor: CedalionColors.cream,
                      side: BorderSide(
                        color: _view == side
                            ? CedalionColors.goldAccent
                            : CedalionColors.darkBorder,
                      ),
                    ),
                    child: Text(side.label),
                  ),
                ),
              ),
          ],
        ),
        const SizedBox(height: 10),
        BodyMapFigure(
          view: _view,
          regions: visibleRegions,
          highlightedRegionIds: selectedIds,
          height: 290,
          onRegionTap: _toggleRegion,
        ),
        const SizedBox(height: 10),
        if (_selected.isEmpty)
          const Text(
            'No area selected yet.',
            style: TextStyle(color: CedalionColors.goldAccent, fontSize: 12),
          )
        else ...[
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final r in _selected)
                InputChip(
                  selected: r.id == _activeRegionId,
                  selectedColor: CedalionColors.primaryDeep,
                  label: Text(
                    '${r.label}'
                    '${(_regionDetails[r.id]?.includeIntensity ?? false) ? " (${_regionDetails[r.id]!.intensity.round()}/10)" : ""}',
                  ),
                  backgroundColor: CedalionColors.primary,
                  labelStyle: const TextStyle(
                    color: CedalionColors.cream,
                    fontSize: 11.5,
                    fontWeight: FontWeight.w600,
                  ),
                  deleteIconColor: CedalionColors.goldAccent,
                  onSelected: (_) => setState(() {
                    _saveControlsToActiveRegion();
                    _syncControlsFromRegion(r.id);
                  }),
                  onDeleted: () => _toggleRegion(r),
                ),
            ],
          ),
          const SizedBox(height: 10),
          const Text(
            'Is this area hurting?',
            style: TextStyle(
              color: CedalionColors.cream,
              fontSize: 13.5,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 6),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final (code, label) in _symptoms)
                ChoiceChip(
                  label: Text(label),
                  selected: _symptom == code,
                  selectedColor: CedalionColors.primary,
                  labelStyle: TextStyle(
                    color: _symptom == code
                        ? CedalionColors.cream
                        : CedalionColors.textOnLight,
                    fontSize: 11.5,
                  ),
                  onSelected: (_) => setState(() {
                    _symptom = code;
                    _saveControlsToActiveRegion();
                  }),
                ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Checkbox(
                value: _includeIntensity,
                activeColor: CedalionColors.primary,
                onChanged: (v) => setState(() {
                  _includeIntensity = v ?? false;
                  _saveControlsToActiveRegion();
                }),
              ),
              const Expanded(
                child: Text(
                  'Include optional intensity (0–10)',
                  style: TextStyle(color: CedalionColors.cream, fontSize: 12),
                ),
              ),
              if (_includeIntensity)
                Text(
                  '${_intensity.round()}/10',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontWeight: FontWeight.w800,
                    fontSize: 13,
                  ),
                ),
            ],
          ),
          if (_includeIntensity)
            Slider(
              value: _intensity,
              min: 0,
              max: 10,
              divisions: 10,
              activeColor: CedalionColors.emergencyRed,
              onChanged: (v) => setState(() {
                _intensity = v;
                _saveControlsToActiveRegion();
              }),
            ),
          const SizedBox(height: 6),
          Wrap(
            spacing: 6,
            runSpacing: 4,
            children: [
              for (final d in _durations)
                ChoiceChip(
                  label: Text(
                    d.isEmpty ? 'Duration: Optional' : d,
                    style: const TextStyle(fontSize: 11),
                  ),
                  selected: _duration == d,
                  selectedColor: CedalionColors.primaryDeep,
                  onSelected: (_) => setState(() {
                    _duration = d;
                    _saveControlsToActiveRegion();
                  }),
                ),
            ],
          ),
          const SizedBox(height: 6),
          TextField(
            controller: _noteCtrl,
            onChanged: (_) => _saveControlsToActiveRegion(),
            style: const TextStyle(fontSize: 13),
            decoration: const InputDecoration(
              isDense: true,
              labelText: 'Optional note',
              hintText: 'Add details if needed...',
            ),
          ),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: ElevatedButton.icon(
              onPressed: _sending ? null : _submit,
              style: ElevatedButton.styleFrom(
                backgroundColor: CedalionColors.emergencyRed,
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(vertical: 12),
              ),
              icon: const Icon(Icons.check_circle_outline_rounded),
              label: Text(
                _sending ? 'Sending...' : 'Confirm & Send Pain Report',
              ),
            ),
          ),
        ],
      ],
    );
  }
}

/// Highlighted read-only Doctor view of incoming Patient pain reports.
class DoctorPainReportCard extends StatefulWidget {
  const DoctorPainReportCard({
    super.key,
    required this.reports,
  });

  final List<PatientPainReportEvent> reports;

  @override
  State<DoctorPainReportCard> createState() => _DoctorPainReportCardState();
}

class _DoctorPainReportCardState extends State<DoctorPainReportCard> {
  BodySide _view = BodySide.front;
  bool _manualView = false;

  @override
  void didUpdateWidget(covariant DoctorPainReportCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.reports.length != oldWidget.reports.length &&
        widget.reports.isNotEmpty) {
      _manualView = false;
      _view = widget.reports.last.view == 'back' ? BodySide.back : BodySide.front;
    }
  }

  @override
  Widget build(BuildContext context) {
    final latest = widget.reports.isNotEmpty ? widget.reports.last : null;
    final highlightedIds = <String>{};
    if (latest != null) {
      highlightedIds.add(latest.bodyRegion);
      for (final r in latest.regions) {
        final id = r['body_region']?.toString();
        if (id != null && id.isNotEmpty) highlightedIds.add(id);
      }
    }
    final activeView = (_manualView || latest == null)
        ? _view
        : (latest.view == 'back' ? BodySide.back : BodySide.front);
    final visibleRegions =
        DemoRepositories.painRegions.where((r) => r.side == activeView).toList();

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurfaceElevated,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: latest != null
              ? CedalionColors.emergencyRed
              : CedalionColors.darkBorder,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              const Icon(
                Icons.personal_injury_outlined,
                size: 17,
                color: CedalionColors.emergencyRed,
              ),
              const SizedBox(width: 6),
              const Expanded(
                child: Text(
                  'PATIENT PAIN REPORT',
                  style: TextStyle(
                    color: CedalionColors.cream,
                    fontSize: 12,
                    fontWeight: FontWeight.w800,
                    letterSpacing: 0.5,
                  ),
                ),
              ),
              TextButton(
                onPressed: () => setState(() {
                  _manualView = true;
                  _view = activeView == BodySide.front
                      ? BodySide.back
                      : BodySide.front;
                }),
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 8),
                  minimumSize: const Size(0, 26),
                ),
                child: Text(
                  '${activeView.label} · Switch',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontSize: 11,
                  ),
                ),
              ),
            ],
          ),
          if (latest == null)
            const Text(
              'No patient-reported pain areas yet. Reports appear here with highlighted body region when the patient confirms one.',
              style: TextStyle(
                color: CedalionColors.textOnDarkMuted,
                fontSize: 11.5,
              ),
            )
          else ...[
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 115,
                  child: BodyMapFigure(
                    view: activeView,
                    regions: visibleRegions,
                    highlightedRegionIds: highlightedIds,
                    height: 155,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Body area: ${latest.bodyRegionLabel}',
                        style: const TextStyle(
                          color: CedalionColors.cream,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        'Symptom: ${latest.symptom.replaceAll('_', ' ')}',
                        style: const TextStyle(
                          color: CedalionColors.goldAccent,
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      if (latest.intensity != null) ...[
                        const SizedBox(height: 3),
                        Text(
                          'Intensity: ${latest.intensity}/10',
                          style: const TextStyle(
                            color: CedalionColors.emergencyRed,
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                      if (latest.duration.isNotEmpty) ...[
                        const SizedBox(height: 3),
                        Text(
                          'Duration: ${latest.duration}',
                          style: const TextStyle(
                            color: CedalionColors.textOnDarkMuted,
                            fontSize: 11.5,
                          ),
                        ),
                      ],
                      if (latest.regions.length > 1) ...[
                        const SizedBox(height: 4),
                        Text(
                          'All selected (${latest.regions.length}): '
                          '${latest.regions.map((r) {
                            final lbl = (r['body_region_label'] ?? r['body_region'] ?? '').toString();
                            final inten = r['intensity'];
                            final dur = r['duration']?.toString() ?? '';
                            final parts = <String>[
                              if (inten != null) '$inten/10',
                              if (dur.isNotEmpty) dur,
                            ];
                            return parts.isEmpty ? lbl : '$lbl (${parts.join(', ')})';
                          }).join(' · ')}',
                          style: const TextStyle(
                            color: CedalionColors.cream,
                            fontSize: 11,
                          ),
                        ),
                      ],
                      if (latest.note.isNotEmpty) ...[
                        const SizedBox(height: 3),
                        Text(
                          'Note: ${latest.note}',
                          style: const TextStyle(
                            color: CedalionColors.textOnDarkMuted,
                            fontSize: 11.5,
                          ),
                        ),
                      ],
                      const SizedBox(height: 4),
                      const Text(
                        'Patient-reported information (not a diagnosis).',
                        style: TextStyle(
                          color: CedalionColors.textOnDarkMuted,
                          fontSize: 10.5,
                          fontStyle: FontStyle.italic,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (widget.reports.length > 1) ...[
              const SizedBox(height: 6),
              Text(
                'Previous reports (${widget.reports.length}): ${widget.reports.map((r) => r.bodyRegionLabel).join(" · ")}',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: CedalionColors.textOnDarkMuted,
                  fontSize: 10.5,
                ),
              ),
            ],
          ],
        ],
      ),
    );
  }
}

/// Shared Front/Back anatomical silhouette widget with crisp tap targets.
class BodyMapFigure extends StatelessWidget {
  const BodyMapFigure({
    super.key,
    required this.view,
    required this.regions,
    required this.highlightedRegionIds,
    this.height = 280,
    this.onRegionTap,
  });

  final BodySide view;
  final List<PainRegion> regions;
  final Set<String> highlightedRegionIds;
  final double height;
  final ValueChanged<PainRegion>? onRegionTap;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: height,
      width: double.infinity,
      decoration: BoxDecoration(
        color: CedalionColors.darkSurface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: CedalionColors.darkBorder),
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final w = constraints.maxWidth;
          final h = constraints.maxHeight;
          final markerSize = height < 200 ? 22.0 : 34.0;
          return Stack(
            children: [
              CustomPaint(
                size: Size(w, h),
                painter: _ClinicalBodyPainter(isBack: view == BodySide.back),
              ),
              for (final region in regions)
                Positioned(
                  left: (region.centerNormalized.dx * w) - markerSize / 2,
                  top: (region.centerNormalized.dy * h) - markerSize / 2,
                  child: Tooltip(
                    message: region.label,
                    child: Semantics(
                      label: region.label,
                      selected: highlightedRegionIds.contains(region.id),
                      button: onRegionTap != null,
                      child: GestureDetector(
                        behavior: HitTestBehavior.opaque,
                        onTap: onRegionTap == null
                            ? null
                            : () => onRegionTap!(region),
                        child: SizedBox(
                          width: markerSize,
                          height: markerSize,
                          child: Center(
                            child: Container(
                              width: highlightedRegionIds.contains(region.id)
                                  ? markerSize * 0.72
                                  : markerSize * 0.42,
                              height: highlightedRegionIds.contains(region.id)
                                  ? markerSize * 0.72
                                  : markerSize * 0.42,
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                color: highlightedRegionIds.contains(region.id)
                                    ? CedalionColors.emergencyRed
                                        .withValues(alpha: 0.75)
                                    : CedalionColors.cream
                                        .withValues(alpha: 0.18),
                                border: Border.all(
                                  color:
                                      highlightedRegionIds.contains(region.id)
                                          ? Colors.white
                                          : CedalionColors.goldAccent
                                              .withValues(alpha: 0.65),
                                  width:
                                      highlightedRegionIds.contains(region.id)
                                          ? 2.0
                                          : 1.0,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }
}

class _ClinicalBodyPainter extends CustomPainter {
  _ClinicalBodyPainter({required this.isBack});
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
      ..strokeWidth = 1.8
      ..strokeJoin = StrokeJoin.round;

    final headRect = Rect.fromCenter(
      center: Offset(cx, h * 0.115),
      width: w * 0.13,
      height: h * 0.125,
    );
    canvas.drawOval(headRect, bodyFill);
    canvas.drawOval(headRect, bodyStroke);

    final path = Path()
      ..moveTo(cx - w * 0.04, h * 0.18)
      ..lineTo(cx - w * 0.17, h * 0.22)
      ..lineTo(cx - w * 0.24, h * 0.49)
      ..lineTo(cx - w * 0.18, h * 0.50)
      ..lineTo(cx - w * 0.11, h * 0.31)
      ..lineTo(cx - w * 0.10, h * 0.52)
      ..lineTo(cx - w * 0.09, h * 0.90)
      ..lineTo(cx - w * 0.035, h * 0.90)
      ..lineTo(cx, h * 0.56)
      ..lineTo(cx + w * 0.035, h * 0.90)
      ..lineTo(cx + w * 0.09, h * 0.90)
      ..lineTo(cx + w * 0.10, h * 0.52)
      ..lineTo(cx + w * 0.11, h * 0.31)
      ..lineTo(cx + w * 0.18, h * 0.50)
      ..lineTo(cx + w * 0.24, h * 0.49)
      ..lineTo(cx + w * 0.17, h * 0.22)
      ..lineTo(cx + w * 0.04, h * 0.18)
      ..close();

    canvas.drawPath(path, bodyFill);
    canvas.drawPath(path, bodyStroke);

    final axisPaint = Paint()
      ..color = CedalionColors.goldAccent.withValues(alpha: 0.28)
      ..strokeWidth = isBack ? 2.4 : 1.2;
    canvas.drawLine(
      Offset(cx, h * 0.20),
      Offset(cx, h * 0.50),
      axisPaint,
    );
  }

  @override
  bool shouldRepaint(covariant _ClinicalBodyPainter old) =>
      old.isBack != isBack;
}
