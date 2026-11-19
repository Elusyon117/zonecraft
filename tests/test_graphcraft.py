"""graphcraft/adapter.py: zonecraft's conflict report and crashes as graphcraft-memory facts.

    py -I tests/test_graphcraft.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "graphcraft"))
import adapter  # noqa: E402
import test_conflicts  # noqa: E402  (its made-up listing and report)

VOCAB = json.load(open(os.path.join(HERE, "..", "graphcraft", "vocabulary.json"), encoding="utf-8"))


def triples(batch):
    return {(e["source"], e["predicate"], e["target"]) for e in batch["edges"]}


class Adapter(unittest.TestCase):
    def setUp(self):
        self.report = test_conflicts.Conflicts("test_priority_and_names").report()

    def test_conflicts_become_overrides_and_who_wins(self):
        facts = triples(adapter.conflicts(self.report))
        self.assertIn(("Mine", "overrides", "animbp_player"), facts)
        self.assertIn(("OtherMod", "overrides", "animbp_player"), facts)
        self.assertTrue({("Mine", "conflicts_with", "OtherMod"), ("OtherMod", "conflicts_with", "Mine")} & facts)
        self.assertFalse(any(t == "w_map" for _, _, t in facts))  # the same file in both: harmless, left out
        self.assertTrue(any(p == "patches" for _, p, _ in facts))
        self.assertTrue(any(p == "wins_over" for _, p, _ in facts))

    def test_your_mods_are_marked(self):
        mods = {n["name"]: n["description"] for n in adapter.conflicts(self.report)["nodes"] if n["type"] == "MOD"}
        self.assertEqual(mods["Mine"], "One of your mods.")
        self.assertEqual(mods["OtherMod"], "An installed mod.")

    def test_crashes_name_the_family_the_mod_and_where_the_advice_is(self):
        batch = adapter.crashes({"crashes": [
            {"family": "Post-process AnimBP reinit", "advice": "Only the single swap at load is safe (animation.md).",
             "mod": "Campfires", "atMs": 2},
            {"family": "Unknown", "advice": "Not known (diagnostics.md).", "mod": "Campfires", "atMs": 1},
        ]})
        self.assertEqual(triples(batch), {("Campfires", "crashed_with", "Post-process AnimBP reinit"),
                                          ("Post-process AnimBP reinit", "advice_in", "animation.md")})

    def test_every_fact_fits_the_vocabulary(self):
        for batch in (adapter.conflicts(self.report), adapter.crashes({"crashes": [
                {"family": "F", "advice": "see animation.md", "mod": "M"}]})):
            types = {n["name"].lower(): n["type"] for n in batch["nodes"]}
            for s, p, t in triples(batch):
                rule = VOCAB["predicates"][p]
                words = re.findall(r"[A-Z_]+", rule.split("(")[0])
                self.assertEqual((types[s.lower()], types[t.lower()]), (words[0], words[-1]), (s, p, t))

    def test_command_line_prints_one_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "conflicts.json")
            with open(f, "w", encoding="utf-8") as out:
                json.dump(self.report, out)
            r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "..", "graphcraft", "adapter.py"), "conflicts", f],
                               capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(json.loads(r.stdout)["edges"])


if __name__ == "__main__":
    unittest.main()
