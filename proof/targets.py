import re
from collections.abc import Mapping

from rehearsal.breaths import BreathTarget
from rehearsal.pronunciation import PronunciationTarget


class InvalidFormTarget(ValueError):
    pass


def form_number(fields: Mapping[str, str], name: str, *, database_id: bool = True) -> int:
    raw = fields.get(name, '')
    if not re.fullmatch(r'[0-9]+', raw):
        raise InvalidFormTarget(f'缺少有效的表单字段 {name}。')
    try:
        value = int(raw, 10)
    except ValueError as error:
        raise InvalidFormTarget(f'表单字段 {name} 超出范围。') from error
    if value <= 0 or (database_id and value >= 1 << 63):
        raise InvalidFormTarget(f'表单字段 {name} 超出范围。')
    return value


def encode_pronunciation_target(piece_id: int, occurrence_id: int) -> dict[str, str]:
    return {'piece': str(piece_id), 'kind': 'pronunciation', 'target_type': 'occurrence',
            'occurrence_id': str(occurrence_id)}


def encode_breath_target(piece_id: int, voice_id: int, start_beat: int) -> dict[str, str]:
    return {'piece': str(piece_id), 'kind': 'breath', 'target_type': 'slot',
            'voice_id': str(voice_id), 'start_beat': str(start_beat)}


def decode_mark_target(fields: Mapping[str, str]) -> PronunciationTarget | BreathTarget:
    piece = form_number(fields, 'piece')
    kind = fields.get('kind'), fields.get('target_type')
    if kind == ('pronunciation', 'occurrence') and not {'voice_id', 'start_beat'} & fields.keys():
        return PronunciationTarget(piece, form_number(fields, 'occurrence_id'))
    if kind == ('breath', 'slot') and 'occurrence_id' not in fields:
        return BreathTarget(piece, form_number(fields, 'voice_id'),
                            form_number(fields, 'start_beat', database_id=False))
    raise InvalidFormTarget('记号类型和表单办理目标不相符。')
