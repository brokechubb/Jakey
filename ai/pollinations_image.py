"""Pollinations image generation client.

Free, no-auth image generation via https://image.pollinations.ai/prompt/{prompt}.
The endpoint returns the generated image bytes directly (image/jpeg), so we
generate locally into a temp file and return a file:// path the bot can upload.

This replaces the Arta JWT-based client whose tokens expired and could not be
refreshed. Arta is retained as an optional secondary provider when configured.
"""

import os
import tempfile
import time
import urllib.parse
from typing import List, Optional

import requests

from utils.logging_config import get_logger

logger = get_logger(__name__)

# Default model. `flux` is broadly available; `turbo` is faster but lower quality.
DEFAULT_MODEL = "flux"

# Pollinations reports a 15s anonymous rate limit. We add a small safety margin.
_MIN_REQUEST_INTERVAL = 2.0


class PollinationsImageAPI:
    """Client for the Pollinations image API (image.pollinations.ai)."""

    BASE_URL = "https://image.pollinations.ai/prompt"

    # Models known to work without an account. The /models endpoint is
    # unreliable, so this is a curated allow-list rather than a live fetch.
    MODELS = ["flux", "turbo", "sana"]

    def __init__(self):
        from config import (
            POLLINATIONS_IMAGE_ENABLED,
            POLLINATIONS_IMAGE_MODEL,
            POLLINATIONS_IMAGE_NOLOGO,
        )

        self.enabled = POLLINATIONS_IMAGE_ENABLED
        self.default_model = POLLINATIONS_IMAGE_MODEL
        self.nologo = POLLINATIONS_IMAGE_NOLOGO
        self._last_request_time = 0.0

    def _wait_rate_limit(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < _MIN_REQUEST_INTERVAL:
            time.sleep(_MIN_REQUEST_INTERVAL - elapsed)
        self._last_request_time = time.time()

    def generate_image(
        self,
        prompt: str,
        model: str = DEFAULT_MODEL,
        width: int = 1024,
        height: int = 1024,
        seed: Optional[int] = None,
        nologo: Optional[bool] = None,
        enhance: bool = False,
    ) -> Optional[str]:
        """Generate an image and return a local file path to the downloaded JPEG.

        Returns None on failure (caller surfaces the error).
        """
        if not self.enabled:
            logger.warning("Pollinations image generation is disabled")
            return None

        if model not in self.MODELS:
            logger.warning(
                "Unknown Pollinations model '%s', falling back to '%s'",
                model,
                self.default_model,
            )
            model = self.default_model

        if nologo is None:
            nologo = self.nologo

        params = {
            "model": model,
            "width": str(width),
            "height": str(height),
            "nologo": "true" if nologo else "false",
            "enhance": "true" if enhance else "false",
        }
        if seed is not None:
            params["seed"] = str(seed)

        encoded_prompt = urllib.parse.quote(prompt, safe="")
        url = f"{self.BASE_URL}/{encoded_prompt}"

        try:
            self._wait_rate_limit()
            logger.info(
                "Pollinations image request: model=%s %dx%d prompt=%r",
                model,
                width,
                height,
                prompt[:120],
            )
            resp = requests.get(
                url,
                params=params,
                timeout=120,
                headers={"accept": "image/*"},
            )
            if resp.status_code != 200:
                logger.error(
                    "Pollinations image failed: HTTP %s | %s",
                    resp.status_code,
                    resp.text[:200],
                )
                return None

            content_type = resp.headers.get("content-type", "")
            if not content_type.startswith("image/"):
                logger.error(
                    "Pollinations returned non-image content-type: %s | body=%s",
                    content_type,
                    resp.text[:200],
                )
                return None

            suffix = ".jpg"
            if "png" in content_type:
                suffix = ".png"
            elif "webp" in content_type:
                suffix = ".webp"

            tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            tmp.write(resp.content)
            tmp.close()
            logger.info(
                "Pollinations image saved: %s (%d bytes)",
                tmp.name,
                len(resp.content),
            )
            return f"IMAGE_FILE:{tmp.name}"
        except requests.exceptions.RequestException as e:
            logger.error("Pollinations image request error: %s", e)
            return None
        except Exception as e:
            logger.error("Unexpected Pollinations image error: %s", e)
            return None

    def get_available_models(self) -> List[str]:
        return self.MODELS.copy()


pollinations_image_api = PollinationsImageAPI()