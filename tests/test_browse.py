import asyncio

from inboxbot.classify import load_rules
from inboxbot.db import connect
from inboxbot.handlers import browse
from inboxbot.repo import Repo


class FakeBot:
    async def delete_message(self, chat_id, message_id):
        pass


class FakeMessage:
    def __init__(self):
        self.chat = type('Chat', (), {'id': 1})()
        self.sent = []

    async def answer(self, text, reply_markup=None):
        self.sent.append(text)
        return type('Sent', (), {'message_id': 10})()


def test_open_view_commands_have_rules(tmp_path):
    repo = Repo(connect(tmp_path / 'browse.db'))
    repo.add_user(1, 'vanya', 'Ваня')
    repo.add_item(kind='note', title='Задача', note='Задача', added_by=1)
    rules = load_rules()
    user = repo.get_user(1)

    for handler in (browse.cmd_inbox, browse.cmd_all, browse.cmd_star, browse.cmd_archive):
        message = FakeMessage()
        asyncio.run(handler(message, FakeBot(), repo, rules, user))
        assert message.sent, handler.__name__
