from collections.abc import Callable, Mapping
from html import escape

from edition.snapshot import PrintSnapshot
from rehearsal.reading import RehearsalRow


STYLE = '''
body { margin: 2rem auto; padding: 0 1rem; max-width: 78rem; line-height: 1.55;
       font-family: system-ui, sans-serif; color: #202723; background: #faf9f4; }
h1 { line-height: 1.2; }
nav a { margin-right: .8rem; }
a { color: #205644; }
table { border-collapse: collapse; width: 100%; margin: 1rem 0; }
th, td { border-bottom: 1px solid #bbc4ba; padding: .55rem; text-align: left; }
thead { background: #e3ebe0; }
td { vertical-align: top; }
form { margin: .45rem 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: .4rem; }
.controls { margin-top: 1.4rem; }
[role=alert] { color: #862d24; }
@media print { body { margin: 0; max-width: none; background: white; color: black; }
               nav, .controls, .actions { display: none; }
               thead { display: table-header-group; } tr { break-inside: avoid; } }
'''


def html_document(title: str, body: str) -> str:
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(title)}</title><style>{STYLE}</style></head><body>{body}</body></html>')


def _beats(row: RehearsalRow) -> str:
    if row.start is None:
        return '—'
    if row.stop == row.start + 1:
        return str(row.start)
    return f'{row.start}–{row.stop - 1}'


def render_table(rows: tuple[RehearsalRow, ...], voices: Mapping[int, str],
                 actions: Callable[[RehearsalRow], str] | None = None) -> str:
    if not rows:
        return '<p>休止。当前没有唱句排拍。</p>'
    columns = '<th>声部</th><th>拍</th><th>唱句</th><th>发音</th><th>换气</th>'
    if actions is not None:
        columns += '<th class="actions">校样操作</th>'
    lines = []
    for row in rows:
        identity = {'voice': row.voice_id, 'start': row.start, 'stop': row.stop,
                    'occurrence': row.occurrence_id, 'origin': row.original_voice_id,
                    'recorded-order': row.recorded_order}
        attributes = ' '.join(f'data-{key}="{value if value is not None else ""}"'
                              for key, value in identity.items())
        lyrics = '休止' if row.occurrence_id is None else escape(row.lyrics)
        if row.occurrence_id is not None:
            lyrics += f' <small>#{row.occurrence_id}</small>'
        pronunciation = escape(row.pronunciation or '')
        breath = escape(row.breath or '')
        controls = '' if actions is None else f'<td class="actions">{actions(row)}</td>'
        lines.append(f'<tr {attributes}><td>{escape(voices[row.voice_id])}</td><td>{_beats(row)}</td>'
                     f'<td data-field="lyrics">{lyrics}</td>'
                     f'<td data-field="pronunciation">{pronunciation}</td>'
                     f'<td data-field="breath">{breath}</td>{controls}</tr>')
    return f'<table><thead><tr>{columns}</tr></thead><tbody>{"".join(lines)}</tbody></table>'


def render_printout(snapshot: PrintSnapshot, number: int) -> str:
    voices = {voice.id: voice.name for voice in snapshot.voices}
    scope = '合排' if snapshot.voice_id is None else voices[snapshot.voice_id]
    title = f'{snapshot.title} · {scope}排练谱'
    table = render_table(snapshot.rows, voices)
    return html_document(title, f'<nav><a href="/">工作谱</a></nav><h1>{escape(title)}</h1>'
                                f'<p>谱号 {number}</p>{table}')
