import 'package:flutter/material.dart';

enum BodySide {
  front('Front View'),
  back('Back View');

  const BodySide(this.label);
  final String label;
}

class PainRegion {
  const PainRegion({
    required this.id,
    required this.label,
    required this.side,
    required this.centerNormalized,
    required this.radiusNormalized,
    required this.anatomicalHint,
    this.laterality = 'center',
  });

  final String id;
  final String label;
  final BodySide side;
  final Offset centerNormalized;
  final double radiusNormalized;
  final String anatomicalHint;
  final String laterality;
}

class PainLogEntry {
  const PainLogEntry({
    required this.id,
    required this.regionId,
    required this.regionLabel,
    required this.side,
    required this.intensity,
    required this.painType,
    required this.duration,
    required this.timestampLabel,
    this.detectedByCamera = false,
  });

  final String id;
  final String regionId;
  final String regionLabel;
  final BodySide side;
  final int intensity;
  final String painType;
  final String duration;
  final String timestampLabel;
  final bool detectedByCamera;
}
