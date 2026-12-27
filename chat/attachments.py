"""Turn an attached file into text or a picture the model can read. Nothing in a file is ever run."""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
import zlib
from datetime import datetime, timedelta
from xml.etree import ElementTree

MAX_BYTES = 25 * 1024 * 1024
MAX_XML = 60 * 1024 * 1024
MAX_SIDE = 1568
OLE = bytes.fromhex("d0cf11e0a1b11ae1")                    # how old and password protected Office files begin
BUILT_IN_DATES = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}
NEWER = {"doc": "docx", "xls": "xlsx", "ppt": "pptx"}
KNOWN = "PDF, Word, Excel, PowerPoint, metin veya resim ekle."
PICTURES = {"png", "jpg", "jpeg", "webp", "bmp", "gif"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class BadFile(ValueError):
    """The message is shown to the user as it is."""


def read(name: str, data: bytes) -> dict:
    """-> {"kind": "text", "text"} or {"kind": "image", "data", "ext"}"""
    if not data:
        raise BadFile(f"{name} boş bir dosya.")
    if len(data) > MAX_BYTES:
        raise BadFile(f"{name} çok büyük. En fazla 25 MB eklenebilir.")
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in PICTURES:
        return _picture(name, data)
    if ext == "pdf":
        text = _pdf(name, data)
    elif ext in OFFICE:
        text = _office(name, data, OFFICE[ext])
    elif ext in NEWER:
        raise BadFile(f"{name} eski biçimde. Dosyayı açıp .{NEWER[ext]} olarak kaydet, sonra onu ekle.")
    elif ext in ("zip", "rar", "7z", "exe", "heic", "heif"):
        raise BadFile(f"{name}: .{ext} dosyası okunamıyor. {KNOWN}")
    else:
        text = _plain(name, data)
    text = re.sub(r"\n{4,}", "\n\n\n", text.replace("\r\n", "\n").replace("\x00", "")).strip()
    if not text:
        raise BadFile(f"{name} içinde okunabilir yazı yok. Taranmış bir belgeyse sayfanın resmini ekle.")
    return {"kind": "text", "text": text}


def _plain(name: str, data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:4096]:
        raise BadFile(f"{name} metin dosyası değil. {KNOWN}")
    for enc in ("utf-8-sig", "cp1254"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _pdf(name: str, data: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise BadFile(f"{name} parolalı. Parolasız bir kopyasını ekle.")
        return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)
    except BadFile:
        raise
    except Exception as e:  # noqa: BLE001 - a broken PDF can fail in many ways inside the library
        raise BadFile(f"{name} açılamadı. Dosya bozuk olabilir.") from e


def _local(node) -> str:
    """The name without its namespace: "strict" Office files use other ones."""
    return node.tag.rsplit("}", 1)[-1]


class _Office:
    """The parts of a Word, Excel or PowerPoint file. Together they may not grow over MAX_XML when unpacked."""

    def __init__(self, name: str, z: zipfile.ZipFile):
        self.name, self.z, self.left = name, z, MAX_XML

    def raw(self, part: str) -> bytes:
        info = self.z.getinfo(part)
        self.left -= info.file_size
        if self.left < 0:
            raise BadFile(f"{self.name} açılınca çok büyüyor, okunmadı.")
        raw = self.z.read(info)
        if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw:
            raise BadFile(f"{self.name} açılamadı. Dosya bozuk olabilir.")
        return raw

    def xml(self, part: str):
        root = ElementTree.fromstring(self.raw(part))
        for parent in list(root.iter()):               # a text box is stored twice, the second time for old programs
            for child in [c for c in parent if _local(c) == "Fallback"]:
                parent.remove(child)
        return root

    def links(self, part: str) -> dict[str, tuple[str, str]]:
        """id -> (kind, part) of what this part points to"""
        folder, name = posixpath.split(part)
        rels = f"{folder}/_rels/{name}.rels"
        if rels not in self.z.namelist():
            return {}
        return {r.get("Id"): (r.get("Type", "").rsplit("/", 1)[-1],
                              posixpath.normpath(posixpath.join("/" + folder, r.get("Target", ""))).lstrip("/"))
                for r in self.xml(rels) if r.get("TargetMode") != "External"}


def _office(name: str, data: bytes, read_parts) -> str:
    if data.startswith(OLE):
        raise BadFile(f"{name} parolalı ya da eski biçimde. Parolasız, yeni biçimde bir kopyasını ekle.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return read_parts(_Office(name, z))
    except BadFile:
        raise
    except (zipfile.BadZipFile, zlib.error, LookupError, ElementTree.ParseError, OSError, EOFError, RuntimeError,
            ValueError, OverflowError) as e:
        raise BadFile(f"{name} açılamadı. Dosya bozuk olabilir.") from e


def _docx(office: _Office) -> str:
    lines = []

    def paragraph(p) -> str:
        out = []
        for node in p.iter():
            if node.tag == W + "t":
                out.append(node.text or "")
            elif node.tag == W + "tab":
                out.append("\t")
            elif node.tag == W + "br":
                out.append("\n")
        return "".join(out)

    def walk(parent):
        for node in parent:
            if node.tag == W + "p":
                lines.append(paragraph(node))
            elif node.tag == W + "tbl":
                for row in node.iter(W + "tr"):
                    lines.append(" | ".join(" ".join(paragraph(p) for p in cell.iter(W + "p")).strip()
                                            for cell in row.iter(W + "tc")))
            else:
                walk(node)

    walk(office.xml("word/document.xml"))
    return "\n".join(lines)


def _xlsx(office: _Office) -> str:
    book = office.xml("xl/workbook.xml")
    links = office.links("xl/workbook.xml")
    parts = office.z.namelist()
    words = [_text(si) for si in office.xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in parts else []
    dates = _date_styles(office.xml("xl/styles.xml")) if "xl/styles.xml" in parts else set()
    start = datetime(1904, 1, 1) if any(_local(n) == "workbookPr" and n.get("date1904") in ("1", "true")
                                        for n in book) else datetime(1899, 12, 30)
    out = []
    for sheet in (n for n in book.iter() if _local(n) == "sheet"):
        kind, part = links.get(next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None), ("", ""))
        if kind != "worksheet":                        # a page that holds only a chart
            continue
        rows = []
        for _, node in ElementTree.iterparse(io.BytesIO(office.raw(part))):
            if _local(node) != "row":
                continue
            row, column = {}, 0
            for cell in (c for c in node if _local(c) == "c"):
                letters = re.match(r"[A-Z]+", cell.get("r") or "")
                column = _column(letters[0]) if letters else column + 1
                value = _cell(cell, words, dates, start)
                if value:
                    row[column] = value
            if row:
                rows.append(row)
            node.clear()                               # a big sheet must not stay in memory twice
        used = sorted({c for row in rows for c in row})
        if rows:
            lines = [" | ".join(row.get(c, "") for c in used if c <= max(row)) for row in rows]
            out.append("\n".join([f"[Sayfa: {sheet.get('name')}]", *lines]))
    return "\n\n".join(out)


def _column(letters: str) -> int:
    n = 0
    for c in letters:
        n = n * 26 + ord(c) - 64
    return n


def _text(node) -> str:
    """The text of a cell; the reading help of Japanese texts (rPh) is not part of it."""
    if _local(node) == "t":
        return node.text or ""
    return "".join(_text(c) for c in node if _local(c) != "rPh")


def _date_styles(styles) -> set[int]:
    """The cell styles that show a number as a date or a time."""
    own = {n.get("numFmtId"): n.get("formatCode") or "" for n in styles.iter() if _local(n) == "numFmt"}

    def is_date(number: str) -> bool:
        if number in own:                              # texts in quotes, colours and escaped letters are no date signs
            return bool(re.search(r"[ymdhs]", re.sub(r'"[^"]*"|\\.|\[(?!h+\]|m+\]|s+\])[^\]]*\]|General', "", own[number]), re.I))
        return number.isdigit() and int(number) in BUILT_IN_DATES
    formats = next((n for n in styles if _local(n) == "cellXfs"), ())
    return {i for i, xf in enumerate(formats) if is_date(xf.get("numFmtId") or "0")}


def _cell(cell, words: list[str], dates: set[int], start: datetime) -> str:
    kind = cell.get("t", "n")
    inside = {_local(n): n for n in cell}
    if kind == "inlineStr":
        return _line(_text(inside["is"])) if "is" in inside else ""
    value = inside["v"].text or "" if "v" in inside else ""
    if not value:                                      # written by a program that did not calculate
        return f"={inside['f'].text}" if "f" in inside and inside["f"].text else ""
    if kind == "s":
        return _line(words[int(value)])
    if kind == "b":
        return "DOĞRU" if value == "1" else "YANLIŞ"
    if kind != "n":                                    # a calculated text, an error, a written date
        return _line(value)
    number = float(value)
    if int(cell.get("s") or 0) in dates and 0 <= number < 2958466:       # up to the year 9999
        when = start + timedelta(seconds=round(number * 86400))
        if number < 1:
            return f"{when:%H:%M}"
        return f"{when:%Y-%m-%d}" if number == int(number) else f"{when:%Y-%m-%d %H:%M}"
    return f"{number:.15g}" if abs(number) < 1e15 else value


def _line(text: str) -> str:
    return " ".join(text.split())


def _pptx(office: _Office) -> str:
    show = office.xml("ppt/presentation.xml")
    links = office.links("ppt/presentation.xml")
    out = []
    for i, slide in enumerate((n for n in show.iter() if _local(n) == "sldId"), 1):
        part = links[next(v for k, v in slide.attrib.items() if k.endswith("}id"))][1]
        lines = _shapes(office.xml(part), skip=("sldNum", "dt", "ftr"))
        for kind, notes in office.links(part).values():
            said = _shapes(office.xml(notes), only="body") if kind == "notesSlide" else []
            if said:
                lines.append("Notlar: " + "\n".join(said))
        if lines:
            out.append("\n".join([f"[Slayt {i}]", *lines]))
    return "\n\n".join(out)


def _shapes(node, skip=(), only=None) -> list[str]:
    """The paragraphs and table rows of a slide, without the page number and the like."""
    name = _local(node)
    if name == "sp":
        kind = next((n.get("type") for n in node.iter() if _local(n) == "ph"), None)
        if kind in skip or (only and kind != only):
            return []
    if name == "p":
        text = "".join("\n" if _local(n) == "br" else n.text or "" for n in node.iter() if _local(n) in ("t", "br"))
        return [text.strip()] if text.strip() else []
    if name == "tr":
        return [" | ".join(" ".join(_shapes(cell)) for cell in node if _local(cell) == "tc")]
    return [line for child in node for line in _shapes(child, skip, only)]


OFFICE = {"docx": _docx, "xlsx": _xlsx, "xlsm": _xlsx, "pptx": _pptx}


def _picture(name: str, data: bytes) -> dict:
    from PIL import Image, ImageOps
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 80_000_000:
                raise BadFile(f"{name} çok büyük bir resim. Küçültüp tekrar ekle.")
            im = ImageOps.exif_transpose(im)
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, "white")
                flat.paste(im, mask=im.getchannel("A"))
                im = flat
            im.convert("RGB").save(out, "JPEG", quality=92)
    except BadFile:
        raise
    except Exception as e:  # noqa: BLE001 - Pillow raises many types for a broken picture
        raise BadFile(f"{name} açılamadı. Resim bozuk olabilir.") from e
    return {"kind": "image", "data": out.getvalue(), "ext": "jpg"}
