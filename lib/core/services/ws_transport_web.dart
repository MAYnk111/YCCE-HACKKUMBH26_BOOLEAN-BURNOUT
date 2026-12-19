import 'dart:async';
import 'dart:js_interop';

import 'package:web/web.dart' as web;

import 'ws_transport.dart';

class _WebWsChannel implements CedalionWsChannel {
  _WebWsChannel(this._socket) {
    _onMsg = ((web.MessageEvent e) {
      final d = e.data;
      if (d != null && d.typeofEquals('string')) {
        _controller.add((d as JSString).toDart);
      }
    }).toJS;
    _onClose = ((web.Event _) {
      _open = false;
      if (!_controller.isClosed) {
        _controller.close();
      }
    }).toJS;
    _onError = ((web.Event _) {
      _open = false;
      if (!_controller.isClosed) {
        _controller.addError(StateError('WebSocket connection error'));
      }
    }).toJS;
    _socket.addEventListener('message', _onMsg);
    _socket.addEventListener('close', _onClose);
    _socket.addEventListener('error', _onError);
  }

  final web.WebSocket _socket;
  final StreamController<String> _controller = StreamController<String>.broadcast();
  late final JSFunction _onMsg;
  late final JSFunction _onClose;
  late final JSFunction _onError;
  bool _open = true;

  @override
  Stream<String> get messages => _controller.stream;

  @override
  bool get isOpen => _open && _socket.readyState == web.WebSocket.OPEN;

  @override
  void send(String data) {
    if (isOpen) {
      _socket.send(data.toJS);
    }
  }

  @override
  Future<void> close() async {
    _open = false;
    _socket.removeEventListener('message', _onMsg);
    _socket.removeEventListener('close', _onClose);
    _socket.removeEventListener('error', _onError);
    _socket.close();
    if (!_controller.isClosed) {
      await _controller.close();
    }
  }
}

Future<CedalionWsChannel> connectCedalionWs(String url) async {
  final ws = web.WebSocket(url);
  final completer = Completer<CedalionWsChannel>();
  late final JSFunction onOpen;
  late final JSFunction onErr;
  onOpen = ((web.Event _) {
    ws.removeEventListener('open', onOpen);
    ws.removeEventListener('error', onErr);
    if (!completer.isCompleted) {
      completer.complete(_WebWsChannel(ws));
    }
  }).toJS;
  onErr = ((web.Event _) {
    ws.removeEventListener('open', onOpen);
    ws.removeEventListener('error', onErr);
    if (!completer.isCompleted) {
      completer.completeError(StateError('Failed to connect WebSocket to $url'));
    }
  }).toJS;
  ws.addEventListener('open', onOpen);
  ws.addEventListener('error', onErr);
  return completer.future.timeout(const Duration(seconds: 8));
}
