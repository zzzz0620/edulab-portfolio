"""
llm_backend.py —— 可插拔大模型后端（多通道）

内置三路通道：
  · deepseek : DeepSeek 文本（讲解 / 答疑 / 出题）        —— 主文本通道
  · qwen     : 通义千问文本（备用 / 交叉验证）
  · qwen-vl  : 通义千问视觉（识图讲解，qwen-vl-max）

特性：
  · 上层业务只依赖 chat / chat_json / vision_chat，与具体供应商解耦；
  · 任一路真实模型调用失败，自动回退到下一通道，最终回退到离线模板引擎，
    保证任何环境都能演示；
  · 离线模板引擎通过 set_mock_responder 注入，可基于分学段知识库作答。
"""
from __future__ import annotations
import base64
import json
import re
from typing import Callable, Optional

import config


class LLMBackend:
    def __init__(self):
        self.default = config.LLM_PROVIDER or "deepseek"
        self.providers: dict[str, dict] = {}
        self._mock_responder: Optional[Callable[[list], str]] = None
        if self.default == "mock":
            return
        self._register("deepseek", config.DEEPSEEK_API_KEY, config.DEEPSEEK_BASE_URL,
                       config.DEEPSEEK_MODEL, text=True)
        if config.LLM_API_KEY:
            self._register(self.default, config.LLM_API_KEY, config.LLM_BASE_URL,
                           config.LLM_MODEL, text=True)
        self._register("qwen", config.QWEN_API_KEY, config.QWEN_BASE_URL,
                       config.QWEN_MODEL, text=True)
        self._register("qwen-vl", config.QWEN_API_KEY, config.QWEN_BASE_URL,
                       config.QWEN_VL_MODEL, text=True, vision=True)
        self._register("ollama", "ollama-local", config.OLLAMA_URL,
                       config.OLLAMA_MODEL, text=True, vision=False, local=True)

    def _register(self, name, api_key, base_url, model, text=True, vision=False, local=False):
        client = None
        try:
            if local and self.default == "ollama":
                import openai
                client = openai.OpenAI(base_url=base_url.rstrip("/") + "/v1", api_key="ollama", timeout=20, max_retries=0)
            elif api_key and not local:
                import openai
                client = openai.OpenAI(api_key=api_key, base_url=base_url or None, timeout=20, max_retries=0)
        except Exception:
            client = None
        self.providers[name] = {
            "name": name, "model": model, "client": client,
            "api_key": api_key, "text": text, "vision": vision, "local": local,
        }

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def _ollama_probe(self, p: dict) -> bool:
        import urllib.request, socket
        url = config.OLLAMA_URL.rstrip("/") + "/v1/models"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def available(self) -> bool:
        for p in self.providers.values():
            if p.get("local"):
                if p["client"] is not None and self._ollama_probe(p):
                    return True
            elif p.get("api_key") and p["client"] is not None:
                return True
        return False

    def available_providers(self) -> list[str]:
        result = []
        for n, p in self.providers.items():
            if p.get("local"):
                if p["client"] is not None and self._ollama_probe(p):
                    result.append(n)
            elif p.get("api_key") and p["client"] is not None:
                result.append(n)
        return result

    def mode_name(self) -> str:
        names = []
        d = self.providers.get("deepseek", {})
        if d.get("api_key") and d.get("client"):
            names.append(f"DeepSeek({config.DEEPSEEK_MODEL})")
        q = self.providers.get("qwen", {})
        if q.get("api_key") and q.get("client"):
            names.append(f"通义千问({config.QWEN_MODEL})")
        qv = self.providers.get("qwen-vl", {})
        if qv.get("api_key") and qv.get("client"):
            names.append(f"千问视觉({config.QWEN_VL_MODEL})")
        o = self.providers.get("ollama", {})
        if o.get("client") and o.get("local") and self._ollama_probe(o):
            names.append(f"本地Ollama({config.OLLAMA_MODEL})")
        return " / ".join(names) if names else "离线模板引擎(mock)"

    def set_mock_responder(self, fn: Callable[[list], str]):
        self._mock_responder = fn

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    def chat(self, messages: list[dict], provider: Optional[str] = None,
             temperature: float = 0.7, max_tokens: int = 1200) -> str:
        """多通道文本：按 provider（默认 deepseek）依次尝试，最终回退离线模板。"""
        order = self._order(provider, text_only=True)
        for name in order:
            p = self.providers.get(name)
            if not p or p["client"] is None:
                continue
            try:
                resp = p["client"].chat.completions.create(
                    model=p["model"], messages=messages,
                    temperature=temperature, max_tokens=max_tokens)
                content = resp.choices[0].message.content or ""
                if content.strip():
                    return content
            except Exception:
                continue  # 换下一通道
        return self._mock(messages)

    def chat_json(self, messages: list[dict], provider: Optional[str] = None,
                  temperature: float = 0.2, max_tokens: int = 2000) -> dict:
        raw = self.chat(messages, provider=provider, temperature=temperature,
                        max_tokens=max_tokens)
        return self._extract_json(raw)

    def vision_chat(self, system: str, user_text: str, image_b64: str,
                    mime: str = "image/png", max_tokens: int = 1500) -> str:
        """视觉识图：走 qwen-vl，图片以 data URI 传入。失败回退 mock。"""
        data_uri = f"data:{mime};base64,{image_b64}"
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]},
        ]
        p = self.providers.get("qwen-vl")
        if p and p["client"] is not None:
            try:
                resp = p["client"].chat.completions.create(
                    model=p["model"], messages=messages, max_tokens=max_tokens)
                content = resp.choices[0].message.content or ""
                if content.strip():
                    return content
            except Exception:
                pass
        return self._mock(messages)

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _order(self, provider: Optional[str], text_only: bool) -> list[str]:
        if provider:
            return [provider]
        base = [self.default] if self.default in self.providers else []
        rest = ["deepseek", "qwen"] if text_only else ["qwen-vl"]
        return base + [n for n in rest if n != self.default]

    def _mock(self, messages: list[dict]) -> str:
        if self._mock_responder is not None:
            return self._mock_responder(messages)
        last = ""
        for m in reversed(messages):
            if m["role"] == "user":
                if isinstance(m["content"], list):
                    last = "（含图片）识图请求"
                else:
                    last = m["content"]
                break
        return (f"（离线演示模式）已收到：{last}\n请检查大模型 Key/网络配置以获取高质量回答；"
                f"当前展示的是系统流程与架构。")

    @staticmethod
    def _extract_json(text: str) -> dict:
        text = (text or "").strip()
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return {}
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            return {}


# 全局单例
_backend: Optional[LLMBackend] = None


def get_backend() -> LLMBackend:
    global _backend
    if _backend is None:
        _backend = LLMBackend()
    return _backend


def set_backend(b: LLMBackend):
    global _backend
    _backend = b