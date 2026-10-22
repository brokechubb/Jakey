"""
Discord Tools for Jakey
Provides native Discord functionality as tools that can be used by the AI
"""

import discord
import asyncio
import time
import logging
from typing import Dict, List, Any, Optional, Union
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

MOD_LOG_CHANNEL_ID = 1425626341658726511

# Discord's API hard limit for native timeouts is 28 days.
MAX_TIMEOUT_DAYS = 28


class DiscordTools:
    """Native Discord tools implementation for Jakey"""

    def __init__(self, bot_client: discord.Client):
        """
        Initialize Discord tools with the existing bot client
        Args:
            bot_client: The discord.py-self bot instance from Jakey
        """
        self.bot = bot_client
        self._last_dm_time = 0
        self._dm_cooldown = 30  # 30 seconds between DMs
        self._channel_last_send = {}  # channel_id -> last send timestamp for slow mode

    async def _send_mod_notification(self, action: str, user: str, guild_name: str, reason: str = "", duration: str = ""):
        try:
            channel = self.bot.get_channel(MOD_LOG_CHANNEL_ID)
            if not channel:
                channel = await self.bot.fetch_channel(MOD_LOG_CHANNEL_ID)
            msg = f"**Moderation Action: {action.upper()}**\n"
            msg += f"**User:** {user}\n"
            msg += f"**Guild:** {guild_name}\n"
            if duration:
                msg += f"**Duration:** {duration}\n"
            msg += f"**Reason:** {reason or 'None provided'}\n"
            msg += f"*Action by {self.bot.user}*"
            await channel.send(msg)
        except Exception as e:
            logger.error(f"Failed to send mod notification: {e}")

    def get_user_info(self) -> Dict[str, Any]:
        """Get information about the currently logged-in Discord user"""
        try:
            if not self.bot.user:
                return {"error": "Bot not logged in"}

            user_info = {
                "id": str(self.bot.user.id),
                "username": self.bot.user.name,
                "discriminator": self.bot.user.discriminator,
                "display_name": self.bot.user.display_name,
                "avatar_url": str(self.bot.user.avatar.url) if self.bot.user.avatar else None,
                "is_bot": self.bot.user.bot,
                "created_at": self.bot.user.created_at.isoformat() if self.bot.user.created_at else None
            }

            return {"user": user_info}
        except Exception as e:
            logger.error(f"Error getting user info: {e}")
            return {"error": f"Failed to get user info: {str(e)}"}

    def list_guilds(self) -> Dict[str, Any]:
        """List all Discord servers/guilds the user is in"""
        try:
            guilds = []
            for guild in self.bot.guilds:
                guild_info = {
                    "id": str(guild.id),
                    "name": guild.name,
                    "owner_id": str(guild.owner_id) if guild.owner_id else None,
                    "member_count": guild.member_count,
                    "created_at": guild.created_at.isoformat() if guild.created_at else None,
                    "description": guild.description,
                    "icon_url": str(guild.icon.url) if guild.icon else None
                }
                guilds.append(guild_info)

            return {"guilds": guilds, "count": len(guilds)}
        except Exception as e:
            logger.error(f"Error listing guilds: {e}")
            return {"error": f"Failed to list guilds: {str(e)}"}

    def list_channels(self, guild_id: Optional[str] = None) -> Dict[str, Any]:
        """List channels the user has access to, optionally filtered by guild"""
        try:
            channels = []

            # If guild_id is provided, filter to that guild
            if guild_id:
                guild = self.bot.get_guild(int(guild_id))
                if not guild:
                    return {"error": f"Guild with ID {guild_id} not found"}
                target_channels = guild.channels
            else:
                # Get all channels from all guilds
                target_channels = []
                for guild in self.bot.guilds:
                    target_channels.extend(guild.channels)

            for channel in target_channels:
                # Only include text channels for now
                if isinstance(channel, (discord.TextChannel, discord.VoiceChannel)):
                    channel_info = {
                        "id": str(channel.id),
                        "name": channel.name,
                        "guild_id": str(channel.guild.id),
                        "guild_name": channel.guild.name,
                        "type": str(channel.type),
                        "position": channel.position,
                        "category_id": str(channel.category_id) if channel.category_id else None
                    }
                    channels.append(channel_info)

            return {"channels": channels, "count": len(channels)}
        except Exception as e:
            logger.error(f"Error listing channels: {e}")
            return {"error": f"Failed to list channels: {str(e)}"}

    async def read_channel(self, channel_id: str, limit: int = 50) -> Dict[str, Any]:
        """Read messages from a specific Discord channel"""
        try:
            # Validate limit
            limit = min(max(1, limit), 100)  # Clamp between 1-100

            # Parse and validate channel ID format (handle Discord mention format <#123456789>)
            channel_id_clean = self._parse_channel_id(channel_id)
            if channel_id_clean is None:
                return {"error": f"Invalid channel ID format: {channel_id}. Must be a numeric ID or Discord channel mention."}

            channel_id_int = channel_id_clean

            # Get the channel - try cache first, then fetch
            channel = self.bot.get_channel(channel_id_int)
            if not channel:
                # Try fetching it if not in cache
                try:
                    channel = await self.bot.fetch_channel(channel_id_int)
                    logger.info(f"Successfully fetched channel {channel_id_int} from Discord API")
                except discord.NotFound:
                    return {"error": f"Channel with ID {channel_id} not found or doesn't exist. Please check:\n1. The channel ID is correct\n2. The channel still exists\n3. You have permission to access this channel"}
                except discord.Forbidden:
                    return {"error": f"Access denied to channel {channel_id}. You don't have permission to read this channel. This could be because:\n1. You're not in the server\n2. The channel is private\n3. Your role doesn't have read permissions"}
                except discord.HTTPException as e:
                    return {"error": f"Discord API error when accessing channel {channel_id}: {str(e)}"}

            # Check if it's a text channel
            if not isinstance(channel, discord.TextChannel):
                channel_type = str(getattr(channel, 'type', 'unknown'))
                return {"error": f"Channel {channel_id} is not a text channel (type: {channel_type}). Only text channels can be read."}

            # Fetch messages
            messages = []
            try:
                async for message in channel.history(limit=limit):
                    messages.append(message)
            except discord.Forbidden:
                return {"error": f"Access denied to read message history in channel {channel_id}. You don't have permission to read message history in this channel. This could be because:\n1. You're not in the server\n2. The channel is private\n3. Your role doesn't have 'Read Message History' permission"}
            except discord.HTTPException as e:
                return {"error": f"Discord API error when reading message history in channel {channel_id}: {str(e)}"}
            except Exception as e:
                logger.error(f"Unexpected error reading message history in channel {channel_id}: {e}")
                return {"error": f"Failed to read message history: {str(e)}"}

            # Format messages
            formatted_messages = []
            for message in reversed(messages):  # Reverse to get chronological order
                message_info = {
                    "id": str(message.id),
                    "content": message.content,
                    "author": {
                        "id": str(message.author.id),
                        "username": message.author.name,
                        "discriminator": message.author.discriminator,
                        "display_name": message.author.display_name,
                        "bot": message.author.bot
                    },
                    "timestamp": message.created_at.isoformat(),
                    "edited_timestamp": message.edited_at.isoformat() if message.edited_at else None,
                    "attachments": [str(att.url) for att in message.attachments],
                    "embeds": len(message.embeds),
                    "mentions": [str(mention.id) for mention in message.mentions],
                    "channel_id": str(message.channel.id),
                    "guild_id": str(message.guild.id) if message.guild else None
                }
                formatted_messages.append(message_info)

            return {
                "messages": formatted_messages,
                "count": len(formatted_messages),
                "channel": {
                    "id": str(channel.id),
                    "name": channel.name,
                    "guild_id": str(channel.guild.id),
                    "guild_name": channel.guild.name
                }
            }
        except Exception as e:
            logger.error(f"Error reading channel {channel_id}: {e}")
            return {"error": f"Failed to read channel: {str(e)}"}

    async def search_messages(self, channel_id: str, query: str = "",
                             author_id: Optional[str] = None,
                             limit: int = 100) -> Dict[str, Any]:
        """Search for messages in a Discord channel by content, author, etc."""
        try:
            # Validate limit
            limit = min(max(1, limit), 500)  # Clamp between 1-500

            # Parse and validate channel ID format (handle Discord mention format <#123456789>)
            channel_id_clean = self._parse_channel_id(channel_id)
            if channel_id_clean is None:
                return {"error": f"Invalid channel ID format: {channel_id}. Must be a numeric ID or Discord channel mention."}

            channel_id_int = channel_id_clean

            # Get the channel
            channel = self.bot.get_channel(channel_id_int)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id_int)
                    logger.info(f"Successfully fetched channel {channel_id_int} from Discord API for search")
                except discord.NotFound:
                    return {"error": f"Channel with ID {channel_id} not found or doesn't exist. Please check:\n1. The channel ID is correct\n2. The channel still exists\n3. You have permission to access this channel"}
                except discord.Forbidden:
                    return {"error": f"Access denied to channel {channel_id}. You don't have permission to read this channel. This could be because:\n1. You're not in the server\n2. The channel is private\n3. Your role doesn't have read permissions"}
                except discord.HTTPException as e:
                    return {"error": f"Discord API error when accessing channel {channel_id}: {str(e)}"}

            # Check if it's a text channel
            if not isinstance(channel, discord.TextChannel):
                return {"error": f"Channel {channel_id} is not a text channel"}

            # Fetch messages
            messages = []
            try:
                async for message in channel.history(limit=limit):
                    messages.append(message)
            except discord.Forbidden:
                return {"error": f"Access denied to read message history in channel {channel_id}. You don't have permission to read message history in this channel. This could be because:\n1. You're not in the server\n2. The channel is private\n3. Your role doesn't have 'Read Message History' permission"}
            except discord.HTTPException as e:
                return {"error": f"Discord API error when reading message history in channel {channel_id}: {str(e)}"}
            except Exception as e:
                logger.error(f"Unexpected error reading message history in channel {channel_id}: {e}")
                return {"error": f"Failed to read message history: {str(e)}"}

            def _embed_text(embed) -> str:
                """Concatenate all searchable text fields from an embed."""
                parts = []
                if embed.title:
                    parts.append(embed.title)
                if embed.description:
                    parts.append(embed.description)
                if embed.url:
                    parts.append(embed.url)
                if embed.author and embed.author.name:
                    parts.append(embed.author.name)
                if embed.footer and embed.footer.text:
                    parts.append(embed.footer.text)
                for field in embed.fields:
                    if field.name:
                        parts.append(field.name)
                    if field.value:
                        parts.append(field.value)
                return " ".join(parts)

            def _message_matches_query(message, query: str) -> bool:
                """Return True if the query matches message content or any embed text."""
                q = query.lower()
                if q in message.content.lower():
                    return True
                for embed in message.embeds:
                    if q in _embed_text(embed).lower():
                        return True
                return False

            # Filter messages
            filtered_messages = []
            for message in messages:
                # Filter by query if provided (checks content + embed text)
                if query and not _message_matches_query(message, query):
                    continue

                # Filter by author if provided
                if author_id and str(message.author.id) != author_id:
                    continue

                filtered_messages.append(message)

            # Format messages
            formatted_messages = []
            for message in reversed(filtered_messages):  # Reverse to get chronological order
                formatted_embeds = []
                for embed in message.embeds:
                    embed_data = {}
                    if embed.title:
                        embed_data["title"] = embed.title
                    if embed.description:
                        embed_data["description"] = embed.description
                    if embed.url:
                        embed_data["url"] = embed.url
                    if embed.author and embed.author.name:
                        embed_data["author"] = embed.author.name
                    if embed.footer and embed.footer.text:
                        embed_data["footer"] = embed.footer.text
                    if embed.fields:
                        embed_data["fields"] = [
                            {"name": f.name, "value": f.value} for f in embed.fields
                        ]
                    if embed_data:
                        formatted_embeds.append(embed_data)

                message_info = {
                    "id": str(message.id),
                    "content": message.content,
                    "author": {
                        "id": str(message.author.id),
                        "username": message.author.name,
                        "discriminator": message.author.discriminator,
                        "display_name": message.author.display_name,
                        "bot": message.author.bot
                    },
                    "timestamp": message.created_at.isoformat(),
                    "edited_timestamp": message.edited_at.isoformat() if message.edited_at else None,
                    "attachments": [str(att.url) for att in message.attachments],
                    "embeds": formatted_embeds,
                    "mentions": [str(mention.id) for mention in message.mentions],
                    "channel_id": str(message.channel.id),
                    "guild_id": str(message.guild.id) if message.guild else None
                }
                formatted_messages.append(message_info)

            return {
                "messages": formatted_messages,
                "count": len(formatted_messages),
                "query": query,
                "channel": {
                    "id": str(channel.id),
                    "name": channel.name,
                    "guild_id": str(channel.guild.id),
                    "guild_name": channel.guild.name
                }
            }
        except Exception as e:
            logger.error(f"Error searching messages in channel {channel_id}: {e}")
            return {"error": f"Failed to search messages: {str(e)}"}

    async def search_guild_members(
        self, guild_id: str, query: str, limit: int = 100
    ) -> Dict[str, Any]:
        """Search the cached roster by username, nickname or display name.

        The REST endpoint for this needs the GUILD_MEMBERS intent, which a
        self-bot does not have: it answers 403 Missing Access. So the search
        runs over the member cache instead, which is filled by the gateway
        member list sync and holds the whole roster for the guilds that
        sync worked on.

        The whole cache is scanned, not just the first N, and exact matches
        come first. Reading the first N of the cache is what made this
        look like the user did not exist.
        """
        try:
            guild = self.bot.get_guild(int(guild_id))
            if not guild:
                return {"error": f"Guild with ID {guild_id} not found"}

            needle = (query or "").strip().lower()
            if not needle:
                return {"error": "A query is required"}

            scored: List[Any] = []
            for member in guild.members:
                name = (member.name or "").lower()
                display = (getattr(member, "display_name", "") or "").lower()
                nick = (member.nick or "").lower()
                if needle in (name, display, nick):
                    scored.append((0, member))
                elif needle in name or needle in display or needle in nick:
                    scored.append((1, member))

            scored.sort(key=lambda item: item[0])

            members = []
            for _, member in scored[: max(1, limit)]:
                members.append(
                    {
                        "id": str(member.id),
                        "username": member.name,
                        "discriminator": member.discriminator,
                        "display_name": getattr(member, "display_name", None)
                        or member.name,
                        "bot": member.bot,
                        "joined_at": member.joined_at.isoformat()
                        if member.joined_at
                        else None,
                    }
                )

            return {
                "members": members,
                "count": len(members),
                "guild": {"id": str(guild_id), "name": guild.name},
                "query": query,
                "cache_size": len(guild.members),
            }
        except Exception as e:
            return {"error": f"Member search failed: {e}"}

    def list_guild_members(self, guild_id: str, limit: int = 100,
                          include_roles: bool = False) -> Dict[str, Any]:
        """List members of a specific Discord guild/server"""
        try:
            # Validate limit
            limit = min(max(1, limit), 1000)  # Clamp between 1-1000

            # Get the guild
            guild = self.bot.get_guild(int(guild_id))
            if not guild:
                return {"error": f"Guild with ID {guild_id} not found"}

            # Get members (note: this might be limited by Discord's caching)
            members = list(guild.members)[:limit]

            # Format members
            formatted_members = []
            for member in members:
                member_info = {
                    "id": str(member.id),
                    "username": member.name,
                    "discriminator": member.discriminator,
                    "display_name": member.display_name,
                    "bot": member.bot,
                    "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                    "created_at": member.created_at.isoformat() if member.created_at else None,
                    "avatar_url": str(member.avatar.url) if member.avatar else None,
                    "status": str(member.status),
                    "activity": str(member.activity) if member.activity else None
                }

                if include_roles:
                    member_info["roles"] = [
                        {
                            "id": str(role.id),
                            "name": role.name,
                            "color": str(role.color),
                            "position": role.position
                        }
                        for role in member.roles if role.name != "@everyone"
                    ]

                formatted_members.append(member_info)

            return {
                "members": formatted_members,
                "count": len(formatted_members),
                "guild": {
                    "id": str(guild.id),
                    "name": guild.name
                }
            }
        except Exception as e:
            logger.error(f"Error listing guild members for guild {guild_id}: {e}")
            return {"error": f"Failed to list guild members: {str(e)}"}

    async def send_message(self, channel_id: str, content: str,
                          reply_to_message_id: Optional[str] = None) -> Dict[str, Any]:
        """Send a message to a specific Discord channel with security validation"""
        logger.info(f"DiscordTools.send_message called with channel_id={channel_id}, content='{content[:100]}...', reply_to_message_id={reply_to_message_id}")
        try:
            # Validate content using security framework
            try:
                import sys
                from pathlib import Path
                sys.path.insert(0, str(Path(__file__).parent.parent))
                from utils.security_validator import validator

                is_valid, error = validator.validate_discord_message(content)
                if not is_valid:
                    logger.error(f"Message validation failed: {error}")
                    return {"error": f"Message validation failed: {error}"}
            except ImportError:
                # Fallback validation
                if not content or not content.strip():
                    logger.error("Message content cannot be empty")
                    return {"error": "Message content cannot be empty"}

            # Strip internal split markers that should never appear in sent messages
            if "[CONTINUE]" in content:
                content = content.replace("[CONTINUE]", "").strip()

            # Truncate content to Discord's limit
            content = content[:2000]

            # Parse and validate channel ID format (handle Discord mention format <#123456789>)
            channel_id_clean = self._parse_channel_id(channel_id)
            if channel_id_clean is None:
                logger.error(f"Invalid channel ID format: {channel_id}")
                return {"error": f"Invalid channel ID format: {channel_id}. Must be a numeric ID or Discord channel mention."}

            channel_id_int = channel_id_clean
            logger.info(f"Parsed channel_id: {channel_id_int}")

            # Get the channel
            channel = self.bot.get_channel(channel_id_int)
            if not channel:
                logger.info(f"Channel not in cache, fetching from API: {channel_id_int}")
                try:
                    channel = await self.bot.fetch_channel(channel_id_int)
                    logger.info(f"Successfully fetched channel {channel_id_int} from Discord API")
                except discord.NotFound:
                    logger.error(f"Channel with ID {channel_id} not found")
                    return {"error": f"Channel with ID {channel_id} not found or doesn't exist. Please check:\n1. The channel ID is correct\n2. The channel still exists\n3. You have permission to access this channel"}
                except discord.Forbidden:
                    logger.error(f"Access denied to channel {channel_id}")
                    return {"error": f"Access denied to channel {channel_id}. You don't have permission to send messages to this channel. This could be because:\n1. You're not in the server\n2. The channel is private\n3. Your role doesn't have send permissions"}
                except discord.HTTPException as e:
                    logger.error(f"Discord API error when accessing channel {channel_id}: {e}")
                    return {"error": f"Discord API error when accessing channel {channel_id}: {str(e)}"}

            # Check if it's a text channel
            if not isinstance(channel, discord.TextChannel):
                logger.error(f"Channel {channel_id} is not a text channel, type: {type(channel)}")
                return {
                    "error": f"Channel {channel_id} is not a text channel. You tried to send to a DM channel. Use discord_send_dm instead for private messages.",
                    "action_required": "use_dm_tool"
                }

            logger.info(f"Found text channel: #{channel.name} in guild {channel.guild.name}")

            # Prepare message reference if replying
            reference = None
            if reply_to_message_id:
                try:
                    logger.info(f"Fetching referenced message: {reply_to_message_id}")
                    referenced_message = await channel.fetch_message(int(reply_to_message_id))
                    reference = referenced_message
                    logger.info(f"Found referenced message: {referenced_message.id}")
                except discord.NotFound:
                    logger.warning(f"Referenced message {reply_to_message_id} not found")
                except Exception as e:
                    logger.warning(f"Error fetching referenced message {reply_to_message_id}: {e}")

            # Send the message
            kwargs = {}
            if reference:
                kwargs['reference'] = reference
                logger.info(f"Sending message with reference to {reference.id}")

            # Respect Discord slow mode
            try:
                slowmode = getattr(channel, "slowmode_delay", 0)
                if slowmode and slowmode > 0:
                    channel_id_str = str(channel.id)
                    last_send = self._channel_last_send.get(channel_id_str, 0)
                    wait = last_send + slowmode - time.time()
                    if wait > 0:
                        logger.debug(f"Slow mode ({slowmode}s) in #{channel.name}, waiting {wait:.1f}s")
                        await asyncio.sleep(wait)
            except Exception as e:
                logger.debug(f"Could not check slow mode for #{channel.name}: {e}")

            logger.info(f"Attempting to send message to channel #{channel.name}")
            sent_message = await channel.send(content, **kwargs)
            self._channel_last_send[str(channel.id)] = time.time()
            logger.info(f"Message sent (ID: {sent_message.id})")

            return {
                "message": {
                    "id": str(sent_message.id),
                    "content": sent_message.content,
                    "timestamp": sent_message.created_at.isoformat(),
                    "channel_id": str(sent_message.channel.id),
                    "guild_id": str(sent_message.guild.id) if sent_message.guild else None
                },
                "status": "sent"
            }
        except discord.Forbidden as e:
            logger.error(f"Permission denied to send message to channel {channel_id}: {e}")
            return {"error": f"Permission denied to send message to channel {channel_id}"}
        except discord.HTTPException as e:
            logger.error(f"HTTP error sending message to channel {channel_id}: {e}")
            return {"error": f"Failed to send message: {str(e)}"}
        except Exception as e:
            logger.error(f"Error sending message to channel {channel_id}: {e}", exc_info=True)
            return {"error": f"Failed to send message: {str(e)}"}

    async def send_dm(self, user_id: str, content: str) -> Dict[str, Any]:
        """Send a direct message to a specific Discord user"""
        try:
            # Check DM cooldown
            import time
            current_time = time.time()
            if current_time - self._last_dm_time < self._dm_cooldown:
                remaining = int(self._dm_cooldown - (current_time - self._last_dm_time))
                return {
                    "error": f"DM cooldown active. Wait {remaining} seconds.",
                    "action_required": "wait",
                    "retry_after": remaining
                }
            
            # Add delay to avoid captcha
            import asyncio
            await asyncio.sleep(2)  # Wait 2 seconds before sending DM
            
            # Validate content
            if not content or not content.strip():
                return {"error": "Message content cannot be empty"}

            # Truncate content to Discord's limit
            content = content[:2000]

            # Get the user
            user = self.bot.get_user(int(user_id))
            if not user:
                try:
                    user = await self.bot.fetch_user(int(user_id))
                except discord.NotFound:
                    return {"error": f"User with ID {user_id} not found"}
                except discord.Forbidden:
                    return {"error": f"Access denied to user {user_id}"}

            # Create DM channel
            dm_channel = user.dm_channel
            if not dm_channel:
                dm_channel = await user.create_dm()

            # Send the message with retry logic
            logger.info(f"Sending DM to user {user.id} (ID: {user_id}): '{content[:100]}...'")
            
            max_retries = 3
            sent_message = None
            for attempt in range(max_retries):
                try:
                    sent_message = await dm_channel.send(content)
                    logger.info(f"DM sent to {user.id} (ID: {sent_message.id})")
                    break
                except discord.HTTPException as e:
                    if "Captcha required" in str(e) and attempt < max_retries - 1:
                        wait_time = (attempt + 1) * 5  # 5, 10, 15 seconds
                        logger.warning(f"Captcha required, retrying in {wait_time} seconds... (attempt {attempt + 1}/{max_retries})")
                        await asyncio.sleep(wait_time)
                        continue
                    else:
                        raise e
            
            if sent_message is None:
                return {"error": "Failed to send DM after multiple attempts due to captcha requirements"}

            # Update last DM time
            self._last_dm_time = time.time()

            return {
                "message": {
                    "id": str(sent_message.id),
                    "content": sent_message.content,
                    "timestamp": sent_message.created_at.isoformat(),
                    "channel_id": str(sent_message.channel.id),
                    "recipient_id": str(user.id)
                },
                "status": "sent"
            }
        except discord.Forbidden:
            logger.error(f"Permission denied to send DM to user {user_id}")
            return {"error": f"Permission denied to send DM to user {user_id}"}
        except discord.HTTPException as e:
            logger.error(f"HTTP error sending DM to user {user_id}: {e}")
            return {"error": f"Failed to send DM: {str(e)}"}
        except Exception as e:
            logger.error(f"Error sending DM to user {user_id}: {e}")
            return {"error": f"Failed to send DM: {str(e)}"}

    def get_user_roles(self, guild_id: Optional[str] = None) -> Dict[str, Any]:
        """Get roles for the currently logged-in user in a specific guild or current context"""
        try:
            if not self.bot.user:
                return {"error": "Bot not logged in"}

            # If guild_id is provided, get roles in that specific guild
            if guild_id:
                guild = self.bot.get_guild(int(guild_id))
                if not guild:
                    return {"error": f"Guild with ID {guild_id} not found"}
                
                member = guild.get_member(self.bot.user.id)
                if not member:
                    return {"error": f"User not found in guild {guild_id}"}
            else:
                # Without guild_id, we can't determine context - this should ideally be called with context
                return {"error": "Guild ID is required to get user roles"}

            # Get roles (excluding @everyone)
            roles = [
                {
                    "id": str(role.id),
                    "name": role.name,
                    "color": str(role.color),
                    "position": role.position,
                    "mentionable": role.mentionable
                }
                for role in member.roles if role.name != "@everyone"
            ]

            return {
                "user": {
                    "id": str(member.id),
                    "username": member.name,
                    "display_name": member.display_name
                },
                "guild": {
                    "id": str(guild.id),
                    "name": guild.name
                },
                "roles": roles,
                "role_count": len(roles)
            }
        except Exception as e:
            logger.error(f"Error getting user roles: {e}")
            return {"error": f"Failed to get user roles: {str(e)}"}

    def _parse_channel_id(self, channel_id: str) -> Optional[int]:
        """
        Parse channel ID from various formats with security validation:
        - Raw numeric ID: "123456789"
        - Discord mention format: "<#123456789>"
        Returns int if valid, None if invalid
        """
        try:
            # Import security validator
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from utils.security_validator import validator
            
            # Validate the input first
            is_valid, error = validator.validate_discord_id(channel_id)
            if not is_valid:
                logger.warning(f"Invalid channel ID format: {error}")
                return None
            
            # Handle Discord mention format: <#123456789>
            if channel_id.startswith('<#') and channel_id.endswith('>'):
                numeric_part = channel_id[2:-1]  # Remove <# and >
                return int(numeric_part)
            # Handle raw numeric ID
            else:
                return int(channel_id)
        except (ValueError, TypeError, ImportError):
            return None

    # Moderation Tools

    def _get_bot_member(self, guild: discord.Guild) -> Optional[discord.Member]:
        """Return Jakey's own member object in a guild (needed for hierarchy checks)."""
        if not self.bot or not self.bot.user:
            return None
        return guild.get_member(self.bot.user.id)

    def _check_hierarchy(
        self, guild: discord.Guild, target: discord.Member
    ) -> Optional[str]:
        """
        Verify Jakey can act on a target member.

        Discord enforces two independent rules for moderation actions:
          1. The acting member needs the required permission (e.g. MODERATE_MEMBERS).
          2. The acting member's highest role must be *above* the target's highest role.

        Returns None when the action is allowed, or an error string explaining why
        it is blocked. This lets us give Jakey an actionable message instead of a
        generic "Permission denied".
        """
        me = self._get_bot_member(guild)
        if me is None:
            return "Could not resolve Jakey's own member record in this guild."

        if target.id == me.id:
            return "Jakey cannot moderate herself."

        if target.top_role.position >= me.top_role.position:
            return (
                f"Role hierarchy blocks this: {target.display_name} has the higher role "
                f"'{target.top_role.name}' (position {target.top_role.position}), which is "
                f"at or above Jakey's '{me.top_role.name}' (position {me.top_role.position}). "
                f"Jakey can only moderate members ranked below her."
            )

        if target.id == guild.owner_id:
            return "Jakey cannot moderate the server owner."

        return None

    def _check_permission(
        self, guild: discord.Guild, permission
    ) -> Optional[str]:
        """
        Check whether Jakey holds a guild-level permission, with a clear message.

        `permission` may be a `discord.Permissions` instance or a single
        `flag_value` (e.g. `discord.Permissions.moderate_members`).
        """
        me = self._get_bot_member(guild)
        if me is None:
            return "Could not resolve Jakey's own member record in this guild."

        perms = me.guild_permissions
        if perms.administrator:
            return None

        # `is_superset` requires a Permissions instance, so normalise a bare
        # flag_value (e.g. discord.Permissions.moderate_members) first.
        required = permission
        if not isinstance(required, discord.Permissions):
            try:
                required = discord.Permissions(int(getattr(permission, "flag", permission)))
            except Exception:
                required = permission

        if not perms.is_superset(required):
            name = self._permission_name(permission)
            return (
                f"Jakey is missing the '{name}' permission in "
                f"'{guild.name}'. Grant it to her role(s) in Server Settings → Roles."
            )
        return None

    @staticmethod
    def _permission_name(permission) -> str:
        """Render a human-readable name for a permission or permission set."""
        name = getattr(permission, "name", None)
        if isinstance(name, str) and name:
            return name

        # A single flag_value (e.g. discord.Permissions.moderate_members).
        flag = getattr(permission, "flag", None)
        if isinstance(flag, int):
            for attr in dir(discord.Permissions):
                if attr.startswith("_"):
                    continue
                candidate = getattr(discord.Permissions, attr, None)
                if getattr(candidate, "flag", None) == flag:
                    return attr.replace("_", " ").title()

        # A set of permissions.
        try:
            names = [
                attr.replace("_", " ").title()
                for attr in dir(discord.Permissions)
                if not attr.startswith("_")
                and isinstance(getattr(discord.Permissions, attr, None), int)
                and int(getattr(discord.Permissions, attr))
                and int(permission) & int(getattr(discord.Permissions, attr))
            ]
            if names:
                return ", ".join(names)
        except Exception:
            pass

        return str(permission)

    async def _resolve_member(
        self, guild: discord.Guild, user_id: str
    ) -> tuple:
        """
        Resolve a user to a guild member, using the cache first and fetching if needed.

        Returns (member, error_dict). Exactly one of the two is None.
        """
        try:
            user_id_int = int(user_id)
        except (TypeError, ValueError):
            return None, {"error": f"Invalid user ID: {user_id}"}

        member = guild.get_member(user_id_int)
        if member:
            return member, None

        try:
            member = await guild.fetch_member(user_id_int)
        except discord.NotFound:
            return None, {
                "error": f"User with ID {user_id} not found in guild {guild.name}"
            }
        except discord.Forbidden:
            return None, {
                "error": f"Permission denied to access member info in guild {guild.name}"
            }
        except discord.HTTPException as e:
            return None, {"error": f"Discord API error fetching member: {str(e)}"}

        if member is None:
            return None, {
                "error": f"User with ID {user_id} not found in guild {guild.name}"
            }
        return member, None

    async def kick_user(self, guild_id: str, user_id: str, reason: str = "") -> Dict[str, Any]:
        """Kick a user from a specific guild"""
        try:
            guild = self.bot.get_guild(int(guild_id))
            if not guild:
                return {"error": f"Guild with ID {guild_id} not found"}

            member, err = await self._resolve_member(guild, user_id)
            if err:
                return err

            hierarchy_error = self._check_hierarchy(guild, member)
            if hierarchy_error:
                return {"error": hierarchy_error}

            permission_error = self._check_permission(
                guild, discord.Permissions.kick_members
            )
            if permission_error:
                return {"error": permission_error}

            try:
                await member.kick(reason=reason)
                user_str = f"{member.name}#{member.discriminator}"
                asyncio.ensure_future(self._send_mod_notification("kick", user_str, guild.name, reason))
                return {
                    "status": "success",
                    "action": "kick",
                    "user": user_str,
                    "guild": guild.name,
                    "reason": reason
                }
            except discord.Forbidden:
                return {"error": f"Permission denied: Cannot kick user. Check if you have 'Kick Members' permission and if the user has a higher role."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error kicking user: {e}")
            return {"error": f"Failed to kick user: {str(e)}"}

    async def ban_user(self, guild_id: str, user_id: str, reason: str = "", delete_message_seconds: Union[int, str] = 0) -> Dict[str, Any]:
        """Ban a user from a specific guild"""
        try:
            guild = self.bot.get_guild(int(guild_id))
            if not guild:
                return {"error": f"Guild with ID {guild_id} not found"}

            permission_error = self._check_permission(
                guild, discord.Permissions.ban_members
            )
            if permission_error:
                return {"error": permission_error}

            user = self.bot.get_user(int(user_id))
            if not user:
                try:
                    user = await self.bot.fetch_user(int(user_id))
                except Exception:
                    pass

            if not user:
                return {"error": f"User with ID {user_id} not found/could not be fetched."}

            # Hierarchy check against the member object when the user is in the guild.
            member = guild.get_member(int(user_id))
            if member:
                hierarchy_error = self._check_hierarchy(guild, member)
                if hierarchy_error:
                    return {"error": hierarchy_error}

            try:
                # Convert delete_message_seconds to int if it's a string (AI tool calls pass strings)
                if isinstance(delete_message_seconds, str):
                    try:
                        delete_message_seconds = int(delete_message_seconds)
                    except ValueError:
                        delete_message_seconds = 0  # Default to 0 on invalid input

                await guild.ban(user, reason=reason, delete_message_days=min(7, max(0, int(delete_message_seconds / 86400))))

                user_str = f"{user.name}#{user.discriminator}"
                asyncio.ensure_future(self._send_mod_notification("ban", user_str, guild.name, reason))
                return {
                    "status": "success",
                    "action": "ban",
                    "user": user_str,
                    "guild": guild.name,
                    "reason": reason
                }
            except discord.Forbidden:
                return {"error": f"Permission denied: Cannot ban user. Check 'Ban Members' permission and role hierarchy."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error banning user: {e}")
            return {"error": f"Failed to ban user: {str(e)}"}

    async def unban_user(self, guild_id: str, user_id: str, reason: str = "") -> Dict[str, Any]:
        """Unban a user from a specific guild"""
        try:
            guild = self.bot.get_guild(int(guild_id))
            if not guild:
                return {"error": f"Guild with ID {guild_id} not found"}

            permission_error = self._check_permission(
                guild, discord.Permissions.ban_members
            )
            if permission_error:
                return {"error": permission_error}

            user = self.bot.get_user(int(user_id))
            if not user:
                try:
                    user = await self.bot.fetch_user(int(user_id))
                except Exception:
                    pass

            # If we can't find the user object, try to construct a partial one if possible,
            # or just rely on ID if the lib supports it. But `unban` usually takes a User object.
            if not user:
                # Create a dummy user object with just the ID if possible, but discord.py validation might fail.
                # Let's return error if we can't fetch.
                return {"error": f"User with ID {user_id} not found/could not be fetched."}

            try:
                await guild.unban(user, reason=reason)
                return {
                    "status": "success",
                    "action": "unban",
                    "user": f"{user.name}#{user.discriminator}",
                    "guild": guild.name,
                    "reason": reason
                }
            except discord.NotFound:
                return {"error": f"User {user_id} is not banned in '{guild.name}'."}
            except discord.Forbidden:
                return {"error": f"Permission denied: Cannot unban user. Check 'Ban Members' permission."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error unbanning user: {e}")
            return {"error": f"Failed to unban user: {str(e)}"}

    async def timeout_user(self, guild_id: str, user_id: str, duration_minutes: Union[int, str], reason: str = "") -> Dict[str, Any]:
        """Timeout/mute a user for a specific duration"""
        try:
            guild = self.bot.get_guild(int(guild_id))
            if not guild:
                return {"error": f"Guild with ID {guild_id} not found"}

            member, err = await self._resolve_member(guild, user_id)
            if err:
                return err

            hierarchy_error = self._check_hierarchy(guild, member)
            if hierarchy_error:
                return {"error": hierarchy_error}

            permission_error = self._check_permission(
                guild, discord.Permissions.moderate_members
            )
            if permission_error:
                return {"error": permission_error}

            try:
                # Convert duration_minutes to int if it's a string (AI tool calls pass strings)
                if isinstance(duration_minutes, str):
                    try:
                        duration_minutes = int(float(duration_minutes.strip()))
                    except (ValueError, AttributeError):
                        return {"error": f"Invalid duration_minutes: '{duration_minutes}'. Must be a number."}

                if not isinstance(duration_minutes, (int, float)):
                    return {"error": f"Invalid duration_minutes: '{duration_minutes}'. Must be a number."}

                duration_minutes = int(duration_minutes)

                # Calculate timeout until
                if duration_minutes > 0:
                    # Discord caps native timeouts at 28 days.
                    max_minutes = MAX_TIMEOUT_DAYS * 24 * 60
                    if duration_minutes > max_minutes:
                        logger.warning(
                            f"Timeout of {duration_minutes} minutes exceeds Discord's "
                            f"{MAX_TIMEOUT_DAYS}-day limit; clamping."
                        )
                        duration_minutes = max_minutes
                    # Must be timezone-aware or discord.py raises TypeError.
                    until = datetime.now(timezone.utc) + timedelta(minutes=duration_minutes)
                else:
                    until = None # Remove timeout

                # discord.py-self check for timeout support
                if hasattr(member, 'timeout'):
                    await member.timeout(until, reason=reason)
                elif hasattr(member, 'edit'):
                    # Some versions use edit(timed_out_until=...)
                    await member.edit(timed_out_until=until, reason=reason)
                else:
                    return {"error": "Timeout not supported by this library version or member object"}

                user_str = f"{member.name}#{member.discriminator}"
                duration_str = f"{duration_minutes} minutes" if duration_minutes > 0 else "Removed"
                asyncio.ensure_future(self._send_mod_notification("timeout", user_str, guild.name, reason, duration_str))
                return {
                    "status": "success",
                    "action": "timeout",
                    "user": user_str,
                    "guild": guild.name,
                    "duration_minutes": duration_minutes,
                    "reason": reason
                }
            except discord.Forbidden:
                return {"error": f"Permission denied: Cannot timeout user. Check permissions and role hierarchy."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error timing out user: {e}")
            return {"error": f"Failed to timeout user: {str(e)}"}
            
    async def purge_messages(self, channel_id: str, limit: Union[int, str] = 10, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Purge/delete messages from a channel"""
        try:
            # Parse channel ID
            channel_id_clean = self._parse_channel_id(channel_id)
            if not channel_id_clean:
                return {"error": "Invalid channel ID"}

            channel = self.bot.get_channel(channel_id_clean)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id_clean)
                except Exception:
                    return {"error": "Channel not found"}

            if not isinstance(channel, discord.TextChannel):
                return {"error": "Can only purge messages in text channels"}

            # Convert limit to int if it's a string (AI tool calls pass strings)
            if isinstance(limit, str):
                try:
                    limit = int(limit)
                except ValueError:
                    limit = 10  # Default to 10 on invalid input

            # Limit safety
            limit = min(max(1, limit), 100) # Max 100 at a time for safety
            
            def check(m):
                if user_id:
                    return str(m.author.id) == str(user_id)
                return True

            try:
                deleted = await channel.purge(limit=limit, check=check)
                return {
                    "status": "success",
                    "action": "purge",
                    "channel": channel.name,
                    "deleted_count": len(deleted)
                }
            except discord.Forbidden:
                return {"error": "Permission denied: Cannot manage messages in this channel."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error purging messages: {e}")
            return {"error": f"Failed to purge messages: {str(e)}"}

    async def pin_message(self, channel_id: str, message_id: str) -> Dict[str, Any]:
        """Pin a message in a channel"""
        try:
            # Parse channel ID
            channel_id_clean = self._parse_channel_id(channel_id)
            if not channel_id_clean:
                return {"error": "Invalid channel ID"}

            channel = self.bot.get_channel(channel_id_clean)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id_clean)
                except Exception:
                    return {"error": "Channel not found"}

            # Ensure channel supports messages
            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                return {"error": f"Cannot pin messages in channel type {type(channel).__name__}"}

            try:
                message = await channel.fetch_message(int(message_id))
            except discord.NotFound:
                return {"error": "Message not found"}

            try:
                await message.pin()
                return {
                    "status": "success",
                    "action": "pin",
                    "channel": getattr(channel, "name", str(channel.id)),
                    "message_id": message_id
                }
            except discord.Forbidden:
                return {"error": "Permission denied: Cannot pin messages."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error pinning message: {e}")
            return {"error": f"Failed to pin message: {str(e)}"}

    async def unpin_message(self, channel_id: str, message_id: str) -> Dict[str, Any]:
        """Unpin a message in a channel"""
        try:
            # Parse channel ID
            channel_id_clean = self._parse_channel_id(channel_id)
            if not channel_id_clean:
                return {"error": "Invalid channel ID"}

            channel = self.bot.get_channel(channel_id_clean)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id_clean)
                except Exception:
                    return {"error": "Channel not found"}

            # Ensure channel supports messages
            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                return {"error": f"Cannot unpin messages in channel type {type(channel).__name__}"}

            try:
                message = await channel.fetch_message(int(message_id))
            except discord.NotFound:
                return {"error": "Message not found"}

            try:
                await message.unpin()
                return {
                    "status": "success",
                    "action": "unpin",
                    "channel": getattr(channel, "name", str(channel.id)),
                    "message_id": message_id
                }
            except discord.Forbidden:
                return {"error": "Permission denied: Cannot unpin messages."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error unpinning message: {e}")
            return {"error": f"Failed to unpin message: {str(e)}"}

    async def delete_message(self, channel_id: str, message_id: str) -> Dict[str, Any]:
        """Delete a single message from a channel"""
        try:
            # Parse channel ID
            channel_id_clean = self._parse_channel_id(channel_id)
            if not channel_id_clean:
                return {"error": "Invalid channel ID"}

            channel = self.bot.get_channel(channel_id_clean)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id_clean)
                except Exception:
                    return {"error": "Channel not found"}

            # Ensure channel supports messages
            if not isinstance(channel, (discord.TextChannel, discord.Thread, discord.DMChannel)):
                return {"error": f"Cannot delete messages in channel type {type(channel).__name__}"}

            try:
                message = await channel.fetch_message(int(message_id))
            except discord.NotFound:
                return {"error": "Message not found"}

            try:
                await message.delete()
                return {
                    "status": "success",
                    "action": "delete",
                    "channel": getattr(channel, "name", "DM" if isinstance(channel, discord.DMChannel) else str(channel.id)),
                    "message_id": message_id
                }
            except discord.Forbidden:
                return {"error": "Permission denied: Cannot delete message."}
            except discord.HTTPException as e:
                return {"error": f"Discord API error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error deleting message: {e}")
            return {"error": f"Failed to delete message: {str(e)}"}

    async def get_active_users_in_channel(
        self, channel_id: str, limit: int = 50, max_users: int = 10, exclude_bots: bool = True
    ) -> Dict[str, Any]:
        """
        Get active users from a channel based on recent message activity.
        Returns unique authors from recent messages, ordered by most recent activity.
        
        Args:
            channel_id: The channel ID to scan for active users
            limit: Number of recent messages to scan (default 50)
            max_users: Maximum number of unique users to return (default 10)
            exclude_bots: Whether to exclude bot accounts (default True)
        
        Returns:
            Dict with 'users' list containing active user info
        """
        try:
            channel_id_clean = self._parse_channel_id(channel_id)
            if channel_id_clean is None:
                return {"error": f"Invalid channel ID format: {channel_id}"}
            
            channel = self.bot.get_channel(channel_id_clean)
            if not channel:
                try:
                    channel = await self.bot.fetch_channel(channel_id_clean)
                except (discord.NotFound, discord.Forbidden):
                    return {"error": f"Channel {channel_id} not found or no access"}
            
            if not isinstance(channel, discord.TextChannel):
                return {"error": f"Channel {channel_id} is not a text channel"}
            
            users = {}
            try:
                async for message in channel.history(limit=limit):
                    author_id = str(message.author.id)
                    if exclude_bots and message.author.bot:
                        continue
                    
                    if author_id not in users:
                        users[author_id] = {
                            "id": author_id,
                            "username": message.author.name,
                            "display_name": message.author.display_name,
                            "last_message_time": message.created_at.isoformat()
                        }
                    
                    if len(users) >= max_users:
                        break
            except discord.Forbidden:
                return {"error": f"No permission to read channel {channel_id}"}
            
            return {
                "users": list(users.values()),
                "count": len(users),
                "channel_id": str(channel_id_clean)
            }
        except Exception as e:
            logger.error(f"Error getting active users from channel {channel_id}: {e}")
            return {"error": f"Failed to get active users: {str(e)}"}

# Global Discord tools instance (will be initialized with bot client)
discord_tools = None
