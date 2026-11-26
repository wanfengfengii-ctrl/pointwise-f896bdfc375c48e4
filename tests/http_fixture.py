import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode

from proof.server import make_server


@dataclass(frozen=True)
class Form:
    path: str
    fields: dict[str, str]


@dataclass(frozen=True)
class Row:
    voice: int
    start: int | None
    stop: int | None
    occurrence: int | None
    origin: int | None
    recorded_order: int | None
    lyrics: str
    pronunciation: str
    breath: str


class Document(HTMLParser):
    def __init__(self, body: bytes):
        super().__init__()
        self.forms = {}
        self.rows = []
        self._form = None
        self._row = None
        self._cell = None
        self._small = False
        self.feed(body.decode('utf-8'))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form' and attrs.get('method') == 'post':
            self._form = Form(attrs['action'], {})
            self.forms[attrs['id']] = self._form
        elif tag in {'input', 'select'} and self._form is not None and 'name' in attrs:
            self._form.fields[attrs['name']] = attrs.get('value', '')
        elif tag == 'tr' and 'data-voice' in attrs:
            self._row = (attrs, {})
        elif tag == 'td' and self._row is not None:
            self._cell = attrs.get('data-field')
        elif tag == 'small':
            self._small = True

    def handle_data(self, data):
        if self._cell and not self._small:
            cells = self._row[1]
            cells[self._cell] = cells.get(self._cell, '') + data

    def handle_endtag(self, tag):
        if tag == 'form':
            self._form = None
        elif tag == 'small':
            self._small = False
        elif tag == 'td':
            self._cell = None
        elif tag == 'tr' and self._row is not None:
            attrs, cells = self._row
            numbers = [int(attrs[key]) if attrs[key] else None for key in (
                'data-voice', 'data-start', 'data-stop', 'data-occurrence', 'data-origin',
                'data-recorded-order',
            )]
            self.rows.append(Row(*numbers, cells.get('lyrics', '').removesuffix(' ')
                                 if numbers[3] is not None else cells.get('lyrics', ''),
                                 cells.get('pronunciation', ''), cells.get('breath', '')))
            self._row = None


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes
    headers: dict[str, str]

    def document(self) -> Document:
        return Document(self.body)

    def number(self, name: str) -> int:
        return int(self.headers[name.lower()])


@dataclass(frozen=True)
class Chorus:
    piece: int
    a: int
    b: int
    c: int
    lead_a: int
    lead_b: int
    x: int
    y: int


class WebCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'rehearsal.sqlite3'
        self.server = make_server(self.db)
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())

    def request(self, path, fields=None):
        with closing(HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)) as client:
            if fields is None:
                client.request('GET', path)
            else:
                client.request('POST', path, urlencode(fields).encode('ascii'),
                               {'Content-Type': 'application/x-www-form-urlencoded'})
            response = client.getresponse()
            headers = {name.lower(): value for name, value in response.getheaders()}
            return Reply(response.status, response.read(), headers)

    def submit(self, form: Form, **fields):
        self.assertLessEqual(fields.keys(), form.fields.keys())
        return self.request(form.path, form.fields | fields)

    def status(self, reply: Reply, expected: int):
        self.assertEqual(reply.status, expected, reply.body.decode('utf-8'))
        return reply

    def reject(self, reply: Reply, expected=422):
        self.status(reply, expected)
        self.assertIn(b'role="alert"', reply.body)
        return reply

    def create_piece(self, title='月过松桥'):
        home = self.status(self.request('/'), 200).document()
        response = self.submit(home.forms['create-piece'], title=title)
        return self.status(response, 201).number('X-Piece-Id')

    def add_voice(self, piece, name):
        form = self.proof(piece).forms['add-voice']
        return self.status(self.submit(form, name=name), 201).number('X-Voice-Id')

    def register(self, piece, voice, lyrics, beats):
        form = self.proof(piece).forms['register']
        reply = self.submit(form, voice_id=voice, lyrics=lyrics, beats=beats)
        return self.status(reply, 201).number('X-Occurrence-Id')

    def proof(self, piece, voice=None):
        query = {'piece': piece}
        if voice is not None:
            query['voice'] = voice
        return self.status(self.request('/preview?' + urlencode(query)), 200).document()

    def chorus(self):
        piece = self.create_piece()
        a = self.add_voice(piece, '甲声部')
        b = self.add_voice(piece, '乙声部')
        c = self.add_voice(piece, '丙声部')
        lead_a = self.register(piece, a, '风起', 1)
        lead_b = self.register(piece, b, '云开', 1)
        x = self.register(piece, a, '月过松桥', 2)
        y = self.register(piece, b, '月过松桥', 2)
        return Chorus(piece, a, b, c, lead_a, lead_b, x, y)

    def exchange(self, piece, left, right):
        form = self.proof(piece).forms['exchange']
        reply = self.status(self.submit(form, left=left, right=right), 200)
        return reply.number('X-Exchange-Id')

    def issue(self, piece, scope=None):
        return self.status(self.submit(self.proof(piece, scope).forms['issue']), 201)

    def pickup(self, number):
        home = self.status(self.request('/'), 200).document()
        return self.submit(home.forms['pickup'], number=number)

    def fetch(self, query, parameters=()):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(query, parameters).fetchall()
