from html import escape

from arrange.revisions import ExchangeRevision
from edition.printout import html_document, render_table
from proof.actions import ActionFeedback
from proof.forms import (field, post_form, proof_context, render_exchange_form,
                         render_length_exchange_form, render_mark_forms, render_undo_form,
                         select_field)
from rehearsal.reading import RehearsalScore
from score.pieces import Piece


def render_home(pieces: tuple[Piece, ...]) -> str:
    links = ''.join(f'<li><a href="/preview?piece={piece.id}">{escape(piece.title)}</a></li>'
                    for piece in pieces)
    create = post_form('create-piece', '/piece', {}, '新建乐章', field('title', '乐章标题'))
    pickup = post_form('pickup', '/pickup', {}, '领取排练谱', field('number', '谱号', input_type='number'))
    return html_document('排练工作谱', f'<h1>排练工作谱</h1>{create}<ul>{links}</ul>{pickup}')


def render_lookup_error(message: str) -> str:
    body = f'<h1>请求未办理</h1><p role="alert">{escape(message)}</p><a href="/">返回工作谱</a>'
    return html_document('请求未办理', body)


def render_proof_page(score: RehearsalScore, scope: int | None,
                      revisions: tuple[ExchangeRevision, ...],
                      feedback: ActionFeedback | None = None) -> str:
    piece_id = score.piece.id
    voices = {voice.id: voice.name for voice in score.voices}
    visible = voices if scope is None else {scope: voices[scope]}
    scope_name = '合排' if scope is None else visible[scope]
    fields = proof_context(piece_id, scope)
    links = [f'<a href="/preview?piece={piece_id}">合排</a>']
    links.extend(f'<a href="/preview?piece={piece_id}&amp;voice={voice.id}">{escape(voice.name)}</a>'
                 for voice in score.voices)
    nav = '<nav><a href="/">工作谱</a> ' + ' '.join(links) + '</nav>'
    notice = ''
    if feedback is not None:
        role = 'status' if feedback.ok else 'alert'
        notice = f'<p role="{role}">{escape(feedback.message)}</p>'
    rows = score.rows_for_voice(scope)
    table = render_table(rows, visible, lambda row: render_mark_forms(piece_id, row, scope))
    workflow = [post_form('add-voice', '/voice', fields, '新增声部', field('name', '声部名称'))]
    if visible:
        inputs = (select_field('voice_id', '声部', visible.items()) + field('lyrics', '唱词')
                  + field('beats', '拍长', input_type='number'))
        workflow.append(post_form('register', '/register', fields, '登记唱句', inputs))
    if scope is None:
        choices = [(row.occurrence_id, f'{voices[row.voice_id]} · 第 {row.start} 拍 · '
                                       f'{row.lyrics}（#{row.occurrence_id}）')
                   for row in rows if row.occurrence_id is not None]
        workflow.append(render_exchange_form(piece_id, choices))
        length_choices = [
            (f'{row.occurrence_id}:{row.voice_id}:{row.start}',
             f'#{row.occurrence_id} {voices[row.voice_id]} · 第 {row.start} 拍起 · '
             f'实际区间 [{row.start},{row.stop}) · {row.lyrics}')
            for row in rows
            if row.occurrence_id is not None and row.start is not None and row.stop is not None
        ]
        workflow.append(render_length_exchange_form(piece_id, length_choices))
    workflow.extend(render_undo_form(piece_id, revision.id, scope) for revision in revisions)
    workflow.append(post_form('issue', '/issue', fields, '签发排练谱'))
    title = f'{score.piece.title} · {scope_name}校样'
    controls = ''.join(workflow)
    return html_document(title, f'{nav}<h1>{escape(title)}</h1>{notice}{table}'
                                f'<section class="controls">{controls}</section>')
