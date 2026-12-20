"""Branded, server-generated PDF of the homeowner report (ReportLab, pure Python).

Takes the same dict that report.build_report() returns, so the PDF and the web page always
agree. Layout: a cover page (wordmark, address, date, report ID, verdicts, disclaimer), then
the report body, with "Page x of y", the report ID and a short disclaimer on every page.

ReportLab 5.x ships as a pure-Python wheel (plus Pillow, which has Windows wheels), so it
installs on Windows/Python 3.11 with no GTK or other native setup, unlike WeasyPrint.
Uses the built-in Helvetica family; text is mapped to Windows-1252, which those fonts cover.
"""

from __future__ import annotations

import hashlib
import io
import json
from typing import Any, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)

BRAND = "Lotwise"  # placeholder wordmark and footer name (Krishn, Dec 20 2026)
INK = colors.HexColor("#1d2b2a")
MUTED = colors.HexColor("#5b6b69")
LINE = colors.HexColor("#d9e1df")
BRAND_GREEN = colors.HexColor("#1f6f5c")
BRAND_DARK = colors.HexColor("#154c40")
BRAND_LIGHT = colors.HexColor("#8cc7a8")
SOFT = colors.HexColor("#f4f7f6")
TONES = {
    "pass": (colors.HexColor("#1f7a4d"), colors.HexColor("#e6f4ec")),
    "fail": (colors.HexColor("#b3261e"), colors.HexColor("#fbe9e7")),
    "review": (colors.HexColor("#8a5a00"), colors.HexColor("#fff4dc")),
    "input": (colors.HexColor("#2a5db0"), colors.HexColor("#e8effb")),
    "muted": (MUTED, colors.HexColor("#eef1f0")),
}
STATUS_TONE = {
    "pass": "pass", "estimated": "pass", "likely_eligible": "pass", "fail": "fail",
    "needs_review": "review", "check_with_city": "review", "needs_input": "input", "skipped": "muted",
}
FOOTER_NOTE = "Information only: not legal, planning, engineering or financial advice. Professional review required."
PAGE_W, PAGE_H = LETTER
MARGIN = 18 * mm

_SS = {
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=10.5, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8.5, leading=11, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=INK),
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=INK,
                         spaceBefore=4, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=BRAND_DARK,
                         spaceBefore=12, spaceAfter=6),
    "h3": ParagraphStyle("h3", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK,
                         spaceBefore=8, spaceAfter=4),
    "bullet": ParagraphStyle("bullet", fontName="Helvetica", fontSize=9, leading=12, textColor=INK,
                             leftIndent=12, bulletIndent=2, spaceAfter=2),
    "src": ParagraphStyle("src", fontName="Helvetica", fontSize=8, leading=10.5, textColor=MUTED,
                          leftIndent=20, bulletIndent=0, spaceAfter=2),
    "quote": ParagraphStyle("quote", fontName="Helvetica-Oblique", fontSize=8.5, leading=11.5,
                            textColor=INK, alignment=TA_LEFT),
}


def report_id(r: dict) -> str:
    """Stable ID: same address, answers, results and date give the same ID."""
    core = {k: r.get(k) for k in ("address", "generated", "parcel", "suites", "financing")}
    digest = hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()
    return f"LW-{r['generated'].replace('-', '')}-{digest[:8].upper()}"


def _clean(text: Any) -> str:
    """Escape for ReportLab markup and keep to characters the built-in fonts can draw."""
    s = "" if text is None else str(text)
    s = s.replace("\u2264", "<=").replace("\u2265", ">=").replace("\u00a0", " ")
    s = s.encode("cp1252", errors="replace").decode("cp1252")
    return escape(s)


def _p(text: Any, style: str = "body") -> Paragraph:
    return Paragraph(_clean(text), _SS[style])


def _pm(markup: str, style: str = "body") -> Paragraph:
    """Paragraph from markup the caller already escaped."""
    return Paragraph(markup, _SS[style])


def _refs(ns: Optional[list[int]]) -> str:
    return "".join(f' <font size="6.5" color="#5b6b69">[{n}]</font>' for n in (ns or []))


def _badge(status: str) -> str:
    fg, _ = TONES[STATUS_TONE.get(status, "muted")]
    return f'<font color="{fg.hexval().replace("0x", "#")}"><b>{_clean(status.replace("_", " ").upper())}</b></font>'


def _cad(v: Any) -> str:
    try:
        return f"${float(v):,.0f}"
    except (TypeError, ValueError):
        return "n/a"


def _num(v: Any) -> str:
    if v is None:
        return "not given"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v).replace("_", " ")


def _bullets(items: list[Any], refs: Optional[list] = None) -> list[Paragraph]:
    return [Paragraph(_clean(i) + (_refs(refs[n]) if refs else ""), _SS["bullet"], bulletText="\u2022")
            for n, i in enumerate(items)]


def _table(rows: list[list[Any]], widths: list[float], header: bool = True) -> Table:
    cells = [[c if not isinstance(c, str) else _p(c, "cellb" if header and i == 0 else "cell")
              for c in row] for i, row in enumerate(rows)]
    t = Table(cells, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3f1")))
    t.setStyle(TableStyle(style))
    return t


def _kv(rows: list[tuple[str, str]], width: float) -> Table:
    return _table([[_p(k, "cellb"), _pm(v, "cell")] for k, v in rows], [width * 0.32, width * 0.68],
                  header=False)


def _boxed(flowables: list, tone: str = "muted", width: Optional[float] = None) -> Table:
    fg, bg = TONES[tone]
    t = Table([[flowables]], colWidths=[width or PAGE_W - 2 * MARGIN], hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, fg),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


# ----------------------------------------------------------------------------- page furniture


def _wordmark(c: rl_canvas.Canvas, x: float, y: float, size: float, color=BRAND_DARK) -> None:
    """Placeholder logo: a two-tone square and the word "Lotwise"."""
    c.saveState()
    c.setFillColor(BRAND_GREEN)
    c.rect(x, y, size, size, stroke=0, fill=1)
    p = c.beginPath()
    p.moveTo(x + size, y)
    p.lineTo(x + size, y + size * 0.55)
    p.lineTo(x + size * 0.45, y)
    p.close()
    c.setFillColor(BRAND_LIGHT)
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(color)
    c.setFont("Helvetica-Bold", size * 1.05)
    c.drawString(x + size * 1.4, y + size * 0.12, BRAND)
    c.restoreState()


class _NumberedCanvas(rl_canvas.Canvas):
    """Defers page furniture until the end so each page can say "Page x of y"."""

    def __init__(self, *args, meta: dict, **kwargs):
        super().__init__(*args, **kwargs)
        self._meta = meta
        self._pages: list[dict] = []

    def showPage(self):  # noqa: N802 - ReportLab API
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self._furniture(total)
            super().showPage()
        super().save()

    def _furniture(self, total: int) -> None:
        m, page = self._meta, self._pageNumber
        self.saveState()
        if page > 1:
            _wordmark(self, MARGIN, PAGE_H - 13 * mm, 9)
            self.setFont("Helvetica", 8)
            self.setFillColor(MUTED)
            self.drawRightString(PAGE_W - MARGIN, PAGE_H - 12.2 * mm, _ascii(m["address"])[:90])
            self.setStrokeColor(LINE)
            self.line(MARGIN, PAGE_H - 15 * mm, PAGE_W - MARGIN, PAGE_H - 15 * mm)
        if m["test_mode"]:
            self.setFont("Helvetica-Bold", 7.5)
            self.setFillColor(colors.white if page == 1 else TONES["fail"][0])
            self.drawCentredString(PAGE_W / 2, PAGE_H - 7 * mm, "TEST MODE - SAMPLE DATA, NOT FOR CLIENT USE")
        self.setStrokeColor(LINE)
        self.line(MARGIN, 15 * mm, PAGE_W - MARGIN, 15 * mm)
        self.setFont("Helvetica", 7)
        self.setFillColor(MUTED)
        self.drawString(MARGIN, 11 * mm, FOOTER_NOTE)
        self.drawString(MARGIN, 7.5 * mm, f"{BRAND} - Report {m['report_id']} - Generated {m['generated']}")
        self.drawRightString(PAGE_W - MARGIN, 7.5 * mm, f"Page {page} of {total}")
        self.restoreState()


def _ascii(s: str) -> str:
    return s.encode("cp1252", errors="replace").decode("cp1252")


def _cover_background(c: rl_canvas.Canvas, doc: Any) -> None:
    m = doc.lotwise_meta
    c.saveState()
    c.setFillColor(BRAND_DARK)
    c.rect(0, PAGE_H - 70 * mm, PAGE_W, 70 * mm, stroke=0, fill=1)
    _wordmark(c, MARGIN, PAGE_H - 30 * mm, 16, color=colors.white)
    c.setFillColor(colors.white)
    c.setFont("Helvetica", 11)
    c.drawString(MARGIN, PAGE_H - 44 * mm, "Secondary suite feasibility report")
    c.setFont("Helvetica-Bold", 20)
    c.drawString(MARGIN, PAGE_H - 56 * mm, _ascii(m["address"])[:60])
    c.setFont("Helvetica", 9.5)
    c.setFillColor(colors.HexColor("#cfe6dc"))
    c.drawString(MARGIN, PAGE_H - 64 * mm,
                 f"Report {m['report_id']}   |   {m['generated']}   |   City of Hamilton, Ontario")
    c.restoreState()


# ----------------------------------------------------------------------------- body


def _cover_story(r: dict, width: float) -> list:
    story: list = [Spacer(1, 62 * mm)]
    rows = [
        ("Zone", _clean(r["parcel"]["zone"] or "unknown")),
        ("Zoning by-law", _clean(r["parcel"]["bylaw"] or "unknown")
         + _clean(f" ({r['bylaw_consolidation']} consolidation)")),
        ("Parcel data", _clean(r["parcel"]["source"])),
    ]
    story += [_kv(rows, width), Spacer(1, 8 * mm), _p("At a glance", "h2")]
    for s in r["suites"]:
        tone = s["headline"]["tone"]
        fg, _ = TONES[tone]
        lines = [_pm(f'<b>{_clean(s["name"])}</b>', "body"),
                 _pm(f'<font color="{fg.hexval().replace("0x", "#")}"><b>{_clean(s["headline"]["text"])}</b></font>')]
        e = s["economics"]
        if e["status"] == "estimated":
            lines.append(_p(
                f"Build cost {_cad(e['build_cost']['low'])} to {_cad(e['build_cost']['high'])}; rent "
                f"{_cad(e['rent']['monthly_low'])} to {_cad(e['rent']['monthly_high'])} a month; simple "
                f"payback {e['simple_payback']['optimistic']['years']} to "
                f"{e['simple_payback']['conservative']['years']} years.", "cell"))
        if s["missing_facts"]:
            lines.append(_p("To finish this check, add: " + ", ".join(s["missing_facts"]) + ".", "cell"))
        story += [_boxed(lines, tone, width), Spacer(1, 4 * mm)]
    story += [
        Spacer(1, 6 * mm),
        _boxed([_pm("<b>Information only.</b> " + _clean(r["disclaimer"])),
                _p("A professional review is required before you rely on any part of this report.", "cell")],
               "review", width),
    ]
    if r["parcel"].get("attribution"):
        story += [Spacer(1, 3 * mm), _p(r["parcel"]["attribution"], "small")]
    return story


def _suite_story(s: dict, width: float) -> list:
    z = s["zoning"]
    out: list = [_p(s["name"], "h2"), _pm(f"Zoning &nbsp;{_badge(z['status'])}", "h3")]
    out += _bullets(z.get("reasons", []))
    env = z.get("envelope")
    if env:
        out += [Spacer(1, 3), _kv([
            ("Largest footprint allowed", _clean(f"{env['max_footprint_m2']} m2 (limited by {env['limited_by']})")),
            ("Largest floor area allowed", _clean(f"{_num(env['max_gfa_m2'])} m2")),
            ("Maximum height", _clean(f"{_num(env['max_height_m'])} m")),
            ("Location", _clean(env["location"])),
        ], width)]
    if z.get("clause"):
        amend = f" (as amended by {z['amending_bylaws']})" if z.get("amending_bylaws") else ""
        unv = "" if z.get("rule_verified") else " Rule values not yet checked by a person."
        out.append(_pm(_clean(f"By-law {z['bylaw']}, s. {z['clause']}{amend}.{unv}") + _refs(z.get("cite")), "small"))
    if s["quotes"]:
        out.append(_p("What the by-law says", "h3"))
        for q in s["quotes"]:
            amended = q.get("amended_by")
            if isinstance(amended, list):
                amended = ", ".join(amended)
            src = f"By-law 05-200, s. {q['clause']} ({q['title']})" + (f", amended by {amended}" if amended else "")
            out += [_boxed([_p(q["text"], "quote"), _p(src, "small")], "muted", width), Spacer(1, 3)]

    site = s.get("site")
    if site and site.get("checks"):
        out.append(_pm(f"Site checks &nbsp;{_badge(site['status'])}", "h3"))
        rows: list[list[Any]] = [["Check", "Result", "Detail"]]
        for c in site["checks"]:
            rows.append([_p(c["check"].capitalize(), "cell"), _pm(_badge(c["status"]), "cell"),
                         _pm(_clean(c["detail"]) + _refs(c.get("cite")), "cell")])
        out.append(_table(rows, [width * 0.26, width * 0.16, width * 0.58]))
        out.append(_p("For your designer or contractor to confirm", "h3"))
        out += _bullets(site["flags_for_professional"])

    e = s["economics"]
    out.append(_pm(f"Money &nbsp;{_badge(e['status'])}", "h3"))
    if e["status"] == "estimated":
        bc, rent = e["build_cost"], e["rent"]
        small = ", small sample" if bc.get("small_sample") else ""
        out.append(_kv([
            ("Build cost range", _clean(f"{_cad(bc['low'])} to {_cad(bc['high'])}, median {_cad(bc['mid'])} "
                                        f"({bc['basis']}; {bc['sample_size']} permits{small})") + _refs(bc.get("cite"))),
            ("Monthly rent range", _clean(f"{_cad(rent['monthly_low'])} to {_cad(rent['monthly_high'])} "
                                          f"({rent['bedrooms']} bedroom, {rent['geography']}; vacancy "
                                          f"{rent['vacancy_pct']}%)") + _refs(rent.get("cite"))),
        ], width))
        rows = [["Scenario", "Cost", "Rent / month", "Simple payback", "With Hamilton ADU grant, if approved"]]
        for name in ("optimistic", "central", "conservative"):
            p = e["simple_payback"][name]
            rows.append([name.capitalize(), _cad(p["cost"]), _cad(p["monthly_rent"]), f"{p['years']} years",
                         f"{p['years_with_hamilton_grant']} years (grant up to {_cad(p['hamilton_grant_if_approved'])})"])
        out.append(KeepTogether([Spacer(1, 4), _table(rows, [width * w for w in (0.16, 0.14, 0.14, 0.16, 0.40)])]))
        out.append(_p("Payback = " + e["payback_method"], "small"))
        out.append(_p("Costs exclude: " + "; ".join(bc["excludes"]) + ".", "small"))
        for n in e.get("notes", []) + rent.get("notes", []):
            out.append(_p(n, "small"))
    else:
        out.append(_p(e.get("reason", ""), "body"))

    if s.get("permits"):
        out.append(_p("Permit checklist", "h3"))
        for stage in s["permits"]["stages"]:
            rows = [[_p("", "cell"), _p(stage["stage"], "cellb")]]
            for item in stage["items"]:
                opt = " <i>(if it applies)</i>" if item["required"] == "if_applicable" else ""
                rows.append([_pm("[&nbsp;&nbsp;]", "cell"),
                             _pm(f"<b>{_clean(item['item'])}</b>{opt}. {_clean(item['detail'])}" + _refs(item.get("cite")), "cell")])
            out.append(_table(rows, [width * 0.06, width * 0.94]))
        out.append(_p(s["permits"]["caveat"], "small"))
    return out


def _tail_story(r: dict, width: float) -> list:
    fin = r["financing"]
    out: list = [_p("Financing programs", "h2")]
    for p in fin["programs"]:
        block = [_pm(f"{_clean(p['name'])} &nbsp;{_badge(p.get('status', ''))}", "h3"),
                 _pm(_clean(p["summary"]) + _refs(p.get("cite")))]
        block += _bullets(p.get("checks", []))
        out.append(KeepTogether(block))
    if fin.get("not_offered"):
        out.append(_p("Not available", "h3"))
        out += [Paragraph(f"<b>{_clean(p['name'])}</b>: {_clean(p['why_not'])}{_refs(p.get('cite'))}",
                          _SS["bullet"], bulletText="\u2022") for p in fin["not_offered"]]
    out.append(_p(fin["caveat"], "small"))

    out += [_p("What this report does not check", "h2")] + _bullets(r["not_checked"])
    out += [_p(c, "small") for c in r["caveats"]]

    out.append(_p("Sources", "h2"))
    for s in r["sources"]:
        url = _clean(s["url"])
        out.append(Paragraph(f'{_clean(s["label"])}. <link href="{url}" color="#154c40">{url}</link>',
                             _SS["src"], bulletText=f"[{s['n']}]"))
    out.append(Spacer(1, 3))
    out.append(_p(f"Zoning rules from By-law 05-200, {r['bylaw_consolidation']} consolidation. "
                  "Data retrieved 2026-12-20 unless stated.", "small"))

    final = [_p("Important", "h2"), _p(r["disclaimer"]),
             _p("A professional review is required before you rely on any part of this report. "
                f"{BRAND} does not design, approve or certify buildings, and the City of Hamilton makes "
                "every zoning and permit decision.")]
    if r["parcel"].get("attribution"):
        final.append(_p(r["parcel"]["attribution"], "small"))
    out.append(KeepTogether(final))
    return out


def _facts_story(r: dict, width: float) -> list:
    rows: list[list[Any]] = [["Fact", "Value", "From"]]
    for f in r["parcel"]["facts"]:
        rows.append([f["label"], _num(f["value"]), f["from"]])
    est = r["parcel"].get("building_footprint_estimate_m2")
    if est:
        rows.append(["House footprint seen from the air (estimate)", f"{est} m2", "City Buildings layer"])
    return [_p("Property facts used", "h2"), _table(rows, [width * 0.55, width * 0.2, width * 0.25])]


def render_pdf(r: dict, test_mode: bool = True) -> bytes:
    """Render a build_report() result (status "ok") as PDF bytes."""
    if r.get("status") != "ok":
        raise ValueError("render_pdf needs a successful report")
    rid = report_id(r)
    buf = io.BytesIO()
    doc = BaseDocTemplate(
        buf, pagesize=LETTER, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=20 * mm,
        bottomMargin=20 * mm, title=f"{BRAND} feasibility report - {_ascii(r['address'])}",
        author=BRAND, subject=f"Report {rid}", creator=BRAND,
    )
    doc.lotwise_meta = {"address": r["address"], "report_id": rid, "generated": r["generated"],
                        "test_mode": test_mode}
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body")
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=_cover_background),
        PageTemplate(id="body", frames=[frame]),
    ])
    width = doc.width
    story: list = _cover_story(r, width) + [NextPageTemplate("body"), PageBreak()]
    story += _facts_story(r, width)
    for s in r["suites"]:
        story += [PageBreak()] + _suite_story(s, width)
    story += [PageBreak()] + _tail_story(r, width)
    doc.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, meta=doc.lotwise_meta, **k))
    return buf.getvalue()
