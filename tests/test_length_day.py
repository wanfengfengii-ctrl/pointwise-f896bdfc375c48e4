"""End-to-end demonstration of unequal length exchanges.

Run from the repository root:
    python3 -B -m tests.test_length_day

Uses a temporary working database on loopback HTTP and exits non-zero if any
demonstrated result stops matching the LENGTH_EXCHANGE.md contract.
"""
import json

from length_fixtures import record_case
from tests.http_fixture import WebCase


def intervals(document, voice=None):
    rows = document.rows if voice is None else [r for r in document.rows if r.voice == voice]
    result = []
    for row in rows:
        label = '休止' if row.occurrence is None else f'#{row.occurrence} {row.lyrics}'
        result.append(f'{label} [{row.start},{row.stop})')
    return result


class LengthDayDemo(WebCase):
    def test_continuation_and_undo_conflict(self):
        print('\n=== 松桥合唱团：跨声部异长换句整日演示 ===', flush=True)
        piece, voices, occ = record_case(self, '三声部续录')
        a, b, c = voices['甲'], voices['乙'], voices['丙']
        x, y, z = occ['X'], occ['Y'], occ['Z']
        print(f'乐章 {piece}；甲={a} 乙={b} 丙={c}；出现号 X=#{x} Y=#{y} Z=#{z}', flush=True)
        print('初始合排：' + ' | '.join(intervals(self.proof(piece))), flush=True)

        # Marks travel with the phrase / stay at the original voice and beat.
        before = self.proof(piece)
        self.status(self.submit(before.forms[f'pronunciation-{x}'], content='X 咬字'), 200)
        self.status(self.submit(before.forms[f'breath-{a}-1'], content='甲首拍换气'), 200)

        old_score = self.issue(piece)
        old_number = old_score.number('X-Score-Number')
        print(f'换句前旧谱签发：谱号 {old_number}', flush=True)

        form = self.proof(piece).forms['length-exchange']
        left = f'{x}:{a}:1'
        right = f'{y}:{b}:1'
        reply = self.submit(form, left=left, right=right)
        self.status(reply, 200)
        revision = reply.number('X-Exchange-Id')
        print(f'POST /length-exchange {left} <-> {right} -> 200，换位号 {revision}', flush=True)
        print('换句后甲校样：' + ' | '.join(intervals(self.proof(piece, a), a)), flush=True)
        print('换句后乙校样：' + ' | '.join(intervals(self.proof(piece, b), b)), flush=True)
        a_rows = self.proof(piece, a).rows
        b_rows = self.proof(piece, b).rows
        self.assertEqual([(r.occurrence, r.start, r.stop) for r in a_rows],
                         [(y, 1, 3), (None, 3, 7)])
        self.assertEqual([(r.occurrence, r.start, r.stop, r.pronunciation, r.breath) for r in b_rows],
                         [(x, 1, 5, 'X 咬字', ''), (None, 5, 7, '', '')])
        self.assertEqual(next(r for r in a_rows if r.occurrence == y).breath, '甲首拍换气')

        d = self.register(piece, a, 'D', 1)
        a_after = self.proof(piece, a)
        print(f'甲沿原入口续录 D=#{d}，甲校样：' + ' | '.join(intervals(a_after, a)), flush=True)
        self.assertEqual([(r.occurrence, r.start, r.stop) for r in a_after.rows],
                         [(y, 1, 3), (d, 3, 4), (None, 4, 7)])

        conflict = self.request('/undo', {'piece': piece, 'revision': revision})
        self.status(conflict, 409)
        print(f'用原换位号 {revision} 撤销 -> 409（原 X 区间 [1,5) 会盖住 D [3,4)）', flush=True)
        self.assertIn(b'role="alert"', conflict.body)
        self.assertEqual(self.fetch('SELECT reverted FROM exchanges WHERE id = ?', (revision,)),
                         [(0,)])

        current_a = self.proof(piece, a)
        print('409 后当前甲校样：' + ' | '.join(intervals(current_a, a)), flush=True)
        new_part = self.issue(piece, a)
        new_number = new_part.number('X-Score-Number')
        print(f'甲新签分谱：谱号 {new_number}：' + ' | '.join(intervals(new_part.document(), a)),
              flush=True)
        self.assertEqual(new_part.document().rows, current_a.rows)
        new_all = self.issue(piece)
        new_all_number = new_all.number('X-Score-Number')
        print(f'新签合排谱：谱号 {new_all_number}：' + ' | '.join(intervals(new_all.document())),
              flush=True)
        self.assertEqual(new_all.document().rows, self.proof(piece).rows)

        picked_old = self.status(self.pickup(old_number), 200)
        self.assertEqual(picked_old.body, old_score.body)
        print(f'按旧号 {old_number} 领取：与签发成品逐字节一致', flush=True)

        # Successful contrast: continue on 乙 first, then undo still fits.
        piece2, voices2, occ2 = record_case(self, '三声部续录')
        a2, b2 = voices2['甲'], voices2['乙']
        revision2 = self.status(
            self.submit(self.proof(piece2).forms['length-exchange'],
                        left=f'{occ2["X"]}:{a2}:1', right=f'{occ2["Y"]}:{b2}:1'), 200
        ).number('X-Exchange-Id')
        d2 = self.register(piece2, b2, 'D', 1)
        self.assertEqual((self._row(piece2, d2).start, self._row(piece2, d2).stop), (5, 6))
        ok_undo = self.request('/undo', {'piece': piece2, 'revision': revision2})
        self.status(ok_undo, 200)
        b2_rows = self.proof(piece2, b2).rows
        print('对照：乙先续录 D [5,6) 再撤销 -> 200；乙校样：'
              + ' | '.join(intervals(self.proof(piece2, b2), b2)), flush=True)
        self.assertEqual([(r.occurrence, r.start, r.stop) for r in b2_rows],
                         [(occ2['Y'], 1, 3), (None, 3, 5), (d2, 5, 6), (None, 6, 7)])

        print('演示结论：续录落点正确；续录占用原区间后撤销被 409 退回且不落账；'
              '新签谱与校样一致，旧谱按原号原样领取。', flush=True)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'length.unequal_exchange_continuation_conflict',
            'input': {'piece': piece, 'voices': {'甲': a, '乙': b, '丙': c},
                      'occurrences': {'X': x, 'Y': y, 'Z': z, 'D': d},
                      'lengths': {'X': 4, 'Y': 2, 'D': 1}, 'revision': revision},
            'expected': {
                'after_exchange_jia': [[y, 1, 3], ['rest', 3, 7]],
                'continuation_d': [d, 3, 4],
                'undo_status': 409,
                'jia_after_conflict': [[y, 1, 3], [d, 3, 4], ['rest', 4, 7]],
                'new_part_number': new_number,
                'old_score_bytes_equal': True,
                'contrast_yi_rows': [[occ2['Y'], 1, 3], ['rest', 3, 5], [d2, 5, 6],
                                     ['rest', 6, 7]],
            },
            'actual': {
                'jia_after_exchange': [(r.occurrence, r.start, r.stop) for r in a_rows],
                'jia_after_continuation': [(r.occurrence, r.start, r.stop) for r in a_after.rows],
                'undo_status': conflict.status,
                'jia_after_conflict': [(r.occurrence, r.start, r.stop) for r in current_a.rows],
                'new_part_rows': [(r.occurrence, r.start, r.stop)
                                  for r in new_part.document().rows],
                'old_score_bytes_equal': picked_old.body == old_score.body,
                'contrast_yi_rows': [(r.occurrence, r.start, r.stop) for r in b2_rows],
            },
            'code_paths': ['proof/server.py', 'proof/actions.py', 'proof/pages.py',
                           'arrange/exchange.py', 'arrange/current.py',
                           'arrange/recording.py', 'rehearsal/reading.py',
                           'edition/issue.py', 'edition/pickup.py'],
            'oracle': '异长换句按出现号:声部:起拍办理；各唱自身拍长落对方原起拍；'
                      '甲续录于第3拍；D占[3,4)使X原区间放不下，撤销409且不落账。',
        }, ensure_ascii=False), flush=True)

    def _row(self, piece, occurrence):
        return next(row for row in self.proof(piece).rows if row.occurrence == occurrence)


if __name__ == '__main__':
    import unittest
    unittest.main(verbosity=2)
