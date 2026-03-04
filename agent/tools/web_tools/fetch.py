"""Web fetch operations - fetch and clean content from URLs."""

import logging
import random
import re
import time
from typing import List, Optional, Union
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, NavigableString
from markdownify import markdownify as md
from pydantic import BaseModel, Field
from requests.exceptions import SSLError

from .utils import _BROWSER_PROFILES, build_headers

# Try import curl_cffi for TLS fingerprint bypass
try:
    from curl_cffi import requests as cffi_requests
    HAS_CURL_CFFI = True
except ImportError:
    HAS_CURL_CFFI = False

logger = logging.getLogger(__name__)

# ===================== Pydantic Input Schemas =====================

class WebFetchInput(BaseModel):
    url: Union[str, List[str]] = Field(description="URL or list of URLs to fetch content from")
    max_length: int = Field(default=10000, description="Maximum content length to return per URL")


# ===================== Cleaning Functions =====================

_JUNK_ATTR_RE = re.compile(
    r"cookie|consent|popup|modal|banner|advertis|ad-slot|ad-container|adsbygoogle|"
    r"sidebar|breadcrumb|social|share|newsletter|signup|sign-up|subscribe|"
    r"related[-_]?posts|recommended|comment|disqus|pagination|pager|"
    r"sticky[-_]?bar|notification|alert|promo|overlay|widget|toolbar|navigation",
    re.IGNORECASE,
)

_JUNK_TAGS = {
    "script", "style", "nav", "footer", "header", "aside", "noscript",
    "iframe", "svg", "button", "select", "input", "textarea",
}

_NAV_URL_RE = re.compile(
    r"/tag/|/tags/|/category/|/categories/|/page/\d|/author/|"
    r"\?page=|#comment|/login|/signup|/register|/cart|/checkout",
    re.IGNORECASE,
)

_MAX_TABLE_ROWS = 15


def _clean_html_deep(soup: BeautifulSoup) -> None:
    """Remove junk elements from HTML."""
    # Strip junk tags
    for el in soup.find_all(list(_JUNK_TAGS)):
        el.decompose()

    # Strip elements by class/id pattern
    for el in soup.find_all(True):
        if not hasattr(el, "attrs") or el.attrs is None:
            continue
        classes = " ".join(el.get("class", []))
        el_id = el.get("id", "")
        attr_text = f"{classes} {el_id}"
        if attr_text.strip() and _JUNK_ATTR_RE.search(attr_text):
            el.decompose()

    # Remove hidden elements
    for el in soup.find_all(
        style=re.compile(r"display:\s*none|visibility:\s*hidden", re.IGNORECASE)
    ):
        el.decompose()

    # Remove elements with certain roles
    for el in soup.find_all(attrs={"role": re.compile(r"^(navigation|complementary|banner|search)$", re.IGNORECASE)}):
        el.decompose()


def _process_links(soup: BeautifulSoup, page_domain: str) -> None:
    """Keep external links, unwrap internal/navigation links."""
    for a_tag in list(soup.find_all("a", href=True)):
        href = a_tag["href"]

        if not href or href.startswith(("#", "javascript:")):
            a_tag.unwrap()
            continue

        parsed = urlparse(href)
        link_domain = parsed.netloc.lower().replace("www.", "")

        is_internal = not parsed.netloc or link_domain == page_domain
        is_nav = bool(_NAV_URL_RE.search(href))

        if is_internal or is_nav:
            a_tag.unwrap()


def _is_key_value_table(rows) -> bool:
    """Detect if table is key-value format."""
    if not rows:
        return False
    two_col_count = 0
    total = 0
    for row in rows[:10]:
        cells = row.find_all(["td", "th"])
        if not cells:
            continue
        total += 1
        if len(cells) == 2:
            two_col_count += 1
    return total > 0 and (two_col_count / total) >= 0.7


def _process_tables(soup: BeautifulSoup) -> None:
    """Convert HTML tables to compact text."""
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            table.decompose()
            continue

        headers: list[str] = []
        first_row = rows[0]
        th_cells = first_row.find_all("th")
        if th_cells:
            headers = [th.get_text(strip=True) for th in th_cells]
            data_rows = rows[1:]
        else:
            data_rows = rows

        is_key_value = _is_key_value_table(data_rows)

        lines: list[str] = []
        for row in data_rows:
            cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
            if not any(cells):
                continue

            if is_key_value and len(cells) == 2:
                key, val = cells[0].rstrip(":"), cells[1]
                if key and val:
                    lines.append(f"- {key}: {val}")
                elif key:
                    lines.append(f"- {key}")
            elif headers and len(cells) == len(headers):
                parts = [f"{h}: {c}" for h, c in zip(headers, cells) if c]
                if parts:
                    lines.append(f"- {'; '.join(parts)}")
            else:
                non_empty = [c for c in cells if c]
                if non_empty:
                    lines.append(f"- {'; '.join(non_empty)}")

            if len(lines) >= _MAX_TABLE_ROWS:
                remaining = sum(
                    1 for r in data_rows[data_rows.index(row) + 1:]
                    if any(td.get_text(strip=True) for td in r.find_all(["td", "th"]))
                )
                if remaining > 0:
                    lines.append(f"  [{remaining} more rows]")
                break

        if lines:
            replacement = NavigableString("\n".join(lines))
            table.replace_with(replacement)
        else:
            table.decompose()


def _clean_markdown(text: str, title: str = "") -> str:
    """Post-process markdown: remove noise, optimize for AI."""
    lines = text.split("\n")
    cleaned: list[str] = []
    prev_empty = False
    title_lower = title.lower().strip() if title else ""

    for line in lines:
        stripped = line.strip()

        if stripped in ("---", "***", "===", "- - -", "* * *"):
            continue

        line = line.replace("¶", "").replace("§", "")

        if re.search(r"!\[[^\]]*\]\([^)]+\)", stripped):
            def _replace_img(m: re.Match) -> str:
                alt = m.group(1).strip()
                skip_alts = {"image", "photo", "picture", "img", "logo", "icon", ""}
                if alt.lower() in skip_alts or len(alt.split()) < 4:
                    return ""
                return alt
            line = re.sub(r"!\[([^\]]*)\]\([^)]+\)", _replace_img, line)
            if not line.strip():
                continue

        if title_lower and stripped.startswith("#"):
            heading_text = stripped.lstrip("#").strip().lower()
            if heading_text == title_lower:
                continue

        if (
            0 < len(stripped) < 5
            and not stripped.startswith(("#", "-", "*", ">", "|"))
            and not stripped[0].isdigit()
        ):
            continue

        is_empty = not stripped
        if is_empty and prev_empty:
            continue

        cleaned.append(line.rstrip())
        prev_empty = is_empty

    return "\n".join(cleaned).strip()


def _smart_truncate(text: str, max_length: int) -> str:
    """Truncate at paragraph or sentence boundaries."""
    if len(text) <= max_length:
        return text

    remaining = len(text) - max_length
    cut_point = -1

    pos = text.rfind("\n\n", 0, max_length)
    if pos > max_length * 0.5:
        cut_point = pos

    if cut_point < 0:
        for sep in (". ", ".\n", "? ", "!\n", "; "):
            pos = text.rfind(sep, 0, max_length)
            if pos > max_length * 0.5:
                cut_point = pos + len(sep)
                break

    if cut_point < 0:
        cut_point = max_length

    return text[:cut_point].rstrip() + f"\n\n[Truncated - {remaining:,} more characters]"


# ===================== Fetch Functions =====================

def fetch_url(
    url: str,
    max_length: int = 10000,
    timeout: int = 30,
    max_retries: int = 3,
) -> str:
    """
    Fetch content from a URL and convert to clean text.
    
    Args:
        url: URL to fetch
        max_length: Maximum content length to return
        timeout: Request timeout in seconds
        max_retries: Max retry attempts
        
    Returns:
        Clean text content or error message
    """
    try:
        parsed = urlparse(url)
        if not parsed.scheme:
            url = "https://" + url
        elif parsed.scheme not in ["http", "https"]:
            return f"Error: Invalid URL scheme '{parsed.scheme}'."

        page_domain = urlparse(url).netloc.lower().replace("www.", "")
        session = requests.Session()

        profiles = random.sample(_BROWSER_PROFILES, len(_BROWSER_PROFILES))

        # Try curl_cffi first
        if HAS_CURL_CFFI:
            headers = build_headers(profiles[0])
            try:
                resp = cffi_requests.get(
                    url,
                    headers=headers,
                    timeout=timeout,
                    allow_redirects=True,
                    impersonate="chrome131",
                    verify=True,
                )
                if resp.status_code == 200:
                    return _process_response(resp, url, page_domain, max_length)
            except Exception:
                try:
                    resp = cffi_requests.get(
                        url,
                        headers=headers,
                        timeout=timeout,
                        allow_redirects=True,
                        impersonate="chrome131",
                        verify=False,
                    )
                    if resp.status_code == 200:
                        return _process_response(resp, url, page_domain, max_length)
                except Exception as e:
                    logger.debug("curl_cffi failed for %s: %s", url, e)

        # Fallback to requests
        last_error = None
        for attempt in range(max_retries):
            profile = profiles[attempt % len(profiles)]
            referer = f"https://www.google.com/search?q={urlparse(url).netloc}" if attempt >= 1 else None
            headers = build_headers(profile, referer=referer)

            try:
                try:
                    resp = session.get(url, headers=headers, timeout=timeout, verify=True)
                except SSLError:
                    resp = session.get(url, headers=headers, timeout=timeout, verify=False)

                if resp.status_code == 200:
                    return _process_response(resp, url, page_domain, max_length)
                if resp.status_code == 403:
                    last_error = resp
                    time.sleep(0.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return _process_response(resp, url, page_domain, max_length)
            except requests.exceptions.RequestException as e:
                last_error = e
                if attempt < max_retries - 1:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise

        if isinstance(last_error, requests.Response):
            last_error.raise_for_status()

    except requests.exceptions.Timeout:
        return f"Error: Request timed out after {timeout} seconds"
    except requests.exceptions.ConnectionError:
        return f"Error: Could not connect to '{url}'"
    except requests.exceptions.HTTPError as e:
        status = getattr(e.response, "status_code", "unknown")
        reason = getattr(e.response, "reason", str(e))
        return f"Error: HTTP {status} - {reason}"
    except Exception as e:
        return f"Error fetching URL: {str(e)}"

    return f"Error: Failed after {max_retries} retries"


def _process_response(response: requests.Response, url: str, page_domain: str, max_length: int) -> str:
    """Process HTTP response and extract clean content."""
    content_type = response.headers.get("Content-Type", "")

    if "text/plain" in content_type:
        content = response.text.strip()
        content = _smart_truncate(content, max_length)
        return f"Source: {url}\n\n{content}"

    if "text/html" not in content_type:
        return (
            f"Source: {url}\n"
            f"Content-Type: {content_type}\n"
            f"Size: {len(response.content):,} bytes\n"
            f"(Binary content not displayed)"
        )

    soup = BeautifulSoup(response.text, "html.parser")

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    _clean_html_deep(soup)

    main = soup.find("main") or soup.find("article") or soup.find("body") or soup
    _process_links(main, page_domain)
    _process_tables(main)

    markdown_text = md(str(main), heading_style="ATX", bullets="-")
    markdown_text = _clean_markdown(markdown_text, title=title)
    markdown_text = _smart_truncate(markdown_text, max_length)

    header = f"Source: {url}"
    if title:
        header += f"\nTitle: {title}"

    return f"{header}\n\n{markdown_text}"
