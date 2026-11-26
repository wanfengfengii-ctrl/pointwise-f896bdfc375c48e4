from collections.abc import Iterable, Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class BeatSpan:
    start: int
    stop: int


def accumulate_spans(lengths: Iterable[int]) -> Iterator[BeatSpan]:
    start = 1
    for length in lengths:
        stop = start + length
        yield BeatSpan(start, stop)
        start = stop


def arrangement_length(spans: Iterable[BeatSpan]) -> int:
    return max((span.stop - 1 for span in spans), default=0)
