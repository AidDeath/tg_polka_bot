import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from inboxbot.classify import strip_category_hashtags, load_rules
from inboxbot.db import connect
from inboxbot.items import create_text_item
from inboxbot.jobs import build_digest, tick
from inboxbot.repo import Repo
from inboxbot.config import Settings


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append((chat_id, text))


@pytest.fixture
def repo(tmp_path):
    r = Repo(connect(tmp_path / 'hashtags.db'))
    r.add_user(1, 'vanya', 'Ваня')
    return r


def test_category_hashtag_is_removed_from_note(repo):
    item, _ = create_text_item(repo, load_rules(), 1, 'Купить молоко #покупки')
    assert item['note'] == 'Купить молоко'
    assert item['title'] == 'Купить молоко'
    assert item['category'] == 'Покупки'
    assert item['category_src'] == 'hashtag'


def test_unknown_hashtag_stays_in_text(repo):
    item, _ = create_text_item(repo, load_rules(), 1, 'Мысль про #котиков')
    assert '#котиков' in item['note']


def test_link_with_category_hashtag_keeps_url_but_not_tag(repo):
    item, _ = create_text_item(repo, load_rules(), 1, 'Разбор https://example.com/a #it')
    assert '#it' not in item['note']
    assert 'https://example.com/a' in item['note']
    assert item['category'] == 'IT пометки'


def test_strip_keeps_other_hashtags():
    rules = load_rules()
    assert strip_category_hashtags(rules, '#it и #котики') == 'и #котики'


def test_empty_digest_is_not_sent(repo):
    bot = FakeBot()
    cfg = Settings(bot_token='x', timezone='Europe/Moscow', digest_hour=0)
    asyncio.run(tick(bot, repo, cfg))
    assert bot.sent == []

    text, kb, has_items = build_digest(repo, 1)
    assert has_items is False and text == '' and kb is None


def test_digest_with_items_is_sent(repo):
    repo.add_item(kind='note', title='Задача', note='Задача', added_by=1)
    bot = FakeBot()
    cfg = Settings(bot_token='x', timezone='Europe/Moscow', digest_hour=0)
    asyncio.run(tick(bot, repo, cfg))
    assert len(bot.sent) == 1 and 'Дайджест' in bot.sent[0][1]
