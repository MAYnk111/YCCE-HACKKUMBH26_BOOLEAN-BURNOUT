/// Platform stub for Doctor TTS playback (native Android TTS requires `flutter_tts`).
class DoctorTtsSpeaker {
  bool get isSupported => false;
  void speak(String text) {}
  void stop() {}
}
