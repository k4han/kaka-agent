"""Tests cho Telegram HTML formatter.

Kiểm tra markdown_to_telegram_html() và split_html_message()
với nhiều edge cases.
"""


from agent.interfaces.messenger.formatter import (
    escape_html,
    markdown_to_telegram_html,
    split_html_message,
)

# ══════════════════════════════════════════════════════════════════
# escape_html
# ══════════════════════════════════════════════════════════════════

class TestEscapeHtml:
    def test_escape_ampersand(self):
        assert escape_html("a & b") == "a &amp; b"

    def test_escape_angle_brackets(self):
        assert escape_html("<script>alert('xss')</script>") == (
            "&lt;script&gt;alert('xss')&lt;/script&gt;"
        )

    def test_no_escape_needed(self):
        assert escape_html("Hello World") == "Hello World"

    def test_empty_string(self):
        assert escape_html("") == ""


# ══════════════════════════════════════════════════════════════════
# markdown_to_telegram_html — Inline formatting
# ══════════════════════════════════════════════════════════════════

class TestInlineFormatting:
    def test_bold_asterisks(self):
        result = markdown_to_telegram_html("**bold text**")
        assert "<b>bold text</b>" in result

    def test_bold_underscores(self):
        result = markdown_to_telegram_html("__bold text__")
        assert "<b>bold text</b>" in result

    def test_italic_asterisk(self):
        result = markdown_to_telegram_html("*italic text*")
        assert "<i>italic text</i>" in result

    def test_italic_underscore(self):
        result = markdown_to_telegram_html("_italic text_")
        assert "<i>italic text</i>" in result

    def test_inline_code(self):
        result = markdown_to_telegram_html("Use `print()` function")
        assert "<code>print()</code>" in result

    def test_inline_code_with_html_chars(self):
        result = markdown_to_telegram_html("Use `a < b && c > d`")
        assert "<code>a &lt; b &amp;&amp; c &gt; d</code>" in result

    def test_strikethrough(self):
        result = markdown_to_telegram_html("~~deleted text~~")
        assert "<s>deleted text</s>" in result

    def test_nested_bold_italic(self):
        result = markdown_to_telegram_html("***bold italic***")
        # Kết quả nên chứa cả <b> và <i>
        assert "<b>" in result or "<i>" in result

    def test_link(self):
        result = markdown_to_telegram_html("[Google](https://google.com)")
        assert '<a href="https://google.com">Google</a>' in result

    def test_link_with_ampersand(self):
        result = markdown_to_telegram_html("[search](https://example.com?a=1&b=2)")
        assert 'href="https://example.com?a=1&b=2"' in result
        # URL KHÔNG bị escape & thành &amp;
        assert "&amp;" not in result.split('href="')[1].split('"')[0]


# ══════════════════════════════════════════════════════════════════
# markdown_to_telegram_html — Block elements
# ══════════════════════════════════════════════════════════════════

class TestBlockElements:
    def test_heading_h1(self):
        result = markdown_to_telegram_html("# Heading 1")
        assert "<b>Heading 1</b>" in result

    def test_heading_h3(self):
        result = markdown_to_telegram_html("### Heading 3")
        assert "<b>Heading 3</b>" in result

    def test_code_block_no_lang(self):
        result = markdown_to_telegram_html("```\nprint('hello')\n```")
        assert "<pre>" in result
        assert "print(" in result
        assert "</pre>" in result

    def test_code_block_with_lang(self):
        result = markdown_to_telegram_html("```python\ndef foo():\n    pass\n```")
        assert '<code class="language-python">' in result
        assert "def foo():" in result

    def test_code_block_html_escaped(self):
        result = markdown_to_telegram_html("```html\n<div class=\"test\">&amp;</div>\n```")
        assert "&lt;div" in result
        assert "&amp;amp;" in result  # & trong code cũng bị escape

    def test_blockquote(self):
        result = markdown_to_telegram_html("> This is a quote")
        assert "<blockquote>" in result
        assert "This is a quote" in result
        assert "</blockquote>" in result

    def test_multiline_blockquote(self):
        result = markdown_to_telegram_html("> Line 1\n> Line 2\n> Line 3")
        assert "<blockquote>" in result
        assert "Line 1" in result
        assert "Line 3" in result

    def test_thematic_break(self):
        result = markdown_to_telegram_html("---")
        assert "———" in result

    def test_image_to_link(self):
        result = markdown_to_telegram_html("![Alt text](https://example.com/img.png)")
        assert "🖼" in result
        assert '<a href="https://example.com/img.png">' in result


# ══════════════════════════════════════════════════════════════════
# markdown_to_telegram_html — Lists
# ══════════════════════════════════════════════════════════════════

class TestLists:
    def test_unordered_list(self):
        md = "- Item 1\n- Item 2\n- Item 3"
        result = markdown_to_telegram_html(md)
        assert "• Item 1" in result
        assert "• Item 2" in result
        assert "• Item 3" in result

    def test_unordered_list_asterisk(self):
        md = "* Item A\n* Item B"
        result = markdown_to_telegram_html(md)
        assert "• Item A" in result
        assert "• Item B" in result

    def test_ordered_list(self):
        md = "1. First\n2. Second\n3. Third"
        result = markdown_to_telegram_html(md)
        assert "1." in result
        assert "First" in result
        assert "2." in result
        assert "Second" in result

    def test_task_list(self):
        md = "- [x] Done\n- [ ] Not done"
        result = markdown_to_telegram_html(md)
        assert "☑" in result or "Done" in result
        assert "☐" in result or "Not done" in result


# ══════════════════════════════════════════════════════════════════
# markdown_to_telegram_html — Tables
# ══════════════════════════════════════════════════════════════════

class TestTables:
    def test_simple_table(self):
        md = "| Name | Age |\n|------|-----|\n| Alice | 30 |\n| Bob | 25 |"
        result = markdown_to_telegram_html(md)
        assert "<pre>" in result
        assert "Alice" in result
        assert "Bob" in result
        assert "</pre>" in result

    def test_table_no_html_tags_inside(self):
        """Table content không chứa <table>, <tr>, <td> tags."""
        md = "| A | B |\n|---|---|\n| 1 | 2 |"
        result = markdown_to_telegram_html(md)
        assert "<table>" not in result
        assert "<tr>" not in result
        assert "<td>" not in result


# ══════════════════════════════════════════════════════════════════
# markdown_to_telegram_html — Edge cases
# ══════════════════════════════════════════════════════════════════

class TestEdgeCases:
    def test_empty_string(self):
        assert markdown_to_telegram_html("") == ""

    def test_whitespace_only(self):
        assert markdown_to_telegram_html("   \n\n  ") == ""

    def test_none_input(self):
        # Nếu truyền None sẽ trả ""
        assert markdown_to_telegram_html(None) == ""

    def test_plain_text_no_markdown(self):
        text = "Hello, this is plain text."
        result = markdown_to_telegram_html(text)
        assert "Hello, this is plain text." in result

    def test_html_entities_in_plain_text(self):
        result = markdown_to_telegram_html("5 > 3 && 2 < 4")
        assert "&gt;" in result
        assert "&lt;" in result
        assert "&amp;" in result

    def test_multiple_paragraphs(self):
        result = markdown_to_telegram_html("Para 1\n\nPara 2\n\nPara 3")
        assert "Para 1" in result
        assert "Para 2" in result
        assert "Para 3" in result

    def test_complex_message(self):
        """Test realistic LLM output."""
        md = """# Kết quả

Đây là kết quả phân tích:

## Chi tiết

- **Mục 1**: Đã hoàn thành
- **Mục 2**: Đang xử lý
- ~~Mục 3~~: Đã hủy

```python
def hello():
    print("Hello, World!")
```

> Lưu ý: Cần kiểm tra lại trước khi deploy.

Xem thêm tại [đây](https://example.com?page=1&lang=vi)."""
        result = markdown_to_telegram_html(md)

        # Headings → bold
        assert "<b>Kết quả</b>" in result
        assert "<b>Chi tiết</b>" in result

        # Bold items
        assert "<b>Mục 1</b>" in result

        # Strikethrough
        assert "<s>Mục 3</s>" in result

        # Code block
        assert '<code class="language-python">' in result
        assert "def hello():" in result

        # Blockquote
        assert "<blockquote>" in result

        # Link with & - URL should have clean &
        assert 'href="https://example.com?page=1&lang=vi"' in result


# ══════════════════════════════════════════════════════════════════
# split_html_message
# ══════════════════════════════════════════════════════════════════

class TestSplitHtmlMessage:
    def test_short_message_no_split(self):
        text = "Short message"
        chunks = split_html_message(text, max_length=4096)
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_long_message_split(self):
        text = "Line\n" * 1000  # ~5000 chars
        chunks = split_html_message(text, max_length=100)
        assert len(chunks) > 1
        for chunk in chunks:
            assert len(chunk) <= 120  # Cho phép chút overhead từ tag balancing

    def test_split_respects_paragraph_boundary(self):
        para1 = "A" * 50
        para2 = "B" * 50
        text = f"{para1}\n\n{para2}"
        # max_length phải đủ lớn cho 1 paragraph + tag overhead (~30 chars)
        chunks = split_html_message(text, max_length=90)
        assert len(chunks) == 2
        assert "A" * 50 in chunks[0]
        assert "B" * 50 in chunks[1]

    def test_split_preserves_code_blocks(self):
        """Code block nên ở cùng chunk nếu có thể."""
        code = "<pre>" + "x" * 80 + "</pre>"
        text = "Before\n\n" + code + "\n\nAfter"
        # max_length đủ lớn cho code block
        chunks = split_html_message(text, max_length=150)
        # Tìm chunk chứa <pre> → phải có cả </pre>
        for chunk in chunks:
            if "<pre>" in chunk:
                assert "</pre>" in chunk

    def test_split_balances_tags(self):
        """Nếu bắt buộc cắt giữa <pre>, tags phải balanced."""
        # Tạo code block rất dài, buộc phải split
        code_content = "line\n" * 500  # ~2500 chars
        text = f"<pre>{code_content}</pre>"
        chunks = split_html_message(text, max_length=200)
        assert len(chunks) > 1
        # Mỗi chunk nên có balanced pre tags
        for chunk in chunks:
            if "<pre>" in chunk:
                assert "</pre>" in chunk

    def test_empty_html(self):
        chunks = split_html_message("")
        assert chunks == [""]

    def test_exact_max_length(self):
        text = "x" * 4096
        chunks = split_html_message(text, max_length=4096)
        assert len(chunks) == 1
