import 'dart:js_interop';
import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

import '../../../core/services/ai_backend_interfaces.dart';

Widget buildSignKitAvatarPlatformView({
  required String embedUrl,
  required SigningAvatarCommand? latestCommand,
  required String dialectLabel,
}) {
  return _WebSignKitIframe(
    embedUrl: embedUrl,
    latestCommand: latestCommand,
  );
}

class _WebSignKitIframe extends StatefulWidget {
  const _WebSignKitIframe({
    required this.embedUrl,
    required this.latestCommand,
  });

  final String embedUrl;
  final SigningAvatarCommand? latestCommand;

  @override
  State<_WebSignKitIframe> createState() => _WebSignKitIframeState();
}

class _WebSignKitIframeState extends State<_WebSignKitIframe> {
  web.HTMLIFrameElement? _iframe;
  String? _lastSentText;

  @override
  void didUpdateWidget(covariant _WebSignKitIframe oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.embedUrl != oldWidget.embedUrl && _iframe != null) {
      _iframe!.src = widget.embedUrl;
    }
    _dispatchCommand();
  }

  void _dispatchCommand() {
    final cmd = widget.latestCommand;
    final win = _iframe?.contentWindow;
    if (cmd == null || win == null) return;
    if (cmd.sourceText == _lastSentText) return;
    _lastSentText = cmd.sourceText;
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

  @override
  Widget build(BuildContext context) {
    return HtmlElementView.fromTagName(
      tagName: 'iframe',
      onElementCreated: (Object el) {
        final iframe = el as web.HTMLIFrameElement;
        iframe.style.border = 'none';
        iframe.style.width = '100%';
        iframe.style.height = '100%';
        iframe.allow = 'autoplay';
        iframe.src = widget.embedUrl;
        _iframe = iframe;
        Future.delayed(const Duration(milliseconds: 500), _dispatchCommand);
      },
    );
  }
}
