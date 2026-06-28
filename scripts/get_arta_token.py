#!/usr/bin/env python3
"""
Register/refresh Arta credentials for image generation (web API).

Arta's old anonymous API is dead; the web API (api.ai-arta.com) needs a
registered-account JWT. Email login sends an OTP code, and completing the
verify step returns a short-lived access JWT (~30 min) AND sets an HTTP-only
refresh cookie. This script captures both so the bot can auto-refresh.

USAGE
-----
  python scripts/get_arta_token.py                                # interactive
  python scripts/get_arta_token.py --email thechubb16@gmail.com
  python scripts/get_arta_token.py --check                       # validate .env creds
  python scripts/get_arta_token.py --jwt <JWT> --no-otp          # save a captured JWT
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv()

BASE = "https://api.ai-arta.com/v1"
WEB_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "origin": "https://app.ai-arta.com",
    "referer": "https://app.ai-arta.com/",
}
ENV_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
)


def _fail(msg: str, code: int = 1) -> None:
    print(f"\n[x] {msg}")
    sys.exit(code)


def trigger_login(email: str, password: str) -> None:
    r = requests.post(
        f"{BASE}/email/login",
        headers={**WEB_HEADERS, "content-type": "application/x-www-form-urlencoded"},
        data={"email": email, "password": password},
        timeout=15,
    )
    if r.status_code != 200:
        _fail(f"Login trigger failed: HTTP {r.status_code} {r.text[:200]}")
    print(f"[+] OTP code sent to {email} (status: {r.json().get('status')})")


def verify_code(email: str, code: str) -> dict:
    """Complete OTP verification. Returns dict with token + refresh cookie."""
    r = requests.post(
        f"{BASE}/email/verify",
        headers={**WEB_HEADERS, "content-type": "application/x-www-form-urlencoded"},
        data={"email": email, "code": code},
        timeout=15,
    )
    if r.status_code != 200:
        _fail(f"Verify failed: HTTP {r.status_code} {r.text[:200]}")

    data = r.json() if r.text else {}
    # Access token may be under various keys.
    token = (
        data.get("access_token")
        or data.get("token")
        or data.get("id_token")
        or data.get("jwt")
    )
    # Capture the refresh cookie (HTTP-only, set via Set-Cookie on verify).
    refresh_cookie = ""
    set_cookie = r.headers.get("set-cookie", "")
    if set_cookie:
        # Keep only name=value pairs (drop attributes), joined as a Cookie header.
        pairs = []
        for part in set_cookie.split(","):
            m = re.match(r"\s*([A-Za-z0-9_\-\.]+)=([^;]+)", part)
            if m:
                pairs.append(f"{m.group(1)}={m.group(2)}")
        refresh_cookie = "; ".join(pairs)

    return {"token": token, "refresh_cookie": refresh_cookie, "raw": data}


def test_generation(jwt: str) -> bool:
    fields = {
        "prompt": "a small red apple",
        "negative_prompt": "",
        "strength": "0.9",
        "style": "Flux",
        "model": "generation_model_flux_2",
        "aspect_ratio": "1:1",
        "images_num": "1",
    }
    files = {k: (None, v) for k, v in fields.items()}
    r = requests.post(
        f"{BASE}/generation/t2i",
        headers={**WEB_HEADERS, "authorization": jwt},
        files=files,
        timeout=30,
    )
    if r.status_code == 200 and r.json().get("record_id"):
        print(f"[+] Generation accepted ({r.json().get('credits')} credits left).")
        return True
    print(f"[x] Generation rejected: HTTP {r.status_code} {r.text[:200]}")
    return False


def write_env(jwt: str, refresh_cookie: str) -> None:
    if not os.path.exists(ENV_PATH):
        with open(ENV_PATH, "w") as f:
            f.write(f"ARTA_JWT={jwt}\nARTA_REFRESH_COOKIE={refresh_cookie}\n")
        return
    with open(ENV_PATH) as f:
        contents = f.read()
    updates = {"ARTA_JWT": jwt, "ARTA_REFRESH_COOKIE": refresh_cookie}
    new = contents
    for key, val in updates.items():
        pat = re.compile(rf"^{re.escape(key)}\s*=.*$", re.MULTILINE)
        if pat.search(new):
            new = pat.sub(f"{key}={val}", new)
        else:
            sep = "\n" if new and not new.endswith("\n") else ""
            new += sep + f"{key}={val}\n"
    with open(ENV_PATH, "w") as f:
        f.write(new)


def main() -> None:
    ap = argparse.ArgumentParser(description="Obtain Arta web-API credentials.")
    ap.add_argument("--email", default="thechubb16@gmail.com")
    ap.add_argument("--password", default="JakeySelfBot2026!")
    ap.add_argument("--code", help="OTP code from email (skip interactive prompt)")
    ap.add_argument("--jwt", help="Save a pre-captured access JWT directly")
    ap.add_argument("--no-otp", action="store_true", help="Skip OTP (use --jwt)")
    ap.add_argument("--check", action="store_true", help="Validate existing .env creds")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()

    if args.check:
        jwt = os.getenv("ARTA_JWT", "").strip()
        if not jwt:
            _fail("No ARTA_JWT in .env to check.")
        print("Validating existing ARTA_JWT against the generation endpoint...")
        ok = test_generation(jwt)
        sys.exit(0 if ok else 1)

    if args.jwt:
        jwt = args.jwt
    else:
        print(f"Triggering OTP login for {args.email}...")
        trigger_login(args.email, args.password)
        code = args.code or input("\nEnter the OTP code from your email: ").strip()
        if not code:
            _fail("No code provided.")
        result = verify_code(args.email, code)
        jwt = result["token"]
        refresh_cookie = result["refresh_cookie"]
        print(f"[+] Verify OK. token? {bool(jwt)}  refresh_cookie? {bool(refresh_cookie)}")
        if not jwt and result["raw"]:
            print(f"    raw response: {str(result['raw'])[:200]}")
        if not refresh_cookie:
            print("[!] No refresh cookie in verify response (refresh may not work).")

    print("\nValidating against the generation endpoint...")
    if not test_generation(jwt):
        _fail("Token did not work for generation.", 1)

    refresh_cookie = locals().get("refresh_cookie") or os.getenv("ARTA_REFRESH_COOKIE", "").strip()
    if args.no_save:
        print("\n[+] Token works. (not saved)")
    else:
        write_env(jwt, refresh_cookie)
        print(f"\n[+] Saved ARTA_JWT (+ refresh cookie) to {ENV_PATH}")
        print("    Restart the bot to use the new credentials.")


if __name__ == "__main__":
    main()
