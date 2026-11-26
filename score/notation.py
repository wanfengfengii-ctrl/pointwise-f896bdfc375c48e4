import re


class InvalidNotation(ValueError):
    pass


MAX_BEAT_LENGTH = (1 << 63) - 1


def validate_beat_length(value: int) -> int:
    if type(value) is not int or not 1 <= value <= MAX_BEAT_LENGTH:
        raise InvalidNotation('拍长须是可存储的正整数。')
    return value


def parse_beat_length(raw: str) -> int:
    text = raw.strip()
    if not re.fullmatch(r'[+-]?[0-9]+', text):
        raise InvalidNotation('拍长须使用十进制整数。')
    try:
        value = int(text, 10)
    except ValueError as error:
        raise InvalidNotation('拍长须是可存储的正整数。') from error
    return validate_beat_length(value)


def validate_lyrics(lyrics: str) -> str:
    if not isinstance(lyrics, str) or not lyrics.strip() or '\x00' in lyrics:
        raise InvalidNotation('请输入有效的非空唱词。')
    return lyrics
