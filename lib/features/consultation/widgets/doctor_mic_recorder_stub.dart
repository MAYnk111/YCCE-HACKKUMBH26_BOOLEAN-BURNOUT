import 'dart:typed_data';

abstract class DoctorMicRecorder {
  bool get isRecording;
  bool get isSupported;
  Future<bool> startRecording();
  Future<Uint8List?> stopRecording();
  void dispose();
}

DoctorMicRecorder createDoctorMicRecorder() => throw UnsupportedError('No mic recorder');
