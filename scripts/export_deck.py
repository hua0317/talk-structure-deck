#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 4 - render the deck to PDF + per-page PNG previews (probe chain).

PDF probe chain: soffice/libreoffice headless (well-known paths included)
-> unoconv. PNG chain: pdftoppm -> PyMuPDF. Every attempt is recorded in
export_report.json; PNGs get pixel inspection (blank-page detection). If
the whole chain fails, the failure is recorded honestly - the PPTX is
NEVER renamed to fake a preview.

Usage:
  python export_deck.py --deck /app/work/deck/deck.pptx \
      --outdir /app/work/deck --formats pdf,png [--dpi 120]
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, write_json

SOFFICE_NAMES = ("soffice", "libreoffice")
SOFFICE_PATHS = (
    "/usr/bin/soffice", "/usr/bin/libreoffice",
    "/usr/local/bin/soffice",
    "/opt/libreoffice/program/soffice",
    "/opt/libreoffice7.6/program/soffice",
    "/opt/libreoffice7.5/program/soffice",
    "/opt/libreoffice24.2/program/soffice",
    "/snap/bin/libreoffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


def find_soffice():
    for n in SOFFICE_NAMES:
        exe = shutil.which(n)
        if exe:
            return exe
    for p in SOFFICE_PATHS:
        if os.path.isfile(p):
            return p
    return None


def try_soffice(deck, outdir):
    exe = find_soffice()
    if not exe:
        return None, "no soffice/libreoffice found"
    try:
        r = subprocess.run(
            [exe, "--headless", "--norestore", "--convert-to", "pdf",
             "--outdir", outdir, deck],
            capture_output=True, timeout=600)
        out = os.path.join(outdir,
                           os.path.splitext(os.path.basename(deck))[0]
                           + ".pdf")
        if r.returncode == 0 and os.path.isfile(out) \
                and os.path.getsize(out) > 0:
            return out, None
        return None, "soffice rc=%d %s" % (
            r.returncode, (r.stderr or b"")[:300])
    except Exception as exc:
        return None, "soffice failed: %s" % exc


def try_unoconv(deck, outdir):
    exe = shutil.which("unoconv")
    if not exe:
        return None, "unoconv not found"
    out = os.path.join(outdir,
                       os.path.splitext(os.path.basename(deck))[0] + ".pdf")
    try:
        r = subprocess.run([exe, "-f", "pdf", "-o", out, deck],
                           capture_output=True, timeout=600)
        if r.returncode == 0 and os.path.isfile(out):
            return out, None
        return None, "unoconv rc=%d %s" % (
            r.returncode, (r.stderr or b"")[:300])
    except Exception as exc:
        return None, "unoconv failed: %s" % exc


def pdf_to_pngs_pdftoppm(pdf, outdir, dpi):
    exe = shutil.which("pdftoppm")
    if not exe:
        return None, "pdftoppm not found"
    prefix = os.path.join(outdir, "page")
    try:
        r = subprocess.run([exe, "-png", "-r", str(dpi), pdf, prefix],
                           capture_output=True, timeout=600)
        pngs = sorted(glob.glob(prefix + "-*.png"))
        if r.returncode == 0 and pngs:
            return pngs, None
        return None, "pdftoppm rc=%d %s" % (
            r.returncode, (r.stderr or b"")[:300])
    except Exception as exc:
        return None, "pdftoppm failed: %s" % exc


def pdf_to_pngs_pymupdf(pdf, outdir, dpi):
    try:
        import fitz
    except Exception as exc:
        return None, "pymupdf unavailable: %s" % exc
    try:
        doc = fitz.open(pdf)
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pngs = []
        for i, page in enumerate(doc, start=1):
            out = os.path.join(outdir, "page-%d.png" % i)
            page.get_pixmap(matrix=mat).save(out)
            pngs.append(out)
        doc.close()
        return pngs, None
    except Exception as exc:
        return None, "pymupdf failed: %s" % exc


def export(deck, outdir, formats, dpi):
    os.makedirs(outdir, exist_ok=True)
    report = {"ts": now_iso(), "deck": os.path.abspath(deck),
              "requested_formats": formats, "dpi": dpi, "exports": {}}
    pdf_path = None
    if "pdf" in formats or "png" in formats:
        attempts = []
        for name, fn in (("soffice", try_soffice),
                         ("unoconv", try_unoconv)):
            pdf_path, err = fn(deck, outdir)
            attempts.append({"tool": name, "ok": bool(pdf_path),
                             "error": err})
            if pdf_path:
                break
        ok = bool(pdf_path) and os.path.getsize(pdf_path) > 0
        report["exports"]["pdf"] = {
            "success": ok, "path": pdf_path if ok else None,
            "size_bytes": os.path.getsize(pdf_path) if ok else None,
            "attempts": attempts}
        eprint("[export] pdf: %s" % ("OK" if ok else "FAILED"))
    if "png" in formats:
        pngs, attempts = None, []
        if pdf_path:
            for name, fn in (("pdftoppm", pdf_to_pngs_pdftoppm),
                             ("pymupdf", pdf_to_pngs_pymupdf)):
                pngs, err = fn(pdf_path, outdir, dpi)
                attempts.append({"tool": name, "ok": bool(pngs),
                                 "error": err})
                if pngs:
                    break
        else:
            attempts.append({"tool": "any", "ok": False,
                             "error": "no pdf available for rasterization"})
        pages_info = []
        if pngs:
            import pixels as _pixels
            for p in pngs:
                info = _pixels.inspect_png(p)
                info["path"] = p
                pages_info.append(info)
        report["exports"]["png"] = {
            "success": bool(pngs), "page_count": len(pngs or []),
            "attempts": attempts, "pages": pages_info}
        eprint("[export] png: %s (%d pages)"
               % ("OK" if pngs else "FAILED", len(pngs or [])))
    write_json(os.path.join(outdir, "export_report.json"), report)
    return report


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--formats", default="pdf,png")
    ap.add_argument("--dpi", type=int, default=120)
    args = ap.parse_args(argv)
    if not os.path.isfile(args.deck):
        eprint("[export] deck not found: %s" % args.deck)
        return 2
    formats = [f.strip() for f in args.formats.split(",") if f.strip()]
    report = export(args.deck, args.outdir, formats, args.dpi)
    failed = [f for f in formats
              if not report["exports"].get(f, {}).get("success")]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
