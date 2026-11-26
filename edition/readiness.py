from arrange.current import CurrentArrangement


class IssueRejected(ValueError):
    pass


def check_issue_scope(arrangement: CurrentArrangement, voice_id: int | None) -> int | None:
    if voice_id is not None and all(voice.id != voice_id for voice in arrangement.voices):
        raise IssueRejected('这个乐章没有所选签谱声部。')
    if not arrangement.placements:
        raise IssueRejected('乐章有唱句排拍后才能签谱。')
    return voice_id
