#!/usr/bin/env python3
"""Regression gate for core/hooks/generic/dispatch-prior-art.py.

Every test encodes behaviour a real failure mode would violate. The fail-open
cases matter most: this hook runs in front of every dispatch, so a raise or a
non-zero exit here halts all delegation.

The hook under test is selected by DISPATCH_PRIOR_ART_HOOK so this suite can be
pointed at a frozen copy or at the live script:

    python3 tests/test_dispatch_prior_art.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.environ.get("DISPATCH_PRIOR_ART_HOOK") or os.path.join(
    HERE, os.pardir, "core", "hooks", "generic", "dispatch-prior-art.py")
# The instruction file this repo ships, used by the no-drift check below.
SHIPPED_TEMPLATE = os.path.join(HERE, os.pardir, "templates", "agents-core.template.md")

PARA = ("**Prior art search, do this before implementing (required):** Run "
        "`agent-knowledge/scripts/knowledge-search.sh <task keywords>` to find "
        "prior art across memories, learnings, and docs. Cite every relevant entry "
        "as `[learnings-<file>.md#<N>]` and build on it rather than re-deriving.")

HEADING_BODY = (
    "Run `agent-knowledge/scripts/knowledge-search.sh <task keywords>` to find prior\n"
    "art across memories, learnings, and docs. For every relevant learnings entry,\n"
    "cite it as `[learnings-<file>.md#<N>]` and build on it rather than re-deriving.\n")


def fake_agents_md(body=None):
    """An instruction file carrying the paragraph as a bolded inline line."""
    fd, path = tempfile.mkstemp(suffix="-AGENTS.md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("# Identity\n\nYou are an agent.\n\n")
        f.write("  > %s\n" % (PARA if body is None else body))
        f.write("\n# Later section\n")
    return path


def heading_agents_md(body=HEADING_BODY):
    """An instruction file carrying the paragraph under its own heading."""
    fd, path = tempfile.mkstemp(suffix="-AGENTS.md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("# Identity\n\nYou are an agent.\n\n")
        f.write("## Prior-art search -- before implementing (required)\n\n")
        f.write(body)
        f.write("\n## Later section\n\nSomething unrelated about wombats.\n")
    return path


def run(payload, agents_md=None, env=None):
    """(rc, parsed stdout or None, raw stdout)."""
    e = dict(os.environ)
    for k in ("DISPATCH_PRIOR_ART_DISABLE", "DISPATCH_PRIOR_ART_DECISION",
              "DISPATCH_PRIOR_ART_TOOL", "DISPATCH_PRIOR_ART_SKIP"):
        e.pop(k, None)
    e["DISPATCH_PRIOR_ART_AGENTS_MD"] = agents_md or fake_agents_md()
    e.update(env or {})
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    p = subprocess.run([sys.executable, HOOK], input=stdin.encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=20, env=e)
    out = p.stdout.decode()
    try:
        return p.returncode, json.loads(out), out
    except ValueError:
        return p.returncode, None, out


def agent(prompt, tool="Agent", **extra):
    ti = {"description": "d", "subagent_type": "general-engineer", "prompt": prompt}
    ti.update(extra)
    return {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool,
            "tool_use_id": "toolu_1", "tool_input": ti}


class SilentCase(unittest.TestCase):
    def assertSilent(self, *a, **kw):
        rc, js, raw = run(*a, **kw)
        self.assertEqual(rc, 0)
        self.assertEqual(raw.strip(), "")
        self.assertIsNone(js)


class Injects(unittest.TestCase):
    def test_bare_brief_gets_the_paragraph(self):
        rc, js, _ = run(agent("Goal: bump the chart.\nVerify by: helm template."))
        self.assertEqual(rc, 0)
        hso = js["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        self.assertIn("knowledge-search.sh", hso["updatedInput"]["prompt"])
        self.assertTrue(hso["updatedInput"]["prompt"].startswith("Goal: bump the chart."))

    def test_updated_input_carries_every_unchanged_field(self):
        """updatedInput REPLACES the whole input object; dropping a field loses it."""
        rc, js, _ = run(agent("Goal: x", model="opus", isolation="worktree",
                              effort="high"))
        ui = js["hookSpecificOutput"]["updatedInput"]
        self.assertEqual(ui["model"], "opus")
        self.assertEqual(ui["isolation"], "worktree")
        self.assertEqual(ui["effort"], "high")
        self.assertEqual(ui["description"], "d")
        self.assertEqual(ui["subagent_type"], "general-engineer")

    def test_decision_accompanies_updated_input(self):
        """Bare updatedInput lets an approval layer deny, and the retry drops it."""
        _, js, _ = run(agent("Goal: x"))
        self.assertEqual(js["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertTrue(js["hookSpecificOutput"]["permissionDecisionReason"])

    def test_decision_env_override(self):
        _, js, _ = run(agent("Goal: x"), env={"DISPATCH_PRIOR_ART_DECISION": "ask"})
        self.assertEqual(js["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_garbage_decision_falls_back_to_allow(self):
        _, js, _ = run(agent("Goal: x"), env={"DISPATCH_PRIOR_ART_DECISION": "sudo"})
        self.assertEqual(js["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_text_matches_the_instruction_file_verbatim(self):
        """Duplicating the text in the hook is how the two drift."""
        _, js, _ = run(agent("Goal: x"), agents_md=fake_agents_md())
        self.assertIn(PARA, js["hookSpecificOutput"]["updatedInput"]["prompt"])

    def test_heading_shaped_instruction_file_also_works(self):
        """Harnesses write the paragraph either way; both must be readable."""
        _, js, _ = run(agent("Goal: x"), agents_md=heading_agents_md())
        prompt = js["hookSpecificOutput"]["updatedInput"]["prompt"]
        self.assertIn("knowledge-search.sh", prompt)
        # The next section must not be swallowed into the instruction.
        self.assertNotIn("wombats", prompt)

    def test_the_shipped_template_is_still_readable(self):
        """If the template is reworded out of both shapes, the hook goes silent."""
        if not os.path.isfile(SHIPPED_TEMPLATE):
            self.skipTest("no template at %s" % SHIPPED_TEMPLATE)
        _, js, raw = run(agent("Goal: x"), agents_md=SHIPPED_TEMPLATE)
        self.assertIsNotNone(js, "the shipped instruction template matched neither "
                                 "shape, so the hook silently stopped injecting")
        self.assertIn("knowledge-search.sh",
                      js["hookSpecificOutput"]["updatedInput"]["prompt"])

    def test_rewrite_is_idempotent(self):
        """Re-dispatching a rewritten brief must not stack a second copy."""
        md = fake_agents_md()
        _, js, _ = run(agent("Goal: x"), agents_md=md)
        once = js["hookSpecificOutput"]["updatedInput"]["prompt"]
        _, js2, _ = run(agent(once), agents_md=md)
        self.assertIsNone(js2)

    def test_the_other_dispatch_tool_name_is_covered(self):
        """Runtimes name the dispatch tool Agent or Task; both are in by default."""
        _, js, _ = run(agent("Goal: x", tool="Task"))
        self.assertIsNotNone(js)
        self.assertIn("knowledge-search.sh",
                      js["hookSpecificOutput"]["updatedInput"]["prompt"])


class LeavesAlone(SilentCase):
    def test_brief_naming_the_script(self):
        self.assertSilent(agent("Goal: x. Run knowledge-search.sh first."))

    def test_brief_saying_prior_art_in_its_own_words(self):
        self.assertSilent(agent("Goal: x. Check prior art before implementing."))

    def test_brief_hyphenated_prior_art(self):
        self.assertSilent(agent("Goal: x. Do a prior-art sweep."))

    def test_brief_asking_for_a_learnings_citation(self):
        self.assertSilent(agent("Goal: x. Cite findings as [learnings-k8s.md#12]."))

    def test_non_dispatch_tool(self):
        self.assertSilent({"tool_name": "Bash",
                           "tool_input": {"command": "ls", "description": "d"}})

    def test_tool_name_is_case_sensitive(self):
        """The settings matcher is an exact string; the guard must agree with it."""
        self.assertSilent({"tool_name": "agent", "tool_input": {"prompt": "Goal: x"}})

    def test_dispatch_tool_lookalike(self):
        self.assertSilent({"tool_name": "AgentOutputStyle",
                           "tool_input": {"prompt": "Goal: x"}})

    def test_tool_list_can_be_narrowed(self):
        self.assertSilent(agent("Goal: x", tool="Task"),
                          env={"DISPATCH_PRIOR_ART_TOOL": "Agent"})

    def test_shell_less_agent_types_are_skipped(self):
        for st in ("web-fetch", "statusline-setup"):
            self.assertSilent(agent("Goal: x", subagent_type=st))

    def test_skip_list_is_extensible(self):
        self.assertSilent(agent("Goal: x", subagent_type="doc-writer"),
                          env={"DISPATCH_PRIOR_ART_SKIP": "doc-writer,other"})

    def test_empty_and_whitespace_prompt(self):
        self.assertSilent(agent(""))
        self.assertSilent(agent("   \n\t "))

    def test_kill_switch(self):
        self.assertSilent(agent("Goal: x"),
                          env={"DISPATCH_PRIOR_ART_DISABLE": "1"})


class FailsOpen(SilentCase):
    """Never block a dispatch. rc must be 0 and stdout must be empty."""

    def test_malformed_stdin(self):
        self.assertSilent("this is not json {{{")

    def test_empty_stdin(self):
        self.assertSilent("")

    def test_json_that_is_not_an_object(self):
        self.assertSilent("[1, 2, 3]")
        self.assertSilent('"a string"')
        self.assertSilent("null")

    def test_tool_input_wrong_type(self):
        self.assertSilent({"tool_name": "Agent", "tool_input": "a string"})
        self.assertSilent({"tool_name": "Agent", "tool_input": None})

    def test_missing_or_non_string_prompt(self):
        self.assertSilent({"tool_name": "Agent", "tool_input": {"description": "d"}})
        self.assertSilent({"tool_name": "Agent", "tool_input": {"prompt": 42}})
        self.assertSilent({"tool_name": "Agent", "tool_input": {"prompt": ["a"]}})

    def test_instruction_file_missing(self):
        self.assertSilent(agent("Goal: x"), agents_md="/nonexistent/path/AGENTS.md")

    def test_instruction_file_is_a_directory(self):
        self.assertSilent(agent("Goal: x"), agents_md=tempfile.mkdtemp())

    def test_instruction_file_unreadable(self):
        md = fake_agents_md()
        os.chmod(md, 0o000)
        try:
            self.assertSilent(agent("Goal: x"), agents_md=md)
        finally:
            os.chmod(md, 0o644)

    def test_instruction_file_lost_the_paragraph(self):
        fd, md = tempfile.mkstemp(suffix="-AGENTS.md")
        with os.fdopen(fd, "w") as f:
            f.write("# Identity\n\nYou are an agent.\n")
        self.assertSilent(agent("Goal: x"), agents_md=md)

    def test_paragraph_truncated_to_a_stub(self):
        """A heading-only stub must not be injected as if it were the instruction."""
        self.assertSilent(agent("Goal: x"),
                          agents_md=fake_agents_md("**Prior art search:** TODO"))
        self.assertSilent(agent("Goal: x"), agents_md=heading_agents_md("TODO\n"))

    def test_instruction_file_is_binary(self):
        fd, md = tempfile.mkstemp(suffix="-AGENTS.md")
        with os.fdopen(fd, "wb") as f:
            f.write(os.urandom(4096))
        self.assertSilent(agent("Goal: x"), agents_md=md)


if __name__ == "__main__":
    print("hook under test: %s" % HOOK)
    unittest.main(verbosity=2)
