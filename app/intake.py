"""S1 Intake: same-domain site crawl (robots.txt respected) and deck text extraction."""
from __future__ import annotations

import base64
import io
import ipaddress
import socket
import threading
import time
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "LighthouseGTM-MVP/0.1 (+site analysis for the site owner)"
MAX_PAGES = 3  # Keep analysis fast on serverless hosts.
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


def _public_get(client, url, domain):
    """Pin each connection to a validated public address, including redirects."""
    for _ in range(5):
        target = httpx.URL(url)
        host = target.raw_host.decode("ascii")
        if (target.scheme not in ("http", "https") or target.userinfo or target.port is not None
                or registrable(host) != domain or ":" in host):
            raise ValueError("Unsupported website address")
        addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        public = [ipaddress.ip_address(row[4][0]) for row in addresses]
        if not public or any(not ip.is_global or ip.is_multicast for ip in public):
            raise ValueError("Public sites only")
        ip = min(public, key=lambda addr: addr.version)
        with client.stream("GET", target.copy_with(host=str(ip)), headers={"Host": host},
                           extensions={"sni_hostname": host}) as response:
            if response.is_redirect and response.headers.get("location"):
                url = urljoin(str(target), response.headers["location"])
                continue
            content = bytearray()
            for block in response.iter_bytes(65536):
                if len(content) + len(block) > 3_000_000:
                    raise ValueError("Page too large")
                content.extend(block)
            return httpx.Response(response.status_code, content=bytes(content),
                                  headers={"Content-Type": response.headers.get("content-type", "")},
                                  request=httpx.Request("GET", target))
    raise ValueError("Too many redirects")


def crawl_site(url: str, max_pages: int = MAX_PAGES) -> dict:
    """Fetch home page + up to max_pages-1 same-domain pages. Returns pages read and skipped (FR-A3)."""
    start = normalize_url(url)
    base = urlparse(start)
    domain = registrable(base.netloc)
    robots = RobotFileParser()
    robots_url = f"{base.scheme}://{base.netloc}/robots.txt"
    pages: list[dict] = []
    skipped: list[dict] = []
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=False, timeout=4, trust_env=False) as client:
        try:
            rr = _public_get(client, robots_url, domain)
            robots.parse(rr.text.splitlines() if rr.status_code == 200 else [])
        except httpx.HTTPError:
            robots.parse([])
        queue = [start]
        seen: set[str] = set()
        deadline = time.monotonic() + 35
        while queue and len(pages) < max_pages and len(seen) < 25 and time.monotonic() < deadline:
            u = queue.pop(0)
            key = u.split("#")[0].rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            if not robots.can_fetch(USER_AGENT, u):
                skipped.append({"url": u, "reason": "disallowed by robots.txt"})
                continue
            try:
                r = _public_get(client, u, domain)
            except (httpx.HTTPError, ValueError, OSError) as e:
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
            queue.extend(l for l in links[:100] if l.rstrip("/") not in seen)
    return {"domain": domain, "pages": pages, "skipped": skipped}


MAX_IMAGE_SLIDES = 8
IMAGE_ONLY_CHARS = 20
_pdf_lock = threading.Lock()


def _jpeg_b64(pil_image) -> str:
    img = pil_image.convert("RGB")
    img.thumbnail((1400, 1400))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def extract_deck(filename: str, data: bytes) -> dict:
    """Extract text per slide/page from PDF or PPTX (FR-A4).

    Slides with (almost) no text are rendered/pulled as images so the multimodal model can read them.
    """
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
    image_only = [s["slide"] for s in slides if len(s["text"]) < IMAGE_ONLY_CHARS]
    images: list[dict] = []
    try:
        if name.endswith(".pdf"):
            images = _pdf_page_images(data, image_only[:MAX_IMAGE_SLIDES])
        else:
            images = _pptx_slide_images(data, image_only[:MAX_IMAGE_SLIDES])
    except Exception:  # image extraction is best effort; text analysis still runs
        images = []
    return {"filename": filename, "slides": slides, "image_only_slides": image_only, "images": images}


def _pdf_page_images(data: bytes, pages: list[int]) -> list[dict]:
    import pypdfium2 as pdfium
    out = []
    # PDFium must not operate concurrently within a threaded Gunicorn worker.
    with _pdf_lock, pdfium.PdfDocument(data) as doc:
        for n in pages:
            page = doc[n - 1]
            scale = min(1.5, 1400 / max(page.get_size()))
            bitmap = page.render(scale=scale)
            try:
                out.append({"mime": "image/jpeg", "b64": _jpeg_b64(bitmap.to_pil()), "label": f"deck:slide-{n}"})
            finally:
                bitmap.close()
                page.close()
    return out


def _pptx_slide_images(data: bytes, slide_nums: list[int]) -> list[dict]:
    """PPTX can't be rendered without LibreOffice, so send the largest picture on each image-only slide."""
    from PIL import Image
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    prs = Presentation(io.BytesIO(data))
    out = []
    for n in slide_nums:
        pics = [sh for sh in prs.slides[n - 1].shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE]
        if not pics:
            continue
        biggest = max(pics, key=lambda sh: (sh.width or 0) * (sh.height or 0))
        out.append({"mime": "image/jpeg", "b64": _jpeg_b64(Image.open(io.BytesIO(biggest.image.blob))), "label": f"deck:slide-{n}"})
    return out
