import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_avatars.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/accessibility_settings.dart';
import '../../shared/models/care_task.dart';
import '../../shared/models/doctor.dart';
import '../../shared/providers/app_providers.dart';

class LiveConsultationScreen extends ConsumerStatefulWidget {
  const LiveConsultationScreen({super.key});

  @override
  ConsumerState<LiveConsultationScreen> createState() =>
      _LiveConsultationScreenState();
}

class _LiveConsultationScreenState
    extends ConsumerState<LiveConsultationScreen> {
  bool _micMuted = false;
  bool _cameraOff = false;
  bool _avatarAudioMuted = true;
  bool _isFullscreenDoctor = false;
  bool _useAnimatedVectorAvatar = false;
  bool _isReplaying = false;
  int _elapsedSeconds = 272; // 04:32 matching approved reference
  Timer? _callTimer;
  final TextEditingController _signInputController = TextEditingController();

  @override
  void initState() {
    super.initState();
    ref
        .read(webRtcServiceProvider)
        .connectSession(consultationRoomId: 'cedalion-demo-room-04');
    _callTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _elapsedSeconds++);
    });
  }

  @override
  void dispose() {
    _callTimer?.cancel();
    _signInputController.dispose();
    super.dispose();
  }

  String _formatElapsed() {
    final m = (_elapsedSeconds ~/ 60).toString().padLeft(2, '0');
    final s = (_elapsedSeconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  Future<void> _replayAvatar() async {
    final speed = ref.read(accessibilityProvider).avatarSpeed;
    setState(() => _isReplaying = true);
    await ref.read(signAiServiceProvider).replayLastUtterance(
          speedMultiplier: speed,
        );
    if (mounted) setState(() => _isReplaying = false);
  }

  void _openSmartMemoQuickCapture() {
    final noteCtrl = TextEditingController(
      text: 'Continue warm hydration & log abdominal pain before dinner.',
    );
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
              'Smart Care Memo (Demo)',
              style: CedalionTypography.serifTitle(
                fontSize: 20,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 6),
            const Text(
              'Save a quick AI-extracted action note straight to your Care Board.',
              style: TextStyle(color: CedalionColors.textOnDarkMuted),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: noteCtrl,
              maxLines: 3,
              decoration: const InputDecoration(
                labelText: 'Memo Note',
              ),
            ),
            const SizedBox(height: 14),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton.icon(
                onPressed: () {
                  ref.read(careBoardProvider.notifier).addCustomTask(
                        title: 'Smart Memo Instruction',
                        description: noteCtrl.text.trim(),
                        type: CareTaskType.doctorInstruction,
                        source: CareTaskSource.aiExtracted,
                      );
                  Navigator.pop(ctx);
                  ScaffoldMessenger.of(context).showSnackBar(
                    const SnackBar(
                      content: Text('Added AI-Extracted Memo to Care Board'),
                    ),
                  );
                },
                icon: const Icon(Icons.add_task_rounded),
                label: const Text('Send to Care Board'),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _openCorrectionDialog(TranscriptEntry entry) {
    final ctrl = TextEditingController(text: entry.text);
    showDialog<void>(
      context: context,
      builder: (dCtx) => AlertDialog(
        backgroundColor: CedalionColors.darkSurface,
        title: const Text('Correct Sign Translation'),
        content: TextField(
          controller: ctrl,
          maxLines: 3,
          decoration: const InputDecoration(
            labelText: 'Patient intended meaning',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dCtx),
            child: const Text('Cancel'),
          ),
          ElevatedButton(
            onPressed: () {
              final text = ctrl.text.trim();
              if (text.isNotEmpty) {
                ref
                    .read(liveTranscriptProvider.notifier)
                    .correctEntry(entry.id, text);
                ref.read(signAiServiceProvider).confirmTranscriptCorrection(
                      entryId: entry.id,
                      correctedText: text,
                    );
              }
              Navigator.pop(dCtx);
            },
            child: const Text('Save & Confirm'),
          ),
        ],
      ),
    );
  }

  void _openAccessibilityModeMenu() {
    final a11y = ref.read(accessibilityProvider);
    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Padding(
        padding: const EdgeInsets.fromLTRB(20, 14, 20, 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Consultation Accessibility',
              style: CedalionTypography.serifTitle(
                fontSize: 20,
                color: CedalionColors.cream,
              ),
            ),
            const SizedBox(height: 10),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final mode in AccessibilityMode.values)
                  ChoiceChip(
                    label: Text(mode.label),
                    selected: a11y.mode == mode,
                    selectedColor: CedalionColors.primary,
                    onSelected: (_) {
                      ref.read(accessibilityProvider.notifier).setMode(mode);
                      Navigator.pop(ctx);
                    },
                  ),
              ],
            ),
            const SizedBox(height: 14),
            SwitchListTile.adaptive(
              contentPadding: EdgeInsets.zero,
              title: const Text('Live Captions Banner'),
              value: a11y.liveCaptionsEnabled,
              activeTrackColor: CedalionColors.goldAccent,
              onChanged: (v) {
                ref.read(accessibilityProvider.notifier).setLiveCaptions(v);
                Navigator.pop(ctx);
              },
            ),
            SwitchListTile.adaptive(
              contentPadding: EdgeInsets.zero,
              title: const Text('Interactive Procedural 3D Signer'),
              subtitle: const Text('Toggle live vector avatar animation vs studio view'),
              value: _useAnimatedVectorAvatar,
              activeTrackColor: CedalionColors.goldAccent,
              onChanged: (v) {
                setState(() => _useAnimatedVectorAvatar = v);
                Navigator.pop(ctx);
              },
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final a11y = ref.watch(accessibilityProvider);
    final transcript = ref.watch(liveTranscriptProvider);
    final latestEntry = transcript.isNotEmpty ? transcript.last : null;
    final showAvatarPane = a11y.mode != AccessibilityMode.standard;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        child: Column(
          children: [
            // Top bar matching Reference Screen 2
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
              child: Row(
                children: [
                  IconButton(
                    tooltip: 'Back',
                    icon: const Icon(Icons.arrow_back_rounded,
                        color: CedalionColors.cream),
                    onPressed: () => context.pop(),
                  ),
                  Expanded(
                    child: Column(
                      children: [
                        Text(
                          'Consultation',
                          style: CedalionTypography.serifTitle(
                            fontSize: 22,
                            color: CedalionColors.cream,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Row(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            Container(
                              width: 7,
                              height: 7,
                              decoration: const BoxDecoration(
                                color: Color(0xFF4AD27C),
                                shape: BoxShape.circle,
                              ),
                            ),
                            const SizedBox(width: 6),
                            Flexible(
                              child: Text(
                                'Live • ${_formatElapsed()} • Demo WebRTC',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: CedalionColors.textOnDarkMuted,
                                  fontSize: 11.5,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Toggle fullscreen video',
                    icon: Icon(
                      _isFullscreenDoctor
                          ? Icons.fullscreen_exit_rounded
                          : Icons.fullscreen_rounded,
                      color: CedalionColors.cream,
                    ),
                    onPressed: () => setState(
                        () => _isFullscreenDoctor = !_isFullscreenDoctor),
                  ),
                ],
              ),
            ),

            // Doctor Video Viewport
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(20),
                child: SizedBox(
                  height: _isFullscreenDoctor ? 270 : 185,
                  width: double.infinity,
                  child: Stack(
                    fit: StackFit.expand,
                    children: [
                      Image.asset(
                        'assets/avatars/doctor_arjun.jpg',
                        fit: BoxFit.cover,
                        alignment: Alignment.topCenter,
                      ),
                      Positioned(
                        left: 10,
                        top: 10,
                        child: CedalionStatusPill(
                          label: 'Dr. Arjun Mehta',
                          backgroundColor: Colors.black.withValues(alpha: 0.58),
                          foregroundColor: CedalionColors.cream,
                        ),
                      ),
                      if (a11y.liveCaptionsEnabled && latestEntry != null)
                        Positioned(
                          left: 10,
                          right: 10,
                          bottom: 10,
                          child: Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 12,
                              vertical: 7,
                            ),
                            decoration: BoxDecoration(
                              color: Colors.black.withValues(alpha: 0.72),
                              borderRadius: BorderRadius.circular(12),
                              border: Border.all(
                                color: CedalionColors.goldBorderSubtle,
                              ),
                            ),
                            child: Text(
                              latestEntry.text,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              textAlign: TextAlign.center,
                              style: const TextStyle(
                                color: CedalionColors.cream,
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Patient Camera Preview + Dedicated 3D Signing Avatar Viewport
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: SizedBox(
                height: 142,
                child: Row(
                  children: [
                    // Patient camera
                    Expanded(
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(18),
                        child: Stack(
                          fit: StackFit.expand,
                          children: [
                            if (_cameraOff)
                              Container(
                                color: CedalionColors.darkSurface,
                                child: const Center(
                                  child: Icon(
                                    Icons.videocam_off_rounded,
                                    color: CedalionColors.textOnDarkMuted,
                                    size: 32,
                                  ),
                                ),
                              )
                            else
                              Image.asset(
                                'assets/avatars/patient_jivendra.jpg',
                                fit: BoxFit.cover,
                                alignment: Alignment.topCenter,
                              ),
                            // Sign tracking corner scan indicator
                            Positioned(
                              left: 8,
                              top: 8,
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 6,
                                  vertical: 3,
                                ),
                                decoration: BoxDecoration(
                                  color: Colors.black.withValues(alpha: 0.52),
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: const [
                                    Icon(
                                      Icons.center_focus_weak_rounded,
                                      color: CedalionColors.goldAccent,
                                      size: 14,
                                    ),
                                    SizedBox(width: 4),
                                    Text(
                                      'You',
                                      style: TextStyle(
                                        color: CedalionColors.cream,
                                        fontSize: 10.5,
                                        fontWeight: FontWeight.w600,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (showAvatarPane) ...[
                      const SizedBox(width: 10),
                      // Dedicated 3D Signing Avatar Viewport
                      Expanded(
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(18),
                          child: Stack(
                            fit: StackFit.expand,
                            children: [
                              if (_useAnimatedVectorAvatar || _isReplaying)
                                AnimatedSigningAvatarCanvas(
                                  speedMultiplier: a11y.avatarSpeed,
                                  isSigning: true,
                                  highContrast: a11y.highContrast,
                                  reducedMotion: a11y.reducedMotion,
                                  dialectLabel: a11y.signLanguageDialect,
                                )
                              else
                                Image.asset(
                                  'assets/avatars/signing_avatar_3d.jpg',
                                  fit: BoxFit.cover,
                                  alignment: Alignment.topCenter,
                                ),
                              Positioned(
                                left: 8,
                                top: 8,
                                child: InkWell(
                                  onTap: () {
                                    final speeds = [0.75, 1.0, 1.25, 1.5];
                                    final nextIdx =
                                        (speeds.indexOf(a11y.avatarSpeed) + 1) %
                                            speeds.length;
                                    ref
                                        .read(accessibilityProvider.notifier)
                                        .setAvatarSpeed(speeds[nextIdx]);
                                  },
                                  child: Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 7,
                                      vertical: 3,
                                    ),
                                    decoration: BoxDecoration(
                                      color:
                                          Colors.black.withValues(alpha: 0.56),
                                      borderRadius: BorderRadius.circular(10),
                                    ),
                                    child: Text(
                                      '${a11y.signLanguageDialect} ${a11y.avatarSpeed}x',
                                      style: const TextStyle(
                                        color: CedalionColors.goldAccent,
                                        fontSize: 10.5,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                              Positioned(
                                right: 8,
                                bottom: 8,
                                child: InkWell(
                                  onTap: () => setState(() =>
                                      _avatarAudioMuted = !_avatarAudioMuted),
                                  child: Container(
                                    width: 28,
                                    height: 28,
                                    decoration: BoxDecoration(
                                      color:
                                          Colors.black.withValues(alpha: 0.65),
                                      shape: BoxShape.circle,
                                    ),
                                    child: Icon(
                                      _avatarAudioMuted
                                          ? Icons.volume_off_rounded
                                          : Icons.volume_up_rounded,
                                      size: 15,
                                      color: CedalionColors.cream,
                                    ),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Quick Action Row: Live Transcript | Memo | Pain Map | Replay
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: Row(
                children: [
                  _ConsultActionTile(
                    icon: Icons.subtitles_outlined,
                    label: 'Live Transcript',
                    isActive: true,
                    onTap: () {
                      ref
                          .read(accessibilityProvider.notifier)
                          .setLiveCaptions(!a11y.liveCaptionsEnabled);
                    },
                  ),
                  const SizedBox(width: 8),
                  _ConsultActionTile(
                    icon: Icons.edit_note_rounded,
                    label: 'Memo',
                    onTap: _openSmartMemoQuickCapture,
                  ),
                  const SizedBox(width: 8),
                  _ConsultActionTile(
                    icon: Icons.location_on_outlined,
                    label: 'Pain Map',
                    onTap: () => context.push('/pain-map'),
                  ),
                  const SizedBox(width: 8),
                  _ConsultActionTile(
                    icon: _isReplaying
                        ? Icons.sync_rounded
                        : Icons.replay_rounded,
                    label: _isReplaying ? 'Signing...' : 'Replay',
                    onTap: _replayAvatar,
                  ),
                ],
              ),
            ),

            const SizedBox(height: 8),

            // Live Transcript Stream with Translation Confidence + Patient Confirmation
            Expanded(
              child: Container(
                margin: const EdgeInsets.symmetric(horizontal: 14),
                padding: const EdgeInsets.fromLTRB(10, 8, 10, 6),
                decoration: BoxDecoration(
                  color: CedalionColors.darkSurface,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: CedalionColors.darkBorder),
                ),
                child: Column(
                  children: [
                    Expanded(
                      child: ListView.separated(
                        itemCount: transcript.length,
                        separatorBuilder: (_, _) => const Divider(height: 14),
                        itemBuilder: (_, idx) {
                          final entry = transcript[idx];
                          final confPct = (entry.confidence * 100).round();
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Icon(
                                    entry.isDoctor
                                        ? Icons.medical_information_outlined
                                        : Icons.sign_language_rounded,
                                    size: 16,
                                    color: entry.isDoctor
                                        ? CedalionColors.goldAccent
                                        : CedalionColors.botanicalGreen,
                                  ),
                                  const SizedBox(width: 6),
                                  Expanded(
                                    child: Text(
                                      entry.speakerLabel,
                                      style: TextStyle(
                                        color: entry.isDoctor
                                            ? CedalionColors.textOnDarkMuted
                                            : CedalionColors.botanicalGreen,
                                        fontSize: 11.5,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ),
                                  Text(
                                    '$confPct% conf • ${entry.timestampLabel}',
                                    style: const TextStyle(
                                      color: CedalionColors.textOnDarkMuted,
                                      fontSize: 10.5,
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 4),
                              Text(
                                entry.text,
                                style: const TextStyle(
                                  color: CedalionColors.cream,
                                  fontSize: 13.5,
                                  height: 1.35,
                                ),
                              ),
                              if (!entry.isDoctor) ...[
                                const SizedBox(height: 6),
                                Wrap(
                                  spacing: 8,
                                  runSpacing: 6,
                                  crossAxisAlignment: WrapCrossAlignment.center,
                                  children: [
                                    if (entry.isConfirmedByPatient)
                                      const CedalionStatusPill(
                                        label: 'Confirmed by Patient',
                                        icon: Icons.verified_rounded,
                                      )
                                    else
                                      InkWell(
                                        onTap: () => ref
                                            .read(
                                                liveTranscriptProvider.notifier)
                                            .confirmEntry(entry.id),
                                        child: const CedalionStatusPill(
                                          label: 'Confirm ✓',
                                          backgroundColor:
                                              CedalionColors.primary,
                                          foregroundColor: CedalionColors.cream,
                                        ),
                                      ),
                                    InkWell(
                                      onTap: () =>
                                          _openCorrectionDialog(entry),
                                      child: const CedalionStatusPill(
                                        label: 'Correct',
                                        icon: Icons.edit_outlined,
                                      ),
                                    ),
                                  ],
                                ),
                              ],
                            ],
                          );
                        },
                      ),
                    ),
                    // Quick demo ISL/Text input bar
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _signInputController,
                            style: const TextStyle(fontSize: 13),
                            decoration: const InputDecoration(
                              isDense: true,
                              contentPadding: EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 9,
                              ),
                              hintText: 'Simulate ISL sign / type to doctor...',
                            ),
                          ),
                        ),
                        const SizedBox(width: 6),
                        IconButton(
                          tooltip: 'Send translated message',
                          style: IconButton.styleFrom(
                            backgroundColor: CedalionColors.primary,
                          ),
                          icon: const Icon(Icons.send_rounded,
                              size: 18, color: CedalionColors.cream),
                          onPressed: () {
                            final msg = _signInputController.text.trim();
                            if (msg.isEmpty) return;
                            ref
                                .read(liveTranscriptProvider.notifier)
                                .addPatientSignMessage(msg);
                            _signInputController.clear();
                          },
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),

            // Call Controls Bar matching Reference Screen 2
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 10, 18, 10),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  _CallCircleButton(
                    icon: _micMuted ? Icons.mic_off_rounded : Icons.mic_rounded,
                    isOff: _micMuted,
                    label: _micMuted ? 'Unmute microphone' : 'Mute microphone',
                    onTap: () {
                      setState(() => _micMuted = !_micMuted);
                      ref
                          .read(webRtcServiceProvider)
                          .setMicrophoneEnabled(!_micMuted);
                    },
                  ),
                  _CallCircleButton(
                    icon: _cameraOff
                        ? Icons.videocam_off_rounded
                        : Icons.videocam_rounded,
                    isOff: _cameraOff,
                    label: _cameraOff ? 'Enable camera' : 'Disable camera',
                    onTap: () {
                      setState(() => _cameraOff = !_cameraOff);
                      ref
                          .read(webRtcServiceProvider)
                          .setCameraEnabled(!_cameraOff);
                    },
                  ),
                  // Wide Red End-Call Pill
                  Semantics(
                    label: 'End consultation call',
                    button: true,
                    child: InkWell(
                      borderRadius: BorderRadius.circular(28),
                      onTap: () {
                        ref.read(webRtcServiceProvider).disconnectSession();
                        context.pop();
                      },
                      child: Container(
                        width: 68,
                        height: 48,
                        decoration: BoxDecoration(
                          color: CedalionColors.emergencyRed,
                          borderRadius: BorderRadius.circular(24),
                        ),
                        child: const Icon(
                          Icons.call_end_rounded,
                          color: Colors.white,
                          size: 24,
                        ),
                      ),
                    ),
                  ),
                  _CallCircleButton(
                    icon: Icons.sign_language_rounded,
                    label: 'Accessibility & Sign Kit modes',
                    onTap: _openAccessibilityModeMenu,
                  ),
                  _CallCircleButton(
                    icon: Icons.more_horiz_rounded,
                    label: 'More consultation options',
                    onTap: _openAccessibilityModeMenu,
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ConsultActionTile extends StatelessWidget {
  const _ConsultActionTile({
    required this.icon,
    required this.label,
    required this.onTap,
    this.isActive = false,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final bool isActive;

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Container(
          height: 54,
          padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 6),
          decoration: BoxDecoration(
            color: isActive
                ? CedalionColors.darkSurfaceElevated
                : CedalionColors.darkSurface,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(
              color: isActive
                  ? CedalionColors.goldBorderSubtle
                  : CedalionColors.darkBorder,
            ),
          ),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(icon, size: 18, color: CedalionColors.cream),
              const SizedBox(height: 3),
              Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  color: CedalionColors.cream,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _CallCircleButton extends StatelessWidget {
  const _CallCircleButton({
    required this.icon,
    required this.onTap,
    required this.label,
    this.isOff = false,
  });

  final IconData icon;
  final VoidCallback onTap;
  final String label;
  final bool isOff;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: label,
      button: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(24),
        onTap: onTap,
        child: Container(
          width: 48,
          height: 48,
          decoration: BoxDecoration(
            color: isOff
                ? CedalionColors.emergencyRed.withValues(alpha: 0.25)
                : CedalionColors.darkSurfaceElevated,
            shape: BoxShape.circle,
            border: Border.all(
              color: isOff
                  ? CedalionColors.emergencyRed
                  : CedalionColors.darkBorder,
            ),
          ),
          child: Icon(
            icon,
            color: CedalionColors.cream,
            size: 21,
          ),
        ),
      ),
    );
  }
}
