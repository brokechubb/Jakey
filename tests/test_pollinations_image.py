#!/usr/bin/env python3
"""Tests for the Pollinations image generation client and ImageGenerator facade.

Mocks the network layer so tests run without hitting the Pollinations API.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class TestPollinationsImageAPI(unittest.TestCase):
    """Tests for ai/pollinations_image.PollinationsImageAPI."""

    def _make_api(self):
        from ai.pollinations_image import PollinationsImageAPI

        return PollinationsImageAPI()

    def test_generate_image_returns_image_file_prefix_on_success(self):
        api = self._make_api()
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.headers = {"content-type": "image/jpeg"}
        fake_resp.content = b"\xff\xd8\xff\xe0fake-jpeg-bytes"
        with patch("ai.pollinations_image.requests.get", return_value=fake_resp):
            result = api.generate_image("a cat", model="flux", width=512, height=512)
        self.assertTrue(result.startswith("IMAGE_FILE:"))
        path = result[len("IMAGE_FILE:"):]
        self.assertTrue(os.path.exists(path))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"\xff\xd8\xff\xe0fake-jpeg-bytes")
        os.unlink(path)

    def test_generate_image_returns_none_on_http_error(self):
        api = self._make_api()
        fake_resp = MagicMock()
        fake_resp.status_code = 500
        fake_resp.text = "server error"
        with patch("ai.pollinations_image.requests.get", return_value=fake_resp):
            self.assertIsNone(api.generate_image("a cat"))

    def test_generate_image_returns_none_on_non_image_content_type(self):
        api = self._make_api()
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.headers = {"content-type": "text/html"}
        fake_resp.text = "<html>nope</html>"
        with patch("ai.pollinations_image.requests.get", return_value=fake_resp):
            self.assertIsNone(api.generate_image("a cat"))

    def test_unknown_model_falls_back_to_default(self):
        api = self._make_api()
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.headers = {"content-type": "image/jpeg"}
        fake_resp.content = b"img"
        captured = {}

        def fake_get(url, params=None, **kw):
            captured["model"] = params.get("model")
            return fake_resp

        with patch("ai.pollinations_image.requests.get", side_effect=fake_get):
            api.generate_image("a cat", model="nonexistent-model")
        self.assertEqual(captured["model"], api.default_model)

    def test_disabled_api_returns_none(self):
        api = self._make_api()
        api.enabled = False
        self.assertIsNone(api.generate_image("a cat"))

    def test_get_available_models_returns_list(self):
        api = self._make_api()
        models = api.get_available_models()
        self.assertIsInstance(models, list)
        self.assertIn("flux", models)


class TestImageGeneratorFacade(unittest.TestCase):
    """Tests for media/image_generator.ImageGenerator."""

    def test_success_returns_image_file_string(self):
        from media.image_generator import ImageGenerator

        gen = ImageGenerator()
        gen.pollinations = MagicMock()
        gen.pollinations.generate_image.return_value = "IMAGE_FILE:/tmp/x.jpg"
        result = gen.generate_image("a cat", model="Flux", width=512, height=512)
        self.assertEqual(result, "IMAGE_FILE:/tmp/x.jpg")

    def test_failure_returns_error_string(self):
        from media.image_generator import ImageGenerator

        gen = ImageGenerator()
        gen.pollinations = MagicMock()
        gen.pollinations.generate_image.return_value = None
        result = gen.generate_image("a cat", model="Flux", width=512, height=512)
        self.assertTrue(result.startswith("Error:"))

    def test_no_backend_returns_error(self):
        from media.image_generator import ImageGenerator

        gen = ImageGenerator()
        gen.pollinations = None
        result = gen.generate_image("a cat")
        self.assertTrue(result.startswith("Error:"))

    def test_style_mapping(self):
        from media.image_generator import ImageGenerator

        gen = ImageGenerator()
        gen.pollinations = MagicMock()
        gen.pollinations.generate_image.return_value = "IMAGE_FILE:/tmp/x.jpg"
        gen.generate_image("a", model="Cinematic Filmstill Style")
        # First positional/keyword is model
        call_kwargs = gen.pollinations.generate_image.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "flux")

    def test_turbo_style_maps_to_turbo(self):
        from media.image_generator import ImageGenerator

        gen = ImageGenerator()
        gen.pollinations = MagicMock()
        gen.pollinations.generate_image.return_value = "IMAGE_FILE:/tmp/x.jpg"
        gen.generate_image("a", model="Snapchat Style")
        self.assertEqual(
            gen.pollinations.generate_image.call_args.kwargs["model"], "turbo"
        )

    def test_get_available_models_without_backend(self):
        from media.image_generator import ImageGenerator

        gen = ImageGenerator()
        gen.pollinations = None
        models = gen.get_available_models()
        self.assertIn("flux", models)


class TestGenerateImageToolResult(unittest.TestCase):
    """Tests for tool_manager.generate_image return contract."""

    def test_returns_image_file_prefix_on_success(self):
        from tools.tool_manager import ToolManager

        tm = ToolManager()
        with patch("media.image_generator.image_generator.generate_image") as mock_gen:
            mock_gen.return_value = "IMAGE_FILE:/tmp/x.jpg"
            result = tm.generate_image(prompt="a cat", style="flux", ratio="1:1")
        self.assertEqual(result, "IMAGE_FILE:/tmp/x.jpg")

    def test_returns_error_prefix_on_failure(self):
        from tools.tool_manager import ToolManager

        tm = ToolManager()
        with patch("media.image_generator.image_generator.generate_image") as mock_gen:
            mock_gen.return_value = "Error: boom"
            result = tm.generate_image(prompt="a cat", style="flux", ratio="1:1")
        self.assertTrue(result.startswith("Error:"))


if __name__ == "__main__":
    unittest.main()