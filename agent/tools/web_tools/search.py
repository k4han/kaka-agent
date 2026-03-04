"""Web search operations using DuckDuckGo."""

import logging
import random
import urllib.parse
from typing import List, Union

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field
from requests.exceptions import SSLError

try:
    from curl_cffi import requests as cffi_requests
    HAS_CURL_CFFI = True
except ImportError:
    HAS_CURL_CFFI = False

from .utils import _BROWSER_PROFILES, build_headers

logger = logging.getLogger(__name__)


class WebSearchInput(BaseModel):
    query: Union[str, List[str]] = Field(description="Search query or list of queries")
    num_results: int = Field(default=5, description="Number of results to return (max 10)")


def search_web(
    query: str,
    num_results: int = 5,
    timeout: int = 30,
) -> str:
    """
    Search the web using DuckDuckGo.
    
    Args:
        query: Search query
        num_results: Number of results to return (max 10)
        timeout: Request timeout in seconds
        
    Returns:
        Search results or error message
    """
    try:
        num_results = min(max(1, num_results), 10)

        search_url = "https://html.duckduckgo.com/html/"
        params = {"q": query}
        profile = random.choice(_BROWSER_PROFILES)
        headers = build_headers(profile)

        response = None

        if HAS_CURL_CFFI:
            try:
                response = cffi_requests.post(
                    search_url,
                    data=params,
                    headers=headers,
                    timeout=timeout,
                    impersonate="chrome131",
                    verify=True,
                )
            except Exception:
                try:
                    response = cffi_requests.post(
                        search_url,
                        data=params,
                        headers=headers,
                        timeout=timeout,
                        impersonate="chrome131",
                        verify=False,
                    )
                except Exception as e:
                    logger.debug(f"curl_cffi search failed: {e}")

        if response is None or response.status_code != 200:
            session = requests.Session()
            try:
                response = session.post(
                    search_url,
                    data=params,
                    headers=headers,
                    timeout=timeout,
                )
            except SSLError:
                response = session.post(
                    search_url,
                    data=params,
                    headers=headers,
                    timeout=timeout,
                    verify=False,
                )

        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        results = []
        result_divs = soup.find_all("div", class_="result")

        for i, div in enumerate(result_divs[:num_results]):
            title_elem = div.find("a", class_="result__a")
            if not title_elem:
                continue

            title = title_elem.get_text(strip=True)
            href = title_elem.get("href", "")

            if "uddg=" in href:
                parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                url = parsed.get("uddg", [href])[0]
            else:
                url = href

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

        return format_search_results(query, results)

    except requests.exceptions.Timeout:
        return f"Error: Search request timed out after {timeout} seconds"
    except requests.exceptions.ConnectionError:
        return "Error: Could not connect to search service"
    except Exception as e:
        return f"Error during search: {str(e)}"


def format_search_results(query: str, results: list[dict]) -> str:
    """Format search results into readable output."""
    output = [f"Search: '{query}' ({len(results)} results)\n"]

    for r in results:
        output.append(f"{r['index']}. {r['title']}")
        output.append(f"   {r['url']}")
        if r["snippet"]:
            output.append(f"   {r['snippet']}")
        output.append("")

    return "\n".join(output).rstrip()
