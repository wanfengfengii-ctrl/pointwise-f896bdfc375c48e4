from tests.http_fixture import WebCase


class ProofTests(WebCase):
    def test_marks_split_on_undo(self):
        song = self.chorus()
        revision = self.exchange(song.piece, song.x, song.y)
        new = self.proof(song.piece, song.a)
        self.status(self.submit(new.forms[f'pronunciation-{song.y}'], content='发音 Y'), 200)
        self.status(self.submit(new.forms[f'breath-{song.a}-2'], content='甲拍换气'), 200)
        both = next(row for row in self.proof(song.piece, song.a).rows if row.start == 2)
        self.assertEqual((both.occurrence, both.pronunciation, both.breath),
                         (song.y, '发音 Y', '甲拍换气'))
        self.status(self.submit(new.forms[f'undo-{revision}']), 200)
        rows = {row.occurrence: row for row in self.proof(song.piece).rows}
        x, y = rows[song.x], rows[song.y]
        self.assertEqual((x.voice, x.start, x.pronunciation, x.breath), (song.a, 2, '', '甲拍换气'))
        self.assertEqual((y.voice, y.start, y.pronunciation, y.breath), (song.b, 2, '发音 Y', ''))

    def test_stale_forms_keep_separate_targets_for_equal_lyrics(self):
        song = self.chorus()
        old = self.proof(song.piece, song.a)
        pronunciation = old.forms[f'pronunciation-{song.x}']
        breath = old.forms[f'breath-{song.a}-2']
        revision = self.exchange(song.piece, song.x, song.y)
        current = self.proof(song.piece, song.a)
        self.assertEqual(old.rows[1].lyrics, current.rows[1].lyrics)
        self.assertNotEqual(old.rows[1].occurrence, current.rows[1].occurrence)
        self.status(self.submit(pronunciation, content='旧页所见'), 200)
        self.status(self.submit(breath, content='旧页拍位'), 200)
        a = self.proof(song.piece, song.a).rows[1]
        b = self.proof(song.piece, song.b).rows[1]
        self.assertEqual((a.occurrence, a.pronunciation, a.breath), (song.y, '', '旧页拍位'))
        self.assertEqual((b.occurrence, b.pronunciation, b.breath), (song.x, '旧页所见', ''))
        self.status(self.submit(current.forms[f'undo-{revision}']), 200)
        restored = self.proof(song.piece, song.a).rows[1]
        self.assertEqual((restored.occurrence, restored.pronunciation, restored.breath),
                         (song.x, '旧页所见', '旧页拍位'))

    def test_missing_and_invalid_mark_targets_leave_state_intact(self):
        song = self.chorus()
        outside = self.create_piece('不同乐章')
        voice = self.add_voice(outside, '不同声部')
        other = self.register(outside, voice, '另一唱句', 2)
        form = self.proof(song.piece, song.a).forms[f'pronunciation-{song.x}']
        self.status(self.submit(form, content='原指导'), 200)
        before = self.proof(song.piece)
        breath = before.forms[f'breath-{song.a}-2']
        for missing in ('occurrence_id', 'target_type'):
            fields = form.fields | {'content': '缺项变更'}
            del fields[missing]
            self.reject(self.request(form.path, fields))
        self.reject(self.submit(form, occurrence_id=other, content='他章唱句'))
        self.reject(self.submit(form, target_type='slot', content='类型不符'))
        self.reject(self.submit(form, content='  '))
        self.reject(self.submit(breath, start_beat=3, content='非起拍'))
        self.reject(self.submit(breath, voice_id=song.c, content='空声部'))
        self.reject(self.submit(breath, voice_id=voice, content='他章拍位'))
        self.assertEqual(self.proof(song.piece).rows, before.rows)
        self.assertEqual(self.fetch('SELECT content, active FROM marks ORDER BY id'), [('原指导', 1)])
