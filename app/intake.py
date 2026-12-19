"""S1 Intake: same-domain site crawl (robots.txt respected) and deck text extraction."""
from __future__ import annotations

import io
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "LighthouseGTM-MVP/0.1 (+site analysis for the site owner)"
MAX_PAGES = 10
MAX_CHARS_PER_PAGE = 6000
MAX_DECK_BYTES = 25 * 1024 * 1024
PRIORITY_HINTS = ("pricing", "about", "product", "customers", "solutions", "features", "platform", "careers", "blog")


class _TextAndLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.links: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if not self._skip:
            s = data.strip()
            if s:
                self.text.append(s)


def normalize_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def registrable(host: str) -> str:
    host = (host or "").lower().split(":")[0]
    return host[4:] if host.startswith("www.") else host


def crawl_site(url: str, max_pages: int = MAX_PAGES) -> dict:
    """Fetch home page + up to max_pages-1 same-domain pages. Returns pages read and skipped (FR-A3)."""
    start = normalize_url(url)
    base = urlparse(start)
    domain = registrable(base.netloc)
    robots = RobotFileParser()
    robots_url = f"{base.scheme}://{base.netloc}/robots.txt"
    pages: list[dict] = []
    skipped: list[dict] = []
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=15) as client:
        try:
            rr = client.get(robots_url)
            robots.parse(rr.text.splitlines() if rr.status_code == 200 else [])
        except httpx.HTTPError:
            robots.parse([])
        queue = [start]
        seen: set[str] = set()
        while queue and len(pages) < max_pages:
            u = queue.pop(0)
            key = u.split("#")[0].rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            if not robots.can_fetch(USER_AGENT, u):
                skipped.append({"url": u, "reason": "disallowed by robots.txt"})
                continue
            try:
                r = client.get(u)
            except httpx.HTTPError as e:
                skipped.append({"url": u, "reason": f"fetch failed: {type(e).__name__}"})
                continue
            if r.status_code != 200:
                skipped.append({"url": u, "reason": f"HTTP {r.status_code}"})
                continue
            if "html" not in r.headers.get("content-type", ""):
                skipped.append({"url": u, "reason": "not an HTML page"})
                continue
            p = _TextAndLinks()
            p.feed(r.text)
            text = re.sub(r"\s+", " ", " ".join(p.text))[:MAX_CHARS_PER_PAGE]
            pages.append({"url": str(r.url), "title": p.title.strip(), "text": text})
            links = []
            for href in p.links:
                full = urljoin(str(r.url), href).split("#")[0]
                pu = urlparse(full)
                if pu.scheme in ("http", "https") and registrable(pu.netloc) == domain:
                    if not re.search(r"\.(pdf|png|jpe?g|gif|svg|zip|mp4|css|js)$", pu.path, re.I):
                        links.append(full)
            # prioritise pricing/about/product pages
            links.sort(key=lambda l: 0 if any(h in l.lower() for h in PRIORITY_HINTS) else 1)
            queue.extend(l for l in links if l.rstrip("/") not in seen)
    return {"domain": domain, "pages": pages, "skipped": skipped}


def extract_deck(filename: str, data: bytes) -> dict:
    """Extract text per slide/page from PDF or PPTX (FR-A4). Image-only slides are flagged, not OCR'd."""
    if len(data) > MAX_DECK_BYTES:
        raise ValueError("Deck is larger than 25 MB.")
    name = filename.lower()
    slides: list[dict] = []
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        for i, page in enumerate(reader.pages, 1):
            slides.append({"slide": i, "text": re.sub(r"\s+", " ", page.extract_text() or "").strip()})
    elif name.endswith(".pptx"):
        from pptx import Presentation
        prs = Presentation(io.BytesIO(data))
        for i, slide in enumerate(prs.slides, 1):
            parts = []
            for shape in slide.shapes:
                if shape.has_text_frame:
                    parts.append(shape.text_frame.text)
            slides.append({"slide": i, "text": re.sub(r"\s+", " ", " ".join(parts)).strip()})
    else:
        raise ValueError("Deck must be a .pdf or .pptx file.")
    image_only = [s["slide"] for s in slides if len(s["text"]) < 20]
    return {"filename": filename, "slides": slides, "image_only_slides": image_only}
