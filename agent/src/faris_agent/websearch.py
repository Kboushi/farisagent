"""Keyless web search: scrape Baidu mobile, 360 mobile, Toutiao, with Bing as last resort.

Each engine is skipped for a while after it serves a captcha page; results are cached briefly.
Direct requests are tried first, then the same chain through the optional proxy.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

BAIDU_HOME = "https://m.baidu.com/"
BAIDU_URL = "https://m.baidu.com/s"
SO_URL = "https://m.so.com/s"
TOUTIAO_URL = "https://so.toutiao.com/search"
BING_URL = "https://www.bing.com/search"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
_LANG = {"Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}

CACHE_TTL = 600.0
ENGINE_COOLDOWN = 300.0
_cache: Dict[Tuple[str, int], Tuple[float, List[Dict[str, str]]]] = {}
_cooldown: Dict[str, float] = {}

_TAG_RE = re.compile(r"<[^>]+>")
_HIDE_RE = re.compile(r"<(script|style|svg)[^>]*>.*?</\1>", re.S)

_BING_BLOCK_RE = re.compile(r'<li class="b_algo".*?</li>', re.S)
_BING_TITLE_RE = re.compile(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_BING_SNIPPET_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S)

_SO_BLOCK_RE = re.compile(r'<div[^>]*class="[^"]*\bg-card\b[^"]*"')
_SO_H3_RE = re.compile(r'<h3[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_SO_ANCHOR_RE = re.compile(r'<a[^>]*href="([^"]*?/jump\?u=[^"]+)"[^>]*>(.*?)</a>', re.S)
_SO_MDURL_RE = re.compile(r'data-mdurl="([^"]+)"')


class _EngineBlocked(Exception):
    pass


def _clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(_TAG_RE.sub(" ", fragment))).strip()


def _text(fragment: str) -> str:
    return _clean(_HIDE_RE.sub(" ", fragment))


def _unwrap_jump(url: str, param: str = "u") -> str:
    url = html_lib.unescape(url)
    values = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get(param)
    if values and values[0].startswith("http"):
        return values[0]
    return url


def _dedupe(results: List[Dict[str, str]], top_k: int) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for item in results:
        url = item.get("url", "")
        if not item.get("title") or not url.startswith("http") or url in seen:
            continue
        seen.add(url)
        out.append(item)
        if len(out) >= top_k:
            break
    return out


def parse_results(page: str, top_k: int = 5) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    for block in _BING_BLOCK_RE.findall(page):
        match = _BING_TITLE_RE.search(block)
        if not match:
            continue
        url = html_lib.unescape(match.group(1))
        title = _clean(match.group(2))
        snippet_match = _BING_SNIPPET_RE.search(block)
        snippet = _clean(snippet_match.group(1)) if snippet_match else ""
        results.append({"title": title, "url": url, "snippet": snippet})
    return _dedupe(results, top_k)


def parse_baidu_mobile(page: str, top_k: int = 5) -> List[Dict[str, str]]:
    starts = [m.start() for m in re.finditer(r'<div class="c-result', page)]
    results: List[Dict[str, str]] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(page)
        block = page[start:end][:60000]
        log_match = re.search(r"data-log='([^']+)'", block)
        if not log_match:
            continue
        try:
            url = (json.loads(html_lib.unescape(log_match.group(1))).get("mu") or "").strip()
        except ValueError:
            continue
        if "recommend_list" in url or "baidu.com/s?" in url:
            continue
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", block, re.S)
        title = _text(h3.group(1)) if h3 else ""
        text = _text(block)
        if len(title) < 4:
            title = text[:48]
        snippet = text[len(title):].strip() if text.startswith(title) else text
        results.append({"title": title[:90], "url": url, "snippet": (snippet or text)[:300]})
    return _dedupe(results, top_k)


def parse_so_mobile(page: str, top_k: int = 5) -> List[Dict[str, str]]:
    starts = [m.start() for m in _SO_BLOCK_RE.finditer(page)]
    results: List[Dict[str, str]] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(page)
        block = page[start:end]
        md_match = _SO_MDURL_RE.search(block)
        match = _SO_H3_RE.search(block) or _SO_ANCHOR_RE.search(block)
        if not match:
            continue
        title = _text(match.group(2))[:90]
        url = _unwrap_jump(md_match.group(1) if md_match else match.group(1))
        text = _text(block[match.end():])
        results.append({"title": title, "url": url, "snippet": text[:300]})
    return _dedupe(results, top_k)


def parse_toutiao_results(page: str, top_k: int = 5) -> List[Dict[str, str]]:
    starts = [m.start() for m in re.finditer(r'<div[^>]*class="[^"]*result-content', page)]
    results: List[Dict[str, str]] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(page)
        block = page[start:end][:20000]
        anchor = re.search(r'<a[^>]*href="([^"]*?/search/jump\?[^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not anchor:
            continue
        url = _unwrap_jump(anchor.group(1), "url")
        url = _unwrap_jump(url, "h5_url")
        title = _text(anchor.group(2))[:90]
        text = _text(block)
        if len(title) < 4:
            title = text[:48]
        snippet = text[len(title):].strip() if text.startswith(title) else text
        results.append({"title": title, "url": url, "snippet": (snippet or text)[:300]})
    return _dedupe(results, top_k)


def _fetch_baidu(client: httpx.Client, query: str, top_k: int) -> List[Dict[str, str]]:
    client.get(BAIDU_HOME)
    resp = client.get(BAIDU_URL, params={"word": query})
    if "captcha" in str(resp.url) or "wappass" in str(resp.url) or len(resp.text) < 5000:
        raise _EngineBlocked()
    return parse_baidu_mobile(resp.text, top_k)


def _fetch_so(client: httpx.Client, query: str, top_k: int) -> List[Dict[str, str]]:
    resp = client.get(SO_URL, params={"q": query})
    if "captcha" in str(resp.url) or len(resp.text) < 5000:
        raise _EngineBlocked()
    return parse_so_mobile(resp.text, top_k)


def _fetch_toutiao(client: httpx.Client, query: str, top_k: int) -> List[Dict[str, str]]:
    resp = client.get(TOUTIAO_URL, params={"keyword": query, "pd": "synthesis"})
    if len(resp.text) < 20000:
        raise _EngineBlocked()
    return parse_toutiao_results(resp.text, top_k)


def _fetch_bing(client: httpx.Client, query: str, top_k: int) -> List[Dict[str, str]]:
    resp = client.get(BING_URL, params={"q": query})
    if resp.status_code != 200:
        raise _EngineBlocked()
    return parse_results(resp.text, top_k)


_ENGINES: Tuple[Tuple[str, str, Callable[[httpx.Client, str, int], List[Dict[str, str]]]], ...] = (
    ("baidu", MOBILE_UA, _fetch_baidu),
    ("so", MOBILE_UA, _fetch_so),
    ("toutiao", USER_AGENT, _fetch_toutiao),
    ("bing", USER_AGENT, _fetch_bing),
)


def search(
    query: str, top_k: int = 5, timeout: float = 8.0, proxy: str = ""
) -> List[Dict[str, Any]]:
    query = (query or "").strip()
    if not query:
        return []
    cached = _cache.get((query, top_k))
    if cached and cached[0] > time.time():
        return [dict(r) for r in cached[1]]
    attempts = [None] + ([proxy] if proxy else [])
    for attempt in attempts:
        for name, user_agent, fetch in _ENGINES:
            if _cooldown.get(name, 0.0) > time.time():
                continue
            headers = {"User-Agent": user_agent, **_LANG}
            try:
                with httpx.Client(timeout=timeout, follow_redirects=True, proxy=attempt, headers=headers) as client:
                    results = fetch(client, query, top_k)
            except _EngineBlocked:
                _cooldown[name] = time.time() + ENGINE_COOLDOWN
                continue
            except httpx.HTTPError:
                continue
            if results:
                _cache[(query, top_k)] = (time.time() + CACHE_TTL, results)
                return [dict(r) for r in results[:top_k]]
    return []
