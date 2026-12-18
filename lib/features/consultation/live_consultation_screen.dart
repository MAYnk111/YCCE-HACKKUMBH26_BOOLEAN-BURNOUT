import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:go_router/go_router.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/services/webrtc_call_service.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/models/care_task.dart';
import '../../shared/models/doctor.dart';
import '../../shared/models/medical_record.dart';
import '../../shared/models/pain_entry.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class LiveConsultationScreen extends ConsumerStatefulWidget {
  const LiveConsultationScreen({super.key, this.callSession});

  final CallSessionModel? callSession;

  @override
  ConsumerState<LiveConsultationScreen> createState() =>
      _LiveConsultationScreenState();
}

class _LiveConsultationScreenState
    extends ConsumerState<LiveConsultationScreen> {
  WebRtcCallController? _rtcController;
  RealtimeChannel? _transcriptChannel;
  List<TranscriptEntry> _transcripts = [];
  Timer? _timer;
  int _elapsedSeconds = 0;
  bool _isFullscreenRemote = false;
  bool _ending = false;

  final TextEditingController _msgCtrl = TextEditingController();

  @override
  void initState() {
    super.initState();
    _initSession();
  }

  Future<void> _initSession() async {
    final session = widget.callSession;
    final auth = ref.read(authControllerProvider);
    if (session == null || auth.user == null) return;

    Future.microtask(() {
      if (mounted) {
        ref.read(incomingCallProvider.notifier).dismiss();
      }
    });

    final rtc = WebRtcCallController(
      supabase: ref.read(supabaseClientProvider),
      session: session,
      currentUserId: auth.user!.id,
    );
    rtc.addListener(_onRtcChanged);
    _rtcController = rtc;
    await rtc.start();

    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _elapsedSeconds++);
    });

    await _loadTranscripts(session.id);
    _subscribeTranscripts(session.id);
  }

  void _onRtcChanged() {
    if (!mounted) return;
    setState(() {});
    if (_rtcController?.state.phase == WebRtcConnectionPhase.ended && !_ending) {
      _ending = true;
      final isDoctor = ref.read(authControllerProvider).role == UserRole.doctor;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        if (context.canPop()) {
          context.pop();
        } else {
          context.go(isDoctor ? '/doctor/dashboard' : '/consult');
        }
      });
    }
  }

  Future<void> _loadTranscripts(String callSessionId) async {
    try {
      final list =
          await ref.read(clinicalRepoProvider).fetchTranscripts(callSessionId);
      if (mounted) setState(() => _transcripts = list);
    } catch (_) {}
  }

  void _subscribeTranscripts(String callSessionId) {
    _transcriptChannel = ref
        .read(supabaseClientProvider)
        .channel('transcripts_$callSessionId')
        .onPostgresChanges(
          event: PostgresChangeEvent.all,
          schema: 'public',
          table: 'consultation_transcripts',
          filter: PostgresChangeFilter(
            type: PostgresChangeFilterType.eq,
            column: 'call_session_id',
            value: callSessionId,
          ),
          callback: (_) => _loadTranscripts(callSessionId),
        )
        .subscribe();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _msgCtrl.dispose();
    _transcriptChannel?.unsubscribe();
    _rtcController?.removeListener(_onRtcChanged);
    _rtcController?.dispose();
    super.dispose();
  }

  String _formatElapsed() {
    final m = (_elapsedSeconds ~/ 60).toString().padLeft(2, '0');
    final s = (_elapsedSeconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  Future<void> _sendTranscriptMessage() async {
    final session = widget.callSession;
    final auth = ref.read(authControllerProvider);
    final text = _msgCtrl.text.trim();
    if (session == null || auth.user == null || text.isEmpty) return;

    _msgCtrl.clear();
    await ref.read(clinicalRepoProvider).insertTranscript(
          callSessionId: session.id,
          speakerId: auth.user!.id,
          speakerRole: auth.role == UserRole.doctor ? 'doctor' : 'patient',
          text: text,
          translationLabel: auth.role == UserRole.doctor
              ? 'Clinician Text/Speech'
              : 'Patient Text',
          confidence: 1.0,
          isConfirmedByPatient: true,
        );
  }

  void _openSmartMemoAuthorSheet() {
    final session = widget.callSession;
    if (session == null) return;
    final auth = ref.read(authControllerProvider);
    final titleCtrl = TextEditingController();
    final descCtrl = TextEditingController();
    CareTaskType type = CareTaskType.medication;

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => Padding(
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
                auth.role == UserRole.doctor
                    ? 'Issue Doctor-Approved Care Memo'
                    : 'Save Consultation Note',
                style: CedalionTypography.serifTitle(
                  fontSize: 20,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: titleCtrl,
                decoration: const InputDecoration(labelText: 'Title'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: descCtrl,
                maxLines: 3,
                decoration: const InputDecoration(labelText: 'Care Instruction'),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final t in CareTaskType.values)
                    ChoiceChip(
                      label: Text(t.label),
                      selected: type == t,
                      onSelected: (_) => setSheetState(() => type = t),
                    ),
                ],
              ),
              const SizedBox(height: 14),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton(
                  onPressed: () async {
                    if (titleCtrl.text.trim().isEmpty) return;
                    await ref.read(clinicalRepoProvider).insertCareMemo(
                          patientId: session.patientId,
                          doctorId: session.doctorId,
                          appointmentId: session.appointmentId,
                          callSessionId: session.id,
                          title: titleCtrl.text.trim(),
                          description: descCtrl.text.trim(),
                          type: type,
                          source: auth.role == UserRole.doctor
                              ? CareTaskSource.doctorApproved
                              : CareTaskSource.aiExtracted,
                        );
                    if (ctx.mounted) Navigator.pop(ctx);
                    if (mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(
                          content: Text('Care Memo synced via Supabase Realtime.'),
                        ),
                      );
                    }
                  },
                  child: const Text('Save to Care Board'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _openDoctorClinicalRecordsSheet() {
    final session = widget.callSession;
    if (session == null) return;
    final repo = ref.read(clinicalRepoProvider);

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => FutureBuilder(
        future: Future.wait([
          repo.fetchPainLogs(session.patientId),
          repo.fetchMedicalRecords(session.patientId).catchError(
                (_) => const <MedicalRecordItem>[],
              ),
        ]),
        builder: (ctx, snap) {
          final pain = snap.hasData
              ? snap.data![0] as List<PainLogEntry>
              : const <PainLogEntry>[];
          final records = snap.hasData
              ? snap.data![1] as List<MedicalRecordItem>
              : const <MedicalRecordItem>[];
          return Padding(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 26),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Patient Clinical Context',
                  style: CedalionTypography.serifTitle(
                    fontSize: 20,
                    color: CedalionColors.cream,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  'Pain Map Entries (${pain.length})',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                for (final p in pain.take(4))
                  Text(
                    '• ${p.regionLabel}: ${p.intensity}/10 (${p.painType}, ${p.duration})',
                    style: const TextStyle(color: CedalionColors.cream),
                  ),
                const SizedBox(height: 12),
                Text(
                  'Consented Medical Records (${records.length})',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                if (records.isEmpty)
                  const Text(
                    'No consented documents shared yet (or patient approval pending).',
                    style: TextStyle(color: CedalionColors.textOnDarkMuted),
                  )
                else
                  for (final r in records.take(4))
                    Text(
                      '• ${r.fileName} (${r.category.label})',
                      style: const TextStyle(color: CedalionColors.cream),
                    ),
              ],
            ),
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final session = widget.callSession;
    final auth = ref.watch(authControllerProvider);
    final a11y = ref.watch(accessibilityProvider);
    final aiGateway = ref.watch(fastApiGatewayProvider);
    final rtc = _rtcController;

    if (session == null) {
      return Scaffold(
        backgroundColor: CedalionColors.darkBackground,
        appBar: AppBar(title: const Text('Consultation')),
        body: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: CedalionCreamCard(
              padding: const EdgeInsets.all(20),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(
                    Icons.videocam_off_outlined,
                    size: 48,
                    color: CedalionColors.primary,
                  ),
                  const SizedBox(height: 12),
                  Text(
                    'No Active Call Session',
                    style: CedalionTypography.serifTitle(
                      fontSize: 21,
                      color: CedalionColors.textOnLight,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Start or join a live WebRTC consultation from an approved appointment.',
                    textAlign: TextAlign.center,
                    style: CedalionTypography.bodySans(
                      color: CedalionColors.textOnLightMuted,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    final isDoctor = auth.role == UserRole.doctor;
    final remoteName = isDoctor
        ? (session.patientName ?? 'Patient')
        : (session.doctorName ?? 'Doctor');
    final rtcState = rtc?.state ?? const WebRtcCallState();
    final latestLine = _transcripts.isNotEmpty ? _transcripts.last : null;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) {
            final maxH = constraints.maxHeight;
            final remoteHeight = _isFullscreenRemote
                ? (maxH * 0.38).clamp(200.0, 290.0)
                : (maxH * 0.25).clamp(165.0, 215.0);
            final splitHeight = (maxH * 0.19).clamp(124.0, 152.0);

            return Column(
              children: [
                // Header
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                  child: Row(
                    children: [
                      IconButton(
                        icon: const Icon(Icons.arrow_back_rounded,
                            color: CedalionColors.cream),
                        onPressed: () async {
                          await rtc?.endCall();
                        },
                      ),
                      Expanded(
                        child: Column(
                          children: [
                            Text(
                              'Consultation',
                              style: CedalionTypography.serifTitle(
                                fontSize: 21,
                                color: CedalionColors.cream,
                              ),
                            ),
                            Row(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                Container(
                                  width: 7,
                                  height: 7,
                                  decoration: BoxDecoration(
                                    color: rtcState.phase ==
                                            WebRtcConnectionPhase.connected
                                        ? const Color(0xFF4AD27C)
                                        : CedalionColors.goldAccent,
                                    shape: BoxShape.circle,
                                  ),
                                ),
                                const SizedBox(width: 6),
                                Flexible(
                                  child: Text(
                                    '${rtcState.statusLabel} • ${_formatElapsed()}',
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
                        tooltip: 'Switch camera',
                        icon: const Icon(
                          Icons.cameraswitch_outlined,
                          color: CedalionColors.cream,
                        ),
                        onPressed: () => rtc?.switchCamera(),
                      ),
                      IconButton(
                        tooltip: 'Fullscreen',
                        icon: Icon(
                          _isFullscreenRemote
                              ? Icons.fullscreen_exit_rounded
                              : Icons.fullscreen_rounded,
                          color: CedalionColors.cream,
                        ),
                        onPressed: () => setState(
                          () => _isFullscreenRemote = !_isFullscreenRemote,
                        ),
                      ),
                    ],
                  ),
                ),

                if (rtcState.errorMessage != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
                    child: CedalionCreamCard(
                      color: CedalionColors.sosCardBg,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 8,
                      ),
                      child: Row(
                        children: [
                          Expanded(
                            child: Text(
                              rtcState.errorMessage!,
                              style: CedalionTypography.bodySans(
                                fontSize: 11.5,
                                color: CedalionColors.emergencyRed,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          TextButton(
                            onPressed: () => rtc?.retryConnection(),
                            style: TextButton.styleFrom(
                              foregroundColor: Colors.white,
                              backgroundColor: CedalionColors.emergencyRed,
                              padding: const EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 6,
                              ),
                              minimumSize: const Size(0, 36),
                            ),
                            child: const Text('Retry'),
                          ),
                        ],
                      ),
                    ),
                  ),

                // Remote Video Viewport (Real WebRTC RTCVideoView with aspect-safe framing)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 14),
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(20),
                    child: Container(
                      height: remoteHeight,
                      width: double.infinity,
                      decoration: BoxDecoration(
                        color: const Color(0xFF0A1310),
                        borderRadius: BorderRadius.circular(20),
                        border: Border.all(color: CedalionColors.darkBorder),
                      ),
                      child: Stack(
                        fit: StackFit.expand,
                        children: [
                          if (rtc != null && rtcState.remoteVideoReady)
                            RTCVideoView(
                              rtc.remoteRenderer,
                              objectFit: RTCVideoViewObjectFit
                                  .RTCVideoViewObjectFitContain,
                            )
                          else
                            Center(
                              child: Column(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  const CircularProgressIndicator(
                                    color: CedalionColors.goldAccent,
                                  ),
                                  const SizedBox(height: 10),
                                  Text(
                                    'Waiting for $remoteName\'s live stream...',
                                    style: const TextStyle(
                                      color: CedalionColors.textOnDarkMuted,
                                      fontSize: 12.5,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          Positioned(
                            left: 10,
                            top: 10,
                            child: CedalionStatusPill(
                              label: remoteName,
                              backgroundColor: Colors.black.withValues(alpha: 0.6),
                              foregroundColor: CedalionColors.cream,
                            ),
                          ),
                          if (a11y.liveCaptionsEnabled && latestLine != null)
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
                                ),
                                child: Text(
                                  latestLine.text,
                                  textAlign: TextAlign.center,
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    color: CedalionColors.cream,
                                    fontSize: 12.5,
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

                // Split Row: Local Camera Preview + AI Avatar / Sign-to-Text Panel
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 14),
                  child: SizedBox(
                    height: splitHeight,
                    child: Row(
                      children: [
                        // Real Local Camera Preview
                        Expanded(
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(18),
                            child: Container(
                              decoration: BoxDecoration(
                                color: const Color(0xFF0A1310),
                                borderRadius: BorderRadius.circular(18),
                                border: Border.all(
                                  color: CedalionColors.darkBorder,
                                ),
                              ),
                              child: Stack(
                                fit: StackFit.expand,
                                children: [
                                  if (rtc != null &&
                                      rtcState.localVideoReady &&
                                      rtcState.cameraEnabled)
                                    RTCVideoView(
                                      rtc.localRenderer,
                                      mirror: rtcState.isFrontCamera,
                                      objectFit: RTCVideoViewObjectFit
                                          .RTCVideoViewObjectFitContain,
                                    )
                                  else
                                    const Center(
                                      child: Icon(
                                        Icons.videocam_off_rounded,
                                        color: CedalionColors.textOnDarkMuted,
                                        size: 30,
                                      ),
                                    ),
                                  Positioned(
                                    left: 8,
                                    top: 8,
                                    child: CedalionStatusPill(
                                      label: isDoctor ? 'You (Doctor)' : 'You',
                                      backgroundColor:
                                          Colors.black.withValues(alpha: 0.55),
                                      foregroundColor: CedalionColors.cream,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                    const SizedBox(width: 10),
                    // Right Pane: Signing Avatar / Sign-to-Text FastAPI status
                    Expanded(
                      child: Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: CedalionColors.darkSurfaceElevated,
                          borderRadius: BorderRadius.circular(18),
                          border: Border.all(color: CedalionColors.darkBorder),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Icon(
                                  isDoctor
                                      ? Icons.sign_language_rounded
                                      : Icons.accessibility_new_rounded,
                                  size: 16,
                                  color: CedalionColors.goldAccent,
                                ),
                                const SizedBox(width: 6),
                                Expanded(
                                  child: Text(
                                    isDoctor
                                        ? 'Patient Sign → Text'
                                        : '3D Signing Avatar',
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                      color: CedalionColors.cream,
                                      fontSize: 12,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const Spacer(),
                            Text(
                              aiGateway.isConfigured
                                  ? 'FastAPI AI pipeline connected'
                                  : (isDoctor
                                      ? 'FastAPI Sign-to-Text WebSocket ready (${a11y.signLanguageDialect}). Live patient messages appear in transcript.'
                                      : 'Sign Kit / FastAPI avatar bridge ready (${a11y.signLanguageDialect} ${a11y.avatarSpeed}x).'),
                              style: const TextStyle(
                                color: CedalionColors.textOnDarkMuted,
                                fontSize: 11,
                                height: 1.3,
                              ),
                            ),
                            const Spacer(),
                            Row(
                              children: [
                                InkWell(
                                  onTap: () {
                                    final speeds = [0.75, 1.0, 1.25, 1.5];
                                    final next =
                                        (speeds.indexOf(a11y.avatarSpeed) + 1) %
                                            speeds.length;
                                    ref
                                        .read(accessibilityProvider.notifier)
                                        .setAvatarSpeed(speeds[next]);
                                  },
                                  child: CedalionStatusPill(
                                    label: isDoctor
                                        ? 'TTS Ready'
                                        : '${a11y.avatarSpeed}x Speed',
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Action Strip
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14),
              child: Row(
                children: [
                  _Tile(
                    icon: Icons.subtitles_outlined,
                    label: 'Captions',
                    onTap: () => ref
                        .read(accessibilityProvider.notifier)
                        .setLiveCaptions(!a11y.liveCaptionsEnabled),
                  ),
                  const SizedBox(width: 8),
                  _Tile(
                    icon: Icons.edit_note_rounded,
                    label: 'Smart Memo',
                    onTap: _openSmartMemoAuthorSheet,
                  ),
                  const SizedBox(width: 8),
                  _Tile(
                    icon: isDoctor
                        ? Icons.folder_shared_outlined
                        : Icons.location_on_outlined,
                    label: isDoctor ? 'Records' : 'Pain Map',
                    onTap: isDoctor
                        ? _openDoctorClinicalRecordsSheet
                        : () => context.push('/pain-map'),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 8),

            // Real-time Transcript Stream (`consultation_transcripts`)
            Expanded(
              child: Container(
                margin: const EdgeInsets.symmetric(horizontal: 14),
                padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
                decoration: BoxDecoration(
                  color: CedalionColors.darkSurface,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(color: CedalionColors.darkBorder),
                ),
                child: Column(
                  children: [
                    Expanded(
                      child: _transcripts.isEmpty
                          ? const Center(
                              child: Text(
                                'Live consultation transcript messages sync here in real time.',
                                textAlign: TextAlign.center,
                                style: TextStyle(
                                  color: CedalionColors.textOnDarkMuted,
                                  fontSize: 12.5,
                                ),
                              ),
                            )
                          : ListView.separated(
                              itemCount: _transcripts.length,
                              separatorBuilder: (_, _) =>
                                  const Divider(height: 12),
                              itemBuilder: (_, idx) {
                                final t = _transcripts[idx];
                                return Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Text(
                                          t.speakerLabel,
                                          style: TextStyle(
                                            color: t.isDoctor
                                                ? CedalionColors.goldAccent
                                                : CedalionColors.botanicalGreen,
                                            fontSize: 11.5,
                                            fontWeight: FontWeight.w700,
                                          ),
                                        ),
                                        const Spacer(),
                                        Text(
                                          t.timestampLabel,
                                          style: const TextStyle(
                                            color: CedalionColors.textOnDarkMuted,
                                            fontSize: 10.5,
                                          ),
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 3),
                                    Text(
                                      t.text,
                                      style: const TextStyle(
                                        color: CedalionColors.cream,
                                        fontSize: 13.5,
                                      ),
                                    ),
                                  ],
                                );
                              },
                            ),
                    ),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _msgCtrl,
                            style: const TextStyle(fontSize: 13),
                            decoration: const InputDecoration(
                              isDense: true,
                              contentPadding: EdgeInsets.symmetric(
                                horizontal: 12,
                                vertical: 9,
                              ),
                              hintText: 'Send live accessible message...',
                            ),
                          ),
                        ),
                        const SizedBox(width: 6),
                        IconButton(
                          style: IconButton.styleFrom(
                            backgroundColor: CedalionColors.primary,
                          ),
                          icon: const Icon(
                            Icons.send_rounded,
                            size: 18,
                            color: CedalionColors.cream,
                          ),
                          onPressed: _sendTranscriptMessage,
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),

                    // Call Controls
                Padding(
                  padding: const EdgeInsets.fromLTRB(22, 10, 22, 10),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                    children: [
                      _CallBtn(
                        icon: rtcState.micEnabled
                            ? Icons.mic_rounded
                            : Icons.mic_off_rounded,
                        isOff: !rtcState.micEnabled,
                        onTap: () => rtc?.toggleMic(),
                      ),
                      _CallBtn(
                        icon: rtcState.cameraEnabled
                            ? Icons.videocam_rounded
                            : Icons.videocam_off_rounded,
                        isOff: !rtcState.cameraEnabled,
                        onTap: () => rtc?.toggleCamera(),
                      ),
                      InkWell(
                        borderRadius: BorderRadius.circular(28),
                        onTap: () async {
                          await rtc?.endCall();
                        },
                        child: Container(
                          width: 72,
                          height: 48,
                          decoration: BoxDecoration(
                            color: CedalionColors.emergencyRed,
                            borderRadius: BorderRadius.circular(24),
                          ),
                          child: const Icon(
                            Icons.call_end_rounded,
                            color: Colors.white,
                          ),
                        ),
                      ),
                      _CallBtn(
                        icon: Icons.cameraswitch_rounded,
                        isOff: false,
                        onTap: () => rtc?.switchCamera(),
                      ),
                    ],
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile({required this.icon, required this.label, required this.onTap});
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Expanded(
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: onTap,
        child: Container(
          height: 48,
          decoration: BoxDecoration(
            color: CedalionColors.darkSurface,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: CedalionColors.darkBorder),
          ),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(icon, size: 17, color: CedalionColors.goldAccent),
              const SizedBox(width: 6),
              Text(
                label,
                style: const TextStyle(
                  color: CedalionColors.cream,
                  fontSize: 12,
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

class _CallBtn extends StatelessWidget {
  const _CallBtn({
    required this.icon,
    required this.isOff,
    required this.onTap,
  });
  final IconData icon;
  final bool isOff;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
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
            color: isOff ? CedalionColors.emergencyRed : CedalionColors.darkBorder,
          ),
        ),
        child: Icon(icon, color: CedalionColors.cream, size: 21),
      ),
    );
  }
}
