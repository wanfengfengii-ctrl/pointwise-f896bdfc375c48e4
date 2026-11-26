from tests.http_fixture import WebCase


class ArrangementTests(WebCase):
    def test_exchange_then_undo(self):
        song = self.chorus()
        original = self.proof(song.piece).rows
        revision = self.exchange(song.piece, song.x, song.y)
        a = self.proof(song.piece, song.a)
        b = self.proof(song.piece, song.b)
        self.assertEqual([(row.occurrence, row.start, row.stop, row.origin) for row in a.rows],
                         [(song.lead_a, 1, 2, song.a), (song.y, 2, 4, song.b)])
        self.assertEqual([(row.occurrence, row.start, row.stop, row.origin) for row in b.rows],
                         [(song.lead_b, 1, 2, song.b), (song.x, 2, 4, song.a)])
        undo = a.forms[f'undo-{revision}']
        self.assertEqual(self.status(self.submit(undo), 200).number('X-Exchange-Id'), revision)
        self.assertEqual(self.proof(song.piece).rows, original)
        self.reject(self.submit(undo))
        self.reject(self.submit(undo, revision=revision + 100))
        self.assertEqual(self.fetch('SELECT reverted FROM exchanges WHERE id = ?', (revision,)), [(1,)])
        self.assertEqual(self.proof(song.piece).rows, original)

    def test_reject_incompatible_exchange(self):
        song = self.chorus()
        view = self.proof(song.piece)
        form = view.forms['exchange']
        for left, right in [(song.lead_a, song.y), (song.x, song.x)]:
            reply = self.reject(self.submit(form, left=left, right=right))
            self.assertNotIn('x-exchange-id', reply.headers)
        self.assertEqual(self.proof(song.piece).rows, view.rows)
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(0,)])

    def test_cross_piece_exchange_is_rejected(self):
        song = self.chorus()
        outside = self.create_piece('另练')
        voice = self.add_voice(outside, '另声部')
        other = self.register(outside, voice, '等长句', 2)
        local = self.proof(song.piece)
        elsewhere = self.proof(outside).rows
        self.reject(self.submit(local.forms['exchange'], left=song.x, right=other))
        self.assertEqual(self.proof(song.piece).rows, local.rows)
        self.assertEqual(self.proof(outside).rows, elsewhere)
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(0,)])

    def test_undo_requires_both_current_endpoints(self):
        song = self.chorus()
        extra = self.register(song.piece, song.c, '第三处', 2)
        first = self.exchange(song.piece, song.x, song.y)
        undo = self.proof(song.piece).forms[f'undo-{first}']
        self.exchange(song.piece, song.x, extra)
        before = self.proof(song.piece)
        self.assertNotIn(f'undo-{first}', before.forms)
        self.reject(self.submit(undo))
        self.assertEqual(self.proof(song.piece).rows, before.rows)
        self.assertEqual(self.fetch('SELECT reverted FROM exchanges ORDER BY id'), [(0,), (0,)])
