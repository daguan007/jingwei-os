"""后端正文净化（nh3）。

用于事件抽取结果入库前的白名单净化；兼容层响应保持 browser 原始结构，
前端再用 DOMPurify 做二次净化，形成双保险（详细设计说明书 10.4）。
"""

from __future__ import annotations

import nh3

ALLOWED_TAGS = {
    "p", "br", "div", "span", "a", "img", "table", "thead", "tbody", "tfoot",
    "tr", "td", "th", "ul", "ol", "li", "dl", "dt", "dd", "strong", "em",
    "b", "i", "u", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre",
    "code", "hr", "sub", "sup", "figure", "figcaption", "caption",
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title", "target"},
    "img": {"src", "alt", "title", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
ALLOWED_SCHEMES = {"http", "https", "mailto"}


def sanitize_html(value: str | None) -> str:
    """移除脚本、内联事件与危险协议，仅保留安全标签与属性。"""
    return nh3.clean(
        value or "",
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes=ALLOWED_SCHEMES,
        strip_comments=True,
        link_rel="noopener noreferrer",  # 外链统一补 rel，防 reverse tabnabbing
    )
