"""媒体处理：图片压缩 + Markdown 表格格式化。

从 CoPaw/src/copaw/app/channels/wecom/utils.py 迁移。
"""

import io
import logging
import re
from pathlib import Path
from typing import List, Tuple

logger = logging.getLogger(__name__)

_WECOM_IMAGE_MAX_SIZE = 1.9 * 1024 * 1024  # 1.9 MB


def format_markdown_tables(text: str) -> str:
    """Format GFM markdown tables for WeCom compatibility."""
    lines = text.split("\n")
    result: List[str] = []
    i = 0
    in_code_fence = False
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_fence = not in_code_fence
            result.append(line)
            i += 1
            continue
        if in_code_fence:
            result.append(line)
            i += 1
            continue
        if "|" in line:
            table_lines: List[str] = []
            while (
                i < len(lines)
                and "|" in lines[i]
                and not lines[i].strip().startswith("```")
            ):
                table_lines.append(lines[i])
                i += 1
            if table_lines:
                result.extend(_format_table(table_lines))
            continue
        result.append(line)
        i += 1
    return "\n".join(result)


def _format_table(lines: List[str]) -> List[str]:
    if not lines:
        return lines
    sep_pattern = re.compile(r"^[\s\-:|]+$")
    has_separator = len(lines) >= 2 and sep_pattern.match(lines[1]) is not None
    rows: List[List[str]] = []
    for idx, line in enumerate(lines):
        if has_separator and idx == 1:
            continue
        cells = [c.strip() for c in line.split("|")]
        if cells and not cells[0]:
            cells = cells[1:]
        if cells and not cells[-1]:
            cells = cells[:-1]
        if cells:
            rows.append(cells)
    if not rows:
        return lines
    col_count = max(len(r) for r in rows)
    widths: List[int] = [0] * col_count
    for row in rows:
        for j in range(col_count):
            cell = row[j] if j < len(row) else ""
            widths[j] = max(widths[j], len(cell))
    formatted: List[str] = []
    for idx, row in enumerate(rows):
        padded = [
            (row[j] if j < len(row) else "").ljust(widths[j])
            for j in range(col_count)
        ]
        formatted.append("| " + " | ".join(padded) + " |")
        if idx == 0:
            sep = (
                "| "
                + " | ".join("-" * max(3, widths[j]) for j in range(col_count))
                + " |"
            )
            formatted.append(sep)
    return formatted


def compress_image_for_wecom(
    image_path: str,
    max_size: float = _WECOM_IMAGE_MAX_SIZE,
) -> Tuple[bytes, str]:
    """Compress image to fit WeCom upload size limit (1.9MB)."""
    path = Path(image_path)
    try:
        from PIL import Image
    except ImportError:
        logger.warning("PIL not available, skipping image compression")
        return path.read_bytes(), path.name

    original_data = path.read_bytes()
    if len(original_data) <= max_size:
        return original_data, path.name

    try:
        img = Image.open(io.BytesIO(original_data))
        if img.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            background.paste(
                img, mask=img.split()[-1] if "A" in img.mode else None
            )
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")

        new_filename = path.stem + ".jpg"
        for quality in (85, 70, 50, 30):
            buffer = io.BytesIO()
            img.save(buffer, format="JPEG", quality=quality, optimize=True)
            data = buffer.getvalue()
            if len(data) <= max_size:
                return data, new_filename

        width, height = img.size
        for scale in (0.75, 0.5, 0.25):
            resized = img.resize(
                (int(width * scale), int(height * scale)),
                Image.Resampling.LANCZOS,
            )
            buffer = io.BytesIO()
            resized.save(buffer, format="JPEG", quality=70, optimize=True)
            data = buffer.getvalue()
            if len(data) <= max_size:
                return data, new_filename

        return data, new_filename
    except Exception:
        logger.exception("compress_image_for_wecom failed, using original")
        return original_data, path.name
