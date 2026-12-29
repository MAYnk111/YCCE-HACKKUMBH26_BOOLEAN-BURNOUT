import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';

/// Native Android/iOS Doctor-side TTS speaker powered by `flutter_tts`.
class DoctorTtsSpeaker {
  final FlutterTts _tts = FlutterTts();
  bool _initialized = false;

  bool get isSupported => true;

  Future<void> _ensureInitialized() async {
    if (_initialized) return;
    _initialized = true;
    try {
      await _tts.setLanguage('en-IN');
    } catch (_) {
      try {
        await _tts.setLanguage('en-US');
      } catch (_) {}
    }
    try {
      await _tts.setSpeechRate(0.48);
      await _tts.setVolume(1.0);
      await _tts.setPitch(1.0);
      await _tts.awaitSpeakCompletion(false);
    } catch (e) {
      debugPrint('DoctorTtsSpeaker init warning: $e');
    }
  }

  void speak(String text) {
    final clean = text.trim();
    if (clean.isEmpty) return;
    _speakAsync(clean);
  }

  Future<void> _speakAsync(String clean) async {
    try {
      await _ensureInitialized();
      await _tts.speak(clean);
    } catch (e) {
      debugPrint('DoctorTtsSpeaker speak error: $e');
    }
  }

  void stop() {
    _tts.stop().catchError((_) => null);
  }
}
