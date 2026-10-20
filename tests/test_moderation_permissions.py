"""
Tests for Jakey's Discord moderation capabilities.

Covers the regressions that caused timeouts/kicks/bans to silently fail:
- guild_id missing from model tool calls
- non-numeric / string duration_minutes
- naive (timezone-unaware) datetimes
- durations beyond Discord's 28-day cap
- role hierarchy above Jakey
- missing MODERATE_MEMBERS / KICK_MEMBERS / BAN_MEMBERS permissions
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from tools.discord_tools import DiscordTools, MAX_TIMEOUT_DAYS


def make_role(name, position, permissions=0, managed=False):
    role = MagicMock(spec=discord.Role)
    role.name = name
    role.position = position
    role.permissions = discord.Permissions(permissions)
    role.managed = managed
    role.id = position * 1000
    return role


def make_member(member_id, top_role, guild=None):
    member = MagicMock(spec=discord.Member)
    member.id = member_id
    member.name = f"user{member_id}"
    member.display_name = f"user{member_id}"
    member.discriminator = "0"
    member.top_role = top_role
    member.guild = guild
    return member


def make_guild(guild_id=1412350608786325536, owner_id=999):
    guild = MagicMock(spec=discord.Guild)
    guild.id = guild_id
    guild.name = "Test Guild"
    guild.owner_id = owner_id
    return guild


class TestModerationPermissionChecks(unittest.TestCase):
    """_check_hierarchy and _check_permission behaviour."""

    def setUp(self):
        self.bot = MagicMock()
        self.bot.user = MagicMock()
        self.bot.user.id = 1138747248226861177
        self.tools = DiscordTools(self.bot)

    def test_hierarchy_blocks_higher_role(self):
        guild = make_guild()
        my_role = make_role("Obsidian", 31)
        higher = make_role("Admin", 36)
        me = make_member(self.bot.user.id, my_role, guild)
        target = make_member(12345, higher, guild)
        guild.get_member = MagicMock(side_effect=lambda uid: me if uid == me.id else target)

        err = self.tools._check_hierarchy(guild, target)
        self.assertIsNotNone(err)
        self.assertIn("hierarchy", err.lower())

    def test_hierarchy_allows_lower_role(self):
        guild = make_guild()
        my_role = make_role("Obsidian", 31)
        lower = make_role("Member", 20)
        me = make_member(self.bot.user.id, my_role, guild)
        target = make_member(12345, lower, guild)
        guild.get_member = MagicMock(side_effect=lambda uid: me if uid == me.id else target)

        self.assertIsNone(self.tools._check_hierarchy(guild, target))

    def test_hierarchy_blocks_self(self):
        guild = make_guild()
        my_role = make_role("Obsidian", 31)
        me = make_member(self.bot.user.id, my_role, guild)
        guild.get_member = MagicMock(return_value=me)

        err = self.tools._check_hierarchy(guild, me)
        self.assertIsNotNone(err)
        self.assertIn("herself", err.lower())

    def test_permission_check_reports_missing_permission(self):
        guild = make_guild()
        my_role = make_role("Obsidian", 31, permissions=0)
        me = make_member(self.bot.user.id, my_role, guild)
        guild.get_member = MagicMock(return_value=me)
        perms = MagicMock()
        perms.administrator = False
        perms.is_superset = MagicMock(return_value=False)
        me.guild_permissions = perms

        err = self.tools._check_permission(
            guild, discord.Permissions.moderate_members
        )
        self.assertIsNotNone(err)
        self.assertIn("moderate members", err.lower())

    def test_permission_check_allows_administrator(self):
        guild = make_guild()
        my_role = make_role("Obsidian", 31, permissions=0)
        me = make_member(self.bot.user.id, my_role, guild)
        guild.get_member = MagicMock(return_value=me)
        perms = MagicMock()
        perms.administrator = True
        me.guild_permissions = perms

        self.assertIsNone(
            self.tools._check_permission(guild, discord.Permissions.moderate_members)
        )

    def test_permission_check_accepts_real_permissions_instance(self):
        """A bare flag_value must not break is_superset (real discord.py behaviour)."""
        guild = make_guild()
        my_role = make_role("Obsidian", 31, permissions=0)
        me = make_member(self.bot.user.id, my_role, guild)
        guild.get_member = MagicMock(return_value=me)
        # Real discord.Permissions, not a mock — this is what the live bot uses.
        me.guild_permissions = discord.Permissions(
            discord.Permissions.moderate_members.flag
        )

        # Should NOT raise "cannot compare Permissions with flag_value".
        err = self.tools._check_permission(
            guild, discord.Permissions.moderate_members
        )
        self.assertIsNone(err)

    def test_permission_check_reports_missing_with_real_permissions(self):
        guild = make_guild()
        my_role = make_role("Obsidian", 31, permissions=0)
        me = make_member(self.bot.user.id, my_role, guild)
        guild.get_member = MagicMock(return_value=me)
        me.guild_permissions = discord.Permissions(0)

        err = self.tools._check_permission(
            guild, discord.Permissions.moderate_members
        )
        self.assertIsNotNone(err)
        self.assertIn("moderate members", err.lower())


class TestTimeoutUser(unittest.TestCase):
    """timeout_user must always produce a timezone-aware datetime."""

    def setUp(self):
        self.bot = MagicMock()
        self.bot.user = MagicMock()
        self.bot.user.id = 1138747248226861177
        self.tools = DiscordTools(self.bot)

        self.guild = make_guild()
        self.my_role = make_role("Obsidian", 31)
        self.me = make_member(self.bot.user.id, self.my_role, self.guild)
        self.target_role = make_role("Member", 20)
        self.target = make_member(228306594855649280, self.target_role, self.guild)

        self.guild.get_member = MagicMock(
            side_effect=lambda uid: self.me if uid == self.me.id else self.target
        )
        self.guild.fetch_member = AsyncMock(return_value=self.target)

        perms = MagicMock()
        perms.administrator = False
        perms.is_superset = MagicMock(return_value=True)
        self.me.guild_permissions = perms

        self.bot.get_guild = MagicMock(return_value=self.guild)
        self.target.timeout = AsyncMock()

    def _run(self, duration):
        return self.tools.timeout_user(
            "1412350608786325536", "228306594855649280", duration, "test"
        )

    def test_timeout_uses_aware_datetime(self):
        result = asyncio.run(self._run(1440))
        self.assertEqual(result["status"], "success")
        self.target.timeout.assert_awaited_once()
        until = self.target.timeout.await_args[0][0]
        self.assertIsNotNone(until.tzinfo)
        self.assertIsNotNone(until.utcoffset())

    def test_timeout_accepts_string_duration(self):
        result = asyncio.run(self._run("60"))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["duration_minutes"], 60)

    def test_timeout_accepts_float_string_duration(self):
        result = asyncio.run(self._run("60.5"))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["duration_minutes"], 60)

    def test_timeout_rejects_garbage_duration(self):
        result = asyncio.run(self._run("??"))
        self.assertIn("error", result)
        self.assertIn("Invalid duration_minutes", result["error"])

    def test_timeout_zero_removes_timeout(self):
        result = asyncio.run(self._run(0))
        self.assertEqual(result["status"], "success")
        until = self.target.timeout.await_args[0][0]
        self.assertIsNone(until)

    def test_timeout_clamps_beyond_28_days(self):
        result = asyncio.run(self._run(60 * 24 * 365))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["duration_minutes"], MAX_TIMEOUT_DAYS * 24 * 60)

    def test_timeout_blocked_by_hierarchy(self):
        higher = make_role("Admin", 36)
        target = make_member(228306594855649280, higher, self.guild)
        self.guild.get_member = MagicMock(
            side_effect=lambda uid: self.me if uid == self.me.id else target
        )
        result = asyncio.run(self._run(60))
        self.assertIn("error", result)
        self.assertIn("hierarchy", result["error"].lower())
        self.target.timeout.assert_not_awaited()

    def test_timeout_blocked_by_missing_permission(self):
        perms = MagicMock()
        perms.administrator = False
        perms.is_superset = MagicMock(return_value=False)
        self.me.guild_permissions = perms

        result = asyncio.run(self._run(60))
        self.assertIn("error", result)
        self.assertIn("moderate members", result["error"].lower())
        self.target.timeout.assert_not_awaited()

    def test_timeout_unknown_user(self):
        self.guild.get_member = MagicMock(return_value=None)
        self.guild.fetch_member = AsyncMock(
            side_effect=discord.NotFound(MagicMock(), "not found")
        )
        result = asyncio.run(self._run(60))
        self.assertIn("error", result)
        self.assertIn("not found", result["error"].lower())


class TestGuildResolution(unittest.TestCase):
    """ToolManager._resolve_guild_id must never leave guild_id unresolved."""

    def setUp(self):
        from tools.tool_manager import tool_manager

        self.tm = tool_manager

    def test_explicit_guild_id_is_preserved(self):
        self.assertEqual(self.tm._resolve_guild_id("123"), "123")

    def test_placeholder_guild_id_falls_back_to_primary(self):
        from config import PRIMARY_GUILD_ID

        self.assertEqual(self.tm._resolve_guild_id("current"), str(PRIMARY_GUILD_ID))
        self.assertEqual(self.tm._resolve_guild_id(None), str(PRIMARY_GUILD_ID))
        self.assertEqual(self.tm._resolve_guild_id(""), str(PRIMARY_GUILD_ID))

    def test_falls_back_to_only_guild(self):
        from tools.tool_manager import ToolManager

        tm = ToolManager()
        bot = MagicMock()
        guild = MagicMock()
        guild.id = 999
        bot.guilds = [guild]
        tm.discord_tools = MagicMock()
        tm.discord_tools.bot = bot

        with patch("config.PRIMARY_GUILD_ID", ""):
            self.assertEqual(tm._resolve_guild_id(None), "999")


class TestModerationToolSignatures(unittest.TestCase):
    """Moderation tools must accept a missing guild_id without TypeError."""

    def test_moderation_tools_accept_missing_guild_id(self):
        import inspect

        from tools.tool_manager import tool_manager

        for name in (
            "discord_kick_user",
            "discord_ban_user",
            "discord_unban_user",
            "discord_timeout_user",
            "discord_remove_timeout",
        ):
            with self.subTest(tool=name):
                sig = inspect.signature(getattr(tool_manager, name))
                param = sig.parameters["guild_id"]
                self.assertIsNot(
                    param.default,
                    inspect.Parameter.empty,
                    f"{name} must have a default for guild_id",
                )
                self.assertIsNone(
                    param.default,
                    f"{name} guild_id default must be None so it can be resolved",
                )
                # user_id must still be accepted without a positional argument.
                self.assertIsNot(
                    sig.parameters["user_id"].default,
                    inspect.Parameter.empty,
                    f"{name} must accept user_id without a positional argument",
                )

    def test_guild_id_optional_in_tool_schemas(self):
        from tools.tool_manager import tool_manager

        schemas = tool_manager.get_available_tools()
        by_name = {
            s["function"]["name"]: s["function"] for s in schemas
        }
        for name in (
            "discord_kick_user",
            "discord_ban_user",
            "discord_unban_user",
            "discord_timeout_user",
            "discord_remove_timeout",
        ):
            with self.subTest(tool=name):
                required = by_name[name]["parameters"].get("required", [])
                self.assertNotIn("guild_id", required)


if __name__ == "__main__":
    unittest.main()
