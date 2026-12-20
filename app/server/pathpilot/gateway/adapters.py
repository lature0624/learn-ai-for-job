# 用途：M11-4 考試網關模型適配層（2026-12-06）。
#   對外統一用 OpenAI Chat Completions 協議；每個「對外模型名」對應一個上游（provider＋上游模型名＋地址＋密鑰）。
#   v0 只實現 OpenAI 兼容上游（DeepSeek、百煉 compatible-mode、OpenAI、Gemini 的 /v1beta/openai、Anthropic 的 OpenAI 兼容層），
#   需要原生協議（如 Gemini 原生、Claude Messages 原生、實時語音）時在此新增 Adapter 子類，v1 再做。
#   密鑰只從配置讀，不打印、不寫日誌。
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Iterator

import httpx

from .. import budget
from ..config import get_settings

CONNECT_SEC, READ_SEC = 10.0, 90.0


class Upstream:
    """一次上游響應的最小封裝（測試可用假對象替換）：status、json()、lines()、close()。"""

    def __init__(self, client: httpx.Client, resp: httpx.Response):
        self._client, self._resp = client, resp
        self.status = resp.status_code

    def json(self) -> dict:
        """讀完整 JSON 響應（非流式）。"""
        self._resp.read()
        try:
            return self._resp.json()
        except (json.JSONDecodeError, ValueError):
            return {}

    def lines(self) -> Iterator[str]:
        """逐行讀 SSE 響應（流式）。"""
        yield from self._resp.iter_lines()

    def close(self) -> None:
        """關閉連接。"""
        try:
            self._resp.close()
        finally:
            self._client.close()


@dataclass
class Adapter:
    """一個對外模型：alias 對外名；provider 上游名；model 上游模型名；kind 計費類型（llm／vision）。"""

    alias: str
    provider: str
    model: str
    base_url: str
    api_key: str
    kind: str = "llm"
    usage_in_stream: bool = True  # 上游是否支持 stream_options.include_usage
    extra: dict = field(default_factory=dict)  # 上游專有參數（如百煉 enable_thinking=false，避免思考 tokens 計費）

    def open(self, payload: dict, stream: bool) -> Upstream:
        """把清洗後的請求發給上游；返回 Upstream（調用方負責 close）。"""
        body = {**payload, **self.extra, "model": self.model, "stream": stream}
        if stream and self.usage_in_stream:
            body["stream_options"] = {"include_usage": True}
        client = httpx.Client(timeout=httpx.Timeout(READ_SEC, connect=CONNECT_SEC))
        try:
            req = client.build_request("POST", f"{self.base_url.rstrip('/')}/chat/completions", json=body,
                                       headers={"Authorization": f"Bearer {self.api_key}"})
            resp = client.send(req, stream=True)
            if resp.status_code == 200:
                budget.note_ok(self.base_url)
            return Upstream(client, resp)
        except Exception:
            client.close()
            raise


def registry() -> dict[str, Adapter]:
    """當前可用的對外模型（未配置密鑰的不列出）。"""
    s = get_settings()
    out: dict[str, Adapter] = {}

    def add(alias, provider, model, base, key, kind="llm", usage=True, extra=None):
        if key and model and base:
            out[alias] = Adapter(alias, provider, model, base, key.get_secret_value(), kind, usage, extra or {})

    add("deepseek-chat", "deepseek", s.DEEPSEEK_MODEL, s.DEEPSEEK_BASE_URL, s.DEEPSEEK_API_KEY)
    add("qwen", "bailian", s.GATEWAY_QWEN_MODEL or s.VISION_MODEL, s.DASHSCOPE_BASE_URL, s.DASHSCOPE_API_KEY, "vision",
        extra={"enable_thinking": False})
    add("gpt", "openai", s.OPENAI_MODEL, s.OPENAI_BASE_URL, s.OPENAI_API_KEY)
    add("claude", "anthropic", s.ANTHROPIC_MODEL, s.ANTHROPIC_BASE_URL, s.ANTHROPIC_API_KEY, usage=False)
    return out
