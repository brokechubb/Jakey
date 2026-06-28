import base64
import json
import re
import time
from typing import List, Optional

import requests

from utils.logging_config import get_logger

logger = get_logger(__name__)

# Refresh the JWT a little before it actually expires.
_TOKEN_REFRESH_MARGIN = 60  # seconds


def _jwt_exp(token: str) -> float:
    """Extract the `exp` claim from a JWT (epoch seconds). 0 if unparseable."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload)).get("exp", 0))
    except Exception:
        return 0.0


class ArtaAPI:
    """Client for the Arta web API (api.ai-arta.com).

    Note: Arta's old mobile/anonymous endpoint (img-gen-prod.ai-arta.com) was
    deprecated in mid-2026 (anonymous Firebase tokens are rejected with 401 /
    error_code 258). The web API at api.ai-arta.com is the supported path and
    requires a registered-account JWT.
    """

    BASE_URL = "https://api.ai-arta.com/v1"
    # Default generation model used by the web client.
    DEFAULT_MODEL = "generation_model_flux_2"

    def __init__(self):
        from config import ARTA_JWT, ARTA_REFRESH_COOKIE

        self._static_jwt = ARTA_JWT or None
        self._refresh_cookie = ARTA_REFRESH_COOKIE or None

        # Cached access JWT + expiry (epoch seconds).
        self._cached_jwt: Optional[str] = None
        self._cached_jwt_exp: float = 0.0

        # Artistic styles supported by the web client (style -> model preset).
        self.styles = [
            "3D Logo", "3D Logo 2", "3d Render Style",
            "Abstract Logo", "Abstract Logo 2",
            "Anime tattoo", "Arcane Style",
            "Biomech", "Black Ink",
            "Chicano", "Christmas Doll Nano Style",
            "Christmas Postcard Nano Style", "Christmas Poster Nano Style",
            "Cinematic Filmstill Style", "Clay Style", "Coloring Book Style",
            "Combination Logo", "Combination Logo 2",
            "Crochet Amigurumi Style", "Cute Cartoon Style",
            "Death metal", "Devil Maycry Style", "Doll Nano Style", "Dotwork",
            "Elegant Logo", "Elegant Logo 2",
            "Emblem Logo", "Emblem Logo 2", "Embroidery tattoo", "Emoji Style",
            "Epic Logo", "Epic Logo 2",
            "F Dev", "F Pro",
            "F2 Analog Style", "F2 Klein 4B", "F2 Klein 9B",
            "F2 Logos Style", "F2 Pro", "F2 Turbo",
            "Film Grain Style", "Flame design", "Flux",
            "Futuristic Logo", "Futuristic Logo 2",
            "GPT4o", "GPT4o Ghibli",
            "Geometric Logo", "Geometric Logo 2",
            "Ghost Mannequin Style", "Gradient Logo", "Gradient Logo 2",
            "Graffiti", "Grunge Logo", "Grunge Logo 2",
            "Hand-drawn Logo", "Hand-drawn Logo 2", "High GPT4o", "Hunyuan Style",
            "Icons Style", "Isometric Flux Style",
            "Japanese_2",
            "Kawaii",
            "Low Poly",
            "Mascots Logo", "Mascots Logo 2", "Medieval",
            "Memes Style", "Mikkoph Style", "Mini tattoo",
            "Minimalistic Logo", "Minimalistic Logo 2",
            "Monogram Logo", "Monogram Logo 2",
            "Nano Banana 2 Style", "Nano Banana Pro Style", "Nano Banana Style",
            "Neo-traditional", "New School",
            "Old School", "Old school colored",
            "On limbs black", "On limbs color",
            "Phone Case Style", "Polaroid Style",
            "Postcard Nano Style", "Poster Nano Style", "Professional",
            "Random Text", "Realistic tattoo", "Red and Black", "RevAnimated",
            "Seedream Test", "Snapchat Style", "Stickers Style",
            "Studio Ghibli Style", "Surrealism",
            "Trash Polka",
            "Vincent Van Gogh",
            "Watercolor",
        ]

        self.ratios = [
            "1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "9:21", "21:9",
        ]

    # ------------------------------------------------------------------ auth

    def _refresh_jwt(self) -> Optional[str]:
        """Exchange the refresh cookie for a fresh access JWT.

        The web client calls POST /v1/token/refresh with an empty body and
        `withCredentials` (cookies); it returns {"access_token": "..."}.
        """
        if not self._refresh_cookie:
            return None
        try:
            headers = {
                "accept": "application/json, text/plain, */*",
                "origin": "https://app.ai-arta.com",
                "referer": "https://app.ai-arta.com/",
                "cookie": self._refresh_cookie,
            }
            # Send the current (possibly expired) JWT too; the web client's
            # axios interceptor attaches it to every request.
            if self._cached_jwt:
                headers["authorization"] = self._cached_jwt

            resp = requests.post(
                f"{self.BASE_URL}/token/refresh",
                headers=headers,
                json={},
                timeout=30,
            )
            if resp.status_code != 200:
                logger.error(
                    "Arta token refresh failed: HTTP %s %s",
                    resp.status_code,
                    resp.text[:200],
                )
                return None
            token = resp.json().get("access_token")
            if not token:
                logger.error("Arta token refresh returned no access_token")
                return None
            self._set_cached_jwt(token)
            logger.info("Refreshed Arta access JWT via refresh cookie")
            return token
        except Exception as e:
            logger.error(f"Error refreshing Arta JWT: {e}")
            return None

    def _set_cached_jwt(self, token: str) -> None:
        self._cached_jwt = token
        exp = _jwt_exp(token)
        self._cached_jwt_exp = exp if exp else (time.time() + 1800)

    def _get_jwt(self) -> Optional[str]:
        """Resolve a valid access JWT, refreshing when possible."""
        if (
            self._cached_jwt
            and self._cached_jwt_exp - time.time() > _TOKEN_REFRESH_MARGIN
        ):
            return self._cached_jwt

        if self._refresh_cookie:
            token = self._refresh_jwt()
            if token:
                return token

        if self._static_jwt:
            self._set_cached_jwt(self._static_jwt)
            return self._static_jwt

        logger.error(
            "No Arta credentials configured. Set ARTA_JWT (access token) or "
            "ARTA_REFRESH_COOKIE (from scripts/get_arta_token.py) in .env."
        )
        return None

    # ------------------------------------------------------------- generation

    def generate_image(
        self,
        prompt: str,
        style: str = "Flux",
        ratio: str = "1:1",
        negative_prompt: str = "",
        count: str = "1",
        steps: str = "40",
        model: str = DEFAULT_MODEL,
    ) -> Optional[str]:
        """Generate an image and return its URL."""
        try:
            sanitized_prompt = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", prompt)
            sanitized_prompt = re.sub(r"\s+", " ", sanitized_prompt).strip()
            if sanitized_prompt != prompt:
                logger.info(f"Sanitized prompt: '{prompt}' -> '{sanitized_prompt}'")

            jwt = self._get_jwt()
            if not jwt:
                return None

            if style not in self.styles:
                logger.warning(f"Invalid style '{style}', using default 'Flux'")
                style = "Flux"
            if ratio not in self.ratios:
                logger.warning(f"Invalid ratio '{ratio}', using default '1:1'")
                ratio = "1:1"

            headers = {
                "authorization": jwt,
                "accept": "application/json, text/plain, */*",
                "origin": "https://app.ai-arta.com",
                "referer": "https://app.ai-arta.com/",
            }
            # Multipart form data (matches the web client).
            fields = {
                "prompt": sanitized_prompt,
                "negative_prompt": negative_prompt,
                "strength": "0.9",
                "style": style,
                "model": model,
                "aspect_ratio": ratio,
                "images_num": count,
            }
            files = {k: (None, str(v)) for k, v in fields.items()}

            resp = requests.post(
                f"{self.BASE_URL}/generation/t2i",
                headers=headers,
                files=files,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

            record_id = data.get("record_id")
            if not record_id:
                logger.error(f"No record_id in generation response: {data}")
                return None

            credits = data.get("credits")
            if credits is not None:
                logger.info(
                    f"Arta generation queued (record_id={record_id}, "
                    f"credits remaining={credits})"
                )
            else:
                logger.info(f"Arta generation queued (record_id={record_id})")

            return self._poll_for_image(record_id, jwt)

        except requests.exceptions.RequestException as e:
            body = ""
            if e.response is not None:
                try:
                    body = e.response.text[:500]
                except Exception:
                    pass
            logger.error(f"Error generating image: {e} | Response: {body}")
            if e.response is not None and e.response.status_code == 401:
                logger.error(
                    "Arta rejected the JWT (401). The token is missing/expired. "
                    "Re-run scripts/get_arta_token.py to refresh credentials."
                )
            return None
        except Exception as e:
            logger.error(f"Unexpected error generating image: {e}")
            return None

    def _poll_for_image(self, record_id: str, jwt: str) -> Optional[str]:
        """Poll /generation/get_orders until the record completes."""
        headers = {
            "authorization": jwt,
            "accept": "application/json, text/plain, */*",
            "origin": "https://app.ai-arta.com",
            "referer": "https://app.ai-arta.com/",
        }
        url = f"{self.BASE_URL}/generation/get_orders"

        max_wait = 300
        interval = 5
        deadline = time.time() + max_wait

        while time.time() < deadline:
            try:
                resp = requests.get(url, headers=headers, timeout=15)
                resp.raise_for_status()
                orders = resp.json().get("orders", [])
                for order in orders:
                    if order.get("generation_id") != record_id:
                        continue
                    status = (order.get("order_status") or "").upper()
                    if status == "DONE":
                        result = order.get("order_result") or []
                        if result and result[0].get("url"):
                            return result[0]["url"]
                        logger.error("Order DONE but no image URL in result")
                        return None
                    if status in ("FAILED", "ERROR"):
                        logger.error(f"Arta generation failed: {status}")
                        return None
                    logger.info(f"Arta generation status: {status}, waiting...")
                    break
                time.sleep(interval)
            except requests.exceptions.RequestException as e:
                logger.error(f"Error polling Arta order status: {e}")
                time.sleep(interval)
            except Exception as e:
                logger.error(f"Unexpected error polling Arta order: {e}")
                time.sleep(interval)

        logger.error("Arta image generation timed out")
        return None

    # ----------------------------------------------------------------- misc

    def get_available_styles(self) -> List[str]:
        return self.styles.copy()

    def get_available_ratios(self) -> List[str]:
        return self.ratios.copy()


# Global Arta API instance
arta_api = ArtaAPI()
