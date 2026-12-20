#!/usr/bin/env python3
"""Rank numbered knowledge entries by BM25.

Ranks ENTRIES rather than files, with IDF and length normalisation, so a hit is
already the citable unit the caller needs.

--verdict prefixes the output with `# coverage=<f> hits=<n>`: how much of the query,
weighted by IDF, the TOP hit contains. This script holds no threshold, the caller does.
--docs-json ranks documents from stdin instead of the file corpus and --pairs prints
them as key + body. rank() and tokenize() are corpus-agnostic either way.

Usage: bm25-search.py [-n N] [--json] [--files] [--verdict] <query terms...>
       bm25-search.py --docs-json --pairs [-n N] <query terms...> < docs.json
       bm25-search.py --index-rows <index.md> <query terms...>
       bm25-search.py --pattern <query terms...>
       bm25-search.py --skipped
"""

import json
import math
import os
import re
import sys

# Same resolution knowledge-search.sh uses, so both halves read one corpus, and a
# clone in the repo is not under $HOME.
HOME_DIR = os.environ.get("HARNESS_HOME") or os.path.expanduser("~/.agent-knowledge")
REFS_DIR = os.environ.get("HARNESS_REFS") or os.path.join(HOME_DIR, "references")
ORGS_DIR = os.environ.get("HARNESS_ORGS") or os.path.join(HOME_DIR, "orgs")
ENTRY_RE = re.compile(r"^(\d+)\. ")
# `\[?` because an index row names its file as a markdown link: | [`path`](path) | ...
INDEX_ROW_RE = re.compile(r"\| *\[?\x60([^\x60]+)\x60")
INDEX_LINK_RE = re.compile(r"\x60[^\x60]*\.(?:md|sh|py|json)\x60")
RANKED_PREFIXES = ("learnings-", "playbook-")
# Matched on the ORIGINAL text: lowercasing first kills camel_parts()'s boundary.
TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
CAMEL_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")
K1, B = 1.2, 0.75

# Closed-class words only: "set", "check", "run", "all", "no" and "re" are domain
# terms here, so they are deliberately absent.
STOPWORDS = frozenset("""
a an the this that these those
i we you he she it they them us me him her
my our your his its their
is are was were be been being am
do does did has have had
can could will would shall should may might must cannot
and or but if then than because while when where which who whom whose whether
though although
of in on at to for with from by as into onto about
not never only also very just even still already yet rather too
both each any some such
there here what how why so one
s t
""".split())


def camel_parts(word):
    """Sub-pieces of a camelCase/PascalCase word, or [] if it is not camel.

    A split with a one-character piece is rejected whole, not trimmed: mTLS splits as
    m + TLS, and emitting the long half broadens the query onto every TLS entry.
    """
    sub = CAMEL_RE.findall(word)
    return sub if len(sub) > 1 and all(len(s) > 1 for s in sub) else []


def tokenize(text):
    out = []
    for raw in TOKEN_RE.findall(text):
        pieces = [raw]
        parts = [p for p in re.split(r"[-_]", raw) if p] if ("-" in raw or "_" in raw) else [raw]
        if parts != [raw]:
            # Index identifiers whole AND by part, so either spelling finds them.
            pieces += parts
        for p in parts:
            pieces += camel_parts(p)
        out.extend(w for w in (x.lower() for x in pieces) if w not in STOPWORDS)
    return out


def doc_key(path):
    rel = os.path.relpath(path, HOME_DIR)
    return rel if rel.startswith("orgs/") else os.path.basename(path)


def knowledge_files():
    """[(path, ranked_candidate)] for every on-disk file the search answers for.

    corpus() partitions exactly this list, so `ranked + skipped` is the on-disk set
    by construction rather than by two globs that have to be kept in step.
    """
    out = []
    if os.path.isdir(REFS_DIR):
        for f in sorted(os.listdir(REFS_DIR)):
            if f.endswith(".md"):
                out.append((os.path.join(REFS_DIR, f), f.startswith(RANKED_PREFIXES)))
    if os.path.isdir(ORGS_DIR):
        for org in sorted(os.listdir(ORGS_DIR)):
            d = os.path.join(ORGS_DIR, org)
            if os.path.isdir(d):
                out += [(os.path.join(d, f), True) for f in sorted(os.listdir(d))
                        if f.endswith(".md")]
    return out


def entries(lines):
    """[(number, text)]: an entry runs from its `N. ` line to the next one or to
    the next heading, and its continuation lines are part of it."""
    out = []
    num, buf = None, []
    for line in lines:
        m = ENTRY_RE.match(line)
        if m:
            if num:
                out.append((num, " ".join(buf)))
            num, buf = m.group(1), [line.strip()]
        elif num is None:
            continue
        elif line.startswith("#"):
            out.append((num, " ".join(buf)))
            num, buf = None, []
        elif line.strip():
            buf.append(line.strip())
    if num:
        out.append((num, " ".join(buf)))
    return out


def corpus(skipped=None):
    """Every numbered entry, as (citation, text), continuation lines included.

    Files with no citable entries are collected into `skipped` when a list is
    passed, so the caller can fall back to a text match instead of dropping them.
    """
    docs = []
    for p, candidate in knowledge_files():
        ents = []
        if candidate:
            try:
                with open(p, encoding="utf-8") as fh:
                    ents = entries(fh.readlines())
            except OSError:
                ents = []
        nums = [n for n, _ in ents]
        # A repeated number means a procedural list, not entries: `#N` is ambiguous.
        if not nums or len(set(nums)) != len(nums):
            if skipped is not None:
                skipped.append(p)
            continue
        key = doc_key(p)
        docs += [("%s#%s" % (key, n), t) for n, t in ents]
    return docs


def index_rows(path, query):
    """Curated-index rows scored by how many query terms they own, best first.

    Shares tokenize() with the ranker, so `kube` cannot score against `kubectl`.
    """
    q = list(dict.fromkeys(tokenize(query)))
    if not q:
        return [], 0
    rows = []
    try:
        fh = open(path, encoding="utf-8")
    except OSError:
        return [], len(q)
    with fh:
        for line in fh:
            if not line.startswith("| "):
                continue
            mm = INDEX_ROW_RE.match(line)
            if not mm:
                continue
            # Score the row's OWN name and prose, never its LINK columns: a row that
            # merely links to learnings-terraform.md must not score on "terraform".
            own = mm.group(1)
            rest = INDEX_LINK_RE.sub(" ", line[mm.end():])
            toks = set(tokenize(own + " " + rest))
            hits = sum(1 for t in q if t in toks)
            if hits:
                rows.append((hits, own))
    rows.sort(key=lambda r: (-r[0], r[1]))
    return rows, len(q)


def json_docs(fh):
    """[(key, text)] from a `bd memories --json` payload on stdin.

    Tolerates both shapes bd emits, a {key: body} object and a list of {key, content}
    records, and returns None on a payload that will not parse, so an unreadable hive
    stays distinguishable from one that held no match.
    """
    try:
        d = json.load(fh)
    except Exception:
        return None
    items = d.items() if isinstance(d, dict) else [(m.get("key"), m.get("content", "")) for m in d]
    return [(k, " ".join(str(v).split())) for k, v in items if k]


class Ranked(list):
    """Hits, plus `coverage`: the share of the query the TOP hit actually answers.

    A list subclass, not a (hits, coverage) tuple: callers index and iterate it directly.
    """

    coverage = 0.0


def rank(query, docs, limit):
    q = [t for t in tokenize(query) if t]
    if not q or not docs:
        return Ranked()
    toks = [tokenize(text) for _, text in docs]
    lens = [len(t) for t in toks]
    avg = sum(lens) / float(len(lens))
    tfs = []
    df = {}
    for t in toks:
        counts = {}
        for w in t:
            counts[w] = counts.get(w, 0) + 1
        tfs.append(counts)
        for w in counts:
            df[w] = df.get(w, 0) + 1
    n = len(docs)
    idf = {}
    for w in set(q):
        d = df.get(w, 0)
        idf[w] = math.log(1 + (n - d + 0.5) / (d + 0.5))
    scored = []
    for i, counts in enumerate(tfs):
        s = 0.0
        for w in q:
            f = counts.get(w, 0)
            if not f:
                continue
            s += idf[w] * (f * (K1 + 1)) / (f + K1 * (1 - B + B * lens[i] / avg))
        if s > 0:
            scored.append((s, docs[i][0], docs[i][1], i))
    scored.sort(key=lambda r: (-r[0], r[1]))
    top = scored[:limit]
    out = Ranked((s, cite, text) for s, cite, text, _ in top)
    if top:
        # Weighted by IDF: matching the two cheapest terms of five is not coverage.
        counts = tfs[top[0][3]]
        total = sum(idf[w] for w in set(q))
        if total:
            out.coverage = sum(idf[w] for w in set(q) if counts.get(w)) / total
    return out


def main():
    args = sys.argv[1:]
    limit, as_json, by_file, docs_json, pairs = 12, False, False, False, False
    list_skipped = verdict = as_pattern = False
    index_path = None
    rest = []
    while args:
        a = args.pop(0)
        if a == "-n" and args:
            limit = int(args.pop(0))
        elif a == "--json":
            as_json = True
        elif a == "--files":
            by_file = True
        elif a == "--docs-json":
            docs_json = True
        elif a == "--pairs":
            pairs = True
        elif a == "--pattern":
            as_pattern = True
        elif a == "--index-rows" and args:
            index_path = args.pop(0)
        elif a == "--skipped":
            list_skipped = True
        elif a == "--verdict":
            verdict = True
        else:
            rest.append(a)
    if list_skipped:
        sk = []
        corpus(sk)
        print("\n".join(sk))
        return 0
    if not rest:
        print("\n".join(__doc__.strip().splitlines()[-5:]), file=sys.stderr)
        return 2
    if as_pattern:
        toks = list(dict.fromkeys(tokenize(" ".join(rest))))
        if not toks:
            return 1
        print("|".join(toks))
        return 0
    if index_path:
        rows, nq = index_rows(index_path, " ".join(rest))
        best = rows[0][0] if rows else 0
        shown = [f for h, f in rows[:8] if h == best or h >= 2]
        for h, f in rows[:8]:
            if f in shown:
                print("  %d/%d terms  %s" % (h, nq, f))
        rest_rows = [f for _h, f in rows if f not in shown]
        if rest_rows:
            print("  also matching 1+ terms: %s" % ", ".join(rest_rows))
        return 0
    bodies = {}
    if docs_json:
        docs = json_docs(sys.stdin)
        if docs is None:
            print("(bd memories unreadable)")
            return 0
        # A bd key is searchable, so index it with the body; display shows body alone.
        bodies = dict(docs)
        docs = [(k, k + " " + b) for k, b in docs]
    else:
        docs = corpus()
    hits = rank(" ".join(rest), docs, len(docs) if (by_file or pairs) else limit)
    matched = len(hits)
    if verdict:
        print("# coverage=%.3f hits=%d" % (hits.coverage, min(matched, limit)))
    if pairs:
        if not hits:
            print("(no matches in bd memories)")
            return 0
        for _s, key, text in hits[:limit]:
            text = bodies.get(key, text)
            print("  %s" % key)
            print("    %s" % (text[:320] + ("…" if len(text) > 320 else "")))
        if matched > limit:
            print()
            print("  ... %d more matches not shown, narrow the query or use: bd memories <keyword>"
                  % (matched - limit))
        return 0
    if by_file:
        hits = hits[:200]
        best = {}
        for s, cite, _ in hits:
            f = cite.split("#", 1)[0]
            if s > best.get(f, 0):
                best[f] = s
        hits = [(s, f, "") for f, s in sorted(best.items(), key=lambda kv: -kv[1])][:limit]
    if as_json:
        print(json.dumps([{"score": round(s, 3), "cite": c, "text": t} for s, c, t in hits]))
        return 0
    if not hits:
        print("(no matches)")
        return 0
    for s, cite, text in hits:
        text = bodies.get(cite, text)
        # Strip the entry number by PATTERN: a --docs-json key carries no "#" to split.
        body = ENTRY_RE.sub("", text, count=1).strip() if text else ""
        print("%-42s %s" % (cite, body[:150]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
