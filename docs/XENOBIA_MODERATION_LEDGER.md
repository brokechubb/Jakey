# Shared Moderation Ledger (Jakey + Xenobia)

Jakey and Xenobia are two different Discord accounts running side by side in
CTRL+ALT+DEGEN (`1412350608786325536`). They split the work like this:

| | Owner | Why |
|---|---|---|
| AI judgement, chat, personality, memory, images, crypto, games | **Jakey** | The richer brain: MCP memory, the full tool set, a community-specific persona |
| Warnings, strikes, escalation cases, audit trail, approval queue, dashboard | **Xenobia** | A complete moderation domain model and a working hold-and-approve flow |

The two work as a team through a small REST API that Xenobia exposes on
loopback.

## What happens when Jakey moderates

In a guild listed in `XENOBIA_GUILD_IDS`:

1. Jakey decides what to do.
2. He offers the action to Xenobia, which applies the **approval policy**.
3. If the action is immediate, Jakey applies it and writes it back to
   Xenobia's ledger. If it needs approval, Xenobia files an escalation case,
   an administrator approves it in the dashboard, and **Xenobia** applies it.
4. Either way the action is in `moderation_audit`, so the warning history,
   the escalation triggers and the dashboard all see the same thing.

**Timeouts are applied by Jakey and recorded by Xenobia. Kicks and bans are
filed for administrator approval.** Which actions are gated is a per-guild
setting, not code - see below.

## The ladder: warn first, time out second

The first time Jakey moderates someone who has no warning on record, he
**warns** them instead of timing them out. The next offence escalates to the
timeout. This is the ladder Xenobia already runs on its own.

The warning history lives in Xenobia, so that is where the decision is made:
before a timeout, Jakey asks Xenobia whether the target has a warning. If
they do not, he files one and says so. If they do, the timeout goes through
as usual.

The ladder only applies where Xenobia is reachable:

| Situation | What happens |
|---|---|
| Target has no warning | Warning filed, no timeout. The next one times them out. |
| Target already has a warning | Timeout applied and recorded. |
| Timeout being lifted (duration 0) | Never warns. |
| Guild not in `XENOBIA_GUILD_IDS` | Untouched, Jakey times out directly. |
| Xenobia unreachable | Falls back to timing out directly. Warning into the void would mean the person is never timed out at all. |

Restricting the ladder to Xenobia's guilds is deliberate, not a gap waiting
to be filled. Jakey is in five servers and Xenobia is only in one, so a
second warning store inside Jakey was considered and rejected: it would
duplicate the moderation domain Xenobia owns and leave two different answers
to "has this person been warned?". If the ladder is ever wanted everywhere,
extend Xenobia's coverage instead of forking the ledger.

A warning Jakey files is announced by Xenobia in its admin-only moderation
channel and its audit channel, with the same "⚠️ Member Warned" report a
moderator gets from `/warn`, and the member is DMed the same standing notice
`/warn` sends: their points, their progress toward each threshold, and what
happens next. Jakey does not post or send any of that himself: the ledger
owner owns the notification, so there is one format and one place to look.
The announcement is best-effort - the warning is already written when it
happens, and a channel problem or a closed DM never turns a filed warning
into an error.

## Finding the user

A tagged user is resolved from the message itself. Discord resolves a tag
into a user object when the message arrives, so the snowflake is already in
hand - it is listed in the AI context under **Users Tagged In This Message**.
Use that ID directly.

The member list is not a fallback for this. It is truncated (the gateway
member list sync does not complete for every guild), which is why Jakey used
to say he could not find someone who was standing right there in the
message. `discord_list_guild_members` now takes an optional `query`, which
scans the whole cached roster and puts exact matches first.

## The approval policy

Stored per guild in `server_settings.settings` under `approval_policy`, and
editable from the Xenobia dashboard (**AI & Features → Moderation Approval
Policy**):

```json
{
  "approval_policy": {
    "timeout": { "requires_approval": false, "hold_minutes": 0 },
    "kick":    { "requires_approval": true,  "hold_minutes": 60 },
    "ban":     { "requires_approval": true,  "hold_minutes": 60 }
  }
}
```

Moving timeouts to `requires_approval: true` routes them into the approval
queue. **No deploy, no code change** - the policy is data.

## Guild scoping: the other guilds are untouched

Jakey is in other guilds that have no Xenobia at all. Those guilds are left
exactly as they were:

- no extra round trip, no different outcome, no chance of a Xenobia problem
  reaching them
- `XENOBIA_GUILD_IDS` (default: the primary guild) decides which guilds are
  routed through Xenobia

The same holds for the rest of Jakey: his chat, games, crypto, images and
keyword triggers are unchanged in every guild.

## Failing soft

A Xenobia outage must never take Jake's moderation away.

- **Transport failure** (Xenobia down, unreachable, timed out) → the client
  returns `None` and Jake falls back to his own direct behaviour. This is
  `XENOBIA_FAIL_MODE=open`, the default. `closed` refuses the action
  instead.
- **Rejection** (Xenobia was reached and said no - the target is not in the
  server, the action is not allowed, the case could not be filed) → this is a
  *decision*, not an outage. Jake does **not** act on his own; the tool
  reports the refusal. See `XenobiaRejected` in `utils/xenobia_client.py`.

The distinction matters: failing open on a refusal would let Jake apply an
action Xenobia had just refused.

## The API (Xenobia side)

Loopback only, never reverse-proxied. Every endpoint requires the shared
secret in the `X-API-Key` header.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/moderation/{guild_id}/actions` | Submit an intended action. Returns `{"status": "execute"}` or `{"status": "pending_approval", "case_id": N}` |
| `POST` | `/api/v1/moderation/{guild_id}/actions/record` | Record an action already performed |
| `GET` | `/api/v1/moderation/context/{guild_id}/{user_id}` | Warnings, strikes, 24h points and recent actions |
| `GET` | `/api/v1/moderation/policy/{guild_id}` | The current approval policy |

The authorisation is a constant-time shared-secret comparison, and the
authorized guild comes from configuration rather than from the request, so
knowing a guild ID grants nothing.

## Jakey's side

- `utils/xenobia_client.py` - the async client. Every call fails soft.
- `tools/tool_manager.py` - `discord_timeout_user`, `discord_kick_user` and
  `discord_ban_user` are routed through it in a shared guild. A new
  read-only tool, `discord_user_moderation_context`, returns a user's
  history so the model can judge them with it in hand.
- `config.py` - `XENOBIA_MODERATION_SYNC_ENABLED`, `XENOBIA_API_URL`,
  `XENOBIA_API_SECRET`, `XENOBIA_GUILD_IDS`, `XENOBIA_FAIL_MODE`,
  `XENOBIA_API_TIMEOUT`.

## Jakey's personality is not configurable

The MODERATION section of `config.py`'s `SYSTEM_PROMPT` describes the new
authority model. **Nothing else in the prompt changed.** The personality, the
rules and the lore are exactly as they were, and there is no persona
selector. Jakey stays consistent to who he is.
