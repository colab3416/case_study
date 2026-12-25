"""Cloudflare, OpenAI, vLLM ve Bifrost için ortak model istemcisi."""

import os
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv


PROVIDERS = ("cloudflare", "openai", "vllm", "bifrost")
BIFROST_AUTH_MODES = ("bearer", "virtual_key")
DEFAULT_CLOUDFLARE_MODEL = "@cf/openai/gpt-oss-120b"
DEFAULT_CLOUDFLARE_MAX_TOKENS = 4096


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"{name} ayarlanmalı.")
    return value


class ChatModel:
    def __init__(self, provider=None):
        load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
        self.provider = (provider or os.getenv("LLM_PROVIDER", "cloudflare")).strip().lower()
        if self.provider == "cloudflare":
            account = required("CLOUDFLARE_ACCOUNT_ID")
            if not re.fullmatch(r"[0-9a-fA-F]{32}", account):
                raise ValueError("CLOUDFLARE_ACCOUNT_ID geçersiz.")
            base = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"
            token = required("CLOUDFLARE_API_TOKEN")
            self.model = os.getenv("CLOUDFLARE_MODEL", "").strip() or DEFAULT_CLOUDFLARE_MODEL
            token_budget = os.getenv("CLOUDFLARE_MAX_TOKENS", "").strip()
            if token_budget and not re.fullmatch(r"[1-9][0-9]{0,8}", token_budget):
                raise ValueError("CLOUDFLARE_MAX_TOKENS pozitif bir tam sayı olmalı.")
            self.max_tokens = DEFAULT_CLOUDFLARE_MAX_TOKENS if self.model == DEFAULT_CLOUDFLARE_MODEL else None
            if token_budget:
                self.max_tokens = int(token_budget)
        elif self.provider == "openai":
            base = "https://api.openai.com/v1"
            token = required("OPENAI_API_KEY")
            self.model = os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
        elif self.provider == "vllm":
            base = os.getenv("VLLM_BASE_URL") or "http://127.0.0.1:8000/v1"
            self.model = required("VLLM_MODEL")
            token = os.getenv("VLLM_API_KEY")
        elif self.provider == "bifrost":
            base = required("BIFROST_BASE_URL")
            self.model = required("BIFROST_MODEL")
            token = required("BIFROST_API_KEY")
            self.auth_mode = (os.getenv("BIFROST_AUTH_MODE") or "bearer").strip().lower()
            if self.auth_mode not in BIFROST_AUTH_MODES:
                raise ValueError("BIFROST_AUTH_MODE seçenekleri: " + ", ".join(BIFROST_AUTH_MODES))
        else:
            raise ValueError("LLM_PROVIDER seçenekleri: " + ", ".join(PROVIDERS))
        self.url = base.rstrip("/") + "/chat/completions"
        if self.provider == "bifrost" and self.auth_mode == "virtual_key":
            self.headers = {"x-bf-vk": token}
        else:
            self.headers = {"Authorization": f"Bearer {token}"} if token else {}

    def complete(self, messages, *, json_mode=False):
        payload = {"model": self.model, "messages": messages}
        if self.provider != "openai":
            payload["temperature"] = 0
        if self.provider == "cloudflare" and self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        response = httpx.post(self.url, headers=self.headers, json=payload, timeout=60)
        response.raise_for_status()
        try:
            body = response.json()
        except ValueError as exc:
            raise ValueError("Model geçersiz bir cevap gövdesi döndürdü.") from exc
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Model cevabında choices/message/content yapısı yok.") from exc
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Model boş cevap döndürdü.")
        return content.strip()
