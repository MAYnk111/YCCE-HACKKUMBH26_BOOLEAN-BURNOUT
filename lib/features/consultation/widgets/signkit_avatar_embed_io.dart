import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../../core/services/ai_backend_interfaces.dart';
import '../../../core/theme/cedalion_colors.dart';
import 'signkit_avatar_panel.dart';

Widget buildSignKitAvatarPlatformView({
  required String embedUrl,
  required SigningAvatarCommand? latestCommand,
  required String dialectLabel,
  ValueChanged<AvatarPlaybackProgress>? onProgressChanged,
}) {
  if (Platform.isAndroid || Platform.isIOS) {
    return _MobileSignKitWebView(
      embedUrl: embedUrl,
      latestCommand: latestCommand,
      onProgressChanged: onProgressChanged,
    );
  }
  // Desktop IO / flutter_test fallback without native WebView platform view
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
    this.onProgressChanged,
  });

  final String embedUrl;
  final SigningAvatarCommand? latestCommand;
  final ValueChanged<AvatarPlaybackProgress>? onProgressChanged;

  @override
  State<_MobileSignKitWebView> createState() => _MobileSignKitWebViewState();
}

class _MobileSignKitWebViewState extends State<_MobileSignKitWebView> {
  late final WebViewController _controller;
  String? _loadedUrl;
  bool _pageLoading = true;
  bool _avatarReady = false;
  String? _webError;
  String? _lastSentKey;

  @override
  void initState() {
    super.initState();
    _controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(const Color(0xFF0B1713))
      ..addJavaScriptChannel(
        'CedalionAvatarBridge',
        onMessageReceived: (JavaScriptMessage msg) {
          _handleBridgeEvent(msg.message);
        },
      )
      ..setNavigationDelegate(
        NavigationDelegate(
          onPageStarted: (_) {
            if (mounted) {
              setState(() {
                _pageLoading = true;
                _avatarReady = false;
                _webError = null;
              });
            }
          },
          onPageFinished: (_) {
            if (mounted) setState(() => _pageLoading = false);
            if (_avatarReady) {
              _dispatchLatestCommand();
            }
          },
          onWebResourceError: (WebResourceError error) {
            if (error.isForMainFrame ?? true) {
              if (mounted) {
                setState(() {
                  _pageLoading = false;
                  _webError = '${error.description} (${error.errorCode})';
                });
              }
            }
          },
        ),
      );

    _loadedUrl = widget.embedUrl;
    _controller.loadRequest(Uri.parse(widget.embedUrl));
  }

  void _handleBridgeEvent(String raw) {
    try {
      final data = (jsonDecode(raw) as Map).cast<String, dynamic>();
      final event = data['event'] as String? ?? '';
      if (event == 'avatar_ready') {
        _avatarReady = true;
        if (mounted) setState(() => _pageLoading = false);
        _dispatchLatestCommand();
      } else if (event == 'avatar_error') {
        if (mounted) {
          setState(() {
            _pageLoading = false;
            _webError = data['error']?.toString() ?? '3D Avatar GLB failed to initialize.';
          });
        }
      } else if (event == 'step_update') {
        widget.onProgressChanged?.call(
          AvatarPlaybackProgress(
            modeLabel: (data['mode_label'] as String?) ?? '',
            currentWord: (data['word'] as String?) ?? '',
            currentLetter: (data['letter'] as String?) ?? '',
            isPlaying: true,
          ),
        );
      } else if (event == 'playback_completed') {
        widget.onProgressChanged?.call(const AvatarPlaybackProgress(isPlaying: false));
      }
    } catch (_) {}
  }

  void _retryLoad() {
    setState(() {
      _pageLoading = true;
      _avatarReady = false;
      _webError = null;
    });
    _lastSentKey = null;
    _controller.loadRequest(Uri.parse(widget.embedUrl));
  }

  void _dispatchLatestCommand() {
    final cmd = widget.latestCommand;
    if (cmd == null || !_avatarReady) return;
    final key = '${cmd.messageId ?? ""}|${cmd.sourceText}|${cmd.playbackPlanJson?.hashCode ?? 0}';
    if (key == _lastSentKey) return;
    _lastSentKey = key;
    if (cmd.playbackPlanJson != null) {
      final msg = jsonEncode({'type': 'cedalion_play_plan', 'plan': cmd.playbackPlanJson});
      _controller.runJavaScript('window.postMessage($msg, "*");');
    } else {
      final msg = jsonEncode({'type': 'cedalion_play_text', 'text': cmd.sourceText});
      _controller.runJavaScript('window.postMessage($msg, "*");');
    }
  }

  @override
  void didUpdateWidget(covariant _MobileSignKitWebView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.embedUrl != _loadedUrl && widget.embedUrl.isNotEmpty) {
      _loadedUrl = widget.embedUrl;
      _lastSentKey = null;
      _retryLoad();
    } else if (_avatarReady) {
      _dispatchLatestCommand();
    }
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        WebViewWidget(controller: _controller),
        if (_pageLoading)
          Container(
            color: const Color(0xE60B1713),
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
        if (_webError != null)
          Container(
            color: const Color(0xF20B1713),
            padding: const EdgeInsets.all(12),
            child: Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(
                    Icons.warning_amber_rounded,
                    color: CedalionColors.goldAccent,
                    size: 24,
                  ),
                  const SizedBox(height: 6),
                  Text(
                    '3D Avatar unavailable ($_webError). Captions remain active.',
                    textAlign: TextAlign.center,
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: CedalionColors.cream,
                      fontSize: 11,
                    ),
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton(
                    onPressed: _retryLoad,
                    style: OutlinedButton.styleFrom(
                      foregroundColor: CedalionColors.goldAccent,
                      side: const BorderSide(color: CedalionColors.goldAccent),
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                      minimumSize: const Size(0, 30),
                    ),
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
