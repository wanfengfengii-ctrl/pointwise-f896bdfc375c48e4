import json
import unittest

from proof.server import initialize_database
from tests.http_fixture import WebCase


class DayTests(WebCase):
    def test_rehearsal_day(self):
        sample = initialize_database(self.db, samples=True)
        sample_rows = self.proof(sample).rows
        self.assertEqual([row.lyrics for row in sample_rows if row.start == 2], ['月过松桥', '月过松桥'])
        song = self.chorus()
        original = self.proof(song.piece)
        old_a = self.proof(song.piece, song.a)
        self.assertEqual([(row.voice, row.start, row.stop, row.occurrence) for row in original.rows], [
            (song.a, 1, 2, song.lead_a), (song.b, 1, 2, song.lead_b), (song.c, 1, 4, None),
            (song.a, 2, 4, song.x), (song.b, 2, 4, song.y),
        ])
        revision = self.exchange(song.piece, song.x, song.y)
        self.status(self.submit(old_a.forms[f'pronunciation-{song.x}'], content='PX'), 200)
        self.status(self.submit(old_a.forms[f'breath-{song.a}-2'], content='B'), 200)

        def at_beat_two(rows):
            return [[r.voice, r.start, r.occurrence, r.pronunciation, r.breath] for r in rows if r.start == 2]

        old_submission = at_beat_two(self.proof(song.piece).rows)
        expected_old = [[song.a, 2, song.y, '', 'B'], [song.b, 2, song.x, 'PX', '']]
        self.assertEqual(old_submission, expected_old)
        new_a = self.proof(song.piece, song.a)
        self.status(self.submit(new_a.forms[f'pronunciation-{song.y}'], content='PY'), 200)
        first_view = self.proof(song.piece)
        first = self.issue(song.piece)
        first_rows = first.document().rows
        expected_first = [[song.a, 2, song.y, 'PY', 'B'], [song.b, 2, song.x, 'PX', '']]
        self.assertEqual(at_beat_two(first_rows), expected_first)
        self.assertEqual(first_rows, first_view.rows)
        first_no = first.number('X-Score-Number')
        first_pickup = self.status(self.pickup(first_no), 200)
        self.assertEqual(first_pickup.body, first.body)
        self.status(self.submit(first_view.forms[f'undo-{revision}']), 200)
        restored = self.proof(song.piece)
        expected_restored = [[song.a, 2, song.x, 'PX', 'B'], [song.b, 2, song.y, 'PY', '']]
        self.assertEqual(at_beat_two(restored.rows), expected_restored)
        second = self.issue(song.piece)
        second_no = second.number('X-Score-Number')
        self.assertNotEqual(first_no, second_no)
        second_rows = second.document().rows
        self.assertEqual(second_rows, restored.rows)
        old_again = self.status(self.pickup(first_no), 200)
        self.assertEqual(old_again.body, first.body)
        fresh = self.status(self.pickup(second_no), 200)
        self.assertEqual(fresh.body, second.body)
        self.assertEqual(self.fetch('SELECT number FROM pickups ORDER BY id'), [(first_no,), (first_no,), (second_no,)])
        self.assertEqual(initialize_database(self.db, samples=True), sample)
        self.assertEqual(self.proof(sample).rows, sample_rows)
        self.assertEqual(self.proof(song.piece).rows, restored.rows)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v7.undo_handoff',
            'input': {'piece': song.piece, 'voice_a': song.a, 'voice_b': song.b,
                      'occurrences': [song.x, song.y], 'beat_lengths': [1, 2],
                      'marks': ['PX', 'B', 'PY']},
            'expected': {'after_old_form': expected_old, 'after_undo': expected_restored},
            'actual': {'after_old_form': old_submission, 'after_undo': at_beat_two(restored.rows)},
            'downstream_expected': {'first': expected_first, 'second': expected_restored, 'old_bytes_equal': True},
            'downstream_actual': {'first': at_beat_two(first_rows), 'second': at_beat_two(second_rows),
                                  'old_bytes_equal': old_again.body == first.body},
            'code_paths': ['proof/forms.py', 'proof/actions.py', 'arrange/exchange.py',
                           'rehearsal/reading.py', 'edition/issue.py', 'edition/pickup.py'],
            'oracle': '每声部先唱 1 拍，X 和 Y 都从第 2 拍起唱。PX、PY 分别随 X、Y，B 固定在甲第 2 拍。',
        }, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    unittest.main()
