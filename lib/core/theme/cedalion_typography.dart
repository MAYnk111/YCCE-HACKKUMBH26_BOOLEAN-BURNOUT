import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';
import 'cedalion_colors.dart';

/// Typography pairing: classic editorial serif headings with clean, high-legibility
/// sans-serif body and UI text.
abstract final class CedalionTypography {
  static TextTheme buildTextTheme({
    required bool highContrast,
    required double fontScale,
  }) {
    final Color primaryText =
        highContrast ? Colors.white : CedalionColors.textOnDark;
    final Color secondaryText =
        highContrast ? const Color(0xFFE0E8E2) : CedalionColors.textOnDarkMuted;

    double s(double size) => size * fontScale;

    return TextTheme(
      displayLarge: GoogleFonts.playfairDisplay(
        fontSize: s(32),
        fontWeight: FontWeight.w600,
        letterSpacing: -0.4,
        height: 1.15,
        color: primaryText,
      ),
      displayMedium: GoogleFonts.playfairDisplay(
        fontSize: s(28),
        fontWeight: FontWeight.w600,
        letterSpacing: -0.3,
        height: 1.18,
        color: primaryText,
      ),
      headlineMedium: GoogleFonts.playfairDisplay(
        fontSize: s(24),
        fontWeight: FontWeight.w600,
        height: 1.22,
        color: primaryText,
      ),
      headlineSmall: GoogleFonts.playfairDisplay(
        fontSize: s(20),
        fontWeight: FontWeight.w600,
        height: 1.25,
        color: primaryText,
      ),
      titleLarge: GoogleFonts.plusJakartaSans(
        fontSize: s(18),
        fontWeight: FontWeight.w700,
        height: 1.3,
        color: primaryText,
      ),
      titleMedium: GoogleFonts.plusJakartaSans(
        fontSize: s(15),
        fontWeight: FontWeight.w700,
        height: 1.3,
        color: primaryText,
      ),
      titleSmall: GoogleFonts.plusJakartaSans(
        fontSize: s(13),
        fontWeight: FontWeight.w600,
        height: 1.3,
        color: primaryText,
      ),
      bodyLarge: GoogleFonts.plusJakartaSans(
        fontSize: s(15),
        fontWeight: FontWeight.w400,
        height: 1.45,
        color: primaryText,
      ),
      bodyMedium: GoogleFonts.plusJakartaSans(
        fontSize: s(13.5),
        fontWeight: FontWeight.w400,
        height: 1.45,
        color: secondaryText,
      ),
      bodySmall: GoogleFonts.plusJakartaSans(
        fontSize: s(12),
        fontWeight: FontWeight.w500,
        height: 1.35,
        color: secondaryText,
      ),
      labelLarge: GoogleFonts.plusJakartaSans(
        fontSize: s(13.5),
        fontWeight: FontWeight.w700,
        letterSpacing: 0.1,
        color: primaryText,
      ),
      labelMedium: GoogleFonts.plusJakartaSans(
        fontSize: s(11.5),
        fontWeight: FontWeight.w600,
        letterSpacing: 0.2,
        color: secondaryText,
      ),
      labelSmall: GoogleFonts.plusJakartaSans(
        fontSize: s(10.5),
        fontWeight: FontWeight.w600,
        letterSpacing: 0.3,
        color: secondaryText,
      ),
    );
  }

  static TextStyle serifTitle({
    double fontSize = 24,
    Color color = CedalionColors.textOnDark,
    FontWeight fontWeight = FontWeight.w600,
  }) {
    return GoogleFonts.playfairDisplay(
      fontSize: fontSize,
      fontWeight: fontWeight,
      color: color,
      height: 1.2,
    );
  }

  static TextStyle bodySans({
    double fontSize = 14,
    Color color = CedalionColors.textOnLight,
    FontWeight fontWeight = FontWeight.w500,
    double height = 1.35,
  }) {
    return GoogleFonts.plusJakartaSans(
      fontSize: fontSize,
      fontWeight: fontWeight,
      color: color,
      height: height,
    );
  }
}
