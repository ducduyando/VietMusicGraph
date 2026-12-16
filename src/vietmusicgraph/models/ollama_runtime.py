"""Revision-checked local GGUF inference with a durable per-request cache."""

from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter
from urllib.parse import urlsplit

import requests

from vietmusicgraph.core.io import atomic_json, read_json
from . import ModelConfig, ModelRegistry


class LocalModel:
    def __init__(
        self,
        endpoint: str,
        model: str,
        cache: Path,
        *,
        seed: int,
        context: int,
        tokens: int,
        timeout: float,
        thinking: bool | None = None,
        keep_alive: str = "2m",
    ):
        url = urlsplit(endpoint)
        if (
            url.scheme != "http"
            or url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or url.path not in {"", "/"}
        ):
            raise ValueError("Configure an explicitly local Ollama endpoint")
        self.url = endpoint.rstrip("/")
        self.session = requests.Session()
        self.session.trust_env = False
        self.timeout = timeout
        self.model = model
        self.cache = cache
        self.thinking = thinking
        self.keep_alive = keep_alive
        self.options = {"temperature": 0, "seed": seed, "num_ctx": context, "num_predict": tokens}
        listed = self._get("/api/tags")["models"]
        registered = next((row for row in listed if row["name"] == model), None)
        if not registered:
            raise ValueError(f"Local Ollama model not installed: {model}")
        shown = self._post("/api/show", {"model": model})
        details = shown["details"]
        parameters = shown.get("model_info", {}).get("general.parameter_count")
        if not isinstance(parameters, int):
            count = re.fullmatch(r"(\d+(?:\.\d+)?)([BM])", details["parameter_size"])
            if not count:
                raise ValueError("No verifiable architecture parameter count")
            parameters = round(float(count[1]) * (10**9 if count[2] == "B" else 10**6))
        self.config = ModelConfig(model, registered["digest"], parameters, ("vi",))
        self.registry = ModelRegistry()
        self.registry.register(self.config)
        self.metadata = {
            "model": model,
            "revision": self.config.revision,
            "parameters": parameters,
            "quantization": details.get("quantization_level"),
            "architecture": details.get("family"),
            "weight_bytes": registered["size"],
            "runtime": "Ollama",
            "license": self._license(shown.get("license", "")),
            "runtime_version": self._get("/api/version")["version"],
        }

    @staticmethod
    def _license(value):
        if "qwen" in value.lower() and "research" in value.lower():
            return "Qwen Research License"
        if "Apache License" in value and "2.0" in value:
            return "Apache-2.0"
        return value.splitlines()[0].strip() if value.strip() else None

    def _get(self, route):
        response = self.session.get(self.url + route, timeout=(4, self.timeout))
        response.raise_for_status()
        return response.json()

    def _post(self, route, payload):
        response = self.session.post(self.url + route, json=payload, timeout=(4, self.timeout))
        response.raise_for_status()
        return response.json()

    def generate(self, prompt, schema=None):
        message = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": self.options,
            "keep_alive": self.keep_alive,
        }
        if self.thinking is not None:
            message["think"] = self.thinking
        if schema is not None:
            message["format"] = schema
        identity = {**self.metadata, "request": message}
        key = sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        path = self.cache / f"{key}.json" if self.cache is not None else None
        if path is not None and path.exists():
            return {**read_json(path), "cache_hit": True}
        started = perf_counter()
        response = self._post("/api/chat", message)
        latency = perf_counter() - started
        try:
            model_process = next(
                (p for p in self._get("/api/ps").get("models", []) if p.get("name") == self.model), {}
            )
        except requests.RequestException:
            model_process = {}
        output = {
            "text": response["message"]["content"],
            "latency_seconds": latency,
            "input_tokens": response.get("prompt_eval_count"),
            "output_tokens": response.get("eval_count"),
            "decode_seconds": (response.get("eval_duration") or 0) / 1e9,
            "finish_reason": response.get("done_reason"),
            "loaded_model_bytes": model_process.get("size"),
            "loaded_model_vram_bytes": model_process.get("size_vram"),
            "cache_key": key,
            "model": self.metadata,
        }
        if path is not None:
            atomic_json(path, output)
        return output

    def answer(self, prompt):
        return self.generate(prompt)["text"]

    def unload(self):
        self._post("/api/generate", {"model": self.model, "keep_alive": 0, "stream": False})
