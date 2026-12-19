import 'dart:js_interop';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';
import 'signkit_avatar_panel.dart';

Widget buildSignKitAvatarPlatformView({
  required String embedUrl,
  required SigningAvatarCommand? latestCommand,
  required String dialectLabel,
  ValueChanged<AvatarPlaybackProgress>? onProgressChanged,
}) {
  return _WebSignKitIframe(
    embedUrl: embedUrl,
    latestCommand: latestCommand,
    onProgressChanged: onProgressChanged,
  );
}

class _WebSignKitIframe extends StatefulWidget {
  const _WebSignKitIframe({
    required this.embedUrl,
    required this.latestCommand,
    this.onProgressChanged,
  });

  final String embedUrl;
  final SigningAvatarCommand? latestCommand;
  final ValueChanged<AvatarPlaybackProgress>? onProgressChanged;

  @override
  State<_WebSignKitIframe> createState() => _WebSignKitIframeState();
}

class _WebSignKitIframeState extends State<_WebSignKitIframe> {
  web.HTMLIFrameElement? _iframe;
  JSFunction? _msgListener;
  String? _lastSentKey;
  bool _avatarReady = false;
  bool _loading = true;
  String? _errorText;

  @override
  void initState() {
    super.initState();
    _msgListener = ((web.MessageEvent e) {
      final raw = e.data.dartify();
      if (raw is! Map) return;
      if (raw['source'] != 'cedalion-avatar-embed') return;
      final event = raw['event']?.toString() ?? '';
      if (event == 'avatar_ready') {
        _avatarReady = true;
        if (mounted) setState(() { _loading = false; _errorText = null; });
        _dispatchCommand();
      } else if (event == 'avatar_error') {
        if (mounted) {
          setState(() {
            _loading = false;
            _errorText = raw['error']?.toString() ?? 'WebGL avatar failed to initialize.';
          });
        }
      } else if (event == 'step_update') {
        widget.onProgressChanged?.call(
          AvatarPlaybackProgress(
            modeLabel: raw['mode_label']?.toString() ?? '',
            currentWord: raw['word']?.toString() ?? '',
            currentLetter: raw['letter']?.toString() ?? '',
            isPlaying: true,
          ),
        );
      } else if (event == 'playback_completed') {
        widget.onProgressChanged?.call(const AvatarPlaybackProgress(isPlaying: false));
      }
    }).toJS;
    web.window.addEventListener('message', _msgListener);
  }

  @override
  void dispose() {
    if (_msgListener != null) {
      web.window.removeEventListener('message', _msgListener);
    }
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant _WebSignKitIframe oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.embedUrl != oldWidget.embedUrl && _iframe != null) {
      setState(() {
        _loading = true;
        _avatarReady = false;
        _errorText = null;
      });
      _lastSentKey = null;
      _iframe!.src = widget.embedUrl;
    } else if (_avatarReady) {
      _dispatchCommand();
    }
  }

  void _dispatchCommand() {
    final cmd = widget.latestCommand;
    final win = _iframe?.contentWindow;
    if (cmd == null || win == null || !_avatarReady) return;
    final key = '${cmd.messageId ?? ""}|${cmd.sourceText}|${cmd.playbackPlanJson?.hashCode ?? 0}';
    if (key == _lastSentKey) return;
    _lastSentKey = key;
    if (cmd.playbackPlanJson != null) {
      win.postMessage(
        {'type': 'cedalion_play_plan', 'plan': cmd.playbackPlanJson}.jsify(),
        '*'.toJS,
      );
    } else {
      win.postMessage(
        {'type': 'cedalion_play_text', 'text': cmd.sourceText}.jsify(),
        '*'.toJS,
      );
    }
  }

  void _retry() {
    setState(() {
      _loading = true;
      _avatarReady = false;
      _errorText = null;
    });
    _lastSentKey = null;
    if (_iframe != null) {
      _iframe!.src = widget.embedUrl;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        HtmlElementView.fromTagName(
          tagName: 'iframe',
          onElementCreated: (Object el) {
            final iframe = el as web.HTMLIFrameElement;
            iframe.style.border = 'none';
            iframe.style.width = '100%';
            iframe.style.height = '100%';
            iframe.allow = 'autoplay';
            iframe.src = widget.embedUrl;
            _iframe = iframe;
          },
        ),
        if (_loading)
          Container(
            color: const Color(0xD90B1713),
            child: const Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SizedBox(
                    width: 24,
                    height: 24,
                    child: CircularProgressIndicator(
                      strokeWidth: 2.4,
                      color: CedalionColors.goldAccent,
                    ),
                  ),
                  SizedBox(height: 8),
                  Text(
                    'Loading 3D Sign-Kit Avatar...',
                    style: TextStyle(
                      color: CedalionColors.textOnDarkMuted,
                      fontSize: 11.5,
                    ),
                  ),
                ],
              ),
            ),
          ),
        if (_errorText != null)
          Container(
            color: const Color(0xEB0B1713),
            padding: const EdgeInsets.all(10),
            child: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    'Avatar error: $_errorText',
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(color: CedalionColors.cream, fontSize: 11),
                  ),
                  const SizedBox(height: 6),
                  OutlinedButton(
                    onPressed: _retry,
                    child: const Text('Retry', style: TextStyle(fontSize: 11)),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
