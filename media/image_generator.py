import importlib
from typing import List, Optional

try:
    pollinations_module = importlib.import_module("ai.pollinations_image")
    pollinations_image_api = getattr(
        pollinations_module, "pollinations_image_api", None
    )
except ImportError:
    pollinations_image_api = None


class ImageGenerator:
    """Image generation facade backed by Pollinations.

    Pollinations is free and requires no auth. generate_image() returns a
    string of the form "IMAGE_FILE:/tmp/xxx.png" on success, or "Error: ..."
    on failure. Callers track the IMAGE_FILE: prefix to send the file as a
    Discord attachment (mirroring the generate_audio flow).
    """

    def __init__(self):
        self.pollinations = pollinations_image_api

    def generate_image(
        self,
        prompt: str,
        model: str = "Flux",
        width: int = 1024,
        height: int = 1024,
        seed: Optional[int] = None,
        nologo: bool = True,
    ) -> str:
        """Generate an image.

        Returns:
            "IMAGE_FILE:/tmp/..." on success (caller sends as attachment),
            "Error: ..." on failure.
        """
        try:
            if self.pollinations is None or not hasattr(
                self.pollinations, "generate_image"
            ):
                return "Error: Pollinations image backend unavailable"

            model_name = self._map_style_to_pollinations_model(model)
            result = self.pollinations.generate_image(
                prompt=prompt,
                model=model_name,
                width=width,
                height=height,
                seed=seed,
                nologo=nologo,
            )
            if result:
                return result
            return "Error: Failed to generate image - API returned no image"
        except Exception as e:
            return f"Error: Failed to generate image - {str(e)}"

    def _map_style_to_pollinations_model(self, style: str) -> str:
        """Map a 'style' label (or raw model name) to a Pollinations model."""
        if not style:
            return "flux"
        s = style.lower().strip()
        if s in ("flux", "turbo", "sana"):
            return s
        # Fast/low-quality styles -> turbo; everything else -> flux (default)
        if "turbo" in s or "fast" in s or "snapchat" in s:
            return "turbo"
        return "flux"

    def get_available_models(self) -> List[str]:
        """Get list of available image models."""
        if self.pollinations is not None and hasattr(
            self.pollinations, "get_available_models"
        ):
            return self.pollinations.get_available_models()
        return ["flux", "turbo", "sana"]


image_generator = ImageGenerator()