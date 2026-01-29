import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from langchain_core.tools import StructuredTool
from markdownify import markdownify as md
from pydantic import BaseModel, Field


# ===================== Pydantic Input Schemas =====================

class WebFetchInput(BaseModel):
    url: str = Field(description="URL to fetch content from")
    max_length: int = Field(default=10000, description="Maximum content length to return")


class WebSearchInput(BaseModel):
    query: str = Field(description="Search query")
    num_results: int = Field(default=5, description="Number of results to return (max 10)")


# ===================== WebToolkit Class =====================

class WebToolkit:
    """
    Toolkit for web operations.

    Provides tools for:
    - Fetching content from URLs (converts HTML to Markdown)
    - Searching the web using DuckDuckGo

    Usage:
        toolkit = WebToolkit()
        tools = toolkit.get_tools()
    """

    def __init__(self, timeout: int = 30):
        """
        Initialize WebToolkit.

        Args:
            timeout: Request timeout in seconds
        """
        self.timeout = timeout
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

    def _webfetch(
        self,
        url: str,
        max_length: int = 10000,
    ) -> str:
        """
        Fetch content from a URL and convert HTML to Markdown.

        Args:
            url: URL to fetch content from
            max_length: Maximum content length to return

        Returns:
            Markdown content or error message
        """
        try:
            # Validate URL
            parsed = urlparse(url)
            if not parsed.scheme:
                url = "https://" + url
            elif parsed.scheme not in ["http", "https"]:
                return f"Error: Invalid URL scheme '{parsed.scheme}'. Only http/https allowed."

            # Fetch the page
            response = requests.get(
                url,
                headers=self.headers,
                timeout=self.timeout,
                allow_redirects=True,
            )
            response.raise_for_status()

            # Check content type
            content_type = response.headers.get("Content-Type", "")
            
            # Handle plain text
            if "text/plain" in content_type:
                content = response.text
                if len(content) > max_length:
                    content = content[:max_length] + f"\n\n... (truncated, {len(content) - max_length:,} more characters)"
                return f"📄 {url}\n\n{'─' * 50}\n\n{content}"
            
            # Handle non-text content
            if "text/html" not in content_type:
                return f"✓ Fetched '{url}'\nContent-Type: {content_type}\nSize: {len(response.content):,} bytes\n(Binary content not displayed)"

            # Parse HTML
            soup = BeautifulSoup(response.text, "html.parser")

            # Get title
            title = soup.title.string.strip() if soup.title and soup.title.string else "No title"

            # Get meta description
            meta_desc = ""
            meta_tag = soup.find("meta", attrs={"name": "description"})
            if meta_tag and meta_tag.get("content"):
                meta_desc = meta_tag["content"]

            # Remove unwanted elements before conversion
            for element in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "iframe"]):
                element.decompose()

            # Find main content area
            main_content = soup.find("main") or soup.find("article") or soup.find("body")
            
            if main_content:
                html_content = str(main_content)
            else:
                html_content = str(soup)

            # Convert HTML to Markdown using markdownify
            markdown_text = md(
                html_content,
                heading_style="ATX",
                bullets="-",
                strip=["script", "style", "nav", "footer", "header", "aside"],
            )

            # Clean up excessive whitespace
            lines = markdown_text.split("\n")
            cleaned_lines = []
            prev_empty = False
            for line in lines:
                line = line.rstrip()
                is_empty = not line.strip()
                if is_empty and prev_empty:
                    continue
                cleaned_lines.append(line)
                prev_empty = is_empty
            
            markdown_text = "\n".join(cleaned_lines).strip()

            # Truncate if needed
            if len(markdown_text) > max_length:
                markdown_text = markdown_text[:max_length] + f"\n\n... (truncated, {len(markdown_text) - max_length:,} more characters)"

            # Build result
            result = f"# {title}\n\n"
            result += f"🔗 {url}\n"
            if meta_desc:
                result += f"> {meta_desc}\n"
            result += f"\n{'─' * 50}\n\n{markdown_text}"

            return result

        except requests.exceptions.Timeout:
            return f"Error: Request timed out after {self.timeout} seconds"
        except requests.exceptions.ConnectionError:
            return f"Error: Could not connect to '{url}'"
        except requests.exceptions.HTTPError as e:
            return f"Error: HTTP {e.response.status_code} - {e.response.reason}"
        except Exception as e:
            return f"Error fetching URL: {str(e)}"

    def _websearch(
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

            response = requests.post(
                search_url,
                data=params,
                headers=self.headers,
                timeout=self.timeout,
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
                return f"🔍 No results found for '{query}'"

            # Format results
            output = [f"🔍 Search results for '{query}':\n"]

            for r in results:
                output.append(f"**{r['index']}. {r['title']}**")
                output.append(f"   🔗 {r['url']}")
                if r["snippet"]:
                    output.append(f"   {r['snippet']}")
                output.append("")

            output.append(f"📊 Found {len(results)} results")

            return "\n".join(output)

        except requests.exceptions.Timeout:
            return f"Error: Search request timed out after {self.timeout} seconds"
        except requests.exceptions.ConnectionError:
            return "Error: Could not connect to search service"
        except Exception as e:
            return f"Error during search: {str(e)}"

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
