#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Evidence locator helper - find verbatim quote candidates in the corpus.

The top cause of check_deck failures is a non-verbatim evidence quote.
Use this BEFORE writing talk_plan.json:

  # search candidates: returns verbatim snippets + page locators
  python3 find_quote.py --parsed /app/work/parsed --query "staged dialysis"

  # verify a quote you plan to use (exit 0 = verbatim hit)
  python3 find_quote.py --parsed /app/work/parsed --verify "exact text"

Matching is whitespace-normalized; snippets are printed exactly as they
appear in the source (single-line, whitespace collapsed), ready to paste
into evidence.quote. Page locators come from <!-- pN --> markers.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import eprint, norm_ws, read_text

PAGE_MARK = re.compile(r"<!--\s*p(\d+)\s*-->")


def load_pages(parsed_dir):
    """Return list of (fulltext_name, page_no, raw_text, norm_text)."""
    out = []
    for fn in sorted(os.listdir(parsed_dir)):
        if not (fn.startswith("fulltext_") and fn.endswith(".md")):
            continue
        page = 1
        buf = []
        for line in read_text(os.path.join(parsed_dir, fn),
                              default="").splitlines():
            m = PAGE_MARK.match(line)
            if m:
                if buf:
                    out.append((fn, page, "\n".join(buf)))
                page = int(m.group(1))
                buf = []
            else:
                buf.append(line)
        if buf:
            out.append((fn, page, "\n".join(buf)))
    return [(fn, pg, raw, norm_ws(raw)) for fn, pg, raw in out]


def search(parsed_dir, query, n, window=220):
    q = norm_ws(query).lower()
    hits = []
    for fn, pg, raw, norm in load_pages(parsed_dir):
        low = norm.lower()
        start = 0
        while True:
            i = low.find(q, start)
            if i < 0:
                break
            a = max(0, i - window // 2)
            b = min(len(norm), i + len(q) + window // 2)
            hits.append({"source_file": fn, "locator": "p%d" % pg,
                         "snippet": norm[a:b]})
            start = i + len(q)
            if len(hits) >= n * 3:
                break
        if len(hits) >= n * 3:
            break
    # rank: prefer hits where the query sits mid-snippet (more context)
    seen, uniq = set(), []
    for h in hits:
        if h["snippet"] not in seen:
            seen.add(h["snippet"])
            uniq.append(h)
    return uniq[:n]


def verify(parsed_dir, quote):
    q = norm_ws(quote)
    for fn, pg, raw, norm in load_pages(parsed_dir):
        if q in norm:
            print("HIT %s p%d" % (fn, pg))
            return 0
    eprint("MISS: quote not found verbatim in any parsed source")
    return 1


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parsed", required=True)
    ap.add_argument("--query", default=None)
    ap.add_argument("--verify", default=None)
    ap.add_argument("--n", type=int, default=5)
    args = ap.parse_args(argv)
    if args.verify:
        return verify(args.parsed, args.verify)
    if not args.query:
        eprint("usage: --query TEXT | --verify EXACT_QUOTE")
        return 2
    hits = search(args.parsed, args.query, args.n)
    if not hits:
        eprint("no hits for: %s" % args.query)
        return 1
    for h in hits:
        print("[%s %s] %s" % (h["source_file"], h["locator"],
                              h["snippet"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
