import 'dart:async';

import 'package:flutter/material.dart';

import '../../../core/config/app_env.dart';
import '../../../core/theme/cedalion_colors.dart';
import '../../ai_assistant/ai_assistant_api_service.dart';

/// Shared backend-authoritative 24-keyword ISL buffer panel for `LiveConsultationScreen`.
///
/// - **Patient side (`isDoctor == false`):** Searchable manual selector, Add, Delete,
///   Replace dropdown, Undo, Clear All, live composed sentence, and Confirm & Send.
/// - **Doctor side (`isDoctor == true`):** Live 2s-synced read-only view of the exact
///   same backend session buffer (`auto` / `manual` / `edited`) and composed sentence.
///
/// Safety note: Does NOT load or play the 24 provisional unvalidated animations.
class IslKeywordBufferPanel extends StatefulWidget {
  const IslKeywordBufferPanel({
    super.key,
    required this.sessionId,
    required this.isDoctor,
    this.doctorQuestion = '',
    this.onSendComposedToDoctor,
  });

  final String sessionId;
  final bool isDoctor;
  final String doctorQuestion;
  final Future<void> Function(String sentence, List<String> keywords)?
      onSendComposedToDoctor;

  @override
  State<IslKeywordBufferPanel> createState() => _IslKeywordBufferPanelState();
}

class _IslKeywordBufferPanelState extends State<IslKeywordBufferPanel> {
  late final AiAssistantApiService _api;
  final TextEditingController _searchCtrl = TextEditingController();

  bool _expanded = true; // Visible by default on BOTH patient and doctor consultation screens!
  bool _busy = false;
  String _selectedKw = kSignDsVocab.first;
  List<AiBufferItem> _buffer = const [];
  int _undoAvailable = 0;
  AiComposedSentence? _composed;
  Timer? _pollTimer;

  @override
  void initState() {
    super.initState();
    final configured = AppEnv.instance.fastApiBaseUrl.trim();
    _api = AiAssistantApiService(
      baseUrl: configured.isNotEmpty ? configured : 'http://127.0.0.1:18769',
    );
    _syncFromBackend();
    _pollTimer = Timer.periodic(
      const Duration(seconds: 2),
      (_) => _syncFromBackend(),
    );
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _searchCtrl.dispose();
    super.dispose();
  }

  Future<void> _syncFromBackend() async {
    try {
      final sync = await _api.fetchBuffer(
        sessionId: widget.sessionId,
        doctorQuestion: widget.doctorQuestion,
      );
      if (!mounted) return;
      setState(() {
        _buffer = sync.buffer;
        _undoAvailable = sync.undoAvailable;
        _composed = sync.composed;
      });
    } catch (_) {}
  }

  Future<void> _runMutation(Future<AiBufferSyncResponse> Function() op) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final sync = await op();
      if (!mounted) return;
      setState(() {
        _buffer = sync.buffer;
        _undoAvailable = sync.undoAvailable;
        _composed = sync.composed;
      });
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Keyword buffer error: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String get _shortSessionId {
    final s = widget.sessionId;
    return s.length <= 10 ? s : '${s.substring(0, 8)}…';
  }

  @override
  Widget build(BuildContext context) {
    final q = _searchCtrl.text.trim().toLowerCase();
    final matches =
        kSignDsVocab.where((k) => q.isEmpty || k.contains(q)).toList();
    if (!matches.contains(_selectedKw) && matches.isNotEmpty) {
      _selectedKw = matches.first;
    }

    return Container(
      margin: const EdgeInsets.only(top: 8),
      decoration: BoxDecoration(
        color: CedalionColors.darkSurface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
          color: CedalionColors.goldAccent.withValues(alpha: 0.45),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          InkWell(
            borderRadius: BorderRadius.circular(14),
            onTap: () => setState(() => _expanded = !_expanded),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
              child: Row(
                children: [
                  const Icon(
                    Icons.sign_language_rounded,
                    size: 16,
                    color: CedalionColors.goldAccent,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      widget.isDoctor
                          ? 'Patient ISL Keyword Buffer (${_buffer.length}) • ${_shortSessionId}'
                          : 'ISL Keywords & Manual Selector (${_buffer.length}) • ${_shortSessionId}',
                      style: const TextStyle(
                        color: CedalionColors.cream,
                        fontSize: 12.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  Icon(
                    _expanded ? Icons.expand_less : Icons.expand_more,
                    color: CedalionColors.goldAccent,
                    size: 18,
                  ),
                ],
              ),
            ),
          ),
          if (_expanded)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (!widget.isDoctor) ...[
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
                        const SizedBox(width: 6),
                        DropdownButton<String>(
                          value: matches.isEmpty ? null : _selectedKw,
                          dropdownColor: CedalionColors.darkSurface,
                          items: matches
                              .map(
                                (k) => DropdownMenuItem(
                                  value: k,
                                  child: Text(
                                    k,
                                    style: const TextStyle(
                                      color: CedalionColors.cream,
                                      fontSize: 12,
                                    ),
                                  ),
                                ),
                              )
                              .toList(),
                          onChanged: (v) {
                            if (v != null) setState(() => _selectedKw = v);
                          },
                        ),
                        const SizedBox(width: 6),
                        ElevatedButton(
                          style: ElevatedButton.styleFrom(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 8,
                            ),
                          ),
                          onPressed: _busy || matches.isEmpty
                              ? null
                              : () => _runMutation(
                                    () => _api.addManualKeyword(
                                      sessionId: widget.sessionId,
                                      keyword: _selectedKw,
                                      doctorQuestion: widget.doctorQuestion,
                                    ),
                                  ),
                          child: const Text('Add', style: TextStyle(fontSize: 12)),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                  ],
                  if (_buffer.isEmpty)
                    Text(
                      widget.isDoctor
                          ? 'No patient keywords in buffer yet.'
                          : 'No keywords yet. Sign or add manually above (1-hand & 2-hand signs supported).',
                      style: const TextStyle(
                        color: CedalionColors.textOnDarkMuted,
                        fontSize: 11.5,
                      ),
                    )
                  else
                    Wrap(
                      spacing: 6,
                      runSpacing: 6,
                      children: _buffer.map((item) {
                        final bg = item.source == 'corrected'
                            ? Colors.blue.shade700
                            : (item.source == 'manual'
                                ? Colors.teal.shade700
                                : CedalionColors.goldAccent);
                        final fg =
                            item.source == 'auto' ? Colors.black : Colors.white;
                        return InputChip(
                          backgroundColor: bg,
                          label: Text(
                            '[${item.badgeLabel}] ${item.keyword}',
                            style: TextStyle(
                              color: fg,
                              fontWeight: FontWeight.w700,
                              fontSize: 11.5,
                            ),
                          ),
                          onDeleted: widget.isDoctor
                              ? null
                              : () => _runMutation(
                                    () => _api.deleteBufferItem(
                                      sessionId: widget.sessionId,
                                      itemId: item.itemId,
                                      doctorQuestion: widget.doctorQuestion,
                                    ),
                                  ),
                          onPressed: widget.isDoctor
                              ? null
                              : () async {
                                  final picked = await showDialog<String>(
                                    context: context,
                                    builder: (ctx) => SimpleDialog(
                                      title: Text('Replace "${item.keyword}"'),
                                      children: kSignDsVocab
                                          .map(
                                            (kw) => SimpleDialogOption(
                                              child: Text(kw),
                                              onPressed: () =>
                                                  Navigator.pop(ctx, kw),
                                            ),
                                          )
                                          .toList(),
                                    ),
                                  );
                                  if (picked != null && picked != item.keyword) {
                                    await _runMutation(
                                      () => _api.replaceBufferItem(
                                        sessionId: widget.sessionId,
                                        itemId: item.itemId,
                                        newKeyword: picked,
                                        doctorQuestion: widget.doctorQuestion,
                                      ),
                                    );
                                  }
                                },
                        );
                      }).toList(),
                    ),
                  const SizedBox(height: 6),
                  Text(
                    _buffer.isEmpty || _composed == null
                        ? 'Composed sentence: —'
                        : 'Sentence (${_composed!.compositionMethod}): ${_composed!.sentence.isNotEmpty ? _composed!.sentence : (_composed!.clarificationPrompt ?? "Clarification needed")}',
                    style: const TextStyle(
                      color: CedalionColors.cream,
                      fontSize: 12,
                    ),
                  ),
                  if (!widget.isDoctor) ...[
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        Expanded(
                          child: ElevatedButton(
                            onPressed: _busy || _buffer.isEmpty
                                ? null
                                : () async {
                                    final kws =
                                        _buffer.map((b) => b.keyword).toList();
                                    final text =
                                        (_composed?.sentence ?? '').isNotEmpty
                                            ? _composed!.sentence
                                            : kws.join(' ');
                                    if (widget.onSendComposedToDoctor != null) {
                                      await widget.onSendComposedToDoctor!(
                                        text,
                                        kws,
                                      );
                                    }
                                    await _runMutation(
                                      () => _api.clearBuffer(
                                        sessionId: widget.sessionId,
                                        doctorQuestion: widget.doctorQuestion,
                                      ),
                                    );
                                  },
                            child: const Text(
                              'Confirm & Send',
                              style: TextStyle(fontSize: 12),
                            ),
                          ),
                        ),
                        const SizedBox(width: 6),
                        OutlinedButton(
                          onPressed: _busy || _undoAvailable <= 0
                              ? null
                              : () => _runMutation(
                                    () => _api.undoBuffer(
                                      sessionId: widget.sessionId,
                                      doctorQuestion: widget.doctorQuestion,
                                    ),
                                  ),
                          child: const Text('Undo', style: TextStyle(fontSize: 12)),
                        ),
                        const SizedBox(width: 6),
                        OutlinedButton(
                          onPressed: _busy || _buffer.isEmpty
                              ? null
                              : () => _runMutation(
                                    () => _api.clearBuffer(
                                      sessionId: widget.sessionId,
                                      doctorQuestion: widget.doctorQuestion,
                                    ),
                                  ),
                          child: const Text('Clear', style: TextStyle(fontSize: 12)),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            ),
        ],
      ),
    );
  }
}
