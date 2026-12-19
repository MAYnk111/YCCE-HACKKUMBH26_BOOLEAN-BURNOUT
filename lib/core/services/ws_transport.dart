import 'dart:async';

abstract class CedalionWsChannel {
  Stream<String> get messages;
  bool get isOpen;
  void send(String data);
  Future<void> close();
}
