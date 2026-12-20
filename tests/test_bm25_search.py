#!/usr/bin/env python3
"""Regression gate for agent-knowledge/scripts/bm25-search.py.

Every test here encodes behaviour that a real bug violated or would violate.
Each one is provable by mutating a copy of the module, so a green run is
evidence rather than decoration.

The module under test is selected by BM25_PATH so this suite can be pointed at a
frozen copy or at the live script:

    python3 tests/test_bm25_search.py
    BM25_PATH=/tmp/bm25-mutant.py python3 tests/test_bm25_search.py

Corpus-backed tests build a throwaway knowledge tree, never the real one, so
ranking assertions stay deterministic.
"""

import glob
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BM25_PATH = os.environ.get("BM25_PATH") or os.path.join(
    HERE, os.pardir, "agent-knowledge", "scripts", "bm25-search.py")
# The repo's own knowledge tree, used by the real-corpus enumeration check.
REPO_HOME = os.path.join(HERE, os.pardir, "agent-knowledge")
# The script reads all three, so pointing only HARNESS_HOME at a fixture would
# leave an inherited HARNESS_REFS aimed at the real corpus.
HOME_VARS = ("HARNESS_HOME", "HARNESS_REFS", "HARNESS_ORGS")


def home_env(base, env=None):
    """Environment with the whole knowledge tree rooted at `base`."""
    env = dict(os.environ if env is None else env)
    env["HARNESS_HOME"] = base
    env["HARNESS_REFS"] = os.path.join(base, "references")
    env["HARNESS_ORGS"] = os.path.join(base, "orgs")
    return env


def load_module(path):
    """Import by path: the filename has a hyphen, so no plain import works."""
    spec = importlib.util.spec_from_file_location("bm25_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bm25 = load_module(BM25_PATH)


def run_cli(args, stdin="", home=None):
    """Invoke the script as the shell caller does. Returns (rc, out, err)."""
    env = home_env(home) if home else dict(os.environ)
    p = subprocess.run([sys.executable, BM25_PATH] + args,
                       input=stdin, env=env, capture_output=True, text=True,
                       timeout=30)
    return p.returncode, p.stdout, p.stderr


def cites(hits):
    return [cite for _score, cite, _text in hits]


class SkippedFiles(unittest.TestCase):
    """The worst shipped bug of this kind: two files had repeating list numbers,
    so they were dropped from the corpus and vanished from every search for days
    with nothing saying so. Dropping is correct (`#N` would be ambiguous);
    dropping SILENTLY is the bug."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="bm25-home-")
        refs = os.path.join(self.home, "references")
        os.makedirs(refs)
        # Repeating entry numbers: a procedural list, not citable entries.
        with open(os.path.join(refs, "learnings-dup.md"), "w") as fh:
            fh.write("1. First step mentions zebrafish\n1. Second step\n")
        with open(os.path.join(refs, "learnings-good.md"), "w") as fh:
            fh.write("1. Good entry about okapi\n2. Another entry\n")

    def test_duplicate_entry_numbers_are_reported_not_silently_dropped(self):
        rc, out, _ = run_cli(["--skipped"], home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("learnings-dup.md", out)
        self.assertNotIn("learnings-good.md", out)

    def test_skipped_file_is_absent_from_ranking(self):
        # The other half of the contract: the file really is out of the ranked
        # corpus, which is exactly why --skipped has to report it.
        rc, out, _ = run_cli(["zebrafish"], home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("(no matches)", out)
        rc, out, _ = run_cli(["okapi"], home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("learnings-good.md#1", out)


class RankContract(unittest.TestCase):

    def test_empty_query_and_empty_corpus_return_empty_list(self):
        docs = [("a", "alpha beta"), ("b", "gamma delta")]
        self.assertEqual(bm25.rank("", docs, 10), [])
        self.assertEqual(bm25.rank("   ", docs, 10), [])
        # Punctuation only: tokenizes to nothing, must not divide by zero.
        self.assertEqual(bm25.rank("#!?", docs, 10), [])
        self.assertEqual(bm25.rank("alpha", [], 10), [])
        # Only the empty-CORPUS half is independently provable: with an empty
        # query the scoring loop produces nothing anyway, so deleting `not q`
        # leaves no observable difference. Do not try to strengthen that half.

    def test_ties_are_broken_deterministically_regardless_of_input_order(self):
        # Identical bodies, so score cannot separate them. The order must come
        # from the citation, not from however the corpus happened to be built.
        docs = [("k%d" % i, "same body text") for i in range(1, 6)]
        forward = cites(bm25.rank("same body", docs, 10))
        reverse = cites(bm25.rank("same body", list(reversed(docs)), 10))
        self.assertEqual(forward, reverse)
        self.assertEqual(forward, sorted(forward))
        for _ in range(5):
            self.assertEqual(cites(bm25.rank("same body", docs, 10)), forward)

    def test_rare_term_outranks_common_term(self):
        # Both candidates are the same length with one query hit each, so only
        # IDF can separate them. The common doc sorts first alphabetically, so
        # losing IDF flips the result rather than merely blurring it.
        docs = [("a_common_doc", "widget common"), ("z_rare_doc", "widget rare")]
        docs += [("f%02d" % i, "widget common") for i in range(10)]
        hits = bm25.rank("rare common", docs, 10)
        self.assertEqual(hits[0][1], "z_rare_doc")

    def test_short_document_outranks_long_one_with_the_same_single_hit(self):
        # Length normalisation. Same single hit, wildly different length; the
        # long doc sorts first alphabetically so a missing B flips the order.
        long_body = "needle " + " ".join("filler%d" % i for i in range(60))
        docs = [("a_long_doc", long_body), ("z_short_doc", "needle brief")]
        docs += [("f%02d" % i, "unrelated body text here") for i in range(8)]
        hits = bm25.rank("needle", docs, 10)
        self.assertEqual(hits[0][1], "z_short_doc")

    def test_term_in_every_document_scores_near_zero(self):
        # A term in every doc carries no information. It must not be allowed to
        # rank anything: this is what made the pre-BM25 match-count path put the
        # two largest files on top of unrelated queries.
        docs = [("d%02d" % i, "universal alpha%d beta%d" % (i, i))
                for i in range(12)]
        hits = bm25.rank("universal", docs, 20)
        self.assertEqual(len(hits), 12)
        self.assertLess(max(s for s, _, _ in hits), 0.1)
        # A discriminating term over the same corpus must score far higher,
        # so the bound above is not just an artefact of the fixture's scale.
        better = bm25.rank("alpha3", docs, 20)
        self.assertGreater(better[0][0], 1.0)

    def test_tokenize_keeps_whole_token_and_its_parts(self):
        # A query for either spelling has to find the entry.
        for whole, parts in (("kube-dns", ["kube", "dns"]),
                             ("force_ssl", ["force", "ssl"])):
            toks = bm25.tokenize(whole)
            self.assertIn(whole, toks)
            for p in parts:
                self.assertIn(p, toks)
        self.assertEqual(bm25.tokenize("Plain"), ["plain"])


class DocsJson(unittest.TestCase):

    MEMORIES = {
        "harness/bm25-tests/zebra-key": "body text that never says the animal",
        "k8s/lesson/other": "something entirely unrelated",
    }

    def test_key_is_indexed_alongside_the_body(self):
        # A bd key IS the searchable part of a memory. This regressed once:
        # queries matching only the key returned nothing.
        rc, out, _ = run_cli(["--docs-json", "--pairs", "zebra"],
                             stdin=json.dumps(self.MEMORIES))
        self.assertEqual(rc, 0)
        self.assertIn("harness/bm25-tests/zebra-key", out)

    def test_malformed_stdin_is_distinct_from_a_clean_no_match(self):
        rc, out, _ = run_cli(["--docs-json", "--pairs", "zebra"],
                             stdin="not json {{{")
        self.assertEqual(rc, 0)
        self.assertIn("(bd memories unreadable)", out)
        self.assertNotIn("no matches", out)

        rc, out, _ = run_cli(["--docs-json", "--pairs", "aardvark"],
                             stdin=json.dumps(self.MEMORIES))
        self.assertEqual(rc, 0)
        self.assertIn("(no matches in bd memories)", out)
        self.assertNotIn("unreadable", out)

    def test_docs_json_without_pairs_does_not_raise(self):
        # bd keys carry no '#', which the default print path assumes.
        rc, out, err = run_cli(["--docs-json", "zebra"],
                               stdin=json.dumps(self.MEMORIES))
        self.assertNotIn("Traceback", err)
        self.assertEqual(rc, 0, "stderr was:\n%s" % err)


class MultiLineEntries(unittest.TestCase):
    """The corpus indexed only the line ENTRY_RE matched, so every continuation
    line of a multi-line entry was dropped, losing the most specific text of
    every wrapped entry. Measured against a real corpus before the fix, and
    reproduced live by a phrase occurring exactly once inside a sub-item of a
    multi-line entry, which the search ranked everything else above. Planted
    here so the assertion stays deterministic while the real corpus is edited."""

    BODY = ("1. **A short entry.**\n"
            "\n"
            "180. **Rolling out a change without shipping junk.**\n"
            "    1. **PIN THE BOUNDARY EMPIRICALLY.** Do not trust the stated time.\n"
            "    3. Compute `traversal share = waypoint logs over sidecar logs`.\n"
            "\n"
            "## A later heading\n"
            "\n"
            "Loose prose under the heading mentions wombat.\n")

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="bm25-home-")
        refs = os.path.join(self.home, "references")
        os.makedirs(refs)
        with open(os.path.join(refs, "learnings-probe.md"), "w") as fh:
            fh.write(self.BODY)

    def test_text_from_a_continuation_line_finds_the_entry(self):
        rc, out, _ = run_cli(["traversal", "share"], home=self.home)
        self.assertEqual(rc, 0)
        self.assertIn("learnings-probe.md#180", out)
        self.assertNotIn("(no matches)", out)

    def test_continuation_text_is_cited_under_the_parent_entry_number(self):
        # Not as its own `#1`/`#3`: the sub-item numbers must not become citations.
        docs = dict(bm25.entries(self.BODY.splitlines(True)))
        self.assertIn("pin the boundary", docs["180"].lower())
        self.assertIn("traversal share", docs["180"])
        self.assertNotIn("traversal share", docs["1"])

    def test_a_heading_ends_the_entry(self):
        # Without this bound an entry absorbs every later section of the file.
        docs = dict(bm25.entries(self.BODY.splitlines(True)))
        self.assertNotIn("wombat", docs["180"])
        rc, out, _ = run_cli(["wombat"], home=self.home)
        self.assertIn("(no matches)", out)


class IndexRouter(unittest.TestCase):
    """The router was a second tokenizer: substring matching with no stopwords.
    `which clusters do we have and what are the kube contexts` ranked a learnings
    file first, scoring `which do we and what are the` plus `kube` as a substring
    of `kubectl`, and cut the one row that actually matched `clusters`."""

    # Both row spellings the index uses: a bare backticked name, and the
    # markdown-linked form the published index actually writes.
    ROWS = ("| `learnings-agent-workflow.md` | dispatch | which do we and what are "
            "the kubectl runbook rows |\n"
            "| [`orgs/org-a/clusters.md`](orgs/org-a/clusters.md) | cluster registry, "
            "kube contexts | see `learnings-terraform.md` |\n")

    def setUp(self):
        self.idx = tempfile.mkstemp(prefix="bm25-idx-", suffix=".md")[1]
        with open(self.idx, "w") as fh:
            fh.write(self.ROWS)

    QUERY = "which clusters do we have and what are the kube contexts"

    def test_stopwords_and_word_boundaries_decide_the_router(self):
        rows, nq = bm25.index_rows(self.idx, self.QUERY)
        # Three content terms survive, not eleven: the denominator is the claim.
        self.assertEqual(nq, 3)
        self.assertEqual(rows[0][1], "orgs/org-a/clusters.md")
        self.assertEqual(rows[0][0], 3)
        self.assertNotIn("learnings-agent-workflow.md", [f for _h, f in rows])

    def test_rows_below_the_cut_are_listed_not_dropped(self):
        rows = ("| `learnings-a.md` | helm chart dependency |\n"
                "| `learnings-b.md` | helm |\n")
        with open(self.idx, "w") as fh:
            fh.write(rows)
        rc, out, _ = run_cli(["--index-rows", self.idx, "helm", "chart", "dependency"])
        self.assertEqual(rc, 0)
        self.assertIn("3/3 terms  learnings-a.md", out)
        self.assertIn("also matching 1+ terms: learnings-b.md", out)

    def test_a_link_column_does_not_score_the_row(self):
        rows, _ = bm25.index_rows(self.idx, "terraform")
        self.assertEqual(rows, [])

    def test_the_published_index_router_returns_rows(self):
        # A row shape the regex cannot match scores nothing and fails silently,
        # so assert against the index this repo actually ships.
        idx = os.path.join(REPO_HOME, "references", "index.md")
        if not os.path.isfile(idx):
            self.skipTest("no index.md at %s" % idx)
        rows, nq = bm25.index_rows(idx, "helm chart dependency")
        self.assertTrue(rows, "the published index matched no row at all")
        self.assertTrue(any("helm" in f for _h, f in rows))

    def test_pattern_mode_shares_the_ranker_vocabulary(self):
        rc, out, _ = run_cli(["--pattern"] + self.QUERY.split())
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "clusters|kube|contexts")
        # A term with no alphanumerics once left an EMPTY alternation branch, and
        # `hook||gate` matches every line of every file.
        rc, out, _ = run_cli(["--pattern", "hook", "&", "gate"])
        self.assertEqual(out.strip(), "hook|gate")


class CorpusCoversDisk(unittest.TestCase):
    """Playbooks sat outside the ranked glob AND outside `--skipped`, so the
    safety net built to report dropped files could not see them: over a thousand
    lines absent from every search with nothing saying so. corpus() now
    partitions one enumeration, so ranked + skipped is the on-disk set by
    construction."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="bm25-home-")
        refs = os.path.join(self.home, "references")
        org = os.path.join(self.home, "orgs", "org-a")
        os.makedirs(refs)
        os.makedirs(org)
        self.disk = set()
        for d, name, body in (
                (refs, "learnings-good.md", "1. Entry about okapi\n2. Second\n"),
                (refs, "playbook-steps.md", "1. Step one\n1. Step one again\n"),
                (refs, "code-quality.md", "Prose with no numbered entries\n"),
                (refs, "index.md", "| `a.md` | router row |\n"),
                (refs, "notes-unexpected.md", "1. A shape nobody planned for\n"),
                (org, "clusters.md", "1. a\n1. b\n"),
                (org, "k8s.md", "1. Org entry about quokka\n")):
            with open(os.path.join(d, name), "w") as fh:
                fh.write(body)
            self.disk.add(os.path.join(d, name))
        with open(os.path.join(refs, "settings.conf"), "w") as fh:
            fh.write("not markdown\n")

    def ranked_paths(self, ranked):
        return {p for p, _ in self.mod.knowledge_files()
                if self.mod.doc_key(p) in ranked}

    def at(self, home):
        """The module re-imported against `home`, with the environment restored."""
        before = {k: os.environ.get(k) for k in HOME_VARS}
        os.environ.update({k: v for k, v in home_env(home).items() if k in HOME_VARS})

        def restore():
            for k, v in before.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.addCleanup(restore)
        self.mod = load_module(BM25_PATH)
        return self.mod

    def test_every_markdown_file_is_either_ranked_or_reported(self):
        mod = self.at(self.home)
        skipped = []
        ranked = {c.split("#", 1)[0] for c, _ in mod.corpus(skipped)}
        covered = {p for p, _ in mod.knowledge_files()}
        self.assertEqual(covered, self.disk)
        self.assertEqual(covered, set(skipped) | self.ranked_paths(ranked))
        # Every file a `#N` citation cannot address must be REPORTED instead.
        for name in ("playbook-steps.md", "code-quality.md", "index.md",
                     "notes-unexpected.md", "clusters.md"):
            self.assertTrue(any(s.endswith(name) for s in skipped), name)
        self.assertIn("learnings-good.md", ranked)
        self.assertIn("orgs/org-a/k8s.md", ranked)

    def test_playbooks_are_enumerated_as_ranked_candidates(self):
        mod = self.at(self.home)
        cand = dict((os.path.basename(p), c) for p, c in mod.knowledge_files())
        self.assertTrue(cand["playbook-steps.md"])
        self.assertTrue(cand["learnings-good.md"])
        self.assertFalse(cand["code-quality.md"])

    def test_real_tree_enumeration_matches_an_independent_glob(self):
        # The planted tree cannot catch a NEW file shape appearing in the real
        # references dir; this can. It ships beside the corpus it checks.
        real = os.path.abspath(REPO_HOME)
        if not os.path.isdir(os.path.join(real, "references")):
            self.skipTest("no corpus at %s" % real)
        mod = self.at(real)
        on_disk = set(glob.glob(os.path.join(real, "references", "*.md")))
        on_disk |= set(glob.glob(os.path.join(real, "orgs", "*", "*.md")))
        self.assertEqual({p for p, _ in mod.knowledge_files()}, on_disk)
        skipped = []
        ranked = {c.split("#", 1)[0] for c, _ in mod.corpus(skipped)}
        self.assertTrue(ranked, "the real corpus ranked nothing")
        self.assertEqual(on_disk, set(skipped) | {
            p for p in on_disk if mod.doc_key(p) in ranked})


if __name__ == "__main__":
    print("module under test: %s" % BM25_PATH)
    unittest.main(verbosity=2)
