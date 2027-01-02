"""A very small PDF writer: A4 pages with text, lines and filled boxes, in the built-in Helvetica fonts.
Enough for payslips and tax summaries, with nothing to install. Text is Latin-1, so amounts use "Rs."."""
import zlib

W, H = 595.28, 841.89          # A4 in points


def _esc(text: str) -> str:
    t = str(text).replace("₹", "Rs. ").encode("latin-1", "replace").decode("latin-1")
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


# Helvetica widths for the printable ASCII range, used to right-align figures
_HW = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556,
       278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667,
       611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
       556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]


def width(text: str, size: float, bold=False) -> float:
    t = str(text).replace("₹", "Rs. ")
    w = sum(_HW[ord(c) - 32] if 32 <= ord(c) < 127 else 556 for c in t)
    return w * size / 1000 * (1.06 if bold else 1)


class Doc:
    def __init__(self):
        self.pages = []
        self.cur = None

    def page(self):
        self.cur = []
        self.pages.append(self.cur)
        return self

    def text(self, x, y, s, size=10, bold=False, color=(0.12, 0.1, 0.09), right=False):
        if right:
            x -= width(s, size, bold)
        r, g, b = color
        self.cur.append(f"BT {r:.3f} {g:.3f} {b:.3f} rg /{'F2' if bold else 'F1'} {size} Tf {x:.2f} {H - y:.2f} Td ({_esc(s)}) Tj ET")
        return self

    def box(self, x, y, w, h, fill=(0.98, 0.95, 0.91)):
        r, g, b = fill
        self.cur.append(f"{r:.3f} {g:.3f} {b:.3f} rg {x:.2f} {H - y - h:.2f} {w:.2f} {h:.2f} re f")
        return self

    def line(self, x1, y1, x2, y2, grey=0.85, w=0.6):
        self.cur.append(f"{grey:.2f} G {w} w {x1:.2f} {H - y1:.2f} m {x2:.2f} {H - y2:.2f} l S")
        return self

    def bytes(self) -> bytes:
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        kids = []
        for ops in self.pages:
            stream = zlib.compress("\n".join(ops).encode("latin-1", "replace"))
            objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
            content = len(objs)
            objs.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                         "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (W, H, content)).encode())
            kids.append(len(objs))
        objs[1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{k} 0 R" for k in kids), len(kids))).encode()
        out, offs = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        for o in offs:
            out += b"%010d 00000 n \n" % o
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
        return bytes(out)


def _money(n) -> str:
    n = int(round(n))
    s, sign = str(abs(n)), "-" if n < 0 else ""
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return f"{sign}Rs. {s}"


ORANGE, INK, MUTED = (0.91, 0.33, 0.24), (0.12, 0.1, 0.09), (0.45, 0.41, 0.38)
COMPANY = "Northwind Labs Pvt. Ltd."
ADDRESS = "4th Floor, Prestige Tech Park, Bengaluru 560103"


def payslip_page(doc: Doc, s: dict) -> None:
    doc.page()
    doc.box(0, 0, W, 96, (0.99, 0.93, 0.88)).box(40, 36, 30, 30, ORANGE).text(49, 57, "N", 16, True, (1, 1, 1))
    doc.text(80, 50, COMPANY, 15, True).text(80, 66, ADDRESS, 9, color=MUTED)
    doc.text(W - 40, 50, f"Payslip for {s['month_name']} {s['year']}", 12, True, right=True)
    doc.text(W - 40, 66, "Final" if s.get("final") else "Estimate", 9, color=MUTED, right=True)
    e = s["employee"]
    y = 130
    for label, value in (("Name", e["name"]), ("Employee code", e["emp_code"]), ("Designation", e.get("designation") or ""),
                         ("Department", e.get("department") or ""), ("Paid days", f"{s['paid_days']:g} of {s['working_days']}"),
                         ("Structure", s.get("structure") or "")):
        doc.text(40, y, label, 9, color=MUTED).text(150, y, value, 10)
        y += 16
    y += 14
    doc.box(40, y, W - 80, 52, (1, 0.95, 0.93)).text(56, y + 22, "Take home", 10, color=MUTED)
    doc.text(56, y + 40, _money(s["net"]), 18, True).text(W - 56, y + 32, f"Gross {_money(s['gross'])}", 10, color=MUTED, right=True)
    y += 80
    colw = (W - 100) / 2
    for i, (title, rows, total_label, total) in enumerate((("Earnings", s["earnings"], "Gross", s["gross"]),
                                                          ("Deductions", s["deductions"], "Total", s["total_deductions"]))):
        x = 40 + i * (colw + 20)
        yy = y
        doc.text(x, yy, title.upper(), 8, True, MUTED).text(x + colw, yy, "AMOUNT", 8, True, MUTED, right=True)
        yy += 8
        doc.line(x, yy, x + colw, yy)
        for name, amt in rows:
            yy += 16
            label = name if width(name, 9.5) < colw - 70 else name[:int(len(name) * (colw - 80) / width(name, 9.5))] + "..."
            doc.text(x, yy, label, 9.5).text(x + colw, yy, _money(amt), 9.5, right=True)
        yy += 10
        doc.line(x, yy, x + colw, yy)
        doc.text(x, yy + 15, total_label, 10, True).text(x + colw, yy + 15, _money(total), 10, True, right=True)
    rows_max = max(len(s["earnings"]), len(s["deductions"]))
    y += 40 + rows_max * 16 + 20
    if s.get("reimbursed"):
        doc.text(40, y, f"Expense claims paid back with this salary (not taxed): {_money(s['reimbursed'])}", 9.5)
        y += 18
    doc.line(40, y, W - 40, y)
    doc.text(40, y + 16, f"Annual CTC {_money(s['annual_ctc'])}. Income tax is a new regime estimate, not tax advice.", 8.5, color=MUTED)
    doc.text(40, y + 30, "This is a computer made payslip and needs no signature.", 8.5, color=MUTED)


def payslip_pdf(slips: list[dict]) -> bytes:
    d = Doc()
    for s in slips:
        payslip_page(d, s)
    return d.bytes()


def tax_summary_pdf(t: dict) -> bytes:
    d = Doc().page()
    d.box(0, 0, W, 96, (0.99, 0.93, 0.88)).box(40, 36, 30, 30, ORANGE).text(49, 57, "N", 16, True, (1, 1, 1))
    d.text(80, 50, COMPANY, 15, True).text(80, 66, ADDRESS, 9, color=MUTED)
    d.text(W - 40, 50, f"Yearly tax summary {t['label']}", 12, True, right=True)
    d.text(W - 40, 66, "Like Form 16, for your records", 9, color=MUTED, right=True)
    e = t["employee"]
    d.text(40, 126, f"{e['name']} · {e['emp_code']}", 11, True).text(40, 142, e.get("designation") or "", 9.5, color=MUTED)
    y = 172
    cols = [("Month", 40, False), ("Gross", 220, True), ("PF", 300, True), ("Prof. tax", 380, True), ("Income tax", 470, True), ("Net", W - 40, True)]
    for name, x, r in cols:
        d.text(x, y, name.upper(), 8, True, MUTED, right=r)
    y += 8
    d.line(40, y, W - 40, y)
    for m in t["months"]:
        y += 16
        d.text(40, y, m["label"] + ("" if m["final"] else " (estimate)"), 9.5)
        for key, x in (("gross", 220), ("pf", 300), ("pt", 380), ("tds", 470), ("net", W - 40)):
            d.text(x, y, _money(m[key]), 9.5, right=True)
    y += 10
    d.line(40, y, W - 40, y)
    y += 16
    d.text(40, y, "Total", 10, True)
    for key, x in (("gross", 220), ("pf", 300), ("pt", 380), ("tds", 470), ("net", W - 40)):
        d.text(x, y, _money(t["totals"][key]), 10, True, right=True)
    y += 36
    for label, value in (("Salary for the year so far", t["totals"]["gross"]), ("Standard deduction", -t["standard_deduction"]),
                         ("Professional tax", -t["totals"]["pt"]), ("Taxable income", t["taxable"]),
                         ("Tax on that income (new regime, with cess)", t["tax"]), ("Income tax held back so far", t["totals"]["tds"])):
        d.text(40, y, label, 10).text(W - 40, y, _money(value), 10, True, right=True)
        y += 18
    y += 10
    d.line(40, y, W - 40, y)
    d.text(40, y + 16, "This summary is worked out from your payslips. The official Form 16 comes from the employer through TRACES.", 8.5, color=MUTED)
    return d.bytes()
