"""Thin Groq client: JSON mode, deterministic settings, schema validation with one repair retry."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from groq import APIError, BadRequestError, Groq
from pydantic import TypeAdapter, ValidationError

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DEFAULT_MODEL = "openai/gpt-oss-120b"


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, model: str | None = None, temperature: float = 0.0, max_repairs: int = 2):
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise LLMError("GROQ_API_KEY is not set. Copy .env.example to .env and add your key.")
        # The SDK retries rate limits (429) and transient errors with backoff.
        self._client = Groq(api_key=api_key, max_retries=4)
        self.model = model or os.getenv("GROQ_MODEL") or DEFAULT_MODEL
        self.temperature = temperature
        self.max_repairs = max_repairs
        self.repairs_used = 0  # how many responses needed a repair retry (useful for eval)

    def _complete(self, messages: list[dict]) -> str:
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""

    def ask_structured(self, system: str, user: str, adapter: TypeAdapter):
        """Ask the model and validate the reply against `adapter`.

        Invalid output is retried up to `max_repairs` times: a schema mismatch is
        sent back to the model so it can correct itself; JSON that Groq itself
        rejects (400 json_validate_failed) is simply requested again.
        """
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last_error = ""
        for attempt in range(self.max_repairs + 1):
            if attempt:
                self.repairs_used += 1
            try:
                raw = self._complete(messages)
            except BadRequestError as exc:
                if "json_validate_failed" not in str(exc):
                    raise LLMError(f"Groq rejected the request: {exc}") from exc
                last_error = "Groq rejected the generated JSON (json_validate_failed)"
                continue
            except APIError as exc:
                raise LLMError(f"Groq API error: {exc}") from exc

            try:
                return adapter.validate_python(json.loads(raw))
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)
                messages = messages[:2] + [
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": "Your response did not match the required JSON schema:\n"
                        f"{last_error}\nReturn a corrected JSON object only.",
                    },
                ]
        raise LLMError(f"Model did not return a valid response after {self.max_repairs + 1} attempts: {last_error}")
