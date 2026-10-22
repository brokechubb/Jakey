"""
OpenAI-Compatible API Provider.

A lightweight provider for any OpenAI-compatible endpoint (LocalAI, Ollama, vLLM, etc.)
This is the default provider for Jakey, using a local endpoint at localhost:8317.
"""

import json
import random
import threading
import time
from typing import Any, Dict, List, Optional, Union

import requests

from config import (
    OPENAI_COMPAT_API_KEY,
    OPENAI_COMPAT_API_URL,
    OPENAI_COMPAT_DEFAULT_MODEL,
    OPENAI_COMPAT_ENABLED,
    OPENAI_COMPAT_MODELS_URL,
    OPENAI_COMPAT_TIMEOUT,
    TEXT_API_RATE_LIMIT,
)
from utils.logging_config import get_logger

logger = get_logger(__name__)


class OpenAICompatibleAPI:
    """
    OpenAI-Compatible API client for local or custom endpoints.

    Supports any API that follows the OpenAI chat completions format:
    - LocalAI
    - Ollama (with OpenAI compatibility layer)
    - vLLM
    - text-generation-webui
    - LM Studio
    - Any other OpenAI-compatible server
    """

    def __init__(self):
        self.api_key = OPENAI_COMPAT_API_KEY
        self.api_url = OPENAI_COMPAT_API_URL
        self.models_url = OPENAI_COMPAT_MODELS_URL
        self.default_model = OPENAI_COMPAT_DEFAULT_MODEL
        self.enabled = OPENAI_COMPAT_ENABLED
        self.timeout = OPENAI_COMPAT_TIMEOUT

        # Rate limiting
        self.rate_limit = min(TEXT_API_RATE_LIMIT, 60)
        self._requests = []
        self._rate_lock = threading.Lock()

        # Model cache
        self._models_cache = []
        self._models_cache_time = 0
        self._models_cache_duration = 300  # cache for 5 minutes

        logger.info(
            f"OpenAI-Compatible API initialized: enabled={self.enabled}, "
            f"url={self.api_url}, model={self.default_model}, timeout={self.timeout}s"
        )

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers for the API."""
        headers = {
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _parse_sse_body(raw_text: str) -> Optional[Dict[str, Any]]:
        """Extract the first JSON payload from a server-sent events body.

        Used when a provider returns a pure SSE stream instead of a single
        JSON object. Returns None if no payload could be parsed.
        """
        for line in raw_text.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            payload = line[len("data:"):].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                parsed = json.loads(payload)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(parsed, dict):
                return parsed
        return None

    def _is_rate_limited(self, current_time: float) -> bool:
        """Check if we're currently rate limited."""
        with self._rate_lock:
            self._requests[:] = [t for t in self._requests if current_time - t < 60]
            if len(self._requests) >= self.rate_limit:
                return True
            self._requests.append(current_time)
            return False

    def check_service_health(self) -> Dict[str, Any]:
        """Check if the API service is healthy."""
        if not self.enabled:
            return {
                "healthy": False,
                "status": "disabled",
                "error": "OpenAI-Compatible API is disabled",
            }

        try:
            response = requests.get(
                self.models_url,
                headers=self._get_headers(),
                timeout=10,
            )
            if response.status_code == 200:
                return {
                    "healthy": True,
                    "status": "ok",
                    "response_time": response.elapsed.total_seconds(),
                }
            elif response.status_code == 401:
                return {
                    "healthy": False,
                    "status": "unauthorized",
                    "error": "Invalid API key",
                }
            else:
                return {
                    "healthy": False,
                    "status": f"http_{response.status_code}",
                    "error": f"HTTP {response.status_code}",
                }
        except requests.exceptions.Timeout:
            return {"healthy": False, "status": "timeout", "error": "Request timeout"}
        except requests.exceptions.ConnectionError:
            return {
                "healthy": False,
                "status": "connection_error",
                "error": "Cannot connect to service",
            }
        except requests.exceptions.RequestException as e:
            return {"healthy": False, "status": "request_error", "error": str(e)}

    def list_models(self) -> List[str]:
        """List available models from the API."""
        if not self.enabled:
            return []

        current_time = time.time()

        # Return cached models if cache is still valid
        if (
            current_time - self._models_cache_time < self._models_cache_duration
            and self._models_cache
        ):
            return [model["id"] for model in self._models_cache]

        try:
            response = requests.get(
                self.models_url,
                headers=self._get_headers(),
                timeout=10,
            )
            response.raise_for_status()
            data = response.json()

            # Cache the models
            self._models_cache = data.get("data", [])
            self._models_cache_time = current_time

            models = [model["id"] for model in self._models_cache]
            logger.info(f"OpenAI-Compatible: Retrieved {len(models)} models")
            return models

        except requests.exceptions.RequestException as e:
            logger.error(f"OpenAI-Compatible: Failed to fetch models: {e}")
            return []

    def generate_text(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 500,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[str] = None,
        top_p: Optional[float] = None,
        top_k: Optional[int] = None,
        frequency_penalty: Optional[float] = None,
        presence_penalty: Optional[float] = None,
        repetition_penalty: Optional[float] = None,
        seed: Optional[int] = None,
        stop: Optional[Union[str, List[str]]] = None,
        response_format: Optional[Dict[str, str]] = None,
        user: Optional[str] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Generate text using the OpenAI-compatible API.

        Args:
            messages: List of message dicts with 'role' and 'content'
            model: Model ID to use
            temperature: Creativity (0-2, default 0.7)
            max_tokens: Max response length
            tools: Function calling tools
            tool_choice: Tool selection mode ('auto', 'none', or specific)
            top_p: Nucleus sampling (0-1)
            top_k: Limit token choices (if supported)
            frequency_penalty: Reduce token repetition based on frequency
            presence_penalty: Reduce token repetition based on presence
            repetition_penalty: Reduce repetition (if supported)
            seed: For deterministic output
            stop: Stop sequences
            response_format: Force output format
            user: User identifier

        Returns:
            API response dictionary
        """
        if not self.enabled:
            return {"error": "OpenAI-Compatible API is disabled or not configured"}

        # Use default model if none specified
        if not model:
            model = self.default_model

        # Check rate limiting
        current_time = time.time()
        if self._is_rate_limited(current_time):
            return {
                "error": "Rate limit exceeded. Please try again later.",
                "rate_limited": True,
            }

        # Build request payload
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        # Add optional parameters (only if specified)
        if top_p is not None:
            payload["top_p"] = top_p
        if top_k is not None:
            payload["top_k"] = top_k
        if frequency_penalty is not None:
            payload["frequency_penalty"] = frequency_penalty
        if presence_penalty is not None:
            payload["presence_penalty"] = presence_penalty
        if repetition_penalty is not None:
            payload["repetition_penalty"] = repetition_penalty
        if seed is not None:
            payload["seed"] = seed
        if stop is not None:
            payload["stop"] = stop
        if response_format is not None:
            payload["response_format"] = response_format
        # NOTE: Local LLM servers often reject the 'user' field,
        # and we don't need OpenAI-style per-user tracking anyway

        # Add tools if provided
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice

        # Increase timeout for requests with many tools (larger payloads)
        current_timeout = self.timeout
        if tools and len(tools) > 5:
            current_timeout = min(
                self.timeout * 2, 120
            )
            logger.debug(
                f"OpenAI-Compatible: Increased timeout to {current_timeout}s for {len(tools)} tools"
            )

        # Retry loop for transient errors
        max_retries = 3
        retry_delay = 1.0

        for attempt in range(max_retries + 1):
            try:
                logger.debug(
                    f"OpenAI-Compatible: Request to {model} (attempt {attempt + 1}/{max_retries + 1})"
                )

                response = requests.post(
                    self.api_url,
                    headers=self._get_headers(),
                    json=payload,
                    timeout=current_timeout,
                )

                if response.status_code == 200:
                    response.encoding = "utf-8"
                    raw_text = response.text
                    if not raw_text.strip():
                        if attempt < max_retries:
                            logger.warning(
                                f"OpenAI-Compatible: Empty response body (200). Retrying..."
                            )
                            time.sleep(retry_delay * (2 ** attempt))
                            continue
                        logger.error("OpenAI-Compatible: Empty response body after all retries")
                        return {"error": "Empty response from API"}
                    try:
                        # Decode the first complete JSON value. This tolerates
                        # trailing SSE "data:" frames that some providers append
                        # to the body, without truncating valid JSON whose own
                        # content happens to contain the substring "data:".
                        result, _ = json.JSONDecoder().raw_decode(raw_text.lstrip())
                    except (json.JSONDecodeError, ValueError) as parse_err:
                        result = self._parse_sse_body(raw_text)
                        if result is None:
                            if attempt < max_retries:
                                logger.warning(
                                    f"OpenAI-Compatible: JSON parse error: {parse_err}. Retrying..."
                                )
                                time.sleep(retry_delay * (2 ** attempt))
                                continue
                            logger.error(f"OpenAI-Compatible: JSON parse error after all retries: {parse_err}")
                            return {"error": f"Invalid JSON response: {parse_err}"}

                    # Check for error in response body
                    if isinstance(result, dict) and "error" in result:
                        error_msg = result.get("error", "Unknown error")
                        if isinstance(error_msg, dict):
                            error_msg = error_msg.get("message", str(error_msg))
                        logger.error(f"OpenAI-Compatible: API error - {error_msg}")
                        return {"error": error_msg}
                    
                    # Validate response has expected OpenAI format
                    if isinstance(result, dict) and "choices" not in result:
                        # Non-standard response format (e.g. {"status": ..., "msg": ..., "body": ...})
                        # First check if this is an API error disguised as a 200 response
                        body = result.get("body")
                        msg = result.get("msg")
                        status = result.get("status")

                        # Detect error messages in the response text fields
                        _error_indicators = [
                            "blocked", "unauthorized", "forbidden",
                            "invalid key", "invalid api", "access denied",
                            "quota exceeded", "rate limit", "too many requests",
                            "authentication", "permission denied",
                            "service unavailable", "internal error",
                        ]

                        def _is_api_error_text(text):
                            """Check if text looks like an API error message."""
                            if not isinstance(text, str) or not text.strip():
                                return False
                            lower = text.lower()
                            return any(ind in lower for ind in _error_indicators)

                        # Check if status explicitly indicates an error
                        _status_is_error = (
                            isinstance(status, (int, float)) and status >= 400
                        ) or (
                            isinstance(status, str) and status.lower() in (
                                "error", "fail", "failed", "blocked",
                                "unauthorized", "forbidden",
                            )
                        )

                        # Determine the text content from body or msg
                        _text_content = None
                        if isinstance(body, str) and body.strip():
                            _text_content = body.strip()
                        elif isinstance(msg, str) and msg.strip():
                            _text_content = msg.strip()

                        # If status indicates error OR the text looks like an error,
                        # treat the whole response as an error for fallback
                        if _status_is_error or _is_api_error_text(_text_content) or _is_api_error_text(str(msg)):
                            error_msg = _text_content or str(msg) or "Unknown API error (non-standard format)"
                            logger.error(
                                f"OpenAI-Compatible: API error in non-standard response "
                                f"(status={status}, keys={list(result.keys())}): {error_msg}"
                            )
                            return {"error": error_msg}

                        # Not an error - try to salvage real content
                        if isinstance(body, dict) and "choices" in body:
                            # The actual OpenAI response may be nested inside "body"
                            logger.warning(
                                f"OpenAI-Compatible: Response wrapped in non-standard envelope "
                                f"(keys: {list(result.keys())}). Extracting from 'body'."
                            )
                            result = body
                        elif _text_content:
                            # body or msg contains plain text content - wrap in OpenAI format
                            source_key = "body" if isinstance(body, str) and body.strip() else "msg"
                            logger.warning(
                                f"OpenAI-Compatible: Non-standard response with text in '{source_key}' "
                                f"(keys: {list(result.keys())}). Wrapping in OpenAI format."
                            )
                            result = {
                                "choices": [{
                                    "message": {
                                        "role": "assistant",
                                        "content": _text_content,
                                    },
                                    "finish_reason": "stop",
                                }]
                            }
                        else:
                            # Completely unrecognizable format - treat as error
                            error_msg = (
                                f"Non-standard API response format "
                                f"(keys: {list(result.keys())}). "
                                f"Expected 'choices' key."
                            )
                            logger.error(f"OpenAI-Compatible: {error_msg}")
                            if attempt < max_retries:
                                logger.warning(
                                    f"OpenAI-Compatible: Retrying due to malformed response..."
                                )
                                time.sleep(retry_delay * (2 ** attempt))
                                continue
                            return {"error": error_msg}

                    # Log tool call information
                    if isinstance(result, dict) and "choices" in result:
                        choice = result.get("choices", [{}])[0]
                        message = choice.get("message", {})
                        has_tool_calls = "tool_calls" in message and message["tool_calls"]
                        if has_tool_calls:
                            tool_names = [tc.get("function", {}).get("name", "unknown") for tc in message["tool_calls"]]
                            logger.info(f"OpenAI-Compatible: Response includes {len(message['tool_calls'])} tool call(s): {tool_names}")
                        else:
                            logger.debug(f"OpenAI-Compatible: Response has NO tool calls (content only)")

                    logger.debug(f"OpenAI-Compatible: Successful response from {model}")
                    return result

                elif response.status_code == 401:
                    error_msg = "Invalid API key"
                    logger.error(f"OpenAI-Compatible: {error_msg}")
                    return {"error": error_msg}

                elif response.status_code == 429:
                    retry_after = response.headers.get("retry-after")
                    if retry_after:
                        try:
                            retry_after_secs = int(retry_after)
                        except (ValueError, TypeError):
                            retry_after_secs = 0
                    else:
                        retry_after_secs = 0

                    if retry_after_secs > 120:
                        logger.error(
                            f"OpenAI-Compatible: Rate limited for {retry_after_secs}s ({retry_after_secs / 3600:.1f}h). "
                            f"Skipping retries."
                        )
                        return {"error": f"Rate limit exceeded (retry-after: {retry_after_secs}s)", "rate_limited": True}

                    error_msg = "Rate limit exceeded"
                    logger.warning(f"OpenAI-Compatible: Rate limited. Failing over immediately.")
                    return {"error": error_msg, "rate_limited": True}

                elif response.status_code in (500, 502, 503, 504):
                    error_msg = f"Server error (HTTP {response.status_code})"
                    if attempt < max_retries:
                        sleep_time = retry_delay * (2 ** attempt) + random.uniform(0, 1)
                        logger.warning(
                            f"OpenAI-Compatible: {error_msg}. Retrying in {sleep_time:.2f}s..."
                        )
                        time.sleep(sleep_time)
                        continue
                    logger.error(f"OpenAI-Compatible: {error_msg} - Max retries reached")
                    return {"error": error_msg}

                elif response.status_code == 400:
                    # Bad request - content validation error, don't retry
                    error_text = response.text[:500]
                    error_msg = f"HTTP 400 (Bad Request): {error_text}"
                    logger.error(f"OpenAI-Compatible: {error_msg}")
                    # Mark as unrecoverable so provider manager won't fallback
                    return {"error": error_msg, "unrecoverable": True}
                else:
                    error_msg = f"HTTP {response.status_code}: {response.text[:200]}"
                    logger.error(f"OpenAI-Compatible: {error_msg}")
                    return {"error": error_msg}

            except requests.exceptions.Timeout:
                error_msg = "Request timeout"
                if attempt < max_retries:
                    logger.warning(f"OpenAI-Compatible: Timeout. Retrying...")
                    time.sleep(1)
                    continue
                logger.error(f"OpenAI-Compatible: {error_msg}")
                return {"error": error_msg}

            except requests.exceptions.ConnectionError:
                error_msg = f"Cannot connect to {self.api_url}"
                if attempt < max_retries:
                    sleep_time = retry_delay * (2 ** attempt)
                    logger.warning(
                        f"OpenAI-Compatible: Connection error. Retrying in {sleep_time:.2f}s..."
                    )
                    time.sleep(sleep_time)
                    continue
                logger.error(f"OpenAI-Compatible: {error_msg}")
                return {"error": error_msg}

            except requests.exceptions.RequestException as e:
                error_msg = f"Request error: {str(e)}"
                logger.error(f"OpenAI-Compatible: {error_msg}")
                return {"error": error_msg}

        return {"error": "Unknown error after retries"}

    def is_model_available(self, model: str) -> bool:
        """Check if a specific model is available."""
        if not self.enabled:
            return False

        try:
            models = self.list_models()
            return model in models
        except Exception as e:
            logger.error(f"OpenAI-Compatible: Error checking model availability: {e}")
            return False


# Create global instance
openai_compatible_api = OpenAICompatibleAPI()
