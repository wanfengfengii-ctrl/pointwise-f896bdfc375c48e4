import argparse
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from arrange.placement import install_placement_schema
from arrange.recording import register_next_phrase
from arrange.revisions import install_revision_schema
from edition.issue import issue_score
from edition.pickup import ScoreNotFound, install_pickup_schema, pickup_score
from edition.readiness import IssueRejected
from edition.snapshot import install_snapshot_schema
from proof.actions import (ActionFeedback, submit_exchange, submit_length_exchange,
                           submit_mark, submit_undo)
from proof.pages import render_home, render_lookup_error
from proof.preview import ProofLookupError, preview_score
from proof.targets import InvalidFormTarget, form_number
from rehearsal.marks import install_mark_schema
from score.initialize import DEFAULT_SAMPLE, initialize_samples, install_sample_schema
from score.notation import parse_beat_length
from score.phrases import install_occurrence_schema
from score.pieces import create_piece, get_piece, install_piece_schema, list_pieces
from score.voices import add_voice, get_voice, install_voice_schema


class BadRequest(ValueError):
    pass


@dataclass(frozen=True)
class Response:
    status: int
    body: str
    headers: dict[str, str] = field(default_factory=dict)


@contextmanager
def _transaction(database: Path, *, write: bool):
    db = sqlite3.connect(database, isolation_level=None)
    try:
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_database(database: str | Path, *, samples: bool = False,
                        sample_path: Path = DEFAULT_SAMPLE) -> int | None:
    with _transaction(Path(database), write=True) as db:
        for install in (install_piece_schema, install_voice_schema, install_occurrence_schema,
                        install_sample_schema, install_placement_schema, install_revision_schema,
                        install_mark_schema, install_snapshot_schema, install_pickup_schema):
            install(db)
        if samples:
            return initialize_samples(db, sample_path)
    return None


def _fields(encoded: str) -> dict[str, str]:
    try:
        parsed = parse_qs(encoded, keep_blank_values=True, max_num_fields=32, errors='strict')
    except (UnicodeError, ValueError) as error:
        raise BadRequest('无法读取表单。') from error
    if any(len(values) != 1 for values in parsed.values()):
        raise BadRequest('表单字段不能重复。')
    return {key: values[0] for key, values in parsed.items()}


def _scope(fields: dict[str, str], name: str) -> int | None:
    if name in fields:
        return form_number(fields, name)
    return None


def _proof_result(db, piece_id: int, scope: int | None, feedback: ActionFeedback,
                  header: str | None = None, *, status: int = 200) -> Response:
    headers = {}
    if header is not None and feedback.identifier is not None:
        headers[header] = str(feedback.identifier)
    body = preview_score(db, piece_id, scope, feedback, feedback.arrangement)
    return Response(status if feedback.ok else feedback.error_status, body, headers)


def _post_proof(db, path: str, piece_id: int, scope: int | None, fields: dict[str, str]) -> Response:
    if path == '/exchange':
        return _proof_result(db, piece_id, scope, submit_exchange(db, piece_id, fields), 'X-Exchange-Id')
    if path == '/length-exchange':
        # Unequal length exchange always answers with the combined proof.
        return _proof_result(db, piece_id, None,
                             submit_length_exchange(db, piece_id, fields), 'X-Exchange-Id')
    if path == '/undo':
        return _proof_result(db, piece_id, scope, submit_undo(db, piece_id, fields), 'X-Exchange-Id')
    if path == '/mark':
        return _proof_result(db, piece_id, scope, submit_mark(db, fields), 'X-Mark-Id')
    try:
        if path == '/voice':
            voice = add_voice(db, piece_id, fields.get('name', ''))
            result = ActionFeedback(True, '声部已登记。', voice.id)
            return _proof_result(db, piece_id, scope, result, 'X-Voice-Id', status=201)
        voice_id = form_number(fields, 'voice_id')
        beats = parse_beat_length(fields.get('beats', ''))
        occurrence = register_next_phrase(db, piece_id, voice_id, fields.get('lyrics', ''), beats)
    except (LookupError, ValueError) as error:
        return _proof_result(db, piece_id, scope, ActionFeedback(False, str(error)))
    result = ActionFeedback(True, f'唱句 #{occurrence.id} 已登记。', occurrence.id)
    return _proof_result(db, piece_id, scope, result, 'X-Occurrence-Id', status=201)


def _post(db, path: str, fields: dict[str, str]) -> Response:
    if path == '/piece':
        try:
            piece = create_piece(db, fields.get('title', ''))
        except ValueError as error:
            return Response(422, render_lookup_error(str(error)))
        return Response(201, preview_score(db, piece.id), {'X-Piece-Id': str(piece.id)})
    if path == '/pickup':
        number = form_number(fields, 'number')
        stored = pickup_score(db, number)
        return Response(200, stored.html, {'X-Score-Number': str(number)})
    if path not in {'/issue', '/voice', '/register', '/exchange', '/length-exchange',
                    '/undo', '/mark'}:
        return Response(404, render_lookup_error('找不到这个操作。'))
    piece_id = form_number(fields, 'piece')
    scope = _scope(fields, 'scope')
    if path == '/issue':
        try:
            issued = issue_score(db, piece_id, scope)
        except IssueRejected as error:
            return Response(422, render_lookup_error(str(error)))
        return Response(201, issued.html, {'X-Score-Number': str(issued.number)})
    get_piece(db, piece_id)
    if scope is not None:
        get_voice(db, piece_id, scope)
    return _post_proof(db, path, piece_id, scope, fields)


def _get(db, path: str, query: dict[str, str]) -> Response:
    if path == '/':
        return Response(200, render_home(list_pieces(db)))
    if path == '/preview':
        piece = form_number(query, 'piece')
        return Response(200, preview_score(db, piece, _scope(query, 'voice')))
    return Response(404, render_lookup_error('找不到这个页面。'))


class RehearsalRequestHandler(BaseHTTPRequestHandler):
    def _body_fields(self) -> dict[str, str]:
        if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
            raise BadRequest('请以网页表单格式提交。')
        try:
            size = int(self.headers.get('Content-Length', ''))
        except ValueError as error:
            raise BadRequest('请求缺少有效长度。') from error
        if not 0 <= size <= 65536:
            raise BadRequest('表单长度超出范围。')
        body = self.rfile.read(size)
        if len(body) != size:
            raise BadRequest('表单传输不完整。')
        try:
            return _fields(body.decode('utf-8'))
        except UnicodeError as error:
            raise BadRequest('表单须使用 UTF-8。') from error

    def _dispatch(self, *, write: bool) -> None:
        try:
            try:
                url = urlsplit(self.path)
            except ValueError as error:
                raise BadRequest('请求地址无效。') from error
            fields = self._body_fields() if write else _fields(url.query)
            with _transaction(self.server.database, write=write) as db:
                response = _post(db, url.path, fields) if write else _get(db, url.path, fields)
        except (BadRequest, InvalidFormTarget) as error:
            response = Response(400, render_lookup_error(str(error)))
        except (ProofLookupError, ScoreNotFound, LookupError) as error:
            response = Response(404, render_lookup_error(str(error)))
        except sqlite3.Error as error:
            self.log_error('SQLite %s', error.sqlite_errorname)
            response = Response(500, render_lookup_error('工作库未能完成本次请求。'))
        payload = response.body.encode('utf-8')
        self.send_response(response.status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        for key, value in response.headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        self._dispatch(write=False)

    def do_POST(self) -> None:
        self._dispatch(write=True)


class _RehearsalServer(ThreadingHTTPServer):
    def __init__(self, database: Path, port: int):
        self.database = database
        super().__init__(('127.0.0.1', port), RehearsalRequestHandler)


def make_server(database: str | Path, port: int = 0) -> ThreadingHTTPServer:
    path = Path(database).resolve()
    initialize_database(path)
    return _RehearsalServer(path, port)


def main() -> None:
    parser = argparse.ArgumentParser(description='松桥社区合唱团排练工作谱')
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='创建工作库并装入样例')
    init.add_argument('--db', type=Path, default=Path('rehearsal.sqlite3'))
    serve = commands.add_parser('serve', help='启动本机校样服务')
    serve.add_argument('--db', type=Path, default=Path('rehearsal.sqlite3'))
    serve.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if args.command == 'init':
        piece = initialize_database(args.db, samples=True)
        print(f'样例乐章 {piece} 可打开校样。')
        return
    with make_server(args.db, args.port) as server:
        print(f'打开 http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
