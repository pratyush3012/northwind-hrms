"""Read text out of PDF, DOCX, TXT and Markdown files, and check quotes against it."""
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def read_pages(path: Path) -> list[str]:
    """Text of each page (a DOCX or TXT counts as one page)."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        return [(p.extract_text() or "") for p in PdfReader(str(path)).pages]
    if suffix == ".docx":
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        root = ElementTree.fromstring(xml)
        paras = ["".join(t.text or "" for t in p.iter(f"{{{ns['w']}}}t")) for p in root.iter(f"{{{ns['w']}}}p")]
        return ["\n".join(paras)]
    if suffix in (".txt", ".md"):
        return [path.read_text(encoding="utf-8", errors="replace")]
    raise ValueError(f"Can't read {path.name}. Use PDF, DOCX, TXT or MD.")


def read_text(path: Path) -> str:
    # PDF bullet glyphs often come out as private-use characters that show as boxes: make them bullets
    return re.sub(r"[\ue000-\uf8ff]", "\u2022", "\n".join(read_pages(path)))


def normalize(s: str) -> str:
    """Lowercase, straight quotes, single spaces, no bullets. Used only for matching."""
    s = s.lower()
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-").replace("\u2022", " ").replace("\u00a0", " ")
    s = re.sub(r"-\s*\n\s*", "", s)          # words broken across lines in PDFs
    s = re.sub(r"[\s*_#>|]+", " ", s)
    return s.strip(" .;:,")


def quote_found(quote: str, text: str) -> bool:
    """True if the quote really appears in the text (ignoring case, spacing, punctuation at the ends)."""
    hay = normalize(text)
    # a quote may skip words with "..." - then every piece must appear, in order
    parts = [normalize(p) for p in re.split(r"\.\.\.|\u2026", quote or "")]
    parts = [p for p in parts if p]
    if not parts or sum(len(p) for p in parts) < 4:
        return False
    pos = 0
    for p in parts:
        i = hay.find(p, pos)
        if i < 0:
            return False
        pos = i + len(p)
    return True
