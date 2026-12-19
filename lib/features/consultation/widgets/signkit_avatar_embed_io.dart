import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';

Widget buildSignKitAvatarPlatformView({
  required String embedUrl,
  required SigningAvatarCommand? latestCommand,
  required String dialectLabel,
}) {
  if (Platform.isAndroid || Platform.isIOS) {
    return _MobileSignKitWebView(
      embedUrl: embedUrl,
      latestCommand: latestCommand,
    );
  }
  // Desktop / Flutter headless test fallback without unimplemented native WebView
  final caption = latestCommand?.sourceText ?? 'Sign-Kit 3D Avatar Ready ($dialectLabel)';
  final tokens = latestCommand?.glossTokens.join(' · ') ?? 'A–Z English Fingerspelling ready';
  return Padding(
    padding: const EdgeInsets.all(8),
    child: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Text(
          caption,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          textAlign: TextAlign.center,
          style: const TextStyle(
            color: CedalionColors.cream,
            fontSize: 11.5,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          tokens,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            color: CedalionColors.goldAccent,
            fontSize: 10.5,
          ),
        ),
      ],
    ),
  );
}

class _MobileSignKitWebView extends StatefulWidget {
  const _MobileSignKitWebView({
    required this.embedUrl,
    required this.latestCommand,
  });

  final String embedUrl;
  final SigningAvatarCommand? latestCommand;

  @override
  State<_MobileSignKitWebView> createState() => _MobileSignKitWebViewState();
}

class _MobileSignKitWebViewState extends State<_MobileSignKitWebView> {
  late final WebViewController _controller;
  String? _loadedUrl;

  @override
  void initState() {
    super.initState();
    _controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(const Color(0xFF0F172A));
    _loadedUrl = widget.embedUrl;
    _controller.loadRequest(Uri.parse(widget.embedUrl));
  }

  @override
  void didUpdateWidget(covariant _MobileSignKitWebView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.embedUrl != _loadedUrl && widget.embedUrl.isNotEmpty) {
      _loadedUrl = widget.embedUrl;
      _controller.loadRequest(Uri.parse(widget.embedUrl));
    }
    final plan = widget.latestCommand?.playbackPlanJson;
    if (plan != null &&
        widget.latestCommand?.sourceText != oldWidget.latestCommand?.sourceText) {
      final msg = jsonEncode({'type': 'cedalion_play_plan', 'plan': plan});
      _controller.runJavaScript('window.postMessage($msg, "*");');
    } else if (widget.latestCommand != null &&
        widget.latestCommand?.sourceText != oldWidget.latestCommand?.sourceText) {
      final msg = jsonEncode({
        'type': 'cedalion_play_text',
        'text': widget.latestCommand!.sourceText,
      });
      _controller.runJavaScript('window.postMessage($msg, "*");');
    }
  }

  @override
  Widget build(BuildContext context) {
    return WebViewWidget(controller: _controller);
  }
}
