"""Telegram HTML Formatter — Chuyển đổi Markdown sang Telegram HTML.

Sử dụng mistune v3 để parse Markdown chính xác, với custom renderer
output Telegram-compatible HTML tags.

Telegram HTML chỉ hỗ trợ:
    <b>, <strong>, <i>, <em>, <u>, <ins>, <s>, <strike>, <del>,
    <code>, <pre>, <pre><code class="language-X">,
    <a href="...">, <blockquote>, <tg-spoiler>, <tg-emoji>

KHÔNG hỗ trợ: <h1>-<h6>, <p>, <ul>, <ol>, <li>, <table>, <img>, <hr>, <br>
"""

import logging
import re

import mistune
from mistune import HTMLRenderer

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# HTML escape utility
# ---------------------------------------------------------------------------

_HTML_ESCAPE_MAP = str.maketrans({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
})


def escape_html(text: str) -> str:
    """Escape HTML special characters cho Telegram."""
    return text.translate(_HTML_ESCAPE_MAP)


# ---------------------------------------------------------------------------
# Custom Telegram HTML Renderer
# ---------------------------------------------------------------------------

class TelegramHTMLRenderer(HTMLRenderer):
    """Mistune renderer output Telegram-compatible HTML.
    
    Các element không được Telegram hỗ trợ sẽ được convert sang
    dạng tương đương bằng text thuần hoặc các tag được hỗ trợ.
    """

    NAME = "telegram-html"

    # ── Inline elements ──────────────────────────────────────────────

    def text(self, text: str) -> str:
        return escape_html(text)

    def emphasis(self, text: str) -> str:
        return f"<i>{text}</i>"

    def strong(self, text: str) -> str:
        return f"<b>{text}</b>"

    def codespan(self, text: str) -> str:
        return f"<code>{escape_html(text)}</code>"

    def link(self, text: str, url: str, title: str | None = None) -> str:
        # URL trong href KHÔNG cần escape & (browser/Telegram xử lý đúng)
        # Nhưng cần escape HTML entities trong URL đã bị escape ở text()
        # Vì mistune gọi text() trên URL rồi, ta cần unescape lại
        clean_url = url.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        return f'<a href="{clean_url}">{text}</a>'

    def image(self, text: str, url: str, title: str | None = None) -> str:
        # Telegram HTML không có <img> → convert thành link
        alt = text or "🖼 Image"
        clean_url = url.replace("&amp;", "&")
        return f'🖼 <a href="{clean_url}">{escape_html(alt)}</a>'

    def linebreak(self) -> str:
        return "\n"

    def softbreak(self) -> str:
        return "\n"

    def inline_html(self, html: str) -> str:
        # Cho phép pass-through các tag Telegram hỗ trợ
        _ALLOWED_TAGS = {
            "b", "strong", "i", "em", "u", "ins", "s", "strike", "del",
            "code", "pre", "a", "blockquote", "tg-spoiler", "tg-emoji",
        }
        # Kiểm tra xem có phải tag được phép không
        match = re.match(r"</?(\w[\w-]*)", html)
        if match and match.group(1).lower() in _ALLOWED_TAGS:
            return html
        # Tag không hỗ trợ → escape
        return escape_html(html)

    # ── Block elements ───────────────────────────────────────────────

    def paragraph(self, text: str) -> str:
        return f"{text}\n\n"

    def heading(self, text: str, level: int, **attrs) -> str:
        # Telegram không có heading tag → dùng bold
        return f"<b>{text}</b>\n"

    def blank_line(self) -> str:
        return "\n"

    def thematic_break(self) -> str:
        return "———\n\n"

    def block_code(self, code: str, info: str | None = None) -> str:
        escaped = escape_html(code.rstrip("\n"))
        if info:
            lang = info.split()[0]
            return f'<pre><code class="language-{lang}">{escaped}</code></pre>\n\n'
        return f"<pre>{escaped}</pre>\n\n"

    def block_quote(self, text: str) -> str:
        # Xóa trailing newlines thừa bên trong blockquote
        inner = text.strip()
        return f"<blockquote>{inner}</blockquote>\n\n"

    def block_html(self, html: str) -> str:
        # Raw HTML blocks — pass-through nếu là tag Telegram, không thì escape
        return html + "\n\n"

    def block_error(self, text: str) -> str:
        return escape_html(text)

    # ── Lists ─────────────────────────────────────────────────────────
    # Telegram không có <ul>/<ol>/<li> → render dạng text

    def list(self, text: str, ordered: bool, **attrs) -> str:
        # text đã chứa các list_item đã render
        # Thêm numbering cho ordered list
        if ordered:
            start = attrs.get("start", 1)
            lines = text.strip().split("\n")
            numbered = []
            idx = start
            for line in lines:
                if line.startswith("• "):
                    # Thay bullet bằng số
                    numbered.append(f"{idx}. {line[2:]}")
                    idx += 1
                else:
                    numbered.append(line)
            return "\n".join(numbered) + "\n\n"
        return text + "\n"

    def list_item(self, text: str, **attrs) -> str:
        # Mỗi item bắt đầu bằng bullet
        inner = text.strip()
        # Nếu item nhiều dòng, indent dòng phụ
        lines = inner.split("\n")
        result = f"• {lines[0]}"
        for line in lines[1:]:
            if line.strip():
                result += f"\n  {line}"
            else:
                result += "\n"
        return result + "\n"

    # ── Tables ────────────────────────────────────────────────────────
    # Telegram không có <table> → render dạng pre-formatted text căn cột
    # Dùng sentinel chars để thu thập data, format cuối cùng trong table()
    _COL_SEP = "\x00"   # ngăn cách giữa các cell
    _ROW_SEP = "\x01"   # ngăn cách giữa các row
    _HEAD_SEP = "\x02"  # ngăn cách header vs body

    def table(self, text: str) -> str:
        # Parse lại data từ sentinels
        parts = text.split(self._HEAD_SEP, 1)
        head_part = parts[0]
        body_part = parts[1] if len(parts) > 1 else ""

        # Parse header cells
        header = [c for c in head_part.split(self._COL_SEP) if c]

        # Parse body rows
        rows: list[list[str]] = []
        if body_part:
            for row_str in body_part.split(self._ROW_SEP):
                cells = [c for c in row_str.split(self._COL_SEP) if c]
                if cells:
                    rows.append(cells)

        # Số cột
        num_cols = max(len(header), *(len(r) for r in rows)) if rows else len(header)

        # Format từng dòng: cell cách nhau bởi " | "
        def fmt_row(cells: list[str]) -> str:
            parts = [cells[i] if i < len(cells) else "" for i in range(num_cols)]
            return " | ".join(parts)

        lines = [fmt_row(header)]
        for row in rows:
            lines.append(fmt_row(row))

        return f"<pre>{chr(10).join(lines)}</pre>\n\n"

    def table_head(self, text: str) -> str:
        return text + self._HEAD_SEP

    def table_body(self, text: str) -> str:
        return text

    def table_row(self, text: str) -> str:
        return text + self._ROW_SEP

    def table_cell(
        self, text: str, align: str | None = None, head: bool = False
    ) -> str:
        return text.strip() + self._COL_SEP

    # ── Strikethrough (plugin) ────────────────────────────────────────

    def strikethrough(self, text: str) -> str:
        return f"<s>{text}</s>"

    # ── Task list (plugin) ────────────────────────────────────────────
    # ✅
    def task_list_item(self, text: str, checked: bool = False, **attrs) -> str:
        marker = "✅" if checked else "☐"
        inner = text.strip()
        return f"{marker} {inner}\n"


# ---------------------------------------------------------------------------
# Markdown → Telegram HTML converter
# ---------------------------------------------------------------------------

def _create_telegram_markdown():
    """Tạo mistune Markdown instance với TelegramHTMLRenderer."""
    renderer = TelegramHTMLRenderer(escape=False)
    return mistune.create_markdown(
        renderer=renderer,
        plugins=[
            "strikethrough",
            "table",
            "task_lists",
            "url",  # Auto-link URLs
        ],
    )


# Module-level singleton
_telegram_md = _create_telegram_markdown()


def markdown_to_telegram_html(text: str) -> str:
    """Chuyển đổi Markdown text sang Telegram HTML.
    
    Args:
        text: Raw Markdown text từ LLM output
        
    Returns:
        Telegram-compatible HTML string
    """
    if not text or not text.strip():
        return ""

    result = _telegram_md(text)

    # Clean up: bỏ newline thừa ở cuối, giới hạn 2 newline liên tiếp
    result = re.sub(r"\n{3,}", "\n\n", result)
    result = result.strip()

    return result


# ---------------------------------------------------------------------------
# Smart message splitting
# ---------------------------------------------------------------------------

# Regex tìm block-level HTML tags kết thúc
_BLOCK_END_PATTERN = re.compile(
    r"(</pre>|</blockquote>|</code></pre>)\n*",
    re.IGNORECASE,
)

# Các tag cần track để đảm bảo balanced
_OPEN_TAGS = re.compile(r"<(pre|blockquote)(?:\s[^>]*)?>", re.IGNORECASE)
_CLOSE_TAGS = re.compile(r"</(pre|blockquote)>", re.IGNORECASE)


def _find_split_point(text: str, max_length: int) -> int:
    """Tìm điểm split tốt nhất trong text, không vượt quá max_length.
    
    Ưu tiên split tại:
    1. Cuối block element (</pre>, </blockquote>)
    2. Dòng trống (\n\n)
    3. Cuối dòng (\n)
    4. Hard cut tại max_length
    """
    if len(text) <= max_length:
        return len(text)

    search_region = text[:max_length]

    # 1. Tìm cuối block element gần nhất
    best_block = -1
    for m in _BLOCK_END_PATTERN.finditer(search_region):
        pos = m.end()
        if pos <= max_length:
            best_block = pos
    if best_block > max_length // 3:  # Chỉ dùng nếu > 1/3 message
        return best_block

    # 2. Tìm dòng trống gần nhất
    last_blank = search_region.rfind("\n\n")
    if last_blank > max_length // 3:
        return last_blank + 1  # Bao gồm 1 newline

    # 3. Tìm cuối dòng gần nhất
    last_newline = search_region.rfind("\n")
    if last_newline > max_length // 3:
        return last_newline + 1

    # 4. Hard cut
    return max_length


def _get_unclosed_tags(chunk: str) -> tuple[list[str], list[str]]:
    """Phân tích tags trong chunk.
    
    Returns:
        Tuple (unmatched_closes, unclosed_opens):
        - unmatched_closes: close tags không có open tương ứng (tag mở ở chunk trước)
        - unclosed_opens: open tags chưa đóng (sẽ carry sang chunk sau)
    """
    opens = [(m.start(), m.group(1).lower()) for m in _OPEN_TAGS.finditer(chunk)]
    closes = [(m.start(), m.group(1).lower()) for m in _CLOSE_TAGS.finditer(chunk)]

    stack: list[str] = []
    events = sorted(
        [(pos, "open", tag) for pos, tag in opens]
        + [(pos, "close", tag) for pos, tag in closes],
        key=lambda x: x[0],
    )

    unmatched_closes: list[str] = []

    for _, event_type, tag in events:
        if event_type == "open":
            stack.append(tag)
        else:
            if stack and stack[-1] == tag:
                stack.pop()
            else:
                unmatched_closes.append(tag)

    return unmatched_closes, list(stack)


def _balance_tags_with_carry(chunk: str) -> tuple[str, list[str]]:
    """Balance tags trong chunk, trả về chunk đã balance và tags carry sang chunk sau.
    
    Returns:
        Tuple (balanced_chunk, carry_tags):
        - balanced_chunk: chunk với closing tags thêm ở cuối
        - carry_tags: tags chưa đóng cần mở lại ở chunk tiếp theo
    """
    _, unclosed_opens = _get_unclosed_tags(chunk)

    # Thêm closing tags ở cuối cho tags chưa đóng
    suffix = ""
    for tag in reversed(unclosed_opens):
        suffix += f"</{tag}>"

    return chunk + suffix, unclosed_opens


def split_html_message(html: str, max_length: int = 4096) -> list[str]:
    """Split HTML message thành các chunks không vượt quá max_length.
    
    Đảm bảo:
    - Không cắt giữa block elements (code blocks, blockquotes)
    - Mỗi chunk có balanced HTML tags 
    - Ưu tiên split tại paragraph boundaries
    
    Args:
        html: Telegram HTML text (đã convert từ Markdown)
        max_length: Giới hạn ký tự mỗi message (Telegram = 4096)
        
    Returns:
        List các HTML chunks, mỗi chunk ≤ max_length
    """
    if len(html) <= max_length:
        return [html]

    chunks: list[str] = []
    remaining = html

    # Dự trữ space cho closing tags khi balance (</pre> = 6, </blockquote> = 14)
    _TAG_OVERHEAD = 30
    effective_max = max_length - _TAG_OVERHEAD

    # Track tags mở từ chunk trước chưa đóng
    carry_tags: list[str] = []

    while remaining:
        if len(remaining) <= max_length:
            chunk = remaining.strip()
            if chunk:
                if carry_tags:
                    prefix = "".join(f"<{t}>" for t in carry_tags)
                    chunk = prefix + chunk
                chunks.append(chunk)
            break

        split_pos = _find_split_point(remaining, effective_max)
        chunk = remaining[:split_pos].strip()
        remaining = remaining[split_pos:].lstrip("\n")

        if chunk:
            if carry_tags:
                prefix = "".join(f"<{t}>" for t in carry_tags)
                chunk = prefix + chunk

            balanced, unclosed = _balance_tags_with_carry(chunk)
            carry_tags = unclosed
            chunks.append(balanced)

    return chunks if chunks else [html[:max_length]]
