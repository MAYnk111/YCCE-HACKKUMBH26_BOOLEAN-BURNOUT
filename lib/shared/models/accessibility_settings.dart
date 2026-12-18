enum AccessibilityMode {
  standard('Standard', 'Voice & video without sign translation'),
  deaf('Deaf', 'Live captions + 3D signing avatar'),
  speechImpaired('Speech Impaired', 'Sign/text input → synthesized doctor audio'),
  combined('Deaf + Speech', 'Two-way ISL/ASL sign translation + captions'),
  custom('Custom', 'Tailored sensory, contrast & avatar settings');

  const AccessibilityMode(this.label, this.description);
  final String label;
  final String description;
}

enum SigningAvatarStyle {
  clinicalGuide('Dr. Ayaan (3D Clinical)', 'Expressive coat & crisp hand clarity'),
  warmInterpreter('Maya (3D Interpreter)', 'Warm studio lighting & slower pacing'),
  highContrast('High-Contrast Signer', 'Dark backdrop & luminous hand outlines');

  const SigningAvatarStyle(this.label, this.subtitle);
  final String label;
  final String subtitle;
}

class AccessibilitySettings {
  const AccessibilitySettings({
    this.mode = AccessibilityMode.combined,
    this.highContrast = false,
    this.fontScale = 1.0,
    this.reducedMotion = false,
    this.hapticAlerts = true,
    this.visualFlashAlerts = true,
    this.liveCaptionsEnabled = true,
    this.avatarSpeed = 1.0,
    this.avatarStyle = SigningAvatarStyle.clinicalGuide,
    this.signLanguageDialect = 'ISL',
    this.warmTheme = true,
  });

  final AccessibilityMode mode;
  final bool highContrast;
  final double fontScale;
  final bool reducedMotion;
  final bool hapticAlerts;
  final bool visualFlashAlerts;
  final bool liveCaptionsEnabled;
  final double avatarSpeed;
  final SigningAvatarStyle avatarStyle;
  final String signLanguageDialect;
  final bool warmTheme;

  AccessibilitySettings copyWith({
    AccessibilityMode? mode,
    bool? highContrast,
    double? fontScale,
    bool? reducedMotion,
    bool? hapticAlerts,
    bool? visualFlashAlerts,
    bool? liveCaptionsEnabled,
    double? avatarSpeed,
    SigningAvatarStyle? avatarStyle,
    String? signLanguageDialect,
    bool? warmTheme,
  }) {
    return AccessibilitySettings(
      mode: mode ?? this.mode,
      highContrast: highContrast ?? this.highContrast,
      fontScale: fontScale ?? this.fontScale,
      reducedMotion: reducedMotion ?? this.reducedMotion,
      hapticAlerts: hapticAlerts ?? this.hapticAlerts,
      visualFlashAlerts: visualFlashAlerts ?? this.visualFlashAlerts,
      liveCaptionsEnabled: liveCaptionsEnabled ?? this.liveCaptionsEnabled,
      avatarSpeed: avatarSpeed ?? this.avatarSpeed,
      avatarStyle: avatarStyle ?? this.avatarStyle,
      signLanguageDialect: signLanguageDialect ?? this.signLanguageDialect,
      warmTheme: warmTheme ?? this.warmTheme,
    );
  }
}
