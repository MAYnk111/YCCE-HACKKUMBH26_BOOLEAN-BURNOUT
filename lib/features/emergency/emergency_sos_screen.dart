import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/providers/app_providers.dart';

class EmergencySosScreen extends ConsumerStatefulWidget {
  const EmergencySosScreen({super.key});

  @override
  ConsumerState<EmergencySosScreen> createState() => _EmergencySosScreenState();
}

class _EmergencySosScreenState extends ConsumerState<EmergencySosScreen> {
  bool _sosTriggered = false;

  void _triggerSos() {
    HapticFeedback.heavyImpact();
    setState(() => _sosTriggered = true);
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text(
          'Demo SOS Alert prepared for selected emergency contacts (no real dispatch in frontend demo).',
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final profile = ref.watch(userProfileProvider);
    final a11y = ref.watch(accessibilityProvider);

    return Scaffold(
      backgroundColor: _sosTriggered
          ? const Color(0xFF280E0E)
          : CedalionColors.darkBackground,
      appBar: AppBar(
        title: const Text('Emergency SOS'),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(18, 10, 18, 32),
        children: [
          CedalionCreamCard(
            color: CedalionColors.sosCardBg,
            borderColor: CedalionColors.emergencyRed.withValues(alpha: 0.45),
            padding: const EdgeInsets.all(20),
            child: Column(
              children: [
                const Icon(
                  Icons.emergency_share_rounded,
                  size: 56,
                  color: CedalionColors.emergencyRed,
                ),
                const SizedBox(height: 12),
                Text(
                  _sosTriggered
                      ? 'Visual & Haptic SOS Beacon Active (Demo)'
                      : 'Accessible Emergency Dispatch',
                  textAlign: TextAlign.center,
                  style: CedalionTypography.serifTitle(
                    fontSize: 22,
                    color: CedalionColors.textOnLight,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Automatically displays your Accessibility Mode (${a11y.mode.label}), Blood Group (${profile.bloodGroup}), and Allergies to responders without requiring voice calls.',
                  textAlign: TextAlign.center,
                  style: CedalionTypography.bodySans(
                    fontSize: 13.5,
                    color: CedalionColors.textOnLightMuted,
                  ),
                ),
                const SizedBox(height: 18),
                SizedBox(
                  width: double.infinity,
                  height: 54,
                  child: ElevatedButton.icon(
                    style: ElevatedButton.styleFrom(
                      backgroundColor: _sosTriggered
                          ? CedalionColors.primary
                          : CedalionColors.emergencyRed,
                    ),
                    onPressed: () {
                      if (_sosTriggered) {
                        setState(() => _sosTriggered = false);
                      } else {
                        _triggerSos();
                      }
                    },
                    icon: Icon(
                      _sosTriggered
                          ? Icons.stop_circle_outlined
                          : Icons.sos_rounded,
                    ),
                    label: Text(
                      _sosTriggered
                          ? 'Cancel Demo SOS Beacon'
                          : 'Trigger Accessible SOS Alert (Demo)',
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          CedalionCreamCard(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Responder Medical Card',
                  style: CedalionTypography.serifTitle(
                    fontSize: 18,
                    color: CedalionColors.textOnLight,
                  ),
                ),
                const SizedBox(height: 10),
                _Row(label: 'Patient', value: '${profile.name}, ${profile.age} yrs'),
                _Row(label: 'Blood Group', value: profile.bloodGroup),
                _Row(
                  label: 'Communication',
                  value: '${a11y.mode.label} (${a11y.signLanguageDialect})',
                ),
                _Row(label: 'Allergies', value: profile.allergies.join(', ')),
              ],
            ),
          ),
          const SizedBox(height: 16),
          Text(
            'Emergency Contacts',
            style: CedalionTypography.serifTitle(
              fontSize: 18,
              color: CedalionColors.cream,
            ),
          ),
          const SizedBox(height: 8),
          for (final ec in profile.emergencyContacts)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: CedalionCreamCard(
                padding: const EdgeInsets.all(14),
                child: Row(
                  children: [
                    const CircleAvatar(
                      backgroundColor: CedalionColors.primary,
                      child: Icon(Icons.person, color: CedalionColors.cream),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '${ec.name} (${ec.relation})',
                            style: CedalionTypography.bodySans(
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            ec.phone,
                            style: CedalionTypography.bodySans(
                              fontSize: 12.5,
                              color: CedalionColors.textOnLightMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                    CedalionStatusPill(
                      label: ec.notifyOnSos ? 'Notify Active' : 'Paused',
                      backgroundColor: ec.notifyOnSos
                          ? CedalionColors.primary
                          : CedalionColors.warmBeigePill,
                      foregroundColor: ec.notifyOnSos
                          ? CedalionColors.cream
                          : CedalionColors.textOnLight,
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

class _Row extends StatelessWidget {
  const _Row({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        children: [
          SizedBox(
            width: 112,
            child: Text(
              label,
              style: CedalionTypography.bodySans(
                fontSize: 12.5,
                color: CedalionColors.textOnLightMuted,
              ),
            ),
          ),
          Expanded(
            child: Text(
              value,
              style: CedalionTypography.bodySans(
                fontSize: 13.5,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
