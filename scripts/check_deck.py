#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 5 - hard verification gate for the talk deck (independent of build).

Check groups (each finding is error or warning; ANY error -> exit 1):

* schema      - plan structure, controlled vocabularies, unique page ids
* constraints - slide count / total time vs case constraints
* narrative   - required roles present, problem->method->result->conclusion
                order, backup pages last, one claim per page, notes present
                and not a copy of the slide body
* evidence    - every evidence.quote hits the declared source full text
                verbatim (whitespace-normalized); figure/table refs exist
                in the caption inventory; every number on a slide is
                traceable to the corpus or to case constraints
* qa          - anticipated questions with answer points and page refs
* deck        - deck.pptx well-formed (zip + XML parse), slide count and
                notes match the plan, slide size matches the template,
                fonts within template theme / declared fallback
* exports     - rendered PDF/PNG previews exist, page count matches, no
                blank pages (when export was required)

Usage:
  python check_deck.py --plan /app/work/talk_plan.json \
      --parsed /app/work/parsed --deck-dir /app/work/deck \
      [--export-report /app/work/deck/export_report.json] \
      --outdir /app/work/check
"""
import argparse
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (eprint, norm_ws, read_json, read_text, write_json,
                    resolve_quote)

ROLES = ["title", "agenda", "background", "problem", "gap", "method",
         "result", "comparison", "limitation", "conclusion", "outlook",
         "backup"]
STRENGTHS = ["established", "preliminary", "inference", "speculation"]
NUM_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?")
PAGE_MARK_RE = re.compile(r"<!--\s*p(\d+)\s*-->")


def load_corpus(parsed_dir):
    """Return {fulltext_basename: normalized_text} and caption labels."""
    corpus = {}
    caps = read_json(os.path.join(parsed_dir, "captions.json"),
                     default={}) or {}
    for fn in os.listdir(parsed_dir):
        if fn.startswith("fulltext_") and fn.endswith(".md"):
            corpus[fn] = norm_ws(read_text(os.path.join(parsed_dir, fn),
                                           default=""))
    labels = set()
    for _src, items in caps.items():
        for c in items:
            labels.add(norm_ws(c.get("label", "")).lower())
    return corpus, labels, caps


def constraint_numbers(plan):
    nums = set()
    c = plan.get("constraints") or {}
    for k in ("duration_min", "slide_count"):
        if isinstance(c.get(k), (int, float)):
            nums.add(str(int(c[k])))
            nums.add("%d.0" % int(c[k]))
    return nums


def check(plan, parsed_dir, deck_dir, export_report_path, outdir,
          plan_only=False):
    os.makedirs(outdir, exist_ok=True)
    errors, warnings = [], []

    def err(grp, msg):
        errors.append({"group": grp, "msg": msg})

    def warn(grp, msg):
        warnings.append({"group": grp, "msg": msg})

    pages = plan.get("pages") or []
    corpus, cap_labels, caps = load_corpus(parsed_dir)
    materials = read_json(os.path.join(parsed_dir, "materials.json"),
                          default=[]) or []
    mat_names = {m.get("rel") for m in materials}
    tinfo = read_json(os.path.join(parsed_dir, "template_info.json"),
                      default=[]) or []

    # ---------------- schema ----------------
    ids = []
    for i, pg in enumerate(pages, 1):
        pid = pg.get("id") or ""
        if not pid:
            err("schema", "page %d: missing id" % i)
        elif pid in ids:
            err("schema", "duplicate page id: %s" % pid)
        ids.append(pid)
        role = pg.get("role")
        if role not in ROLES:
            err("schema", "page %s: role '%s' not in vocabulary %s"
                % (pid, role, ROLES))
        if not norm_ws(pg.get("title", "")):
            err("schema", "page %s: empty title" % pid)
        if not isinstance(pg.get("body") or [], list):
            err("schema", "page %s: body must be a list" % pid)
        for j, ev in enumerate(pg.get("evidence") or []):
            if not ev.get("source_file"):
                err("schema", "page %s evidence %d: missing source_file"
                    % (pid, j))
            if not norm_ws(ev.get("quote", "")) and not norm_ws(
                    ev.get("query", "")):
                err("schema", "page %s evidence %d: empty quote/query"
                    % (pid, j))
            st = ev.get("strength")
            if st and st not in STRENGTHS:
                err("schema", "page %s evidence %d: strength '%s' not in %s"
                    % (pid, j, st, STRENGTHS))
    if pages:
        roles = [p.get("role") for p in pages]
        if roles.count("title") != 1:
            err("schema", "exactly one title page required, got %d"
                % roles.count("title"))
        if roles and roles[0] != "title":
            warn("schema", "first page is not the title page")
    if not norm_ws(plan.get("goal", "")):
        err("schema", "plan.goal is empty: the report goal must be stated "
            "as a checkable sentence")
    aud = plan.get("audience") or {}
    if not norm_ws(aud.get("profile", "")):
        err("schema", "plan.audience.profile is empty")
    if not (aud.get("concerns") or []):
        warn("schema", "audience.concerns empty: anticipated audience "
             "questions feed the QA preparation")

    # ---------------- constraints ----------------
    c = plan.get("constraints") or {}
    content_pages = [p for p in pages if p.get("role") != "backup"]
    n_content = len(content_pages)
    sc = c.get("slide_count")
    if isinstance(sc, int) and sc > 0:
        expected = n_content + (len(pages) - n_content
                                if c.get("slide_count_includes_backup")
                                else 0)
        if expected != sc:
            err("constraints", "slide count mismatch: plan has %d "
                "countable pages (backup %s), case requires %d"
                % (expected,
                   "included" if c.get("slide_count_includes_backup")
                   else "excluded", sc))
    else:
        warn("constraints", "no slide_count constraint; check the task "
             "text again")
    dur = c.get("duration_min")
    total_sec = sum(int(p.get("time_sec") or 0) for p in content_pages)
    if isinstance(dur, int) and dur > 0:
        lo, hi = dur * 60 * 0.85, dur * 60 * 1.10
        if not (lo <= total_sec <= hi):
            err("constraints", "time budget mismatch: sum of page times is "
                "%ds, duration is %dmin (allowed %.0f-%.0fs)"
                % (total_sec, dur, lo, hi))
    for p in pages:
        if p.get("role") != "backup" and not p.get("time_sec"):
            err("constraints", "page %s: time_sec missing" % p.get("id"))

    # ---------------- narrative ----------------
    roles = [p.get("role") for p in pages]
    for req in ("problem", "method", "result", "conclusion"):
        if req not in roles and not (req == "problem" and "gap" in roles):
            err("narrative", "required narrative role missing: %s" % req)

    def first_of(*rs):
        idx = [i for i, r in enumerate(roles) if r in rs]
        return min(idx) if idx else None

    seq = [first_of("problem", "gap"), first_of("method"),
           first_of("result", "comparison"), first_of("conclusion")]
    named = list(zip(("problem", "method", "result", "conclusion"), seq))
    ordered = [x for x in seq if x is not None]
    if ordered != sorted(ordered):
        err("narrative", "main storyline out of order (expect "
            "problem->method->result->conclusion): %s"
            % ", ".join("%s@%s" % (n, i) for n, i in named))
    seen_backup = False
    for p in pages:
        if p.get("role") == "backup":
            seen_backup = True
        elif seen_backup:
            err("narrative", "non-backup page %s appears after backup pages"
                % p.get("id"))
    for p in pages:
        claim = norm_ws(p.get("claim", ""))
        if p.get("role") in ("title",):
            continue
        if not claim:
            err("narrative", "page %s: no single-sentence claim"
                % p.get("id"))
        elif len(claim) > 160:
            warn("narrative", "page %s: claim %d chars (>160) - too long "
                 "to say in one breath" % (p.get("id"), len(claim)))
        body = p.get("body") or []
        if len(body) > 6:
            warn("narrative", "page %s: %d bullets (>6) - compress or split"
                 % (p.get("id"), len(body)))
        for b in body:
            if len(norm_ws(b)) > 120:
                warn("narrative", "page %s: a bullet exceeds 120 chars"
                     % p.get("id"))
        notes = norm_ws(p.get("notes", ""))
        if len(notes) < 30:
            err("narrative", "page %s: speaker notes missing or <30 chars"
                % p.get("id"))
        else:
            body_txt = norm_ws(" ".join(body))
            if body_txt and notes == body_txt:
                err("narrative", "page %s: notes identical to slide body - "
                    "notes must add delivery guidance, not repeat the page"
                    % p.get("id"))

    # ---------------- content-quality guidance (warnings only) --------
    DELIVERY = ("讲", "指", "翻", "停", "强调", "提问", "报", "说明", "解释",
                "回顾", "停顿", "展示", "读出", "提及", "开场", "收束", "点出",
                "say", "point", "pause", "refer", "turn", "emphasize",
                "highlight", "state", "report", "explain", "ask", "flip",
                "open", "close", "anchor", "walk", "stress", "invite")
    VAGUE = ("本文介绍", "本报告", "概述", "总结如下", "介绍本文", "主要内容",
             "introduces", "overview", "this paper presents", "summary of",
             "in this talk we", "the following sections")
    for p in pages:
        if p.get("role") == "title":
            continue
        body = p.get("body") or []
        if body and not (p.get("evidence") or []):
            warn("narrative", "page %s: body has claims but no evidence "
                 "item - add one evidence line or trim the claim"
                 % p.get("id"))
        notes = norm_ws(p.get("notes", ""))
        if notes and not any(v in notes.lower() for v in DELIVERY):
            warn("narrative", "page %s: notes lack a delivery verb "
                 "(讲/指/停/翻/强调/say/point...) - write how to deliver, "
                 "not what the page says" % p.get("id"))
        claim = norm_ws(p.get("claim", ""))
        for v in VAGUE:
            if v.lower() in claim.lower():
                warn("narrative", "page %s: claim uses vague filler '%s' - "
                     "restate as one checkable conclusion" % (p.get("id"), v))
                break

    # ---------------- evidence ----------------
    hits = misses = 0
    for p in pages:
        for j, ev in enumerate(p.get("evidence") or []):
            sf = ev.get("source_file", "")
            q = norm_ws(ev.get("quote", ""))
            query = norm_ws(ev.get("query", ""))
            if not sf or (not q and not query):
                continue  # already reported in schema
            tgt = None
            for fn, text in corpus.items():
                if fn == sf or fn.startswith(sf) or sf.startswith(
                        os.path.splitext(fn)[0]):
                    tgt = text
                    break
            if tgt is None and corpus:
                # allow naming the original material file instead
                for m in mat_names or ():
                    if m and m == sf:
                        tgt = " ".join(corpus.values())
                        break
            if tgt is None:
                err("evidence", "page %s evidence %d: source_file '%s' not "
                    "among parsed sources %s"
                    % (p.get("id"), j, sf, sorted(corpus)))
                misses += 1
                continue
            if q and q in tgt:
                hits += 1
            elif query:
                snippet, loc = resolve_quote(tgt, query)
                if snippet:
                    hits += 1
                    ev.setdefault("resolved_from_query", query)
                else:
                    err("evidence", "page %s evidence %d: query '%s' not "
                        "found verbatim in %s"
                        % (p.get("id"), j, query[:120], sf))
                    misses += 1
            else:
                err("evidence", "page %s evidence %d: quote NOT found "
                    "verbatim in %s: '%s'"
                    % (p.get("id"), j, sf, q[:120]))
                misses += 1
    if hits == 0:
        err("evidence", "no evidence quote could be verified at all")
    # figure / table references must exist in captions
    for p in pages:
        for fr in p.get("figure_refs") or []:
            key = norm_ws(re.sub(r"^(图|表)\s*",
                                 lambda m: {"图": "figure",
                                            "表": "table"}[m.group(1)] + " ",
                                 fr)).lower()
            key = re.sub(r"^fig\.", "figure", key)
            if cap_labels and key not in cap_labels:
                err("evidence", "page %s: figure/table ref '%s' not in "
                    "caption inventory %s"
                    % (p.get("id"), fr, sorted(cap_labels)[:12]))
    # numbers on slides must be traceable
    corpus_all = " ".join(corpus.values())
    allow = constraint_numbers(plan)
    for p in pages:
        vis = " ".join([p.get("title", ""), p.get("claim", "")]
                       + (p.get("body") or []))
        # figure/table citation numbers and list ordinals are structural,
        # not data claims
        vis = re.sub(r"(?i)(?:figure|fig\.?|table|extended data|"
                     r"supplementary|图|表)\s*S?\d+[a-zA-Z]?", " ", vis)
        vis = re.sub(r"(?m)^\s*\d+[.、)]\s*", " ", vis)
        for num in set(NUM_RE.findall(vis)):
            n = num.rstrip("%")
            if n in allow or n.rstrip("0").rstrip(".") in allow:
                continue
            if n not in corpus_all and num not in corpus_all:
                err("evidence", "page %s: number '%s' on slide not found "
                    "in source corpus or case constraints"
                    % (p.get("id"), num))

    # conclusion strength must match evidence strength on the page
    HEDGE_PRELIM = ("初步", "prelimin", "进行中", "ongoing", "pilot")
    HEDGE_INFER = ("提示", "表明可能", "可能", "suggest", "infer",
                   "indicat", "likely", "consistent with")
    for p in pages:
        strengths = {(ev.get("strength") or "established")
                     for ev in (p.get("evidence") or [])}
        vis = (p.get("title", "") + " " + p.get("claim", "") + " "
               + " ".join(p.get("body") or [])).lower()
        if "preliminary" in strengths and not any(
                h in vis for h in HEDGE_PRELIM):
            err("evidence", "page %s: evidence is preliminary but the page "
                "states the claim without a preliminary marker "
                "(初步/preliminary) - strength mismatch" % p.get("id"))
        elif "inference" in strengths and not any(
                h in vis for h in HEDGE_INFER):
            warn("evidence", "page %s: claim rests on inference but the "
                 "page wording has no hedging marker (提示/表明可能/"
                 "suggest)" % p.get("id"))

    # ---------------- qa ----------------
    qa = plan.get("qa") or []
    qa_valid = 0
    for i, q in enumerate(qa):
        if norm_ws(q.get("question", "")) and (q.get("answer_points")
                                               or [""])[0].strip():
            qa_valid += 1
            ref = q.get("slide_ref") or ""
            if ref and ref not in ids and ref != "backup":
                err("qa", "qa %d: slide_ref '%s' is not a page id"
                    % (i, ref))
    if qa_valid < 3:
        err("qa", "fewer than 3 substantive anticipated questions "
            "(%d) - prepare mechanism/data/control/limitation probes"
            % qa_valid)
    if not any(p.get("role") == "backup" for p in pages):
        warn("qa", "no backup pages: QA answers have no slide to fall "
             "back on")
    for i, q in enumerate(qa):
        ans = " ".join(q.get("answer_points") or [])
        if not norm_ws(ans):
            continue
        if not NUM_RE.search(ans) and not any(
                pid in ans for pid in ids) and "backup" not in ans.lower():
            warn("qa", "qa %d: answer has no number or page reference - "
                 "tie the answer to evidence" % i)

    # ---------------- deck ----------------
    if plan_only:
        stats = {"pages": len(pages), "plan_only": True}
        report = {"status": "pass" if not errors else "fail",
                  "errors": errors, "warnings": warnings, "stats": stats}
        write_json(os.path.join(outdir, "check_report.json"), report)
        eprint("[check] plan-only status=%s errors=%d warnings=%d"
               % (report["status"], len(errors), len(warnings)))
        return report
    deck = os.path.join(deck_dir, "deck.pptx")
    manifest = read_json(os.path.join(deck_dir, "deck_manifest.json"),
                         default=None)
    if not os.path.isfile(deck):
        err("deck", "deck.pptx missing in %s" % deck_dir)
    else:
        try:
            zf = zipfile.ZipFile(deck)
            names = zf.namelist()
            slides = sorted(n for n in names if re.match(
                r"ppt/slides/slide\d+\.xml$", n))
            notes = sorted(n for n in names if re.match(
                r"ppt/notesSlides/notesSlide\d+\.xml$", n))
            if len(slides) != len(pages):
                err("deck", "deck has %d slides, plan has %d pages"
                    % (len(slides), len(pages)))
            if len(notes) != len(slides):
                err("deck", "deck has %d notesSlides for %d slides"
                    % (len(notes), len(slides)))
            for n in slides + notes:
                try:
                    ET.fromstring(zf.read(n))
                except Exception as exc:
                    err("deck", "XML parse failure in %s: %s" % (n, exc))
            for n in slides:
                if "�" in zf.read(n).decode("utf-8", errors="replace"):
                    err("deck", "%s: replacement character (U+FFFD) on "
                        "slide - formula/symbol loss leaked into the "
                        "deck; cite the equation by reference or use "
                        "snapshot_page" % n)
            # notes must carry page-specific content
            for i, n in enumerate(sorted(
                    notes, key=lambda x: int(re.search(r"\d+", x).group())),
                    1):
                txt = zf.read(n).decode("utf-8", errors="replace")
                if ("【页 %d" % i) not in txt \
                        and ("[Slide %d" % i) not in txt:
                    warn("deck", "notesSlide %d lacks the page marker"
                         % i)
            # slide size vs template
            pres = zf.read("ppt/presentation.xml").decode(
                "utf-8", errors="replace")
            m = re.search(r'<p:sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', pres)
            tsize = None
            for t in tinfo:
                if t.get("ok") and t.get("slide_size_emu"):
                    tsize = t["slide_size_emu"]
                    break
            if m and tsize and [int(m.group(1)), int(m.group(2))] != tsize:
                err("deck", "slide size %sx%s != template %s"
                    % (m.group(1), m.group(2), tsize))
            # fonts: every latin typeface on slides must be theme or
            # declared fallback
            declared = set()
            for t in tinfo:
                for k in ("majorFont", "minorFont"):
                    f = (t.get("theme_fonts") or {}).get(k) or {}
                    for v in f.values():
                        if v:
                            declared.add(v)
            if manifest:
                for v in (manifest.get("fonts") or {}).values():
                    if v:
                        declared.add(str(v))
            used = set()
            for n in slides:
                used.update(re.findall(
                    r'<a:latin typeface="([^"]+)"',
                    zf.read(n).decode("utf-8", errors="replace")))
            unknown = {u for u in used
                       if u not in declared and u != "+mn-lt"}
            if unknown:
                warn("deck", "slide fonts not in template theme / declared "
                     "fallback: %s (declared: %s)"
                     % (sorted(unknown), sorted(declared)[:8]))
            zf.close()
        except Exception as exc:
            err("deck", "deck.pptx unreadable: %s" % exc)

    # ---------------- exports ----------------
    if export_report_path and os.path.isfile(export_report_path):
        rep = read_json(export_report_path, default={}) or {}
        ex = rep.get("exports") or {}
        if not (ex.get("pdf") or {}).get("success"):
            err("exports", "PDF preview export failed - see "
                "export_report.json attempts; record the toolchain "
                "limitation in uncertainties")
        png = ex.get("png") or {}
        if not png.get("success"):
            err("exports", "per-page PNG previews missing")
        else:
            if png.get("page_count") != len(pages):
                err("exports", "rendered page count %s != planned %d"
                    % (png.get("page_count"), len(pages)))
            for pg in png.get("pages") or []:
                if pg.get("blank"):
                    err("exports", "rendered page is blank: %s"
                        % pg.get("path"))
    else:
        err("exports", "no export_report.json: render check not run")

    stats = {"pages": len(pages), "content_pages": n_content,
             "backup_pages": len(pages) - n_content,
             "evidence_items": hits + misses, "evidence_hits": hits,
             "qa_items": qa_valid, "total_time_sec": total_sec}
    report = {"status": "pass" if not errors else "fail",
              "errors": errors, "warnings": warnings, "stats": stats}
    write_json(os.path.join(outdir, "check_report.json"), report)
    eprint("[check] status=%s errors=%d warnings=%d stats=%s"
           % (report["status"], len(errors), len(warnings), stats))
    return report


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--export-report", default=None)
    ap.add_argument("--plan-only", action="store_true",
                    help="validate only the plan (schema/constraints/"
                         "narrative/evidence/qa); skip deck and exports")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args(argv)
    plan = read_json(args.plan, default=None)
    if not plan:
        eprint("[check] cannot read plan: %s" % args.plan)
        return 2
    report = check(plan, args.parsed, args.deck_dir, args.export_report,
                   args.outdir, plan_only=args.plan_only)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
