"""检索服务：兼容端点与 v1 端点共用同一份逻辑。"""

from __future__ import annotations

from pathlib import Path

from ..repositories.archive import ArchiveRepository, SORT_SQL, Theme
from .visibility import VisibilityStore


class RetrievalService:
    def __init__(self, repo: ArchiveRepository | None = None):
        self.repo = repo or ArchiveRepository()
        self.visibility = VisibilityStore()

    def themes(self) -> list[dict]:
        return [
            {"slug": t.slug, "name": t.name, "stats": self.repo.theme_stats(t)}
            for t in self.repo.list_themes()
        ]

    def publishers(self, theme_slug: str = "") -> list[str]:
        themes = (
            [t for t in [self.repo.find_theme(theme_slug)] if t]
            if theme_slug
            else self.repo.list_themes()
        )
        return self.repo.publishers(themes)

    def search(
        self,
        *,
        q: str = "",
        publisher: str = "",
        theme: str = "",
        year_from: str = "",
        year_to: str = "",
        attach: bool = False,
        only_error: bool = False,
        sort: str = "new",
        page: int = 1,
        size: int = 20,
        user: object | None = None,
        excluded_by_theme: dict[str, set[int]] | None = None,
        hidden_themes: set[str] | None = None,
    ) -> dict:
        sort = sort if sort in SORT_SQL else "new"
        start = (page - 1) * size
        merged: list[dict] = []

        if theme:
            selected = self.repo.find_theme(theme)
            if selected is None:
                raise LookupError("主题不存在")
            if theme in (hidden_themes or set()):
                return {"items": [], "total": 0, "pages": 1,
                        "has_more": False, "page": page, "size": size}
            excluded = self.visibility.excluded_ids(selected.slug, user)
            excluded |= (excluded_by_theme or {}).get(selected.slug, set())
            excluded |= (excluded_by_theme or {}).get(selected.slug, set())
            total = self.repo.search_count(
                selected, q, publisher, year_from, year_to, attach, only_error,
                excluded_ids=excluded,
            )
            merged = self.repo.search_rows(
                selected, q, publisher, year_from, year_to,
                attach, only_error, sort, limit=size, offset=start,
                excluded_ids=excluded,
            )
        else:
            # 跨主题：先 SQL COUNT，再只取每主题可能落入本页的窗口，
            # 避免把 5×10000 行摘要载入内存后再 Python 排序。
            counts: list[tuple[int, dict, set]] = []
            for item in self.repo.list_themes():
                if item.slug in (hidden_themes or set()):
                    continue
                excluded = self.visibility.excluded_ids(item.slug, user)
                excluded |= (excluded_by_theme or {}).get(item.slug, set())
                excluded |= (excluded_by_theme or {}).get(item.slug, set())
                count = self.repo.search_count(
                    item, q, publisher, year_from, year_to, attach, only_error,
                    excluded_ids=excluded,
                )
                if count:
                    counts.append((count, item, excluded))
            total = sum(count for count, _, _ in counts)
            window_start = max(0, start - size)
            for count, item, excluded in counts:
                local_offset = min(count, window_start)
                local_limit = min(count - local_offset, size * 4)
                if local_limit <= 0:
                    continue
                merged.extend(
                    self.repo.search_rows(
                        item, q, publisher, year_from, year_to,
                        attach, only_error, sort,
                        limit=local_limit, offset=local_offset,
                        excluded_ids=excluded,
                    )
                )
            if sort == "views":
                merged.sort(key=lambda r: r.get("view_count") or 0, reverse=True)
            else:
                merged.sort(
                    key=lambda r: r.get("publish_time") or "", reverse=(sort == "new")
                )
            merged = merged[start - window_start : start - window_start + size]

        pages = max(1, (total + size - 1) // size)
        return {
            "items": merged[:size],
            "total": total,
            "pages": pages,
            "has_more": start + size < total,
            "page": page,
            "size": size,
        }

    def detail(self, theme_slug: str, article_id: int) -> dict | None:
        theme: Theme | None = self.repo.find_theme(theme_slug)
        if theme is None:
            return None
        item = self.repo.get_article(theme, article_id)
        if item is None:
            return None
        item["theme"] = theme.slug
        item["theme_name"] = theme.name
        return item

    def file(self, theme_slug: str, name: str) -> Path | None:
        theme = self.repo.find_theme(theme_slug)
        if theme is None:
            return None
        return self.repo.resolve_file(theme, name)
