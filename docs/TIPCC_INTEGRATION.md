# tip.cc Integration — REMOVED

## Status

The tip.cc integration has been **removed**. tip.cc is no longer in production
and its Discord bot stopped responding (Jakey's last tip.cc activity was
2026-07-17, and every log entry from 2026-06-18 onward was a
`Timeout waiting for tip.cc message` warning).

## What was removed

- `utils/tipcc_manager.py` — the tip.cc client. It worked by posting plain
  chat commands (`$tip`, `$airdrop`, `$bals top`) and scraping the replies of
  the tip.cc Discord bot (`617037497574359050`).
- `utils/jakey_airdrop.py` — a standalone drop-sniper self-bot. It was never
  imported by the main bot and still had a placeholder
  `client.run("YOUR_TOKEN_HERE")` call.
- The tip.cc message listener in `bot/client.py` (`on_message`).
- The tip.cc drop-sniper (`process_airdrop_command` and its helpers).
- The AI tools `tip_user` and `check_balance` in `tools/tool_manager.py` —
  both only formatted tip.cc command strings for the user to run manually.
- The commands `%tip`, `%airdrop` and `%confirm` (all tip.cc-only).
- The `tipcc_balances` / `tipcc_transactions` writers. The tables still exist
  in the database for historical records and can be cleared with `%clearstats`.

## What replaced it

FatTips — an HTTP API for on-chain tipping (`utils/fattips_manager.py`).

| Before (tip.cc) | After (FatTips) |
| --- | --- |
| `%tip` | `fattips_send_tip` tool (ask Jakey in chat) |
| `%airdrop` | `fattips_create_airdrop` tool (ask Jakey in chat) |
| `%bal` / `%bals` | FatTips-backed: wallet balance + top tippers |
| `%transactions` | FatTips-backed: FatTips transaction history |
| `%tipstats` | FatTips-backed: tips sent/received, airdrops created |
| `%airdropstatus` | FatTips-backed: recent airdrops |
| `%confirm` | Removed (no equivalent needed) |

FatTips also powers trivia tips (see `TRIVIA_TIP_ENABLED`) and exposes 14
`fattips_*` tools to the AI.

## Configuration

```bash
FATTIPS_ENABLED=true
FATTIPS_API_KEY=your_api_key_from_fattips_dashboard
FATTIPS_API_URL=http://localhost:3001
FATTIPS_JAKEY_DISCORD_ID=your_discord_user_id
```

See [`FATTIPS_API.md`](FATTIPS_API.md) for the full API reference.
