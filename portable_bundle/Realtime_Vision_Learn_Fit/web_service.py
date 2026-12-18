"""Accessible web page & news article extraction with safety and robots.txt checks."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

USER_AGENT = "RealtimeVisionLearnFit/1.0 (+Educational HR & Link Analyzer; respects robots.txt)"
WHITESPACE_RE = re.compile(r"\s+")

NEWS_URL_HINTS = (
    "/news/",
    "/article/",
    "/articles/",
    "/story/",
    "/stories/",
    "/world/",
    "/business/",
    "/technology/",
    "/workplace/",
    "/economy/",
    "/culture/",
    "/hindi/",
    "/telugu/",
    "/marathi/",
    "/kannada/",
    "/tamil/",
    "/malayalam/",
    "/urdu/",
    "/telugu-news/",
    "/andhra-pradesh/",
    "/telangana/",
    "/kerala/",
    "/karnataka/",
    "/maharashtra/",
    "/tamil-nadu/",
    "/national/",
    "/state/",
    ".ece",
    ".cms",
)

SOCIAL_PLATFORM_HOSTS: dict[str, str] = {
    "x.com": "X (Twitter)",
    "twitter.com": "X (Twitter)",
    "mobile.twitter.com": "X (Twitter)",
    "facebook.com": "Facebook",
    "m.facebook.com": "Facebook",
    "mbasic.facebook.com": "Facebook",
    "web.facebook.com": "Facebook",
    "fb.watch": "Facebook",
    "fb.com": "Facebook",
    "instagram.com": "Instagram",
    "instagr.am": "Instagram",
    "linkedin.com": "LinkedIn",
    "lnkd.in": "LinkedIn",
}

NEWS_HOST_HINTS = (
    "eenadu.net",
    "manoramaonline.com",
    "mathrubhumi.com",
    "asianetnews.com",
    "prajavani.net",
    "kannadaprabha.com",
    "bbc.com",
    "bbc.co.uk",
)

BOT_CHALLENGE_MARKERS = (
    "verify you are human",
    "attention required! | cloudflare",
    "just a moment...",
    "enable javascript and cookies to continue",
    "access denied",
    "pardon our interruption",
    "subscribe to read the full article",
    "create a free account to continue reading",
)

SAMPLE_WEB_DEMOS: dict[str, dict[str, Any]] = {
    "news-hr-upskilling": {
        "id": "news-hr-upskilling",
        "video_id": "DEMO_NEWS_001",
        "video_url": "offline://sample/news-hr-upskilling",
        "content_category": "news_article",
        "title": "Sample News Demo: Employers Expand Internal Digital & Soft-Skills Academies for 2027",
        "author_name": "Global Workplace Chronicle (Offline News Sample)",
        "publisher": "Global Workplace Chronicle",
        "published_at": "2026-12-10",
        "thumbnail_url": "",
        "source_kind": "offline_sample",
        "paragraphs": [
            "Human resources leaders across mid-sized and enterprise organizations are shifting training budgets toward internal skills academies rather than external hiring alone.",
            "A recent workforce readiness survey found that 68 percent of HR directors prioritize practical digital literacy alongside structured communication, project coaching, and change management.",
            "Rather than relying on one-time annual workshops, learning and development teams are adopting short, modular video briefings paired with manager-led team reflections.",
            "Analysts note that companies measuring internal mobility and post-training skill application report stronger employee engagement and lower early-career turnover.",
            "HR experts conclude that combining accessible digital learning tools with transparent career pathways will remain a central retention strategy going into 2027.",
        ],
    }
}


class WebPageError(Exception):
    """Raised when a web URL is invalid, restricted, or cannot be extracted."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        reason_code: str = "web_error",
        social_platform: str = "",
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.reason_code = reason_code
        self.social_platform = social_platform


def _normalized_host(host: str) -> str:
    clean = (host or "").strip().lower().split(":")[0]
    if clean.startswith("www."):
        clean = clean[4:]
    return clean


def detect_social_platform(raw_url: str) -> str:
    """Return the friendly platform name for Facebook, Instagram, LinkedIn, or X/Twitter URLs."""
    try:
        parsed = urlparse((raw_url or "").strip())
    except Exception:
        return ""
    host = _normalized_host(parsed.netloc)
    if host in SOCIAL_PLATFORM_HOSTS:
        return SOCIAL_PLATFORM_HOSTS[host]
    for domain, label in SOCIAL_PLATFORM_HOSTS.items():
        if host.endswith(f".{domain}"):
            return label
    return ""


def unwrap_redirect_url(raw_url: str) -> str:
    """Unwrap Facebook/Instagram outbound share wrappers (l.php?u=...) and strip noisy tracking params."""
    url = (raw_url or "").strip()
    if not url or "://" not in url:
        return url
    try:
        parsed = urlparse(url)
        host = _normalized_host(parsed.netloc)
        qs = parse_qs(parsed.query)
        if host in {"l.facebook.com", "lm.facebook.com", "l.instagram.com"} and "u" in qs:
            target = (qs["u"][0] or "").strip()
            if target.startswith(("http://", "https://")):
                url = target
                parsed = urlparse(url)
                qs = parse_qs(parsed.query)
        # Strip harmless click-tracking params while preserving article/video query params (like ?v=).
        tracking_keys = {"fbclid", "igshid", "igsh", "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"}
        if any(k in qs for k in tracking_keys):
            filtered = [(k, v) for k, vals in qs.items() if k.lower() not in tracking_keys for v in vals]
            url = urlunparse(parsed._replace(query=urlencode(filtered)))
    except Exception:
        pass
    return url


def _clean_text(text: str) -> str:
    return WHITESPACE_RE.sub(" ", (text or "").strip())


def _is_youtube_host(host: str) -> bool:
    clean = host.lower().split(":")[0]
    if clean.startswith("www."):
        clean = clean[4:]
    return clean in {
        "youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "youtu.be",
    }


def validate_public_http_url(raw_url: str) -> str:
    """Validate an HTTP(S) URL and block private/loopback SSRF targets."""
    url = (raw_url or "").strip()
    if not url:
        raise WebPageError("Please enter a link to analyze.", 400, "empty_url")

    if "://" not in url:
        if "." not in url or " " in url:
            raise WebPageError("Please enter a valid web or YouTube URL (starting with https://).", 400, "invalid_url")
        url = f"https://{url}"

    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise WebPageError("Only standard http:// and https:// web links are supported.", 400, "unsupported_scheme")

    host = (parsed.hostname or "").strip().lower()
    if not host or "." not in host:
        raise WebPageError("Please enter a valid public website URL.", 400, "invalid_host")

    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"} or host.endswith(".local"):
        raise WebPageError("Local or private network addresses cannot be analyzed.", 403, "restricted_host")

    try:
        ip_obj = ipaddress.ip_address(host)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            raise WebPageError("Private or internal IP addresses are blocked for security.", 403, "restricted_ip")
    except ValueError:
        # Hostname, not raw IP: resolve DNS to verify it does not point to private IP.
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                addr = info[4][0]
                ip_resolved = ipaddress.ip_address(addr)
                if (
                    ip_resolved.is_private
                    or ip_resolved.is_loopback
                    or ip_resolved.is_link_local
                    or ip_resolved.is_reserved
                ):
                    raise WebPageError("Links pointing to private networks are not allowed.", 403, "restricted_ip")
        except socket.gaierror:
            # Let requests surface DNS errors cleanly if offline/unresolvable.
            pass

    return url


def _check_robots_txt(url: str) -> None:
    """Respect the site's robots.txt rules if robots.txt is present."""
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        resp = requests.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=4)
        if resp.status_code == 200 and resp.text:
            rp = RobotFileParser()
            rp.parse(resp.text.splitlines())
            if not rp.can_fetch(USER_AGENT, url) or not rp.can_fetch("*", url):
                raise WebPageError(
                    "This website's robots.txt policy restricts automated reading of this page.",
                    403,
                    "robots_disallowed",
                )
    except WebPageError:
        raise
    except requests.RequestException:
        # If robots.txt cannot be reached, continue to the page request safely.
        return


def _extract_json_ld_metadata(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract headline, publisher, author, datePublished, and type from JSON-LD."""
    meta: dict[str, Any] = {}
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        candidates: list[dict[str, Any]] = []
        if isinstance(data, dict):
            if isinstance(data.get("@graph"), list):
                candidates.extend(x for x in data["@graph"] if isinstance(x, dict))
            candidates.append(data)
        elif isinstance(data, list):
            candidates.extend(x for x in data if isinstance(x, dict))

        for item in candidates:
            item_type = item.get("@type", "")
            type_list = item_type if isinstance(item_type, list) else [item_type]
            type_lower = [str(t).lower() for t in type_list]
            if any(t in {"newsarticle", "article", "reportagenewsarticle", "blogposting"} for t in type_lower):
                meta["is_article"] = True
                if any("newsarticle" in t for t in type_lower):
                    meta["is_news"] = True
                if item.get("headline"):
                    meta["title"] = _clean_text(str(item["headline"]))
                if item.get("datePublished"):
                    meta["published_at"] = _clean_text(str(item["datePublished"]))[:25]
                pub = item.get("publisher")
                if isinstance(pub, dict) and pub.get("name"):
                    meta["publisher"] = _clean_text(str(pub["name"]))
                author = item.get("author")
                if isinstance(author, dict) and author.get("name"):
                    meta["author_name"] = _clean_text(str(author["name"]))
                elif isinstance(author, list) and author and isinstance(author[0], dict) and author[0].get("name"):
                    meta["author_name"] = _clean_text(str(author[0]["name"]))
                if item.get("articleBody"):
                    meta["article_body"] = _clean_text(str(item["articleBody"]))
                if meta.get("title"):
                    return meta
    return meta


def _extract_meta_content(soup: BeautifulSoup, *selectors: tuple[str, str]) -> str:
    for attr_name, attr_val in selectors:
        tag = soup.find("meta", attrs={attr_name: attr_val})
        if tag and tag.get("content"):
            cleaned = _clean_text(str(tag["content"]))
            if cleaned:
                return cleaned
    return ""


def _fetch_x_oembed(url: str) -> dict[str, Any]:
    """Fetch public X (Twitter) post text cleanly via official publish.twitter.com/oembed."""
    try:
        resp = requests.get(
            "https://publish.twitter.com/oembed",
            params={"url": url, "omit_script": "true", "dnt": "true"},
            headers={"User-Agent": USER_AGENT},
            timeout=10,
        )
    except requests.Timeout as exc:
        raise WebPageError(
            "X (Twitter) public post service took too long to respond. Try again or paste the post text below.",
            504,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        ) from exc
    except requests.RequestException as exc:
        raise WebPageError(
            "Could not reach X (Twitter) public post service. Check internet or paste the post text below.",
            502,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        ) from exc

    if resp.status_code in {401, 403, 404}:
        raise WebPageError(
            "This X (Twitter) post could not be read publicly (it may be private, age-gated, deleted, or require login). "
            "Paste the post text below or upload a permitted clip to summarize it cleanly in all 4 languages.",
            422,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        )
    if resp.status_code >= 400:
        raise WebPageError(
            f"X (Twitter) public post lookup returned HTTP {resp.status_code}. You can paste the post text directly below.",
            422,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        )

    try:
        payload = resp.json()
    except ValueError as exc:
        raise WebPageError(
            "Received invalid public post data from X (Twitter). Paste the post text directly below instead.",
            422,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        ) from exc

    html_snippet = str(payload.get("html") or "")
    author_name = _clean_text(str(payload.get("author_name") or "")) or "X User"
    canonical_url = str(payload.get("url") or url)
    soup = BeautifulSoup(html_snippet, "html.parser")
    blockquote = soup.find("blockquote")
    p_texts = [_clean_text(p.get_text(" ", strip=True)) for p in (blockquote.find_all("p") if blockquote else soup.find_all("p"))]
    post_text = "\n\n".join(t for t in p_texts if t)

    date_str = ""
    if blockquote:
        links = blockquote.find_all("a")
        if links:
            date_str = _clean_text(links[-1].get_text(" ", strip=True))

    if len(post_text.split()) < 2:
        raise WebPageError(
            "No readable text was found in this X (Twitter) link (for example, a media-only post without caption). "
            "Paste the caption/text below or upload a permitted video file.",
            422,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        )

    is_news_post = any(k in post_text.lower() for k in ("breaking", "news", "update", "report", "official", "jobs", "hiring")) or len(post_text.split()) >= 25
    category = "news_article" if is_news_post else "social_post"
    first_line = post_text.splitlines()[0][:110]
    title = f"X Post by {author_name}: {first_line}"
    paragraphs = [p.strip() for p in post_text.split("\n\n") if p.strip()]
    segments = [
        {"start": idx + 1, "duration": 0.0, "timestamp": f"P{idx + 1}", "text": para}
        for idx, para in enumerate(paragraphs)
    ]

    return {
        "video_id": f"X_{hashlib.sha1(canonical_url.encode('utf-8')).hexdigest()[:10]}",
        "video_url": canonical_url,
        "content_category": category,
        "title": title,
        "author_name": author_name,
        "publisher": "X (Twitter)",
        "published_at": date_str,
        "thumbnail_url": "",
        "transcript_language": "Public X (Twitter) Post Text",
        "transcript_language_code": "web",
        "transcript_type": "social_oembed",
        "source_kind": "web_live",
        "segments": segments,
        "transcript_text": post_text,
        "word_count": len(post_text.split()),
        "duration_seconds": 0,
    }


def fetch_web_page(raw_url: str) -> dict[str, Any]:
    """Fetch and parse an accessible news article, public X post, or general web page."""
    unwrapped = unwrap_redirect_url(raw_url)
    url = validate_public_http_url(unwrapped)
    parsed = urlparse(url)
    if _is_youtube_host(parsed.netloc):
        raise WebPageError("YouTube links should be analyzed with the YouTube extractor.", 400, "is_youtube")

    social_platform = detect_social_platform(url)
    if social_platform == "X (Twitter)" and "/status/" in parsed.path.lower():
        return _fetch_x_oembed(url)
    if social_platform in {"Facebook", "Instagram", "LinkedIn"}:
        raise WebPageError(
            f"{social_platform} restricts automated extraction of posts, reels, jobs, and videos without logged-in user authorization "
            f"or official platform developer approval (login gate / robots policy). "
            f"We never bypass login walls or invent video details—copy and paste the {social_platform} post, news, joke, or job text below, "
            f"or upload a permitted video file to summarize and translate cleanly into English, Hindi, Telugu, or Tamil.",
            422,
            "social_platform_restricted",
            social_platform=social_platform,
        )
    if social_platform == "X (Twitter)":
        raise WebPageError(
            "Please paste a specific public X (Twitter) post link (containing /status/...) or paste the post text directly below.",
            422,
            "social_platform_restricted",
            social_platform="X (Twitter)",
        )

    _check_robots_txt(url)

    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=10,
            allow_redirects=True,
        )
    except requests.Timeout as exc:
        raise WebPageError("The website took too long to respond. Please try again later.", 504, "timeout") from exc
    except requests.RequestException as exc:
        raise WebPageError(
            f"Could not connect to the website ({type(exc).__name__}). Check the URL and your internet connection.",
            502,
            "network_error",
        ) from exc

    if resp.status_code in {401, 403}:
        raise WebPageError(
            f"Access denied by website (HTTP {resp.status_code}). The site restricts automated access or requires login.",
            403,
            "access_restricted",
        )
    if resp.status_code == 429:
        raise WebPageError(
            "This website is temporarily rate-limiting requests (HTTP 429). Please wait and try again later.",
            429,
            "rate_limited",
        )
    if resp.status_code >= 400:
        raise WebPageError(
            f"Could not open this page (HTTP {resp.status_code}).",
            404 if resp.status_code == 404 else 502,
            "http_error",
        )

    content_type = (resp.headers.get("Content-Type") or "").lower()
    if "html" not in content_type and "xhtml" not in content_type and "text/plain" not in content_type:
        raise WebPageError(
            f"Unsupported link content type ({content_type or 'binary file'}). Only accessible HTML web pages and news articles are supported.",
            415,
            "unsupported_content_type",
        )

    # Ensure UTF-8 regional scripts (Telugu, Hindi, Marathi, Kannada, Tamil, Malayalam, Urdu) decode cleanly
    # even when a regional news server omits charset=utf-8 from HTTP headers.
    enc_lower = str(getattr(resp, "encoding", "") or "").lower()
    raw_bytes = getattr(resp, "content", None)
    if isinstance(raw_bytes, (bytes, bytearray)) and (
        not enc_lower or enc_lower in {"iso-8859-1", "latin-1", "ascii"}
    ):
        try:
            html = bytes(raw_bytes).decode("utf-8")
        except UnicodeDecodeError:
            apparent = str(getattr(resp, "apparent_encoding", "") or "utf-8")
            html = bytes(raw_bytes).decode(apparent, errors="replace")
    else:
        html = resp.text or ""
    low_html = html.lower()
    if any(marker in low_html for marker in BOT_CHALLENGE_MARKERS) and len(html) < 25000:
        raise WebPageError(
            "This page appears to be gated by anti-bot verification, a paywall, or requires interactive login.",
            403,
            "blocked_or_paywalled",
        )

    soup = BeautifulSoup(html, "html.parser")
    ld_meta = _extract_json_ld_metadata(soup)

    og_title = _extract_meta_content(soup, ("property", "og:title"), ("name", "twitter:title"))
    html_title = _clean_text(soup.title.get_text()) if soup.title else ""
    if ld_meta.get("is_news") and ld_meta.get("title"):
        title = ld_meta["title"]
    else:
        title = og_title or html_title or ld_meta.get("title") or parsed.netloc

    publisher = (
        ld_meta.get("publisher")
        or _extract_meta_content(soup, ("property", "og:site_name"), ("name", "application-name"))
        or parsed.netloc.removeprefix("www.")
    )
    author_name = ld_meta.get("author_name") or _extract_meta_content(
        soup, ("name", "author"), ("property", "article:author")
    )
    article_pub_meta = _extract_meta_content(
        soup,
        ("property", "article:published_time"),
        ("property", "article:section"),
        ("name", "news_keywords"),
    )
    published_at = ld_meta.get("published_at") or _extract_meta_content(
        soup,
        ("property", "article:published_time"),
        ("name", "pubdate"),
        ("name", "publishdate"),
        ("name", "date"),
    )
    if not published_at:
        time_tag = soup.find("time")
        if time_tag:
            published_at = _clean_text(str(time_tag.get("datetime") or time_tag.get_text()))[:25]
    if published_at and "T" in published_at:
        published_at = published_at.split("T", 1)[0]

    thumbnail_url = _extract_meta_content(soup, ("property", "og:image"), ("name", "twitter:image"))
    og_type = _extract_meta_content(soup, ("property", "og:type")).lower()

    has_article_tag = soup.find("article") is not None
    url_lower = resp.url.lower()
    has_news_path = any(hint in url_lower for hint in NEWS_URL_HINTS)
    has_news_host = any(h in parsed.netloc.lower() for h in NEWS_HOST_HINTS)
    is_news_article = bool(
        ld_meta.get("is_news")
        or og_type == "article"
        or article_pub_meta
        or (has_article_tag and (published_at or has_news_path or has_news_host))
        or has_news_path
        or (has_news_host and (has_article_tag or bool(ld_meta.get("article_body"))))
    )
    content_category = "news_article" if is_news_article else "webpage"

    # Strip non-article chrome before extracting readable text.
    for tag in soup(["script", "style", "noscript", "nav", "footer", "aside", "form", "iframe", "svg", "button"]):
        tag.decompose()

    main_tag = soup.find("main")
    article_tags = soup.find_all("article")
    first_article = article_tags[0] if article_tags else None
    if main_tag and (len(article_tags) >= 2 or not first_article):
        container = main_tag
    elif first_article and main_tag:
        art_words = len(_clean_text(first_article.get_text(" ", strip=True)).split())
        main_words = len(_clean_text(main_tag.get_text(" ", strip=True)).split())
        container = main_tag if main_words > art_words * 2 and art_words < 200 else first_article
    else:
        container = first_article or main_tag or soup.body or soup
    paragraphs: list[str] = []
    seen_lines: set[str] = set()
    for elem in container.find_all(["p", "h2", "h3", "li"]):
        text = _clean_text(elem.get_text(" ", strip=True))
        if len(text.split()) < 6:
            continue
        if text in seen_lines:
            continue
        seen_lines.add(text)
        paragraphs.append(text)
        if len(paragraphs) >= 120:
            break

    if len(" ".join(paragraphs).split()) < 35 and ld_meta.get("article_body"):
        for sent in re.split(r"(?<=[.!?।॥۔])\s+", str(ld_meta["article_body"])):
            cleaned_sent = _clean_text(sent)
            if len(cleaned_sent.split()) >= 5 and cleaned_sent not in seen_lines:
                seen_lines.add(cleaned_sent)
                paragraphs.append(cleaned_sent)

    full_text = "\n\n".join(paragraphs)
    word_count = len(full_text.split())
    if word_count < 35:
        raise WebPageError(
            "Could not extract enough readable article text from this page (it may require JavaScript rendering, login, or be paywalled).",
            422,
            "insufficient_content",
        )

    segments = [
        {
            "start": idx + 1,
            "duration": 0.0,
            "timestamp": f"P{idx + 1}",
            "text": para,
        }
        for idx, para in enumerate(paragraphs)
    ]

    return {
        "video_id": f"WEB_{hashlib.sha1(resp.url.encode('utf-8')).hexdigest()[:10]}",
        "video_url": resp.url,
        "content_category": content_category,
        "title": title,
        "author_name": author_name or publisher,
        "publisher": publisher,
        "published_at": published_at,
        "thumbnail_url": thumbnail_url if thumbnail_url.startswith(("http://", "https://")) else "",
        "transcript_language": "Web Text",
        "transcript_language_code": "web",
        "transcript_type": "web_article" if is_news_article else "web_page",
        "source_kind": "web_live",
        "segments": segments,
        "transcript_text": full_text,
        "word_count": word_count,
        "duration_seconds": 0,
    }


def get_sample_web_demo(sample_id: str) -> dict[str, Any]:
    """Return a clearly labeled offline sample news article payload."""
    sample = SAMPLE_WEB_DEMOS.get(sample_id)
    if sample is None:
        raise WebPageError("Selected offline news sample was not found.", 404, "sample_not_found")
    paragraphs = sample["paragraphs"]
    if len(" ".join(paragraphs).split()) < 35 and ld_meta.get("article_body"):
        for sent in re.split(r"(?<=[.!?।॥۔])\s+", str(ld_meta["article_body"])):
            cleaned_sent = _clean_text(sent)
            if len(cleaned_sent.split()) >= 5 and cleaned_sent not in seen_lines:
                seen_lines.add(cleaned_sent)
                paragraphs.append(cleaned_sent)

    full_text = "\n\n".join(paragraphs)
    return {
        "video_id": sample["video_id"],
        "video_url": sample["video_url"],
        "content_category": sample["content_category"],
        "title": sample["title"],
        "author_name": sample["author_name"],
        "publisher": sample["publisher"],
        "published_at": sample["published_at"],
        "thumbnail_url": sample["thumbnail_url"],
        "transcript_language": "English (Offline News Sample)",
        "transcript_language_code": "en",
        "transcript_type": "sample_demo",
        "source_kind": sample["source_kind"],
        "segments": [
            {"start": idx + 1, "duration": 0.0, "timestamp": f"P{idx + 1}", "text": p}
            for idx, p in enumerate(paragraphs)
        ],
        "transcript_text": full_text,
        "word_count": len(full_text.split()),
        "duration_seconds": 0,
    }


def list_sample_web_demos() -> list[dict[str, str]]:
    """Return metadata for offline news sample demos."""
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "category": item["content_category"],
        }
        for item in SAMPLE_WEB_DEMOS.values()
    ]
