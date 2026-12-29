import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:go_router/go_router.dart';

import '../../core/config/app_env.dart';
import '../../core/services/ai_backend_interfaces.dart';
import '../../core/services/cedalion_notifications.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../authentication/auth_provider.dart';
import '../consultation/widgets/signkit_avatar_panel.dart';
import 'ai_assistant_api_service.dart';
import 'ai_assistant_sign_capture.dart';

class AiAssistantScreen extends ConsumerStatefulWidget {
  const AiAssistantScreen({super.key, this.sessionId});

  final String? sessionId;

  @override
  ConsumerState<AiAssistantScreen> createState() => _AiAssistantScreenState();
}

class _AiAssistantScreenState extends ConsumerState<AiAssistantScreen> {
  late final AiAssistantApiService _api;
  late final String _sessionId;
  final TextEditingController _textCtrl = TextEditingController();
  final TextEditingController _searchCtrl = TextEditingController();

  bool _loading = true;
  bool _sending = false;
  bool _micEnabled = true;
  bool _camEnabled = true;
  bool _useLlm = false;
  bool _ttsOptional = false; // ALWAYS OFF by default — ISL signing is primary!
  String? _error;
  String _connectionLabel = 'Connecting...';
  String _lastDoctorQuestion = '';
  String _llmBadge = 'Qwen2.5-3B-Instruct (primary)';
  String? _emergencyText;

  int _callSeconds = 0;
  Timer? _callTimer;

  // Authoritative backend keyword buffer state
  List<AiBufferItem> _buffer = const [];
  int _undoAvailable = 0;
  AiComposedSentence? _composed;
  String _selectedManualKw = kSignDsVocab.first;

  // Live sign-language camera capture (reuses existing working components)
  AiAssistantSignCapture? _signCapture;
  Timer? _bufferPollTimer;
  String _signCamStatus = 'Camera off';
  int _signFramesSent = 0;

  // Conversation & ISL signing playback state
  final List<AiAssistantMessage> _messages = [];
  AiIslPlan? _activeIslPlan;
  SigningAvatarCommand? _activeAvatarCmd;
  double _avatarSpeed = 1.0;
  int _avatarReplaySeq = 0;
  int _activeStepIdx = -1;
  bool _islPlaying = false;
  bool _islPaused = false;
  Timer? _islTimer;
  late final String _avatarBaseUrl;

  Map<String, dynamic>? _generatedMemo;
  bool _memoSubmitted = false;

  @override
  void initState() {
    super.initState();
    final configuredUrl = AppEnv.instance.fastApiBaseUrl.trim();
    final baseUrl =
        configuredUrl.isNotEmpty ? configuredUrl : 'http://127.0.0.1:18769';
    _avatarBaseUrl = baseUrl.endsWith('/')
        ? baseUrl.substring(0, baseUrl.length - 1)
        : baseUrl;
    _api = AiAssistantApiService(baseUrl: baseUrl);
    _sessionId = (widget.sessionId ?? '').trim().isNotEmpty
        ? widget.sessionId!.trim()
        : 'ai-${DateTime.now().millisecondsSinceEpoch}';
    _bootstrap();
  }

  @override
  void dispose() {
    _callTimer?.cancel();
    _islTimer?.cancel();
    _bufferPollTimer?.cancel();
    final cap = _signCapture;
    _signCapture = null;
    if (cap != null) {
      unawaited(cap.dispose());
    }
    _textCtrl.dispose();
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _bootstrap() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    final auth = ref.read(authControllerProvider);
    final patientId = auth.user?.id ?? 'patient-demo-01';
    try {
      final status = await _api.fetchLlmStatus();
      _llmBadge = status.qwenWeightsPresent
          ? '${status.qwenModelName} (${status.qwenLoaded ? "loaded" : "lazy"})'
          : 'Gemini (${status.geminiModel})';

      final sess = await _api.startSession(
        patientId: patientId,
        sessionId: _sessionId,
        consentMic: _micEnabled,
        consentCam: _camEnabled,
      );
      final msgs = (sess['messages'] as List?)
              ?.whereType<Map>()
              .map((e) => AiAssistantMessage.fromJson(Map<String, dynamic>.from(e)))
              .toList() ??
          const [];
      _messages
        ..clear()
        ..addAll(msgs);
      if (msgs.isNotEmpty) {
        _lastDoctorQuestion = msgs.last.text;
      }
      if (sess['isl_plan'] is Map) {
        _startIslPlayback(
          AiIslPlan.fromJson(Map<String, dynamic>.from(sess['isl_plan'] as Map)),
        );
      }

      final buf = await _api.fetchBuffer(
        sessionId: _sessionId,
        doctorQuestion: _lastDoctorQuestion,
      );
      _applyBufferSync(buf);

      _callTimer?.cancel();
      _callTimer = Timer.periodic(const Duration(seconds: 1), (_) {
        if (mounted) setState(() => _callSeconds += 1);
      });

      if (mounted) {
        setState(() {
          _loading = false;
          _connectionLabel = 'Connected';
        });
      }
      if (_camEnabled) {
        unawaited(_startSignCapture());
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _loading = false;
          _connectionLabel = 'Offline';
          _error = 'Unable to connect to Cedalion AI backend: $e';
        });
      }
    }
  }

  void _applyBufferSync(AiBufferSyncResponse sync) {
    setState(() {
      _buffer = sync.buffer;
      _undoAvailable = sync.undoAvailable;
      _composed = sync.composed;
    });
  }

  Future<void> _startSignCapture() async {
    final env = AppEnv.instance;
    final configuredHttp = env.fastApiBaseUrl.trim();
    final httpBase =
        configuredHttp.isNotEmpty ? configuredHttp : 'http://127.0.0.1:18769';
    final configuredWs = env.fastApiWsUrl.trim();
    final wsBase = configuredWs.isNotEmpty
        ? configuredWs
        : '${httpBase.replaceFirst('https://', 'wss://').replaceFirst('http://', 'ws://')}/api/v1/ai/ws';
    final token =
        ref.read(supabaseClientProvider).auth.currentSession?.accessToken ?? '';

    final cap = _signCapture ??= AiAssistantSignCapture(
      httpBaseUrl: httpBase,
      wsBaseUrl: wsBase,
      sessionId: _sessionId,
      authJwt: token,
      onStatusChanged: (status, frames) {
        if (!mounted) return;
        setState(() {
          _signCamStatus = status;
          _signFramesSent = frames;
        });
      },
    );

    final started = await cap.start();
    if (!mounted) return;
    setState(() => _camEnabled = started);
    if (started) {
      _bufferPollTimer?.cancel();
      _bufferPollTimer =
          Timer.periodic(const Duration(milliseconds: 1200), (_) async {
        if (!mounted || !_camEnabled) return;
        try {
          final buf = await _api.fetchBuffer(
            sessionId: _sessionId,
            doctorQuestion: _lastDoctorQuestion,
          );
          if (mounted) {
            _applyBufferSync(buf);
          }
        } catch (_) {}
      });
    }
  }

  Future<void> _stopSignCapture() async {
    _bufferPollTimer?.cancel();
    _bufferPollTimer = null;
    await _signCapture?.stop();
    if (mounted) {
      setState(() {
        _camEnabled = false;
        _signCamStatus = 'Camera off';
      });
    }
  }

  String _buildAvatarEmbedUrl() {
    return Uri.parse('$_avatarBaseUrl/api/v1/ai/signkit/avatar-embed')
        .replace(
          queryParameters: {
            'consultation_id': _sessionId,
            'speed': _avatarSpeed.toStringAsFixed(2),
            'avatar': 'ybot',
            'clean': '1',
          },
        )
        .toString();
  }

  void _cycleAvatarSpeed() {
    setState(() {
      if (_avatarSpeed < 0.9) {
        _avatarSpeed = 1.0;
      } else if (_avatarSpeed < 1.1) {
        _avatarSpeed = 1.25;
      } else {
        _avatarSpeed = 0.75;
      }
      if (_activeIslPlan != null) {
        _activeAvatarCmd = SigningAvatarCommand(
          messageId: 'ai-isl-${++_avatarReplaySeq}',
          sourceText: _activeIslPlan!.captionText,
          glossTokens: _activeIslPlan!.steps
              .where((s) => s.available)
              .map((s) => s.gloss)
              .toList(),
          dialect: 'ISL',
          speedMultiplier: _avatarSpeed,
          playbackPlanJson: _activeIslPlan!.rawPlaybackPlan,
          hasFingerspelling: _activeIslPlan!.fingerspelledWordCount > 0,
        );
      }
    });
  }

  void _startIslPlayback(AiIslPlan plan) {
    _islTimer?.cancel();
    setState(() {
      _activeIslPlan = plan;
      _activeAvatarCmd = SigningAvatarCommand(
        messageId: 'ai-isl-${++_avatarReplaySeq}',
        sourceText: plan.captionText,
        glossTokens:
            plan.steps.where((s) => s.available).map((s) => s.gloss).toList(),
        dialect: 'ISL',
        speedMultiplier: _avatarSpeed,
        playbackPlanJson: plan.rawPlaybackPlan,
        hasFingerspelling: plan.fingerspelledWordCount > 0,
      );
      _activeStepIdx = plan.steps.isEmpty ? -1 : 0;
      _islPlaying = plan.steps.isNotEmpty;
      _islPaused = false;
    });
    _scheduleNextIslStep();
  }

  void _scheduleNextIslStep() {
    _islTimer?.cancel();
    final plan = _activeIslPlan;
    if (!_islPlaying || _islPaused || plan == null) return;
    if (_activeStepIdx < 0 || _activeStepIdx >= plan.steps.length) {
      setState(() {
        _islPlaying = false;
        _activeStepIdx = -1;
      });
      return;
    }
    final step = plan.steps[_activeStepIdx];
    final delayMs = step.stepKind == 'word' ? 950 : (step.available ? 480 : 420);
    _islTimer = Timer(Duration(milliseconds: delayMs), () {
      if (!mounted || !_islPlaying || _islPaused) return;
      setState(() => _activeStepIdx += 1);
      _scheduleNextIslStep();
    });
  }

  Future<void> _sendTurn(String text, {String inputMode = 'text', List<String> sourceKeywords = const []}) async {
    final cleaned = text.trim();
    if (cleaned.isEmpty || _sending) return;
    setState(() {
      _sending = true;
      _messages.add(
        AiAssistantMessage(
          role: 'patient',
          text: cleaned,
          inputMode: inputMode,
          sourceKeywords: sourceKeywords,
        ),
      );
    });
    try {
      final res = await _api.sendMessage(
        sessionId: _sessionId,
        text: cleaned,
        inputMode: inputMode,
        sourceKeywords: sourceKeywords,
        useLlm: _useLlm,
      );
      if (!mounted) return;
      setState(() {
        _lastDoctorQuestion = res.reply;
        _llmBadge = '${res.provider} (${res.latencyMs.round()} ms)';
        if (res.emergencyAlert) _emergencyText = res.reply;
        _messages.add(
          AiAssistantMessage(
            role: 'assistant',
            text: res.reply,
            stage: res.stage,
            provider: res.provider,
            latencyMs: res.latencyMs,
            islGlosses: res.islPlan?.steps.map((s) => s.gloss).toList() ?? const [],
          ),
        );
      });
      if (res.islPlan != null) _startIslPlayback(res.islPlan!);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('AI send failed: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _sendConfirmedBuffer() async {
    if (_buffer.isEmpty) return;
    final kws = _buffer.map((b) => b.keyword).toList();
    final text = (_composed?.sentence ?? '').isNotEmpty
        ? _composed!.sentence
        : kws.join(' ');
    await _sendTurn(text, inputMode: 'sign', sourceKeywords: kws);
    final cleared = await _api.clearBuffer(
      sessionId: _sessionId,
      doctorQuestion: _lastDoctorQuestion,
    );
    _applyBufferSync(cleared);
  }

  Future<void> _endAndShowMemo() async {
    try {
      final memo = await _api.endAndGenerateMemo(_sessionId);
      if (!mounted) return;
      setState(() {
        _generatedMemo = memo;
        _memoSubmitted = false;
      });
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: CedalionColors.darkSurface,
        builder: (ctx) => Padding(
          padding: const EdgeInsets.fromLTRB(18, 16, 18, 28),
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  'AI-Generated Consultation Memo',
                  style: CedalionTypography.serifTitle(
                    fontSize: 21,
                    color: CedalionColors.cream,
                  ),
                ),
                const SizedBox(height: 4),
                const Text(
                  'Requires doctor review • No prescriptions created',
                  style: TextStyle(color: CedalionColors.goldAccent, fontSize: 12),
                ),
                const SizedBox(height: 10),
                Text(
                  const JsonEncoder.withIndent('  ').convert(memo),
                  style: const TextStyle(
                    color: CedalionColors.cream,
                    fontFamily: 'monospace',
                    fontSize: 11.5,
                  ),
                ),
                const SizedBox(height: 14),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton.icon(
                    icon: const Icon(Icons.send_rounded),
                    label: Text(
                      _memoSubmitted
                          ? 'Submitted for Doctor Review'
                          : 'Review & Submit for Doctor Review',
                    ),
                    onPressed: _memoSubmitted
                        ? null
                        : () async {
                            final memoId = memo['memo_id']?.toString() ?? '';
                            if (memoId.isEmpty) return;
                            await _api.submitMemo(memoId);
                            if (mounted) {
                              setState(() => _memoSubmitted = true);
                            }
                            if (ctx.mounted) Navigator.pop(ctx);
                          },
                  ),
                ),
              ],
            ),
          ),
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Memo generation failed: $e')),
        );
      }
    }
  }

  String _formatDuration(int totalSec) {
    final m = (totalSec ~/ 60).toString().padLeft(2, '0');
    final s = (totalSec % 60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  @override
  Widget build(BuildContext context) {
    final q = _searchCtrl.text.trim().toLowerCase();
    final filteredVocab =
        kSignDsVocab.where((k) => q.isEmpty || k.contains(q)).toList();
    if (!filteredVocab.contains(_selectedManualKw) && filteredVocab.isNotEmpty) {
      _selectedManualKw = filteredVocab.first;
    }
    final activeStep = (_activeIslPlan != null &&
            _activeStepIdx >= 0 &&
            _activeStepIdx < _activeIslPlan!.steps.length)
        ? _activeIslPlan!.steps[_activeStepIdx]
        : null;

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      appBar: AppBar(
        backgroundColor: CedalionColors.darkSurface,
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('AI Patient Assistant', style: TextStyle(fontSize: 17)),
            Text(
              '$_connectionLabel • ${_formatDuration(_callSeconds)} • AI Intake (Not a Doctor)',
              style: const TextStyle(
                fontSize: 11,
                color: CedalionColors.goldAccent,
              ),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Schedule Test Incoming AI Call',
            icon: const Icon(Icons.ring_volume_rounded),
            onPressed: () async {
              final messenger = ScaffoldMessenger.of(context);
              await CedalionNotificationService.showIncomingAiCallNotification(
                callId: _sessionId,
              );
              if (mounted) {
                messenger.showSnackBar(
                  const SnackBar(
                    content: Text(
                      'Incoming CallStyle notification triggered (Android native; no-op on web).',
                    ),
                  ),
                );
              }
            },
          ),
          IconButton(
            tooltip: 'End & Generate Memo',
            icon: const Icon(Icons.call_end_rounded, color: CedalionColors.emergencyRed),
            onPressed: _endAndShowMemo,
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 24),
              children: [
                if (_error != null)
                  Container(
                    padding: const EdgeInsets.all(10),
                    margin: const EdgeInsets.only(bottom: 10),
                    decoration: BoxDecoration(
                      color: Colors.red.shade900.withValues(alpha: 0.4),
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: CedalionColors.emergencyRed),
                    ),
                    child: Text(_error!, style: const TextStyle(color: Colors.white)),
                  ),
                if (_emergencyText != null)
                  Container(
                    padding: const EdgeInsets.all(10),
                    margin: const EdgeInsets.only(bottom: 10),
                    decoration: BoxDecoration(
                      color: Colors.red.shade900,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(
                      'URGENT WARNING: $_emergencyText',
                      style: const TextStyle(
                        color: Colors.white,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                // Actual 3D Cedalion Signing Avatar (reuses existing SignKitAvatarPanel unmodified)
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: CedalionColors.darkSurface,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: CedalionColors.darkBorder),
                  ),
                  child: Column(
                    children: [
                      SizedBox(
                        height: 290,
                        width: double.infinity,
                        child: _avatarBaseUrl.isNotEmpty
                            ? SignKitAvatarPanel(
                                embedUrl: _buildAvatarEmbedUrl(),
                                latestCommand: _activeAvatarCmd,
                                speedMultiplier: _avatarSpeed,
                                dialectLabel: 'ISL',
                                onCycleSpeed: _cycleAvatarSpeed,
                                compactHeader: true,
                              )
                            : const Center(
                                child: Text(
                                  '3D signing avatar unavailable — captions remain active.',
                                  textAlign: TextAlign.center,
                                  style: TextStyle(
                                    color: CedalionColors.textOnDarkMuted,
                                    fontSize: 12,
                                  ),
                                ),
                              ),
                      ),
                      const SizedBox(height: 8),
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Expanded(
                            child: Text(
                              activeStep == null
                                  ? 'Ready • Subtitles & A–Z fallback active'
                                  : activeStep.stepKind == 'alphabet'
                                      ? 'Word: ${activeStep.sourceWord} | Letter: ${activeStep.letter} (${(activeStep.letterIndex ?? 0) + 1}/${activeStep.wordLength ?? 1})'
                                      : 'Word Sign: ${activeStep.gloss}',
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                color: Colors.lightBlueAccent,
                                fontWeight: FontWeight.w700,
                                fontSize: 12,
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Flexible(
                            child: Text(
                              _llmBadge,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                color: CedalionColors.goldAccent,
                                fontSize: 11,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      if (_activeIslPlan != null)
                        Text(
                          _activeIslPlan!.captionText,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: CedalionColors.cream,
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      const SizedBox(height: 4),
                      if (_activeIslPlan != null)
                        Text(
                          _activeIslPlan!.honestNotice,
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: CedalionColors.textOnDarkMuted,
                            fontSize: 11,
                          ),
                        ),
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        alignment: WrapAlignment.center,
                        children: [
                          OutlinedButton.icon(
                            icon: Icon(_islPaused ? Icons.play_arrow : Icons.pause),
                            label: Text(_islPaused ? 'Resume' : 'Pause'),
                            onPressed: _activeIslPlan == null
                                ? null
                                : () {
                                    setState(() => _islPaused = !_islPaused);
                                    if (!_islPaused) _scheduleNextIslStep();
                                  },
                          ),
                          OutlinedButton.icon(
                            icon: const Icon(Icons.replay_rounded),
                            label: const Text('Replay'),
                            onPressed: _activeIslPlan == null
                                ? null
                                : () => _startIslPlayback(_activeIslPlan!),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 10),
                // Camera / Mic / Optional TTS / LLM toggles
                Row(
                  children: [
                    IconButton.filledTonal(
                      icon: Icon(_micEnabled ? Icons.mic : Icons.mic_off),
                      onPressed: () => setState(() => _micEnabled = !_micEnabled),
                    ),
                    const SizedBox(width: 6),
                    IconButton.filledTonal(
                      icon: Icon(_camEnabled ? Icons.videocam : Icons.videocam_off),
                      onPressed: () {
                        if (_camEnabled) {
                          unawaited(_stopSignCapture());
                        } else {
                          unawaited(_startSignCapture());
                        }
                      },
                    ),
                    const Spacer(),
                    FilterChip(
                      label: const Text('Use LLM', style: TextStyle(fontSize: 11)),
                      selected: _useLlm,
                      onSelected: (v) => setState(() => _useLlm = v),
                    ),
                    const SizedBox(width: 6),
                    FilterChip(
                      label: const Text('TTS (off)', style: TextStyle(fontSize: 11)),
                      selected: _ttsOptional,
                      onSelected: (v) => setState(() => _ttsOptional = v),
                    ),
                  ],
                ),
                if (_camEnabled && _signCapture?.hasVideo == true) ...[
                  const SizedBox(height: 10),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(14),
                    child: Container(
                      width: double.infinity,
                      constraints: const BoxConstraints(
                        minHeight: 260,
                        maxHeight: 380,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.black,
                        border: Border.all(
                          color: CedalionColors.goldAccent.withValues(alpha: 0.45),
                        ),
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: AspectRatio(
                        aspectRatio: 4 / 3,
                        child: Stack(
                          fit: StackFit.expand,
                          children: [
                            RTCVideoView(
                              _signCapture!.renderer,
                              mirror: true,
                              objectFit: RTCVideoViewObjectFit
                                  .RTCVideoViewObjectFitContain,
                            ),
                            Positioned(
                              left: 10,
                              bottom: 10,
                              child: Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 10,
                                  vertical: 5,
                                ),
                                decoration: BoxDecoration(
                                  color: Colors.black.withValues(alpha: 0.72),
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: Text(
                                  '$_signCamStatus • $_signFramesSent frames',
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontSize: 12,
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
                ],
                const SizedBox(height: 10),
                // Unified Backend-Authoritative Keyword Buffer + Manual Selector
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: CedalionColors.darkSurface,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: CedalionColors.darkBorder),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          const Text(
                            'Unified Keyword Buffer (24 sign_ds)',
                            style: TextStyle(
                              color: CedalionColors.cream,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          Text(
                            '${_buffer.length} keyword(s)',
                            style: const TextStyle(
                              color: CedalionColors.goldAccent,
                              fontSize: 12,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: _searchCtrl,
                              onChanged: (_) => setState(() {}),
                              decoration: const InputDecoration(
                                hintText: 'Search 24 keywords...',
                                isDense: true,
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          DropdownButton<String>(
                            value: filteredVocab.isEmpty ? null : _selectedManualKw,
                            dropdownColor: CedalionColors.darkSurface,
                            items: filteredVocab
                                .map(
                                  (k) => DropdownMenuItem(
                                    value: k,
                                    child: Text(
                                      k,
                                      style: const TextStyle(color: CedalionColors.cream),
                                    ),
                                  ),
                                )
                                .toList(),
                            onChanged: (v) {
                              if (v != null) setState(() => _selectedManualKw = v);
                            },
                          ),
                          const SizedBox(width: 6),
                          ElevatedButton(
                            onPressed: filteredVocab.isEmpty
                                ? null
                                : () async {
                                    final sync = await _api.addManualKeyword(
                                      sessionId: _sessionId,
                                      keyword: _selectedManualKw,
                                      doctorQuestion: _lastDoctorQuestion,
                                    );
                                    _applyBufferSync(sync);
                                  },
                            child: const Text('Add'),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      if (_buffer.isEmpty)
                        const Text(
                          'No keywords yet. Add manually or recognise signs.',
                          style: TextStyle(color: CedalionColors.textOnDarkMuted, fontSize: 12),
                        )
                      else
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: _buffer.map((item) {
                            final chipColor = item.source == 'corrected'
                                ? Colors.blue.shade700
                                : (item.source == 'manual'
                                    ? Colors.teal.shade700
                                    : CedalionColors.goldAccent);
                            return InputChip(
                              backgroundColor: chipColor,
                              label: Text(
                                '[${item.badgeLabel}] ${item.keyword}',
                                style: TextStyle(
                                  color: item.source == 'auto' ? Colors.black : Colors.white,
                                  fontWeight: FontWeight.w700,
                                  fontSize: 12,
                                ),
                              ),
                              onDeleted: () async {
                                final sync = await _api.deleteBufferItem(
                                  sessionId: _sessionId,
                                  itemId: item.itemId,
                                  doctorQuestion: _lastDoctorQuestion,
                                );
                                _applyBufferSync(sync);
                              },
                              onPressed: () async {
                                final picked = await showDialog<String>(
                                  context: context,
                                  builder: (ctx) => SimpleDialog(
                                    title: Text('Replace "${item.keyword}"'),
                                    children: kSignDsVocab
                                        .map(
                                          (kw) => SimpleDialogOption(
                                            child: Text(kw),
                                            onPressed: () => Navigator.pop(ctx, kw),
                                          ),
                                        )
                                        .toList(),
                                  ),
                                );
                                if (picked != null && picked != item.keyword) {
                                  final sync = await _api.replaceBufferItem(
                                    sessionId: _sessionId,
                                    itemId: item.itemId,
                                    newKeyword: picked,
                                    doctorQuestion: _lastDoctorQuestion,
                                  );
                                  _applyBufferSync(sync);
                                }
                              },
                            );
                          }).toList(),
                        ),
                      const SizedBox(height: 8),
                      Text(
                        _composed == null || _buffer.isEmpty
                            ? 'Composed sentence: —'
                            : 'Composed (${_composed!.compositionMethod}): ${_composed!.sentence.isNotEmpty ? _composed!.sentence : (_composed!.clarificationPrompt ?? "Clarification needed")}',
                        style: const TextStyle(color: CedalionColors.cream, fontSize: 13),
                      ),
                      const SizedBox(height: 8),
                      Row(
                        children: [
                          Expanded(
                            child: ElevatedButton.icon(
                              icon: const Icon(Icons.check_circle_outline),
                              label: const Text('Confirm & Send'),
                              onPressed: _buffer.isEmpty || _sending
                                  ? null
                                  : _sendConfirmedBuffer,
                            ),
                          ),
                          const SizedBox(width: 6),
                          OutlinedButton(
                            onPressed: _undoAvailable <= 0
                                ? null
                                : () async {
                                    final sync = await _api.undoBuffer(
                                      sessionId: _sessionId,
                                      doctorQuestion: _lastDoctorQuestion,
                                    );
                                    _applyBufferSync(sync);
                                  },
                            child: const Text('Undo'),
                          ),
                          const SizedBox(width: 6),
                          OutlinedButton(
                            onPressed: _buffer.isEmpty
                                ? null
                                : () async {
                                    final sync = await _api.clearBuffer(
                                      sessionId: _sessionId,
                                      doctorQuestion: _lastDoctorQuestion,
                                    );
                                    _applyBufferSync(sync);
                                  },
                            child: const Text('Clear'),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 10),
                // Conversation transcript
                for (final msg in _messages)
                  Align(
                    alignment: msg.role == 'patient'
                        ? Alignment.centerRight
                        : Alignment.centerLeft,
                    child: Container(
                      margin: const EdgeInsets.only(bottom: 6),
                      padding: const EdgeInsets.all(10),
                      constraints: const BoxConstraints(maxWidth: 320),
                      decoration: BoxDecoration(
                        color: msg.role == 'patient'
                            ? CedalionColors.primary.withValues(alpha: 0.45)
                            : CedalionColors.darkSurface,
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(color: CedalionColors.darkBorder),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            msg.role == 'patient'
                                ? 'You (${msg.inputMode ?? "text"})${msg.sourceKeywords.isNotEmpty ? " • ${msg.sourceKeywords.join(" → ")}" : ""}'
                                : 'AI (${msg.provider ?? "intake"})',
                            style: const TextStyle(
                              fontSize: 10,
                              color: CedalionColors.goldAccent,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(msg.text, style: const TextStyle(color: CedalionColors.cream)),
                        ],
                      ),
                    ),
                  ),
                const SizedBox(height: 8),
                // Text input
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _textCtrl,
                        decoration: const InputDecoration(
                          hintText: 'Or type a message to AI Assistant...',
                        ),
                        onSubmitted: (v) {
                          _textCtrl.clear();
                          _sendTurn(v, inputMode: 'text');
                        },
                      ),
                    ),
                    const SizedBox(width: 8),
                    ElevatedButton(
                      onPressed: _sending
                          ? null
                          : () {
                              final v = _textCtrl.text;
                              _textCtrl.clear();
                              _sendTurn(v, inputMode: 'text');
                            },
                      child: const Text('Send'),
                    ),
                  ],
                ),
                if (_generatedMemo != null) ...[
                  const SizedBox(height: 10),
                  OutlinedButton.icon(
                    icon: const Icon(Icons.description_outlined),
                    label: Text(
                      _memoSubmitted
                          ? 'Memo Submitted for Doctor Review'
                          : 'View Last Generated Memo',
                    ),
                    onPressed: _endAndShowMemo,
                  ),
                ],
                const SizedBox(height: 8),
                TextButton(
                  onPressed: () => context.pop(),
                  child: const Text('Back to Consult'),
                ),
              ],
            ),
    );
  }
}
