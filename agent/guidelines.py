"""Offline-friendly guidelines parsing and task-specific retrieval.

Only explicit local files or HTTP(S) URLs supplied by the operator are read.
A full original text is kept in memory for retrieval; no external model API is used.
"""
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

MAX_BYTES = 5_000_000

class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if tag in ("h1", "h2", "h3", "h4", "p", "li", "table", "tr", "br"):
            self.output.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        if tag in ("h1", "h2", "h3", "h4", "p", "li", "tr"):
            self.output.append("\n")
    def handle_data(self, data):
        if not self.skip:
            self.output.append(data)
    def text(self):
        return "".join(self.output)

def extract_document(data: bytes, content_type: str):
    if content_type == "application/pdf" or data[:5] == b"%PDF-":
        from pypdf import PdfReader
        doc = PdfReader(BytesIO(data))
        if len(doc.pages) > 500:
            raise ValueError("Document too long: 500-page limit")
        result = []
        for n, page in enumerate(doc.pages):
            result.append(f"\n[PDF page {n+1}]\n" + (page.extract_text() or ""))
        text = "\n".join(result)
    else:
        text = data.decode("utf-8-sig", errors="replace")
        if content_type in ("text/html", "application/xhtml+xml") or "<html" in text[:1500].lower():
            extractor = TextExtractor()
            extractor.feed(text)
            text = extractor.text()
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 30:
        raise ValueError("Guidelines contain too little readable text")
    return text

def load_guidelines(source: str):
    if not source:
        raise ValueError("No guidelines source supplied")
    parsed = urlparse(source)
    candidate = Path(source).expanduser() if parsed.scheme not in ("http", "https") else None
    if candidate is not None and candidate.is_file():
        if candidate.stat().st_size > MAX_BYTES:
            raise ValueError("Guidelines exceed size limit")
        data = candidate.read_bytes()
        ct = "application/pdf" if candidate.suffix.lower() == ".pdf" else "text/plain"
        return extract_document(data, ct)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise ValueError("Guidelines source must be an existing file or HTTP(S) URL")
    with urlopen(Request(source, headers={"User-Agent": "RaterAgentAI/1.0"}), timeout=20) as response:
        data = response.read(MAX_BYTES + 1)
        content_type = response.headers.get_content_type()
    if len(data) > MAX_BYTES:
        raise ValueError("Guidelines exceed size limit")
    if content_type not in ("text/plain", "text/html", "application/pdf", "text/markdown",
                            "application/octet-stream", "application/xhtml+xml"):
        raise ValueError(f"Unsupported guidelines media type: {content_type}")
    return extract_document(data, content_type)

def guideline_context(text: str, task: dict, max_chars=10000):
    """Select relevant guideline passages without sending a huge guide to a small model."""
    if len(text) <= max_chars:
        return text
    # Reserve room for rubric definitions before retrieving topical excerpts.
    priority_titles = (
        "Page Quality Scale", "Needs Met: FailsM", "How Needs Met and Page Quality Relate",
        "Common errors in Needs Met scoring", "Common errors in Page Quality scoring",
        "What should I rate?",
    )
    reserved = []
    for title in priority_titles:
        locations = [m.start() for m in re.finditer(re.escape(title), text, re.I)]
        if not locations:
            continue
        pos = locations[-1] if title == "What should I rate?" else locations[0]
        excerpt = text[pos:pos + 1050]
        if excerpt not in reserved:
            reserved.append("[Core rule: " + title + "]\n" + excerpt)
    base = "\n\n".join(reserved)
    if len(base) > max_chars * 0.65:
        base = base[:int(max_chars * 0.65)]
    snippets = []
    for block in re.split(r"\n\s*\n", text):
        if len(block) <= 1500:
            snippets.append(block)
        else:
            snippets.extend(block[i:i+1400] for i in range(0, len(block), 1400))
    words = set(re.findall(r"[a-z0-9]{4,}", " ".join(str(v) for v in task.values()).lower()))
    scored = []
    for index, snippet in enumerate(snippets):
        tokens = set(re.findall(r"[a-z0-9]{4,}", snippet.lower()))
        scored.append((len(words & tokens), index, snippet))
    # Preserve front-matter for global instructions; rank the rest by topical overlap.
    chosen = [base, snippets[0]]
    length = sum(len(x) for x in chosen)
    for _, index, snippet in sorted(scored[1:], key=lambda x:(-x[0], x[1])):
        if length + len(snippet) + 30 > max_chars:
            continue
        chosen.append(f"[Guideline section {index+1}]\n{snippet}")
        length += len(snippet) + 30
    return "\n\n".join(chosen)
