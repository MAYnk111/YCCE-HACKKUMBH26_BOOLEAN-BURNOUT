import 'dart:async';
import 'dart:io';

import 'ws_transport.dart';

class _IoWsChannel implements CedalionWsChannel {
  _IoWsChannel(this._socket) {
    _sub = _socket.listen(
      (event) {
        if (event is String) {
          _controller.add(event);
        }
      },
      onError: (Object err, StackTrace st) {
        if (!_controller.isClosed) _controller.addError(err, st);
      },
      onDone: () {
        _open = false;
        if (!_controller.isClosed) _controller.close();
      },
    );
  }

  final WebSocket _socket;
  final StreamController<String> _controller = StreamController<String>.broadcast();
  late final StreamSubscription<dynamic> _sub;
  bool _open = true;

  @override
  Stream<String> get messages => _controller.stream;

  @override
  bool get isOpen => _open && _socket.readyState == WebSocket.open;

  @override
  void send(String data) {
    if (isOpen) {
      _socket.add(data);
    }
  }

  @override
  Future<void> close() async {
    _open = false;
    await _sub.cancel();
    await _socket.close();
    if (!_controller.isClosed) {
      await _controller.close();
    }
  }
}

Future<CedalionWsChannel> connectCedalionWs(String url) async {
  final ws = await WebSocket.connect(url).timeout(const Duration(seconds: 8));
  return _IoWsChannel(ws);
}
