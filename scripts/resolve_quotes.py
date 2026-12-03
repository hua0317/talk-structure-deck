#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Resolve evidence `query` fields into verbatim `quote` + `locator`.

Why: the single most common check_deck failure is a slightly mis-transcribed
evidence quote. Writing a short `query` (a phrase the agent knows occurs in
the source) is far less error-prone than copying a long exact quote. This
script replaces every resolvable query with the exact corpus snippet, so the
deck footer and the evidence map always carry a verbatim, page-located quote.

An evidence item may provide either:
  * `quote` (already verbatim) - kept, and verified; or
  * `query` (short phrase) - resolved to a verbatim snippet + locator.

The original query is preserved in `resolved_from_query` for traceability.

Usage:
  python resolve_quotes.py --plan /app/work/talk_plan.json \
      --parsed /app/work/parsed [--out /app/work/talk_plan.json]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (eprint, norm_ws, read_json, read_text, write_json,
                    resolve_quote)


def load_corpus(parsed_dir):
    corpus = {}
    for fn in sorted(os.listdir(parsed_dir)):
        if fn.startswith("fulltext_") and fn.endswith(".md"):
            corpus[fn] = norm_ws(read_text(os.path.join(parsed_dir, fn),
                                           default=""))
    return corpus


def pick_target(corpus, source_file, materials):
    if source_file:
        for fn in corpus:
            if (fn == source_file or fn.startswith(source_file)
                    or source_file.startswith(os.path.splitext(fn)[0])):
                return corpus[fn]
        for m in materials or ():
            if m.get("rel") == source_file:
                return " ".join(corpus.values())
    return None


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--out", default=None, help="defaults to --plan (in "
                                                "place)")
    args = ap.parse_args(argv)
    plan = read_json(args.plan, default=None)
    if not plan:
        eprint("[resolve] cannot read plan %s" % args.plan)
        return 2
    corpus = load_corpus(args.parsed)
    materials = read_json(os.path.join(args.parsed, "materials.json"),
                          default=[]) or []
    resolved = kept = failed = 0
    for pg in plan.get("pages") or []:
        for ev in pg.get("evidence") or []:
            quote = norm_ws(ev.get("quote", ""))
            query = norm_ws(ev.get("query", ""))
            sf = ev.get("source_file", "")
            if not quote and not query:
                continue
            tgt = pick_target(corpus, sf, materials)
            if quote and tgt and quote in tgt:
                kept += 1
                continue
            if not query:
                failed += 1
                eprint("[resolve] page %s: quote not verbatim and no query "
                       "given -> leave for check_deck to flag"
                       % pg.get("id"))
                continue
            tgt = tgt or " ".join(corpus.values())
            snippet, loc = resolve_quote(tgt, query)
            if snippet is None:
                failed += 1
                eprint("[resolve] page %s: query not found verbatim in %s: "
                       "%r" % (pg.get("id"), sf or "corpus", query[:100]))
                continue
            ev["quote"] = snippet
            if loc and not ev.get("locator"):
                ev["locator"] = loc
            ev["resolved_from_query"] = query
            resolved += 1
    write_json(args.out or args.plan, plan)
    eprint("[resolve] resolved=%d kept=%d failed=%d -> %s"
           % (resolved, kept, failed, args.out or args.plan))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
