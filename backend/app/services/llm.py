"""事件摘要生成服务：Ollama / DeepSeek / 进程内 Qwen2.5 三种后端。

设计原则：
- 所有网络或模型推理都在调用方通过 ``asyncio.to_thread`` 执行，不阻塞事件循环；
- Prompt 强制 JSON 输出，解析失败时降级为纯文本摘要；
- 只生成摘要草稿，是否采用由管理员/审核流程决定；
- 记录模型名、生成时间与原文指纹，便于追溯与失效重算。
"""

from __future__ import annotations

import asyncio
import gc
import hashlib
import json
import logging
import re
import sys
import threading
import time
from pathlib import Path
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

PROVIDERS = ("qwen_local", "ollama", "deepseek")

PROVIDER_LABELS = {
    "qwen_local": "进程内 Qwen2.5-0.5B-Instruct",
    "ollama": "本地 Ollama",
    "deepseek": "云端 DeepSeek",
}

PROMPT_TEMPLATE = """你是校史资料整理助手。请仅依据下面的“原文”生成准确的中文事件摘要；“标题”仅用于定位，不作为事实依据。不得使用原文之外的信息，不得编造，不得作常识性推断。

要求：
1. 摘要不超过300个汉字，须包含事件主体和主要行为；时间、结果仅在原文明确出现时写入，未出现则省略，不得推断。
2. 给出恰好3个要点，每个要点不超过40个汉字。每个要点只写一个事实，优先采用“主体+主要行为+关键结果/时间”的写法；不得在一个要点中并列多个主体或多个独立行为，不得添加新事实。
3. 字数按汉字计数，不含标点；数字和字母按1个字符计。
4. 若原文为空，或无法从原文提取任何明确的校史事实性信息（主体、行为、时间、结果等均无），则输出异常JSON：
{{"summary":"原文未提供可提取的校史事实信息。","points":["未发现明确事件主体","未发现明确主要行为","未发现明确时间或结果"]}}
5. 严格输出合法JSON：使用双引号，确保字符串内的引号和换行已转义；不要输出Markdown、注释或JSON之外的任何文字。正常格式为：
{{"summary": "...", "points": ["...", "...", "..."]}}

标题：{title}
原文：
{text}
"""


class LLMError(RuntimeError):
    """模型不可用、超时或输出无法解析。"""


@dataclass
class SummaryResult:
    summary: str
    points: list[str]
    provider: str
    model: str
    elapsed: float
    source_sha256: str
    prompt: str = ""
    prompt_profile: str = ""
    prompt_version: int = 0
    structured: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "points": self.points,
            "provider": self.provider,
            "model": self.model,
            "elapsed": round(self.elapsed, 2),
            "source_sha256": self.source_sha256,
            "prompt": self.prompt,
            "prompt_profile": self.prompt_profile,
            "prompt_version": self.prompt_version,
            "structured": self.structured or {},
        }


def source_fingerprint(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\x1f{body}".encode("utf-8")).hexdigest()


# 兜底渲染只替换这两个占位符，其余花括号（含 JSON 示例与 ``{}``）原样保留。
_TEMPLATE_TOKEN = re.compile(r"\{title\}|\{text\}")


def render_prompt(template: str, title: str, text: str) -> str:
    """渲染提示词模板：优先按 ``str.format``，模板含字面花括号时退回字面替换。

    prompt_profiles 的模板里含 JSON 示例（如 ``{"summary":"..."}`` 与
    ``structured 输出 {}``），直接 ``str.format`` 会把这些花括号当成占位符，
    抛出 ``IndexError: Replacement index 0 out of range``，导致整批摘要生成
    在第一次推理前就中断。此处先尝试 ``format``（兼容旧版用 ``{{``/``}}``
    转义的模板），失败后退回只替换 ``{title}``/``{text}``，字面花括号不动。
    """
    mapping = {"{title}": title or "", "{text}": text or ""}
    try:
        return template.format(title=title or "", text=text or "")
    except (IndexError, KeyError, ValueError):
        return _TEMPLATE_TOKEN.sub(lambda match: mapping[match.group(0)], template)


def _extract_json(text: str) -> dict[str, Any] | None:
    """从模型输出中抽取 JSON；容忍代码围栏、尾随文字与非转义换行。

    小模型常输出近似 JSON（字符串内有裸换行、末尾补充说明），因此先做
    严格解析，失败后用正则提取 summary / points 字段，避免把原始 JSON
    文本当作摘要入库。
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.I | re.M)

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        candidate = cleaned[start : end + 1]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict) and parsed.get("summary"):
                return parsed
        except json.JSONDecodeError:
            pass
        # 裸换行导致解析失败时，先转义字符串内的控制字符再试
        try:
            repaired = re.sub(r"[\r\n]+", r"\\n", candidate)
            parsed = json.loads(repaired)
            if isinstance(parsed, dict) and parsed.get("summary"):
                return parsed
        except json.JSONDecodeError:
            pass

    summary_match = re.search(
        r'"summary"\s*:\s*"((?:\\.|[^"\\])*)"', cleaned, flags=re.S
    )
    if not summary_match:
        return None
    try:
        summary = json.loads(f'"{summary_match.group(1)}"')
    except json.JSONDecodeError:
        summary = summary_match.group(1)

    points: list[str] = []
    points_match = re.search(r'"points"\s*:\s*\[(.*?)\]', cleaned, flags=re.S)
    if points_match:
        for item in re.findall(r'"((?:\\.|[^"\\])*)"', points_match.group(1)):
            try:
                points.append(json.loads(f'"{item}"'))
            except json.JSONDecodeError:
                points.append(item)
    return {"summary": summary, "points": points[:3]}


def release_os_memory() -> bool:
    """尽力把已释放的堆内存归还操作系统（平台相关，失败静默）。

    Python 对象析构后，底层 malloc/torch 分配器通常会保留内存块以便复用，RSS
    不会自动回落。此函数在显式卸载模型后调用，作为可选的内存回收手段：
    Linux 用 ``malloc_trim``，Windows 用 ``EmptyWorkingSet``。注意 Windows 的
    EmptyWorkingSet 只是把工作集换出到分页文件，并非真正的堆收缩；如需彻底
    回收，仍应结束进程由 OS 统一回收。
    """
    try:
        if sys.platform.startswith("linux"):
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
            return True
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.psapi.EmptyWorkingSet(
                ctypes.windll.kernel32.GetCurrentProcess()
            )
            return True
    except Exception:
        pass
    return False


def _build_ollama_opener() -> urllib.request.OpenerDirector:
    """构造 Ollama 专用 opener：绕过环境 HTTP_PROXY / HTTPS_PROXY。

    Ollama 部署在本机或内网（如 127.0.0.1、10.x、192.168.x），但服务进程
    可能继承了 HTTP_PROXY 环境变量；urllib 默认按环境变量走系统代理，内网
    请求会被代理拦截并以 403 拒绝（表现为「Ollama 不可用：HTTP Error 403」）。
    用空的 ProxyHandler 构造 opener 可显式绕过代理；DeepSeek 等云端后端仍
    使用默认 opener，行为不变。
    """
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


class LLMService:
    # 类级共享缓存：同一权重路径只加载一次，跨请求/实例复用。
    # 此前每个 LLMService 实例各持一份 _qwen_cache，导致 /admin/llm/preview
    # 每次请求都重新加载 954 MB 权重（约 40-50 秒）。改为按 model_path 共享。
    _MODEL_CACHE: dict[str, tuple[Any, Any]] = {}
    # 空闲自动卸载：记录每个权重路径的最后使用单调时间与正在推理的引用数。
    # ACTIVE > 0 时跳过卸载，避免回收正在被 model.generate 使用的对象。
    _MODEL_LAST_USED: dict[str, float] = {}
    _MODEL_ACTIVE: dict[str, int] = {}
    _MODEL_LOCK = threading.Lock()

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.provider = config.get("provider") or "qwen_local"
        if self.provider not in PROVIDERS:
            raise LLMError(f"未知模型后端：{self.provider}")
        self.timeout = int(config.get("timeout_seconds") or 60)
        self.max_input = int(config.get("max_input_chars") or 2400)
        self.temperature = float(config.get("temperature") or 0)

    # ---------- 统一入口 ----------
    def summarize(
        self, title: str, body: str, profile: dict[str, Any] | None = None
    ) -> SummaryResult:
        started = time.perf_counter()
        text = (body or "").strip()[: self.max_input]
        template = (profile or {}).get("template") or PROMPT_TEMPLATE
        prompt = render_prompt(template, (title or "").strip(), text)

        if self.provider == "ollama":
            raw, model = self._ollama(prompt)
        elif self.provider == "deepseek":
            raw, model = self._deepseek(prompt)
        else:
            raw, model = self._qwen(prompt)

        parsed = _extract_json(raw)
        structured: dict[str, Any] = {}
        if parsed:
            summary = str(parsed.get("summary") or "").strip()
            points = parsed.get("points") or []
            points = [str(item).strip() for item in points][:3] if isinstance(points, list) else []
            value = parsed.get("structured")
            if isinstance(value, dict):
                structured = value
        else:
            summary = raw.strip()
            points = []

        if not summary:
            raise LLMError("模型返回了空摘要")
        return SummaryResult(
            summary=summary[:300],
            points=points,
            provider=self.provider,
            model=model,
            elapsed=time.perf_counter() - started,
            source_sha256=source_fingerprint(title, body or ""),
            prompt=prompt,
            prompt_profile=str((profile or {}).get("profile_id") or "school_event"),
            prompt_version=int((profile or {}).get("version") or 1),
            structured=structured,
        )

    # ---------- Ollama ----------
    def _ollama(self, prompt: str) -> tuple[str, str]:
        model = str(self.config.get("ollama_model") or "qwen2.5:0.5b")
        url = str(self.config.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "format": "json",
            "options": {"temperature": self.temperature},
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{url}/api/chat", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            # Ollama 多为内网服务，绕过环境代理；云端 DeepSeek 分支保持默认行为。
            with _build_ollama_opener().open(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # HTTPError 是 URLError 的子类，必须先单独捕获，避免丢失状态码与响应体。
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            raise LLMError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise LLMError(f"Ollama 不可用：{exc}") from exc
        except json.JSONDecodeError as exc:
            raise LLMError("Ollama 返回非 JSON") from exc
        content = (data.get("message") or {}).get("content") or data.get("response") or ""
        return str(content), model

    # ---------- DeepSeek ----------
    def _deepseek(self, prompt: str) -> tuple[str, str]:
        api_key = str(self.config.get("deepseek_api_key") or "")
        if not api_key:
            raise LLMError("未配置 DeepSeek API Key")
        model = str(self.config.get("deepseek_model") or "deepseek-chat")
        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "stream": False,
        }).encode("utf-8")
        request = urllib.request.Request(
            "https://api.deepseek.com/v1/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:200]
            raise LLMError(f"DeepSeek HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise LLMError(f"DeepSeek 不可用：{exc}") from exc
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("DeepSeek 返回结构异常") from exc
        return str(content), model

    # ---------- 进程内 Qwen ----------
    def _resolve_model_path(self) -> str:
        """解析权重路径：相对单段路径以 system/models 为基准，HF ID 保持原样。"""
        from ..config import get_settings

        settings = get_settings()
        configured = str(self.config.get("qwen_model") or "").strip()
        if configured:
            candidate = Path(configured).expanduser()
            if not candidate.is_absolute() and len(candidate.parts) == 1:
                return (settings.models_dir / candidate).resolve().as_posix()
            return configured
        return (
            settings.models_dir / "qwen--Qwen2.5-0.5B-Instruct"
        ).resolve().as_posix()

    def _load_qwen(self) -> tuple[Any, Any]:
        model_path = self._resolve_model_path()
        cached = LLMService._MODEL_CACHE.get(model_path)
        if cached is not None:
            with LLMService._MODEL_LOCK:
                LLMService._MODEL_LAST_USED[model_path] = time.monotonic()
            return cached
        with LLMService._MODEL_LOCK:
            cached = LLMService._MODEL_CACHE.get(model_path)
            if cached is not None:
                LLMService._MODEL_LAST_USED[model_path] = time.monotonic()
                return cached
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as exc:
                raise LLMError(
                    "进程内 Qwen 需要 torch 与 transformers，请在后端虚拟环境中安装"
                ) from exc
            try:
                tokenizer = AutoTokenizer.from_pretrained(
                    model_path, trust_remote_code=True
                )
                try:
                    # transformers >= 5 使用 dtype；旧版使用 torch_dtype
                    model = AutoModelForCausalLM.from_pretrained(
                        model_path, trust_remote_code=True, dtype=torch.float32,
                    )
                except TypeError:
                    model = AutoModelForCausalLM.from_pretrained(
                        model_path, trust_remote_code=True, torch_dtype=torch.float32,
                    )
                model.eval()
            except Exception as exc:  # 下载失败 / 路径不存在
                raise LLMError(f"Qwen 模型加载失败（{model_path}）：{exc}") from exc
            entry = (tokenizer, model)
            LLMService._MODEL_CACHE[model_path] = entry
            LLMService._MODEL_LAST_USED[model_path] = time.monotonic()
            LLMService._MODEL_ACTIVE.setdefault(model_path, 0)
            return entry

    def unload(self, model_path: str | None = None, *, release_os: bool = True) -> int:
        """卸载共享模型缓存，返回卸载条目数。

        服务进程默认不主动调用，保持权重常驻以避免重复加载；全量脚本与管理
        员端点可显式调用以回收内存。``model_path`` 为 None 时清空全部缓存。
        """
        with LLMService._MODEL_LOCK:
            keys = [model_path] if model_path else list(LLMService._MODEL_CACHE)
            removed = 0
            for key in keys:
                if LLMService._MODEL_CACHE.pop(key, None) is not None:
                    LLMService._MODEL_LAST_USED.pop(key, None)
                    LLMService._MODEL_ACTIVE.pop(key, None)
                    removed += 1
        if removed:
            gc.collect()
            if release_os:
                release_os_memory()
        return removed

    @classmethod
    def unload_idle(
        cls, idle_seconds: float, *, release_os: bool = True
    ) -> list[str]:
        """卸载空闲超过阈值的模型，返回被卸载的权重路径列表。

        ``idle_seconds <= 0`` 表示禁用。正在推理（ACTIVE > 0）的模型会跳过，
        避免回收正在被 ``model.generate`` 使用的对象。
        """
        if idle_seconds <= 0:
            return []
        now = time.monotonic()
        expired: list[str] = []
        with cls._MODEL_LOCK:
            for path in list(cls._MODEL_CACHE):
                if cls._MODEL_ACTIVE.get(path, 0) > 0:
                    continue
                last_used = cls._MODEL_LAST_USED.get(path, now)
                if now - last_used >= idle_seconds:
                    del cls._MODEL_CACHE[path]
                    cls._MODEL_LAST_USED.pop(path, None)
                    cls._MODEL_ACTIVE.pop(path, None)
                    expired.append(path)
        if expired:
            gc.collect()
            if release_os:
                release_os_memory()
        return expired

    @classmethod
    def cache_status(cls) -> list[dict[str, Any]]:
        """返回缓存状态快照，便于管理端查看空闲时长与活跃引用。"""
        now = time.monotonic()
        with cls._MODEL_LOCK:
            return [
                {
                    "model_path": path,
                    "idle_seconds": round(
                        now - cls._MODEL_LAST_USED.get(path, now), 1
                    ),
                    "active": cls._MODEL_ACTIVE.get(path, 0),
                }
                for path in cls._MODEL_CACHE
            ]

    def _qwen(self, prompt: str) -> tuple[str, str]:
        import torch

        tokenizer, model = self._load_qwen()
        model_path = self._resolve_model_path()
        with LLMService._MODEL_LOCK:
            LLMService._MODEL_ACTIVE[model_path] = (
                LLMService._MODEL_ACTIVE.get(model_path, 0) + 1
            )
        try:
            messages = [
                {"role": "system", "content": "你是严谨的校史资料整理助手，只依据原文生成摘要。"},
                {"role": "user", "content": prompt},
            ]
            try:
                rendered = tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=True
                )
            except Exception:
                rendered = prompt
            inputs = tokenizer(
                rendered, return_tensors="pt", truncation=True, max_length=2048
            )
            # CPU 推理：限制线程数并缩短生成长度，避免长尾延迟
            try:
                import os
                torch.set_num_threads(max(1, min(8, os.cpu_count() or 1)))
            except Exception:
                pass
            with torch.inference_mode():
                outputs = model.generate(
                    **inputs,
                    max_new_tokens=160,
                    do_sample=False,
                    pad_token_id=tokenizer.eos_token_id,
                )
            generated = outputs[0][inputs["input_ids"].shape[1] :]
            text = tokenizer.decode(generated, skip_special_tokens=True)
            return text, str(
                self.config.get("qwen_model") or "models/qwen--Qwen2.5-0.5B-Instruct"
            )
        finally:
            with LLMService._MODEL_LOCK:
                LLMService._MODEL_ACTIVE[model_path] = max(
                    0, LLMService._MODEL_ACTIVE.get(model_path, 0) - 1
                )
                LLMService._MODEL_LAST_USED[model_path] = time.monotonic()


async def idle_unload_loop(
    stop_event: asyncio.Event, *, check_interval: float, idle_seconds: float
) -> None:
    """后台守护协程：周期性卸载空闲模型。

    由 FastAPI lifespan 启动；``stop_event`` 置位后立即退出。检查本身只涉及
    少量字典与锁操作，不会长时间阻塞事件循环；``gc.collect`` 与内存归还仅在
    实际发生卸载时执行。
    """
    logger = logging.getLogger(__name__)
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=max(1.0, check_interval)
            )
            return
        except asyncio.TimeoutError:
            pass
        # 卸载含 gc.collect / EmptyWorkingSet，放到线程中执行以免阻塞事件循环
        removed = await asyncio.to_thread(LLMService.unload_idle, idle_seconds)
        if removed:
            logger.info("已卸载空闲模型：%s", ", ".join(removed))
