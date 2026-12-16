import asyncio
import time
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer
from aiogram.types import FSInputFile

from inboxbot import items, storage
from inboxbot.classify import load_rules
from inboxbot.config import Settings
from inboxbot.db import connect
from inboxbot.handlers import browse, capture
from inboxbot.repo import Repo
from inboxbot.web.server import create_app
from test_web import TOKEN, init_data


class FakeBot:
    def __init__(self, payload: bytes = b'PDFDATA') -> None:
        self.payload = payload
        self.sent = []
        self.groups = []

    async def get_file(self, file_id):
        return SimpleNamespace(file_size=len(self.payload), file_path=f'path/{file_id}')

    async def download_file(self, path, destination):
        destination.write(self.payload)

    async def send_document(self, chat_id, document):
        self.sent.append((chat_id, document))
        return SimpleNamespace(message_id=1)

    async def send_media_group(self, chat_id, media):
        self.groups.append((chat_id, media))
        return [SimpleNamespace(message_id=1)]


@pytest.fixture
def repo(tmp_path):
    r = Repo(connect(tmp_path / 'files.db'))
    r.add_user(1, 'vanya', 'Ваня')
    storage.set_root(tmp_path / 'files')
    return r


def test_keep_locally_saves_documents_books_and_archives():
    assert storage.keep_locally('application/pdf', 'book.pdf')
    assert storage.keep_locally('application/epub+zip', 'book.epub')
    assert storage.keep_locally('application/zip', 'photos.zip')
    assert storage.keep_locally('application/octet-stream', 'book.fb2')
    assert storage.keep_locally(None, 'notes.txt')
    assert not storage.keep_locally('image/jpeg', 'photo.jpg')
    assert not storage.keep_locally('video/mp4', 'clip.mp4')
    assert not storage.keep_locally('audio/mpeg', 'song.mp3')
    assert not storage.keep_locally('application/octet-stream', 'clip.mp4')
    assert not storage.keep_locally(None, 'archive.JPG')


def test_wants_local_copy_skips_media_and_big_documents():
    def doc(mime, name, size):
        return SimpleNamespace(mime_type=mime, file_name=name, file_size=size)

    assert capture.wants_local_copy(doc('application/pdf', 'book.pdf', 100))
    assert not capture.wants_local_copy(doc('image/jpeg', 'photo.jpg', 100))
    assert not capture.wants_local_copy(doc('application/zip', 'big.zip', storage.MAX_UPLOAD + 1))
    assert not capture.wants_local_copy(None)


def test_store_document_saves_locally(repo):
    iid = repo.add_item(kind='document', title='Книга', file_id='doc1', file_name='book.pdf', added_by=1)
    asyncio.run(capture.store_document(FakeBot(), repo, iid, 'doc1', 'book.pdf'))
    item = repo.get_item(iid)
    assert item['storage_path']
    assert storage.read(item['storage_path']) == b'PDFDATA'


def test_store_album_documents_saves_only_the_given_part(repo):
    iid = repo.add_item(kind='album', title='Альбом', added_by=1)
    repo.add_files(
        iid,
        [
            {'kind': 'photo', 'file_id': 'p1', 'file_name': None},
            {'kind': 'document', 'file_id': 'd1', 'file_name': 'book.epub'},
        ],
    )
    asyncio.run(capture.store_album_documents(FakeBot(), repo, iid, [(1, 'd1', 'book.epub')]))
    files = repo.list_files(iid)
    assert files[0]['storage_path'] is None
    assert storage.read(files[1]['storage_path']) == b'PDFDATA'


def test_send_file_uses_local_copy_when_present(repo):
    iid = repo.add_item(kind='document', title='Книга', file_id='doc1', file_name='book.pdf', added_by=1)
    rel = storage.save(b'PDFDATA', 'book.pdf')
    repo.update_item(iid, storage_path=rel)

    bot = FakeBot()
    asyncio.run(browse.send_file(bot, 1, repo.get_item(iid)))
    chat_id, document = bot.sent[0]
    assert chat_id == 1
    assert isinstance(document, FSInputFile)
    assert document.filename == 'book.pdf'


def test_send_album_uses_local_copy_for_stored_document(repo):
    rel = storage.save(b'EPUBDATA', 'book.epub')
    files = [
        {'kind': 'photo', 'file_id': 'p1', 'file_name': None},
        {'kind': 'document', 'file_id': 'd1', 'file_name': 'book.epub', 'storage_path': rel},
    ]
    bot = FakeBot()
    asyncio.run(browse.send_album(bot, 1, files))
    media = bot.groups[0][1]
    assert len(media) == 2
    assert isinstance(media[1].media, FSInputFile)
    assert media[1].media.filename == 'book.epub'


def test_card_has_file_button_for_local_document():
    from inboxbot.ui import card_kb

    item = {
        'id': 1,
        'kind': 'document',
        'title': 'Книга',
        'url': None,
        'file_id': None,
        'storage_path': 'aa/file.pdf',
        'starred': 0,
        'status': 'inbox',
        'remind_at': None,
        'content': '',
    }
    kb = card_kb(item, read=False)
    labels = [b.text for row in kb.inline_keyboard for b in row]
    assert '📎 Файл' in labels


def test_stored_document_is_served_directly_from_disk(repo):
    rel = storage.save(b'%PDF-1.4 test', 'book.pdf')
    iid = repo.add_item(
        kind='document',
        title='Книга',
        file_id='tg1',
        file_name='book.pdf',
        storage_path=rel,
        added_by=1,
    )

    async def scenario():
        async with TestClient(TestServer(create_app(repo, TOKEN))) as client:
            headers = {'Authorization': 'tma ' + init_data(1, int(time.time()))}
            resp = await client.get(f'/api/items/{iid}/file', headers=headers)
            assert resp.status == 200
            assert await resp.read() == b'%PDF-1.4 test'
            assert 'book.pdf' in resp.headers['Content-Disposition']

    asyncio.run(scenario())


class DocMessage:
    media_group_id = None
    photo = None
    animation = None
    video = None
    video_note = None
    voice = None
    audio = None
    caption = ''

    def __init__(self, document) -> None:
        self.document = document
        self.replies = []

    async def reply(self, text):
        self.replies.append(text)


def test_on_media_stores_document_locally(repo):
    doc = SimpleNamespace(file_id='doc1', file_name='book.pdf', mime_type='application/pdf', file_size=7)
    msg = DocMessage(doc)

    async def scenario():
        await capture.on_media(msg, FakeBot(), repo, load_rules(), Settings(bot_token='x'), {'tg_id': 1})
        while items.background:
            await asyncio.gather(*list(items.background), return_exceptions=True)

    asyncio.run(scenario())
    iid = repo.list_ids('all', '', 1)[0]
    item = repo.get_item(iid)
    assert item['kind'] == 'document' and item['storage_path']
    assert storage.read(item['storage_path']) == b'PDFDATA'


def test_signed_download_link_serves_file_without_auth_and_checks_signature(repo):
    rel = storage.save(b'%PDF-1.4 signed', 'book.pdf')
    iid = repo.add_item(
        kind='document',
        title='Книга',
        file_id='tg1',
        file_name='book.pdf',
        storage_path=rel,
        added_by=1,
    )

    async def scenario():
        async with TestClient(TestServer(create_app(repo, TOKEN))) as client:
            headers = {'Authorization': 'tma ' + init_data(1, int(time.time()))}
            link = await client.get(f'/api/items/{iid}/download-link?n=0', headers=headers)
            assert link.status == 200
            path = (await link.json())['path']
            assert path.startswith(f'/dl/{iid}/0?exp=')

            # Ссылку открывает клиент Telegram, без заголовка авторизации.
            got = await client.get(path)
            assert got.status == 200
            assert await got.read() == b'%PDF-1.4 signed'
            assert 'attachment' in got.headers['Content-Disposition']

            # Подпись привязана к записи и номеру файла, чужой/просроченный не пройдёт.
            assert (await client.get(path.replace(f'/dl/{iid}/0', f'/dl/{iid}/1'))).status == 403
            assert (await client.get(f'/dl/{iid}/0?exp=1&sig=bad')).status == 403
            assert (await client.get(f'/api/items/{iid}/download-link?n=0')).status == 401

    asyncio.run(scenario())
