# Airdrop Claiming — REMOVED

## Status

The automated airdrop claiming system has been **removed**. It depended
entirely on the tip.cc Discord bot, which is no longer in production.

## What it did

The old system watched for `$airdrop`, `$triviadrop`, `$mathdrop`,
`$phrasedrop` and `$redpacket` chat commands, waited for the tip.cc bot to
reply with an embed, then:

- clicked the "enter" button on airdrop drops
- typed the answer for phrase drops
- solved and typed the answer for math drops
- looked up and clicked the right answer for trivia drops
- claimed red packets

## What was removed

- `utils/jakey_airdrop.py` — a standalone drop-sniper self-bot. It was never
  imported by the main bot and still contained a placeholder
  `client.run("YOUR_TOKEN_HERE")` call.
- `process_airdrop_command()` and its helpers (`typing_delay`,
  `safe_eval_math`, `maybe_delay`, `_extract_drop_value`,
  `_try_random_trivia_button`) in `bot/client.py`.
- The `$airdrop`/`$triviadrop`/... detection block in `on_message`.
- The `AIRDROP_*` environment variables still exist in `config.py` and are
  harmless, but nothing reads them for drop-sniping any more.

## What replaced it

Airdrops are now created and claimed through the FatTips API, driven by the
AI tools rather than by sniffing a chat bot:

- `fattips_create_airdrop` — create an airdrop
- `fattips_claim_airdrop` — claim an airdrop
- `fattips_list_airdrops` — list airdrops
- `fattips_create_rain` — drop to multiple winners at once

Admins can see the current state with `%airdropstatus`.

See [`FATTIPS_API.md`](FATTIPS_API.md) for details.
