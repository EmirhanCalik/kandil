import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import attachments
from attachments import BadFile
from store import Store, title_from

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(body: str, head: str = "") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f'<?xml version="1.0"?>{head}<w:document {W}><w:body>{body}</w:body></w:document>')
    return out.getvalue()


def office(**parts) -> bytes:
    """A zip with these files; "__" stands for "/"."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in parts.items():
            z.writestr(name.replace("__", "/") + (".rels" if "_rels" in name else ".xml"), f'<?xml version="1.0"?>{text}')
    return out.getvalue()


def rels(**targets) -> str:
    return "<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>" + "".join(
        f"<Relationship Id='{k}' Type='x/{t.split(':')[0]}' Target='{t.split(':')[1]}'/>"
        for k, t in targets.items()) + "</Relationships>"


def xlsx(rows: str, more: str = "") -> bytes:
    ns = "xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'"
    r = "xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships'"
    return office(
        xl__workbook=f"<workbook {ns} {r}><sheets><sheet name='Mart' sheetId='2' r:id='r2'/>"
                     "<sheet name='Boş' sheetId='1' r:id='r1'/></sheets></workbook>",
        **{"xl___rels__workbook.xml": rels(r1="worksheet:worksheets/sheet1.xml", r2="worksheet:/xl/worksheets/sheet2.xml")},
        xl__sharedStrings=f"<sst {ns}><si><t>Ürün</t></si><si><r><t>Fi</t></r><r><t>yat</t></r><rPh><t>x</t></rPh></si></sst>",
        xl__styles=f"<styleSheet {ns}><numFmts><numFmt numFmtId='164' formatCode='dd/mm/yyyy hh:mm'/>"
                   "<numFmt numFmtId='165' formatCode='#,##0 &quot;adet&quot;'/></numFmts><cellXfs><xf numFmtId='0'/>"
                   "<xf numFmtId='14'/><xf numFmtId='164'/><xf numFmtId='165'/></cellXfs></styleSheet>",
        xl__worksheets__sheet1=f"<worksheet {ns}><sheetData/></worksheet>",
        xl__worksheets__sheet2=f"<worksheet {ns}>{more}<sheetData>{rows}</sheetData></worksheet>")


def picture(mode="RGB", size=(30, 20), fmt="PNG") -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new(mode, size).save(out, fmt)
    return out.getvalue()


class Attachments(unittest.TestCase):
    def test_text_in_turkish_encodings(self):
        for enc in ("utf-8", "utf-8-sig", "cp1254", "utf-16"):
            self.assertEqual(attachments.read("a.txt", "ığüşöç İĞÜŞÖÇ".encode(enc))["text"], "ığüşöç İĞÜŞÖÇ", enc)

    def test_word_paragraphs_and_table(self):
        def p(t):
            return f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
        table = f"<w:tbl><w:tr><w:tc>{p('Ad')}</w:tc><w:tc>{p('Yaş')}</w:tc></w:tr></w:tbl>"
        self.assertEqual(attachments.read("a.docx", docx(p("Merhaba") + table + p("Son")))["text"], "Merhaba\nAd | Yaş\nSon")

    def test_word_with_entities_is_refused(self):
        with self.assertRaises(BadFile):
            attachments.read("a.docx", docx("<w:p/>", '<!DOCTYPE x [<!ENTITY a "b">]>'))

    def test_a_text_box_in_word_is_read_once(self):
        t = "<w:p><w:r><w:t>kutu</w:t></w:r></w:p>"
        both = (f'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice>{t}'
                f"</mc:Choice><mc:Fallback>{t}</mc:Fallback></mc:AlternateContent>")
        self.assertEqual(attachments.read("a.docx", docx(both))["text"], "kutu")

    def test_excel(self):
        rows = ("<row r='1'><c r='A1' t='s'><v>0</v></c><c r='D1' t='s'><v>1</v></c>"
                "<c r='E1' t='inlineStr'><is><t>Gün</t></is></c>"
                "</row><row r='3'><c r='A3' t='str'><f>x</f><v>Çay</v></c><c r='D3'><v>0.30000000000000004</v></c>"
                "<c r='E3' s='1'><v>46382</v></c></row><row r='4'><c r='D4' s='3'><v>1250</v></c>"
                "<c r='E4' s='2'><v>46382.5</v></c></row><row r='5'><c r='A5' t='b'><v>1</v></c>"
                "<c r='D5' t='e'><v>#DIV/0!</v></c></row>")
        self.assertEqual(attachments.read("a.XLSX", xlsx(rows))["text"],
                         "[Sayfa: Mart]\nÜrün | Fiyat | Gün\nÇay | 0.3 | 2026-12-26\n | 1250 | 2026-12-26 12:00\nDOĞRU | #DIV/0!")

    def test_excel_without_any_cell(self):
        with self.assertRaisesRegex(BadFile, "yazı yok"):
            attachments.read("a.xlsx", xlsx(""))

    def test_powerpoint(self):
        a = ("xmlns:a='http://schemas.openxmlformats.org/drawingml/2006/main' "
             "xmlns:p='http://schemas.openxmlformats.org/presentationml/2006/main' "
             "xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships'")

        def p(t):
            return f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>"

        def slide(body):
            return f"<p:sld {a}><p:sp>{body}</p:sp></p:sld>"
        table = f"<a:tbl><a:tr><a:tc>{p('Ad')}</a:tc><a:tc>{p('Yaş')}</a:tc></a:tr></a:tbl>"
        data = office(ppt__presentation=f"<p:presentation {a}><p:sldIdLst><p:sldId r:id='b'/><p:sldId r:id='a'/></p:sldIdLst>"
                                        "</p:presentation>",
                      **{"ppt___rels__presentation.xml": rels(a="slide:slides/slide1.xml", b="slide:slides/slide2.xml"),
                         "ppt__slides___rels__slide2.xml": rels(n="notesSlide:../notesSlides/notesSlide1.xml")},
                      ppt__slides__slide1=slide(table), ppt__slides__slide2=slide(p("Başlık") + p("Madde")),
                      ppt__notesSlides__notesSlide1=f"<p:notes {a}><p:sp><p:nvPr><p:ph type='body'/></p:nvPr>"
                                                    f"{p('Yavaş anlat')}</p:sp>"
                                                    f"<p:sp><p:nvPr><p:ph type='sldNum'/></p:nvPr>{p('1')}</p:sp></p:notes>")
        self.assertEqual(attachments.read("a.pptx", data)["text"],
                         "[Slayt 1]\nBaşlık\nMadde\nNotlar: Yavaş anlat\n\n[Slayt 2]\nAd | Yaş")

    def test_office_files_that_open_too_big_are_refused(self):
        self.addCleanup(setattr, attachments, "MAX_XML", attachments.MAX_XML)
        attachments.MAX_XML = 1500                     # every part is small, together they are not
        with self.assertRaisesRegex(BadFile, "çok büyüyor"):
            attachments.read("a.xlsx", xlsx("<row r='1'><c r='A1'><v>1</v></c></row>" * 20))

    def test_old_office_files_say_what_to_do(self):
        with self.assertRaisesRegex(BadFile, r"\.xlsx"):
            attachments.read("a.xls", b"x")

    def test_pdf(self):
        text = "BT /F1 12 Tf 20 100 Td (Fatura 1284) Tj ET"
        objects = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
                   "<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                   f"<</Length {len(text)}>>stream\n{text}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        raw, at = "%PDF-1.4\n", []
        for i, o in enumerate(objects, 1):
            at.append(len(raw))
            raw += f"{i} 0 obj{o}endobj\n"
        start = len(raw)
        raw += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{a:010} 00000 n \n" for a in at)
        raw += f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{start}\n%%EOF"
        self.assertEqual(attachments.read("a.pdf", raw.encode())["text"], "Fatura 1284")

    def test_pictures_become_small_jpeg(self):
        from PIL import Image
        for mode in ("RGB", "RGBA", "P", "L"):
            r = attachments.read("a.png", picture(mode, (3000, 100)))
            self.assertEqual((r["kind"], r["ext"]), ("image", "jpg"))
            self.assertLessEqual(max(Image.open(io.BytesIO(r["data"])).size), attachments.MAX_SIDE)

    def test_bad_files_give_a_message(self):
        for name, data in (("a.txt", b""), ("a.txt", b"   \n"), ("a.pdf", b"no"), ("a.docx", b"no"), ("a.png", b"no"),
                           ("a.xlsx", b"PK"), ("a.pptx", b"PK"), ("b.xlsx", docx("")), ("a.zip", b"PK"),
                           ("a.bin", b"\x01\x00\x02"),
                           ("a.txt", b"x" * (attachments.MAX_BYTES + 1))):
            with self.assertRaises(BadFile, msg=name) as e:
                attachments.read(name, data)
            self.assertIn(name, str(e.exception))


class Chats(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = Store(self.root)

    def test_save_rename_list_delete(self):
        a, b = self.store.new("Bir"), self.store.new("İki")
        name = self.store.add_picture(b"x", "jpg")
        a["messages"].append({"role": "user", "text": "ş", "attachments": [{"kind": "image", "file": name}]})
        self.store.save(b)
        self.store.save(a)
        self.assertEqual([c["title"] for c in self.store.list()], ["Bir", "İki"])
        self.store.rename(b["id"], "Yeni")
        self.assertEqual([c["title"] for c in self.store.list()], ["Bir", "Yeni"])
        self.store.delete(a["id"])
        with self.assertRaises(KeyError):
            self.store.load(a["id"])
        with self.assertRaises(KeyError):
            self.store.picture(name)

    def test_pinned_chats_come_first(self):
        old, new = self.store.new("eski"), self.store.new("yeni")
        self.store.save(old)
        self.store.save(new)
        before = self.store.load(old["id"])["updated"]
        self.store.pin(old["id"], True)
        self.assertEqual([(c["title"], c["pinned"]) for c in self.store.list()], [("eski", True), ("yeni", False)])
        self.assertEqual(self.store.load(old["id"])["updated"], before)
        self.store.rename(old["id"], "adı değişti")
        self.assertTrue(self.store.list()[0]["pinned"])
        self.store.pin(old["id"], False)
        self.assertFalse(any(c["pinned"] for c in self.store.list()))

    def test_a_picture_goes_with_the_last_message_that_shows_it(self):
        asked, drawn, other = (self.store.add_picture(b"x", "jpg") for _ in range(3))
        chat = self.store.new("Bir")
        chat["messages"] = [{"role": "user", "attachments": [{"kind": "image", "file": asked}]},
                            {"role": "assistant", "steps": [{"id": 0}, {"id": 1, "picture": drawn}]}]
        self.store.save(chat)
        chat["messages"][1] = {"role": "assistant", "steps": [{"id": 0, "picture": other}]}
        self.store.save(chat)
        self.assertEqual(sorted(p.name for p in self.store.pictures.iterdir()), sorted([asked, other]))
        self.store.delete(chat["id"])
        self.assertEqual(list(self.store.pictures.iterdir()), [])

    def test_names_cannot_leave_the_folder(self):
        for bad in ("../x", "", None, "a" * 15, "..\\..\\windows", "0" * 16 + "/.."):
            with self.assertRaises(KeyError):
                self.store.load(bad)
            with self.assertRaises(KeyError):
                self.store.picture(bad)

    def test_damaged_chat_does_not_hide_others(self):
        self.store.save(self.store.new("Sağlam"))
        (self.root / "sohbetler" / ("0" * 16 + ".json")).write_text("{", encoding="utf-8")
        self.assertEqual([c["title"] for c in self.store.list()], ["Sağlam"])

    def test_title(self):
        self.assertEqual(title_from("  merhaba\n dünya "), "merhaba dünya")
        self.assertEqual(title_from(""), "Yeni sohbet")
        self.assertLessEqual(len(title_from("kelime " * 30)), 49)
