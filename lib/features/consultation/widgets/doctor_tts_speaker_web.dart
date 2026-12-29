import 'dart:js_interop';

@JS('window.speechSynthesis')
external _SpeechSynthesis? get _speechSynthesis;

@JS('SpeechSynthesisUtterance')
extension type _SpeechUtterance._(JSObject _) implements JSObject {
  external factory _SpeechUtterance(String text);
}

extension type _SpeechSynthesis._(JSObject _) implements JSObject {
  external void cancel();
  external void speak(_SpeechUtterance utterance);
}

/// Chrome/Web Doctor TTS playback using the native browser SpeechSynthesis API.
class DoctorTtsSpeaker {
  bool get isSupported => _speechSynthesis != null;

  void speak(String text) {
    final synth = _speechSynthesis;
    final clean = text.trim();
    if (synth == null || clean.isEmpty) return;
    try {
      synth.cancel();
      synth.speak(_SpeechUtterance(clean));
    } catch (_) {}
  }

  void stop() {
    try {
      _speechSynthesis?.cancel();
    } catch (_) {}
  }
}
