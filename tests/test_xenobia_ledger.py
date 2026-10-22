"""
Tests for Jakey's side of the shared moderation ledger with Xenobia.

The behaviours that matter:

- only the guilds listed in XENOBIA_GUILD_IDS are routed through Xenobia;
  every other guild keeps Jakey's existing direct behaviour, untouched
- a timeout in a shared guild is applied by Jakey and written back to
  Xenobia
- a kick or a ban in a shared guild is filed for administrator approval and
  is NOT applied by Jakey
- when Xenobia cannot be reached, Jakey degrades to his own direct
  behaviour ("open") or refuses the action ("closed"), and never raises
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tools.tool_manager import ToolManager

XENOBIA_GUILD = "1412350608786325536"
OTHER_GUILD = "999999999999999999"


def _manager(client=None, discord_tools=None):
    """Build a ToolManager with the Discord and Xenobia pieces stubbed out."""
    manager = ToolManager()
    manager.discord_tools = discord_tools or Mock()
    manager._xenobia_client = client
    return manager


def _discord_tools(timeout_result=None, kick_result=None, ban_result=None):
    """Stub the Discord tool layer and record what it was asked to do."""
    tools = Mock()

    async def timeout_user(guild_id, user_id, duration_minutes, reason=""):
        tools.calls.append(("timeout", guild_id, user_id, duration_minutes, reason))
        return timeout_result if timeout_result is not None else {
            "user": "<@1>", "guild": "g", "reason": reason,
            "duration_minutes": duration_minutes,
        }

    async def kick_user(guild_id, user_id, reason=""):
        tools.calls.append(("kick", guild_id, user_id, reason))
        return kick_result if kick_result is not None else {
            "user": "<@1>", "guild": "g", "reason": reason,
        }

    async def ban_user(guild_id, user_id, reason="", delete_message_seconds=0):
        tools.calls.append(("ban", guild_id, user_id, reason))
        return ban_result if ban_result is not None else {
            "user": "<@1>", "guild": "g", "reason": reason,
        }

    tools.timeout_user = timeout_user
    tools.kick_user = kick_user
    tools.ban_user = ban_user
    tools.calls = []
    return tools


def _client(decision=None, context=None, enabled_guilds=(XENOBIA_GUILD,)):
    """Stub the Xenobia client."""
    client = Mock()
    client.enabled = True
    client.fail_mode = "open"
    client.handles_guild = lambda guild_id: str(guild_id) in set(enabled_guilds)

    async def submit_action(**kwargs):
        client.submitted.append(kwargs)
        return decision

    async def record_action(**kwargs):
        client.recorded.append(kwargs)
        return {"recorded": True}

    async def get_user_context(guild_id, user_id):
        client.contexts.append((guild_id, user_id))
        return context

    client.submitted = []
    client.recorded = []
    client.contexts = []
    client.submit_action = submit_action
    client.record_action = record_action
    client.get_user_context = get_user_context
    return client


class TestGuildScoping(unittest.TestCase):
    """Only the shared guild is routed through Xenobia."""

    def test_other_guild_is_never_routed(self):
        """A guild with no Xenobia keeps Jakey's direct behaviour."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=OTHER_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("Successfully timed out", result)
        self.assertEqual(client.submitted, [], "the other guild must not be sent to Xenobia")
        self.assertEqual(client.recorded, [], "the other guild must not be recorded either")
        self.assertEqual(len(tools.calls), 1, "the action still happens directly")

    def test_other_guild_ban_still_works_directly(self):
        """A ban in another guild is applied straight away, as before."""
        client = _client(decision={"status": "pending_approval", "case_id": 7})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_ban_user(
                guild_id=OTHER_GUILD, user_id="1", reason="raiding"
            )
        )

        self.assertIn("Successfully banned", result)
        self.assertEqual(client.submitted, [])
        self.assertEqual(len(tools.calls), 1)

    def test_shared_guild_is_routed(self):
        """The shared guild goes through Xenobia."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)

        asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertEqual(len(client.submitted), 1)
        self.assertEqual(client.submitted[0]["action"], "timeout")


class TestTimeoutFlow(unittest.TestCase):
    """A timeout is applied by Jakey and written back to Xenobia."""

    def test_timeout_is_applied_and_recorded(self):
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("Successfully timed out", result)
        self.assertEqual(len(tools.calls), 1)
        self.assertEqual(len(client.recorded), 1)
        self.assertEqual(client.recorded[0]["action"], "timeout")
        self.assertEqual(client.recorded[0]["duration_minutes"], 60)

    def test_timeout_gated_by_policy_is_not_applied(self):
        """If the policy says timeouts need approval, Jakey must not act."""
        client = _client(decision={"status": "pending_approval", "case_id": 42})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("approval", result.lower())
        self.assertIn("has not been applied", result.lower())
        self.assertIn("42", result)
        self.assertEqual(tools.calls, [], "a gated action must not be applied")
        self.assertEqual(client.recorded, [])


class TestApprovalFlow(unittest.TestCase):
    """Kicks and bans are filed for administrator approval."""

    def test_ban_is_filed_not_applied(self):
        client = _client(decision={"status": "pending_approval", "case_id": 99})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_ban_user(
                guild_id=XENOBIA_GUILD, user_id="1", reason="raiding"
            )
        )

        self.assertIn("approval", result.lower())
        self.assertIn("99", result)
        self.assertNotIn("Successfully banned", result)
        self.assertEqual(tools.calls, [], "a gated ban must not be applied")

    def test_kick_is_filed_not_applied(self):
        client = _client(decision={"status": "pending_approval", "case_id": 5})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_kick_user(
                guild_id=XENOBIA_GUILD, user_id="1", reason="spamming"
            )
        )

        self.assertIn("approval", result.lower())
        self.assertEqual(tools.calls, [])

    def test_ban_allowed_by_policy_is_applied_and_recorded(self):
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_ban_user(
                guild_id=XENOBIA_GUILD, user_id="1", reason="raiding"
            )
        )

        self.assertIn("Successfully banned", result)
        self.assertEqual(len(tools.calls), 1)
        self.assertEqual(len(client.recorded), 1)
        self.assertEqual(client.recorded[0]["action"], "ban")


class TestFailSoft(unittest.TestCase):
    """A Xenobia outage must never take Jakey's moderation away."""

    def test_unreachable_xenobia_falls_back_to_direct_behaviour(self):
        """Open mode: Jakey acts as he always did."""
        client = _client(decision=None)
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("Successfully timed out", result)
        self.assertEqual(len(tools.calls), 1)

    def test_unreachable_xenobia_in_closed_mode_refuses(self):
        """Closed mode: the action is refused rather than applied unchecked."""
        client = _client(decision=None)
        client.fail_mode = "closed"
        tools = _discord_tools()
        manager = _manager(client, tools)

        with patch("config.XENOBIA_FAIL_MODE", "closed"):
            result = asyncio.run(
                manager.discord_timeout_user(
                    guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
                )
            )

        self.assertIn("unavailable", result.lower())
        self.assertEqual(tools.calls, [], "closed mode must not apply the action")

    def test_unreachable_xenobia_never_raises(self):
        """The tool must always return a string, never blow up."""
        client = Mock()
        client.enabled = True
        client.handles_guild = lambda guild_id: True

        async def boom(**kwargs):
            raise RuntimeError("connection refused")

        client.submit_action = boom
        client.get_user_context = AsyncMock(return_value=None)
        tools = _discord_tools()
        manager = _manager(client, tools)

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIsInstance(result, str)
        self.assertIn("Successfully timed out", result)


class TestRejection(unittest.TestCase):
    """A refusal from Xenobia is a decision, not an outage."""

    def test_rejected_action_is_not_applied(self):
        """Xenobia said no, so Jakey does not act on his own."""
        from utils.xenobia_client import XenobiaRejected

        client = _client(decision=None)
        tools = _discord_tools()
        manager = _manager(client, tools)

        async def reject(**kwargs):
            client.submitted.append(kwargs)
            raise XenobiaRejected("ignored: <@1> is not in this server", 400)

        client.submit_action = reject

        result = asyncio.run(
            manager.discord_ban_user(
                guild_id=XENOBIA_GUILD, user_id="1", reason="raiding"
            )
        )

        self.assertIn("refused", result.lower())
        self.assertIn("not in this server", result)
        self.assertNotIn("Successfully banned", result)
        self.assertEqual(tools.calls, [], "a refused action must not be applied")

    def test_rejected_timeout_is_not_applied(self):
        from utils.xenobia_client import XenobiaRejected

        client = _client(decision=None)
        tools = _discord_tools()
        manager = _manager(client, tools)

        async def reject(**kwargs):
            raise XenobiaRejected("approval system says no", 400)

        client.submit_action = reject

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("refused", result.lower())
        self.assertEqual(tools.calls, [])


class TestWarningLadder(unittest.TestCase):
    """The first response to a problem is a warning, not a timeout."""

    def _context(self, warning_count=0):
        return {
            "warning_count": warning_count,
            "strike_count": 0,
            "points_24h": warning_count,
            "warnings": (
                [{"type": "minor", "reason": "spam"}] * warning_count
            ),
            "strikes": [],
            "recent_actions": [],
        }

    def test_first_offence_warns_instead_of_timing_out(self):
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)
        client.get_user_context = AsyncMock(return_value=self._context(0))
        client.add_warning = AsyncMock(return_value={"warning_id": 5})

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("WARNED", result)
        self.assertNotIn("Successfully timed out", result)
        self.assertEqual(tools.calls, [], "the first offence must not time anyone out")
        client.add_warning.assert_awaited_once()
        self.assertEqual(client.add_warning.await_args.kwargs["warning_type"], "minor")
        self.assertEqual(client.add_warning.await_args.kwargs["reason"], "spam")

    def test_second_offence_times_them_out(self):
        """Once they have a warning, the timeout goes through."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)
        client.get_user_context = AsyncMock(return_value=self._context(1))
        client.add_warning = AsyncMock(return_value={"warning_id": 5})

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="still spamming"
            )
        )

        self.assertIn("Successfully timed out", result)
        self.assertEqual(len(tools.calls), 1)
        client.add_warning.assert_not_awaited()

    def test_lifting_a_timeout_never_warns(self):
        """duration 0 is a release, not a moderation action."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)
        client.get_user_context = AsyncMock(return_value=self._context(0))
        client.add_warning = AsyncMock(return_value={"warning_id": 5})

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=0, reason=""
            )
        )

        self.assertIn("Successfully removed timeout", result)
        client.add_warning.assert_not_awaited()

    def test_other_guilds_keep_their_behaviour(self):
        """A guild with no Xenobia has no warning history, so no ladder."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)
        client.get_user_context = AsyncMock(return_value=self._context(0))
        client.add_warning = AsyncMock(return_value={"warning_id": 5})

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=OTHER_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("Successfully timed out", result)
        client.add_warning.assert_not_awaited()
        client.get_user_context.assert_not_awaited()

    def test_unreachable_xenobia_does_not_warn_into_the_void(self):
        """If the history is unavailable, the timeout still works."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)
        client.get_user_context = AsyncMock(return_value=None)
        client.add_warning = AsyncMock(return_value={"warning_id": 5})

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("Successfully timed out", result)
        client.add_warning.assert_not_awaited()

    def test_failed_warning_falls_back_to_the_timeout(self):
        """A warning that could not be recorded must not silently swallow it."""
        client = _client(decision={"status": "execute"})
        tools = _discord_tools()
        manager = _manager(client, tools)
        client.get_user_context = AsyncMock(return_value=self._context(0))
        client.add_warning = AsyncMock(return_value=None)

        result = asyncio.run(
            manager.discord_timeout_user(
                guild_id=XENOBIA_GUILD, user_id="1", duration_minutes=60, reason="spam"
            )
        )

        self.assertIn("Successfully timed out", result)
        self.assertEqual(len(tools.calls), 1)


class TestContextTool(unittest.TestCase):
    """The context tool gives the model the history before it decides."""

    def test_context_is_returned(self):
        client = _client(
            context={
                "warning_count": 2,
                "strike_count": 1,
                "points_24h": 3,
                "warnings": [{"type": "minor", "reason": "spam"}],
                "strikes": [{"type": "major", "reason": "harassment"}],
                "recent_actions": [],
            }
        )
        manager = _manager(client)

        result = asyncio.run(
            manager.discord_user_moderation_context(
                guild_id=XENOBIA_GUILD, user_id="1"
            )
        )

        self.assertIn("Warnings: 2", result)
        self.assertIn("Strikes: 1", result)
        self.assertIn("spam", result)
        self.assertEqual(client.contexts, [(XENOBIA_GUILD, "1")])

    def test_context_is_not_available_in_other_guilds(self):
        client = _client(context={})
        manager = _manager(client)

        result = asyncio.run(
            manager.discord_user_moderation_context(
                guild_id=OTHER_GUILD, user_id="1"
            )
        )

        self.assertIn("No moderation history", result)
        self.assertEqual(client.contexts, [])

    def test_clean_record_is_reported(self):
        client = _client(
            context={
                "warning_count": 0,
                "strike_count": 0,
                "points_24h": 0,
                "warnings": [],
                "strikes": [],
                "recent_actions": [],
            }
        )
        manager = _manager(client)

        result = asyncio.run(
            manager.discord_user_moderation_context(
                guild_id=XENOBIA_GUILD, user_id="1"
            )
        )

        self.assertIn("clean record", result)


class TestToolRegistration(unittest.TestCase):
    """The new tool has to be registered properly."""

    def test_tool_is_registered(self):
        manager = ToolManager()
        self.assertIn("discord_user_moderation_context", manager.tools)

    def test_tool_schema_is_advertised(self):
        manager = ToolManager()
        schemas = manager.get_available_tools()
        names = [t["function"]["name"] for t in schemas]
        self.assertIn("discord_user_moderation_context", names)

    def test_schema_requires_a_user_id(self):
        manager = ToolManager()
        schemas = manager.get_available_tools()
        entry = next(
            t for t in schemas
            if t["function"]["name"] == "discord_user_moderation_context"
        )
        self.assertEqual(entry["function"]["parameters"]["required"], ["user_id"])


class TestClientCleanup(unittest.TestCase):
    """The lazily built Xenobia client holds an aiohttp session."""

    def test_close_releases_the_client_and_clears_it(self):
        manager = ToolManager()
        client = Mock()
        client.close = AsyncMock()
        manager._xenobia_client = client

        asyncio.run(manager.close())

        client.close.assert_awaited_once()
        self.assertIsNone(manager._xenobia_client)

    def test_close_is_safe_when_no_client_was_ever_built(self):
        manager = ToolManager()
        self.assertFalse(hasattr(manager, "_xenobia_client"))

        asyncio.run(manager.close())

        self.assertNotIn("_xenobia_client", manager.__dict__)

    def test_close_swallows_an_error_and_still_clears_the_client(self):
        manager = ToolManager()
        client = Mock()
        client.close = AsyncMock(side_effect=RuntimeError("socket gone"))
        manager._xenobia_client = client

        asyncio.run(manager.close())

        self.assertIsNone(manager._xenobia_client)


if __name__ == "__main__":
    unittest.main()
