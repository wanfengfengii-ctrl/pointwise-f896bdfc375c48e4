from collections.abc import Iterable, Mapping
from html import escape

from proof.targets import encode_breath_target, encode_pronunciation_target
from rehearsal.reading import RehearsalRow


def field(name: str, label: str, *, input_type: str = 'text') -> str:
    return (f'<label>{escape(label)} <input name="{escape(name)}" '
            f'type="{escape(input_type)}" required></label>')


def select_field(name: str, label: str, options: Iterable[tuple[object, str]]) -> str:
    choices = ''.join(f'<option value="{escape(str(value))}">{escape(text)}</option>'
                      for value, text in options)
    return f'<label>{escape(label)} <select name="{escape(name)}" required>{choices}</select></label>'


def post_form(form_id: str, path: str, fields: Mapping[str, str | int], button: str,
              inputs: str = '') -> str:
    hidden = ''.join(f'<input type="hidden" name="{escape(key)}" value="{escape(str(value))}">'
                     for key, value in fields.items())
    return (f'<form id="{escape(form_id)}" method="post" action="{escape(path)}">'
            f'{hidden}{inputs}<button type="submit">{escape(button)}</button></form>')


def proof_context(piece_id: int, scope: int | None) -> dict[str, int]:
    fields = {'piece': piece_id}
    if scope is not None:
        fields['scope'] = scope
    return fields


def render_mark_forms(piece_id: int, row: RehearsalRow, scope: int | None) -> str:
    if row.occurrence_id is None:
        return ''
    pronunciation = encode_pronunciation_target(piece_id, row.occurrence_id)
    breath = encode_breath_target(piece_id, row.voice_id, row.start)
    if scope is not None:
        pronunciation['scope'] = breath['scope'] = str(scope)
    return (
        post_form(f'pronunciation-{row.occurrence_id}', '/mark', pronunciation,
                  '登记发音', field('content', '发音记号'))
        + post_form(f'breath-{row.voice_id}-{row.start}', '/mark', breath,
                    '登记换气', field('content', '换气记号'))
    )


def render_exchange_form(piece_id: int, options: list[tuple[int, str]]) -> str:
    if len(options) < 2:
        return ''
    return post_form('exchange', '/exchange', {'piece': piece_id}, '交换唱句',
                     select_field('left', '第一处', options) + select_field('right', '第二处', options))


def render_length_exchange_form(piece_id: int, options: list[tuple[str, str]]) -> str:
    if len(options) < 2:
        return ''

    def composite_select(name: str, label: str, selected_index: int) -> str:
        default_value = escape(str(options[selected_index][0]))
        choices = ''.join(
            f'<option value="{escape(str(value))}"'
            f'{" selected" if index == selected_index else ""}>{escape(text)}</option>'
            for index, (value, text) in enumerate(options))
        # The value attribute mirrors the selected option for simple form parsers.
        return (f'<label>{escape(label)} <select name="{escape(name)}" '
                f'value="{default_value}" required>{choices}</select></label>')

    inputs = (composite_select('left', '第一处（出现号:声部号:起拍）', 0)
              + composite_select('right', '第二处（出现号:声部号:起拍）', 1))
    return post_form('length-exchange', '/length-exchange', {'piece': piece_id}, '异长换句', inputs)


def render_undo_form(piece_id: int, revision_id: int, scope: int | None) -> str:
    fields = proof_context(piece_id, scope)
    fields['revision'] = revision_id
    return post_form(f'undo-{revision_id}', '/undo', fields, f'撤销换位 {revision_id}')
