#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic regression suite for the talk-structure-deck skill.

Builds a miniature case (source text with captions + numbers, constraints),
runs the real build/check pipeline, and asserts:

* positive: a compliant plan passes every check group except 'exports'
  when no office renderer exists on this machine (export success is
  asserted separately when soffice IS available);
* negatives: 14 planted defects are each caught by the intended group;
* template path: a deck built in scratch mode is then used as the
  template for a second build (clone/adapt path keeps master/theme and
  slide size).

Exit 0 when all assertions hold. Stdlib only.
"""
import copy
import os
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, write_json, write_text
import build_deck
import check_deck

PAPER = """<!-- p1 -->
DeepPurify: scalable purification of membrane proteins
We study the purification of membrane proteins at preparative scale.
<!-- p2 -->
Existing methods lose 60 percent of target protein during detergent
exchange. The core problem is micelle instability below the critical
micelle concentration.
<!-- p3 -->
We introduce a staged dialysis protocol with 42 buffer transitions.
Figure 1. Overview of the staged dialysis workflow.
<!-- p4 -->
Yield rises from 3.5 to 18.2 milligram per liter across three
independent preparations. Table 1. Yield comparison across methods.
<!-- p5 -->
The protocol is limited to proteins stable in dodecyl maltoside and
requires 16 hours of dialysis.
"""

FAILURES = []


def record(name, ok, detail=""):
    eprint("[selfcheck] %-38s %s %s" % (name, "PASS" if ok else "FAIL",
                                        detail))
    if not ok:
        FAILURES.append(name)


def make_fixture(root):
    parsed = os.path.join(root, "parsed")
    os.makedirs(parsed)
    write_text(os.path.join(parsed, "fulltext_1.md"), PAPER)
    write_json(os.path.join(parsed, "materials.json"), [
        {"path": "paper.pdf", "rel": "paper.pdf", "ext": ".pdf",
         "role": "source_material", "size": 1000}])
    write_json(os.path.join(parsed, "captions.json"), {
        "fulltext_1.md": [
            {"label": "Figure 1", "page": 3,
             "text": "Figure 1. Overview of the staged dialysis workflow."},
            {"label": "Table 1", "page": 4,
             "text": "Table 1. Yield comparison across methods."}]})
    write_json(os.path.join(parsed, "template_info.json"), [])
    write_json(os.path.join(parsed, "constraints.json"),
               {"audience": "thesis committee", "duration_min": 10,
                "slide_count": 5, "language": "en"})
    return parsed


def good_plan():
    ev = lambda q: [{"source_file": "fulltext_1.md", "locator": "p2",
                     "quote": q, "strength": "established"}]
    return {
        "case_id": "selfcheck",
        "goal": "Convince the thesis committee that the staged dialysis "
                "method is ready for preparative scale.",
        "report_type": "defense",
        "audience": {"profile": "thesis committee",
                     "prior_knowledge": "protein chemistry basics",
                     "concerns": ["yield validity", "generality"],
                     "terminology_scope": "standard biochemistry"},
        "constraints": {"duration_min": 10, "slide_count": 5,
                        "language": "en",
                        "slide_count_includes_backup": False},
        "template_path": None,
        "pages": [
            {"id": "p01", "role": "title", "title": "DeepPurify",
             "claim": "", "body": [], "figure_refs": [],
             "evidence": [], "time_sec": 30,
             "notes": "Introduce yourself and the talk scope in one "
                      "sentence; do not read the title aloud."},
            {"id": "p02", "role": "problem",
             "title": "Problem",
             "claim": "Detergent exchange loses most of the target "
                      "protein.",
             "body": ["Micelle instability below the critical micelle "
                      "concentration drives the loss."],
             "figure_refs": [],
             "evidence": ev("Existing methods lose 60 percent of target "
                            "protein during detergent exchange"),
             "time_sec": 120,
             "notes": "Frame the loss as the bottleneck; pause after the "
                      "number and let it land before the mechanism."},
            {"id": "p03", "role": "method",
             "title": "Method",
             "claim": "A staged dialysis protocol keeps micelles intact.",
             "body": ["42 buffer transitions keep the detergent above "
                      "its critical concentration."],
             "figure_refs": ["Figure 1"],
             "evidence": ev("We introduce a staged dialysis protocol "
                            "with 42 buffer transitions"),
             "time_sec": 180,
             "notes": "Walk the workflow left to right; emphasize that "
                      "each transition is gentle, then show Figure 1."},
            {"id": "p04", "role": "result",
             "title": "Results",
             "claim": "Yield rises more than fivefold across independent "
                      "preparations.",
             "body": ["From 3.5 to 18.2 milligram per liter across three "
                      "independent preparations."],
             "figure_refs": ["Table 1"],
             "evidence": ev("Yield rises from 3.5 to 18.2 milligram per "
                            "liter across three independent preparations"),
             "time_sec": 180,
             "notes": "State the absolute numbers first, then the fold "
                      "change; point at Table 1 for the comparison."},
            {"id": "p05", "role": "conclusion",
             "title": "Conclusion",
             "claim": "The protocol is preparative-ready within a known "
                      "stability window.",
             "body": ["Limited to proteins stable in dodecyl maltoside."],
             "figure_refs": [],
             "evidence": ev("The protocol is limited to proteins stable "
                            "in dodecyl maltoside"),
             "time_sec": 90,
             "notes": "Close on the boundary statement; invite questions "
                      "on scope rather than on numbers."}],
        "qa": [
            {"question": "Why does the protocol need 42 transitions?",
             "answer_points": ["Keeps detergent above the critical "
                               "micelle concentration throughout"],
             "slide_ref": "p03"},
            {"question": "Is the yield gain significant with n=3?",
             "answer_points": ["Effect size is fivefold; larger batches "
                               "are planned"], "slide_ref": "p04"},
            {"question": "Does the method generalize to unstable "
                         "proteins?",
             "answer_points": ["No - limited to dodecyl-maltoside-stable "
                               "proteins"], "slide_ref": "p05"}],
        "uncertainties": []}


def run_check(plan, parsed, root, name, export_report=None):
    deck_dir = os.path.join(root, "deck_%s" % name)
    build_deck.build(plan, parsed, deck_dir)
    out = os.path.join(root, "check_%s" % name)
    return check_deck.check(plan, parsed, deck_dir, export_report, out), \
        deck_dir


def groups(report):
    return sorted(set(e["group"] for e in report["errors"]))


def main():
    root = tempfile.mkdtemp(prefix="talk_selfcheck_")
    parsed = make_fixture(root)

    # ---------- positive ----------
    rep, deck_dir = run_check(good_plan(), parsed, root, "pos")
    non_export = [e for e in rep["errors"] if e["group"] != "exports"]
    record("positive: compliant plan passes (mod exports)",
           not non_export, str(non_export[:2]))
    record("positive: exports group flagged without renderer",
           all(e["group"] == "exports" for e in rep["errors"]))
    # repeat-run consistency fingerprint
    rep2, _ = run_check(good_plan(), parsed, root, "pos2")
    record("repeat-run: identical stats fingerprint",
           rep["stats"] == rep2["stats"],
           "%s vs %s" % (rep["stats"], rep2["stats"]))

    # ---------- negatives ----------
    def mutant(fn):
        plan = good_plan()
        fn(plan)
        return plan

    cases = []

    def add(name, fn, group, needle):
        cases.append((name, fn, group, needle))

    add("neg: quote not in corpus",
        lambda p: p["pages"][1]["evidence"].__setitem__(
            0, {"source_file": "fulltext_1.md", "locator": "p2",
                "quote": "we lose ninety percent of everything"}),
        "evidence", "NOT found")
    add("neg: figure ref unknown",
        lambda p: p["pages"][2]["figure_refs"].append("Figure 9"),
        "evidence", "not in caption inventory")
    add("neg: number not in corpus",
        lambda p: p["pages"][3]["body"].append("purity reaches 99.9 "
                                               "percent"),
        "evidence", "99.9")
    add("neg: slide count mismatch",
        lambda p: p["pages"].pop(),
        "constraints", "slide count mismatch")
    add("neg: time budget mismatch",
        lambda p: p["pages"][2].__setitem__("time_sec", 600),
        "constraints", "time budget")
    add("neg: missing notes",
        lambda p: p["pages"][2].__setitem__("notes", ""),
        "narrative", "notes")
    add("neg: notes duplicate body",
        lambda p: p["pages"][3].__setitem__(
            "notes", " ".join(p["pages"][3]["body"])),
        "narrative", "identical")
    add("neg: missing claim",
        lambda p: p["pages"][2].__setitem__("claim", ""),
        "narrative", "claim")
    add("neg: storyline out of order",
        lambda p: p["pages"].__setitem__(1, p["pages"][1]) or
        p["pages"][1].__setitem__("role", "result"),
        "narrative", "")
    add("neg: too few qa items",
        lambda p: p.__setitem__("qa", p["qa"][:1]),
        "qa", "fewer than 3")
    add("neg: illegal role",
        lambda p: p["pages"][1].__setitem__("role", "intro"),
        "schema", "role")
    add("neg: empty goal",
        lambda p: p.__setitem__("goal", ""),
        "schema", "goal")
    add("neg: preliminary without marker",
        lambda p: p["pages"][3]["evidence"][0].__setitem__(
            "strength", "preliminary"),
        "evidence", "strength mismatch")
    add("neg: symbol loss char on slide",
        lambda p: p["pages"][1].__setitem__("title",
                                            "Problem � garbled text"),
        "deck", "U+FFFD")

    for name, fn, grp, needle in cases:
        plan = mutant(fn)
        rep, _ = run_check(plan, parsed, root,
                           name.split(":")[0].replace("neg", "n"))
        ok = any(e["group"] == grp and (not needle or needle in e["msg"])
                 for e in rep["errors"])
        record(name, ok, "groups=%s" % groups(rep))

    # neg: deck slide deleted -> deck group
    rep, dd = run_check(good_plan(), parsed, root, "del")
    deck = os.path.join(dd, "deck.pptx")
    zin = zipfile.ZipFile(deck)
    data = {n: zin.read(n) for n in zin.namelist()
            if n != "ppt/slides/slide2.xml"}
    zin.close()
    with zipfile.ZipFile(deck, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in data.items():
            z.writestr(n, b)
    rep = check_deck.check(good_plan(), parsed, dd, None,
                           os.path.join(root, "check_del2"))
    record("neg: slide removed from deck",
           any(e["group"] == "deck" for e in rep["errors"]),
           "groups=%s" % groups(rep))

    # ---------- template clone path ----------
    plan2 = good_plan()
    plan2["template_path"] = deck  # reuse scratch deck as template
    parsed2 = os.path.join(root, "parsed2")
    shutil.copytree(parsed, parsed2)
    write_json(os.path.join(parsed2, "template_info.json"), [{
        "file": "deck.pptx", "path": deck, "ok": True,
        "slide_size_emu": [12192000, 6858000],
        "slide_count": 5, "layout_count": 1,
        "layouts": [{"part": "ppt/slideLayouts/slideLayout1.xml",
                     "name": "Blank"}],
        "has_notes_master": True,
        "theme_fonts": {}, "theme_colors": []}])
    deck2 = os.path.join(root, "deck_clone")
    build_deck.build(plan2, parsed2, deck2)
    change = __import__("common").read_json(
        os.path.join(deck2, "change_records.json"), default={})
    record("template clone: adapt mode recorded",
           change.get("mode") == "deck_adapt", str(change.get("mode")))
    rep = check_deck.check(plan2, parsed2, deck2, None,
                           os.path.join(root, "check_clone"))
    non_export = [e for e in rep["errors"] if e["group"] != "exports"]
    record("template clone: rebuilt deck passes (mod exports)",
           not non_export, str(non_export[:2]))

    # ---------- extract digest ----------
    import extract_case
    import json as _json
    caps_fx = _json.load(open(os.path.join(parsed, "captions.json"),
                              encoding="utf-8"))
    digest = extract_case.build_digest(
        [{"file": "paper.pdf",
          "fulltext": os.path.join(parsed, "fulltext_1.md")}], caps_fx)
    record("extract: digest has opening, sections and captions",
           "staged dialysis" in digest and "## captions" in digest
           and "Figure 1" in digest, str(len(digest)))

    # ---------- plan-only gate ----------
    rep = check_deck.check(good_plan(), parsed, deck_dir, None,
                           os.path.join(root, "check_planonly"),
                           plan_only=True)
    record("plan-only: compliant plan passes", rep["status"] == "pass",
           rep["status"])
    bad = good_plan()
    bad["pages"][1]["evidence"][0]["quote"] = "not in the corpus at all"
    rep = check_deck.check(bad, parsed, deck_dir, None,
                           os.path.join(root, "check_planonly2"),
                           plan_only=True)
    record("plan-only: bad quote caught before build",
           rep["status"] == "fail" and any(
               e["group"] == "evidence" for e in rep["errors"]),
           rep["status"])

    # ---------- query-based evidence + content quality ----------
    qp = good_plan()
    for pg in qp["pages"]:
        if pg["id"] == "p02":
            pg["evidence"][0] = {"source_file": "fulltext_1.md",
                                 "query": "staged dialysis protocol",
                                 "strength": "established"}
    rep, _ = run_check(qp, parsed, root, "query")
    non_export = [e for e in rep["errors"] if e["group"] != "exports"]
    record("evidence: query resolved to verbatim quote", not non_export,
           str(non_export[:1]))
    qbad = good_plan()
    qbad["pages"][2]["evidence"][0] = {"source_file": "fulltext_1.md",
                                       "query": "totally absent phrase",
                                       "strength": "established"}
    rep, _ = run_check(qbad, parsed, root, "querybad")
    record("evidence: unresolvable query caught",
           any(e["group"] == "evidence" for e in rep["errors"]),
           str(groups(rep)))

    # content-quality warnings (guide the agent, do not fail the gate)
    cw = good_plan()
    cw["pages"][2]["notes"] = "This page is about the method."
    rep, _ = run_check(cw, parsed, root, "contentwarn")
    record("content: notes without delivery verb flagged",
           any("delivery verb" in w["msg"] for w in rep["warnings"]),
           "warnings=%d" % len(rep["warnings"]))

    # ---------- build_result auto-fill (self-contained result.json) -----
    import build_result
    wdir = os.path.join(root, "wrk")
    write_json(os.path.join(wdir, "parsed", "materials.json"), [
        {"rel": "paper.pdf", "path": "paper.pdf", "ext": ".pdf",
         "role": "source_material"}])
    write_json(os.path.join(wdir, "deck", "evidence_map.json"),
               {"pages": [{"page_id": "p02", "claim": "x",
                           "evidence": [{"source_file": "fulltext_1.md",
                                         "locator": "p2",
                                         "quote": "staged dialysis",
                                         "strength": "established"}]}],
                "qa": []})
    write_json(os.path.join(wdir, "deck", "change_records.json"),
               {"mode": "scratch_default", "template": None,
                "fonts": {"latin": "Noto Sans"}})
    write_json(os.path.join(wdir, "check", "check_report.json"),
               {"status": "pass", "errors": []})
    answers, auto = build_result._autofill({}, wdir)
    record("result: sources/evidence/change_log auto-filled",
           bool(answers.get("sources")) and bool(answers.get("evidence"))
           and bool(answers.get("change_log")),
           str(sorted(auto)))
    record("result: status derived as success on gate pass",
           answers.get("status") == "success",
           str(answers.get("status")))

    # ---------- find_quote helper ----------
    import find_quote
    hits = find_quote.search(parsed, "staged dialysis", 3)
    record("find_quote: search returns verbatim candidate",
           bool(hits) and "staged dialysis protocol" in hits[0]["snippet"],
           str(len(hits)))
    record("find_quote: verify hit / miss",
           find_quote.verify(parsed, "We introduce a staged dialysis "
                             "protocol with 42 buffer transitions") == 0
           and find_quote.verify(parsed, "definitely not in corpus") == 1)

    # export chain: only asserted when a renderer exists
    import export_deck
    if export_deck.find_soffice():
        r = export_deck.export(os.path.join(deck_dir, "deck.pptx"),
                               deck_dir, ["pdf", "png"], 120)
        record("export: pdf+png with renderer",
               r["exports"]["pdf"]["success"]
               and r["exports"]["png"]["success"])
    else:
        eprint("[selfcheck] no office renderer on this machine; export "
               "chain recorded as untested here")

    shutil.rmtree(root, ignore_errors=True)
    if FAILURES:
        eprint("[selfcheck] %d FAILURES: %s" % (len(FAILURES), FAILURES))
        return 1
    eprint("[selfcheck] all green")
    return 0


if __name__ == "__main__":
    sys.exit(main())
