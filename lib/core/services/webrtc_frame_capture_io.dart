import 'package:flutter/foundation.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';

/// Native Android/iOS frame capture directly from the active WebRTC video track.
Future<Uint8List?> captureFrameFromWebRtcTrack(MediaStreamTrack track) async {
  try {
    final buf = await track.captureFrame();
    final bytes = buf.asUint8List();
    if (bytes.isEmpty) return null;
    return bytes;
  } catch (e) {
    debugPrint('[SignDS-Frame] IO captureFrame failed: $e');
    return null;
  }
}
