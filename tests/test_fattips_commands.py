"""
Tests for the FatTips-backed admin commands (%bal, %bals, %transactions,
%tipstats, %airdropstatus) and for the removal of the tip.cc command surface.
"""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

import bot.commands as commands_module
from config import ADMIN_USER_IDS


def _first_admin_id():
    """ADMIN_USER_IDS is a comma-separated string of Discord IDs."""
    for candidate in ADMIN_USER_IDS.split(","):
        candidate = candidate.strip()
        if candidate.isdigit() and 17 <= len(candidate) <= 19:
            return candidate
    raise RuntimeError("No valid admin ID configured")


def _build_command(name):
    """Register the command set on a mock bot and return the callback."""
    bot = Mock()
    registered = {}

    def command_decorator(*args, **kwargs):
        def wrapper(func):
            registered[kwargs.get("name") or func.__name__] = func
            return func

        if args and callable(args[0]):
            return wrapper(args[0])
        return wrapper

    bot.command = command_decorator
    commands_module.setup_commands(bot)
    return bot, registered[name]


def _make_ctx():
    """Build a mock Discord context."""
    ctx = Mock()
    ctx.author.id = _first_admin_id()
    ctx.channel = Mock()
    ctx.channel.send = AsyncMock()
    ctx.send = AsyncMock()
    return ctx


class TestFatTipsCommands(unittest.TestCase):
    """Verify the FatTips-backed commands work and tip.cc commands are gone"""

    def test_tipcc_commands_removed(self):
        """%tip, %airdrop and %confirm were tip.cc-only and must be gone"""
        bot = Mock()
        registered = {}

        def command_decorator(*args, **kwargs):
            def wrapper(func):
                registered[kwargs.get("name") or func.__name__] = func
                return func

            if args and callable(args[0]):
                return wrapper(args[0])
            return wrapper

        bot.command = command_decorator
        commands_module.setup_commands(bot)

        for removed in ("tip", "airdrop", "confirm"):
            self.assertNotIn(removed, registered, f"%{removed} should be removed")

    def test_fattips_commands_present(self):
        """The FatTips-backed read commands are still registered"""
        bot = Mock()
        registered = {}

        def command_decorator(*args, **kwargs):
            def wrapper(func):
                registered[kwargs.get("name") or func.__name__] = func
                return func

            if args and callable(args[0]):
                return wrapper(args[0])
            return wrapper

        bot.command = command_decorator
        commands_module.setup_commands(bot)

        for kept in ("bal", "bals", "transactions", "tipstats", "airdropstatus"):
            self.assertIn(kept, registered, f"%{kept} should be registered")

    def test_bal_shows_wallet_and_leaderboard(self):
        """%bal shows Jakey's wallet balance and the top tippers"""
        bot, callback = _build_command("bal")
        ctx = _make_ctx()

        manager = Mock()
        manager.get_formatted_balance = AsyncMock(return_value="**Solana (SOL)**: 0.5")
        manager.get_formatted_leaderboard = AsyncMock(
            return_value="**🏆 Top Tippers**\n🥇 <@1> — $10.00"
        )

        with patch("utils.fattips_manager.get_fattips_manager", return_value=manager):
            asyncio.run(callback(ctx))

        ctx.send.assert_awaited_once()
        message = ctx.send.await_args.args[0]
        self.assertIn("Solana (SOL)", message)
        self.assertIn("Top Tippers", message)

    def test_bals_delegates_to_bal(self):
        """%bals is an alias for %bal"""
        bot, callback = _build_command("bals")
        ctx = _make_ctx()

        manager = Mock()
        manager.get_formatted_balance = AsyncMock(return_value="balance")
        manager.get_formatted_leaderboard = AsyncMock(return_value="leaderboard")

        with patch("utils.fattips_manager.get_fattips_manager", return_value=manager):
            asyncio.run(callback(ctx))

        ctx.send.assert_awaited_once()

    def test_tipstats_reports_totals(self):
        """%tipstats reports sent/received totals from the FatTips API"""
        bot, callback = _build_command("tipstats")
        ctx = _make_ctx()

        manager = Mock()
        manager.get_user_stats = AsyncMock(
            return_value={
                "tipsSent": {"count": 3, "totalUsd": "12.50"},
                "tipsReceived": {"count": 1, "totalUsd": "4.00"},
                "airdropsCreated": {"count": 2, "totalDistributed": "1.25"},
                "airdropsWon": 0,
            }
        )

        with patch("utils.fattips_manager.get_fattips_manager", return_value=manager):
            asyncio.run(callback(ctx))

        message = ctx.send.await_args.args[0]
        self.assertIn("Tips Sent", message)
        self.assertIn("12.50", message)
        self.assertIn("Tips Received", message)

    def test_transactions_uses_fattips_history(self):
        """%transactions pulls the FatTips transaction history"""
        bot, callback = _build_command("transactions")
        ctx = _make_ctx()

        manager = Mock()
        manager.get_formatted_transactions = AsyncMock(return_value="📊 history")

        with patch("utils.fattips_manager.get_fattips_manager", return_value=manager):
            asyncio.run(callback(ctx, 5))

        message = ctx.send.await_args.args[0]
        self.assertEqual(message, "📊 history")
        manager.get_formatted_transactions.assert_awaited_once()
        self.assertEqual(manager.get_formatted_transactions.await_args.args[1], 5)

    def test_airdropstatus_lists_airdrops(self):
        """%airdropstatus lists recent FatTips airdrops"""
        bot, callback = _build_command("airdropstatus")
        ctx = _make_ctx()

        manager = Mock()
        manager.get_formatted_balance = AsyncMock(return_value="balance")
        manager.list_airdrops = AsyncMock(
            return_value={
                "airdrops": [
                    {
                        "status": "ACTIVE",
                        "potSize": 0.5,
                        "participantCount": 2,
                        "maxParticipants": 10,
                    }
                ]
            }
        )

        with patch("utils.fattips_manager.get_fattips_manager", return_value=manager):
            asyncio.run(callback(ctx))

        # %airdropstatus sends via send_long_message(ctx.channel, ...)
        message = ctx.channel.send.await_args.args[0]
        self.assertIn("ACTIVE", message)
        self.assertIn("0.5000", message)

    def test_non_admin_rejected(self):
        """Non-admins cannot read the financial commands"""
        bot, callback = _build_command("bal")
        ctx = _make_ctx()
        ctx.author.id = "999999999999999999"

        asyncio.run(callback(ctx))

        message = ctx.send.await_args.args[0]
        self.assertIn("Admin only", message)

    def test_disabled_integration_message(self):
        """A disabled FatTips integration reports clearly instead of crashing"""
        bot, callback = _build_command("bal")
        ctx = _make_ctx()

        with patch("config.FATTIPS_ENABLED", False):
            asyncio.run(callback(ctx))

        message = ctx.send.await_args.args[0]
        self.assertIn("disabled", message.lower())

    def test_queued_dispatcher_bal(self):
        """The queued-command dispatcher also serves the FatTips balance"""
        from unittest.mock import Mock

        from bot.client import JakeyBot

        deps = Mock()
        deps.ai_client = Mock()
        deps.database = Mock()
        deps.tool_manager = Mock()

        client = JakeyBot(deps)

        manager = Mock()
        manager.get_formatted_balance = AsyncMock(return_value="**Solana (SOL)**: 0.5")
        manager.get_formatted_leaderboard = AsyncMock(return_value="**🏆 Top Tippers**")

        channel = Mock()
        channel.id = 123
        client.get_channel = Mock(return_value=channel)
        client._safe_send_message = AsyncMock()

        command_data = {
            "channel_id": 123,
            "command_name": "bal",
            "args": [],
            "author_id": _first_admin_id(),
        }

        with patch("utils.fattips_manager.get_fattips_manager", return_value=manager):
            asyncio.run(client.process_queued_command(command_data))

        message = client._safe_send_message.await_args.args[1]
        self.assertIn("Solana (SOL)", message)
        self.assertIn("Top Tippers", message)


if __name__ == "__main__":
    unittest.main()
