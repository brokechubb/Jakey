#!/usr/bin/env python3
"""
Obtain and validate a registered Arta account token for image generation.

WHY THIS EXISTS
---------------
Arta's backend (img-gen-prod.ai-arta.com) started rejecting anonymous Firebase
tokens in mid-June 2026 (HTTP 401, error_code 258). Image generation now needs a
token from a *registered* account (Google sign-in). Email/password sign-up is
disabled on the project, so Google sign-in via the official app/website is the
only programmatic path.

This script does NOT perform the Google OAuth flow itself (it requires a browser
and the project's web key, which is not public). Instead you sign into the Arta
web app once, copy the Firebase refresh token from your browser, and this script:

  1. Exchanges the refresh token for a fresh Firebase ID token.
  2. Confirms it is accepted by the Arta text2image endpoint (no more 401/258).
  3. Writes ARTA_REFRESH_TOKEN to .env so the bot uses it on next start.

HOW TO GET THE REFRESH TOKEN
----------------------------
1. Open https://app.ai-arta.com/ in a browser.
2. Sign in with Google using the account you want (e.g. info@codestats.gg).
3. Open DevTools (F12) -> Application -> IndexedDB ->
   firebaseLocalStorageDb -> objectStore -> firebaseLocalStorageDbKey.
   The JSON has "stsTokenManager": { "refreshToken": "<LONG_STRING>" }.
   Copy the refreshToken value.
4. Run:  python scripts/get_arta_token.py
   and paste it when prompted (or use --refresh-token <TOKEN>).

USAGE
-----
  python scripts/get_arta_token.py                      # interactive prompt
  python scripts/get_arta_token.py --refresh-token XYZ  # non-interactive
  python scripts/get_arta_token.py --check              # validate current .env token
"""

import argparse
import os
import re
import sys

# Allow running from repo root without install.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv()

FIREBASE_API_KEY = os.getenv("ARTA_API_KEY", "")
REFRESH_URL = "https://securetoken.googleapis.com/v1/token"
TEXT2IMAGE_URL = "https://img-gen-prod.ai-arta.com/api/v1/text2image"
ENV_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
)


def _fail(msg: str, code: int = 1) -> None:
    print(f"\n✗ {msg}")
    sys.exit(code)


def exchange_refresh_token(refresh_token: str) -> dict:
    """Exchange a Firebase refresh token for fresh ID token + claims."""
    if not FIREBASE_API_KEY:
        _fail("ARTA_API_KEY is not set in .env")
    # The Android API key requires Android attestation headers or Firebase
    # returns 403 API_KEY_ANDROID_APP_BLOCKED.
    android_headers = {
        "X-Android-Cert": "ADC09FCA89A2CE4D0D139031A2A587FA87EE4155",
        "X-Android-Package": (
            "ai.generated.art.maker.image.picture.photo.generator.painting"
        ),
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 15;)",
    }
    r = requests.post(
        REFRESH_URL,
        params={"key": FIREBASE_API_KEY},
        data={"grant_type": "refresh_token", "refresh_token": refresh_token},
        headers=android_headers,
        timeout=15,
    )
    if r.status_code != 200:
        _fail(
            f"Refresh token rejected by Firebase ({r.status_code}): {r.text[:200]}"
        )
    return r.json()


def decode_jwt_payload(id_token: str) -> dict:
    import base64
    import json

    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def test_generation(id_token: str) -> bool:
    """Submit a tiny generation request to confirm the token is accepted."""
    data = {
        "prompt": "a small red apple",
        "negative_prompt": "",
        "style": "Flux",
        "images_num": "1",
        "cfg_scale": "7",
        "steps": "40",
        "aspect_ratio": "1:1",
    }
    headers = {
        "Authorization": id_token,
        "User-Agent": "AiArt/4.18.6 okHttp/4.12.0 Android R",
    }
    r = requests.post(TEXT2IMAGE_URL, headers=headers, data=data, timeout=30)
    if r.status_code == 200 and r.json().get("record_id"):
        print("✓ Arta accepted the token and queued a test image.")
        return True
    # 401/258 = anonymous-style token still rejected
    print(f"✗ Arta rejected the token: HTTP {r.status_code} {r.text[:200]}")
    return False


def write_env(refresh_token: str) -> None:
    """Persist ARTA_REFRESH_TOKEN into .env (update or append)."""
    if not os.path.exists(ENV_PATH):
        with open(ENV_PATH, "w") as f:
            f.write(f"ARTA_REFRESH_TOKEN={refresh_token}\n")
        return

    with open(ENV_PATH, "r") as f:
        contents = f.read()

    pattern = re.compile(r"^ARTA_REFRESH_TOKEN\s*=.*$", re.MULTILINE)
    if pattern.search(contents):
        new_contents = pattern.sub(
            f"ARTA_REFRESH_TOKEN={refresh_token}", contents
        )
    else:
        sep = "\n" if contents and not contents.endswith("\n") else ""
        new_contents = contents + sep + f"ARTA_REFRESH_TOKEN={refresh_token}\n"

    with open(ENV_PATH, "w") as f:
        f.write(new_contents)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--refresh-token", help="Firebase refresh token to validate/save")
    ap.add_argument(
        "--check",
        action="store_true",
        help="Only validate the token already stored in .env",
    )
    ap.add_argument("--no-save", action="store_true", help="Validate but do not write .env")
    args = ap.parse_args()

    refresh_token = args.refresh_token or os.getenv("ARTA_REFRESH_TOKEN", "").strip()

    if args.check:
        if not refresh_token:
            _fail("No ARTA_REFRESH_TOKEN set in .env to check.")
    elif not refresh_token:
        print(
            "Paste the Firebase refresh token from app.ai-arta.com DevTools\n"
            "(IndexedDB -> firebaseLocalStorageDb -> stsTokenManager.refreshToken)."
        )
        refresh_token = input("refresh token> ").strip()
        if not refresh_token:
            _fail("No token provided.")

    print("\nExchanging refresh token for a Firebase ID token...")
    data = exchange_refresh_token(refresh_token)
    id_token = data.get("id_token")
    if not id_token:
        _fail("Firebase did not return an id_token.")

    claims = decode_jwt_payload(id_token)
    provider = claims.get("firebase", {}).get("sign_in_provider", "?")
    print(f"✓ Token issued. sign_in_provider = {provider}")

    print("\nValidating against the Arta image endpoint...")
    if not test_generation(id_token):
        if provider == "anonymous":
            print(
                "  This is an anonymous token, which Arta rejects. You must sign\n"
                "  in with a Google account at https://app.ai-arta.com/ and use\n"
                "  THAT refresh token (sign_in_provider should be 'google.com')."
            )
        else:
            print(
                "  Token was rejected even though it is a registered account.\n"
                "  Arta may have changed again; check the bot logs for details."
            )
        sys.exit(1)

    # Rotate refresh token if Firebase returned a new one.
    final_refresh = data.get("refresh_token") or refresh_token

    if args.no_save or args.check:
        print(f"\n✓ Token is valid and working. (refresh token preserved)")
    else:
        write_env(final_refresh)
        print(f"\n✓ Saved ARTA_REFRESH_TOKEN to {ENV_PATH}")
        print("Restart the bot for image generation to use the registered account.")

    print(
        "\nNext: the bot's ai/arta.py will now auto-refresh this token hourly."
    )


if __name__ == "__main__":
    main()
