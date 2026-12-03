#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 3 - deterministically render talk_plan.json into an editable PPTX.

Two modes, both stdlib-only (zipfile + XML strings, no python-pptx needed):

* template mode: clone the organizer-provided .pptx/.potx (or starting
  deck) - masters, layouts, theme, fonts, slide size are preserved; old
  slides are replaced by the planned pages. A backup copy of the original
  deck is kept and change_records.json documents the replacement.
* scratch mode: no template in the case - a clean minimal 16:9 package is
  generated with an embedded master/layout/theme.

Every page gets: title box, single-claim banner, body bullets, figure
placeholder or embedded material image, evidence footer (auto-generated
from the plan's locators - never hand-written), page number and timing.
Speaker notes go into real notesSlide parts.

Deterministic: fixed core.xml timestamp, sequential ids, plan is the only
content source - re-running on the same plan yields the same deck.

Usage:
  python build_deck.py --plan /app/work/talk_plan.json \
      --parsed /app/work/parsed --outdir /app/work/deck
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, norm_ws, read_json, write_json

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
CT_SLIDE = ("application/vnd.openxmlformats-officedocument."
            "presentationml.slide+xml")
CT_NOTES = ("application/vnd.openxmlformats-officedocument."
            "presentationml.notesSlide+xml")
CT_NOTES_MASTER = ("application/vnd.openxmlformats-officedocument."
                   "presentationml.notesMaster+xml")
FIXED_TS = "2026-01-01T00:00:00Z"  # reproducibility, not a real edit time

FONT_CANDIDATES = ["Noto Sans CJK SC", "Noto Sans", "DejaVu Sans",
                   "Liberation Sans", "Arial", "Calibri"]
CJK_CANDIDATES = ["Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Zen Hei",
                  "Microsoft YaHei", "SimSun"]


def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def clean_text(t):
    """Strip XML-illegal control characters."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(t))


# ---------------------------------------------------------------- fonts
def fc_list_fonts():
    try:
        r = subprocess.run(["fc-list", ":", "family"], capture_output=True,
                           timeout=30)
        if r.returncode == 0:
            txt = r.stdout.decode("utf-8", errors="replace")
            return set(norm_ws(x).lower() for line in txt.splitlines()
                       for x in line.split(","))
    except Exception as exc:
        eprint("[build] fc-list unavailable: %s" % exc)
    return None


def pick_fonts(template_fonts):
    """Return (latin, ea, notes) - template theme first, else fc-list."""
    if template_fonts:
        mj = template_fonts.get("majorFont") or {}
        mn = template_fonts.get("minorFont") or {}
        latin = mn.get("latin") or mj.get("latin") or "Calibri"
        ea = mn.get("ea") or mj.get("ea") or latin
        return latin, ea, "template theme fonts"
    avail = fc_list_fonts()
    latin, ea = "Calibri", ""
    note = "fc-list unavailable; defaulted to Calibri"
    if avail:
        latin = next((f for f in FONT_CANDIDATES if f.lower() in avail),
                     "sans-serif")
        ea = next((f for f in CJK_CANDIDATES if f.lower() in avail), latin)
        note = "fc-list probe: latin=%s ea=%s" % (latin, ea)
    return latin, ea, note


# ------------------------------------------------------------ xml pieces
def run_xml(text, sz, fill, latin, ea, lang, bold=False, italic=False):
    b = ' b="1"' if bold else ""
    i = ' i="1"' if italic else ""
    return ('<a:r><a:rPr lang="%s" sz="%d"%s%s dirty="0">'
            "<a:solidFill>%s</a:solidFill>"
            '<a:latin typeface="%s"/><a:ea typeface="%s"/></a:rPr>'
            "<a:t>%s</a:t></a:r>"
            % (lang, sz, b, i, fill, esc(latin), esc(ea or latin),
               esc(clean_text(text))))


def para_xml(runs, bullet=False, align=None):
    ppr = ""
    if bullet:
        ppr = ('<a:pPr marL="285750" indent="-285750">'
               '<a:buFont typeface="Arial"/><a:buChar char="\u2022"/></a:pPr>')
    else:
        algn = ' algn="%s"' % align if align else ""
        ppr = "<a:pPr%s><a:buNone/></a:pPr>" % algn
    return "<a:p>%s%s</a:p>" % (ppr, "".join(runs))


def textbox_xml(sid, name, x, y, cx, cy, paras, fill_xml="<a:noFill/>",
                line_xml=""):
    return ("<p:sp><p:nvSpPr>"
            '<p:cNvPr id="%d" name="%s"/>'
            '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr/>'
            "</p:nvSpPr><p:spPr>"
            '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>%s%s</p:spPr>'
            "<p:txBody><a:bodyPr wrap=\"square\" anchor=\"t\">"
            "<a:normAutofit/></a:bodyPr><a:lstStyle/>%s</p:txBody></p:sp>"
            % (sid, esc(name), x, y, cx, cy, fill_xml, line_xml,
               "".join(paras)))


def pic_xml(sid, name, rid, x, y, cx, cy):
    return ("<p:pic><p:nvPicPr>"
            '<p:cNvPr id="%d" name="%s"/>'
            '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr>'
            "<p:nvPr/></p:nvPicPr>"
            '<p:blipFill><a:blip r:embed="%s"/>'
            "<a:stretch><a:fillRect/></a:stretch></p:blipFill>"
            "<p:spPr>"
            '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (sid, esc(name), rid, x, y, cx, cy))


def slide_xml(shapes):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            "<p:cSld><p:spTree>"
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            "</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/>"
            '<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
            '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>%s'
            "</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
            % (A, R, P, "".join(shapes)))


def notes_xml(paras):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            "<p:cSld><p:spTree>"
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
            "</p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/>"
            '<a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
            '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            "<p:sp><p:nvSpPr>"
            '<p:cNvPr id="2" name="Notes Placeholder 1"/>'
            '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
            "<p:spPr><a:xfrm><a:off x=\"685800\" y=\"4343400\"/>"
            '<a:ext cx="5486400" cy="4114800"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            "<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>"
            "</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>"
            % (A, R, P, "".join(paras)))


THEME_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<a:theme xmlns:a="%s" name="talk-structure-deck">'
             "<a:themeElements><a:clrScheme name=\"Office\">"
             '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
             '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
             '<a:dk2><a:srgbClr val="1F3864"/></a:dk2>'
             '<a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
             '<a:accent1><a:srgbClr val="2E74B5"/></a:accent1>'
             '<a:accent2><a:srgbClr val="C00000"/></a:accent2>'
             '<a:accent3><a:srgbClr val="548235"/></a:accent3>'
             '<a:accent4><a:srgbClr val="BF8F00"/></a:accent4>'
             '<a:accent5><a:srgbClr val="7030A0"/></a:accent5>'
             '<a:accent6><a:srgbClr val="2E8B8B"/></a:accent6>'
             '<a:hlink><a:srgbClr val="0563C1"/></a:hlink>'
             '<a:folHlink><a:srgbClr val="954F72"/></a:folHlink>'
             "</a:clrScheme>"
             '<a:fontScheme name="talk"><a:majorFont>'
             '<a:latin typeface="{MAJ}"/><a:ea typeface="{EA}"/>'
             '<a:font script="Jpan" typeface=""/><a:font script="Hang" typeface=""/>'
             "</a:majorFont><a:minorFont>"
             '<a:latin typeface="{MIN}"/><a:ea typeface="{EA}"/>'
             '<a:font script="Jpan" typeface=""/><a:font script="Hang" typeface=""/>'
             "</a:minorFont></a:fontScheme>"
             '<a:fmtScheme name="talk"><a:fillStyleLst>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             "</a:fillStyleLst><a:lnStyleLst>"
             '<a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
             '<a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
             '<a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
             "</a:lnStyleLst><a:effectStyleLst>"
             "<a:effectStyle><a:effectLst/></a:effectStyle>"
             "<a:effectStyle><a:effectLst/></a:effectStyle>"
             "<a:effectStyle><a:effectLst/></a:effectStyle>"
             "</a:effectStyleLst><a:bgFillStyleLst>"
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
             "</a:bgFillStyleLst></a:fmtScheme>"
             "</a:themeElements></a:theme>" % A)

MASTER_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
              "<p:cSld><p:bg><p:bgPr>"
              '<a:solidFill><a:schemeClr val="bg1"/></a:solidFill>'
              "<a:effectLst/></p:bgPr></p:bg>"
              "<p:spTree>"
              '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
              "<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>"
              '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
              '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>'
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
              'accent1="accent1" accent2="accent2" accent3="accent3" '
              'accent4="accent4" accent5="accent5" accent6="accent6" '
              'hlink="hlink" folHlink="folHlink"/>'
              '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
              "</p:sldLayoutIdLst><p:txStyles>"
              "<p:titleStyle><a:lvl1pPr><a:defRPr sz=\"3200\"/></a:lvl1pPr></p:titleStyle>"
              "<p:bodyStyle><a:lvl1pPr><a:defRPr sz=\"1800\"/></a:lvl1pPr></p:bodyStyle>"
              "<p:otherStyle><a:lvl1pPr><a:defRPr sz=\"1800\"/></a:lvl1pPr></p:otherStyle>"
              "</p:txStyles></p:sldMaster>" % (A, R, P))

LAYOUT_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" '
              'type="blank" preserve="1">'
              '<p:cSld name="Blank"><p:spTree>'
              '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
              "<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>"
              '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
              '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>'
              "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
              % (A, R, P))

NOTES_MASTER_XML = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    '<p:notesMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
                    "<p:cSld><p:bg><p:bgPr>"
                    '<a:solidFill><a:schemeClr val="bg1"/></a:solidFill>'
                    "<a:effectLst/></p:bgPr></p:bg>"
                    "<p:spTree>"
                    '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
                    "<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>"
                    '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
                    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm>'
                    "</p:grpSpPr></p:spTree></p:cSld>"
                    '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '
                    'accent1="accent1" accent2="accent2" accent3="accent3" '
                    'accent4="accent4" accent5="accent5" accent6="accent6" '
                    'hlink="hlink" folHlink="folHlink"/>'
                    "<p:notesStyle><a:lvl1pPr><a:defRPr sz=\"1200\"/>"
                    "</a:lvl1pPr></p:notesStyle></p:notesMaster>" % (A, R, P))

PRES_PROPS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<p:presentationPr xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"/>'
              % (A, R, P))
VIEW_PROPS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<p:viewPr xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
              "<p:normalViewPr><p:restoredLeft sz=\"15620\"/>"
              "<p:restoredTop sz=\"94660\"/></p:normalViewPr></p:viewPr>"
              % (A, R, P))
TABLE_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<a:tblStyleLst xmlns:a="%s" '
                'def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>' % A)


def core_xml(title):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
            'package/2006/metadata/core-properties" xmlns:dc="http://purl.org/'
            'dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            "<dc:title>%s</dc:title>"
            "<dc:creator>talk-structure-deck skill</dc:creator>"
            '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
            "</cp:coreProperties>" % (esc(title), FIXED_TS, FIXED_TS))


def app_xml(nslides):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Properties xmlns="http://schemas.openxmlformats.org/'
            'officeDocument/2006/extended-properties">'
            "<Application>talk-structure-deck</Application>"
            "<Slides>%d</Slides></Properties>" % nslides)


def presentation_xml(sldsz, nslides, with_notes_master=True):
    sld_ids = "".join('<p:sldId id="%d" r:id="rId%d"/>'
                      % (256 + i, 10 + i) for i in range(nslides))
    notes_master = ('<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/>'
                    "</p:notesMasterIdLst>" if with_notes_master else "")
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/>'
            "</p:sldMasterIdLst>%s"
            "<p:sldIdLst>%s</p:sldIdLst>"
            '<p:sldSz cx="%d" cy="%d"/>'
            '<p:notesSz cx="6858000" cy="9144000"/>'
            "</p:presentation>"
            % (A, R, P, notes_master, sld_ids, sldsz[0], sldsz[1]))


def presentation_rels_scratch(nslides):
    rels = ['<Relationship Id="rId1" Type="%s/slideMaster" '
            'Target="slideMasters/slideMaster1.xml"/>' % R,
            '<Relationship Id="rId2" Type="%s/notesMaster" '
            'Target="notesMasters/notesMaster1.xml"/>' % R]
    for i in range(nslides):
        rels.append('<Relationship Id="rId%d" Type="%s/slide" '
                    'Target="slides/slide%d.xml"/>' % (10 + i, R, i + 1))
    base = nslides + 10
    rels.append('<Relationship Id="rId%d" Type="%s/presProps" '
                'Target="presProps.xml"/>' % (base, R))
    rels.append('<Relationship Id="rId%d" Type="%s/viewProps" '
                'Target="viewProps.xml"/>' % (base + 1, R))
    rels.append('<Relationship Id="rId%d" Type="%s/tableStyles" '
                'Target="tableStyles.xml"/>' % (base + 2, R))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships">%s</Relationships>' % "".join(rels))


def root_rels():
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/officeDocument" '
            'Target="ppt/presentation.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/'
            'package/2006/relationships/metadata/core-properties" '
            'Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="%s/extended-properties" '
            'Target="docProps/app.xml"/>'
            "</Relationships>" % (R, R))


def simple_rels(pairs):
    body = "".join('<Relationship Id="%s" Type="%s/%s" Target="%s"/>'
                   % (rid, R, typ, tgt) for rid, typ, tgt in pairs)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships">%s</Relationships>' % body)


# ------------------------------------------------------- image utilities
def image_size(path):
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return w, h
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return w, h
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    b = f.read(1)
                    if not b:
                        return None
                    if b != b"\xff":
                        continue
                    marker = f.read(1)
                    if marker in (b"\xc0", b"\xc1", b"\xc2"):
                        f.read(3)
                        h, w = struct.unpack(">HH", f.read(4))
                        return w, h
                    seg = struct.unpack(">H", f.read(2))[0]
                    f.seek(seg - 2, 1)
    except Exception:
        return None
    return None


IMG_CT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".gif": "image/gif"}


# ------------------------------------------------- paper page snapshots
def render_pdf_page(pdf_path, page_no, out_png, dpi=150):
    """Rasterize one PDF page (pdftoppm -> PyMuPDF). Returns path or None."""
    from shutil import which
    exe = which("pdftoppm")
    if exe:
        try:
            prefix = out_png[:-4] if out_png.endswith(".png") else out_png
            r = subprocess.run([exe, "-f", str(page_no), "-l", str(page_no),
                                "-r", str(dpi), "-png", "-singlefile",
                                pdf_path, prefix],
                               capture_output=True, timeout=180)
            out = prefix + ".png"
            if r.returncode == 0 and os.path.isfile(out):
                return out
        except Exception as exc:
            eprint("[build] pdftoppm page render failed: %s" % exc)
    try:
        import fitz
        doc = fitz.open(pdf_path)
        if 1 <= page_no <= len(doc):
            mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
            doc[page_no - 1].get_pixmap(matrix=mat).save(out_png)
            doc.close()
            if os.path.isfile(out_png):
                return out_png
        doc.close()
    except Exception as exc:
        eprint("[build] pymupdf page render failed: %s" % exc)
    return None


def make_snapshotter(parsed_dir, outdir):
    """Return fn(figure_ref) -> (png_path, caption_info) or None.

    Maps a figure/table reference to the PDF page carrying its caption and
    rasterizes that page once (cached). Provenance is exact by construction:
    the snapshot is the real paper page containing the referenced item.
    """
    caps = read_json(os.path.join(parsed_dir, "captions.json"),
                     default={}) or {}
    sources = read_json(os.path.join(parsed_dir, "sources.json"),
                        default=[]) or []
    materials = read_json(os.path.join(parsed_dir, "materials.json"),
                          default=[]) or []
    # fulltext basename -> original pdf path
    ft2pdf = {}
    for s in sources:
        ft = s.get("fulltext")
        if not ft:
            continue
        base = os.path.basename(ft)
        for m in materials:
            if m.get("rel") == s.get("file") and m.get("ext") == ".pdf":
                ft2pdf[base] = m["path"]
                break
    label2loc = {}
    for ft, items in caps.items():
        for c in items:
            label2loc[norm_ws(c.get("label", "")).lower()] = (
                ft, int(c.get("page") or 1))
    snap_dir = os.path.join(outdir, "snapshots")
    cache = {}

    def norm_ref(fr):
        key = norm_ws(re.sub(r"^(图|表)\s*",
                             lambda m: {"图": "figure",
                                        "表": "table"}[m.group(1)] + " ",
                             fr)).lower()
        return re.sub(r"^fig\.", "figure", key)

    def snapshot(figure_ref):
        loc = label2loc.get(norm_ref(figure_ref))
        if not loc:
            return None
        ft, page_no = loc
        pdf = ft2pdf.get(ft)
        if not pdf or not os.path.isfile(pdf):
            return None
        png = _render(pdf, page_no)
        if png:
            return png, {"source_pdf": os.path.basename(pdf),
                         "page": page_no, "ref": figure_ref}
        return None

    def _render(pdf, page_no):
        key = (pdf, page_no)
        if key not in cache:
            os.makedirs(snap_dir, exist_ok=True)
            out = os.path.join(snap_dir, "snap_%s_p%d.png"
                               % (re.sub(r"\W+", "_", os.path.basename(pdf))
                                  [:24], page_no))
            cache[key] = render_pdf_page(pdf, page_no, out)
        png = cache[key]
        return png if png and os.path.isfile(png) else None

    def snapshot_page(page_no, source=None):
        """Render an explicit source PDF page (formula pages, full pages)."""
        pdfs = [m["path"] for m in materials
                if m.get("ext") == ".pdf" and m.get("role")
                == "source_material"]
        pdf = None
        if source:
            for p in pdfs:
                if os.path.basename(p) == source:
                    pdf = p
                    break
        if pdf is None and pdfs:
            pdf = pdfs[0]
        if not pdf or not isinstance(page_no, int) or page_no < 1:
            return None
        png = _render(pdf, page_no)
        if png:
            return png, {"source_pdf": os.path.basename(pdf),
                         "page": page_no, "ref": "p.%d" % page_no}
        return None

    snapshot.by_page = snapshot_page
    return snapshot


# ------------------------------------------------------------- page build
LABELS = {
    "zh": {"backup_prefix": "备答｜", "fig_head": "图表引用",
           "fig_hint": "源图见论文对应页；替换为导出图时保持占位框尺寸",
           "foot": "证据: ", "figs": "图: ",
           "empty_body": "（本页以口头讲解为主，要点见演讲备注）",
           "notes_head": "【页 %d · 计时 %d:%02d · 角色 %s】"},
    "en": {"backup_prefix": "Backup | ", "fig_head": "Referenced figures",
           "fig_hint": "Source figures are on the cited paper pages; when "
                       "replacing with exported images keep this frame size",
           "foot": "Evidence: ", "figs": "Figures: ",
           "empty_body": "(Talk track page - delivery points are in the "
                         "speaker notes)",
           "notes_head": "[Slide %d | time %d:%02d | role %s]"},
}


def frac(v, total):
    return int(round(v * total))


def build_page_shapes(page, idx, n_pages, sldsz, fonts, images_dir,
                      media, lang, snapshot_fn=None, warn_sink=None):
    latin, ea = fonts
    W, H = sldsz
    L = LABELS["zh" if lang == "zh-CN" else "en"]
    shapes = []
    sid = 2
    is_backup = page.get("role") == "backup"
    title = clean_text(page.get("title") or page.get("id") or "page %d" % idx)
    claim = clean_text(page.get("claim") or "")
    body = [clean_text(b) for b in (page.get("body") or [])]
    figrefs = [clean_text(f) for f in (page.get("figure_refs") or [])]
    evidence = page.get("evidence") or []
    time_sec = int(page.get("time_sec") or 0)

    # title
    shapes.append(textbox_xml(
        sid, "Title", frac(0.0375, W), frac(0.028, H), frac(0.925, W),
        frac(0.108, H),
        [para_xml([run_xml((L["backup_prefix"] if is_backup else "") + title,
                           2600,
                           '<a:schemeClr val="tx1"/>', latin, ea, lang,
                           bold=True)])]))
    sid += 1
    # claim banner (accent color, single sentence)
    if claim:
        shapes.append(textbox_xml(
            sid, "Claim", frac(0.0375, W), frac(0.148, H), frac(0.925, W),
            frac(0.088, H),
            [para_xml([run_xml(claim, 1500, '<a:schemeClr val="accent1"/>',
                               latin, ea, lang, bold=True)])]))
        sid += 1
    # body + optional image column
    has_img = bool(page.get("image") and page["image"].get("path")
                   and os.path.isfile(page["image"]["path"]))
    snap = None
    if not has_img and snapshot_fn is not None:
        sp = page.get("snapshot_page")
        if isinstance(sp, int) and sp >= 1:
            snap = snapshot_fn.by_page(sp, page.get("snapshot_source"))
        if snap is None and figrefs:
            snap = snapshot_fn(figrefs[0])
    body_w = 0.60 if (has_img or snap or figrefs) else 0.925
    body_chars = sum(len(b) for b in body)
    bsz = 1400 if body_chars <= 420 else (1200 if body_chars <= 560 else 1100)
    paras = []
    if not body:
        paras.append(para_xml([run_xml(L["empty_body"], 1300,
                                       '<a:srgbClr val="595959"/>',
                                       latin, ea, lang)]))
    for b in body[:8]:
        paras.append(para_xml([run_xml(b, bsz, '<a:schemeClr val="tx1"/>',
                                       latin, ea, lang)], bullet=True))
    shapes.append(textbox_xml(
        sid, "Body", frac(0.0375, W), frac(0.262, H), frac(body_w, W),
        frac(0.60, H), paras))
    sid += 1
    # image or figure placeholder column
    if has_img:
        img = page["image"]
        path = img["path"]
        ext = os.path.splitext(path)[1].lower()
        if ext in IMG_CT:
            box = (frac(0.655, W), frac(0.262, H), frac(0.3075, W),
                   frac(0.50, H))
            wh = image_size(path)
            x, y, cx, cy = box
            if wh and wh[0] and wh[1]:
                if wh[0] < 800 and warn_sink is not None:
                    msg = ("low-resolution image (%dx%d px) on page %s: "
                           "consider a paper-page snapshot instead"
                           % (wh[0], wh[1], page.get("id")))
                    warn_sink.append(msg)
                    eprint("[build][warn] %s" % msg)
                scale = min(cx / wh[0], cy / wh[1])
                cx, cy = int(wh[0] * scale), int(wh[1] * scale)
                x = box[0] + (box[2] - cx) // 2
            media.append((path, ext))
            rid = "rId%d" % (10 + len(media))
            shapes.append(pic_xml(sid, "Figure %d" % idx, rid, x, y, cx, cy))
            images_dir.append((rid, os.path.basename(path)))
            sid += 1
            cap = clean_text(img.get("caption") or "")
            if cap:
                shapes.append(textbox_xml(
                    sid, "FigureCaption", box[0], y + cy + 20000, box[2],
                    frac(0.07, H),
                    [para_xml([run_xml(cap, 1000, '<a:srgbClr val="595959"/>',
                                       latin, ea, lang)])]))
                sid += 1
    elif snap:
        png, info = snap
        box = (frac(0.655, W), frac(0.262, H), frac(0.3075, W),
               frac(0.50, H))
        wh = image_size(png)
        x, y, cx, cy = box
        if wh and wh[0] and wh[1]:
            scale = min(cx / wh[0], cy / wh[1])
            cx, cy = int(wh[0] * scale), int(wh[1] * scale)
            x = box[0] + (box[2] - cx) // 2
            y = box[1] + (box[3] - cy) // 2
        media.append((png, ".png"))
        rid = "rId%d" % (10 + len(media))
        shapes.append(pic_xml(sid, "FigureSnapshot %d" % idx, rid,
                              x, y, cx, cy))
        images_dir.append((rid, os.path.basename(png)))
        sid += 1
        if lang == "zh-CN":
            cap = ("%s：源论文 %s p.%d 整页快照"
                   % (info["ref"], info["source_pdf"], info["page"]))
        else:
            cap = ("%s: full-page snapshot of %s p.%d"
                   % (info["ref"], info["source_pdf"], info["page"]))
        shapes.append(textbox_xml(
            sid, "SnapshotCaption", box[0], frac(0.775, H), box[2],
            frac(0.09, H),
            [para_xml([run_xml(cap, 950, '<a:srgbClr val="595959"/>',
                               latin, ea, lang)])]))
        sid += 1
    elif figrefs:
        lines = [para_xml([run_xml(L["fig_head"], 1200,
                                   '<a:schemeClr val="tx1"/>', latin, ea,
                                   lang, bold=True)])]
        for fr in figrefs[:6]:
            lines.append(para_xml([run_xml(fr, 1100,
                                           '<a:schemeClr val="tx1"/>',
                                           latin, ea, lang)], bullet=True))
        lines.append(para_xml([run_xml(L["fig_hint"], 950,
                                       '<a:srgbClr val="595959"/>',
                                       latin, ea, lang)]))
        shapes.append(textbox_xml(
            sid, "FigurePlaceholder", frac(0.655, W), frac(0.262, H),
            frac(0.3075, W), frac(0.50, H), lines,
            fill_xml='<a:solidFill><a:srgbClr val="F2F5F9"/></a:solidFill>',
            line_xml='<a:ln w="12700"><a:solidFill>'
            '<a:schemeClr val="accent1"/></a:solidFill></a:ln>'))
        sid += 1
    # evidence footer (auto-generated from locators)
    locs = []
    for ev in evidence:
        loc = norm_ws("%s %s" % (ev.get("source_file", ""),
                                 ev.get("locator", ""))).strip()
        if loc:
            locs.append(loc)
    if figrefs:
        locs.append(L["figs"] + ", ".join(figrefs[:4]))
    foot = L["foot"] + " | ".join(locs[:4]) if locs else ""
    if foot:
        shapes.append(textbox_xml(
            sid, "EvidenceFooter", frac(0.0375, W), frac(0.921, H),
            frac(0.75, W), frac(0.055, H),
            [para_xml([run_xml(foot[:400], 900, '<a:srgbClr val="7F7F7F"/>',
                               latin, ea, lang)])]))
        sid += 1
    shapes.append(textbox_xml(
        sid, "PageNum", frac(0.82, W), frac(0.921, H), frac(0.1425, W),
        frac(0.055, H),
        [para_xml([run_xml("%d / %d · %d:%02d"
                           % (idx, n_pages, time_sec // 60, time_sec % 60),
                           900, '<a:srgbClr val="7F7F7F"/>', latin, ea,
                           lang)], align="r")]))
    sid += 1
    return shapes


def notes_paras(page, idx, fonts, lang):
    latin, ea = fonts
    L = LABELS["zh" if lang == "zh-CN" else "en"]
    time_sec = int(page.get("time_sec") or 0)
    paras = [para_xml([run_xml(L["notes_head"]
                               % (idx, time_sec // 60, time_sec % 60,
                                  page.get("role", "")),
                               1200, '<a:schemeClr val="tx1"/>',
                               latin, ea, lang, bold=True)])]
    notes = clean_text(page.get("notes") or "")
    for chunk in [c.strip() for c in notes.split("\n") if c.strip()]:
        paras.append(para_xml([run_xml(chunk, 1200,
                                       '<a:schemeClr val="tx1"/>',
                                       latin, ea, lang)]))
    return paras


# ------------------------------------------------------------ packaging
def choose_layout(template_layouts):
    for l in template_layouts or []:
        if re.search(r"title and content|标题和内容|内容与标题|two content",
                     l.get("name", ""), re.IGNORECASE):
            return l["part"]
    if template_layouts:
        return template_layouts[0]["part"]
    return "ppt/slideLayouts/slideLayout1.xml"


def collect_media(pages):
    """Plan-order list of (path, ext) actually embeddable."""
    out = []
    for pg in pages:
        img = pg.get("image") or {}
        p = img.get("path")
        ext = os.path.splitext(p or "")[1].lower()
        if p and os.path.isfile(p) and ext in IMG_CT:
            out.append((p, ext))
    return out


def build(plan, parsed_dir, outdir):
    os.makedirs(outdir, exist_ok=True)
    pages = plan.get("pages") or []
    if not pages:
        raise SystemExit("[build] plan has no pages")
    lang = "zh-CN" if (plan.get("constraints", {}).get("language")
                       or "zh").startswith("zh") else "en-US"

    tinfo = read_json(os.path.join(parsed_dir, "template_info.json"),
                      default=[]) or []
    template_path = plan.get("template_path")
    tentry = None
    if template_path and os.path.isfile(template_path):
        for t in tinfo:
            if t.get("ok") and os.path.basename(t.get("path", "")) == \
                    os.path.basename(template_path):
                tentry = t
                break
        if tentry is None:
            tentry = {"path": template_path, "ok": True,
                      "slide_size_emu": [12192000, 6858000],
                      "theme_fonts": {}, "layouts": [], "slide_count": 0,
                      "has_notes_master": False}
    sldsz = (tentry or {}).get("slide_size_emu") or [12192000, 6858000]
    latin, ea, font_note = pick_fonts((tentry or {}).get("theme_fonts"))
    fonts = (latin, ea)
    layout_part = choose_layout((tentry or {}).get("layouts"))

    # per-page slide + notes XML
    media = []
    slide_parts, notes_parts = [], []
    manifest_pages = []
    snapshot_fn = None
    if (plan.get("options") or {}).get("snapshot_figures", True):
        snapshot_fn = make_snapshotter(parsed_dir, outdir)
    snaps_used = []
    page_media_idx = []
    page_warns = []
    for i, pg in enumerate(pages, start=1):
        img_rels = []
        mstart = len(media)
        warns = []
        shapes = build_page_shapes(pg, i, len(pages), sldsz, fonts,
                                   img_rels, media, lang,
                                   snapshot_fn=snapshot_fn,
                                   warn_sink=warns)
        page_warns.append(warns)
        page_media_idx.append(list(range(mstart, len(media))))
        if any(s.startswith("FigureSnapshot") for s in
               re.findall(r'name="([^"]+)"', "".join(shapes))):
            snaps_used.append(pg.get("id"))
        slide_parts.append(slide_xml(shapes))
        notes_parts.append(notes_xml(notes_paras(pg, i, fonts, lang)))
        manifest_pages.append({
            "page_id": pg.get("id"), "role": pg.get("role"),
            "slide_part": "ppt/slides/slide%d.xml" % i,
            "notes_part": "ppt/notesSlides/notesSlide%d.xml" % i,
            "title": pg.get("title"), "claim": pg.get("claim"),
            "figure_refs": pg.get("figure_refs") or [],
            "images": [t for _r, t in img_rels],
            "warnings": warns,
            "evidence": pg.get("evidence") or [],
            "time_sec": pg.get("time_sec") or 0})

    deck = os.path.join(outdir, "deck.pptx")
    change = {"ts": now_iso(), "mode": None, "template": None,
              "replaced_slides": 0, "planned_slides": len(pages),
              "layout_used": layout_part, "fonts": {"latin": latin, "ea": ea,
              "source": font_note}, "slide_size_emu": sldsz,
              "figure_snapshots": snaps_used, "actions": []}
    if snaps_used:
        change["actions"].append(
            "embedded full-page paper snapshots for figure refs on pages: "
            + ", ".join(snaps_used))
    for w in [w for ws in page_warns for w in ws]:
        change["actions"].append("WARNING: " + w)

    if tentry and tentry.get("ok"):
        # ---------------- template clone mode ----------------
        src = tentry["path"]
        change["mode"] = ("deck_adapt" if tentry.get("slide_count")
                          else "template_clone")
        change["template"] = os.path.basename(src)
        change["replaced_slides"] = int(tentry.get("slide_count") or 0)
        backup = os.path.join(outdir, "original_deck_backup.pptx")
        shutil.copyfile(src, backup)
        change["actions"].append(
            "original deck/template copied to original_deck_backup.pptx")
        zin = zipfile.ZipFile(src)
        drop = re.compile(r"ppt/(slides|notesSlides)/")
        keep = [n for n in zin.namelist() if not drop.search(n)]
        ct = zin.read("[Content_Types].xml").decode("utf-8")
        ct = re.sub(r'<Override[^>]*PartName="/ppt/(slides|notesSlides)/'
                    r'[^>]*/>', "", ct)
        pres = zin.read("ppt/presentation.xml").decode("utf-8")
        prels = zin.read("ppt/_rels/presentation.xml.rels").decode("utf-8")
        # drop slide/notesSlide relationships, keep the rest
        prels = re.sub(r"<Relationship[^>]*Type=\"[^\"]*/(slide|notesSlide)"
                       r"\"[^>]*/>", "", prels)
        rids = [int(m) for m in re.findall(r'Id="rId(\d+)"', prels)]
        next_rid = max(rids or [0]) + 1
        # locate existing notes master / theme parts by real part names
        nm_parts = [n for n in keep
                    if re.match(r"ppt/notesMasters/[^/]+\.xml$", n)
                    and "_rels" not in n]
        theme_parts = [n for n in keep
                       if re.match(r"ppt/theme/[^/]+\.xml$", n)]
        has_nm = bool(nm_parts)
        nm_part = nm_parts[0] if has_nm \
            else "ppt/notesMasters/notesMaster1.xml"
        theme_part = theme_parts[0] if theme_parts \
            else "ppt/theme/theme1.xml"
        new_rels = []
        for i in range(len(pages)):
            new_rels.append('<Relationship Id="rId%d" Type="%s/slide" '
                            'Target="slides/slide%d.xml"/>'
                            % (next_rid + i, R, i + 1))
        if not has_nm:
            new_rels.append('<Relationship Id="rId%d" Type="%s/notesMaster"'
                            ' Target="%s"/>'
                            % (next_rid + len(pages), R,
                               nm_part[len("ppt/"):]))
            ct = ct.replace("</Types>",
                            '<Override PartName="/ppt/notesMasters/'
                            'notesMaster1.xml" ContentType="%s"/></Types>'
                            % CT_NOTES_MASTER)
        prels = prels.replace("</Relationships>",
                              "".join(new_rels) + "</Relationships>")
        # new sldIdLst
        sld_ids = "".join('<p:sldId id="%d" r:id="rId%d"/>'
                          % (256 + i, next_rid + i)
                          for i in range(len(pages)))
        if re.search(r"<p:sldIdLst>.*?</p:sldIdLst>", pres, re.DOTALL):
            pres = re.sub(r"<p:sldIdLst>.*?</p:sldIdLst>",
                          "<p:sldIdLst>%s</p:sldIdLst>" % sld_ids, pres,
                          flags=re.DOTALL)
        elif re.search(r"<p:sldIdLst\s*/>", pres):
            pres = re.sub(r"<p:sldIdLst\s*/>",
                          "<p:sldIdLst>%s</p:sldIdLst>" % sld_ids, pres,
                          count=1)
        else:
            pres = pres.replace("<p:sldSz",
                                "<p:sldIdLst>%s</p:sldIdLst><p:sldSz"
                                % sld_ids, 1)
        if not has_nm and "<p:notesMasterIdLst>" not in pres:
            pres = pres.replace("</p:sldMasterIdLst>",
                                "</p:sldMasterIdLst><p:notesMasterIdLst>"
                                '<p:notesMasterId r:id="rId%d"/>'
                                "</p:notesMasterIdLst>"
                                % (next_rid + len(pages)), 1)
        # drop section ext lists referencing old slide ids
        pres = re.sub(r"<p:extLst>.*?</p:extLst>", "",
                      pres, flags=re.DOTALL) if "section" in pres else pres
        # image content-type defaults
        for _p, ext in media:
            e = ext.lstrip(".")
            if e == "jpg":
                e = "jpeg"
            if 'Extension="%s"' % ext.lstrip(".") not in ct:
                ct = ct.replace("</Types>",
                                '<Default Extension="%s" ContentType="%s"/>'
                                "</Types>" % (ext.lstrip("."), IMG_CT[ext]))
        # new slide/notes overrides
        adds = "".join('<Override PartName="/ppt/slides/slide%d.xml" '
                       'ContentType="%s"/>' % (i + 1, CT_SLIDE)
                       for i in range(len(pages)))
        adds += "".join('<Override PartName="/ppt/notesSlides/'
                        'notesSlide%d.xml" ContentType="%s"/>' % (i + 1,
                        CT_NOTES) for i in range(len(pages)))
        ct = ct.replace("</Types>", adds + "</Types>")

        with zipfile.ZipFile(deck, "w", zipfile.ZIP_DEFLATED) as zout:
            for n in keep:
                if n == "[Content_Types].xml":
                    zout.writestr(n, ct)
                elif n == "ppt/presentation.xml":
                    zout.writestr(n, pres)
                elif n == "ppt/_rels/presentation.xml.rels":
                    zout.writestr(n, prels)
                else:
                    zout.writestr(n, zin.read(n))
            if not has_nm:
                zout.writestr(nm_part, NOTES_MASTER_XML)
                zout.writestr("ppt/notesMasters/_rels/%s.rels"
                              % os.path.basename(nm_part),
                              simple_rels([("rId1", "theme",
                                            "../theme/%s"
                                            % os.path.basename(theme_part))]))
            for i in range(len(pages)):
                sp = "ppt/slides/slide%d.xml" % (i + 1)
                np_ = "ppt/notesSlides/notesSlide%d.xml" % (i + 1)
                zout.writestr(sp, slide_parts[i])
                rel_pairs = [("rId1", "slideLayout",
                              "../slideLayouts/%s"
                              % os.path.basename(layout_part)),
                             ("rId2", "notesSlide",
                              "../notesSlides/notesSlide%d.xml" % (i + 1))]
                zout.writestr(np_, notes_parts[i])
                zout.writestr("ppt/notesSlides/_rels/notesSlide%d.xml.rels"
                              % (i + 1),
                              simple_rels([("rId1", "notesMaster",
                                            "../notesMasters/%s"
                                            % os.path.basename(nm_part)),
                                           ("rId2", "slide",
                                            "../slides/slide%d.xml"
                                            % (i + 1))]))
                zout.writestr("ppt/slides/_rels/slide%d.xml.rels" % (i + 1),
                              simple_rels(rel_pairs))
            # media (global numbering, shared)
            for mi, (mpath, mext) in enumerate(media, start=1):
                zout.writestr("ppt/media/image%d%s" % (mi, mext),
                              open(mpath, "rb").read())
        zin.close()
    else:
        # ---------------- scratch mode ----------------
        change["mode"] = "scratch_default"
        change["actions"].append("no template in case; generated clean "
                                 "default 16:9 deck")
        theme = THEME_XML.replace("{MAJ}", esc(latin)) \
                         .replace("{MIN}", esc(latin)) \
                         .replace("{EA}", esc(ea or latin))
        ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<Types xmlns="http://schemas.openxmlformats.org/package/'
              '2006/content-types">',
              '<Default Extension="rels" ContentType="application/vnd.'
              'openxmlformats-package.relationships+xml"/>',
              '<Default Extension="xml" ContentType="application/xml"/>']
        seen_ext = set()
        for _p, ext in media:
            e = ext.lstrip(".")
            if e not in seen_ext:
                seen_ext.add(e)
                ct.append('<Default Extension="%s" ContentType="%s"/>'
                          % (e, IMG_CT[ext]))
        for part, ctype in (
                ("/ppt/presentation.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "presentationml.presentation.main+xml"),
                ("/ppt/slideMasters/slideMaster1.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "presentationml.slideMaster+xml"),
                ("/ppt/slideLayouts/slideLayout1.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "presentationml.slideLayout+xml"),
                ("/ppt/notesMasters/notesMaster1.xml", CT_NOTES_MASTER),
                ("/ppt/theme/theme1.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "theme+xml"),
                ("/ppt/presProps.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "presentationml.presProps+xml"),
                ("/ppt/viewProps.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "presentationml.viewProps+xml"),
                ("/ppt/tableStyles.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "presentationml.tableStyles+xml"),
                ("/docProps/core.xml",
                 "application/vnd.openxmlformats-package."
                 "core-properties+xml"),
                ("/docProps/app.xml",
                 "application/vnd.openxmlformats-officedocument."
                 "extended-properties+xml")):
            ct.append('<Override PartName="%s" ContentType="%s"/>'
                      % (part, ctype))
        for i in range(len(pages)):
            ct.append('<Override PartName="/ppt/slides/slide%d.xml" '
                      'ContentType="%s"/>' % (i + 1, CT_SLIDE))
            ct.append('<Override PartName="/ppt/notesSlides/notesSlide%d.'
                      'xml" ContentType="%s"/>' % (i + 1, CT_NOTES))
        ct.append("</Types>")
        title = clean_text(plan.get("goal") or "academic talk")
        with zipfile.ZipFile(deck, "w", zipfile.ZIP_DEFLATED) as zout:
            zout.writestr("[Content_Types].xml", "".join(ct))
            zout.writestr("_rels/.rels", root_rels())
            zout.writestr("docProps/core.xml", core_xml(title))
            zout.writestr("docProps/app.xml", app_xml(len(pages)))
            zout.writestr("ppt/presentation.xml",
                          presentation_xml(sldsz, len(pages)))
            zout.writestr("ppt/_rels/presentation.xml.rels",
                          presentation_rels_scratch(len(pages)))
            zout.writestr("ppt/presProps.xml", PRES_PROPS)
            zout.writestr("ppt/viewProps.xml", VIEW_PROPS)
            zout.writestr("ppt/tableStyles.xml", TABLE_STYLES)
            zout.writestr("ppt/theme/theme1.xml", theme)
            zout.writestr("ppt/slideMasters/slideMaster1.xml", MASTER_XML)
            zout.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels",
                          simple_rels([("rId1", "slideLayout",
                                        "../slideLayouts/slideLayout1.xml"),
                                       ("rId2", "theme",
                                        "../theme/theme1.xml")]))
            zout.writestr("ppt/slideLayouts/slideLayout1.xml", LAYOUT_XML)
            zout.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels",
                          simple_rels([("rId1", "slideMaster",
                                        "../slideMasters/slideMaster1.xml")]))
            zout.writestr("ppt/notesMasters/notesMaster1.xml",
                          NOTES_MASTER_XML)
            zout.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels",
                          simple_rels([("rId1", "theme",
                                        "../theme/theme1.xml")]))
            for i in range(len(pages)):
                zout.writestr("ppt/slides/slide%d.xml" % (i + 1),
                              slide_parts[i])
                zout.writestr("ppt/slides/_rels/slide%d.xml.rels" % (i + 1),
                              simple_rels([("rId1", "slideLayout",
                                            "../slideLayouts/"
                                            "slideLayout1.xml"),
                                           ("rId2", "notesSlide",
                                            "../notesSlides/notesSlide%d."
                                            "xml" % (i + 1))]))
                zout.writestr("ppt/notesSlides/notesSlide%d.xml" % (i + 1),
                              notes_parts[i])
                zout.writestr("ppt/notesSlides/_rels/notesSlide%d.xml.rels"
                              % (i + 1),
                              simple_rels([("rId1", "notesMaster",
                                            "../notesMasters/"
                                            "notesMaster1.xml"),
                                           ("rId2", "slide",
                                            "../slides/slide%d.xml"
                                            % (i + 1))]))
            for mi, (mpath, mext) in enumerate(media, start=1):
                zout.writestr("ppt/media/image%d%s" % (mi, mext),
                              open(mpath, "rb").read())

    # fix slide image relationships: build_page_shapes assigned rIds as
    # rId(10 + global media index); add those relationships to each slide
    # that actually embeds media (material images and paper snapshots).
    _fix_image_rels(deck, page_media_idx, media)

    # post-write self validation: re-open the package, parse every XML
    # part, verify slide/notes counts - a broken package fails loudly here
    validation = _validate_deck(deck, len(pages))
    change["deck_validation"] = validation
    if not validation["ok"]:
        for p in validation["problems"]:
            eprint("[build][FATAL] %s" % p)
        raise SystemExit("[build] deck failed self-validation: %s"
                         % "; ".join(validation["problems"][:3]))

    write_json(os.path.join(outdir, "deck_manifest.json"), {
        "deck": deck, "slide_size_emu": sldsz, "fonts": {"latin": latin,
        "ea": ea, "source": font_note}, "layout_used": layout_part,
        "pages": manifest_pages})
    write_json(os.path.join(outdir, "change_records.json"), change)
    # page-level evidence map (deliverable)
    write_json(os.path.join(outdir, "evidence_map.json"), {
        "case_id": plan.get("case_id"), "goal": plan.get("goal"),
        "audience": plan.get("audience"),
        "pages": [{"page_id": m["page_id"], "role": m["role"],
                   "slide_part": m["slide_part"], "claim": m["claim"],
                   "figure_refs": m["figure_refs"],
                   "evidence": m["evidence"], "time_sec": m["time_sec"]}
                  for m in manifest_pages],
        "qa": plan.get("qa") or []})
    eprint("[build] deck=%s pages=%d mode=%s fonts=%s/%s"
           % (deck, len(pages), change["mode"], latin, ea))
    return deck


def _fix_image_rels(deck, page_media_idx, media):
    """Add image relationships for slides that embed media.

    build_page_shapes numbers image rIds as rId(10 + global media index);
    media parts are written with the same global index (imageN = index+1).
    page_media_idx[i] lists the global media indices used by slide i+1.
    """
    if not media:
        return
    zin = zipfile.ZipFile(deck)
    names = zin.namelist()
    data = {n: zin.read(n) for n in names}
    zin.close()
    for i, glist in enumerate(page_media_idx, start=1):
        for g in glist:
            rels_name = "ppt/slides/_rels/slide%d.xml.rels" % i
            xml = data[rels_name].decode("utf-8")
            rid = "rId%d" % (10 + g)
            if 'Id="%s"' % rid not in xml:
                xml = xml.replace(
                    "</Relationships>",
                    '<Relationship Id="%s" Type="%s/image" '
                    'Target="../media/image%d%s"/></Relationships>'
                    % (rid, R, g + 1, media[g][1]))
                data[rels_name] = xml.encode("utf-8")
    tmp = deck + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in names:
            zout.writestr(n, data[n])
    shutil.move(tmp, deck)


def _validate_deck(deck, expected_slides):
    import xml.etree.ElementTree as ET
    problems = []
    try:
        zf = zipfile.ZipFile(deck)
        names = zf.namelist()
        slides = [n for n in names
                  if re.match(r"ppt/slides/slide\d+\.xml$", n)]
        notes = [n for n in names
                 if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)]
        if len(slides) != expected_slides:
            problems.append("slides=%d != planned %d"
                            % (len(slides), expected_slides))
        if len(notes) != expected_slides:
            problems.append("notesSlides=%d != planned %d"
                            % (len(notes), expected_slides))
        for required in ("[Content_Types].xml", "ppt/presentation.xml",
                         "ppt/_rels/presentation.xml.rels"):
            if required not in names:
                problems.append("missing part %s" % required)
        bad = 0
        for n in names:
            if n.endswith((".xml", ".rels")):
                try:
                    ET.fromstring(zf.read(n))
                except Exception as exc:
                    bad += 1
                    problems.append("XML parse failure %s: %s" % (n, exc))
        zf.close()
    except Exception as exc:
        problems.append("package unreadable: %s" % exc)
    return {"ok": not problems, "problems": problems,
            "expected_slides": expected_slides}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args(argv)
    plan = read_json(args.plan, default=None)
    if not plan:
        eprint("[build] cannot read plan: %s" % args.plan)
        return 2
    build(plan, args.parsed, args.outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
