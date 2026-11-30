"""Web search providers. Tavily when TAVILY_API_KEY is set; otherwise a clearly-labelled mock."""

from dataclasses import dataclass
from typing import Protocol

import httpx

from ..config import get_settings
from ..providers.base import ProviderError


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchProvider(Protocol):
    name: str

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]: ...


class MockSearch:
    name = "mock-search"

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        slug = "-".join(query.lower().split())[:60]
        return [
            SearchResult(
                title=f"Sample source {i} about {query[:60]} (mock search)",
                url=f"https://example.com/{slug}/{i}",
                snippet=f"Placeholder finding {i} for '{query[:80]}'. Configure TAVILY_API_KEY for real web results.",
            )
            for i in range(1, max_results + 1)
        ]


class TavilySearch:
    name = "tavily"

    def __init__(self, api_key: str, timeout: float = 30.0) -> None:
        self.api_key, self.timeout = api_key, timeout

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"query": query, "max_results": max_results, "search_depth": "basic"},
                )
        except httpx.HTTPError as exc:
            raise ProviderError("Search provider unreachable") from exc
        if r.status_code >= 400:
            raise ProviderError(f"Search provider returned HTTP {r.status_code}", r.status_code >= 429)
        return [
            SearchResult(
                title=str(x.get("title", ""))[:300],
                url=str(x.get("url", ""))[:1000],
                snippet=str(x.get("content", ""))[:2000],
            )
            for x in r.json().get("results", [])
            if str(x.get("url", "")).startswith(("https://", "http://"))
        ]


_provider: SearchProvider | None = None


def get_search() -> SearchProvider:
    global _provider
    if _provider is None:
        key = get_settings().tavily_api_key
        _provider = TavilySearch(key) if key else MockSearch()
    return _provider


def set_search(provider: SearchProvider | None) -> None:
    global _provider
    _provider = provider
