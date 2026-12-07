"""相关件内容预览：文本、HTML、CSV、DOCX 与 XLSX 的轻量解析。

只用 Python 标准库（csv / zipfile + XML），不引入额外依赖：
- txt/md/json：按文本读取并截断；
- csv：csv.reader 解析为结构化表格（支持引号、转义与字段内换行）；
- html/htm：原文返回，由客户端沙箱渲染（服务端不解析、不执行脚本）；
- docx：从 word/document.xml 提取段落文字；
- xlsx：从 sharedStrings.xml 与 worksheets/sheetN.xml 提取表格数据。

所有输出都有长度/行列上限，避免大文件耗尽内存；老式二进制 doc/xls 不在支持范围，
调用方应明确标注为「下载」而不是伪装成浏览。
"""
from __future__ import annotations

import csv
import io
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

MAX_PREVIEW_CHARS = 512 * 1024
MAX_ZIP_UNCOMPRESSED = 8 * 1024 * 1024
MAX_TABLE_ROWS = 200
MAX_TABLE_COLS = 30

TEXT_EXTS = frozenset({".txt", ".md", ".json"})
# CSV 单独作为「结构化表格」能力，与 XLSX 共用前端 table 渲染。
CSV_EXTS = frozenset({".csv"})
# HTML 单独作为「客户端渲染」能力：服务端只读取原文，脚本留到浏览器沙箱中执行。
HTML_EXTS = frozenset({".html", ".htm"})
DOCX_EXTS = frozenset({".docx"})
XLSX_EXTS = frozenset({".xlsx"})
PDF_EXTS = frozenset({".pdf"})
IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"})

# 浏览器可原生内联浏览（PDF 阅读器 / 图片查看器）
INLINE_EXTS = PDF_EXTS | IMAGE_EXTS
# 明确只能下载：SVG 有脚本风险，doc/xls 为老式二进制格式
DOWNLOAD_EXTS = frozenset({".svg", ".doc", ".xls"})

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class _TextExtractor(HTMLParser):
    """只收集可见文本，跳过 script/style/noscript/svg 内的内容。"""

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in ("script", "style", "noscript", "svg"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def _clean(text: str) -> str:
    """去掉控制字符，保留换行与制表符。"""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


def capability(ext: str) -> str:
    """返回相关件能力：text / html / table / pdf / image / download。"""
    suffix = str(ext or "").lower()
    if suffix in HTML_EXTS:
        return "html"
    if suffix in CSV_EXTS or suffix in XLSX_EXTS:
        return "table"
    if suffix in TEXT_EXTS or suffix in DOCX_EXTS:
        return "text"
    if suffix in XLSX_EXTS:
        return "table"
    if suffix in PDF_EXTS:
        return "pdf"
    if suffix in IMAGE_EXTS:
        return "image"
    return "download"


def is_inline(ext: str) -> bool:
    """视图端点是否应以内联方式返回该文件。"""
    return str(ext or "").lower() in INLINE_EXTS


def _plain_text(path: Path, ext: str) -> str:
    raw = path.read_bytes()[: MAX_PREVIEW_CHARS * 2]
    if ext in (".html", ".htm"):
        parser = _TextExtractor()
        try:
            parser.feed(raw.decode("utf-8", "replace"))
        except Exception:
            pass  # 畸形 HTML 时返回已收集的部分文本
        lines = [part.strip() for part in parser.parts if part.strip()]
        return _clean("\n".join(lines))
    decoded = raw.decode("utf-8-sig", "replace")
    if ext == ".json":
        try:
            decoded = json.dumps(
                json.loads(decoded), ensure_ascii=False, indent=2
            )
        except (ValueError, TypeError):
            pass  # 非合法 JSON 时按原文展示
    return _clean(decoded)


def _guard_zip(zf: ZipFile) -> None:
    total = sum(info.file_size for info in zf.infolist())
    if total > MAX_ZIP_UNCOMPRESSED:
        raise ValueError("文档解压后体积过大，已拒绝预览")


def _docx_text(path: Path) -> str:
    try:
        with ZipFile(path) as zf:
            _guard_zip(zf)
            data = zf.read("word/document.xml")
    except (OSError, BadZipFile, KeyError, ValueError):
        return "（无法解析该 Word 文档的内容，请下载后查看。）"
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return "（Word 文档内容解析失败，请下载后查看。）"
    lines: list[str] = []
    for para in root.iter(W_NS + "p"):
        text = "".join(node.text or "" for node in para.iter(W_NS + "t")).strip()
        if text:
            lines.append(text)
    return _clean("\n".join(lines))


def _col_index(ref: str) -> int:
    match = re.match(r"([A-Z]+)", ref or "")
    if not match:
        return 0
    index = 0
    for char in match.group(1):
        index = index * 26 + (ord(char) - 64)
    return max(0, index - 1)


def _xlsx_table(path: Path) -> tuple[list[str], list[list[str]], bool]:
    try:
        with ZipFile(path) as zf:
            _guard_zip(zf)
            names = zf.namelist()
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                shared_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in shared_root.iter(S_NS + "si"):
                    shared.append(
                        "".join(node.text or "" for node in si.iter(S_NS + "t"))
                    )
            sheet_name = next(
                (
                    name for name in names
                    if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name)
                ),
                None,
            )
            if not sheet_name:
                return [], [], False
            root = ET.fromstring(zf.read(sheet_name))
    except (OSError, BadZipFile, KeyError, ValueError, ET.ParseError):
        return [], [], False

    result: list[list[str]] = []
    truncated = False
    for row in root.iter(S_NS + "row"):
        cells: list[str] = []
        for cell in row.iter(S_NS + "c"):
            col = _col_index(cell.get("r", ""))
            if col >= MAX_TABLE_COLS:
                truncated = True
                break
            while len(cells) <= col:
                cells.append("")
            cell_type = cell.get("t")
            value_node = cell.find(S_NS + "v")
            if cell_type == "s" and value_node is not None:
                try:
                    value = shared[int(value_node.text or 0)]
                except (ValueError, IndexError):
                    value = ""
            elif cell_type == "inlineStr":
                value = "".join(
                    node.text or "" for node in cell.iter(S_NS + "t")
                )
            else:
                value = value_node.text if value_node is not None else ""
            cells[col] = _clean(value or "")
        result.append(cells)
        if len(result) >= MAX_TABLE_ROWS:
            truncated = True
            break
    headers = result[0] if result else []
    return headers, result[1:], truncated


def _decode_csv_bytes(raw: bytes) -> str:
    """按 UTF-8 BOM → GB18030 → UTF-8(replace) 顺序解码中文 CSV。"""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _csv_table(path: Path) -> tuple[list[str], list[list[str]], bool]:
    """用 csv.reader 解析 CSV，返回与 XLSX 一致的表头/数据行结构。"""
    try:
        full_size = path.stat().st_size
        # 上限只用于防超大文件：200 行 CSV 通常远小于 2 MB。
        raw = path.read_bytes()[: MAX_PREVIEW_CHARS * 4]
        truncated = len(raw) < full_size
        reader = csv.reader(io.StringIO(_decode_csv_bytes(raw)))
        rows: list[list[str]] = []
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue  # 跳过全空行
            if len(row) > MAX_TABLE_COLS:
                row = row[:MAX_TABLE_COLS]
                truncated = True
            rows.append([_clean(cell) for cell in row])
            if len(rows) >= MAX_TABLE_ROWS:
                truncated = True
                break
    except (OSError, csv.Error, ValueError):
        return [], [], False
    if not rows:
        return [], [], False

    # 归一化列数：以最宽行为准，缺列补空、表头缺名补「列 N」。
    width = max((len(row) for row in rows), default=0)
    headers = rows[0] + [f"列 {i + 1}" for i in range(len(rows[0]), width)]
    data = [row + [""] * (width - len(row)) for row in rows[1:]]
    return headers, data, truncated


def preview(path: Path) -> dict[str, Any]:
    """生成结构化预览结果，能力为 pdf/image 时内容由视图端点提供。"""
    ext = path.suffix.lower()
    cap = capability(ext)
    if cap == "html":
        # 服务端只读取原文，绝不解析或执行其中脚本；交给客户端沙箱渲染。
        raw = path.read_text(encoding="utf-8", errors="replace")
        return {
            "capability": "html",
            "content": raw[:MAX_PREVIEW_CHARS],
            "truncated": len(raw) > MAX_PREVIEW_CHARS,
        }
    if cap == "text":
        content = (
            _docx_text(path) if ext in DOCX_EXTS else _plain_text(path, ext)
        )
        return {
            "capability": "text",
            "content": content[:MAX_PREVIEW_CHARS],
            "truncated": len(content) > MAX_PREVIEW_CHARS,
        }
    if cap == "table":
        headers, rows, truncated = (
            _csv_table(path) if ext in CSV_EXTS else _xlsx_table(path)
        )
        return {
            "capability": "table",
            "headers": headers,
            "rows": rows,
            "truncated": truncated,
        }
    return {"capability": cap, "content": "", "truncated": False}
