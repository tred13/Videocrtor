#!/usr/bin/env python3
"""Tests for the Colab toolchain cell and the headless Blender shim.

Run:   python3 -m unittest discover -s tests -v

The version rule these tests encode, from the bpy wheels on PyPI:
  - bpy 5.0.x publishes only cp311 wheels, nothing newer in that family;
  - bpy 5.1+ publishes only cp313 wheels.
So the pin must be an exact low version on 3.11 and a floor above 5.1 on the
3.13 that Colab runs today, and the two pins must differ. The exact version
numbers are read from the notebook, not written here.
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTEBOOK = os.path.join(ROOT, "colab", "videocrtor_render.ipynb")
SHIM = os.path.join(ROOT, "scripts", "blender_shim.py")
WRAPPER = os.path.join(ROOT, "scripts", "blender")

REQ = re.compile(r"^bpy(==|~=|>=|>)([0-9][0-9.]*)$")


def load_notebook():
    with open(NOTEBOOK, encoding="utf-8") as fh:
        return json.load(fh)


def toolchain_cell_source():
    for cell in load_notebook()["cells"]:
        source = "".join(cell["source"])
        if "BPY =" in source and "pip" in source:
            return source
    raise AssertionError("no toolchain cell (with BPY = ... and pip) in the notebook")


def pin_for(major, minor):
    """Evaluate the notebook's own BPY assignment for a given Python version."""
    tree = ast.parse(toolchain_cell_source())
    assignment = next(
        node for node in tree.body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "BPY"
    )
    stub = types.SimpleNamespace(version_info=(major, minor, 0, "final", 0))
    namespace = {"sys": stub}
    exec(compile(ast.Module(body=[assignment], type_ignores=[]), "<cell>", "exec"), namespace)
    return namespace["BPY"]


def parse_pin(pin):
    match = REQ.match(pin)
    if not match:
        raise AssertionError("BPY is not a plain bpy requirement: %r" % pin)
    return match.group(1), tuple(int(part) for part in match.group(2).rstrip(".").split("."))


def stub_bpy(directory, version="5.3.0"):
    """Write a minimal `bpy` module into `directory`, matching what the shim uses."""
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "bpy.py"), "w") as fh:
        fh.write(
            "class _App:\n"
            "    version_string = %r\n"
            "app = _App()\n" % version
        )
    return directory


def broken_bpy(directory):
    """A `bpy` module whose import raises, as on a machine without the wheel."""
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "bpy.py"), "w") as fh:
        fh.write("raise ImportError('no bpy here')\n")
    return directory


class NotebookToolchainTests(unittest.TestCase):
    def test_cell_is_valid_python(self):
        compile(toolchain_cell_source(), NOTEBOOK, "exec")

    def test_pin_names_a_family_that_exists_for_the_interpreter(self):
        for version in ((3, 11), (3, 13)):
            with self.subTest(python="%d.%d" % version):
                self.assertTrue(os.path.isfile(NOTEBOOK))
                pin = pin_for(*version)
                self.assertIsNotNone(pin)
                parse_pin(pin)

    def test_pin_below_5_1_is_exact_and_above_is_a_floor(self):
        # 5.0.x is the end of the cp311 line: only an exact pin can be right there.
        # 5.1+ is the cp313 line: a floor lets a later patch of that line in.
        operator, version = parse_pin(pin_for(3, 11))
        self.assertEqual(operator, "==", "3.11 needs an exact pin inside the 5.0.x cp311 line")
        self.assertLess(version, (5, 1), "no cp311 wheel exists for 5.1 and newer")

        operator, version = parse_pin(pin_for(3, 13))
        self.assertIn(operator, ("~=", ">=", ">"), "3.13 pin should accept patches of the cp313 line")
        self.assertGreaterEqual(version, (5, 1), "no cp313 wheel exists before 5.1")

    def test_pins_differ_between_the_two_interpreters(self):
        # The wheel tags are disjoint, so one shared pin cannot fit both.
        self.assertNotEqual(pin_for(3, 11), pin_for(3, 13))

    def test_cell_checks_every_install_and_reports_the_failing_step(self):
        source = toolchain_cell_source()
        for needle in ('pip', 'BPY', 'raise RuntimeError', 'static-ffmpeg'):
            self.assertIn(needle, source)
        # A failing install must stop the cell, not fall through to the import.
        self.assertNotIn("!pip", source, "shell installs swallow their exit status")
        self.assertNotIn("!apt-get", source)

    def test_pinned_versions_have_a_wheel_for_their_python(self):
        import urllib.request

        with urllib.request.urlopen("https://pypi.org/pypi/bpy/json", timeout=15) as response:
            releases = json.load(response)["releases"]

        for major, minor in ((3, 11), (3, 13)):
            operator, floor = parse_pin(pin_for(major, minor))
            tag = "cp%d%d" % (major, minor)
            candidates = []
            for version, files in releases.items():
                parts = tuple(int(p) for p in version.split("."))
                if operator == "==" and parts != floor:
                    continue
                if operator != "==" and parts < floor:
                    continue
                if not parts or parts[0] != floor[0]:
                    continue
                candidates.extend(f["filename"] for f in files)
            tags = {name.split("-")[-3] for name in candidates if name.endswith(".whl")}
            with self.subTest(python=tag, pin=pin_for(major, minor)):
                self.assertIn(tag, tags,
                              "pinned bpy has no %s wheel; the notebook would fail again" % tag)


class ShimCliTests(unittest.TestCase):
    def run_shim(self, *args, python=None, env=None):
        return subprocess.run(
            [python or sys.executable, SHIM] + list(args),
            capture_output=True, text=True, cwd=ROOT, env=env,
        )

    def test_help_exits_zero_without_bpy(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONPATH=broken_bpy(tmp))
            result = self.run_shim("--help", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage:", result.stdout)
        self.assertIn("-P", result.stdout)
        self.assertIn("example", result.stdout.lower())

    def test_version_prints_shim_and_bpy_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONPATH=stub_bpy(tmp, "5.3.0"))
            result = self.run_shim("--version", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("blender_shim 1.0.0", result.stdout)
        self.assertIn("bpy 5.3.0", result.stdout)

    def test_version_without_bpy_fails_clearly(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONPATH=broken_bpy(tmp))
            result = self.run_shim("--version", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("bpy: not installed", result.stderr)
        self.assertIn("pip install bpy", result.stderr)

    def test_missing_script_is_a_usage_error(self):
        result = self.run_shim("-b", "--factory-startup")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no -P script given", result.stderr)
        self.assertIn("--help", result.stderr)

    def test_missing_value_after_p_is_a_usage_error(self):
        result = self.run_shim("-b", "-P")
        self.assertEqual(result.returncode, 2)
        self.assertIn("needs a script path", result.stderr)

    def test_absent_script_file_is_a_usage_error(self):
        result = self.run_shim("-b", "-P", "engine/does_not_exist.py")
        self.assertEqual(result.returncode, 2)
        self.assertIn("script not found", result.stderr)

    def test_runs_a_script_with_argv_and_sys_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub_bpy(os.path.join(tmp, "lib"))
            script = os.path.join(tmp, "probe.py")
            out = os.path.join(tmp, "out.json")
            with open(script, "w") as fh:
                fh.write(
                    "import json, os, sys\n"
                    "json.dump({'argv': sys.argv, 'dashdash': sys.argv.index('--'),"
                    " 'importable': os.path.dirname(os.path.abspath(__file__)) in sys.path,"
                    " 'bpy': __import__('bpy').app.version_string},"
                    " open(%r, 'w'))\n" % out
                )
            env = dict(os.environ, PYTHONPATH=os.path.join(tmp, "lib"))
            result = self.run_shim(
                "-b", "--factory-startup", "-P", script, "--", "story.json", "--tier", "none",
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(out) as fh:
                seen = json.load(fh)
        self.assertEqual(seen["argv"][0], script)
        self.assertEqual(seen["argv"][seen["dashdash"] + 1:], ["story.json", "--tier", "none"])
        self.assertTrue(seen["importable"], "the script's own directory must be on sys.path")
        self.assertEqual(seen["bpy"], "5.3.0", "the shim must import bpy before the script runs")

    def test_script_error_is_a_failure_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub_bpy(os.path.join(tmp, "lib"))
            script = os.path.join(tmp, "boom.py")
            with open(script, "w") as fh:
                fh.write("raise RuntimeError('boom')\n")
            env = dict(os.environ, PYTHONPATH=os.path.join(tmp, "lib"))
            result = self.run_shim("-b", "-P", script, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("boom", result.stderr)

    def test_wrapper_is_executable_and_forwards(self):
        self.assertTrue(os.access(WRAPPER, os.X_OK), "scripts/blender must be executable")
        env = dict(os.environ, BLENDER_PYTHON=sys.executable)
        result = subprocess.run(
            [WRAPPER, "--help"], capture_output=True, text=True, cwd=ROOT, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage:", result.stdout)


class StoryPickerTests(unittest.TestCase):
    """The notebook picks the story itself: a stale name used to re-render yesterday's story wordlessly."""

    def _picker(self):
        for cell in load_notebook()["cells"]:
            source = "".join(cell["source"])
            if "def pick_story(" in source:
                start = source.index("def _last_commit(")
                start = source.rindex("\n", 0, start) + 1
                return source[start:source.index("STORY, _names = pick_story(STORY)")]
        raise AssertionError("the notebook has no story picker")

    def _repo(self, directory):
        stories = {"old_story": 1_700_000_000, "new_story": 1_800_000_000}
        for name, when in stories.items():
            os.makedirs(os.path.join(directory, "stories", name))
            with open(os.path.join(directory, "stories", name, "story.json"), "w") as fh:
                fh.write("{}\n")
        for name, when in stories.items():
            subprocess.run(["git", "add", "stories/" + name], cwd=directory, check=True)
            env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                       GIT_AUTHOR_DATE="%d +0000" % when, GIT_COMMITTER_DATE="%d +0000" % when)
            subprocess.run(["git", "commit", "-qm", name], cwd=directory, env=env, check=True)
        os.makedirs(os.path.join(directory, "stories", "_template"))
        with open(os.path.join(directory, "stories", "_template", "story.json"), "w") as fh:
            fh.write("{}\n")

    def test_default_picks_the_newest_story_and_skips_the_template(self):
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["git", "init", "-q"], cwd=td, check=True)
            self._repo(td)
            before = os.getcwd()
            os.chdir(td)
            try:
                ns = {"os": os, "glob": __import__("glob"), "subprocess": subprocess}
                exec(self._picker(), ns)
                self.assertEqual(ns["pick_story"]("auto")[0], "new_story")
                self.assertEqual(ns["pick_story"]("old_story")[0], "old_story")
                with self.assertRaises(SystemExit):
                    ns["pick_story"]("gone_story")
            finally:
                os.chdir(before)

    def test_notebook_defaults_to_auto(self):
        first = "".join(load_notebook()["cells"][1]["source"])
        self.assertIn('STORY  = "auto"', first, "a pinned default is how the old story kept coming back")


if __name__ == "__main__":
    unittest.main()
