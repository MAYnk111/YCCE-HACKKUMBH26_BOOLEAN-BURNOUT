import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/accessibility_settings.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final auth = ref.watch(authControllerProvider);
    final profile = ref.watch(userProfileProvider);
    final a11y = ref.watch(accessibilityProvider);

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(
        title: const Text('Profile & Accessibility'),
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_rounded),
          onPressed: () => context.pop(),
        ),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(18, 8, 18, 36),
        children: [
          // Shared-element hero profile header card
          CedalionCreamCard(
            padding: const EdgeInsets.all(18),
            child: Row(
              children: [
                Hero(
                  tag: 'cedalion-user-avatar',
                  child: Container(
                    width: 68,
                    height: 68,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      border: Border.all(
                        color: CedalionColors.primary,
                        width: 2,
                      ),
                    ),
                    child: ClipOval(
                      child: Image.asset(
                        'assets/avatars/patient_jivendra.jpg',
                        fit: BoxFit.cover,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 16),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        profile.name,
                        style: CedalionTypography.serifTitle(
                          fontSize: 22,
                          color: CedalionColors.textOnLight,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        '${profile.age} yrs • Blood Group ${profile.bloodGroup}',
                        style: CedalionTypography.bodySans(
                          fontSize: 13,
                          color: CedalionColors.textOnLightMuted,
                        ),
                      ),
                      const SizedBox(height: 8),
                      CedalionStatusPill(
                        label: 'Mode: ${a11y.mode.label}',
                        icon: Icons.accessibility_new_rounded,
                        backgroundColor: CedalionColors.primary,
                        foregroundColor: CedalionColors.cream,
                      ),
                    ],
                  ),
                ),
                IconButton(
                  tooltip: 'Edit personal information',
                  onPressed: () => _showEditPersonalSheet(context, ref),
                  icon: const Icon(
                    Icons.edit_outlined,
                    color: CedalionColors.primary,
                  ),
                ),
              ],
            ),
          ),

          const SizedBox(height: 18),

          // 1. Personal Information
          _SectionCard(
            title: 'Personal Information',
            icon: Icons.person_outline_rounded,
            children: [
              _InfoRow(label: 'Full Name', value: profile.name),
              _InfoRow(label: 'Phone', value: profile.phone),
              _InfoRow(label: 'Email', value: profile.email),
              _InfoRow(
                label: 'Known Allergies',
                value: profile.allergies.join(', '),
              ),
              _InfoRow(
                label: 'Conditions',
                value: profile.chronicConditions.join(', '),
              ),
            ],
          ),

          const SizedBox(height: 14),

          // 2. Accessibility Preferences
          _SectionCard(
            title: 'Accessibility Preferences',
            icon: Icons.accessibility_new_rounded,
            children: [
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('High-Contrast Surfaces'),
                subtitle: const Text('Boosts border & foreground legibility'),
                value: a11y.highContrast,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: (v) =>
                    ref.read(accessibilityProvider.notifier).setHighContrast(v),
              ),
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Reduced Motion'),
                subtitle: const Text('Minimizes parallax, slides & spring physics'),
                value: a11y.reducedMotion,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: (v) =>
                    ref.read(accessibilityProvider.notifier).setReducedMotion(v),
              ),
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Haptic & Visual Flash Alerts'),
                subtitle: const Text('Tactile & screen-flash cues for alerts'),
                value: a11y.hapticAlerts && a11y.visualFlashAlerts,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: (v) {
                  ref.read(accessibilityProvider.notifier).setHapticAlerts(v);
                  ref
                      .read(accessibilityProvider.notifier)
                      .setVisualFlashAlerts(v);
                },
              ),
              const SizedBox(height: 6),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Text(
                    'Text Size Scale',
                    style: TextStyle(
                      color: CedalionColors.cream,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  Text(
                    '${(a11y.fontScale * 100).round()}%',
                    style: const TextStyle(color: CedalionColors.goldAccent),
                  ),
                ],
              ),
              Slider(
                value: a11y.fontScale,
                min: 0.85,
                max: 1.40,
                divisions: 11,
                activeColor: CedalionColors.goldAccent,
                onChanged: (v) =>
                    ref.read(accessibilityProvider.notifier).setFontScale(v),
              ),
            ],
          ),

          const SizedBox(height: 14),

          // 3. Signing Avatar Preferences
          _SectionCard(
            title: 'Signing Avatar Preferences',
            icon: Icons.sign_language_rounded,
            children: [
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  for (final dialect in ['ISL', 'ASL', 'BSL'])
                    ChoiceChip(
                      label: Text(dialect),
                      selected: a11y.signLanguageDialect == dialect,
                      selectedColor: CedalionColors.primary,
                      onSelected: (_) => ref
                          .read(accessibilityProvider.notifier)
                          .setSignDialect(dialect),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              RadioGroup<SigningAvatarStyle>(
                groupValue: a11y.avatarStyle,
                onChanged: (v) {
                  if (v != null) {
                    ref.read(accessibilityProvider.notifier).setAvatarStyle(v);
                  }
                },
                child: Column(
                  children: [
                    for (final style in SigningAvatarStyle.values)
                      RadioListTile<SigningAvatarStyle>(
                        contentPadding: EdgeInsets.zero,
                        value: style,
                        activeColor: CedalionColors.goldAccent,
                        title: Text(style.label),
                        subtitle: Text(style.subtitle),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 6),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Text(
                    'Avatar Signing Speed',
                    style: TextStyle(
                      color: CedalionColors.cream,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  Text(
                    '${a11y.avatarSpeed.toStringAsFixed(2)}x',
                    style: const TextStyle(color: CedalionColors.goldAccent),
                  ),
                ],
              ),
              Slider(
                value: a11y.avatarSpeed,
                min: 0.75,
                max: 1.5,
                divisions: 3,
                activeColor: CedalionColors.goldAccent,
                onChanged: (v) =>
                    ref.read(accessibilityProvider.notifier).setAvatarSpeed(v),
              ),
            ],
          ),

          const SizedBox(height: 14),

          // 4. Emergency Contacts
          _SectionCard(
            title: 'Emergency Contacts',
            icon: Icons.contact_emergency_outlined,
            trailing: TextButton.icon(
              onPressed: () => _showAddEmergencyContact(context, ref),
              icon: const Icon(Icons.add, size: 18),
              label: const Text('Add'),
            ),
            children: [
              for (final ec in profile.emergencyContacts)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: const CircleAvatar(
                    backgroundColor: CedalionColors.primary,
                    child: Icon(Icons.phone_in_talk, color: CedalionColors.cream),
                  ),
                  title: Text('${ec.name} (${ec.relation})'),
                  subtitle: Text(ec.phone),
                  trailing: Switch.adaptive(
                    value: ec.notifyOnSos,
                    activeTrackColor: CedalionColors.emergencyRed,
                    onChanged: (_) => ref
                        .read(userProfileProvider.notifier)
                        .toggleEmergencyContactNotify(ec.id),
                  ),
                ),
            ],
          ),

          const SizedBox(height: 14),

          // 5. Privacy and Consent
          _SectionCard(
            title: 'Privacy & Consent',
            icon: Icons.verified_user_outlined,
            children: [
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Live AI Captions & Smart Memo'),
                subtitle: const Text(
                    'Process consultation transcripts for accessible summaries'),
                value: profile.consentAiCaptions,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: (v) => ref
                    .read(userProfileProvider.notifier)
                    .toggleConsent(aiCaptions: v),
              ),
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Family Tree Consent Visibility'),
                subtitle: const Text(
                    'Share consented conditions with selected doctors only'),
                value: profile.consentFamilyShare,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: (v) => ref
                    .read(userProfileProvider.notifier)
                    .toggleConsent(familyShare: v),
              ),
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Supabase Cloud Sync'),
                subtitle: Text('Connected as ${auth.email} (${auth.role.dbValue})'),
                value: true,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: null,
              ),
            ],
          ),

          const SizedBox(height: 14),

          // 6. Appearance Settings
          _SectionCard(
            title: 'Appearance Settings',
            icon: Icons.palette_outlined,
            children: [
              SwitchListTile.adaptive(
                contentPadding: EdgeInsets.zero,
                title: const Text('Warm Forest Heritage Palette'),
                subtitle: const Text(
                    'Deep forest green (#123D32) & warm cream cards'),
                value: a11y.warmTheme,
                activeTrackColor: CedalionColors.goldAccent,
                onChanged: (v) =>
                    ref.read(accessibilityProvider.notifier).setWarmTheme(v),
              ),
            ],
          ),

          const SizedBox(height: 14),

          // 7. Account Settings & 8. Logout
          _SectionCard(
            title: 'Account Settings',
            icon: Icons.manage_accounts_outlined,
            children: [
              _InfoRow(
                label: 'Backend',
                value: 'Supabase Auth, Postgres, Realtime & Storage',
              ),
              _InfoRow(
                label: 'Sign Kit WebView Bridge',
                value: 'Ready (FastAPI / WebSocket configurable)',
              ),
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    foregroundColor: CedalionColors.emergencyRed,
                    side: const BorderSide(color: CedalionColors.emergencyRed),
                  ),
                  icon: const Icon(Icons.logout_rounded),
                  label: const Text('Sign Out'),
                  onPressed: () async {
                    final confirm = await showDialog<bool>(
                      context: context,
                      builder: (dCtx) => AlertDialog(
                        backgroundColor: CedalionColors.darkSurface,
                        title: const Text('Sign out?'),
                        content: const Text(
                          'End your authenticated Supabase session on this device?',
                        ),
                        actions: [
                          TextButton(
                            onPressed: () => Navigator.pop(dCtx, false),
                            child: const Text('Cancel'),
                          ),
                          ElevatedButton(
                            style: ElevatedButton.styleFrom(
                              backgroundColor: CedalionColors.emergencyRed,
                            ),
                            onPressed: () => Navigator.pop(dCtx, true),
                            child: const Text('Sign Out'),
                          ),
                        ],
                      ),
                    );
                    if (confirm == true && context.mounted) {
                      await ref
                          .read(authControllerProvider.notifier)
                          .signOut();
                    }
                  },
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  void _showEditPersonalSheet(BuildContext context, WidgetRef ref) {
    final profile = ref.read(userProfileProvider);
    final nameCtrl = TextEditingController(text: profile.name);
    final phoneCtrl = TextEditingController(text: profile.phone);
    final bloodCtrl = TextEditingController(text: profile.bloodGroup);

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          14,
          20,
          MediaQuery.of(ctx).viewInsets.bottom + 24,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Edit Personal Info',
              style: CedalionTypography.serifTitle(
                fontSize: 20,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: nameCtrl,
              decoration: const InputDecoration(labelText: 'Full Name'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: phoneCtrl,
              decoration: const InputDecoration(labelText: 'Phone Number'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: bloodCtrl,
              decoration: const InputDecoration(labelText: 'Blood Group'),
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () {
                  ref.read(userProfileProvider.notifier).updatePersonalInfo(
                        name: nameCtrl.text.trim(),
                        phone: phoneCtrl.text.trim(),
                        bloodGroup: bloodCtrl.text.trim(),
                      );
                  Navigator.pop(ctx);
                },
                child: const Text('Save Changes'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _showAddEmergencyContact(BuildContext context, WidgetRef ref) {
    final nameCtrl = TextEditingController();
    final relationCtrl = TextEditingController();
    final phoneCtrl = TextEditingController();

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          14,
          20,
          MediaQuery.of(ctx).viewInsets.bottom + 24,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Add Emergency Contact',
              style: CedalionTypography.serifTitle(
                fontSize: 20,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: nameCtrl,
              decoration: const InputDecoration(labelText: 'Contact Name'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: relationCtrl,
              decoration: const InputDecoration(labelText: 'Relationship'),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: phoneCtrl,
              keyboardType: TextInputType.phone,
              decoration: const InputDecoration(labelText: 'Phone Number'),
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () {
                  if (nameCtrl.text.trim().isEmpty) return;
                  ref.read(userProfileProvider.notifier).addEmergencyContact(
                        name: nameCtrl.text.trim(),
                        relation: relationCtrl.text.trim().isEmpty
                            ? 'Caregiver'
                            : relationCtrl.text.trim(),
                        phone: phoneCtrl.text.trim().isEmpty
                            ? '+91 90000 00000'
                            : phoneCtrl.text.trim(),
                      );
                  Navigator.pop(ctx);
                },
                child: const Text('Save Emergency Contact'),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionCard extends StatelessWidget {
  const _SectionCard({
    required this.title,
    required this.icon,
    required this.children,
    this.trailing,
  });

  final String title;
  final IconData icon;
  final List<Widget> children;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurface,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: CedalionColors.darkBorder),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, color: CedalionColors.goldAccent, size: 20),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  title,
                  style: CedalionTypography.serifTitle(
                    fontSize: 18,
                    color: CedalionColors.cream,
                  ),
                ),
              ),
              ?trailing,
            ],
          ),
          const Divider(height: 20),
          ...children,
        ],
      ),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 112,
            child: Text(
              label,
              style: const TextStyle(
                color: CedalionColors.textOnDarkMuted,
                fontSize: 12.5,
              ),
            ),
          ),
          Expanded(
            child: Text(
              value,
              style: const TextStyle(
                color: CedalionColors.cream,
                fontSize: 13.5,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
