import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:go_router/go_router.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:uuid/uuid.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/config/app_env.dart';
import '../../core/services/ai_backend_interfaces.dart';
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
import '../pain_mapping/widgets/interactive_body_pain_map.dart';
import 'widgets/doctor_mic_recorder_stub.dart'
    if (dart.library.js_interop) 'widgets/doctor_mic_recorder_web.dart'
    if (dart.library.io) 'widgets/doctor_mic_recorder_io.dart';
import 'widgets/demo_recognition_panel.dart';
import 'widgets/recognition_metrics_dashboard.dart';
import 'widgets/doctor_tts_speaker.dart';
import 'widgets/isl_keyword_buffer_panel.dart';
import 'widgets/signkit_avatar_panel.dart';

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
  FastApiAiGateway? _aiGateway;
  CallSessionModel? _activeSession;
  RealtimeChannel? _transcriptChannel;
  StreamSubscription<SignRecognitionResult>? _recogSub;
  StreamSubscription<DoctorSignedEvent>? _doctorSignedSub;
  StreamSubscription<RecognitionMetricsSnapshot>? _metricsSub;
  StreamSubscription<PatientPainReportEvent>? _painReportSub;
  List<TranscriptEntry> _transcripts = [];
  final List<PatientPainReportEvent> _painReports = [];
  final Set<String> _seenPainReportIds = <String>{};
  SignRecognitionResult? _latestPatientSign;
  RecognitionMetricsSnapshot? _metrics;
  SigningAvatarCommand? _latestAvatarCmd;
  AvatarPlaybackProgress _avatarProgress = const AvatarPlaybackProgress();
  String? _lastSyncedDoctorTranscriptId;
  DoctorMicRecorder? _micRecorder;
  final DoctorTtsSpeaker _doctorTts = DoctorTtsSpeaker();
  final Set<String> _spokenPatientMessageIds = <String>{};
  bool _isRecordingDoctorVoice = false;
  bool _isTranscribingDoctorVoice = false;
  String _doctorInputSourceMode = 'typed';
  Timer? _timer;
  Timer? _frameCaptureTimer;
  int _elapsedSeconds = 0;
  int _frameIndex = 0;
  int _consecutiveEmptyHandFrames = 0;
  DateTime? _lastFrameSentAt;
  bool _frameInFlight = false;
  final bool _signRecognitionEnabled = true;
  bool _demoRecognitionEnabled = AppEnv.instance.demoRecognition;
  List<String> _demoRecognitionSamples = kDefaultDemoRecognitionSamples;
  int _demoSampleIndex = Random().nextInt(kDefaultDemoRecognitionSamples.length);
  Timer? _demoCycleTimer;
  bool _showMetricsDashboard = false;
  bool _agentLoading = false;
  String? _agentError;
  Map<String, dynamic>? _agentRunRecord;
  final Set<String> _seenInCallApprovedIds = {};
  Timer? _approvedItemsTimer;
  bool _isFullscreenRemote = false;
  bool _ending = false;

  final TextEditingController _msgCtrl = TextEditingController();
  static const Uuid _uuid = Uuid();

  @override
  void initState() {
    super.initState();
    _micRecorder = createDoctorMicRecorder();
    _initSession();
    _approvedItemsTimer = Timer.periodic(
      const Duration(seconds: 8),
      (_) => unawaited(_pollPatientInCallApprovals()),
    );
    unawaited(_pollPatientInCallApprovals());
  }

  Future<void> _initSession() async {
    final initial = widget.callSession;
    final auth = ref.read(authControllerProvider);
    if (initial == null || auth.user == null) return;
    CallSessionModel resolved = initial;
    if (initial.appointmentId != null) {
      try {
        final canonical = await ref
            .read(clinicalRepoProvider)
            .fetchActiveCallForAppointment(initial.appointmentId!);
        if (canonical != null) {
          resolved = canonical;
        }
      } catch (_) {}
    }
    if (!mounted) return;
    await _initSessionFor(resolved);
  }

  Future<void> _initSessionFor(CallSessionModel session) async {
    final auth = ref.read(authControllerProvider);
    if (auth.user == null || !mounted) return;
    _activeSession = session;

    Future.microtask(() {
      if (mounted) {
        ref.read(incomingCallProvider.notifier).dismiss();
      }
    });

    _frameCaptureTimer?.cancel();
    _frameCaptureTimer = null;
    await _recogSub?.cancel();
    await _doctorSignedSub?.cancel();
    await _metricsSub?.cancel();
    await _painReportSub?.cancel();
    await _transcriptChannel?.unsubscribe();

    if (mounted) {
      setState(() {
        _painReports.clear();
        _seenPainReportIds.clear();
      });
    } else {
      _painReports.clear();
      _seenPainReportIds.clear();
    }
    final prevRtc = _rtcController;
    if (prevRtc != null) {
      prevRtc.removeListener(_onRtcChanged);
      _rtcController = null;
      await prevRtc.dispose();
    }

    final aiGateway = ref.read(fastApiGatewayProvider);
    _aiGateway = aiGateway;
    final token =
        ref.read(supabaseClientProvider).auth.currentSession?.accessToken ?? '';
    final iceServers = aiGateway.isConfigured
        ? await aiGateway.fetchIceConfig(authJwt: token)
        : const <Map<String, dynamic>>[];

    if (aiGateway.isConfigured) {
      unawaited(
        aiGateway.fetchDemoRecognitionMode(authJwt: token).then((cfg) {
          if (!mounted || cfg == null) return;
          final rawEnabled = cfg['enabled'];
          final rawSamples = cfg['samples'];
          setState(() {
            if (rawEnabled is bool) {
              _demoRecognitionEnabled =
                  rawEnabled || AppEnv.instance.demoRecognition;
            }
            if (rawSamples is List && rawSamples.isNotEmpty) {
              _demoRecognitionSamples = rawSamples
                  .map((e) => e.toString().trim())
                  .where((s) => s.isNotEmpty)
                  .toList();
              if (_demoRecognitionSamples.isEmpty) {
                _demoRecognitionSamples = kDefaultDemoRecognitionSamples;
              }
              _demoSampleIndex =
                  _demoSampleIndex % _demoRecognitionSamples.length;
            }
          });
        }),
      );
    }

    final isDoctor = auth.role == UserRole.doctor;
    final a11y = ref.read(accessibilityProvider);
    if (aiGateway.isConfigured) {
      _recogSub = aiGateway.recognitionStream.listen((res) {
        if (!mounted) return;
        setState(() => _latestPatientSign = res);
        // Reuse the demo's real-time WS patient_recognition event on the Doctor side:
        // append confirmed sentences once and speak via TTS (deduplicated).
        if (isDoctor &&
            !res.isPartial &&
            res.text.trim().isNotEmpty &&
            !res.needsConfirmation) {
          final cleanText = res.text.trim();
          final msgId = (res.messageId != null && res.messageId!.isNotEmpty)
              ? res.messageId!
              : 'ws-pat-${cleanText.hashCode}';
          final alreadyListed = _transcripts.any(
            (t) =>
                t.id == msgId ||
                (!t.isDoctor && t.text.trim() == cleanText),
          );
          if (!alreadyListed) {
            final nowLabel = TimeOfDay.now().format(context);
            setState(() {
              _transcripts.add(
                TranscriptEntry(
                  id: msgId,
                  isDoctor: false,
                  speakerLabel: 'Patient (ISL)',
                  timestampLabel: nowLabel,
                  text: cleanText,
                  translationLabel: res.glossSequence.isNotEmpty
                      ? 'Confirmed Keywords: ${res.glossSequence.join(' ')}'
                      : 'Confirmed ISL',
                  isConfirmedByPatient: true,
                ),
              );
            });
          }
          _speakPatientMessageOnce(msgId, cleanText);
        }
      });
      _metricsSub = aiGateway.metricsStream.listen((m) {
        if (!mounted) return;
        setState(() {
          _metrics = m;
          if ((m.handsDetected ?? 0) == 0) {
            _consecutiveEmptyHandFrames++;
          } else {
            _consecutiveEmptyHandFrames = 0;
          }
        });
      });
      _painReportSub = aiGateway.painReportStream.listen((evt) {
        if (!mounted) return;
        if (evt.messageId.isNotEmpty && _seenPainReportIds.contains(evt.messageId)) {
          return;
        }
        if (evt.messageId.isNotEmpty) {
          _seenPainReportIds.add(evt.messageId);
        }
        setState(() {
          _painReports.add(evt);
        });
      });
      _doctorSignedSub = aiGateway.doctorSignedStream.listen((evt) {
        if (!mounted || isDoctor) return;
        final steps = (evt.playbackPlanJson?['steps'] as List?) ?? const [];
        final missing = steps
            .where((s) => s is Map && s['available'] != true)
            .map((s) => ((s as Map)['gloss'] ?? '').toString())
            .where((g) => g.isNotEmpty)
            .toList();
        setState(() {
          _latestAvatarCmd = SigningAvatarCommand(
            messageId: evt.messageId,
            sourceText: evt.englishText,
            glossTokens: evt.glossTokens,
            dialect: a11y.signLanguageDialect,
            speedMultiplier: a11y.avatarSpeed,
            playbackPlanJson: evt.playbackPlanJson,
            hasFingerspelling: evt.hasFingerspelling,
            missingTokens: missing,
            warnings: evt.warnings,
          );
        });
      });
      unawaited(
        aiGateway
            .connect(
              callSessionId: session.id,
              dialect: a11y.signLanguageDialect,
              authJwt: token,
              role: isDoctor ? 'doctor' : 'patient',
            )
            .catchError((Object err) {
          debugPrint('Consultation WS connect failed (session=${session.id}): $err');
        }),
      );
    }

    final rtc = WebRtcCallController(
      supabase: ref.read(supabaseClientProvider),
      session: session,
      currentUserId: auth.user!.id,
      extraIceServers: iceServers,
      aiGateway: aiGateway,
    );
    rtc.addListener(_onRtcChanged);
    _rtcController = rtc;
    await rtc.start();
    if (aiGateway.isConfigured) {
      if (isDoctor && _showMetricsDashboard) {
        await aiGateway.sendDeveloperDebugMode(true);
      }
      if (!isDoctor) {
        _startPatientFrameStreaming(aiGateway, rtc);
      }
    }

    _timer ??= Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _elapsedSeconds++);
    });
    _demoCycleTimer?.cancel();
    _demoCycleTimer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!mounted || !_demoRecognitionEnabled) return;
      if (_demoRecognitionSamples.length > 1) {
        setState(() {
          _demoSampleIndex = Random().nextInt(_demoRecognitionSamples.length);
        });
      }
    });

    await _hydrateRoomState(session.id);
    await _loadTranscripts(session.id);
    _subscribeTranscripts(session.id);
  }

  Future<void> _hydrateRoomState(String callSessionId) async {
    final gw = ref.read(fastApiGatewayProvider);
    if (!gw.isConfigured) return;
    final token =
        ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
    final stateJson = await gw.fetchConsultationState(
      callSessionId: callSessionId,
      authJwt: token,
    );
    if (stateJson == null || !mounted) return;
    final history = (stateJson['history'] as List?) ?? const [];
    final hydratedPain = <PatientPainReportEvent>[];
    for (final raw in history) {
      if (raw is! Map) continue;
      final kind = raw['event_kind']?.toString();
      final msgId = raw['message_id']?.toString() ?? '';
      final payload = raw['payload'];
      if (kind == 'patient_pain_report' && payload is Map) {
        if (msgId.isNotEmpty && _seenPainReportIds.contains(msgId)) continue;
        if (msgId.isNotEmpty) _seenPainReportIds.add(msgId);
        hydratedPain.add(
          PatientPainReportEvent.fromJson(
            payload.cast<String, dynamic>(),
            fallbackMessageId: msgId,
          ),
        );
      }
    }
    if (hydratedPain.isNotEmpty && mounted) {
      setState(() => _painReports.addAll(hydratedPain));
    }
  }

  void _startPatientFrameStreaming(
    FastApiAiGateway gw,
    WebRtcCallController rtc,
  ) {
    _frameCaptureTimer?.cancel();
    _frameInFlight = false;
    _lastFrameSentAt = null;
    int captured = 0;
    int sent = 0;
    int dropped = 0;
    int errors = 0;
    final streamStartMs = DateTime.now().millisecondsSinceEpoch;
    int lastRelativeTsMs = -1;
    DateTime? lastReconnectAttemptAt;
    bool reconnectingWs = false;
    _frameCaptureTimer = Timer.periodic(const Duration(milliseconds: 220), (_) {
      if (!mounted || !_signRecognitionEnabled || _frameInFlight) {
        return;
      }
      if (!gw.isConnected) {
        dropped++;
        final now = DateTime.now();
        final shouldReconnect = !reconnectingWs &&
            gw.isConfigured &&
            (lastReconnectAttemptAt == null ||
                now.difference(lastReconnectAttemptAt!).inSeconds >= 5);
        if (shouldReconnect) {
          final sid = (_activeSession?.id ?? widget.callSession?.id ?? '').trim();
          if (sid.isNotEmpty) {
            reconnectingWs = true;
            lastReconnectAttemptAt = now;
            final token =
                ref.read(supabaseClientProvider).auth.currentSession?.accessToken ?? '';
            final dialect = ref.read(accessibilityProvider).signLanguageDialect;
            debugPrint('[SignDS-Frame] Reconnecting consultation WS session=$sid');
            unawaited(
              gw
                  .connect(
                    callSessionId: sid,
                    dialect: dialect,
                    authJwt: token,
                    role: 'patient',
                  )
                  .catchError((Object err) {
                debugPrint('[SignDS-Frame] WS reconnect failed: $err');
              }).whenComplete(() {
                reconnectingWs = false;
              }),
            );
          }
        }
        if (dropped == 1 || dropped % 25 == 0) {
          debugPrint(
            '[SignDS-Frame] waiting dropped=$dropped ws=false '
            'cam=${rtc.state.cameraEnabled} localReady=${rtc.state.localVideoReady}',
          );
        }
        return;
      }
      if (!rtc.state.cameraEnabled || !rtc.state.localVideoReady) {
        dropped++;
        if (dropped == 1 || dropped % 25 == 0) {
          debugPrint(
            '[SignDS-Frame] waiting dropped=$dropped ws=${gw.isConnected} '
            'cam=${rtc.state.cameraEnabled} localReady=${rtc.state.localVideoReady}',
          );
        }
        return;
      }
      _frameInFlight = true;
      unawaited(
        () async {
          try {
            final bytes = await rtc.captureLocalVideoFrame();
            if (!mounted ||
                bytes == null ||
                bytes.isEmpty ||
                !gw.isConnected) {
              dropped++;
              if (dropped == 1 || dropped % 25 == 0) {
                debugPrint(
                  '[SignDS-Frame] empty_or_disconnected captured=$captured sent=$sent dropped=$dropped',
                );
              }
              return;
            }
            captured++;
            final now = DateTime.now();
            double? capFps;
            final prev = _lastFrameSentAt;
            if (prev != null) {
              final dtMs = now.difference(prev).inMilliseconds;
              if (dtMs > 0) {
                capFps = double.parse((1000.0 / dtMs).toStringAsFixed(2));
              }
            }
            _lastFrameSentAt = now;
            // Use relative monotonic ms (matching the working demo) instead of
            // Unix epoch ms, which overflows 32-bit C `long` on Windows Python
            // inside MediaPipe (`Python int too large to convert to C long`).
            var relativeTsMs = now.millisecondsSinceEpoch - streamStartMs;
            if (relativeTsMs <= lastRelativeTsMs) {
              relativeTsMs = lastRelativeTsMs + 1;
            }
            lastRelativeTsMs = relativeTsMs;
            final b64 = base64Encode(bytes);
            final ok = await gw.sendVideoFrameB64(
              imageB64: b64,
              timestampMs: relativeTsMs,
              frameIndex: _frameIndex++,
              captureFps: capFps,
              mirroredPreview: rtc.state.isFrontCamera,
            );
            if (ok) {
              sent++;
            } else {
              dropped++;
            }
            if (sent == 1 || sent % 15 == 0) {
              debugPrint(
                '[SignDS-Frame] captured=$captured sent=$sent dropped=$dropped errors=$errors bytes=${bytes.length}',
              );
            }
          } catch (e) {
            errors++;
            if (errors <= 3 || errors % 15 == 0) {
              debugPrint('[SignDS-Frame] stream error (#$errors): $e');
            }
          } finally {
            _frameInFlight = false;
          }
        }(),
      );
    });
  }

  Future<void> _retryOrReconcileSession() async {
    final current = _activeSession ?? widget.callSession;
    if (current?.appointmentId != null) {
      try {
        final latest = await ref
            .read(clinicalRepoProvider)
            .fetchActiveCallForAppointment(current!.appointmentId!);
        if (latest != null && latest.id != current.id) {
          await _initSessionFor(latest);
          return;
        }
      } catch (_) {}
    }
    await _rtcController?.retryConnection();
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
      if (!mounted) return;
      setState(() => _transcripts = list);

      // Sync latest confirmed Doctor message to Patient's 3D Sign-Kit Avatar
      final auth = ref.read(authControllerProvider);
      if (auth.role != UserRole.doctor) {
        final latestDoc = list.where((t) => t.isDoctor).lastOrNull;
        if (latestDoc != null &&
            latestDoc.id != _lastSyncedDoctorTranscriptId) {
          _lastSyncedDoctorTranscriptId = latestDoc.id;
          if (_latestAvatarCmd?.sourceText != latestDoc.text ||
              _latestAvatarCmd?.playbackPlanJson == null) {
            final gw = ref.read(fastApiGatewayProvider);
            final a11y = ref.read(accessibilityProvider);
            final token =
                ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
            final cmd = await gw.synthesizeSigningGloss(
              text: latestDoc.text,
              dialect: a11y.signLanguageDialect,
              speedMultiplier: a11y.avatarSpeed,
              authJwt: token,
            );
            if (mounted) {
              setState(() {
                _latestAvatarCmd = cmd ??
                    SigningAvatarCommand(
                      messageId: latestDoc.id,
                      sourceText: latestDoc.text,
                      glossTokens: const [],
                      dialect: a11y.signLanguageDialect,
                      speedMultiplier: a11y.avatarSpeed,
                    );
              });
            }
          }
        }
      } else {
        // Doctor side: speak each newly arriving confirmed patient sentence EXACTLY ONCE.
        final patientMsgs = list.where((t) => !t.isDoctor && t.isConfirmedByPatient).toList();
        if (_spokenPatientMessageIds.isEmpty && patientMsgs.length > 1) {
          for (final old in patientMsgs.take(patientMsgs.length - 1)) {
            _spokenPatientMessageIds.add(old.id);
          }
        }
        for (final pm in patientMsgs) {
          _speakPatientMessageOnce(pm.id, pm.text);
        }
      }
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

  Widget _buildDoctorAgentCard() {
    final run = _agentRunRecord;
    final memo = ((run?['proposed_memo'] ?? run?['memo_draft']) as Map?)
        ?.cast<String, dynamic>();
    final symptoms = (memo?['patient_symptoms'] as List?) ?? const [];
    final clarifications = (run?['clarifications'] as List?) ?? const [];
    final reminders =
        ((run?['proposed_reminders'] ?? run?['reminders']) as List?) ??
            const [];
    final followups =
        ((run?['proposed_followups'] ?? run?['followups']) as List?) ??
            const [];
    final usage = (run?['usage'] as Map?)?.cast<String, dynamic>();
    final providerLabel = usage != null
        ? '${usage['provider'] ?? 'unknown'} / ${usage['model'] ?? ''}'
        : null;
    final runStatus = run?['status']?.toString() ?? '';

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurfaceElevated,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: CedalionColors.darkBorder),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              const Icon(
                Icons.psychology_rounded,
                size: 16,
                color: CedalionColors.goldAccent,
              ),
              const SizedBox(width: 6),
              const Expanded(
                child: Text(
                  'AI Clinical Assistant',
                  style: TextStyle(
                    color: CedalionColors.cream,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              if (_agentLoading)
                const SizedBox(
                  width: 14,
                  height: 14,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              else
                InkWell(
                  onTap: () => _runClinicalAgentForConsultation(),
                  child: const Icon(
                    Icons.refresh_rounded,
                    size: 16,
                    color: CedalionColors.goldAccent,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 6),
          if (_agentError != null)
            Text(
              _agentError!,
              style: const TextStyle(color: CedalionColors.terracotta, fontSize: 11.5),
            )
          else if (run == null)
            Text(
              'Speak or type a confirmed message to generate symptom summary, clarification prompts, and Smart Memo drafts.',
              style: TextStyle(
                color: CedalionColors.cream.withValues(alpha: 0.72),
                fontSize: 11.5,
              ),
            )
          else ...[
            if (symptoms.isNotEmpty)
              Text(
                'Symptoms: ${symptoms.join(", ")}',
                style: const TextStyle(color: CedalionColors.cream, fontSize: 11.5),
              ),
            if (clarifications.isNotEmpty) ...[
              const SizedBox(height: 4),
              Text(
                'Clarifications: ${clarifications.join(" • ")}',
                style: const TextStyle(color: CedalionColors.goldAccent, fontSize: 11.5),
              ),
            ],
            const SizedBox(height: 4),
            Text(
              'Drafts ($runStatus): ${reminders.length} reminders · ${followups.length} follow-ups'
              '${providerLabel != null ? "  •  $providerLabel" : ""}',
              style: TextStyle(
                color: CedalionColors.cream.withValues(alpha: 0.78),
                fontSize: 11,
                fontWeight: FontWeight.w600,
              ),
            ),
            for (final r in reminders.whereType<Map>()) ...[
              const SizedBox(height: 3),
              Text(
                '• Med: ${r['medication_name'] ?? r['title'] ?? 'Medication'} '
                '${r['dose'] ?? ''}${r['unit'] ?? ''} '
                '@ ${r['time_of_day'] ?? 'time unconfirmed'} [${r['status'] ?? 'proposed'}]',
                style: const TextStyle(color: CedalionColors.cream, fontSize: 11),
              ),
            ],
            for (final f in followups.whereType<Map>()) ...[
              const SizedBox(height: 3),
              Text(
                '• Follow-up: ${f['target_date_expression'] ?? ''} '
                '(${f['resolved_date'] ?? ''}) — ${f['checkin_prompt'] ?? f['purpose'] ?? ''} '
                '[${f['status'] ?? 'pending'}]',
                style: const TextStyle(color: CedalionColors.cream, fontSize: 11),
              ),
            ],
            if (run['run_id'] != null && runStatus == 'awaiting_approval') ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  if (reminders.isNotEmpty)
                    SizedBox(
                      height: 30,
                      child: ElevatedButton.icon(
                        onPressed: () async {
                          final gw = ref.read(fastApiGatewayProvider);
                          final token = ref
                              .read(supabaseClientProvider)
                              .auth
                              .currentSession
                              ?.accessToken;
                          try {
                            final updated = await gw.approveAgentRun(
                              runId: run['run_id'].toString(),
                              doctorId: run['doctor_id']?.toString() ?? '',
                              approveReminders: true,
                              approveFollowups: false,
                              approveMemo: false,
                              authJwt: token,
                            );
                            if (mounted && updated != null) {
                              setState(() => _agentRunRecord = updated);
                            }
                          } catch (e) {
                            if (mounted) {
                              setState(() => _agentError = 'Reminder approval failed: $e');
                            }
                          }
                        },
                        icon: const Icon(Icons.medication_outlined, size: 14),
                        label: const Text('Approve Reminder', style: TextStyle(fontSize: 11.5)),
                      ),
                    ),
                  if (followups.isNotEmpty)
                    SizedBox(
                      height: 30,
                      child: ElevatedButton.icon(
                        onPressed: () async {
                          final gw = ref.read(fastApiGatewayProvider);
                          final token = ref
                              .read(supabaseClientProvider)
                              .auth
                              .currentSession
                              ?.accessToken;
                          try {
                            final updated = await gw.approveAgentRun(
                              runId: run['run_id'].toString(),
                              doctorId: run['doctor_id']?.toString() ?? '',
                              approveReminders: false,
                              approveFollowups: true,
                              approveMemo: false,
                              authJwt: token,
                            );
                            if (mounted && updated != null) {
                              setState(() => _agentRunRecord = updated);
                            }
                          } catch (e) {
                            if (mounted) {
                              setState(() => _agentError = 'Follow-up approval failed: $e');
                            }
                          }
                        },
                        icon: const Icon(Icons.event_available_outlined, size: 14),
                        label: const Text('Approve Follow-up', style: TextStyle(fontSize: 11.5)),
                      ),
                    ),
                ],
              ),
            ],
          ],
        ],
      ),
    );
  }

  Future<void> _pollPatientInCallApprovals() async {
    final auth = ref.read(authControllerProvider);
    final gw = ref.read(fastApiGatewayProvider);
    final patientId = auth.user?.id ?? '';
    final activeCallId = (_activeSession?.id ?? widget.callSession?.id ?? '').trim();
    if (patientId.isEmpty ||
        activeCallId.isEmpty ||
        !gw.isConfigured ||
        auth.role == UserRole.doctor) {
      return;
    }
    try {
      final token =
          ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
      final reminders = await gw.fetchPatientReminders(
        patientId: patientId,
        consultationId: activeCallId,
        approvedOnly: true,
        authJwt: token,
      );
      final followups = await gw.fetchPatientFollowups(
        patientId: patientId,
        consultationId: activeCallId,
        approvedOnly: true,
        authJwt: token,
      );
      if (!mounted) return;
      for (final r in reminders) {
        final cid = r['consultation_id']?.toString().trim() ?? '';
        if (cid != activeCallId) continue;
        final id = r['id']?.toString() ?? '';
        if (id.isEmpty || _seenInCallApprovedIds.contains(id) || !mounted) continue;
        _seenInCallApprovedIds.add(id);
        await showDialog<void>(
          context: context,
          barrierDismissible: true,
          builder: (ctx) => AlertDialog(
            backgroundColor: CedalionColors.darkSurfaceElevated,
            title: const Text(
              'Your doctor has set a medicine reminder.',
              style: TextStyle(color: CedalionColors.cream, fontSize: 16),
            ),
            content: Text(
              'Medicine: ${r['medication_name'] ?? r['title'] ?? 'Medication'}\n'
              'Dosage: ${r['dose'] ?? ''}${r['unit'] ?? ''}\n'
              'Schedule: ${r['frequency'] ?? 'As directed'}\n'
              'Time: ${r['time_of_day'] ?? 'To be confirmed'}',
              style: const TextStyle(color: CedalionColors.cream, fontSize: 13),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(ctx).pop(),
                child: const Text("I'll check later"),
              ),
              ElevatedButton(
                onPressed: () => Navigator.of(ctx).pop(),
                child: const Text('Confirm'),
              ),
            ],
          ),
        );
      }
      for (final f in followups) {
        final cid = f['consultation_id']?.toString().trim() ?? '';
        if (cid != activeCallId) continue;
        final id = f['id']?.toString() ?? '';
        if (id.isEmpty || _seenInCallApprovedIds.contains(id) || !mounted) continue;
        _seenInCallApprovedIds.add(id);
        await showDialog<void>(
          context: context,
          barrierDismissible: true,
          builder: (ctx) => AlertDialog(
            backgroundColor: CedalionColors.darkSurfaceElevated,
            title: const Text(
              'Your doctor has scheduled a follow-up.',
              style: TextStyle(color: CedalionColors.cream, fontSize: 16),
            ),
            content: Text(
              'Date: ${f['resolved_date'] ?? f['target_date_expression'] ?? 'TBD'}\n'
              'Details: ${f['checkin_prompt'] ?? f['purpose'] ?? ''}',
              style: const TextStyle(color: CedalionColors.cream, fontSize: 13),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.of(ctx).pop(),
                child: const Text("I'll check later"),
              ),
              ElevatedButton(
                onPressed: () => Navigator.of(ctx).pop(),
                child: const Text('Confirm'),
              ),
            ],
          ),
        );
      }
    } catch (_) {}
  }

  @override
  void dispose() {
    _timer?.cancel();
    _approvedItemsTimer?.cancel();
    _seenInCallApprovedIds.clear();
    _frameCaptureTimer?.cancel();
    _micRecorder?.dispose();
    _msgCtrl.dispose();
    _recogSub?.cancel();
    _doctorSignedSub?.cancel();
    _metricsSub?.cancel();
    _painReportSub?.cancel();
    _transcriptChannel?.unsubscribe();
    unawaited(_aiGateway?.disconnect() ?? Future.value());
    _rtcController?.removeListener(_onRtcChanged);
    _rtcController?.dispose();
    super.dispose();
  }

  String _formatElapsed() {
    final m = (_elapsedSeconds ~/ 60).toString().padLeft(2, '0');
    final s = (_elapsedSeconds % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  Future<void> _sendDoctorReply() async {
    final session = _activeSession ?? widget.callSession;
    final auth = ref.read(authControllerProvider);
    final text = _msgCtrl.text.trim();
    if (session == null || auth.user == null || text.isEmpty) return;

    final sourceMode = _doctorInputSourceMode;
    _doctorInputSourceMode = 'typed';
    _msgCtrl.clear();

    final msgId = 'doc-${_uuid.v4().substring(0, 12)}';
    final gw = ref.read(fastApiGatewayProvider);
    bool deliveredWs = false;
    if (gw.isConnected) {
      deliveredWs = await gw.sendDoctorTextWs(
        text: text,
        messageId: msgId,
        sourceMode: sourceMode,
        fallbackMode: 'english_fingerspelling',
      );
    }
    if (!deliveredWs && gw.isConfigured) {
      final token =
          ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
      await gw.confirmAndBroadcastDoctorResponse(
        consultationId: session.id,
        text: text,
        sourceMode: sourceMode,
        authJwt: token,
      );
    }

    await ref.read(clinicalRepoProvider).insertTranscript(
          callSessionId: session.id,
          speakerId: auth.user!.id,
          speakerRole: 'doctor',
          text: text,
          translationLabel: 'Clinician Confirmed -> Sign-Kit',
          confidence: 1.0,
          isConfirmedByPatient: true,
        );
    unawaited(_runClinicalAgentForConsultation(latestDoctorText: text));
  }

  Future<void> _runClinicalAgentForConsultation({
    String? latestDoctorText,
  }) async {
    final session = _activeSession ?? widget.callSession;
    final auth = ref.read(authControllerProvider);
    final gw = ref.read(fastApiGatewayProvider);
    if (session == null || auth.user == null || !gw.isConfigured) return;

    if (mounted) {
      setState(() {
        _agentLoading = true;
        _agentError = null;
      });
    }

    try {
      final segments = <Map<String, dynamic>>[];
      for (var i = 0; i < _transcripts.length; i++) {
        final t = _transcripts[i];
        final cleanText = t.text.trim();
        if (cleanText.isEmpty) continue;
        final rawId = t.id.trim().isNotEmpty ? t.id.trim() : 'seg-$i';
        final segId = rawId.length > 128 ? rawId.substring(0, 128) : rawId;
        final boundedText =
            cleanText.length > 4000 ? cleanText.substring(0, 4000) : cleanText;
        segments.add({
          'segment_id': segId,
          'speaker': t.isDoctor ? 'doctor' : 'patient',
          'text': boundedText,
          'confirmed': true,
        });
      }
      if (latestDoctorText != null &&
          latestDoctorText.trim().isNotEmpty &&
          !segments.any((s) => s['text'] == latestDoctorText.trim())) {
        final cleanLatest = latestDoctorText.trim();
        segments.add({
          'segment_id': 'doc-${DateTime.now().millisecondsSinceEpoch}',
          'speaker': 'doctor',
          'text': cleanLatest.length > 4000
              ? cleanLatest.substring(0, 4000)
              : cleanLatest,
          'confirmed': true,
        });
      }
      if (segments.isEmpty ||
          session.patientId.trim().isEmpty ||
          session.doctorId.trim().isEmpty) {
        if (mounted) setState(() => _agentLoading = false);
        return;
      }
      final token =
          ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
      final res = await gw.processConsultationWithAgent(
        consultationId: session.id,
        patientId: session.patientId,
        doctorId: session.doctorId,
        transcriptSegments: segments,
        authJwt: token,
      );
      if (!mounted) return;
      setState(() {
        _agentRunRecord = res;
        _agentLoading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _agentLoading = false;
        _agentError = 'Agent unavailable: ${FastApiAiGateway.formatApiError(e)}';
      });
    }
  }

  void _speakPatientMessageOnce(String messageId, String text) {
    final auth = ref.read(authControllerProvider);
    if (auth.role != UserRole.doctor) return;
    final id = messageId.trim();
    final clean = text.trim();
    if (id.isEmpty || clean.isEmpty) return;
    if (!_spokenPatientMessageIds.add(id)) return;
    _doctorTts.speak(clean);
  }

  Future<void> _toggleDoctorVoiceInput() async {
    final rec = _micRecorder;
    if (rec == null || !rec.isSupported) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Voice dictation is unavailable on this platform. Please type your reply.',
            ),
          ),
        );
      }
      return;
    }
    if (_isRecordingDoctorVoice) {
      setState(() {
        _isRecordingDoctorVoice = false;
        _isTranscribingDoctorVoice = true;
      });
      final bytes = await rec.stopRecording();
      final gw = ref.read(fastApiGatewayProvider);
      if (bytes != null && bytes.isNotEmpty && gw.isConfigured) {
        final token =
            ref.read(supabaseClientProvider).auth.currentSession?.accessToken;
        final transcript = await gw.transcribeDoctorAudio(
          audioBytes: bytes,
          filename: 'doctor_speech.webm',
          authJwt: token,
        );
        if (mounted) {
          if (transcript != null && transcript.trim().isNotEmpty) {
            setState(() {
              _msgCtrl.text = transcript.trim();
              _doctorInputSourceMode = 'mic_edited';
            });
          } else {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(
                content: Text(
                  'No speech detected or Whisper transcription failed. You can type your reply.',
                ),
              ),
            );
          }
        }
      }
      if (mounted) setState(() => _isTranscribingDoctorVoice = false);
    } else {
      final micEnabled = _rtcController?.state.micEnabled ?? true;
      if (!micEnabled) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text(
                'Microphone is muted. Unmute to speak, or type your message.',
              ),
            ),
          );
        }
        return;
      }
      final started = await rec.startRecording();
      if (mounted) {
        if (started) {
          setState(() => _isRecordingDoctorVoice = true);
        } else {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text(
                'Microphone permission denied or unavailable. Please type your reply.',
              ),
            ),
          );
        }
      }
    }
  }

  void _openPatientPainMapSheet() {
    final session = _activeSession ?? widget.callSession;
    final auth = ref.read(authControllerProvider);
    if (session == null || auth.user == null) return;

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(
          18,
          14,
          18,
          MediaQuery.of(ctx).viewInsets.bottom + 24,
        ),
        child: SingleChildScrollView(
          child: InteractiveBodyPainSelector(
            onConfirmSend: (submission) async {
              final primary = submission.selectedRegions.first;
              final msgId = 'pain-${_uuid.v4().substring(0, 12)}';
              final viewStr =
                  submission.view == BodySide.back ? 'back' : 'front';
              final gw = ref.read(fastApiGatewayProvider);
              final serializedRegions = submission.regionDetails.isNotEmpty
                  ? submission.regionDetails
                  : [
                      for (final r in submission.selectedRegions)
                        {
                          'body_region': r.id,
                          'body_region_label': r.label,
                          'side': r.laterality,
                          'view': r.side == BodySide.back ? 'back' : 'front',
                          'symptom': submission.symptom,
                          if (submission.intensity != null)
                            'intensity': submission.intensity,
                          if (submission.duration.isNotEmpty)
                            'duration': submission.duration,
                          if (submission.note.isNotEmpty) 'note': submission.note,
                        },
                    ];
              if (gw.isConfigured) {
                final wsSent = await gw.sendPainReport(
                  messageId: msgId,
                  bodyRegion: primary.id,
                  bodyRegionLabel: primary.label,
                  side: primary.laterality,
                  view: viewStr,
                  symptom: submission.symptom,
                  intensity: submission.intensity,
                  duration: submission.duration,
                  note: submission.note,
                  regions: serializedRegions,
                );
                if (!wsSent) {
                  final token = ref
                      .read(supabaseClientProvider)
                      .auth
                      .currentSession
                      ?.accessToken;
                  await gw.submitPainReportHttp(
                    callSessionId: session.id,
                    messageId: msgId,
                    bodyRegion: primary.id,
                    bodyRegionLabel: primary.label,
                    side: primary.laterality,
                    view: viewStr,
                    symptom: submission.symptom,
                    intensity: submission.intensity,
                    duration: submission.duration,
                    note: submission.note,
                    regions: serializedRegions,
                    authJwt: token,
                  );
                }
              }
              if (!_seenPainReportIds.contains(msgId)) {
                _seenPainReportIds.add(msgId);
              }
              final clinicalRepo = ref.read(clinicalRepoProvider);
              for (final r in submission.selectedRegions) {
                ref.read(painLogsProvider.notifier).addPainEntry(
                      region: r,
                      intensity: submission.intensity ?? 5,
                      painType: submission.symptom.replaceAll('_', ' '),
                      duration: submission.duration.isNotEmpty
                          ? submission.duration
                          : 'Today',
                    );
                try {
                  await clinicalRepo.insertPainLog(
                    patientId: auth.user!.id,
                    region: r,
                    intensity: submission.intensity ?? 5,
                    painType: submission.symptom.replaceAll('_', ' '),
                    duration: submission.duration.isNotEmpty
                        ? submission.duration
                        : 'Today',
                  );
                } catch (_) {}
              }
              final joined = submission.selectedRegions
                  .map((r) => r.label.toLowerCase())
                  .join(', ');
              final intensityPart = submission.intensity != null
                  ? ', intensity ${submission.intensity}/10'
                  : '';
              final durationPart = submission.duration.isNotEmpty
                  ? ', duration ${submission.duration}'
                  : '';
              final notePart = submission.note.isNotEmpty
                  ? ' Note: ${submission.note}'
                  : '';
              await ref.read(clinicalRepoProvider).insertTranscript(
                    callSessionId: session.id,
                    speakerId: auth.user!.id,
                    speakerRole: 'patient',
                    text:
                        'Patient reports ${submission.symptom.replaceAll('_', ' ')} in the $joined$intensityPart$durationPart.$notePart (Patient-reported, not a diagnosis.)',
                    translationLabel: 'Patient Touch Pain Report',
                    confidence: 1.0,
                    isConfirmedByPatient: true,
                  );
              if (ctx.mounted) Navigator.pop(ctx);
              if (mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  const SnackBar(
                    content: Text('Pain report sent to your Doctor.'),
                  ),
                );
              }
            },
          ),
        ),
      ),
    );
  }

  Future<void> _confirmRecognizedPatientSign({required bool approved}) async {
    final session = _activeSession ?? widget.callSession;
    final auth = ref.read(authControllerProvider);
    final recog = _latestPatientSign;
    if (session == null || auth.user == null || recog == null) return;

    final gw = ref.read(fastApiGatewayProvider);
    await gw.sendConsultationEvent({
      'type': 'uncertainty_confirmation',
      'approved': approved,
      'text': recog.text,
      'confidence': recog.confidence,
    });

    if (approved && recog.text.trim().isNotEmpty) {
      await ref.read(clinicalRepoProvider).insertTranscript(
            callSessionId: session.id,
            speakerId: session.patientId,
            speakerRole: 'patient',
            text: recog.text.trim(),
            translationLabel: 'ISL Sign Recognized (Doctor Confirmed)',
            confidence: recog.confidence,
            isConfirmedByPatient: true,
          );
    } else if (!approved) {
      _msgCtrl.text = 'Could you please repeat that sign clearly?';
      await _sendDoctorReply();
    }
    if (mounted) setState(() => _latestPatientSign = null);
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
    final isMediaActive = rtcState.phase == WebRtcConnectionPhase.connected &&
        rtcState.hasAnyRemoteMedia;
    final roleSubtitleText = isDoctor
        ? (_latestPatientSign?.text.isNotEmpty == true
            ? _latestPatientSign!.text
            : _transcripts.where((t) => !t.isDoctor).lastOrNull?.text)
        : (_latestAvatarCmd?.sourceText.isNotEmpty == true
            ? _latestAvatarCmd!.sourceText
            : _transcripts.where((t) => t.isDoctor).lastOrNull?.text);
    final activeStepLabel = _avatarProgress.currentLetter.isNotEmpty
        ? 'Word: ${_avatarProgress.currentWord} • Letter: ${_avatarProgress.currentLetter} (${_avatarProgress.modeLabel})'
        : (_avatarProgress.currentWord.isNotEmpty
            ? 'Signing: ${_avatarProgress.currentWord} (${_avatarProgress.modeLabel})'
            : ((_latestAvatarCmd?.hasFingerspelling ?? false)
                ? 'Mode: English Fingerspelling (not ISL)'
                : 'Sign-Kit Ready (${a11y.signLanguageDialect})'));

    Widget buildRemoteVideo({double? height}) {
      return ClipRRect(
        borderRadius: BorderRadius.circular(20),
        child: Container(
          height: height,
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
                  objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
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
                        '${rtcState.statusLabel} ($remoteName)',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          color: CedalionColors.textOnDarkMuted,
                          fontSize: 12.5,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'WS:${rtcState.wsConnected ? "on" : "off"} · SB:${rtcState.supabaseSubscribed ? "on" : "off"} · SDP:${rtcState.offerExchanged ? "offer" : "-"}/${rtcState.answerExchanged ? "ans" : "-"} · ICE:${rtcState.localIceCount}/${rtcState.remoteIceCount}',
                        style: const TextStyle(
                          color: CedalionColors.textOnDarkMuted,
                          fontSize: 10.5,
                        ),
                      ),
                    ],
                  ),
                ),
              if (isDoctor &&
                  _showMetricsDashboard &&
                  _metrics?.skeletonOverlay != null)
                IgnorePointer(
                  child: CustomPaint(
                    painter: _SkeletonOverlayPainter(
                      overlay: _metrics!.skeletonOverlay!,
                    ),
                  ),
                ),
              Positioned(
                left: 10,
                top: 10,
                child: CedalionStatusPill(
                  label: rtcState.remoteMicEnabled
                      ? remoteName
                      : '$remoteName (Muted)',
                  backgroundColor: Colors.black.withValues(alpha: 0.6),
                  foregroundColor: CedalionColors.cream,
                ),
              ),
            ],
          ),
        ),
      );
    }

    String patientFriendlyStatusText() {
      if (!rtcState.cameraEnabled || !rtcState.localVideoReady) {
        return 'Camera ready';
      }
      final m = _metrics;
      if (m == null) return 'Looking for hands';
      if ((m.handsDetected ?? 0) > 0) {
        return 'Ready to recognize signs';
      }
      if (_consecutiveEmptyHandFrames >= 8) {
        return 'Please adjust your position';
      }
      return 'Looking for hands';
    }

    bool patientHandsReady() {
      final m = _metrics;
      return rtcState.cameraEnabled &&
          rtcState.localVideoReady &&
          m != null &&
          (m.handsDetected ?? 0) > 0;
    }

    String doctorRecognitionStateLabel() {
      final sign = _latestPatientSign;
      if (sign != null && sign.text.isNotEmpty) {
        if (sign.needsConfirmation && sign.confidence < 0.55) {
          return 'Uncertain Recognition · Patient Confirmation Required';
        }
        if (sign.isPartial && !sign.isStable) {
          return 'Partial Recognition';
        }
        return sign.needsConfirmation
            ? 'Final Recognized Text · Confirm Required'
            : 'Final Recognized Text';
      }
      final m = _metrics;
      if (m != null) {
        if (m.stage == 'no_hands_detected') return 'Looking for Patient Hands';
        if (m.stage == 'collecting_window') return 'Analyzing Sign Window';
        if (m.stage == 'uncertain_low_confidence') {
          return 'Uncertain Recognition · Clarification Needed';
        }
      }
      return 'Waiting for Patient Signs';
    }

    String doctorRecognitionMessage() {
      final sign = _latestPatientSign;
      if (sign != null && sign.text.isNotEmpty) {
        final confPct = (sign.confidence * 100).round();
        final modeNote = sign.isIsolatedBaseline
            ? 'Isolated sign baseline — not continuous sentence recognition'
            : sign.modelMode;
        if (sign.needsConfirmation && sign.confidence < 0.55) {
          return 'Patient (uncertain): "${sign.text}" · Confidence: $confPct% · ${sign.clarificationPrompt ?? "Ask patient to repeat."}\n($modeNote)';
        }
        return 'Patient: ${sign.text}\nConfidence: $confPct% · Status: ${sign.isStable ? "Final / Needs confirmation" : "Partial"} ($modeNote)';
      }
      final m = _metrics;
      if (m != null) {
        if (m.stage == 'no_hands_detected') {
          if (m.failureReason == 'low_light') {
            return 'Low lighting in patient video. Ask patient to face brighter light.';
          }
          if (m.failureReason == 'blurry_frame') {
            return 'Patient camera frame appears blurry/moving. Ask patient to hold steady.';
          }
          if (m.failureReason == 'hands_out_of_frame_pose_only') {
            return 'Upper body pose detected (${m.poseLandmarks ?? 0}/33 pts). Keep your signing hand(s) visible in frame (1 hand for one-hand signs, 2 hands for two-hand signs).';
          }
          return 'No hands detected in patient video yet. Ask patient to keep their face, upper body, and signing hand(s) visible.';
        }
        if (m.stage == 'collecting_window') {
          return 'Signing hand(s) visible (${m.handsDetected ?? 0}/2). Collecting frames (${m.bufferDepth ?? 0}/${m.windowSize ?? 16})...';
        }
        if (m.stage == 'uncertain_low_confidence') {
          return 'Signing hand(s) visible, but sign confidence is low (${((m.confidence ?? 0.0) * 100).round()}%). Ask patient to repeat clearly.';
        }
        if (m.stage == 'isolated_candidate' && m.lastRawGloss != null) {
          return 'Patient: ${m.lastRawGloss}\nConfidence: ${((m.confidence ?? 0.0) * 100).round()}% · Status: Candidate (${m.stabilityProgress ?? "0/2"})';
        }
      }
      return aiGateway.isConfigured
          ? 'Sign recognition ready. Patient signs appear here in real time.'
          : 'Sign-to-Text WS not configured. Patient text messages appear in transcript.';
    }

    Widget buildLocalPreviewCard() {
      final handsOk = patientHandsReady();
      final statusLabel = patientFriendlyStatusText();
      return ClipRRect(
        borderRadius: BorderRadius.circular(18),
        child: Container(
          decoration: BoxDecoration(
            color: const Color(0xFF0A1310),
            borderRadius: BorderRadius.circular(18),
            border: Border.all(
              color: !isDoctor && handsOk
                  ? const Color(0xFF4AD27C)
                  : CedalionColors.darkBorder,
            ),
          ),
          child: Stack(
            fit: StackFit.expand,
            children: [
              if (rtc != null && rtcState.localVideoReady && rtcState.cameraEnabled)
                RTCVideoView(
                  rtc.localRenderer,
                  mirror: rtcState.isFrontCamera,
                  objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
                )
              else
                const Center(
                  child: Icon(
                    Icons.videocam_off_rounded,
                    color: CedalionColors.textOnDarkMuted,
                    size: 30,
                  ),
                ),
              if (!isDoctor && rtcState.cameraEnabled)
                Positioned.fill(
                  child: IgnorePointer(
                    child: CustomPaint(
                      painter: _FramingGuidePainter(handsReady: handsOk),
                    ),
                  ),
                ),
              Positioned(
                left: 8,
                top: 8,
                right: 8,
                child: Row(
                  children: [
                    Flexible(
                      child: CedalionStatusPill(
                        label: isDoctor ? 'You (Doctor)' : statusLabel,
                        backgroundColor: Colors.black.withValues(alpha: 0.65),
                        foregroundColor: !isDoctor && handsOk
                            ? const Color(0xFF4AD27C)
                            : CedalionColors.cream,
                      ),
                    ),
                  ],
                ),
              ),
              if (!isDoctor)
                Positioned(
                  left: 8,
                  right: 8,
                  bottom: 8,
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (_latestPatientSign != null &&
                          _latestPatientSign!.glossSequence.isNotEmpty &&
                          handsOk)
                        Align(
                          alignment: Alignment.centerRight,
                          child: InkWell(
                            onTap: () async {
                              await aiGateway.finalizePatientStream();
                            },
                            child: CedalionStatusPill(
                              label: 'Send "${_latestPatientSign!.glossSequence.first}"',
                              backgroundColor: CedalionColors.primary.withValues(alpha: 0.92),
                              foregroundColor: CedalionColors.cream,
                            ),
                          ),
                        ),
                      const SizedBox(height: 4),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                        decoration: BoxDecoration(
                          color: Colors.black.withValues(alpha: 0.62),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: const Text(
                          'Keep your face, upper body and signing hand(s) visible.',
                          textAlign: TextAlign.center,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: CedalionColors.cream,
                            fontSize: 10,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
      );
    }

    Widget buildRoleAiPanel({required bool compactHeader}) {
      final sign = _latestPatientSign;
      final bool isUncertain =
          sign != null && sign.needsConfirmation && sign.confidence < 0.55;
      final bool isPartial = sign != null && sign.isPartial && !sign.isStable;
      final bool showDemoFallback = isDoctor &&
          shouldShowDemoRecognition(
            enabled: _demoRecognitionEnabled,
            liveSign: sign,
            metrics: _metrics,
          );
      final Color bubbleBorder = sign == null
          ? CedalionColors.darkBorder
          : (isUncertain
              ? CedalionColors.terracotta
              : (isPartial
                  ? CedalionColors.goldAccent
                  : const Color(0xFF4AD27C)));

      return Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: CedalionColors.darkSurfaceElevated,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(
            color: isDoctor ? bubbleBorder : CedalionColors.darkBorder,
          ),
        ),
        child: isDoctor
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Row(
                    children: [
                      const Icon(
                        Icons.sign_language_rounded,
                        size: 16,
                        color: CedalionColors.goldAccent,
                      ),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          doctorRecognitionStateLabel(),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            color: CedalionColors.cream,
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: CedalionColors.darkSurface,
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: bubbleBorder.withValues(alpha: 0.7)),
                    ),
                    child: Text(
                      doctorRecognitionMessage(),
                      style: const TextStyle(
                        color: CedalionColors.cream,
                        fontSize: 12.5,
                        height: 1.35,
                      ),
                    ),
                  ),
                  if (showDemoFallback)
                    DemoRecognitionPanel(
                      samples: _demoRecognitionSamples,
                      selectedIndex: _demoSampleIndex,
                      liveConfidence: sign?.confidence ?? _metrics?.confidence,
                    ),
                  if (sign != null && !showDemoFallback) ...[
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      children: [
                        ElevatedButton.icon(
                          onPressed: () =>
                              _confirmRecognizedPatientSign(approved: true),
                          style: ElevatedButton.styleFrom(
                            backgroundColor: CedalionColors.primary,
                            foregroundColor: CedalionColors.cream,
                            padding: const EdgeInsets.symmetric(
                              horizontal: 12,
                              vertical: 6,
                            ),
                            minimumSize: const Size(0, 32),
                          ),
                          icon: const Icon(Icons.check_rounded, size: 15),
                          label: const Text('Confirm to Transcript', style: TextStyle(fontSize: 12)),
                        ),
                        OutlinedButton.icon(
                          onPressed: () =>
                              _confirmRecognizedPatientSign(approved: false),
                          style: OutlinedButton.styleFrom(
                            foregroundColor: CedalionColors.goldAccent,
                            side: const BorderSide(color: CedalionColors.goldAccent),
                            padding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 6,
                            ),
                            minimumSize: const Size(0, 32),
                          ),
                          icon: const Icon(Icons.refresh_rounded, size: 15),
                          label: const Text('Ask to Repeat', style: TextStyle(fontSize: 12)),
                        ),
                      ],
                    ),
                  ],
                ],
              )
            : SignKitAvatarPanel(
                embedUrl: aiGateway.buildAvatarEmbedUrl(
                  consultationId: (_activeSession ?? session).id,
                  speedMultiplier: a11y.avatarSpeed,
                  clean: true,
                ),
                latestCommand: _latestAvatarCmd,
                speedMultiplier: a11y.avatarSpeed,
                dialectLabel: a11y.signLanguageDialect,
                compactHeader: compactHeader,
                onProgressChanged: (prog) {
                  if (mounted) setState(() => _avatarProgress = prog);
                },
                onCycleSpeed: () {
                  final speeds = [0.75, 1.0, 1.25, 1.5];
                  final next = (speeds.indexOf(a11y.avatarSpeed) + 1) % speeds.length;
                  ref.read(accessibilityProvider.notifier).setAvatarSpeed(speeds[next]);
                },
              ),
      );
    }

    Widget buildPatientSubtitleBar() {
      final hasDoctorMsg =
          roleSubtitleText != null && roleSubtitleText.trim().isNotEmpty;
      return Container(
        width: double.infinity,
        margin: const EdgeInsets.symmetric(horizontal: 14),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        decoration: BoxDecoration(
          color: const Color(0xFF060E0B),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: _avatarProgress.isPlaying
                ? CedalionColors.goldAccent
                : CedalionColors.darkBorder,
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              activeStepLabel,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(
                color: CedalionColors.goldAccent,
                fontSize: 11.5,
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              hasDoctorMsg
                  ? roleSubtitleText
                  : 'Doctor replies and avatar captions appear here automatically.',
              style: TextStyle(
                color: hasDoctorMsg
                    ? Colors.white
                    : CedalionColors.textOnDarkMuted,
                fontSize: 14.5,
                fontWeight: hasDoctorMsg ? FontWeight.w700 : FontWeight.w500,
                height: 1.35,
              ),
            ),
          ],
        ),
      );
    }

    Widget buildDoctorClinicalTools() {
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14),
        child: Row(
          children: [
            _Tile(
              icon: Icons.edit_note_rounded,
              label: 'Smart Memo',
              onTap: _openSmartMemoAuthorSheet,
            ),
            const SizedBox(width: 8),
            _Tile(
              icon: Icons.folder_shared_outlined,
              label: 'Records',
              onTap: _openDoctorClinicalRecordsSheet,
            ),
          ],
        ),
      );
    }

    Widget buildSharedIslKeywordPanel({required bool isDoctor}) {
      final sid = _activeSession?.id ?? widget.callSession?.id ?? 'cedalion-demo-01';
      return IslKeywordBufferPanel(
        sessionId: sid,
        isDoctor: isDoctor,
        onSendComposedToDoctor: isDoctor
            ? null
            : (sentence, keywords) async {
                final label = keywords.join(' ');
                final auth = ref.read(authControllerProvider);
                final finalMsg = sentence.isNotEmpty ? sentence : label;
                final msgId = 'pat-${_uuid.v4().substring(0, 12)}';
                final nowLabel = TimeOfDay.now().format(context);
                final messenger = ScaffoldMessenger.of(context);
                final gw = ref.read(fastApiGatewayProvider);
                final token = ref
                    .read(supabaseClientProvider)
                    .auth
                    .currentSession
                    ?.accessToken;
                // 1. Broadcast immediately over the demo's consultation WS room
                //    so Doctor receives & speaks the sentence in real time.
                if (gw.isConfigured) {
                  unawaited(
                    gw.broadcastPatientRecognition(
                      consultationId: sid,
                      messageId: msgId,
                      clinicalEnglish: finalMsg,
                      keywords: keywords,
                      confidence: 1.0,
                      needsConfirmation: false,
                      authJwt: token,
                    ),
                  );
                }
                // 2. Persist to Supabase transcript history.
                try {
                  if (auth.user != null) {
                    await ref.read(clinicalRepoProvider).insertTranscript(
                          callSessionId: sid,
                          speakerId: auth.user!.id,
                          speakerRole: 'patient',
                          text: finalMsg,
                          translationLabel: 'Confirmed ISL: $label',
                          confidence: 1.0,
                          isConfirmedByPatient: true,
                        );
                  }
                } catch (_) {}
                if (mounted) {
                  setState(() {
                    _transcripts.add(
                      TranscriptEntry(
                        id: msgId,
                        isDoctor: false,
                        speakerLabel: 'Patient (ISL)',
                        timestampLabel: nowLabel,
                        text: finalMsg,
                        translationLabel: 'Confirmed Keywords: $label',
                        isConfirmedByPatient: true,
                      ),
                    );
                  });
                  messenger.showSnackBar(
                    SnackBar(content: Text('Sent to doctor: $finalMsg')),
                  );
                }
              },
      );
    }

    Widget buildPatientPainActionBar() {
      final painBtn = Padding(
        padding: const EdgeInsets.symmetric(horizontal: 14),
        child: SizedBox(
          width: double.infinity,
          child: ElevatedButton.icon(
            onPressed: _openPatientPainMapSheet,
            style: ElevatedButton.styleFrom(
              backgroundColor: CedalionColors.darkSurfaceElevated,
              foregroundColor: CedalionColors.cream,
              side: const BorderSide(color: CedalionColors.goldAccent),
              padding: const EdgeInsets.symmetric(vertical: 12),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
              ),
            ),
            icon: const Icon(
              Icons.accessibility_new_rounded,
              color: CedalionColors.goldAccent,
            ),
            label: const Text(
              'Touch Body to Report Pain',
              style: TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
            ),
          ),
        ),
      );
      return Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          painBtn,
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            child: buildSharedIslKeywordPanel(isDoctor: false),
          ),
        ],
      );
    }

    Widget buildDoctorTranscriptPanel({required bool inScrollView}) {
      final listWidget = _transcripts.isEmpty
          ? const Center(
              child: Text(
                'Patient sign confirmations, pain reports, and doctor replies appear here.',
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: CedalionColors.textOnDarkMuted,
                  fontSize: 12.5,
                ),
              ),
            )
          : ListView.separated(
              itemCount: _transcripts.length,
              separatorBuilder: (_, _) => const Divider(height: 12),
              itemBuilder: (_, idx) {
                final t = _transcripts[idx];
                return Container(
                  padding: const EdgeInsets.all(8),
                  decoration: BoxDecoration(
                    color: t.isDoctor
                        ? CedalionColors.primary.withValues(alpha: 0.22)
                        : CedalionColors.darkSurfaceElevated,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Text(
                            t.speakerLabel,
                            style: TextStyle(
                              color: t.isDoctor
                                  ? CedalionColors.goldAccent
                                  : const Color(0xFF4AD27C),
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
                          fontSize: 13,
                        ),
                      ),
                    ],
                  ),
                );
              },
            );

      return Container(
        margin: const EdgeInsets.symmetric(horizontal: 14),
        padding: const EdgeInsets.fromLTRB(10, 8, 10, 8),
        decoration: BoxDecoration(
          color: CedalionColors.darkSurface,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: CedalionColors.darkBorder),
        ),
        child: Column(
          mainAxisSize: inScrollView ? MainAxisSize.min : MainAxisSize.max,
          children: [
            Row(
              children: [
                Text(
                  'Conversation Transcript (${_transcripts.length})',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            if (inScrollView)
              SizedBox(height: 150, child: listWidget)
            else
              Expanded(child: listWidget),
            const SizedBox(height: 6),
            Row(
              children: [
                if (_micRecorder?.isSupported ?? false)
                  IconButton(
                    tooltip: _isRecordingDoctorVoice
                        ? 'Stop speech & transcribe'
                        : 'Speak reply (Whisper STT)',
                    style: IconButton.styleFrom(
                      backgroundColor: _isRecordingDoctorVoice
                          ? CedalionColors.emergencyRed
                          : CedalionColors.darkSurfaceElevated,
                    ),
                    icon: _isTranscribingDoctorVoice
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: CedalionColors.goldAccent,
                            ),
                          )
                        : Icon(
                            _isRecordingDoctorVoice
                                ? Icons.stop_rounded
                                : Icons.mic_none_rounded,
                            size: 18,
                            color: CedalionColors.cream,
                          ),
                    onPressed:
                        _isTranscribingDoctorVoice ? null : _toggleDoctorVoiceInput,
                  ),
                if (_micRecorder?.isSupported ?? false) const SizedBox(width: 6),
                Expanded(
                  child: TextField(
                    controller: _msgCtrl,
                    style: const TextStyle(fontSize: 13),
                    onSubmitted: (_) => _sendDoctorReply(),
                    decoration: const InputDecoration(
                      isDense: true,
                      contentPadding:
                          EdgeInsets.symmetric(horizontal: 12, vertical: 9),
                      hintText: 'Type or speak English reply to patient avatar...',
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                ElevatedButton.icon(
                  style: ElevatedButton.styleFrom(
                    backgroundColor: CedalionColors.primary,
                    foregroundColor: CedalionColors.cream,
                    padding:
                        const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  ),
                  icon: const Icon(Icons.send_rounded, size: 16),
                  label: const Text('Send'),
                  onPressed: _sendDoctorReply,
                ),
              ],
            ),
          ],
        ),
      );
    }

    Widget buildCallControls() {
      return Padding(
        padding: const EdgeInsets.fromLTRB(22, 8, 22, 10),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceEvenly,
          children: [
            _CallBtn(
              icon: rtcState.micEnabled ? Icons.mic_rounded : Icons.mic_off_rounded,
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
                child: const Icon(Icons.call_end_rounded, color: Colors.white),
              ),
            ),
            _CallBtn(
              icon: Icons.cameraswitch_rounded,
              isOff: false,
              onTap: () => rtc?.switchCamera(),
            ),
          ],
        ),
      );
    }

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) {
            final maxH = constraints.maxHeight;
            final isDesktopTwoCol = constraints.maxWidth >= 780;
            final remoteHeight = _isFullscreenRemote
                ? (maxH * 0.36).clamp(200.0, 290.0)
                : (isMediaActive
                    ? (maxH * 0.25).clamp(165.0, 225.0)
                    : (maxH * 0.23).clamp(155.0, 200.0));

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
                            onPressed: _retryOrReconcileSession,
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

                // Reconstructed Responsive Body (Mobile Portrait vs Two-Column Desktop)
                Expanded(
                  child: !isDoctor
                      // PATIENT INTERFACE: Mobile-first simple 3D Avatar + Subtitles + Guided Self-Camera + Remote + Pain Button
                      ? Column(
                          children: [
                            Expanded(
                              child: SingleChildScrollView(
                                physics: const BouncingScrollPhysics(),
                                child: Column(
                                  children: [
                                    Padding(
                                      padding: const EdgeInsets.symmetric(horizontal: 14),
                                      child: SizedBox(
                                        height: (maxH * 0.31).clamp(190.0, 290.0),
                                        width: double.infinity,
                                        child: buildRoleAiPanel(compactHeader: false),
                                      ),
                                    ),
                                    const SizedBox(height: 6),
                                    buildPatientSubtitleBar(),
                                    const SizedBox(height: 8),
                                    Padding(
                                      padding: const EdgeInsets.symmetric(horizontal: 14),
                                      child: SizedBox(
                                        height: (maxH * 0.22).clamp(145.0, 200.0),
                                        child: Row(
                                          children: [
                                            Expanded(
                                              flex: 6,
                                              child: buildLocalPreviewCard(),
                                            ),
                                            const SizedBox(width: 8),
                                            Expanded(
                                              flex: 4,
                                              child: buildRemoteVideo(),
                                            ),
                                          ],
                                        ),
                                      ),
                                    ),
                                    const SizedBox(height: 8),
                                    buildPatientPainActionBar(),
                                    const SizedBox(height: 6),
                                  ],
                                ),
                              ),
                            ),
                            buildCallControls(),
                          ],
                        )
                      : (isDesktopTwoCol
                          // DOCTOR DESKTOP INTERFACE: Large Patient Video (Left) + Clinical Recognition, Pain Report, Transcript & Reply (Right)
                          ? Row(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                Expanded(
                                  flex: 5,
                                  child: Column(
                                    children: [
                                      Expanded(
                                        child: Padding(
                                          padding: const EdgeInsets.only(left: 14, right: 7),
                                          child: Column(
                                            children: [
                                              Expanded(flex: 7, child: buildRemoteVideo()),
                                              const SizedBox(height: 10),
                                              Expanded(flex: 3, child: buildLocalPreviewCard()),
                                            ],
                                          ),
                                        ),
                                      ),
                                      const SizedBox(height: 8),
                                      buildDoctorClinicalTools(),
                                      buildCallControls(),
                                    ],
                                  ),
                                ),
                                Expanded(
                                  flex: 5,
                                  child: Column(
                                    children: [
                                      if (roleSubtitleText != null &&
                                          roleSubtitleText.trim().isNotEmpty) ...[
                                        Padding(
                                          padding: const EdgeInsets.only(left: 7, right: 14),
                                          child: Container(
                                            width: double.infinity,
                                            padding: const EdgeInsets.symmetric(
                                              horizontal: 14,
                                              vertical: 10,
                                            ),
                                            decoration: BoxDecoration(
                                              color: CedalionColors.darkSurface,
                                              borderRadius: BorderRadius.circular(14),
                                              border: Border.all(
                                                color: CedalionColors.darkBorder,
                                              ),
                                            ),
                                            child: Column(
                                              crossAxisAlignment:
                                                  CrossAxisAlignment.start,
                                              children: [
                                                const Text(
                                                  'Live Subtitles',
                                                  style: TextStyle(
                                                    color: CedalionColors.goldAccent,
                                                    fontSize: 11.5,
                                                    fontWeight: FontWeight.w700,
                                                  ),
                                                ),
                                                const SizedBox(height: 4),
                                                Text(
                                                  roleSubtitleText.trim(),
                                                  style: const TextStyle(
                                                    color: CedalionColors.cream,
                                                    fontSize: 15,
                                                    height: 1.35,
                                                    fontWeight: FontWeight.w500,
                                                  ),
                                                ),
                                              ],
                                            ),
                                          ),
                                        ),
                                        const SizedBox(height: 8),
                                      ],
                                      Expanded(
                                        child: buildDoctorTranscriptPanel(
                                          inScrollView: false,
                                        ),
                                      ),
                                      const SizedBox(height: 10),
                                    ],
                                  ),
                                ),
                              ],
                            )
                          // DOCTOR MOBILE RESPONSIVE INTERFACE
                          : Column(
                              children: [
                                Expanded(
                                  child: SingleChildScrollView(
                                    physics: const BouncingScrollPhysics(),
                                    child: Column(
                                      children: [
                                        Padding(
                                          padding: const EdgeInsets.symmetric(horizontal: 14),
                                          child: SizedBox(
                                            height: remoteHeight.clamp(190.0, 260.0),
                                            child: Row(
                                              children: [
                                                Expanded(flex: 7, child: buildRemoteVideo()),
                                                const SizedBox(width: 8),
                                                Expanded(flex: 3, child: buildLocalPreviewCard()),
                                              ],
                                            ),
                                          ),
                                        ),
                                        const SizedBox(height: 10),
                                        if (roleSubtitleText != null &&
                                            roleSubtitleText.trim().isNotEmpty) ...[
                                          Padding(
                                            padding: const EdgeInsets.symmetric(horizontal: 14),
                                            child: Container(
                                              width: double.infinity,
                                              padding: const EdgeInsets.symmetric(
                                                horizontal: 14,
                                                vertical: 10,
                                              ),
                                              decoration: BoxDecoration(
                                                color: CedalionColors.darkSurface,
                                                borderRadius: BorderRadius.circular(14),
                                                border: Border.all(
                                                  color: CedalionColors.darkBorder,
                                                ),
                                              ),
                                              child: Column(
                                                crossAxisAlignment:
                                                    CrossAxisAlignment.start,
                                                children: [
                                                  const Text(
                                                    'Live Subtitles',
                                                    style: TextStyle(
                                                      color: CedalionColors.goldAccent,
                                                      fontSize: 11.5,
                                                      fontWeight: FontWeight.w700,
                                                    ),
                                                  ),
                                                  const SizedBox(height: 4),
                                                  Text(
                                                    roleSubtitleText.trim(),
                                                    style: const TextStyle(
                                                      color: CedalionColors.cream,
                                                      fontSize: 15,
                                                      height: 1.35,
                                                      fontWeight: FontWeight.w500,
                                                    ),
                                                  ),
                                                ],
                                              ),
                                            ),
                                          ),
                                          const SizedBox(height: 8),
                                        ],
                                        buildDoctorTranscriptPanel(inScrollView: true),
                                        const SizedBox(height: 8),
                                        buildDoctorClinicalTools(),
                                        const SizedBox(height: 10),
                                      ],
                                    ),
                                  ),
                                ),
                                buildCallControls(),
                              ],
                            )),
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
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 6),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(icon, size: 17, color: CedalionColors.goldAccent),
                const SizedBox(width: 5),
                Flexible(
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: CedalionColors.cream,
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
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

class _FramingGuidePainter extends CustomPainter {
  const _FramingGuidePainter({required this.handsReady});
  final bool handsReady;

  @override
  void paint(Canvas canvas, Size size) {
    final paint = Paint()
      ..color = handsReady
          ? const Color(0xFF4AD27C).withValues(alpha: 0.72)
          : CedalionColors.goldAccent.withValues(alpha: 0.65)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.0
      ..strokeCap = StrokeCap.round;

    const padX = 12.0;
    const padTop = 34.0;
    const padBot = 36.0;
    const corner = 14.0;

    final left = padX;
    final top = padTop;
    final right = size.width - padX;
    final bottom = size.height - padBot;
    if (right <= left + corner * 2 || bottom <= top + corner * 2) return;

    // Top-left
    canvas.drawLine(Offset(left, top), Offset(left + corner, top), paint);
    canvas.drawLine(Offset(left, top), Offset(left, top + corner), paint);
    // Top-right
    canvas.drawLine(Offset(right, top), Offset(right - corner, top), paint);
    canvas.drawLine(Offset(right, top), Offset(right, top + corner), paint);
    // Bottom-left
    canvas.drawLine(Offset(left, bottom), Offset(left + corner, bottom), paint);
    canvas.drawLine(Offset(left, bottom), Offset(left, bottom - corner), paint);
    // Bottom-right
    canvas.drawLine(Offset(right, bottom), Offset(right - corner, bottom), paint);
    canvas.drawLine(Offset(right, bottom), Offset(right, bottom - corner), paint);
  }

  @override
  bool shouldRepaint(covariant _FramingGuidePainter oldDelegate) =>
      oldDelegate.handsReady != handsReady;
}

/// Renders Pose and L/R Hand skeleton landmarks ONLY in Doctor Developer Diagnostics mode.
class _SkeletonOverlayPainter extends CustomPainter {
  const _SkeletonOverlayPainter({required this.overlay});

  final Map<String, dynamic> overlay;

  static const _handEdges = <(int, int)>[
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
  ];

  static const _poseEdges = <(int, int)>[
    (11, 12), (11, 13), (13, 15),
    (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24),
  ];

  List<Offset> _parsePts(dynamic raw, Size size) {
    if (raw is! List) return const [];
    final out = <Offset>[];
    for (final item in raw) {
      if (item is List && item.length >= 2) {
        final x = (item[0] as num?)?.toDouble() ?? 0.0;
        final y = (item[1] as num?)?.toDouble() ?? 0.0;
        out.add(Offset(x * size.width, y * size.height));
      }
    }
    return out;
  }

  @override
  void paint(Canvas canvas, Size size) {
    final w = (overlay['frame_width'] as num?)?.toDouble() ?? size.width;
    final h = (overlay['frame_height'] as num?)?.toDouble() ?? size.height;
    final fitted = applyBoxFit(BoxFit.contain, Size(w > 0 ? w : 1, h > 0 ? h : 1), size);
    final dstSize = fitted.destination;
    final dx = (size.width - dstSize.width) / 2.0;
    final dy = (size.height - dstSize.height) / 2.0;

    canvas.save();
    canvas.translate(dx, dy);

    final posePts = _parsePts(overlay['pose'], dstSize);
    final lhPts = _parsePts(overlay['left_hand'], dstSize);
    final rhPts = _parsePts(overlay['right_hand'], dstSize);

    void drawChain(List<Offset> pts, List<(int, int)> edges, Color color) {
      if (pts.isEmpty) return;
      final linePaint = Paint()
        ..color = color.withValues(alpha: 0.85)
        ..strokeWidth = 2.0
        ..style = PaintingStyle.stroke;
      final dotPaint = Paint()
        ..color = color
        ..style = PaintingStyle.fill;
      for (final (a, b) in edges) {
        if (a < pts.length && b < pts.length) {
          canvas.drawLine(pts[a], pts[b], linePaint);
        }
      }
      for (final p in pts) {
        canvas.drawCircle(p, 2.8, dotPaint);
      }
    }

    drawChain(posePts, _poseEdges, CedalionColors.goldAccent);
    drawChain(lhPts, _handEdges, const Color(0xFF4AD27C));
    drawChain(rhPts, _handEdges, const Color(0xFF56C3FF));
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant _SkeletonOverlayPainter oldDelegate) =>
      oldDelegate.overlay != overlay;
}
