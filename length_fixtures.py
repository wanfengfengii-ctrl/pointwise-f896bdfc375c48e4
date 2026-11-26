import unittest

from tests.http_fixture import WebCase


CASES = {
    "三声部续录": (
        ("甲", (("X", 4),)),
        ("乙", (("Y", 2),)),
        ("丙", (("Z", 6),)),
    ),
    "尾段休止": (
        ("甲", (("L", 2), ("X", 4))),
        ("乙", (("Y", 2),)),
    ),
    "越过收拍": (
        ("甲", (("L", 4), ("Y", 2))),
        ("乙", (("X", 4),)),
    ),
}


def record_case(web, case):
    piece = web.create_piece(case)
    voices = {}
    occurrences = {}
    for name, phrases in CASES[case]:
        voice = web.add_voice(piece, name)
        voices[name] = voice
        for lyrics, beats in phrases:
            occurrences[lyrics] = web.register(piece, voice, lyrics, beats)
    return piece, voices, occurrences


class LengthFixtures(WebCase):
    def test_original_pages_and_printout(self):
        for case, recorded in CASES.items():
            with self.subTest(case=case):
                piece, voices, occurrences = record_case(self, case)
                expected = {}
                for name, phrases in recorded:
                    start = 1
                    for lyrics, beats in phrases:
                        stop = start + beats
                        expected[occurrences[lyrics]] = (voices[name], start, stop)
                        start = stop
                page = self.proof(piece)
                observed = {row.occurrence: (row.voice, row.start, row.stop)
                            for row in page.rows}
                self.assertEqual(observed, expected)
                self.assertEqual(self.issue(piece).document().rows, page.rows)


if __name__ == "__main__":
    unittest.main()
