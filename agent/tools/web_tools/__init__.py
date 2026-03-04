"""Web operations toolkit.

This package provides web tools including:
- Fetch and clean content from URLs
- Web search using DuckDuckGo
"""

from concurrent.futures import ThreadPoolExecutor
from typing import List

from langchain_core.tools import StructuredTool

from .fetch import fetch_url, WebFetchInput
from .search import search_web, format_search_results, WebSearchInput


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

    def __init__(self, timeout: int = 30, max_retries: int = 3):
        """
        Initialize WebToolkit.

        Args:
            timeout: Request timeout in seconds
            max_retries: Max retry attempts for fetch operations
        """
        self.timeout = timeout
        self.max_retries = max_retries

    def webfetch(self, url, max_length: int = 10000) -> str:
        """Fetch content from URL(s)."""
        if isinstance(url, str):
            return fetch_url(url, max_length, self.timeout, self.max_retries)

        # Handle list of URLs
        results = {}
        with ThreadPoolExecutor(max_workers=min(len(url), 10)) as executor:
            future_to_url = {
                executor.submit(fetch_url, u, max_length, self.timeout, self.max_retries): u
                for u in url
            }
            for future in future_to_url:
                u = future_to_url[future]
                try:
                    results[u] = future.result()
                except Exception as e:
                    results[u] = f"Error fetching {u}: {str(e)}"

        output = []
        for u in url:
            output.append(f"=== Content from {u} ===\n{results.get(u, '')}\n")

        return "\n".join(output)

    def websearch(self, query, num_results: int = 5) -> str:
        """Search web using DuckDuckGo."""
        if isinstance(query, str):
            return search_web(query, num_results, self.timeout)

        # Handle list of queries
        results = {}
        with ThreadPoolExecutor(max_workers=min(len(query), 5)) as executor:
            future_to_query = {
                executor.submit(search_web, q, num_results, self.timeout): q
                for q in query
            }
            for future in future_to_query:
                q = future_to_query[future]
                try:
                    results[q] = future.result()
                except Exception as e:
                    results[q] = f"Error searching for {q}: {str(e)}"

        output = []
        for q in query:
            output.append(f"=== Search results for '{q}' ===\n{results.get(q, '')}\n")

        return "\n".join(output)

    def get_tools(self) -> List[StructuredTool]:
        """Return list of tools for use with LangChain."""
        return [
            StructuredTool.from_function(
                func=self.webfetch,
                name="webfetch",
                description="Fetch content from a URL. Extracts clean text from HTML pages by default.",
                args_schema=WebFetchInput,
            ),
            StructuredTool.from_function(
                func=self.websearch,
                name="websearch",
                description="Search the web using DuckDuckGo. Returns titles, URLs and snippets.",
                args_schema=WebSearchInput,
            ),
        ]


__all__ = [
    "WebToolkit",
    "fetch_url",
    "search_web",
    "format_search_results",
    "WebFetchInput",
    "WebSearchInput",
]
