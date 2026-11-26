import json
import unittest

from proof.server import initialize_database
from score.notation import InvalidNotation, validate_beat_length
from tests.http_fixture import Row, WebCase


class ScoreTests(WebCase):
    def test_same_lyrics_and_numeric_beat_order(self):
        piece = self.create_piece('合排练习')
        a = self.add_voice(piece, '后写名称 Z')
        b = self.add_voice(piece, '先写名称 A')
        c = self.add_voice(piece, '休声部')
        x = self.register(piece, a, '回声', 2)
        y = self.register(piece, a, '回声', 2)
        z = self.register(piece, b, '引句', 1)
        self.assertNotEqual(x, y)
        expected = [Row(a, 1, 3, x, a, 1, '回声', '', ''),
                    Row(b, 1, 2, z, b, 1, '引句', '', ''),
                    Row(c, 1, 5, None, None, None, '休止', '', ''),
                    Row(a, 3, 5, y, a, 2, '回声', '', '')]
        actual = self.proof(piece).rows
        self.assertEqual(actual, expected)
        printed = self.issue(piece).document().rows
        self.assertEqual(printed, expected)
        def positions(rows):
            return [[row.voice, row.start, row.stop, row.occurrence] for row in rows]
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v1', 'input': {'same_lyrics': [x, y], 'lengths': [[2, 2], [1], []]},
            'expected': positions(expected), 'actual': positions(actual),
            'downstream_expected': positions(expected), 'downstream_actual': positions(printed),
            'code_paths': ['score/phrases.py', 'arrange/beats.py', 'rehearsal/reading.py', 'edition/issue.py'],
            'oracle': '甲声部从 1 累加两个 2，乙从 1 累加 1，丙休止至最长结束拍 5。同拍按登记顺序。',
        }, ensure_ascii=False), flush=True)

    def test_scoped_preview_and_unknown_range(self):
        song = self.chorus()
        combined = self.proof(song.piece).rows
        self.assertEqual(self.proof(song.piece, song.a).rows,
                         [row for row in combined if row.voice == song.a])
        rest = self.proof(song.piece, song.c)
        self.assertEqual(rest.rows, [Row(song.c, 1, 4, None, None, None, '休止', '', '')])
        self.assertFalse(any(form.path == '/mark' for form in rest.forms.values()))
        self.reject(self.request(f'/preview?piece={song.piece}&voice=9999'), 404)
        self.reject(self.request('/preview?piece=9999'), 404)
        self.assertEqual(self.proof(song.piece).rows, combined)

    def test_duration_and_registration_rejections(self):
        song = self.chorus()
        before = self.proof(song.piece)
        form = before.forms['register']
        for beats in ('0', '-1', '1.5', '2e1', 'True', '', str(1 << 63)):
            with self.subTest(beats=beats):
                self.reject(self.submit(form, voice_id=song.a, lyrics='无效句', beats=beats))
        self.reject(self.submit(form, voice_id=song.a, lyrics=' \t ', beats=2))
        other = self.create_piece('另一乐章')
        voice = self.add_voice(other, '其他声部')
        self.reject(self.submit(form, voice_id=voice, lyrics='声部错误', beats=2))
        self.assertEqual(self.proof(song.piece).rows, before.rows)
        self.assertEqual(self.fetch('SELECT count(*) FROM occurrences WHERE piece_id = ?', (song.piece,)), [(4,)])
        for value in (True, 2.0, '2'):
            with self.assertRaises(InvalidNotation):
                validate_beat_length(value)

    def test_init_replay_keeps_recording_and_rehearsal(self):
        piece = initialize_database(self.db, samples=True)
        before = self.proof(piece)
        originals = [row for row in before.rows if row.occurrence is not None]
        x, y = [row for row in originals if row.start == 2]
        revision = self.exchange(piece, x.occurrence, y.occurrence)
        working = self.proof(piece)
        self.status(self.submit(working.forms[f'pronunciation-{y.occurrence}'], content='保持圆口'), 200)
        self.status(self.submit(working.forms[f'breath-{x.voice}-2'], content='短吸'), 200)
        signed = self.issue(piece)
        added = self.register(piece, x.voice, '加练句', 1)
        expected = self.proof(piece)
        self.assertEqual(initialize_database(self.db, samples=True), piece)
        after = self.proof(piece)
        self.assertEqual(after.rows, expected.rows)
        self.assertEqual({row.occurrence for row in after.rows if row.occurrence is not None},
                         {row.occurrence for row in originals} | {added})
        self.assertIn(f'undo-{revision}', after.forms)
        self.assertEqual(self.status(self.pickup(signed.number('X-Score-Number')), 200).body, signed.body)
        self.assertEqual(self.fetch('SELECT count(*) FROM sample_batches'), [(1,)])

    def test_incomplete_sample_batch_rolls_back_and_can_retry(self):
        path = self.db.with_name('sample.json')
        sample = {'batch': 'retry-example', 'title': '试录', 'voices': [{'name': '甲', 'phrases': [
            {'lyrics': '首句', 'beats': 1}, {'lyrics': '末句', 'beats': 0},
        ]}]}
        path.write_text(json.dumps(sample), encoding='utf-8')
        with self.assertRaises(InvalidNotation):
            initialize_database(self.db, samples=True, sample_path=path)
        for table in ('pieces', 'voices', 'occurrences', 'sample_batches'):
            self.assertEqual(self.fetch(f'SELECT count(*) FROM {table}'), [(0,)])
        sample['voices'][0]['phrases'][1]['beats'] = 2
        path.write_text(json.dumps(sample), encoding='utf-8')
        piece = initialize_database(self.db, samples=True, sample_path=path)
        self.assertEqual([(row.start, row.stop) for row in self.proof(piece).rows], [(1, 2), (2, 4)])
        self.assertEqual(initialize_database(self.db, samples=True, sample_path=path), piece)
