import 'dart:convert';
import 'dart:js_interop';

import 'package:flutter/foundation.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:web/web.dart' as web;

web.HTMLCanvasElement? _canvas;
int _webCaptureErrors = 0;

/// Flutter Web frame capture reusing the ALREADY-ACTIVE local WebRTC `<video>`
/// element in the DOM (muted local preview), matching the demo's canvas JPEG
/// pipeline without opening a second camera stream or WebRTC connection.
Future<Uint8List?> captureFrameFromWebRtcTrack(MediaStreamTrack track) async {
  try {
    final videos = web.document.querySelectorAll('video');
    web.HTMLVideoElement? target;

    for (var i = 0; i < videos.length; i++) {
      final node = videos.item(i);
      if (node == null) continue;
      final el = node as web.HTMLVideoElement;
      if (el.readyState >= 2 && el.videoWidth > 0 && el.videoHeight > 0) {
        // Local preview rendered by flutter_webrtc is muted; prefer it first.
        if (el.muted) {
          target = el;
          break;
        }
        target ??= el;
      }
    }

    if (target == null) return null;

    final vw = target.videoWidth;
    final vh = target.videoHeight;
    final scale = (vw > 640 || vh > 640) ? (640.0 / (vw > vh ? vw : vh)) : 1.0;
    final w = (vw * scale).round().clamp(160, 640);
    final h = (vh * scale).round().clamp(120, 640);
    final canvas = _canvas ??= web.HTMLCanvasElement();
    if (canvas.width != w) canvas.width = w;
    if (canvas.height != h) canvas.height = h;

    final ctx = canvas.getContext('2d') as web.CanvasRenderingContext2D?;
    if (ctx == null) return null;
    ctx.drawImage(target, 0, 0, w, h);

    final dataUrl = canvas.toDataURL('image/jpeg', 0.78.toJS);
    final commaIdx = dataUrl.indexOf(',');
    if (commaIdx < 0) return null;
    return base64Decode(dataUrl.substring(commaIdx + 1));
  } catch (e) {
    _webCaptureErrors++;
    if (_webCaptureErrors <= 3 || _webCaptureErrors % 20 == 0) {
      debugPrint('[SignDS-Frame] Web canvas capture error (#$_webCaptureErrors): $e');
    }
    return null;
  }
}
