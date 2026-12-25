"""Sağlayıcı ayarlarını ve HTTP istek biçimini sabit yanıtlarla test eder."""

import os
import unittest
from unittest.mock import patch

from kuzey.llm import ChatModel


@patch("kuzey.llm.load_dotenv")
class ProviderTests(unittest.TestCase):
    @patch("kuzey.llm.httpx.post")
    def test_cloudflare_token_budget(self, post, dotenv):
        env = {"CLOUDFLARE_ACCOUNT_ID": "a" * 32, "CLOUDFLARE_API_TOKEN": "cf",
               "CLOUDFLARE_MAX_TOKENS": "4096"}
        post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        with patch.dict(os.environ, env, clear=True):
            ChatModel("cloudflare").complete([], json_mode=True)
            self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 4096)
            os.environ["CLOUDFLARE_MODEL"] = "@cf/openai/gpt-oss-20b"
            os.environ["CLOUDFLARE_MAX_TOKENS"] = "12288"
            ChatModel("cloudflare").complete([], json_mode=True)
            self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 12288)
            del os.environ["CLOUDFLARE_MAX_TOKENS"]
            ChatModel("cloudflare").complete([], json_mode=True)
            self.assertNotIn("max_tokens", post.call_args.kwargs["json"])
            os.environ["CLOUDFLARE_MAX_TOKENS"] = "0"
            with self.assertRaisesRegex(ValueError, "CLOUDFLARE_MAX_TOKENS"):
                ChatModel("cloudflare")

    @patch("kuzey.llm.httpx.post")
    def test_provider_requests(self, post, dotenv):
        env = {"CLOUDFLARE_ACCOUNT_ID": "a" * 32, "CLOUDFLARE_API_TOKEN": "cf",
               "OPENAI_API_KEY": "oa", "VLLM_MODEL": "local-chat"}
        cases = [
            (None, "https://api.cloudflare.com/client/v4/accounts/" + "a" * 32 + "/ai/v1",
             "@cf/openai/gpt-oss-120b", {"Authorization": "Bearer cf"}),
            ("openai", "https://api.openai.com/v1", "gpt-4.1-mini", {"Authorization": "Bearer oa"}),
            ("vllm", "http://127.0.0.1:8000/v1", "local-chat", {}),
        ]
        post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        with patch.dict(os.environ, env, clear=True):
            for provider, base, model, headers in cases:
                with self.subTest(provider=provider):
                    client = ChatModel(provider)
                    for json_mode in (True, False):
                        self.assertEqual(client.complete([], json_mode=json_mode), "ok")
                        args, kwargs = post.call_args
                        self.assertEqual(args, (base + "/chat/completions",))
                        self.assertEqual(kwargs["headers"], headers)
                        self.assertEqual(kwargs["json"]["model"], model)
                        self.assertEqual("response_format" in kwargs["json"], json_mode)
                        if provider is None:
                            self.assertEqual(kwargs["json"]["max_tokens"], 4096)
                        else:
                            self.assertNotIn("max_tokens", kwargs["json"])

    @patch("kuzey.llm.httpx.post")
    def test_bifrost_bearer_and_json_mode(self, post, dotenv):
        env = {"BIFROST_BASE_URL": "https://bifrost.internal.example/v1/",
               "BIFROST_MODEL": "internal-chat", "BIFROST_API_KEY": "secret",
               "BIFROST_AUTH_MODE": "bearer"}
        post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        with patch.dict(os.environ, env, clear=True):
            client = ChatModel("bifrost")
            self.assertEqual(client.url, "https://bifrost.internal.example/v1/chat/completions")
            self.assertEqual(client.headers, {"Authorization": "Bearer secret"})
            self.assertEqual(client.complete([], json_mode=True), "ok")
            args, kwargs = post.call_args
            self.assertEqual(args, ("https://bifrost.internal.example/v1/chat/completions",))
            self.assertEqual(kwargs["headers"], {"Authorization": "Bearer secret"})
            payload = kwargs["json"]
            self.assertEqual(payload["model"], "internal-chat")
            self.assertEqual(payload["temperature"], 0)
            self.assertEqual(payload["response_format"], {"type": "json_object"})

    @patch("kuzey.llm.httpx.post")
    def test_bifrost_virtual_key_and_env_selection(self, post, dotenv):
        env = {"LLM_PROVIDER": "bifrost",
               "BIFROST_BASE_URL": "https://bifrost.internal.example/v1",
               "BIFROST_MODEL": "internal-chat", "BIFROST_API_KEY": "vk-secret",
               "BIFROST_AUTH_MODE": "virtual_key"}
        post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        with patch.dict(os.environ, env, clear=True):
            client = ChatModel()
            self.assertEqual(client.provider, "bifrost")
            self.assertEqual(client.headers, {"x-bf-vk": "vk-secret"})
            self.assertNotIn("Authorization", client.headers)
            self.assertEqual(client.complete([], json_mode=False), "ok")
            args, kwargs = post.call_args
            self.assertEqual(args, ("https://bifrost.internal.example/v1/chat/completions",))
            self.assertEqual(kwargs["headers"], {"x-bf-vk": "vk-secret"})
            self.assertNotIn("Authorization", kwargs["headers"])
            self.assertNotIn("response_format", kwargs["json"])

    def test_bifrost_defaults_to_bearer(self, dotenv):
        with patch.dict(os.environ, {"BIFROST_BASE_URL": "https://bifrost.internal.example/v1",
                                     "BIFROST_MODEL": "internal-chat",
                                     "BIFROST_API_KEY": "secret"}, clear=True):
            client = ChatModel("bifrost")
            self.assertEqual(client.auth_mode, "bearer")
            self.assertEqual(client.headers, {"Authorization": "Bearer secret"})

    def test_bifrost_missing_configuration(self, dotenv):
        base = {"BIFROST_BASE_URL": "https://bifrost.internal.example/v1",
                "BIFROST_MODEL": "internal-chat", "BIFROST_API_KEY": "secret"}
        for missing in base:
            with self.subTest(missing=missing):
                env = {key: value for key, value in base.items() if key != missing}
                with patch.dict(os.environ, env, clear=True):
                    with self.assertRaisesRegex(ValueError, missing):
                        ChatModel("bifrost")

    def test_bifrost_invalid_auth_mode(self, dotenv):
        env = {"BIFROST_BASE_URL": "https://bifrost.internal.example/v1",
               "BIFROST_MODEL": "internal-chat", "BIFROST_API_KEY": "secret",
               "BIFROST_AUTH_MODE": "token"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(ValueError, "BIFROST_AUTH_MODE"):
                ChatModel("bifrost")

    def test_override_and_validation(self, dotenv):
        with patch.dict(os.environ, {"LLM_PROVIDER": "openai", "VLLM_API_KEY": "local",
                                     "VLLM_BASE_URL": "http://localhost:9000/v1/",
                                     "VLLM_MODEL": "demo"}, clear=True):
            with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
                ChatModel()
            client = ChatModel("vllm")
            self.assertEqual(client.url, "http://localhost:9000/v1/chat/completions")
            self.assertEqual(client.headers, {"Authorization": "Bearer local"})
