"""Client for Xenobia's shared moderation ledger.

Jakey brings the AI judgement and the speed; Xenobia keeps the moderation
domain: the warning and strike history, the escalation cases, the audit
trail and the approval queue. This client is how the two work as a team.

Two rules shape everything here.

**Guild scoping.** Only the guilds listed in ``XENOBIA_GUILD_IDS`` are
routed through Xenobia. Jakey is in other guilds that have no Xenobia at
all, and his behaviour there must not change: no extra round trip, no
different outcome, no way for a Xenobia problem to reach them.

**Fail soft.** Every call returns ``None`` instead of raising. If Xenobia
is down, unreachable, slow or misconfigured, the caller falls back to
behaving exactly as it did before, and the failure is logged. A Xenobia
outage must never be able to take away Jakey's moderation or his chat in
any guild.
"""

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

import aiohttp

logger = logging.getLogger(__name__)


class XenobiaRejected(Exception):
    """Xenobia understood the request and refused it.

    This is deliberately different from Xenobia being unreachable. A
    rejection means Xenobia has made a decision - the target is not in the
    server, the action is not allowed, the case could not be filed - and
    Jakey must NOT go ahead and act on his own. An unreachable Xenobia is
    a transport problem and falls back to Jakey's direct behaviour.
    """

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class XenobiaClient:
    """Async client for the Xenobia moderation API.

    Args:
        base_url: Base URL of the moderation API, without a trailing slash.
        api_secret: Shared secret sent in the X-API-Key header. Without it
            every call is refused and the client reports itself disabled.
        guild_ids: Guild IDs that should be routed through Xenobia. Any
            other guild is left alone entirely.
        timeout: Per-request timeout in seconds.
        fail_mode: What to do when Xenobia cannot be reached. "open" keeps
            Jakey's original behaviour (he acts directly), "closed" refuses
            the action instead. "open" is the default because losing
            moderation is worse than losing an audit entry.
    """

    def __init__(
        self,
        base_url: str = "",
        api_secret: str = "",
        guild_ids: Optional[List[str]] = None,
        timeout: float = 10.0,
        fail_mode: str = "open",
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        self.api_secret = api_secret or ""
        self.guild_ids = {str(g).strip() for g in (guild_ids or []) if str(g).strip()}
        self.timeout = timeout
        self.fail_mode = fail_mode if fail_mode in ("open", "closed") else "open"
        self._session: Optional[aiohttp.ClientSession] = None
        self._warned = False

    # ------------------------------------------------------------------ state

    @property
    def enabled(self) -> bool:
        """True when the client is configured well enough to be used."""
        return bool(self.base_url and self.api_secret and self.guild_ids)

    def handles_guild(self, guild_id: Any) -> bool:
        """True when this guild should be routed through Xenobia.

        Every other guild is left completely alone: Jakey keeps his own
        direct behaviour there.
        """
        if not self.enabled:
            return False
        return str(guild_id).strip() in self.guild_ids

    async def _get_session(self) -> aiohttp.ClientSession:
        """Return the shared session, creating it on first use."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            )
        return self._session

    async def close(self) -> None:
        """Close the session."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    def _log_unavailable(self, what: str, error: Exception) -> None:
        """Log a Xenobia failure, once per outage to avoid log spam."""
        if not self._warned:
            self._warned = True
            logger.warning(
                f"Xenobia moderation API unavailable ({what}: {error}). "
                "Falling back to direct behaviour. Further failures are logged "
                "at debug level until it recovers.",
                extra={"component": "xenobia_client"},
            )
        else:
            logger.debug(
                f"Xenobia moderation API unavailable ({what}: {error})",
                extra={"component": "xenobia_client"},
            )

    # ------------------------------------------------------------------ calls

    async def _request(
        self, method: str, path: str, payload: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """Make an authenticated request.

        Returns the decoded body, or None when Xenobia could not be
        reached. Raises :class:`XenobiaRejected` when Xenobia was reached
        and refused the request.
        """
        if not self.enabled:
            return None

        url = f"{self.base_url}{path}"
        headers = {"X-API-Key": self.api_secret}
        try:
            session = await self._get_session()
            async with session.request(
                method, url, headers=headers, json=payload
            ) as response:
                body_text = await response.text()
                if response.status >= 400:
                    if response.status < 500:
                        # Xenobia understood the request and refused it.
                        message = body_text[:300]
                        try:
                            message = (await response.json()).get("error", message)
                        except Exception:
                            pass
                        logger.warning(
                            f"Xenobia rejected {method} {path} with "
                            f"{response.status}: {message}",
                            extra={"component": "xenobia_client"},
                        )
                        raise XenobiaRejected(str(message), response.status)
                    logger.warning(
                        f"Xenobia API {method} {path} returned {response.status}: "
                        f"{body_text[:200]}",
                        extra={"component": "xenobia_client"},
                    )
                    return None
                try:
                    data = json.loads(body_text)
                except (TypeError, ValueError):
                    return None
                if isinstance(data, dict):
                    self._warned = False
                    return data
                return None
        except XenobiaRejected:
            raise
        except asyncio.TimeoutError as e:
            self._log_unavailable("timeout", e)
            return None
        except aiohttp.ClientError as e:
            self._log_unavailable("connection error", e)
            return None
        except Exception as e:
            self._log_unavailable(f"unexpected error {type(e).__name__}", e)
            return None

    async def get_approval_policy(self, guild_id: str) -> Optional[Dict[str, Any]]:
        """Fetch the approval policy for a guild."""
        return await self._request(
            "GET", f"/api/v1/moderation/policy/{guild_id}"
        )

    async def get_user_context(self, guild_id: str, user_id: str) -> Optional[Dict[str, Any]]:
        """Fetch warnings, strikes, points and recent actions for a user."""
        return await self._request(
            "GET", f"/api/v1/moderation/context/{guild_id}/{user_id}"
        )

    async def add_warning(
        self,
        guild_id: str,
        user_id: str,
        warning_type: str = "minor",
        reason: str = "",
        moderator_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Issue a warning through Xenobia's warning system.

        Xenobia owns the warning history, so the warning goes through it
        rather than being recorded locally. That is what lets the escalation
        triggers and the dashboard see the same thing Jakey does.
        """
        payload: Dict[str, Any] = {
            "user_id": str(user_id),
            "warning_type": warning_type or "minor",
            "reason": reason or "",
            "moderator_id": str(moderator_id) if moderator_id else "0",
        }
        return await self._request(
            "POST", f"/api/v1/moderation/warnings/{guild_id}", payload
        )

    async def submit_action(
        self,
        guild_id: str,
        action: str,
        user_id: str,
        reason: str = "",
        duration_minutes: Optional[int] = None,
        duration_days: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Ask Xenobia what should happen with an intended action.

        Returns ``{"status": "execute"}`` when the action may be applied
        straight away, ``{"status": "pending_approval", "case_id": N}`` when
        it has to be approved by an administrator first, or None when
        Xenobia could not be reached.
        """
        payload: Dict[str, Any] = {
            "action": action,
            "user_id": str(user_id),
            "reason": reason or "",
        }
        if duration_minutes is not None:
            payload["duration_minutes"] = duration_minutes
        if duration_days is not None:
            payload["duration_days"] = duration_days
        return await self._request(
            "POST", f"/api/v1/moderation/{guild_id}/actions", payload
        )

    async def record_action(
        self,
        guild_id: str,
        action: str,
        user_id: str,
        reason: str = "",
        duration_minutes: Optional[int] = None,
        success: bool = True,
        warning_type: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Tell Xenobia about an action that has already been applied."""
        payload: Dict[str, Any] = {
            "action": action,
            "user_id": str(user_id),
            "reason": reason or "",
            "source": "jakey",
            "success": success,
        }
        if duration_minutes is not None:
            payload["duration_minutes"] = duration_minutes
        if warning_type:
            payload["warning"] = {"warning_type": warning_type}
        return await self._request(
            "POST", f"/api/v1/moderation/{guild_id}/actions/record", payload
        )
