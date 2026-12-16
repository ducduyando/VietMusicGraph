"""OpenAI-compatible adapter for the Atlas GraphRAG model interface."""

import json
import os
from time import perf_counter
from urllib.parse import urlsplit

import requests


class RouterModel:
    def __init__(self, base_url, model, key, *, loopback_only=False):
        url = urlsplit(base_url)
        loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not url.hostname
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or (loopback_only and not loopback)
            or not (url.scheme == "https" or (url.scheme == "http" and loopback))
        ):
            raise ValueError("Use an HTTPS 9Router URL or a local HTTP URL")
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}

    @classmethod
    def from_environment(cls, *, loopback_only=False):
        model = os.getenv("VMG_APP_9ROUTER_MODEL", "").strip()
        if not model:
            return None
        base_url = os.getenv("VMG_APP_9ROUTER_BASE_URL", "http://127.0.0.1:20128/v1").strip()
        return cls(base_url, model, os.getenv("VMG_APP_9ROUTER_API_KEY", "").strip(), loopback_only=loopback_only)

    def generate(self, prompt, schema):
        started = perf_counter()
        response = requests.post(
            self.endpoint,
            headers=self.headers,
            json={
                "model": self.model,
                "stream": False,
                "messages": [
                    {
                        "role": "system",
                        "content": "Return one JSON object matching this schema: " + json.dumps(schema),
                    },
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=(3, 15),
            allow_redirects=False,
        )
        response.raise_for_status()
        if not response.ok or response.is_redirect:
            raise ValueError("Unexpected 9Router status")
        payload = response.json()
        try:
            choice = payload["choices"][0]
            message = choice["message"]["content"]
        except (IndexError, KeyError, TypeError) as exc:
            raise ValueError("Invalid 9Router completion") from exc
        return {
            "text": message,
            "finish_reason": choice.get("finish_reason"),
            "model": payload.get("model", self.model),
            "latency_seconds": perf_counter() - started,
        }
