"""Tests for resolving a user the AI has been asked to moderate.

The tag was being rewritten to a plain @name before the AI ever saw it, so
the snowflake was gone and the AI had to scrape the member list to find it.
That list is truncated, so it ended up saying it could not find a user who
was standing right there in the message.
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

from bot.client import JakeyBot
from tools.discord_tools import DiscordTools


class FakeMember:
    def __init__(self, member_id, name, nick=None):
        self.id = member_id
        self.name = name
        self.nick = nick
        self.discriminator = "0"
        self.bot = False
        self.joined_at = None

    @property
    def display_name(self):
        return self.nick or self.name


class FakeGuild:
    def __init__(self, guild_id, name, members):
        self.id = guild_id
        self.name = name
        self.members = members


class FakeBot:
    def __init__(self, guilds):
        self._guilds = {g.id: g for g in guilds}
        self.user = FakeMember(999, "Jakey")

    def get_guild(self, guild_id):
        return self._guilds.get(guild_id)


class FakeMessage:
    def __init__(self, mentions=None):
        self.mentions = mentions or []


class ContextBuilder:
    """The method under test, with a settable user.

    discord.py exposes Client.user as a read-only property, so the real
    class cannot be given a fake user directly.
    """

    user = None
    _build_tagged_users_context = JakeyBot._build_tagged_users_context


class TestTaggedUsersContext(unittest.TestCase):
    """A tagged user's ID has to reach the AI."""

    def _client(self):
        client = ContextBuilder()
        client.user = FakeMember(999, "Jakey")
        return client

    def test_tagged_user_id_is_listed(self):
        client = self._client()
        message = FakeMessage([FakeMember(1025627048535924736, "nextimewtf", "A Wrinkle")])

        result = client._build_tagged_users_context(message)

        self.assertIn("1025627048535924736", result)
        self.assertIn("nextimewtf", result)
        self.assertIn("Users Tagged In This Message", result)

    def test_jakes_own_tag_is_skipped(self):
        """Tagging Jakey should not put Jakey in the list of targets."""
        client = self._client()
        message = FakeMessage([FakeMember(999, "Jakey"), FakeMember(1, "someone")])

        result = client._build_tagged_users_context(message)

        self.assertIn("someone", result)
        self.assertNotIn("ID: 999", result)

    def test_no_mentions_gives_nothing(self):
        client = self._client()
        self.assertEqual(client._build_tagged_users_context(FakeMessage([])), "")

    def test_message_without_a_mentions_attribute(self):
        client = self._client()
        self.assertEqual(client._build_tagged_users_context(object()), "")


class TestMemberSearch(unittest.TestCase):
    """Finding a user ID by name has to reach past the first page."""

    def _tools(self, members):
        guild = FakeGuild(1234, "Test Guild", members)
        return DiscordTools(FakeBot([guild]))

    def test_exact_match_is_found(self):
        members = [FakeMember(i, f"user{i}") for i in range(500)]
        members[420] = FakeMember(999, "nextimewtf", "A Wrinkle in Time")
        tools = self._tools(members)

        result = asyncio.run(
            tools.search_guild_members(1234, "nextimewtf", 50)
        )

        self.assertEqual(result["count"], 1)
        self.assertEqual(result["members"][0]["id"], "999")

    def test_match_beyond_the_first_page_is_found(self):
        """The old behaviour only ever looked at the first N."""
        members = [FakeMember(i, f"user{i}") for i in range(500)]
        members[480] = FakeMember(999, "latecomer")
        tools = self._tools(members)

        result = asyncio.run(tools.search_guild_members(1234, "latecomer", 50))

        self.assertEqual(result["count"], 1)
        self.assertEqual(result["members"][0]["id"], "999")

    def test_nickname_and_display_name_match(self):
        tools = self._tools([FakeMember(999, "someuser", "A Wrinkle in Time")])

        by_nick = asyncio.run(tools.search_guild_members(1234, "wrinkle", 50))
        self.assertEqual(by_nick["count"], 1)

    def test_partial_match_ranks_after_exact(self):
        tools = self._tools(
            [
                FakeMember(1, "nextimewtf"),
                FakeMember(2, "nextime"),
            ]
        )

        result = asyncio.run(tools.search_guild_members(1234, "nextime", 50))

        self.assertEqual(result["count"], 2)
        self.assertEqual(result["members"][0]["id"], "2", "exact match comes first")
        self.assertEqual(result["members"][1]["id"], "1", "partial match comes after")

    def test_no_match_reports_the_cache_size(self):
        """The AI needs to know the roster it searched was incomplete."""
        tools = self._tools([FakeMember(1, "a"), FakeMember(2, "b")])

        result = asyncio.run(tools.search_guild_members(1234, "nobody", 50))

        self.assertEqual(result["count"], 0)
        self.assertEqual(result["cache_size"], 2)

    def test_unknown_guild_is_an_error_not_a_crash(self):
        tools = self._tools([])

        result = asyncio.run(tools.search_guild_members(9999, "anyone", 50))

        self.assertIn("error", result)

    def test_empty_query_is_an_error(self):
        tools = self._tools([FakeMember(1, "a")])

        result = asyncio.run(tools.search_guild_members(1234, "  ", 50))

        self.assertIn("error", result)


class TestToolManagerSearch(unittest.TestCase):
    """The tool has to answer clearly when nobody matches."""

    def _manager(self):
        from tools.tool_manager import ToolManager

        manager = ToolManager.__new__(ToolManager)
        manager.discord_tools = None
        manager._rate_limits = {}
        manager._rate_limit_timestamps = {}
        manager._check_rate_limit = lambda name: True
        return manager

    def test_no_match_points_at_the_tagged_id(self):
        manager = self._manager()
        manager.discord_tools = Mock()
        manager.discord_tools.search_guild_members = AsyncMock(
            return_value={
                "members": [],
                "count": 0,
                "cache_size": 250,
                "guild": {"id": "1234", "name": "Test"},
            }
        )

        result = asyncio.run(
            manager.discord_list_guild_members(guild_id="1234", query="nobody")
        )

        self.assertIn("No member", result)
        self.assertIn("250", result)
        self.assertIn("tagged", result)

    def test_a_match_is_rendered(self):
        manager = self._manager()
        manager.discord_tools = Mock()
        manager.discord_tools.search_guild_members = AsyncMock(
            return_value={
                "members": [
                    {
                        "id": "999",
                        "username": "nextimewtf",
                        "discriminator": "0",
                        "display_name": "A Wrinkle in Time",
                    }
                ],
                "count": 1,
                "cache_size": 250,
                "guild": {"id": "1234", "name": "Test"},
            }
        )

        result = asyncio.run(
            manager.discord_list_guild_members(guild_id="1234", query="nextimewtf")
        )

        self.assertIn("999", result)
        self.assertIn("nextimewtf", result)


if __name__ == "__main__":
    unittest.main()
