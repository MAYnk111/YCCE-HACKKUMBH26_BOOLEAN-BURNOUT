import 'package:flutter/material.dart';

/// Core color palette for Cedalion — "Healthcare Without Barriers."
/// Derived directly from the approved vintage-botanical healthcare design system.
abstract final class CedalionColors {
  // Primary brand & surface tokens
  static const Color primary = Color(0xFF123D32);
  static const Color primaryDeep = Color(0xFF0B2921);
  static const Color darkBackground = Color(0xFF101C17);
  static const Color darkSurface = Color(0xFF16251F);
  static const Color darkSurfaceElevated = Color(0xFF1D3028);
  static const Color navBarSurface = Color(0xFF0D1713);

  // Warm card & cream tokens
  static const Color cardSurface = Color(0xFFF3DFC3);
  static const Color cardSurfaceSoft = Color(0xFFF5E9D6);
  static const Color cream = Color(0xFFF7F5EF);
  static const Color warmBeigePill = Color(0xFFE7D3B4);

  // Accents
  static const Color goldAccent = Color(0xFFE5B875);
  static const Color goldMuted = Color(0xFFC89B54);
  static const Color sage = Color(0xFF8CA58E);
  static const Color botanicalGreen = Color(0xFF4E9A74);
  static const Color terracotta = Color(0xFFC76D4B);

  // Semantic & emergency tokens
  static const Color emergencyRed = Color(0xFFD64040);
  static const Color sosCardBg = Color(0xFFF9D7D0);
  static const Color successGreen = Color(0xFF2E7D5B);
  static const Color warningAmber = Color(0xFFD99338);
  static const Color infoTeal = Color(0xFF3A7D7C);

  // Ink / Text tokens
  static const Color textOnDark = Color(0xFFF7F5EF);
  static const Color textOnDarkMuted = Color(0xFFB5C0B8);
  static const Color textOnLight = Color(0xFF12261F);
  static const Color textOnLightMuted = Color(0xFF4C5F56);

  // Borders & subtle dividers
  static const Color darkBorder = Color(0xFF273C33);
  static const Color goldBorderSubtle = Color(0x33E5B875);
  static const Color lightCardBorder = Color(0x26123D32);

  // High-contrast accessibility overrides
  static const Color highContrastDarkBg = Color(0xFF050907);
  static const Color highContrastCard = Color(0xFFFFF8EC);
  static const Color highContrastGold = Color(0xFFFFD07B);
}
