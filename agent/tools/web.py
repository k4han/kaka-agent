import logging
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Union
from urllib.parse import urlparse

import requests
from requests.exceptions import SSLError
from bs4 import BeautifulSoup, NavigableString
from langchain_core.tools import StructuredTool
from markdownify import markdownify as md
from pydantic import BaseModel, Field

# Thử import curl_cffi (bypass TLS fingerprint - giải quyết phần lớn 403)
try:
    from curl_cffi import requests as cffi_requests
    HAS_CURL_CFFI = True
except ImportError:
    HAS_CURL_CFFI = False

logger = logging.getLogger(__name__)

# ===================== Browser Profiles =====================

_BROWSER_PROFILES = [
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Sec-Ch-Ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"macOS"',
    },
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
    },
]


def _build_headers(profile: dict, referer: Optional[str] = None) -> dict:
    """Tạo headers đầy đủ giả lập browser thật."""
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none" if not referer else "cross-site",
        "Sec-Fetch-User": "?1",
        "Cache-Control": "max-age=0",
        "DNT": "1",
    }
    headers.update(profile)
    if referer:
        headers["Referer"] = referer
    return headers


# ===================== Content Cleaning Helpers =====================

# Regex patterns cho các element rác (match class/id)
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


def _clean_html_deep(soup: BeautifulSoup) -> None:
    """Loại bỏ sâu các element rác: tag-level + class/id pattern."""
    # 1. Strip junk tags
    for el in soup.find_all(list(_JUNK_TAGS)):
        el.decompose()

    # 2. Strip elements by class/id pattern
    for el in soup.find_all(True):
        # Skip elements already decomposed (detached by parent decompose)
        if not hasattr(el, "attrs") or el.attrs is None:
            continue
        classes = " ".join(el.get("class", []))
        el_id = el.get("id", "")
        attr_text = f"{classes} {el_id}"
        if attr_text.strip() and _JUNK_ATTR_RE.search(attr_text):
            el.decompose()

    # 3. Remove hidden elements
    for el in soup.find_all(
        style=re.compile(r"display:\s*none|visibility:\s*hidden", re.IGNORECASE)
    ):
        el.decompose()

    # 4. Remove elements with role="navigation" or role="complementary"
    for el in soup.find_all(attrs={"role": re.compile(r"^(navigation|complementary|banner|search)$", re.IGNORECASE)}):
        el.decompose()


def _process_links(soup: BeautifulSoup, page_domain: str) -> None:
    """Giữ external links (tài liệu tham khảo), unwrap internal/navigation links."""
    for a_tag in list(soup.find_all("a", href=True)):
        href = a_tag["href"]

        # Anchor links, javascript, empty → unwrap
        if not href or href.startswith(("#", "javascript:")):
            a_tag.unwrap()
            continue

        parsed = urlparse(href)
        link_domain = parsed.netloc.lower().replace("www.", "")

        is_internal = not parsed.netloc or link_domain == page_domain
        is_nav = bool(_NAV_URL_RE.search(href))

        if is_internal or is_nav:
            a_tag.unwrap()


_MAX_TABLE_ROWS = 15


def _process_tables(soup: BeautifulSoup) -> None:
    """
    Chuyển bảng HTML thành text compact tối ưu cho AI.

    Strategies theo loại bảng:
    - 2 cột (key-value): ``- Key: Value`` (phổ biến nhất: infobox, spec table)
    - Nhiều cột có header: ``- H1: V1; H2: V2`` (dùng ``;`` tránh nhầm markdown ``|``)
    - Nhiều cột không header: ``- V1; V2; V3``
    - Bảng lớn (>15 rows): truncate + thông báo
    """
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            table.decompose()
            continue

        # Extract headers từ <th> ở row đầu tiên
        headers: list[str] = []
        first_row = rows[0]
        th_cells = first_row.find_all("th")
        if th_cells:
            headers = [th.get_text(strip=True) for th in th_cells]
            data_rows = rows[1:]
        else:
            # Kiểm tra xem row đầu có chứa <th> lẫn <td> không (bảng key-value)
            data_rows = rows

        # Detect bảng 2 cột (key-value pattern)
        is_key_value = _is_key_value_table(data_rows)

        lines: list[str] = []
        truncated = False
        for row in data_rows:
            cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
            # Bỏ row rỗng
            if not any(cells):
                continue

            if is_key_value and len(cells) == 2:
                # Key-value: "- Key: Value"
                key, val = cells[0].rstrip(":"), cells[1]
                if key and val:
                    lines.append(f"- {key}: {val}")
                elif key:
                    lines.append(f"- {key}")
            elif headers and len(cells) == len(headers):
                # Nhiều cột có header: "- H1: V1; H2: V2"
                parts = [f"{h}: {c}" for h, c in zip(headers, cells) if c]
                if parts:
                    lines.append(f"- {'; '.join(parts)}")
            else:
                # Không header: "- V1; V2; V3"
                non_empty = [c for c in cells if c]
                if non_empty:
                    lines.append(f"- {'; '.join(non_empty)}")

            # Truncate bảng quá lớn
            if len(lines) >= _MAX_TABLE_ROWS:
                remaining = sum(
                    1 for r in data_rows[data_rows.index(row) + 1:]
                    if any(td.get_text(strip=True) for td in r.find_all(["td", "th"]))
                )
                if remaining > 0:
                    lines.append(f"  [{remaining} more rows]")
                    truncated = True
                break

        if lines:
            replacement = NavigableString("\n".join(lines))
            table.replace_with(replacement)
        else:
            table.decompose()


def _is_key_value_table(rows) -> bool:
    """Detect xem bảng có phải dạng 2 cột key-value không."""
    if not rows:
        return False
    two_col_count = 0
    total = 0
    for row in rows[:10]:  # Chỉ check 10 rows đầu
        cells = row.find_all(["td", "th"])
        if not cells:
            continue
        total += 1
        if len(cells) == 2:
            two_col_count += 1
    # Nếu >=70% rows có 2 cột → key-value table
    return total > 0 and (two_col_count / total) >= 0.7


def _clean_markdown(text: str, title: str = "") -> str:
    """Post-process markdown output: loại bỏ noise, tối ưu cho AI đọc."""
    lines = text.split("\n")
    cleaned: list[str] = []
    prev_empty = False
    title_lower = title.lower().strip() if title else ""

    for line in lines:
        stripped = line.strip()

        # Bỏ decorative HR
        if stripped in ("---", "***", "===", "- - -", "* * *"):
            continue

        # Bỏ pilcrow / anchor ký tự (¶, §)
        line = line.replace("¶", "").replace("§", "")

        # Xử lý hình ảnh markdown: giữ alt text nếu >=4 từ có ý nghĩa, bỏ nếu không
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

        # Bỏ heading trùng title trang (thường là h1 lặp lại)
        if title_lower and stripped.startswith("#"):
            heading_text = stripped.lstrip("#").strip().lower()
            if heading_text == title_lower:
                continue

        # Bỏ dòng quá ngắn đứng đơn lẻ (breadcrumb, "Home", "Menu"...)
        if (
            0 < len(stripped) < 5
            and not stripped.startswith(("#", "-", "*", ">", "|"))
            and not stripped[0].isdigit()
        ):
            continue

        # Collapse blank lines liên tiếp
        is_empty = not stripped
        if is_empty and prev_empty:
            continue

        cleaned.append(line.rstrip())
        prev_empty = is_empty

    return "\n".join(cleaned).strip()


def _smart_truncate(text: str, max_length: int) -> str:
    """Truncate thông minh: cắt tại ranh giới paragraph hoặc câu, không cắt ngang."""
    if len(text) <= max_length:
        return text

    remaining = len(text) - max_length
    cut_point = -1

    # Ưu tiên cắt tại paragraph break (\n\n)
    pos = text.rfind("\n\n", 0, max_length)
    if pos > max_length * 0.5:
        cut_point = pos

    # Fallback: cắt tại ranh giới câu
    if cut_point < 0:
        for sep in (". ", ".\n", "? ", "!\n", "; "):
            pos = text.rfind(sep, 0, max_length)
            if pos > max_length * 0.5:
                cut_point = pos + len(sep)
                break

    # Fallback cuối: cắt tại max_length
    if cut_point < 0:
        cut_point = max_length

    return text[:cut_point].rstrip() + f"\n\n[Truncated - {remaining:,} more characters]"


# ===================== Pydantic Input Schemas =====================

class WebFetchInput(BaseModel):
    url: Union[str, List[str]] = Field(description="URL or list of URLs to fetch content from")
    max_length: int = Field(default=10000, description="Maximum content length to return per URL")


class WebSearchInput(BaseModel):
    query: Union[str, List[str]] = Field(description="Search query or list of queries")
    num_results: int = Field(default=5, description="Number of results to return (max 10)")


# ===================== WebToolkit Class =====================

class WebToolkit:
    """
    Toolkit for web operations.

    Provides tools for:
    - Fetching content from URLs (converts HTML to Markdown)
    - Searching the web using DuckDuckGo

    Anti-bot bypass strategies (thứ tự ưu tiên):
    1. curl_cffi với TLS fingerprint giả lập Chrome (nếu có)
    2. requests.Session với full browser headers + cookies
    3. Retry với Referer từ Google (giả lập click từ kết quả tìm kiếm)
    4. Retry với browser profile khác

    Usage:
        toolkit = WebToolkit()
        tools = toolkit.get_tools()
    """

    def __init__(self, timeout: int = 30, max_retries: int = 3):
        """
        Initialize WebToolkit.

        Args:
            timeout: Request timeout in seconds
            max_retries: Số lần retry tối đa khi bị 403
        """
        self.timeout = timeout
        self.max_retries = max_retries
        self._session: Optional[requests.Session] = None

    @property
    def session(self) -> requests.Session:
        """Lazy-init session để giữ cookies giữa các request."""
        if self._session is None:
            self._session = requests.Session()
        return self._session

    def _fetch_with_curl_cffi(self, url: str, headers: dict, verify: bool = True) -> Optional[requests.Response]:
        """Fetch bằng curl_cffi - bypass TLS fingerprint."""
        if not HAS_CURL_CFFI:
            return None
        try:
            # impersonate Chrome để có TLS fingerprint giống browser thật
            resp = cffi_requests.get(
                url,
                headers=headers,
                timeout=self.timeout,
                allow_redirects=True,
                impersonate="chrome131",
                verify=verify,
            )
            if resp.status_code == 200:
                return resp
            logger.debug("curl_cffi got status %d for %s", resp.status_code, url)
            return None
        except Exception as e:
            logger.debug("curl_cffi failed for %s: %s", url, e)
            return None

    def _fetch_with_requests(self, url: str, headers: dict, verify: bool = True) -> requests.Response:
        """Fetch bằng requests.Session (giữ cookies)."""
        return self.session.get(
            url,
            headers=headers,
            timeout=self.timeout,
            allow_redirects=True,
            verify=verify,
        )

    def _fetch_with_retries(self, url: str) -> requests.Response:
        """
        Thử fetch URL với nhiều strategy để bypass 403.

        Strategies theo thứ tự:
        1. curl_cffi (TLS fingerprint bypass) - nếu có
        2. requests với profile ngẫu nhiên
        3. requests với Referer từ Google
        4. requests với profile khác
        """
        profiles = random.sample(_BROWSER_PROFILES, len(_BROWSER_PROFILES))

        # Strategy 1: curl_cffi (bypass TLS fingerprint - hiệu quả nhất)
        if HAS_CURL_CFFI:
            headers = _build_headers(profiles[0])
            # Try with verify=True first
            resp = self._fetch_with_curl_cffi(url, headers, verify=True)
            if resp is not None:
                return resp
            
            # If failed, try with verify=False (fallback for SSL issues)
            logger.info("curl_cffi (verify=True) failed, retrying with verify=False for %s", url)
            resp = self._fetch_with_curl_cffi(url, headers, verify=False)
            if resp is not None:
                 return resp

            logger.info("curl_cffi failed, falling back to requests for %s", url)

        last_error = None
        for attempt in range(self.max_retries):
            profile = profiles[attempt % len(profiles)]

            # Thêm Referer từ Google từ lần thử thứ 2
            referer = None
            if attempt >= 1:
                referer = f"https://www.google.com/search?q={urlparse(url).netloc}"

            headers = _build_headers(profile, referer=referer)

            try:
                # Try with verify=True
                try:
                    resp = self._fetch_with_requests(url, headers, verify=True)
                except SSLError:
                    logger.warning(f"SSLError for {url}, retrying with verify=False")
                    resp = self._fetch_with_requests(url, headers, verify=False)

                if resp.status_code == 200:
                    return resp
                if resp.status_code == 403:
                    last_error = resp
                    logger.debug(
                        "Attempt %d/%d got 403 for %s, retrying...",
                        attempt + 1, self.max_retries, url,
                    )
                    # Delay ngắn giữa các lần retry
                    time.sleep(0.5 * (attempt + 1))
                    continue
                # Các status code khác: trả về luôn
                resp.raise_for_status()
                return resp
            except requests.exceptions.HTTPError:
                raise
            except requests.exceptions.RequestException as e:
                last_error = e
                if attempt < self.max_retries - 1:
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise

        # Hết retry mà vẫn 403
        if isinstance(last_error, requests.Response):
            last_error.raise_for_status()
        raise requests.exceptions.HTTPError(f"Failed after {self.max_retries} retries")

    def _fetch_single(
        self,
        url: str,
        max_length: int = 10000,
    ) -> str:
        """
        Fetch content from a URL and convert to clean text optimized for AI reading.

        Pipeline: fetch → deep clean HTML → process links → process tables
        → markdownify → clean markdown → smart truncate.

        Args:
            url: URL to fetch content from
            max_length: Maximum content length to return

        Returns:
            Clean text content or error message
        """
        try:
            # Validate URL
            parsed = urlparse(url)
            if not parsed.scheme:
                url = "https://" + url
            elif parsed.scheme not in ["http", "https"]:
                return f"Error: Invalid URL scheme '{parsed.scheme}'. Only http/https allowed."

            page_domain = urlparse(url).netloc.lower().replace("www.", "")

            # Fetch với retry + anti-bot bypass
            response = self._fetch_with_retries(url)

            # Check content type
            content_type = response.headers.get("Content-Type", "")

            # Handle plain text
            if "text/plain" in content_type:
                content = response.text.strip()
                content = _smart_truncate(content, max_length)
                return f"Source: {url}\n\n{content}"

            # Handle non-text content
            if "text/html" not in content_type:
                return (
                    f"Source: {url}\n"
                    f"Content-Type: {content_type}\n"
                    f"Size: {len(response.content):,} bytes\n"
                    f"(Binary content not displayed)"
                )

            # Parse HTML
            soup = BeautifulSoup(response.text, "html.parser")

            # Extract title trước khi clean
            title = ""
            if soup.title and soup.title.string:
                title = soup.title.string.strip()

            # === Content cleaning pipeline ===

            # Step 1: Deep clean HTML (tags + class/id patterns)
            _clean_html_deep(soup)

            # Step 2: Tìm main content area
            main = soup.find("main") or soup.find("article") or soup.find("body")
            if not main:
                main = soup

            # Step 3: Xử lý links (giữ external, unwrap internal/nav)
            _process_links(main, page_domain)

            # Step 4: Chuyển tables thành text compact
            _process_tables(main)

            # Step 5: Convert HTML → Markdown
            markdown_text = md(
                str(main),
                heading_style="ATX",
                bullets="-",
            )

            # Step 6: Post-process markdown (bỏ images noise, duplicate heading, etc.)
            markdown_text = _clean_markdown(markdown_text, title=title)

            # Step 7: Smart truncate (ranh giới paragraph/câu)
            markdown_text = _smart_truncate(markdown_text, max_length)

            # Build result - compact format, không emoji/divider
            header = f"Source: {url}"
            if title:
                header += f"\nTitle: {title}"

            return f"{header}\n\n{markdown_text}"

        except requests.exceptions.Timeout:
            return f"Error: Request timed out after {self.timeout} seconds"
        except requests.exceptions.ConnectionError:
            return f"Error: Could not connect to '{url}'"
        except requests.exceptions.HTTPError as e:
            status = getattr(e.response, "status_code", "unknown")
            reason = getattr(e.response, "reason", str(e))
            return f"Error: HTTP {status} - {reason}"
        except Exception as e:
            return f"Error fetching URL: {str(e)}"

    def _webfetch(
        self,
        url: Union[str, List[str]],
        max_length: int = 10000,
    ) -> str:
        """
        Fetch content from a URL or list of URLs.
        If a list is provided, fetches configured concurrently.
        """
        if isinstance(url, str):
            return self._fetch_single(url, max_length)

        # Handle list of URLs
        results = {}
        with ThreadPoolExecutor(max_workers=min(len(url), 10)) as executor:
            future_to_url = {
                executor.submit(self._fetch_single, u, max_length): u
                for u in url
            }
            for future in future_to_url:
                u = future_to_url[future]
                try:
                    results[u] = future.result()
                except Exception as e:
                    results[u] = f"Error fetching {u}: {str(e)}"

        # Join results
        output = []
        for u in url:
            output.append(f"=== Content from {u} ===\n{results.get(u, '')}\n")
        
        return "\n".join(output)

    def _search_single(
        self,
        query: str,
        num_results: int = 5,
    ) -> str:
        """
        Search the web using DuckDuckGo.

        Args:
            query: Search query
            num_results: Number of results to return (max 10)

        Returns:
            Search results or error message
        """
        try:
            num_results = min(max(1, num_results), 10)

            # Use DuckDuckGo HTML search (no API key needed)
            search_url = "https://html.duckduckgo.com/html/"
            params = {"q": query}
            profile = random.choice(_BROWSER_PROFILES)
            headers = _build_headers(profile)

            response = None
            
            # Try curl_cffi first (better bot bypass)
            if HAS_CURL_CFFI:
                try:
                    # Try with verify=True
                    response = cffi_requests.post(
                        search_url,
                        data=params,
                        headers=headers,
                        timeout=self.timeout,
                        impersonate="chrome131",
                        verify=True,
                    )
                except Exception:
                    # Retry with verify=False if failed (likely SSL)
                    try:
                        response = cffi_requests.post(
                            search_url,
                            data=params,
                            headers=headers,
                            timeout=self.timeout,
                            impersonate="chrome131",
                            verify=False,
                        )
                    except Exception as e:
                         logger.debug(f"curl_cffi search failed: {e}")
            
            # Fallback to requests if curl_cffi missing or failed
            if response is None or response.status_code != 200:
                try:
                    response = self.session.post(
                        search_url,
                        data=params,
                        headers=headers,
                        timeout=self.timeout,
                    )
                except SSLError:
                    logger.warning(f"SSLError for search {query}, retrying with verify=False")
                    response = self.session.post(
                        search_url,
                        data=params,
                        headers=headers,
                        timeout=self.timeout,
                        verify=False,
                    )

            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # Find search results
            results = []
            result_divs = soup.find_all("div", class_="result")

            for i, div in enumerate(result_divs[:num_results]):
                # Get title and URL
                title_elem = div.find("a", class_="result__a")
                if not title_elem:
                    continue

                title = title_elem.get_text(strip=True)
                href = title_elem.get("href", "")

                # Extract actual URL from DuckDuckGo redirect
                if "uddg=" in href:
                    import urllib.parse
                    parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                    url = parsed.get("uddg", [href])[0]
                else:
                    url = href

                # Get snippet
                snippet_elem = div.find("a", class_="result__snippet")
                snippet = snippet_elem.get_text(strip=True) if snippet_elem else ""

                results.append({
                    "index": i + 1,
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                })

            if not results:
                return f"No results found for '{query}'"

            # Format results - compact, AI-friendly
            output = [f"Search: '{query}' ({len(results)} results)\n"]

            for r in results:
                output.append(f"{r['index']}. {r['title']}")
                output.append(f"   {r['url']}")
                if r["snippet"]:
                    output.append(f"   {r['snippet']}")
                output.append("")

            return "\n".join(output).rstrip()

        except requests.exceptions.Timeout:
            return f"Error: Search request timed out after {self.timeout} seconds"
        except requests.exceptions.ConnectionError:
            return "Error: Could not connect to search service"
        except Exception as e:
            return f"Error during search: {str(e)}"

    def _websearch(
        self,
        query: Union[str, List[str]],
        num_results: int = 5,
    ) -> str:
        """
        Search the web using DuckDuckGo. Supports single query or list of queries.
        """
        if isinstance(query, str):
            return self._search_single(query, num_results)

        # Handle list of queries
        results = {}
        with ThreadPoolExecutor(max_workers=min(len(query), 5)) as executor:
            future_to_query = {
                executor.submit(self._search_single, q, num_results): q
                for q in query
            }
            for future in future_to_query:
                q = future_to_query[future]
                try:
                    results[q] = future.result()
                except Exception as e:
                    results[q] = f"Error searching for {q}: {str(e)}"

        # Join results
        output = []
        for q in query:
            output.append(f"=== Search results for '{q}' ===\n{results.get(q, '')}\n")
        
        return "\n".join(output)

    def get_tools(self) -> List[StructuredTool]:
        """
        Return list of tools for use with LangChain.

        Returns:
            List of StructuredTool
        """
        return [
            StructuredTool.from_function(
                func=self._webfetch,
                name="webfetch",
                description="Fetch content from a URL. Extracts clean text from HTML pages by default.",
                args_schema=WebFetchInput,
            ),
            StructuredTool.from_function(
                func=self._websearch,
                name="websearch",
                description="Search the web using DuckDuckGo. Returns titles, URLs and snippets.",
                args_schema=WebSearchInput,
            ),
        ]
