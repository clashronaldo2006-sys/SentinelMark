from __future__ import annotations

from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
import json
import logging
from typing import Protocol
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

import redis

from app.core.config import get_settings


logger = logging.getLogger(__name__)
settings = get_settings()


@dataclass(slots=True)
class CrawlCandidate:
    source: str
    external_id: str
    url: str
    query: str
    title: str | None = None
    extra: dict[str, object] = field(default_factory=dict)

    def dedupe_key(self) -> str:
        return f"{self.source}:{self.external_id or self.url}"

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["dedupe_key"] = self.dedupe_key()
        return payload


class SearchSource(Protocol):
    source_name: str

    def search(self, query: str, max_results: int) -> list[CrawlCandidate]:
        ...


class _LinkExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value:
                self.links.append(value)


class NullRedisSet:
    def __init__(self) -> None:
        self._items: set[str] = set()

    def sismember(self, name: str, value: str) -> bool:
        return value in self._items

    def sadd(self, name: str, value: str) -> int:
        before = len(self._items)
        self._items.add(value)
        return 1 if len(self._items) > before else 0


def _get_redis_client():
    try:
        client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        client.ping()
        return client
    except Exception as exc:
        logger.warning("Falling back to in-memory crawl dedupe cache: %s", exc)
        return NullRedisSet()


redis_client = _get_redis_client()


class YouTubeAPISource:
    source_name = "youtube_api"

    def search(self, query: str, max_results: int) -> list[CrawlCandidate]:
        if not settings.youtube_api_key:
            return []

        endpoint = (
            "https://www.googleapis.com/youtube/v3/search"
            f"?part=snippet&type=video&maxResults={max_results}&q={quote_plus(query)}&key={settings.youtube_api_key}"
        )
        request = Request(endpoint, headers={"User-Agent": "SentinelMark/1.0"})
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))

        candidates: list[CrawlCandidate] = []
        for item in payload.get("items", []):
            video_id = item.get("id", {}).get("videoId")
            if not video_id:
                continue
            snippet = item.get("snippet", {})
            candidates.append(
                CrawlCandidate(
                    source=self.source_name,
                    external_id=video_id,
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    query=query,
                    title=snippet.get("title"),
                    extra={"channel_title": snippet.get("channelTitle")},
                )
            )
        return candidates


class YtDlpSource:
    source_name = "yt_dlp"

    def search(self, query: str, max_results: int) -> list[CrawlCandidate]:
        try:
            from yt_dlp import YoutubeDL
        except Exception:
            return []

        with YoutubeDL({"quiet": True, "skip_download": True, "extract_flat": True}) as ydl:
            search_result = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)

        entries = search_result.get("entries", []) if isinstance(search_result, dict) else []
        candidates: list[CrawlCandidate] = []
        for entry in entries:
            video_id = str(entry.get("id") or "")
            webpage_url = entry.get("url") or entry.get("webpage_url") or ""
            if not video_id or not webpage_url:
                continue
            candidates.append(
                CrawlCandidate(
                    source=self.source_name,
                    external_id=video_id,
                    url=webpage_url if str(webpage_url).startswith("http") else f"https://www.youtube.com/watch?v={video_id}",
                    query=query,
                    title=entry.get("title"),
                )
            )
        return candidates


class GenericHTTPScraperSource:
    source_name = "generic_http"

    def __init__(self, search_urls: list[str]) -> None:
        self.search_urls = search_urls

    def search(self, query: str, max_results: int) -> list[CrawlCandidate]:
        candidates: list[CrawlCandidate] = []
        for template in self.search_urls:
            endpoint = template.format(query=quote_plus(query))
            request = Request(endpoint, headers={"User-Agent": "SentinelMark/1.0"})
            with urlopen(request, timeout=10) as response:
                html = response.read().decode("utf-8", errors="ignore")
            parser = _LinkExtractor()
            parser.feed(html)
            for link in parser.links:
                if not link.startswith("http"):
                    continue
                external_id = link.rstrip("/").split("/")[-1]
                candidates.append(
                    CrawlCandidate(
                        source=self.source_name,
                        external_id=external_id,
                        url=link,
                        query=query,
                        extra={"search_url": endpoint},
                    )
                )
                if len(candidates) >= max_results:
                    return candidates
        return candidates


def is_already_scanned(candidate: CrawlCandidate) -> bool:
    return bool(redis_client.sismember("scanned_candidates", candidate.dedupe_key()))


def mark_scanned(candidate: CrawlCandidate) -> None:
    redis_client.sadd("scanned_candidates", candidate.dedupe_key())


def filter_candidates(candidates: list[CrawlCandidate]) -> list[CrawlCandidate]:
    fresh_candidates: list[CrawlCandidate] = []
    for candidate in candidates:
        if is_already_scanned(candidate):
            continue
        mark_scanned(candidate)
        fresh_candidates.append(candidate)
    return fresh_candidates


def build_sources() -> list[SearchSource]:
    sources: list[SearchSource] = [YouTubeAPISource(), YtDlpSource()]
    if settings.crawler_generic_search_urls:
        sources.append(GenericHTTPScraperSource(settings.crawler_generic_search_urls))
    return sources


def crawl_queries(
    queries: list[str],
    sources: list[SearchSource] | None = None,
    max_results_per_query: int | None = None,
) -> list[CrawlCandidate]:
    active_sources = sources or build_sources()
    max_results = max_results_per_query or settings.crawler_max_results_per_query
    collected: list[CrawlCandidate] = []

    for query in queries:
        for source in active_sources:
            try:
                collected.extend(source.search(query=query, max_results=max_results))
            except Exception as exc:
                logger.warning("Crawler source failed", extra={"source": source.source_name, "query": query, "error": str(exc)})

    return filter_candidates(collected)
