import 'dart:math' as math;
import 'package:flutter/material.dart';
import '../theme/cedalion_colors.dart';

/// Editorial illustrated avatar portraits so doctors, patient, family members,
/// and the 3D signing interpreter render crisply on any screen without broken URLs.
class CedalionPortraitAvatar extends StatelessWidget {
  const CedalionPortraitAvatar({
    super.key,
    required this.initials,
    this.size = 48,
    this.isDoctor = false,
    this.backgroundColor = const Color(0xFF28483C),
    this.ringColor,
    this.ringWidth = 2,
    this.isElderly = false,
    this.isFemale = false,
  });

  final String initials;
  final double size;
  final bool isDoctor;
  final Color backgroundColor;
  final Color? ringColor;
  final double ringWidth;
  final bool isElderly;
  final bool isFemale;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: backgroundColor,
        border: ringColor != null
            ? Border.all(color: ringColor!, width: ringWidth)
            : null,
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.25),
            blurRadius: 8,
            offset: const Offset(0, 3),
          ),
        ],
      ),
      child: ClipOval(
        child: CustomPaint(
          painter: _EditorialPortraitPainter(
            isDoctor: isDoctor,
            isElderly: isElderly,
            isFemale: isFemale,
            bg: backgroundColor,
          ),
          size: Size.square(size),
        ),
      ),
    );
  }
}

class _EditorialPortraitPainter extends CustomPainter {
  _EditorialPortraitPainter({
    required this.isDoctor,
    required this.isElderly,
    required this.isFemale,
    required this.bg,
  });

  final bool isDoctor;
  final bool isElderly;
  final bool isFemale;
  final Color bg;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    // Warm studio gradient backdrop
    canvas.drawRect(
      Rect.fromLTWH(0, 0, w, h),
      Paint()
        ..shader = RadialGradient(
          center: const Alignment(0, -0.2),
          colors: [
            Color.lerp(bg, CedalionColors.goldAccent, 0.22)!,
            bg,
          ],
        ).createShader(Rect.fromLTWH(0, 0, w, h)),
    );

    final skin = const Color(0xFFD6A37E);
    final hair = isElderly ? const Color(0xFFD3D7D4) : const Color(0xFF1D1A18);
    final coat = isDoctor ? const Color(0xFFF3EFE6) : const Color(0xFF20382F);

    // Shoulders / Coat
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(w * 0.16, h * 0.64, w * 0.68, h * 0.42),
        Radius.circular(w * 0.26),
      ),
      Paint()..color = coat,
    );

    if (isDoctor) {
      // Stethoscope collar
      final steth = Paint()
        ..color = const Color(0xFF2C3E38)
        ..style = PaintingStyle.stroke
        ..strokeWidth = (w * 0.045).clamp(1.5, 4.0);
      canvas.drawArc(
        Rect.fromLTWH(w * 0.30, h * 0.62, w * 0.40, h * 0.28),
        0.2,
        math.pi - 0.4,
        false,
        steth,
      );
    }

    // Neck
    canvas.drawRect(
      Rect.fromLTWH(w * 0.43, h * 0.54, w * 0.14, h * 0.14),
      Paint()..color = const Color(0xFFC48E6A),
    );

    // Back hair for female portrait
    if (isFemale) {
      canvas.drawOval(
        Rect.fromCenter(
          center: Offset(w * 0.50, h * 0.42),
          width: w * 0.44,
          height: h * 0.48,
        ),
        Paint()..color = hair,
      );
    }

    // Head
    canvas.drawOval(
      Rect.fromCenter(
        center: Offset(w * 0.50, h * 0.39),
        width: w * 0.34,
        height: h * 0.39,
      ),
      Paint()..color = skin,
    );

    // Top hair
    canvas.drawArc(
      Rect.fromCenter(
        center: Offset(w * 0.50, h * 0.34),
        width: w * 0.36,
        height: h * 0.30,
      ),
      math.pi * 0.95,
      math.pi * 1.1,
      true,
      Paint()..color = hair,
    );

    // Eyes & gentle smile
    final featurePaint = Paint()..color = const Color(0xFF251E19);
    canvas.drawCircle(Offset(w * 0.43, h * 0.40), w * 0.021, featurePaint);
    canvas.drawCircle(Offset(w * 0.57, h * 0.40), w * 0.021, featurePaint);
    canvas.drawArc(
      Rect.fromCenter(
        center: Offset(w * 0.50, h * 0.47),
        width: w * 0.11,
        height: h * 0.06,
      ),
      0.15,
      math.pi - 0.3,
      false,
      Paint()
        ..color = const Color(0xFF8C4E3E)
        ..style = PaintingStyle.stroke
        ..strokeWidth = (w * 0.022).clamp(1.0, 2.5)
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(covariant _EditorialPortraitPainter old) =>
      old.isDoctor != isDoctor ||
      old.isElderly != isElderly ||
      old.isFemale != isFemale ||
      old.bg != bg;
}

/// Interactive animated 3D-styled signing avatar viewport widget.
/// Displays dynamic hand signing motion synced to [speedMultiplier] and [isSigning].
class AnimatedSigningAvatarCanvas extends StatefulWidget {
  const AnimatedSigningAvatarCanvas({
    super.key,
    required this.speedMultiplier,
    required this.isSigning,
    required this.highContrast,
    required this.reducedMotion,
    this.dialectLabel = 'ISL',
  });

  final double speedMultiplier;
  final bool isSigning;
  final bool highContrast;
  final bool reducedMotion;
  final String dialectLabel;

  @override
  State<AnimatedSigningAvatarCanvas> createState() =>
      _AnimatedSigningAvatarCanvasState();
}

class _AnimatedSigningAvatarCanvasState
    extends State<AnimatedSigningAvatarCanvas>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: _durationForSpeed(widget.speedMultiplier),
    );
    if (widget.isSigning && !widget.reducedMotion) {
      _controller.repeat(reverse: true);
    }
  }

  Duration _durationForSpeed(double speed) =>
      Duration(milliseconds: (1600 / speed.clamp(0.5, 2.0)).round());

  @override
  void didUpdateWidget(covariant AnimatedSigningAvatarCanvas oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.speedMultiplier != widget.speedMultiplier) {
      _controller.duration = _durationForSpeed(widget.speedMultiplier);
    }
    if (widget.reducedMotion || !widget.isSigning) {
      _controller.stop();
    } else if (!_controller.isAnimating) {
      _controller.repeat(reverse: true);
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) {
        return CustomPaint(
          painter: _SigningAvatar3DPainter(
            phase: widget.reducedMotion ? 0.45 : _controller.value,
            highContrast: widget.highContrast,
          ),
          size: Size.infinite,
        );
      },
    );
  }
}

class _SigningAvatar3DPainter extends CustomPainter {
  _SigningAvatar3DPainter({
    required this.phase,
    required this.highContrast,
  });

  final double phase;
  final bool highContrast;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;

    // Soft studio sage-sky backdrop (or high-contrast obsidian)
    final bgGradient = LinearGradient(
      begin: Alignment.topCenter,
      end: Alignment.bottomCenter,
      colors: highContrast
          ? const [Color(0xFF0B1410), Color(0xFF162820)]
          : const [Color(0xFF7CA4A2), Color(0xFF567D7B)],
    );
    canvas.drawRect(
      Rect.fromLTWH(0, 0, w, h),
      Paint()..shader = bgGradient.createShader(Rect.fromLTWH(0, 0, w, h)),
    );

    // Subtle 3D radial highlight behind avatar
    canvas.drawCircle(
      Offset(w * 0.5, h * 0.42),
      w * 0.45,
      Paint()
        ..shader = RadialGradient(
          colors: [
            Colors.white.withValues(alpha: highContrast ? 0.08 : 0.22),
            Colors.transparent,
          ],
        ).createShader(Rect.fromCircle(
          center: Offset(w * 0.5, h * 0.42),
          radius: w * 0.45,
        )),
    );

    // Stylized 3D interpreter torso & medical coat
    final coatPaint = Paint()
      ..shader = const LinearGradient(
        begin: Alignment.topCenter,
        end: Alignment.bottomCenter,
        colors: [Color(0xFFFAF7F0), Color(0xFFDDE3DF)],
      ).createShader(Rect.fromLTWH(w * 0.2, h * 0.55, w * 0.6, h * 0.45));

    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(w * 0.21, h * 0.55, w * 0.58, h * 0.48),
        Radius.circular(w * 0.16),
      ),
      coatPaint,
    );

    // Inner teal clinical shirt V-neck
    final shirtPath = Path()
      ..moveTo(w * 0.40, h * 0.56)
      ..lineTo(w * 0.60, h * 0.56)
      ..lineTo(w * 0.50, h * 0.80)
      ..close();
    canvas.drawPath(shirtPath, Paint()..color = const Color(0xFF1F5D52));

    // Neck & expressive 3D head
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        Rect.fromLTWH(w * 0.44, h * 0.46, w * 0.12, h * 0.12),
        const Radius.circular(8),
      ),
      Paint()..color = const Color(0xFFD7A078),
    );
    canvas.drawOval(
      Rect.fromCenter(
        center: Offset(w * 0.50, h * 0.34),
        width: w * 0.28,
        height: h * 0.31,
      ),
      Paint()
        ..shader = const RadialGradient(
          center: Alignment(-0.2, -0.3),
          colors: [Color(0xFFE7B892), Color(0xFFC98B63)],
        ).createShader(Rect.fromCenter(
          center: Offset(w * 0.50, h * 0.34),
          width: w * 0.28,
          height: h * 0.31,
        )),
    );

    // Hair cap
    canvas.drawArc(
      Rect.fromCenter(
        center: Offset(w * 0.50, h * 0.27),
        width: w * 0.30,
        height: h * 0.22,
      ),
      math.pi * 0.92,
      math.pi * 1.16,
      true,
      Paint()..color = const Color(0xFF1C1C22),
    );

    // Eyes & warm reassuring smile
    final eyePaint = Paint()..color = const Color(0xFF1A1B1E);
    canvas.drawCircle(Offset(w * 0.445, h * 0.34), w * 0.017, eyePaint);
    canvas.drawCircle(Offset(w * 0.555, h * 0.34), w * 0.017, eyePaint);
    canvas.drawArc(
      Rect.fromCenter(
        center: Offset(w * 0.50, h * 0.405),
        width: w * 0.09,
        height: h * 0.045,
      ),
      0.15,
      math.pi - 0.3,
      false,
      Paint()
        ..color = const Color(0xFF8C493A)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.2
        ..strokeCap = StrokeCap.round,
    );

    // Animated signing forearms & hands!
    final wave = math.sin(phase * math.pi * 2);
    final leftHand = Offset(w * 0.38 + wave * 8, h * 0.72 - (phase * 14));
    final rightHand = Offset(w * 0.62 - wave * 8, h * 0.70 + (phase * 10));

    final armPaint = Paint()
      ..color = const Color(0xFFF3EFE6)
      ..strokeWidth = w * 0.085
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(Offset(w * 0.26, h * 0.68), leftHand, armPaint);
    canvas.drawLine(Offset(w * 0.74, h * 0.68), rightHand, armPaint);

    final handPaint = Paint()..color = const Color(0xFFE0AC85);
    final handStroke = Paint()
      ..color = highContrast
          ? CedalionColors.highContrastGold
          : const Color(0xFF9E6844)
      ..style = PaintingStyle.stroke
      ..strokeWidth = highContrast ? 2.2 : 1.0;

    for (final hand in [leftHand, rightHand]) {
      canvas.drawCircle(hand, w * 0.055, handPaint);
      canvas.drawCircle(hand, w * 0.055, handStroke);
      // Finger articulation hints
      canvas.drawLine(
        hand.translate(-3, -w * 0.04),
        hand.translate(-3, -w * 0.085),
        handStroke..strokeWidth = 2.0,
      );
      canvas.drawLine(
        hand.translate(3, -w * 0.04),
        hand.translate(4, -w * 0.08),
        handStroke,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _SigningAvatar3DPainter old) =>
      old.phase != phase || old.highContrast != highContrast;
}
