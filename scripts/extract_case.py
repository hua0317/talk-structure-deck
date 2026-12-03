#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 1 - inventory the case, extract source text, inspect template.

Reads /input/case.json + /input/task.md + all material files, and writes:

* <outdir>/materials.json    - every input file with a guessed role
* <outdir>/fulltext_<n>.md   - per-source full text with <!-- pN --> page
                               markers (evidence locators refer to these)
* <outdir>/captions.json     - figure/table caption inventory per source
* <outdir>/template_info.json- slide size, theme fonts, layouts, slide count
                               of template / starting deck (if any)
* <outdir>/constraints.json  - audience / duration / slide count / language /
                               goal parsed from case.json + task.md
* <outdir>/summary.json      - run summary + warnings (READ THIS FIRST)
* --plan   talk_plan.json skeleton (structure in place, agent fills content)
* --answers answers.json skeleton
* --output/result.json       - honest partial stub written IMMEDIATELY

PDF text probe chain: pdftotext -> PyMuPDF (fitz) -> pypdf. Actual files
are the ground truth; roles are guesses the agent must confirm.

Usage:
  python extract_case.py --case /input/case.json --input /input \
      --outdir /app/work/parsed --output /app/output \
      --plan /app/work/talk_plan.json --answers /app/work/answers.json
"""
import argparse
import os
import re
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, now_iso, norm_ws, read_json, read_text, \
    write_json, write_text

PAPER_EXT = (".pdf", ".md", ".txt", ".tex")
DECK_EXT = (".pptx", ".potx")
DATA_EXT = (".csv", ".tsv", ".json", ".jsonl", ".xlsx")
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".tif", ".tiff")

CAPTION_RE = re.compile(
    r"^\s*(Figure|Fig\.?|Table|Extended Data Figure|Extended Data Table|"
    r"Supplementary Figure|Supplementary Table|图|表)\s*"
    r"(S?\d+[a-zA-Z]?)\b[.:：]?\s*(.{0,300})",
    re.IGNORECASE)

AUDIENCE_RE = re.compile(r"(?:听众|受众|audience)\s*[:：为是]?\s*([^\n。;；]{2,60})",
                         re.IGNORECASE)
DURATION_RE = re.compile(r"(\d{1,3})\s*(?:分钟|min(?:ute)?s?)\b", re.IGNORECASE)
SLIDES_RE = re.compile(r"(\d{1,2})\s*(?:页|张|slides?\b|pages?\b)", re.IGNORECASE)
GOAL_RE = re.compile(r"(?:汇报目标|报告目标|goal)\s*[:：为是]?\s*([^\n]{4,200})",
                     re.IGNORECASE)


def list_materials(indir):
    items = []
    for root, _dirs, files in os.walk(indir):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, indir)
            ext = os.path.splitext(fn)[1].lower()
            if fn in ("case.json", "task.md"):
                role = "task_definition"
            elif ext in DECK_EXT:
                role = "template_or_deck"
            elif ext in PAPER_EXT:
                role = "source_material"
            elif ext in DATA_EXT:
                role = "data"
            elif ext in IMG_EXT:
                role = "image"
            else:
                role = "other"
            items.append({"path": p, "rel": rel, "ext": ext, "role": role,
                          "size": os.path.getsize(p)})
    return items


def pdf_pages_probes(path):
    """Return (pages, tool) where pages is a list of page texts."""
    exe = None
    for name in ("pdftotext",):
        from shutil import which
        exe = which(name)
        if exe:
            break
    if exe:
        try:
            r = subprocess.run(
                [exe, "-enc", "UTF-8", path, "-"],
                capture_output=True, timeout=300)
            if r.returncode == 0:
                text = r.stdout.decode("utf-8", errors="replace")
                pages = text.split("\f")
                if pages and not pages[-1].strip():
                    pages = pages[:-1]
                if any(p.strip() for p in pages):
                    return pages, "pdftotext"
        except Exception as exc:
            eprint("[extract] pdftotext failed on %s: %s" % (path, exc))
    try:
        import fitz
        doc = fitz.open(path)
        pages = [pg.get_text("text") for pg in doc]
        doc.close()
        return pages, "pymupdf"
    except Exception as exc:
        eprint("[extract] pymupdf failed on %s: %s" % (path, exc))
    try:
        from pypdf import PdfReader
        rd = PdfReader(path)
        return [(pg.extract_text() or "") for pg in rd.pages], "pypdf"
    except Exception as exc:
        eprint("[extract] pypdf failed on %s: %s" % (path, exc))
    return None, None


def extract_source(path, outdir, idx):
    """Extract full text with page markers; returns (meta, fulltext_path)."""
    ext = os.path.splitext(path)[1].lower()
    rel = os.path.basename(path)
    out = os.path.join(outdir, "fulltext_%d.md" % idx)
    if ext == ".pdf":
        pages, tool = pdf_pages_probes(path)
        if pages is None:
            return {"file": rel, "tool": None, "pages": 0, "chars": 0,
                    "error": "all pdf text probes failed"}, None
        chunks = []
        for i, ptext in enumerate(pages, start=1):
            chunks.append("<!-- p%d -->\n%s" % (i, ptext.strip()))
        text = "\n\n".join(chunks)
        write_text(out, text)
        return {"file": rel, "tool": tool, "pages": len(pages),
                "chars": len(text), "fulltext": out}, out
    text = read_text(path, default="")
    write_text(out, "<!-- p1 -->\n" + text)
    return {"file": rel, "tool": "read_text", "pages": 1,
            "chars": len(text), "fulltext": out}, out


def find_captions(fulltext_path):
    caps = []
    if not fulltext_path:
        return caps
    page = 1
    for line in read_text(fulltext_path, default="").splitlines():
        m = re.match(r"<!--\s*p(\d+)\s*-->", line)
        if m:
            page = int(m.group(1))
            continue
        cm = CAPTION_RE.match(line.strip())
        if cm:
            label = "%s %s" % (cm.group(1).rstrip("."), cm.group(2))
            label = norm_ws(label)
            caps.append({"label": label, "page": page,
                         "text": norm_ws(cm.group(0))[:300]})
    return caps


def _xml_from_zip(zf, name):
    try:
        return zf.read(name).decode("utf-8", errors="replace")
    except KeyError:
        return None


def inspect_deck(path):
    """Inspect a template / starting deck pptx (stdlib zip + regex)."""
    info = {"file": os.path.basename(path), "path": path, "ok": False}
    try:
        zf = zipfile.ZipFile(path)
    except Exception as exc:
        info["error"] = "not a readable pptx/zip: %s" % exc
        return info
    names = zf.namelist()
    pres = _xml_from_zip(zf, "ppt/presentation.xml") or ""
    m = re.search(r'<p:sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', pres)
    if m:
        info["slide_size_emu"] = [int(m.group(1)), int(m.group(2))]
    slides = sorted(n for n in names
                    if re.match(r"ppt/slides/slide\d+\.xml$", n))
    layouts = sorted(n for n in names
                     if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n))
    info["slide_count"] = len(slides)
    info["layout_count"] = len(layouts)
    info["has_notes_master"] = any(
        n.startswith("ppt/notesMasters/") and n.endswith(".xml")
        and "_rels" not in n for n in names)
    # layout names for choosing a content layout later
    layout_names = []
    for lp in layouts:
        lx = _xml_from_zip(zf, lp) or ""
        nm = re.search(r'<p:cSld[^>]*name="([^"]*)"', lx)
        layout_names.append({"part": lp,
                             "name": nm.group(1) if nm else ""})
    info["layouts"] = layout_names
    # theme fonts + accent colors
    theme = None
    for n in names:
        if re.match(r"ppt/theme/theme\d+\.xml$", n):
            theme = _xml_from_zip(zf, n)
            break
    fonts = {}
    colors = []
    if theme:
        for kind in ("majorFont", "minorFont"):
            fm = re.search(r"<a:%s>.*?<a:latin[^>]*typeface=\"([^\"]*)\""
                           r"(?:.*?<a:ea[^>]*typeface=\"([^\"]*)\")?" % kind,
                           theme, re.DOTALL)
            if fm:
                fonts[kind] = {"latin": fm.group(1),
                               "ea": fm.group(2) or ""}
        colors = re.findall(r'<a:srgbClr val="([0-9A-Fa-f]{6})"/>', theme)[:12]
    info["theme_fonts"] = fonts
    info["theme_colors"] = colors
    info["ok"] = True
    zf.close()
    return info


KEY_VARIANTS = {
    "audience": ("audience", "听众", "受众", "target_audience"),
    "duration_min": ("duration_min", "duration", "time_min", "minutes",
                     "时长", "时长分钟"),
    "slide_count": ("slide_count", "slides", "pages", "page_count",
                    "num_slides", "页数", "张数"),
    "language": ("language", "lang", "语言"),
    "goal": ("goal", "objective", "目标", "汇报目标", "报告目标"),
    "report_type": ("report_type", "talk_type", "occasion", "汇报类型"),
}


def _harvest(d, c):
    if not isinstance(d, dict):
        return
    for kdst, keys in KEY_VARIANTS.items():
        if kdst in c:
            continue
        for k in keys:
            if d.get(k):
                c[kdst] = d[k]
                break


def parse_constraints(case, task_text):
    c = {}
    # structured fields first: top level, then common nested containers
    _harvest(case, c)
    for nest in ("constraints", "task", "talk", "presentation", "config",
                 "requirements", "meta"):
        _harvest(case.get(nest), c)
    for k in ("duration_min", "slide_count"):
        if k in c:
            try:
                c[k] = int(str(c[k]).strip())
            except (TypeError, ValueError):
                del c[k]
    # text fallback from task.md
    if "audience" not in c:
        m = AUDIENCE_RE.search(task_text)
        if m:
            c["audience"] = norm_ws(m.group(1))
    if "duration_min" not in c:
        m = DURATION_RE.search(task_text)
        if m:
            c["duration_min"] = int(m.group(1))
    if "slide_count" not in c:
        m = SLIDES_RE.search(task_text)
        if m:
            c["slide_count"] = int(m.group(1))
    if "goal" not in c:
        m = GOAL_RE.search(task_text)
        if m:
            c["goal"] = norm_ws(m.group(1))
    c.setdefault("language", "zh" if re.search(r"[一-鿿]", task_text)
                 else "en")
    return c


def contract_fields(case):
    oc = case.get("output_contract") or case.get("output-contract") or {}
    if isinstance(oc, dict):
        return list(oc.keys())
    if isinstance(oc, list):
        out = []
        for item in oc:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                out.append(item.get("name") or item.get("field")
                           or item.get("key") or str(item))
        return [f for f in out if f]
    if isinstance(oc, str):
        return [oc]
    return []


def write_stub_result(case, outdir):
    fields = contract_fields(case)
    case_id = (case.get("case_id") or case.get("id")
               or case.get("caseId") or "unknown_case")
    result = {f: None for f in fields if f not in ("case_id", "status")}
    result["case_id"] = case_id
    result["status"] = "partial"
    final = {"case_id": case_id, "status": "partial", "result": result,
             "evidence": [], "sources": [],
             "uncertainties": ["run in progress: case parsed, deck not yet "
                               "built; all contract fields pending"],
             "human_confirm": [], "notes": "stub written by extract_case.py",
             "change_log": [{"ts": now_iso(),
                             "event": "honest partial stub at case parse"}]}
    for f in fields:
        if f in ("case_id", "status"):
            continue
        final.setdefault(f, None)
    write_json(os.path.join(outdir, "result.json"), final)


HEAD_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*[.、]?\s*)?"
    r"(abstract|摘要|conclusions?|结论|limitations?|局限|"
    r"discussion|讨论|results?|结果|methods?|方法)"
    r"\b[:：.]?\s*$", re.IGNORECASE)


def build_digest(sources_meta, captions, cap=24000):
    """Assemble digest.md content: opening + key sections + captions."""
    digest_parts = []
    for s in sources_meta:
        ft = s.get("fulltext")
        if not ft:
            continue
        raw = read_text(ft, default="")
        if not raw:
            continue
        base = os.path.basename(ft)
        parts = ["# %s (%s)" % (base, s.get("file", ""))]
        parts.append("## opening\n" + norm_ws(raw[:1500]))
        lines = raw.splitlines()
        taken = 0
        for i, ln in enumerate(lines):
            if HEAD_RE.match(ln) and taken < 4:
                seg = "\n".join(lines[i:i + 40])[:1200]
                parts.append("## section: %s\n%s"
                             % (norm_ws(ln)[:60], norm_ws(seg)))
                taken += 1
        caps = captions.get(base) or []
        if caps:
            parts.append("## captions\n" + "\n".join(
                "- %s (p%s): %s" % (c.get("label"), c.get("page"),
                                    norm_ws(c.get("text", ""))[:200])
                for c in caps))
        digest_parts.append("\n\n".join(parts))
    return "\n\n---\n\n".join(digest_parts)[:cap] if digest_parts else ""


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--answers", required=True)
    args = ap.parse_args(argv)

    os.makedirs(args.outdir, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)
    case = read_json(args.case, default={}) or {}
    task_text = read_text(os.path.join(args.input, "task.md"), default="")
    warnings = []

    materials = list_materials(args.input)
    write_json(os.path.join(args.outdir, "materials.json"), materials)

    # 1) extract source full text + captions
    sources_meta, captions = [], {}
    idx = 0
    for it in materials:
        if it["role"] != "source_material":
            continue
        idx += 1
        meta, ft = extract_source(it["path"], args.outdir, idx)
        meta["role_hint"] = "paper" if it["ext"] == ".pdf" else "text"
        sources_meta.append(meta)
        if ft:
            caps = find_captions(ft)
            if caps:
                captions[os.path.basename(ft)] = caps
        if it["ext"] == ".pdf" and meta.get("chars", 0) < 300:
            warnings.append("PDF %s yielded almost no text (%s chars): "
                            "possibly scanned; use the ocr-tool and record "
                            "the fallback in uncertainties"
                            % (it["rel"], meta.get("chars")))
    write_json(os.path.join(args.outdir, "sources.json"), sources_meta)
    write_json(os.path.join(args.outdir, "captions.json"), captions)

    # 2) inspect template / starting deck
    decks = []
    for it in materials:
        if it["role"] == "template_or_deck":
            decks.append(inspect_deck(it["path"]))
    write_json(os.path.join(args.outdir, "template_info.json"), decks)
    if not decks:
        warnings.append("no .pptx/.potx template or starting deck found in "
                        "/input; build_deck will generate a clean default "
                        "16:9 deck and record this in uncertainties")

    # 3) constraints
    constraints = parse_constraints(case, task_text)
    for k in ("audience", "duration_min", "slide_count"):
        if k not in constraints:
            warnings.append("constraint '%s' not found in case.json/task.md; "
                            "set it explicitly in talk_plan.json from the "
                            "task text and note the basis" % k)
    write_json(os.path.join(args.outdir, "constraints.json"), constraints)

    # 4) honest stub result.json FIRST
    write_stub_result(case, args.output)

    # 5) plan skeleton
    n = constraints.get("slide_count") or 8
    try:
        n = int(n)
    except Exception:
        n = 8
    skeleton_pages = []
    roles = (["title", "background", "problem"] + ["method"]
             + ["result"] * max(1, n - 6) + ["conclusion"])[:max(1, n)]
    for i in range(max(1, n)):
        skeleton_pages.append({
            "id": "p%02d" % (i + 1), "role": roles[i] if i < len(roles)
            else "result",
            "title": "", "claim": "", "body": [],
            "figure_refs": [], "image": None,
            "evidence": [{"source_file": "", "locator": "", "quote": ""}],
            "notes": "", "time_sec": 0})
    plan = {
        "case_id": case.get("case_id") or case.get("id") or "unknown_case",
        "version": 1,
        "goal": constraints.get("goal", ""),
        "report_type": constraints.get("report_type", ""),
        "audience": {"profile": constraints.get("audience", ""),
                     "prior_knowledge": "", "concerns": [],
                     "terminology_scope": ""},
        "constraints": {"duration_min": constraints.get("duration_min"),
                        "slide_count": constraints.get("slide_count"),
                        "language": constraints.get("language", "zh"),
                        "slide_count_includes_backup": False},
        "template_path": (decks[0]["path"] if decks else None),
        "pages": skeleton_pages,
        "qa": [{"question": "", "answer_points": [""],
                "slide_ref": ""} for _ in range(3)],
        "uncertainties": []}
    write_json(args.plan, plan)

    # 6) answers skeleton
    write_json(args.answers, {
        "status": "partial",
        "result": {},
        "evidence": [],
        "uncertainties": [],
        "sources": [m["rel"] for m in materials],
        "human_confirm": [],
        "notes": "",
        "change_log": []})

    # digest: auto-extract abstract/conclusion/limitation sections plus the
    # caption inventory per source, so the planner can draft the storyline
    # from a few KB instead of scanning full texts (efficiency + stability)
    digest = build_digest(sources_meta, captions)
    if digest:
        write_text(os.path.join(args.outdir, "digest.md"), digest)

    # symbol/formula loss scan: replacement chars or mojibake in the
    # extracted corpus mean equations/symbols did not survive extraction -
    # such content must be referenced (式(3), 见原文 pM) or snapshotted,
    # never transcribed from the damaged text.
    symbol_loss = {}
    for ft in (s.get("fulltext") for s in sources_meta):
        if not ft:
            continue
        raw = read_text(ft, default="")
        n_bad = raw.count("�")
        n_bad += len(re.findall(r"(?:Ã.|â€.){2,}", raw))
        if n_bad:
            symbol_loss[os.path.basename(ft)] = n_bad
    if symbol_loss:
        warnings.append(
            "possible formula/symbol loss in extracted text %s - do not "
            "transcribe equations from these sources; cite them by "
            "reference (式(N)/Eq. N + page) or embed the paper page "
            "snapshot (page field snapshot_page)" % symbol_loss)

    summary = {"ts": now_iso(), "case": os.path.abspath(args.case),
               "case_id": plan["case_id"],
               "contract_fields": contract_fields(case),
               "materials": len(materials), "sources": sources_meta,
               "decks": decks, "constraints": constraints,
               "caption_counts": {k: len(v) for k, v in captions.items()},
               "symbol_loss": symbol_loss,
               "warnings": warnings}
    write_json(os.path.join(args.outdir, "summary.json"), summary)
    eprint("[extract] materials=%d sources=%d decks=%d warnings=%d"
           % (len(materials), len(sources_meta), len(decks), len(warnings)))
    for w in warnings:
        eprint("[extract][warn] %s" % w)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
