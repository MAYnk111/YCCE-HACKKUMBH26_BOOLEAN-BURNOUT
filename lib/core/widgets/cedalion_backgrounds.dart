import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../theme/cedalion_colors.dart';

/// Atmospheric vintage colonial courtyard + lantern + botanical backdrop for Home.
/// Supports subtle scroll parallax without compromising text readability.
class HomeHeroBackdrop extends StatelessWidget {
  const HomeHeroBackdrop({
    super.key,
    this.scrollOffset = 0,
  });

  final double scrollOffset;

  @override
  Widget build(BuildContext context) {
    final parallax = (scrollOffset * 0.18).clamp(-20.0, 48.0);
    return IgnorePointer(
      child: SizedBox.expand(
        child: Stack(
          fit: StackFit.expand,
          children: [
            Container(color: CedalionColors.darkBackground),
            Transform.translate(
              offset: Offset(0, -parallax),
              child: CustomPaint(
                painter: _HavanaCourtyardPainter(),
                size: Size.infinite,
              ),
            ),
            // Readability scrim ensuring high contrast behind serif greeting & cards
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [
                    CedalionColors.darkBackground.withValues(alpha: 0.82),
                    CedalionColors.darkBackground.withValues(alpha: 0.35),
                    CedalionColors.darkBackground.withValues(alpha: 0.94),
                  ],
                  stops: const [0.0, 0.42, 0.78],
                ),
              ),
            ),
            Positioned.fill(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [
                      CedalionColors.darkBackground.withValues(alpha: 0.52),
                      Colors.transparent,
                      CedalionColors.darkBackground.withValues(alpha: 0.95),
                      CedalionColors.darkBackground,
                    ],
                    stops: const [0.0, 0.28, 0.56, 0.74],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _HavanaCourtyardPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    // Warm golden-hour sky wash on upper-middle
    final skyPaint = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [
          Color(0xFF192B22),
          Color(0xFF4F4634),
          Color(0xFFC59960),
          Color(0xFF1D2C24),
        ],
        stops: [0.0, 0.22, 0.46, 0.68],
      ).createShader(Rect.fromLTWH(0, 0, w, h));
    canvas.drawRect(Rect.fromLTWH(0, 0, w, h * 0.7), skyPaint);

    // Distant warm sandstone colonial buildings & arches (middle band)
    final archWall = Paint()..color = const Color(0xFF6B533B).withValues(alpha: 0.55);
    canvas.drawRect(Rect.fromLTWH(w * 0.14, h * 0.27, w * 0.52, h * 0.22), archWall);

    final archShadow = Paint()..color = const Color(0xFF2B2820).withValues(alpha: 0.7);
    for (int i = 0; i < 3; i++) {
      final ax = w * (0.20 + i * 0.14);
      canvas.drawRRect(
        RRect.fromRectAndCorners(
          Rect.fromLTWH(ax, h * 0.35, w * 0.08, h * 0.11),
          topLeft: const Radius.circular(24),
          topRight: const Radius.circular(24),
        ),
        archShadow,
      );
    }

    // Right foreground sandstone pillar + wrought iron glowing lantern
    final pillarPaint = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: [Color(0xFF7D6244), Color(0xFF3E3426), Color(0xFF18221D)],
      ).createShader(Rect.fromLTWH(w * 0.68, h * 0.08, w * 0.32, h * 0.46));
    canvas.drawRect(
      Rect.fromLTWH(w * 0.72, h * 0.10, w * 0.28, h * 0.46),
      pillarPaint,
    );

    // Lantern warm radial glow
    final lanternCenter = Offset(w * 0.78, h * 0.145);
    final glowPaint = Paint()
      ..shader = RadialGradient(
        colors: [
          const Color(0xFFFFD88A).withValues(alpha: 0.85),
          const Color(0xFFE5B875).withValues(alpha: 0.32),
          Colors.transparent,
        ],
      ).createShader(Rect.fromCircle(center: lanternCenter, radius: 95));
    canvas.drawCircle(lanternCenter, 95, glowPaint);

    // Lantern silhouette
    final ironPaint = Paint()
      ..color = const Color(0xFF1B1915)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.6;
    canvas.drawLine(
      Offset(w * 0.88, h * 0.14),
      Offset(w * 0.78, h * 0.125),
      ironPaint,
    );
    final glassPaint = Paint()..color = const Color(0xFFFFE1A0);
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromCenter(center: lanternCenter, width: 22, height: 30),
        const Radius.circular(6),
      ),
      glassPaint,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromCenter(center: lanternCenter, width: 24, height: 32),
        const Radius.circular(6),
      ),
      ironPaint,
    );

    // Vintage teal classic car silhouette on street
    final carBody = Paint()..color = const Color(0xFF28696A).withValues(alpha: 0.88);
    final carRoof = Paint()..color = const Color(0xFF398582).withValues(alpha: 0.9);
    final carRect = RRect.fromRectAndRadius(
      Rect.fromLTWH(w * 0.30, h * 0.395, w * 0.34, h * 0.068),
      const Radius.circular(14),
    );
    canvas.drawRRect(carRect, carBody);
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(w * 0.36, h * 0.368, w * 0.21, h * 0.036),
        const Radius.circular(12),
      ),
      carRoof,
    );
    final wheelPaint = Paint()..color = const Color(0xFF131917);
    canvas.drawCircle(Offset(w * 0.365, h * 0.462), 11, wheelPaint);
    canvas.drawCircle(Offset(w * 0.575, h * 0.462), 11, wheelPaint);

    // Botanical dark forest leaves framing top-left & top-right
    _drawLeafCluster(canvas, Offset(w * 0.08, h * 0.06), 1.0);
    _drawLeafCluster(canvas, Offset(w * 0.92, h * 0.24), 0.8);
    _drawLeafCluster(canvas, Offset(w * 0.02, h * 0.34), 0.85);
  }

  void _drawLeafCluster(Canvas canvas, Offset origin, double scale) {
    final leafDark = Paint()..color = const Color(0xFF112A20).withValues(alpha: 0.9);
    final leafMid = Paint()..color = const Color(0xFF234A39).withValues(alpha: 0.72);
    for (int i = 0; i < 6; i++) {
      final angle = -0.4 + i * 0.32;
      canvas.save();
      canvas.translate(origin.dx, origin.dy);
      canvas.rotate(angle);
      final path = Path()
        ..moveTo(0, 0)
        ..quadraticBezierTo(26 * scale, -14 * scale, 54 * scale, 0)
        ..quadraticBezierTo(26 * scale, 14 * scale, 0, 0);
      canvas.drawPath(path, i.isEven ? leafDark : leafMid);
      canvas.restore();
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// Care Board crimson bougainvillea & teal colonial shuttered window header backdrop.
class CareBoardHeaderBackdrop extends StatelessWidget {
  const CareBoardHeaderBackdrop({super.key});

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: SizedBox.expand(
        child: Stack(
          fit: StackFit.expand,
          children: [
            Container(color: CedalionColors.darkBackground),
            CustomPaint(painter: _CareBoardFloralPainter()),
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.centerLeft,
                  end: Alignment.centerRight,
                  colors: [
                    CedalionColors.darkBackground.withValues(alpha: 0.95),
                    CedalionColors.darkBackground.withValues(alpha: 0.55),
                    Colors.transparent,
                  ],
                  stops: const [0.0, 0.48, 0.88],
                ),
              ),
            ),
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [
                    Colors.transparent,
                    CedalionColors.darkBackground.withValues(alpha: 0.92),
                    CedalionColors.darkBackground,
                  ],
                  stops: const [0.12, 0.32, 0.48],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _CareBoardFloralPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    // Warm sunlit wall top-right
    final wallPaint = Paint()
      ..color = const Color(0xFF3E352A).withValues(alpha: 0.55);
    canvas.drawRect(Rect.fromLTWH(w * 0.45, 0, w * 0.55, h * 0.28), wallPaint);

    // Teal colonial wooden shutters
    final shutterPaint = Paint()..color = const Color(0xFF1F5D59).withValues(alpha: 0.85);
    final slatPaint = Paint()
      ..color = const Color(0xFF123634)
      ..strokeWidth = 2;
    final shutterRect = RRect.fromRectAndRadius(
      Rect.fromLTWH(w * 0.63, h * 0.055, w * 0.21, h * 0.175),
      const Radius.circular(6),
    );
    canvas.drawRRect(shutterRect, shutterPaint);
    for (double y = h * 0.068; y < h * 0.22; y += 7) {
      canvas.drawLine(Offset(w * 0.645, y), Offset(w * 0.825, y), slatPaint);
    }

    // Lush foliage + crimson bougainvillea petals cascading top-right
    final leafPaint = Paint()..color = const Color(0xFF173628);
    final petalDark = Paint()..color = const Color(0xFF9F2442).withValues(alpha: 0.92);
    final petalBright = Paint()..color = const Color(0xFFD94A6B).withValues(alpha: 0.88);
    final rng = math.Random(42);
    for (int i = 0; i < 24; i++) {
      final cx = w * (0.48 + rng.nextDouble() * 0.52);
      final cy = h * (0.01 + rng.nextDouble() * 0.14);
      canvas.drawCircle(Offset(cx, cy), 10 + rng.nextDouble() * 12, leafPaint);
    }
    for (int i = 0; i < 36; i++) {
      final cx = w * (0.50 + rng.nextDouble() * 0.48);
      final cy = h * (0.01 + rng.nextDouble() * 0.12);
      canvas.drawOval(
        Rect.fromCenter(
          center: Offset(cx, cy),
          width: 11 + rng.nextDouble() * 9,
          height: 8 + rng.nextDouble() * 6,
        ),
        i.isEven ? petalBright : petalDark,
      );
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// Health Hub sunlit botanical canopy & courtyard background.
class HealthHubBackdrop extends StatelessWidget {
  const HealthHubBackdrop({super.key});

  @override
  Widget build(BuildContext context) {
    return IgnorePointer(
      child: SizedBox.expand(
        child: Stack(
          fit: StackFit.expand,
          children: [
            Container(color: CedalionColors.darkBackground),
            CustomPaint(painter: _BotanicalCanopyPainter()),
            DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [
                    CedalionColors.darkBackground.withValues(alpha: 0.55),
                    CedalionColors.darkBackground.withValues(alpha: 0.25),
                    CedalionColors.darkBackground.withValues(alpha: 0.92),
                    CedalionColors.darkBackground,
                  ],
                  stops: const [0.0, 0.26, 0.56, 0.72],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _BotanicalCanopyPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    // Warm sunlit morning glow through trees
    final sunGlow = Paint()
      ..shader = RadialGradient(
        center: const Alignment(0.1, -0.35),
        radius: 0.95,
        colors: [
          const Color(0xFF9DB06B).withValues(alpha: 0.42),
          const Color(0xFF3E5E3E).withValues(alpha: 0.30),
          CedalionColors.darkBackground,
        ],
      ).createShader(Rect.fromLTWH(0, 0, w, h * 0.65));
    canvas.drawRect(Rect.fromLTWH(0, 0, w, h * 0.65), sunGlow);

    // Soft colonial archway silhouette in distance
    final archPaint = Paint()..color = const Color(0xFF534836).withValues(alpha: 0.35);
    canvas.drawRRect(
      RRect.fromRectAndCorners(
        Rect.fromLTWH(w * 0.64, h * 0.25, w * 0.30, h * 0.24),
        topLeft: const Radius.circular(60),
        topRight: const Radius.circular(60),
      ),
      archPaint,
    );

    // Framing leafy canopy circles
    final foliageDeep = Paint()..color = const Color(0xFF132D21).withValues(alpha: 0.85);
    final foliageSage = Paint()..color = const Color(0xFF284F39).withValues(alpha: 0.55);
    final rng = math.Random(17);
    for (int i = 0; i < 28; i++) {
      final isEdge = i < 18;
      final cx = isEdge
          ? (i.isEven ? rng.nextDouble() * w * 0.28 : w - rng.nextDouble() * w * 0.28)
          : rng.nextDouble() * w;
      final cy = isEdge ? rng.nextDouble() * h * 0.46 : rng.nextDouble() * h * 0.16;
      canvas.drawCircle(
        Offset(cx, cy),
        22 + rng.nextDouble() * 34,
        i % 3 == 0 ? foliageSage : foliageDeep,
      );
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}
