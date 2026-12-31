"""tools/watch/zcwatch.py: which AutomationTool runs count as packaging (no kit needed).

    py -I tests/test_watch.py
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "watch"))
import zcwatch as W  # noqa: E402

HEAD = ["Log started at 31.12.2026 18:30:04", "Starting AutomationTool..."]
SDK = HEAD + ["Parsing command line: -ScriptsForProject=X.uproject Turnkey -utf8output -command=VerifySdk",
              "Failed to find command Turnkey", "AutomationTool exiting with ExitCode=1 (Error_Unknown)"]
COOK = HEAD + ["Parsing command line: GSCCookModOverrideContent -ModName=MyMod",
               "Cooked packages 3 Packages Remain 0 Total 3"]


class Packaging(unittest.TestCase):
    def feed(self, *parts):
        st, pkg = {}, {}
        for lines in parts:
            W.update_package(pkg, W.packaging_lines(lines, st, "Log.txt"), "Log.txt", W.now_ms(), False, W.now_ms())
        return pkg

    def test_editor_start_is_not_packaging(self):
        self.assertEqual(self.feed(SDK), {})
        self.assertEqual(self.feed(SDK[:3], SDK[3:]), {})  # the log is read in two polls

    def test_the_last_real_result_stays(self):
        pkg = self.feed(COOK + ["AutomationTool exiting with ExitCode=0 (Success)"], SDK)
        self.assertEqual((pkg["result"], pkg["mod"]), ("ok", "MyMod"))

    def test_the_header_and_the_command_line_in_two_polls(self):
        self.assertEqual(self.feed(SDK[:2], SDK[2:]), {})
        self.assertEqual(self.feed(COOK[:2], COOK[2:])["mod"], "MyMod")

    def test_a_replaced_log_is_read_from_its_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "Log.txt")
            offsets, heads, st = {}, {}, {}

            def poll(lines):
                with open(log, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
                return W.packaging_lines(W.read_new(log, offsets, heads), st, log)
            self.assertEqual(poll(SDK), [])
            new = ["Log started at 31.12.2026 19:00:00"] + COOK[1:] + ["x" * 500, "AutomationTool exiting with ExitCode=25"]
            self.assertEqual(poll(new), new)  # longer than the log before it
            self.assertEqual(poll(new + ["more"]), ["more"])  # the same log, grown

    def test_two_logs_at_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            uat, cook = os.path.join(tmp, "Log.txt"), os.path.join(tmp, "MyMod_cook.log")
            state, clock = os.path.join(tmp, "state.json"), W.now_ms()

            def poll(path, lines, at):
                with open(path, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
                os.utime(path, (clock / 1000 + at, clock / 1000 + at))
                return W.poll("", "", "", state, clock + at * 1000)["package"]
            run = ["Log started at 31.12.2026 19:00:00"] + COOK[1:]
            with mock.patch.object(W, "package_logs", lambda *_: [p for p in (uat, cook) if os.path.exists(p)]), \
                    mock.patch.object(W, "processes", set), mock.patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
                self.assertEqual(poll(uat, SDK, 0), {})
                with open(uat, "w", encoding="utf-8") as f:  # a packaging starts, but the cook log is the newest
                    f.write("\n".join(run) + "\n")
                poll(cook, ["Cooking"], 5)
                pkg = poll(uat, run + ["ERROR: bad", "AutomationTool exiting with ExitCode=25"], 9)
            self.assertEqual((pkg["result"], pkg["errors"]), ("failed", ["ERROR: bad"]))

    def test_a_failed_packaging_names_its_error(self):
        pkg = self.feed(SDK, COOK + ["AutomationException: Failed to stage", "AutomationTool exiting with ExitCode=25"])
        self.assertEqual(pkg["result"], "failed")
        self.assertIn("Failed to stage", pkg["errors"][0])


if __name__ == "__main__":
    unittest.main()
