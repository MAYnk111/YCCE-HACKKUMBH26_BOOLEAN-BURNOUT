import 'dart:typed_data';
import 'package:file_picker/file_picker.dart';
import 'doctor_mic_recorder_stub.dart';
export 'doctor_mic_recorder_stub.dart' show DoctorMicRecorder;

class _IoAudioPickerRecorder implements DoctorMicRecorder {
  bool _recording = false;

  @override
  bool get isRecording => _recording;

  @override
  bool get isSupported => true;

  @override
  Future<bool> startRecording() async {
    _recording = true;
    return true;
  }

  @override
  Future<Uint8List?> stopRecording() async {
    _recording = false;
    final result = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['wav', 'mp3', 'm4a', 'webm', 'ogg'],
      withData: true,
    );
    if (result == null || result.files.isEmpty) return null;
    return result.files.first.bytes;
  }

  @override
  void dispose() {
    _recording = false;
  }
}

DoctorMicRecorder createDoctorMicRecorder() => _IoAudioPickerRecorder();
