from contextlib import closing
from http.client import HTTPConnection
from urllib.parse import urlencode

from length_fixtures import record_case
from proof.server import initialize_database
from tests.http_fixture import WebCase


def ref(row):
    return f'{row.occurrence}:{row.voice}:{row.start}'


class LengthExchangeTests(WebCase):
    def _exchange(self, piece, left, right):
        form = self.proof(piece).forms['length-exchange']
        reply = self.submit(form, left=left, right=right)
        return reply

    def _row(self, page, occurrence):
        return next(row for row in page.rows if row.occurrence == occurrence)

    def test_form_offers_composite_choices(self):
        piece, voices, occ = record_case(self, '三声部续录')
        page = self.proof(piece)
        form = page.forms['length-exchange']
        self.assertEqual(form.path, '/length-exchange')
        self.assertEqual(form.fields['piece'], str(piece))
        self.assertIn('left', form.fields)
        self.assertIn('right', form.fields)
        html = self.request('/preview?' + f'piece={piece}').body.decode()
        x, y = occ['X'], occ['Y']
        self.assertIn(f'value="{x}:{voices["甲"]}:1"', html)
        self.assertIn(f'value="{y}:{voices["乙"]}:1"', html)

    def test_three_voice_continuation_then_undo_conflict(self):
        piece, voices, occ = record_case(self, '三声部续录')
        a, b, c = voices['甲'], voices['乙'], voices['丙']
        x, y, z = occ['X'], occ['Y'], occ['Z']

        # Marks before the exchange: pronunciation follows X, breath stays at 甲:1.
        before = self.proof(piece)
        self.status(self.submit(before.forms[f'pronunciation-{x}'], content='X 音'), 200)
        self.status(self.submit(before.forms[f'breath-{a}-1'], content='甲一拍换气'), 200)

        old_issue = self.issue(piece)
        old_number = old_issue.number('X-Score-Number')

        x_row = self._row(self.proof(piece), x)
        y_row = self._row(self.proof(piece), y)
        reply = self._exchange(piece, ref(x_row), ref(y_row))
        self.status(reply, 200)
        revision = reply.number('X-Exchange-Id')
        self.assertTrue(revision)

        page_a = self.proof(piece, a)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop, r.pronunciation, r.breath) for r in page_a.rows],
            [(y, 1, 3, '', '甲一拍换气'), (None, 3, 7, '', '')])
        page_b = self.proof(piece, b)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop, r.pronunciation, r.breath) for r in page_b.rows],
            [(x, 1, 5, 'X 音', ''), (None, 5, 7, '', '')])
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, c).rows],
            [(z, 1, 7)])

        # Continue on 甲 after Y ends at beat 3.
        d = self.register(piece, a, 'D', 1)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, a).rows],
            [(y, 1, 3), (d, 3, 4), (None, 4, 7)])

        # Undo would put X [1,5) over D [3,4): 409, nothing posted.
        conflict = self.request('/undo', {'piece': piece, 'revision': revision})
        self.reject(conflict, 409)
        self.assertNotIn('x-exchange-id', conflict.headers)
        self.assertEqual(self.fetch('SELECT reverted FROM exchanges WHERE id = ?', (revision,)),
                         [(0,)])

        # The new part score still contains D and the [4,7) tail rest.
        new_part = self.issue(piece, a)
        self.assertEqual(new_part.document().rows, self.proof(piece, a).rows)
        self.assertIn(str(d).encode(), new_part.body)

        # Replaying init / reopening keeps the old signed product byte-identical.
        self.assertEqual(initialize_database(self.db), None)
        port, close = make_server_like(self.db)
        try:
            with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as client:
                client.request('POST', '/pickup', urlencode({'number': old_number}).encode(),
                               {'Content-Type': 'application/x-www-form-urlencoded'})
                response = client.getresponse()
                reopened_body = response.read()
                self.assertEqual(response.status, 200)
            self.assertEqual(reopened_body, old_issue.body)
            picked = self.status(self.pickup(old_number), 200)
            self.assertEqual(picked.body, old_issue.body)
        finally:
            close()

    def test_continue_on_b_then_undo_succeeds(self):
        piece, voices, occ = record_case(self, '三声部续录')
        a, b = voices['甲'], voices['乙']
        x, y = occ['X'], occ['Y']
        revision = self.status(self._exchange(
            piece, ref(self._row(self.proof(piece), x)), ref(self._row(self.proof(piece), y))),
            200).number('X-Exchange-Id')

        d = self.register(piece, b, 'D', 1)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, b).rows],
            [(x, 1, 5), (d, 5, 6), (None, 6, 7)])

        reply = self.request('/undo', {'piece': piece, 'revision': revision})
        self.status(reply, 200)
        self.assertEqual(reply.number('X-Exchange-Id'), revision)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, b).rows],
            [(y, 1, 3), (None, 3, 5), (d, 5, 6), (None, 6, 7)])
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, a).rows],
            [(x, 1, 5), (None, 5, 7)])

    def test_undo_first_then_continue_on_b_starts_at_3(self):
        piece, voices, occ = record_case(self, '三声部续录')
        b = voices['乙']
        x, y = occ['X'], occ['Y']
        revision = self.status(self._exchange(
            piece, ref(self._row(self.proof(piece), x)), ref(self._row(self.proof(piece), y))),
            200).number('X-Exchange-Id')
        self.status(self.request('/undo', {'piece': piece, 'revision': revision}), 200)
        d = self.register(piece, b, 'D', 1)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, b).rows],
            [(y, 1, 3), (d, 3, 4), (None, 4, 7)])

    def test_tail_rest_branch_undo_without_continuation(self):
        piece, voices, occ = record_case(self, '尾段休止')
        a, b = voices['甲'], voices['乙']
        l, x, y = occ['L'], occ['X'], occ['Y']
        page = self.proof(piece)
        revision = self.status(self._exchange(piece, ref(self._row(page, x)),
                                              ref(self._row(page, y))), 200
                               ).number('X-Exchange-Id')
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, a).rows],
            [(l, 1, 3), (y, 3, 5), (None, 5, 7)])
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, b).rows],
            [(x, 1, 5), (None, 5, 7)])
        self.status(self.request('/undo', {'piece': piece, 'revision': revision}), 200)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, a).rows],
            [(l, 1, 3), (x, 3, 7)])
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, b).rows],
            [(y, 1, 3), (None, 3, 7)])

    def test_overshoot_returns_409_and_keeps_score(self):
        piece, voices, occ = record_case(self, '越过收拍')
        a, b = voices['甲'], voices['乙']
        x, y = occ['X'], occ['Y']
        before = self.proof(piece)
        reply = self._exchange(piece, f'{y}:{a}:5', f'{x}:{b}:1')
        self.reject(reply, 409)
        self.assertIn(b'length-exchange', reply.body)
        self.assertEqual(self.proof(piece).rows, before.rows)
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(0,)])
        self.assertEqual(self.fetch('SELECT count(*) FROM piece_layout'), [(0,)])

    def test_overlap_returns_409_and_preserves_new_phrase(self):
        piece, voices, occ = record_case(self, '三声部续录')
        b = voices['乙']
        x, y = occ['X'], occ['Y']
        d = self.register(piece, b, 'D', 1)
        before = self.proof(piece)
        reply = self._exchange(piece, f'{x}:{voices["甲"]}:1', f'{y}:{b}:1')
        self.reject(reply, 409)
        self.assertEqual(self.proof(piece).rows, before.rows)
        self.assertTrue(any(r.occurrence == d for r in self.proof(piece, b).rows))
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(0,)])

    def test_stale_ref_after_equal_exchange_returns_409(self):
        piece, voices, occ = record_case(self, '三声部续录')
        a = voices['甲']
        saved_form = self.proof(piece).forms['length-exchange']
        self.assertEqual(saved_form.fields['left'], f'{occ["X"]}:{a}:1')
        ding = self.add_voice(piece, '丁')
        t = self.register(piece, ding, 'T', 4)
        x = occ['X']
        equal_form = self.proof(piece).forms['exchange']
        self.status(self.submit(equal_form, left=x, right=t), 200)
        # Resubmitting the saved old form unchanged also conflicts with 409.
        self.reject(self.submit(saved_form), 409)
        # Saved stale composite still claims X is at 甲:1.
        stale = self.request('/length-exchange', {
            'piece': piece, 'left': f'{x}:{a}:1',
            'right': f'{occ["Y"]}:{voices["乙"]}:1'})
        self.reject(stale, 409)
        current_x = self._row(self.proof(piece), x)
        self.assertEqual((current_x.voice, current_x.start), (ding, 1))
        # Only the ordinary equal exchange was recorded.
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(1,)])
        self.assertEqual(self.fetch('SELECT kind FROM exchanges'), [('equal',)])

    def test_invalid_refs_are_422(self):
        piece, voices, occ = record_case(self, '三声部续录')
        x, y = occ['X'], occ['Y']
        valid_y = f'{y}:{voices["乙"]}:1'
        form = self.proof(piece).forms['length-exchange']
        for bad in ('', '1', '1:2', 'a:2:3', '0:1:1', '1:0:1', '1:1:0',
                    '1:2:3:4', ' 1:2:3', '1:2:3 '):
            with self.subTest(bad=bad):
                reply = self.request('/length-exchange',
                                     {'piece': piece, 'left': bad, 'right': valid_y})
                self.reject(reply, 422)
        same = self.submit(form, left=f'{x}:{voices["甲"]}:1',
                           right=f'{x}:{voices["甲"]}:1')
        self.reject(same, 422)
        outside = self.create_piece('另章')
        ov = self.add_voice(outside, '外声')
        other = self.register(outside, ov, '外句', 4)
        cross = self.request('/length-exchange', {
            'piece': piece, 'left': f'{other}:{ov}:1', 'right': valid_y})
        self.reject(cross, 422)
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(0,)])

    def test_equal_length_or_same_voice_is_422(self):
        song = self.chorus()
        form = self.proof(song.piece).forms['length-exchange']
        # X and Y are different voices but equal length.
        self.reject(self.submit(
            form, left=f'{song.x}:{song.a}:2', right=f'{song.y}:{song.b}:2'), 422)
        # Same voice, unequal lengths (L=2 then X=4).
        piece, voices, occ = record_case(self, '尾段休止')
        form = self.proof(piece).forms['length-exchange']
        self.reject(self.submit(
            form, left=f'{occ["L"]}:{voices["甲"]}:1',
            right=f'{occ["X"]}:{voices["甲"]}:3'), 422)
        self.assertEqual(self.fetch('SELECT count(*) FROM exchanges'), [(0,)])

    def test_empty_voice_starts_at_beat_one_after_adoption(self):
        piece, voices, occ = record_case(self, '三声部续录')
        x, y = occ['X'], occ['Y']
        self.status(self._exchange(piece, f'{x}:{voices["甲"]}:1',
                                   f'{y}:{voices["乙"]}:1'), 200)
        ding = self.add_voice(piece, '丁')
        phrase = self.register(piece, ding, '入拍', 2)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, ding).rows],
            [(phrase, 1, 3), (None, 3, 7)])

    def test_extended_common_stop_does_not_shrink_on_undo(self):
        piece, voices, occ = record_case(self, '三声部续录')
        a, c = voices['甲'], voices['丙']
        x, y = occ['X'], occ['Y']
        rev = self.status(self._exchange(piece, f'{x}:{a}:1', f'{y}:{voices["乙"]}:1'), 200
                          ).number('X-Exchange-Id')
        self.register(piece, c, 'E', 4)  # [7,11), extends boundary to 11
        self.status(self.request('/undo', {'piece': piece, 'revision': rev}), 200)
        a_rows = self.proof(piece, a).rows
        self.assertEqual([(r.occurrence, r.start, r.stop) for r in a_rows],
                         [(x, 1, 5), (None, 5, 11)])
        self.assertEqual(self.fetch('SELECT common_stop FROM piece_layout'), [('11',)])

    def test_stale_mark_forms_after_length_exchange_resolve(self):
        piece, voices, occ = record_case(self, '三声部续录')
        a, b = voices['甲'], voices['乙']
        x, y = occ['X'], occ['Y']
        old_a = self.proof(piece, a)
        px_form = old_a.forms[f'pronunciation-{x}']
        breath_form = old_a.forms[f'breath-{a}-1']
        self.status(self._exchange(piece, f'{x}:{a}:1', f'{y}:{b}:1'), 200)
        # Submit the saved old-page targets after X has moved to 乙:1.
        self.status(self.submit(px_form, content='旧发音随 X'), 200)
        self.status(self.submit(breath_form, content='旧换气留甲首拍'), 200)
        row_x = self._row(self.proof(piece, b), x)
        row_y = self._row(self.proof(piece, a), y)
        self.assertEqual((row_x.pronunciation, row_x.breath), ('旧发音随 X', ''))
        self.assertEqual((row_y.pronunciation, row_y.breath), ('', '旧换气留甲首拍'))

    def test_unknown_piece_is_404(self):
        reply = self.request('/length-exchange',
                             {'piece': 9999, 'left': '1:1:1', 'right': '2:2:1'})
        self.reject(reply, 404)

    def test_continuation_can_extend_common_stop(self):
        piece, voices, occ = record_case(self, '三声部续录')
        a, c = voices['甲'], voices['丙']
        x, y, z = occ['X'], occ['Y'], occ['Z']
        self.status(self._exchange(piece, f'{x}:{voices["甲"]}:1',
                                   f'{y}:{voices["乙"]}:1'), 200)
        ext = self.register(piece, c, 'E', 1)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, c).rows],
            [(z, 1, 7), (ext, 7, 8)])
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, a).rows],
            [(y, 1, 3), (None, 3, 8)])

    def test_combined_and_scoped_issues_match_proof(self):
        piece, voices, occ = record_case(self, '三声部续录')
        x, y = occ['X'], occ['Y']
        self.status(self._exchange(piece, f'{x}:{voices["甲"]}:1',
                                   f'{y}:{voices["乙"]}:1'), 200)
        combined = self.proof(piece)
        issued = self.issue(piece)
        self.assertEqual(issued.document().rows, combined.rows)
        scoped = self.issue(piece, voices['甲'])
        self.assertEqual(scoped.document().rows, self.proof(piece, voices['甲']).rows)
        self.status(self.pickup(issued.number('X-Score-Number')), 200)

    def test_equal_exchange_after_adoption_syncs_positions(self):
        piece = self.create_piece('混排')
        a = self.add_voice(piece, '甲')
        b = self.add_voice(piece, '乙')
        d = self.add_voice(piece, '丁')
        x = self.register(piece, a, 'X', 4)
        y = self.register(piece, b, 'Y', 2)
        e = self.register(piece, d, 'E', 2)
        rev_l = self.status(self._exchange(piece, f'{x}:{a}:1', f'{y}:{b}:1'), 200
                            ).number('X-Exchange-Id')
        # 甲 now has Y [1,3); equal-swap it with E [1,3) on 丁.
        eq_form = self.proof(piece).forms['exchange']
        self.status(self.submit(eq_form, left=y, right=e), 200)
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, a).rows],
            [(e, 1, 3), (None, 3, 5)])
        self.assertEqual(
            [(r.occurrence, r.start, r.stop) for r in self.proof(piece, d).rows],
            [(y, 1, 3), (None, 3, 5)])
        # The length revision's landing moved, so its undo now conflicts 409.
        self.reject(self.request('/undo', {'piece': piece, 'revision': rev_l}), 409)

    def test_reverted_length_undo_is_409(self):
        piece, voices, occ = record_case(self, '尾段休止')
        x, y = occ['X'], occ['Y']
        rev = self.status(self._exchange(piece, f'{x}:{voices["甲"]}:3',
                                         f'{y}:{voices["乙"]}:1'), 200
                          ).number('X-Exchange-Id')
        self.status(self.request('/undo', {'piece': piece, 'revision': rev}), 200)
        again = self.request('/undo', {'piece': piece, 'revision': rev})
        self.reject(again, 409)

    def test_length_exchange_on_top_of_effective_equal_exchange(self):
        piece = self.create_piece('先等后异')
        a = self.add_voice(piece, '甲')
        b = self.add_voice(piece, '乙')
        ding = self.add_voice(piece, '丁')
        x = self.register(piece, a, 'X', 4)
        y = self.register(piece, b, 'Y', 2)
        e = self.register(piece, ding, 'E', 4)
        # Effective equal swap X <-> E first.
        self.status(self.submit(self.proof(piece).forms['exchange'], left=x, right=e), 200)
        self.assertEqual((self._row(self.proof(piece), x).voice,
                          self._row(self.proof(piece), x).start), (ding, 1))
        # First unequal exchange starts from the current working score.
        reply = self._exchange(piece, f'{y}:{b}:1', f'{e}:{a}:1')
        self.status(reply, 200)
        self.assertEqual(
            [(r.occurrence, r.voice, r.start, r.stop) for r in self.proof(piece).rows
             if r.occurrence is not None],
            [(y, a, 1, 3), (e, b, 1, 5), (x, ding, 1, 5)])

    def test_bad_envelope_on_length_exchange_is_400(self):
        import http.client
        with closing(http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as client:
            client.request('POST', '/length-exchange', b'not-utf8-%ff',
                           {'Content-Type': 'application/x-www-form-urlencoded'})
            response = client.getresponse()
            self.assertEqual(response.status, 400)
            response.read()

    def test_cumulative_coordinates_pass_single_phrase_cap(self):
        piece = self.create_piece('超长')
        voice = self.add_voice(piece, '甲')
        cap = (1 << 63) - 1
        first = self.register(piece, voice, '长句', cap)
        second = self.register(piece, voice, '接句', 1)
        rows = {(r.occurrence): (r.start, r.stop) for r in self.proof(piece).rows
                if r.occurrence is not None}
        self.assertEqual(rows[first], (1, cap + 1))
        self.assertEqual(rows[second], (cap + 1, cap + 2))

    def test_adopted_layout_keeps_beyond_int64_coordinates(self):
        piece = self.create_piece('异长超长')
        a = self.add_voice(piece, '甲')
        b = self.add_voice(piece, '乙')
        x = self.register(piece, a, 'X', 4)
        y = self.register(piece, b, 'Y', 2)
        self.status(self._exchange(piece, f'{x}:{a}:1', f'{y}:{b}:1'), 200)
        cap = (1 << 63) - 1
        huge = self.register(piece, a, '浩', cap)   # starts at 3
        tail = self.register(piece, a, '尾', 1)      # starts at 3 + cap
        expected_start = 3 + cap
        rows = {r.occurrence: (r.start, r.stop) for r in self.proof(piece, a).rows
                if r.occurrence is not None}
        self.assertEqual(rows[huge], (3, expected_start))
        self.assertEqual(rows[tail], (expected_start, expected_start + 1))
        # A syntactically valid but wrong huge coordinate is a 409 landing conflict.
        reply = self.request('/length-exchange', {
            'piece': piece,
            'left': f'{tail}:{a}:{expected_start + 999}',
            'right': f'{x}:{b}:1'})
        self.reject(reply, 409)


def make_server_like(db_path):
    """Reopen the working database on an ephemeral server; return (port, close)."""
    from proof.server import make_server
    from threading import Thread
    server = make_server(db_path, 0)
    thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()

    def close():
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    return server.server_port, close
