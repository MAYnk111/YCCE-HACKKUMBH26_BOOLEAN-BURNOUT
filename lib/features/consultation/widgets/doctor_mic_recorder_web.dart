import 'dart:async';
import 'dart:js_interop';
import 'dart:typed_data';
import 'package:web/web.dart' as web;
import 'doctor_mic_recorder_stub.dart';
export 'doctor_mic_recorder_stub.dart' show DoctorMicRecorder;

class _WebDoctorMicRecorder implements DoctorMicRecorder {
  web.MediaRecorder? _recorder;
  web.MediaStream? _stream;
  final List<web.Blob> _chunks = <web.Blob>[];
  Completer<Uint8List?>? _stopCompleter;
  bool _recording = false;

  @override
  bool get isRecording => _recording;

  @override
  bool get isSupported => true;

  @override
  Future<bool> startRecording() async {
    if (_recording) return true;
    try {
      final stream = await web.window.navigator.mediaDevices
          .getUserMedia(web.MediaStreamConstraints(audio: true.toJS))
          .toDart;
      _stream = stream;
      _chunks.clear();
      final recorder = web.MediaRecorder(stream);
      _recorder = recorder;
      recorder.ondataavailable = ((web.BlobEvent evt) {
        if (evt.data.size > 0) {
          _chunks.add(evt.data);
        }
      }).toJS;
      recorder.onstop = ((web.Event _) {
        final comp = _stopCompleter;
        _stopCompleter = null;
        unawaited(
          () async {
            try {
              if (_chunks.isEmpty) {
                comp?.complete(null);
                return;
              }
              final blob = web.Blob(
                _chunks.toJS,
                web.BlobPropertyBag(type: 'audio/webm'),
              );
              final buf = await blob.arrayBuffer().toDart;
              comp?.complete(buf.toDart.asUint8List());
            } catch (_) {
              comp?.complete(null);
            } finally {
              _stopTracks();
            }
          }(),
        );
      }).toJS;
      recorder.start();
      _recording = true;
      return true;
    } catch (_) {
      _stopTracks();
      _recording = false;
      return false;
    }
  }

  @override
  Future<Uint8List?> stopRecording() async {
    if (!_recording || _recorder == null) return null;
    _recording = false;
    final comp = Completer<Uint8List?>();
    _stopCompleter = comp;
    _recorder!.stop();
    return comp.future.timeout(
      const Duration(seconds: 4),
      onTimeout: () {
        _stopTracks();
        return null;
      },
    );
  }

  void _stopTracks() {
    final s = _stream;
    _stream = null;
    _recorder = null;
    if (s != null) {
      final tracks = s.getTracks().toDart;
      for (final t in tracks) {
        t.stop();
      }
    }
  }

  @override
  void dispose() {
    _recording = false;
    _stopTracks();
  }
}

DoctorMicRecorder createDoctorMicRecorder() => _WebDoctorMicRecorder();
