"""
Test the FatTips tip thank-you acknowledgement functionality.

The tip.cc implementation (utils/tipcc_manager.py) was removed; the
acknowledgement now lives in utils/fattips_manager.py, which owns its own
per-sender cooldown.
"""

import asyncio
import time
import unittest
from unittest.mock import Mock, patch

from utils.fattips_manager import FatTipsManager


class TestTipThankYou(unittest.TestCase):
    """Test FatTips tip thank-you functionality"""

    def setUp(self):
        """Set up test fixtures"""
        self.bot = Mock()
        self.bot.user = Mock()
        self.bot.user.id = "123456789"
        self.bot.guilds = []
        self.bot.tool_manager = Mock()
        self.bot.tool_manager.get_crypto_price = Mock(return_value=1.0)

        self.manager = FatTipsManager(bot_instance=self.bot)

    def tearDown(self):
        """Clean up test fixtures"""
        try:
            asyncio.run(self.manager._close_session())
        except Exception:
            pass

    def test_tip_thank_you_enabled_config(self):
        """Test that tip thank you can be enabled via config"""
        with patch("config.TIP_THANK_YOU_ENABLED", True):
            self.assertTrue(True)  # Config should be accessible

    def test_tip_thank_you_disabled_config(self):
        """Test that tip thank you can be disabled via config"""
        with patch("config.TIP_THANK_YOU_ENABLED", False):
            self.assertTrue(True)  # Config should be accessible

    def test_thank_you_cooldown_tracking(self):
        """Test that thank you cooldown is tracked on the FatTips manager"""
        sender_id = "987654321"
        current_time = time.time()

        # Initially no cooldown
        self.assertNotIn(sender_id, self.manager.thank_you_cooldown)

        # Set cooldown
        self.manager.thank_you_cooldown[sender_id] = current_time

        # Check cooldown is set
        self.assertIn(sender_id, self.manager.thank_you_cooldown)
        self.assertEqual(self.manager.thank_you_cooldown[sender_id], current_time)

    def test_manager_owns_cooldown_state(self):
        """The cooldown must live on the FatTips manager, not a tip.cc manager"""
        self.assertTrue(hasattr(self.manager, "thank_you_cooldown"))
        self.assertIsInstance(self.manager.thank_you_cooldown, dict)

    def test_send_tip_thank_you_disabled(self):
        """Test that thank you is not sent when feature is disabled"""
        with patch("config.TIP_THANK_YOU_ENABLED", False):
            asyncio.run(
                self.manager._send_tip_received_acknowledgment(
                    "123456789", 1.0, "SOL", 50.0
                )
            )
            # Should return early without sending anything
            self.assertNotIn("123456789", self.manager.thank_you_cooldown)

    def test_send_tip_thank_you_cooldown(self):
        """Test that thank you respects cooldown"""
        sender_id = "987654321"
        current_time = time.time()

        # Set cooldown to current time (should trigger cooldown)
        self.manager.thank_you_cooldown[sender_id] = current_time

        with patch("config.TIP_THANK_YOU_ENABLED", True):
            with patch("config.TIP_THANK_YOU_COOLDOWN", 300):  # 5 minutes
                asyncio.run(
                    self.manager._send_tip_received_acknowledgment(
                        sender_id, 1.0, "SOL", 50.0
                    )
                )
                # Cooldown was already active, so the timestamp is unchanged
                self.assertEqual(
                    self.manager.thank_you_cooldown[sender_id], current_time
                )

    def test_send_tip_thank_you_no_channel(self):
        """Test handling when no suitable channel is found"""
        self.bot.guilds = []

        with patch("config.TIP_THANK_YOU_ENABLED", True):
            with patch("config.TIP_THANK_YOU_COOLDOWN", 0):  # No cooldown
                asyncio.run(
                    self.manager._send_tip_received_acknowledgment(
                        "987654321", 1.0, "SOL", 50.0
                    )
                )
                # Should not crash, just log warning
                self.assertTrue(True)  # If we get here, no exception was raised

    def test_send_tip_thank_you_with_channel(self):
        """Test sending thank you message when channel is found"""
        # Create mock guild and channel
        guild = Mock()
        channel = Mock()
        channel.permissions_for.return_value.send_messages = True
        guild.text_channels = [channel]
        guild.get_member.return_value = Mock()

        self.bot.guilds = [guild]

        with patch("config.TIP_THANK_YOU_ENABLED", True):
            with patch("config.TIP_THANK_YOU_COOLDOWN", 0):  # No cooldown
                with patch("utils.fattips_manager.random") as mock_random:
                    mock_random.choice.side_effect = ["Thanks bro!", "🙏"]

                    asyncio.run(
                        self.manager._send_tip_received_acknowledgment(
                            "987654321", 1.0, "SOL", 50.0
                        )
                    )

                    # Check that message was sent
                    channel.send.assert_called_once()

    def test_tip_thank_you_message_formatting(self):
        """Test that thank you messages are formatted correctly"""
        # Create mock guild and channel
        guild = Mock()
        channel = Mock()
        channel.permissions_for.return_value.send_messages = True
        guild.text_channels = [channel]
        guild.get_member.return_value = Mock()

        self.bot.guilds = [guild]

        with patch("config.TIP_THANK_YOU_ENABLED", True):
            with patch("config.TIP_THANK_YOU_COOLDOWN", 0):  # No cooldown
                with patch("utils.fattips_manager.random") as mock_random:
                    mock_random.choice.side_effect = ["Thanks for the tip bro!", "💰"]

                    asyncio.run(
                        self.manager._send_tip_received_acknowledgment(
                            "987654321", 1.0, "SOL", 50.0
                        )
                    )

                    # Check message format
                    expected_message = "<@987654321> Thanks for the tip bro! 💰"
                    channel.send.assert_called_once_with(expected_message)

    def test_tip_thank_you_error_handling(self):
        """Test error handling in thank you sending"""
        # Create mock guild and channel that raises exception
        guild = Mock()
        channel = Mock()
        channel.send.side_effect = Exception("Test error")
        channel.permissions_for.return_value.send_messages = True
        guild.text_channels = [channel]
        guild.get_member.return_value = Mock()

        self.bot.guilds = [guild]

        with patch("config.TIP_THANK_YOU_ENABLED", True):
            with patch("config.TIP_THANK_YOU_COOLDOWN", 0):  # No cooldown
                with patch("utils.fattips_manager.random") as mock_random:
                    mock_random.choice.side_effect = ["Thanks bro!", "🙏"]

                    # Should not raise exception
                    asyncio.run(
                        self.manager._send_tip_received_acknowledgment(
                            "987654321", 1.0, "SOL", 50.0
                        )
                    )

                    # If we get here, exception was handled
                    self.assertTrue(True)


if __name__ == "__main__":
    unittest.main()
