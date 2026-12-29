import 'package:cedalion/features/ai_assistant/ai_assistant_api_service.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('kSignDsVocab contains exact 24 trained keywords', () {
    expect(kSignDsVocab.length, 24);
    expect(kSignDsVocab.contains('fever'), isTrue);
    expect(kSignDsVocab.contains('headache'), isTrue);
    expect(kSignDsVocab.contains('stomach_ache'), isTrue);
    expect(kSignDsVocab.contains('thank_you'), isTrue);
    expect(kSignDsVocab.contains('yesterday'), isTrue);
  });

  test('AiBufferItem parses auto, manual, and corrected badges accurately', () {
    final autoItem = AiBufferItem.fromJson({
      'item_id': 'a1',
      'keyword': 'fever',
      'confidence': 0.94,
      'source': 'auto',
    });
    expect(autoItem.badgeLabel, 'auto');

    final manualItem = AiBufferItem.fromJson({
      'item_id': 'm1',
      'keyword': 'headache',
      'confidence': 1.0,
      'source': 'manual',
    });
    expect(manualItem.badgeLabel, 'manual');

    final editedItem = AiBufferItem.fromJson({
      'item_id': 'e1',
      'keyword': 'cold',
      'confidence': 1.0,
      'source': 'corrected',
      'original_keyword': 'fever',
    });
    expect(editedItem.badgeLabel, 'edited');
    expect(editedItem.originalKeyword, 'fever');
  });

  test('AiBufferSyncResponse and AiIslPlan parse backend payloads', () {
    final sync = AiBufferSyncResponse.fromJson({
      'buffer': [
        {'item_id': '1', 'keyword': 'fever', 'confidence': 0.95, 'source': 'auto'},
        {'item_id': '2', 'keyword': 'today', 'confidence': 1.0, 'source': 'manual'},
      ],
      'undo_available': 1,
      'composed': {
        'sentence': 'I have a fever today.',
        'composition_method': 'rule',
        'context': 'general',
        'ambiguous': false,
        'source_keywords': ['FEVER', 'TODAY'],
      },
    });
    expect(sync.buffer.length, 2);
    expect(sync.undoAvailable, 1);
    expect(sync.composed?.sentence, 'I have a fever today.');
    expect(sync.composed?.compositionMethod, 'rule');

    final isl = AiIslPlan.fromJson({
      'caption_text': 'YOU HAVE FEVER',
      'word_anim_count': 1,
      'fingerspelled_word_count': 2,
      'fingerspelled_letter_count': 9,
      'coverage_ratio': 1.0,
      'honest_notice': 'Hybrid ISL playback',
      'playback_plan': {
        'steps': [
          {'gloss': 'YOU', 'available': true, 'step_kind': 'word', 'source_word': 'YOU'},
          {
            'gloss': 'F',
            'available': true,
            'step_kind': 'alphabet',
            'source_word': 'FEVER',
            'letter': 'F',
            'letter_index': 0,
            'word_length': 5,
          },
        ],
      },
    });
    expect(isl.wordAnimCount, 1);
    expect(isl.fingerspelledWordCount, 2);
    expect(isl.steps.length, 2);
    expect(isl.steps[1].letter, 'F');
  });
}
