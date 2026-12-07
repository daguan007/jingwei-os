"""按 prompt profile 批量生成并版本化摘要。

学校事件与外部参照资料使用不同 prompt profile；结果以 version 形式保留，
events 表只保存当前生效快照。
"""
from __future__ import annotations

import asyncio
import inspect
import uuid
from datetime import datetime
from typing import Any, Callable

from ..config import Settings
from ..domain.extraction.persons import RosterIndex
from ..domain.extraction.pipeline import ExtractionPipeline
from ..repositories.archive import ArchiveRepository
from ..repositories.knowledge import KnowledgeRepository
from .llm import LLMService, LLMError, source_fingerprint
from .visibility import VisibilityStore

EXTERNAL_THEMES = {"广东技工教育文献", "广东省职业技术教研室"}
NO_BODY_MARKERS = (
    "访问受限", "正文见", "网络不给力", "百度安全验证",
    "请稍后重试", "自动化访问受限", "未提供可提取",
)


class SummaryGenerationService:
    def __init__(
        self, archive: ArchiveRepository, knowledge: KnowledgeRepository,
        roster: RosterIndex, settings: Settings,
    ):
        self.archive = archive
        self.knowledge = knowledge
        self.pipeline = ExtractionPipeline(archive, roster)
        self.settings = settings
        self.visibility = VisibilityStore()

    async def generate(
        self,
        *,
        limit: int = 100,
        provider: str = "",
        model_id: str = "",
        only_missing: bool = True,
        importance: str = "",
        dry_run: bool = False,
        theme_slugs: list[str] | None = None,
        prompt_profile: str = "auto",
        regenerate_policy: str = "missing_or_changed",
        existing_models: list[str] | None = None,
        run_id: str = "",
        created_by: str = "",
        cancel: Callable[[], bool] | None = None,
        progress: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        config = await self.knowledge.get_llm_config()
        if provider:
            config["provider"] = provider
        active_provider = str(config.get("provider") or "qwen_local")
        model_key = {
            "ollama": "ollama_model",
            "deepseek": "deepseek_model",
            "qwen_local": "qwen_model",
        }.get(active_provider, "qwen_model")
        if model_id:
            config[model_key] = model_id
        llm = LLMService(config)
        effective_model = str(config.get(model_key) or "")

        registry = {row["theme"]: row for row in await self.knowledge.list_themes()}
        if hasattr(self.knowledge, "list_prompt_profiles"):
            profiles = {
                row["profile_id"]: row
                for row in await self.knowledge.list_prompt_profiles()
            }
        else:
            profiles = {}
        if hasattr(self.knowledge, "list_prompt_profile_rules"):
            rules = await self.knowledge.list_prompt_profile_rules()
        else:
            rules = []
        counts = {
            "scanned": 0, "generated": 0, "skipped": 0,
            "invisible_skipped": 0, "unmapped_skipped": 0,
            "no_substantive_body": 0, "existing_model_skipped": 0,
            "failed": 0, "cancelled": False, "errors": [],
            "by_theme": {}, "by_profile": {},
        }
        logs: list[str] = []

        def bump(group: str, key: str) -> None:
            counts[group].setdefault(key, 0)
            counts[group][key] += 1

        def report(event_id: str = "", title: str = "", message: str = "") -> None:
            if message:
                logs.append(
                    f"{datetime.now().isoformat(timespec='seconds')} {message}"
                )
                del logs[:-20]
            if not progress:
                return
            progress({
                "total": limit if limit > 0 else None,
                **{key: counts[key] for key in
                   ("scanned", "generated", "skipped", "failed")},
                "by_theme": dict(counts["by_theme"]),
                "by_profile": dict(counts["by_profile"]),
                "current_event_id": event_id,
                "current_title": title,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "logs": list(logs),
            })

        def resolve_profile(theme: str, category: str, subcategory: str) -> dict:
            if prompt_profile and prompt_profile != "auto":
                selected = profiles.get(prompt_profile)
                if selected:
                    return selected
            candidates = [
                rule for rule in rules
                if rule["theme"] == theme
                and (not rule["category"] or rule["category"] == category)
                and (not rule["subcategory"] or rule["subcategory"] == subcategory)
            ]
            if candidates:
                chosen = max(candidates, key=lambda item: int(item["priority"]))
                if chosen["profile_id"] in profiles:
                    return profiles[chosen["profile_id"]]
            fallback = "external_reference" if theme in EXTERNAL_THEMES else "school_event"
            return profiles.get(fallback) or {
                "profile_id": fallback, "name": fallback, "version": 1,
                "template": "", "domain": fallback,
            }

        selected_themes = set(theme_slugs or [])
        for theme in self.archive.list_themes():
            if cancel and cancel():
                counts["cancelled"] = True
                break
            if selected_themes and theme.slug not in selected_themes:
                continue
            registered = registry.get(theme.slug)
            if not registered or not registered["enabled"]:
                continue
            if not self.visibility.get_theme(theme.slug).get("visible", 1):
                continue
            documents = await asyncio.to_thread(self.archive.iter_documents, theme)
            for doc in documents:
                if cancel and cancel():
                    counts["cancelled"] = True
                    break
                if limit > 0 and counts["generated"] >= limit:
                    break
                counts["scanned"] += 1
                title = (doc.get("title") or "").strip()
                record = self.visibility.get(theme.slug, int(doc.get("id") or 0))
                if record["visibility"] in ("hidden", "restricted"):
                    counts["invisible_skipped"] += 1
                    continue
                report(title=title)
                body = (doc.get("content_text") or "").strip()
                profile = resolve_profile(
                    theme.slug, str(doc.get("category") or ""),
                    str(doc.get("subcategory") or ""),
                )
                profile_id = str(profile.get("profile_id") or "school_event")
                if not title or not body:
                    continue
                if any(marker in body for marker in NO_BODY_MARKERS):
                    counts["no_substantive_body"] += 1
                    report(event_id="", title=title, message="跳过：无实质正文")
                    continue
                event_id = self.pipeline.event_id_for(doc, theme)
                state = await self.knowledge.get_summary_state(event_id)
                if not state:
                    counts["unmapped_skipped"] += 1
                    continue
                current_model = str(state.get("summary_model") or "")
                if existing_models and current_model not in existing_models:
                    counts["existing_model_skipped"] += 1
                    continue
                if importance and state.get("importance") != importance:
                    continue
                fingerprint = source_fingerprint(title, body)
                unchanged = (
                    state.get("summary_source_sha256") == fingerprint
                    and bool(state.get("summary_llm"))
                )
                if unchanged:
                    if regenerate_policy == "force_all":
                        pass
                    elif regenerate_policy == "model_differs":
                        if (
                            current_model == effective_model
                            and state.get("summary_prompt_profile") == profile_id
                        ):
                            counts["skipped"] += 1
                            continue
                    elif only_missing or not regenerate_policy:
                        counts["skipped"] += 1
                        continue

                try:
                    supports_profile = "profile" in inspect.signature(
                        llm.summarize
                    ).parameters
                    if supports_profile:
                        result = await asyncio.to_thread(
                            llm.summarize, title, body, profile
                        )
                    else:
                        result = await asyncio.to_thread(llm.summarize, title, body)
                except LLMError as exc:
                    counts["failed"] += 1
                    report(event_id, title, f"失败：{str(exc)[:60]}")
                    if len(counts["errors"]) < 10:
                        counts["errors"].append(str(exc))
                    if counts["failed"] >= 5:
                        break
                    continue

                report(event_id, title, f"生成完成，准备写库：{title[:40]}")
                if not dry_run:
                    version_id = uuid.uuid4().hex
                    try:
                        if hasattr(self.knowledge, "save_summary_version"):
                            await self.knowledge.save_summary_version(
                                event_id=event_id, profile_id=profile_id,
                                prompt_version=int(profile.get("version") or 1),
                                provider=result.provider, model=result.model,
                                summary=result.summary, points=result.points,
                                structured=result.structured or {},
                                source_sha256=result.source_sha256,
                                run_id=run_id, created_by=created_by,
                                version_id=version_id,
                            )
                        await self.knowledge.save_llm_summary(
                            event_id, summary=result.summary,
                            model=result.model,
                            source_sha256=result.source_sha256,
                            status="draft", points=result.points,
                            profile_id=profile_id,
                            prompt_version=int(profile.get("version") or 1),
                            version_id=version_id,
                        )
                        # 每条立即提交：此前每 10 条才 commit，单条推理约 25 秒，
                        # 写事务会连续持锁 4 分钟以上，导致登录、复核等写操作
                        # 抛 database is locked。逐条提交把持锁降到毫秒级。
                        await self.knowledge.session.commit()
                    except Exception as exc:
                        # 单条写库失败不能终止整批：回滚后继续下一条。
                        # 计数只在写库成功后递增，避免 by_theme/by_profile 之和
                        # 与 generated 口径不一致。
                        await self.knowledge.session.rollback()
                        counts["failed"] += 1
                        report(event_id, title, f"写库失败：{str(exc)[:80]}")
                        if len(counts["errors"]) < 10:
                            counts["errors"].append(f"写库失败：{exc}")
                        if counts["failed"] >= 5:
                            break
                        continue
                # 写库成功（或 dry-run）后才计数，保证各分项与 generated 严格一致
                counts["generated"] += 1
                bump("by_theme", theme.slug)
                bump("by_profile", profile_id)
                report(event_id, title, f"已生成：{title[:40]}")
            if (
                (limit > 0 and counts["generated"] >= limit)
                or counts["failed"] >= 5
                or counts["cancelled"]
            ):
                break

        if not dry_run:
            await self.knowledge.session.commit()
        counts["dry_run"] = dry_run
        counts["effective_model"] = effective_model
        report(message="任务结束")
        return counts
