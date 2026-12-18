import 'package:flutter/material.dart';
import 'cedalion_colors.dart';
import 'cedalion_typography.dart';

/// App-wide ThemeData generator driven by accessibility preferences.
abstract final class CedalionTheme {
  static ThemeData build({
    bool highContrast = false,
    double fontScale = 1.0,
    bool warmTheme = true,
  }) {
    final bg = highContrast
        ? CedalionColors.highContrastDarkBg
        : (warmTheme ? CedalionColors.darkBackground : const Color(0xFF0E1418));
    final card = highContrast
        ? CedalionColors.highContrastCard
        : CedalionColors.cardSurface;
    final gold = highContrast
        ? CedalionColors.highContrastGold
        : CedalionColors.goldAccent;

    final textTheme = CedalionTypography.buildTextTheme(
      highContrast: highContrast,
      fontScale: fontScale,
    );

    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      scaffoldBackgroundColor: bg,
      primaryColor: CedalionColors.primary,
      colorScheme: ColorScheme.dark(
        primary: CedalionColors.primary,
        onPrimary: CedalionColors.cream,
        secondary: gold,
        onSecondary: CedalionColors.textOnLight,
        tertiary: CedalionColors.sage,
        surface: CedalionColors.darkSurface,
        onSurface: CedalionColors.textOnDark,
        error: CedalionColors.emergencyRed,
        onError: Colors.white,
        surfaceContainerHighest: card,
      ),
      textTheme: textTheme,
      cardTheme: CardThemeData(
        color: card,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: BorderSide(
            color: highContrast ? gold : CedalionColors.lightCardBorder,
            width: highContrast ? 1.5 : 1.0,
          ),
        ),
        margin: EdgeInsets.zero,
      ),
      appBarTheme: AppBarTheme(
        backgroundColor: Colors.transparent,
        elevation: 0,
        scrolledUnderElevation: 0,
        foregroundColor: CedalionColors.cream,
        titleTextStyle: textTheme.headlineSmall,
      ),
      elevatedButtonTheme: ElevatedButtonThemeData(
        style: ElevatedButton.styleFrom(
          backgroundColor: CedalionColors.primary,
          foregroundColor: CedalionColors.cream,
          minimumSize: const Size(48, 48),
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          textStyle: textTheme.labelLarge,
        ),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: CedalionColors.cream,
          minimumSize: const Size(48, 48),
          side: BorderSide(color: gold.withValues(alpha: 0.45)),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
        ),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        fillColor: CedalionColors.darkSurfaceElevated,
        hintStyle: textTheme.bodyMedium,
        contentPadding:
            const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: CedalionColors.darkBorder),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: CedalionColors.darkBorder),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide(color: gold, width: 1.4),
        ),
      ),
      dividerTheme: const DividerThemeData(
        color: CedalionColors.darkBorder,
        thickness: 1,
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: CedalionColors.primary,
        contentTextStyle: textTheme.bodyMedium?.copyWith(
          color: CedalionColors.cream,
        ),
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: CedalionColors.goldBorderSubtle),
        ),
      ),
    );
  }
}
