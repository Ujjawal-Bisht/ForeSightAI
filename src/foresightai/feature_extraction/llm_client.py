from __future__ import annotations

from google import genai
from google.genai import types


class GeminiClient:
    """Low-level wrapper around the Google Gemini API."""

    def __init__(
        self,
        api_key: str,
        model: str,
        thinking_level: str = "low",
        max_output_tokens: int = 2048,
        timeout_seconds: float | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Google API key is required.")
        if not model:
            raise ValueError("Gemini model is required.")
        if max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive.")

        self.model = model
        self.thinking_level = thinking_level
        self.max_output_tokens = max_output_tokens
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        self.client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000))
            if timeout_seconds is not None else None,
        )

    def generate(self, prompt: str) -> str:
        """Send a prompt to Gemini and return the text response."""
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(
                    thinking_level=self.thinking_level
                ),
                max_output_tokens=self.max_output_tokens,
                response_mime_type="application/json",
            ),
        )

        if not response.text:
            raise RuntimeError("Gemini returned an empty response.")

        return response.text
