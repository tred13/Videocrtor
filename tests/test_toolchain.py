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
import math
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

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



class MouthTimingTests(unittest.TestCase):
    """Rhubarb cues -> mouth keys: the timing must come from the audio, never from a frame counter."""

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "engine"))
        import visemes
        self.v = visemes

    def test_cues_open_and_close_the_mouth_at_their_own_times(self):
        keys = self.v.schedule("smile", 30, 1.0, 30, [[0.1, "C"], [0.4, "A"], [0.7, "E"]])
        self.assertEqual(keys[33], "smile_talk")   # 0.1 s into the line = frame 33
        self.assertEqual(keys[42], "smile")        # A closes
        self.assertEqual(keys[51], "smile_talk")   # E opens
        self.assertEqual(keys[60], "smile")        # the line ends shut

    def test_silence_and_teeth_shapes_close_the_mouth(self):
        keys = self.v.schedule("worry", 0, 0.5, 30, [[0.0, "X"], [0.1, "G"], [0.2, "H"]])
        self.assertTrue(all(k == "worry" for k in keys.values()))

    def test_a_line_with_no_cues_still_flaps(self):
        keys = self.v.schedule("smile", 0, 0.5, 24, [], lambda seq: 3)
        self.assertIn("smile_talk", keys.values())

    def test_leading_silence_is_cut_so_the_mouth_cannot_lead_the_voice(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import voices
        import wave
        src = Path(os.path.join(ROOT, "voices", "refs"))
        ref = sorted(src.glob("*.wav"))[0]
        with wave.open(str(ref)) as w:
            sr, data = w.getframerate(), w.readframes(w.getnframes())
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "line.wav")
            with wave.open(p, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
                w.writeframes(b"\x00\x00" * int(0.5 * sr) + data)
            before = voices.wav_seconds(p)
            cut = voices.trim_leading_silence(p)
            # the pad plus whatever lead the reference itself carries: never less than the pad, and the sound now starts at once
            self.assertGreaterEqual(cut, 0.5)
            self.assertAlmostEqual(voices.wav_seconds(p), before - cut, delta=0.02)
            self.assertLess(voices.energy_shapes(p)[0][0], 0.15, "the first cue must land on the first sound")


class SchemaDriftTests(unittest.TestCase):
    """schemas/story.schema.json is what an editor validates with: it may not reject a story the engine accepts."""

    def test_schema_accepts_every_key_and_preset_the_engine_knows(self):
        import ast
        schema = json.loads(Path(os.path.join(ROOT, "schemas", "story.schema.json")).read_text())
        with open(os.path.join(ROOT, "engine", "tools", "story_lint.py")) as fh:
            lint = fh.read()
        sets = {}
        for node in ast.parse(lint).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                try: sets[node.targets[0].id] = set(ast.literal_eval(node.value))
                except Exception: pass
        scene = schema["$defs"]["scene"]["properties"]
        self.assertLessEqual(sets["BEAT"], set(scene["beats"]["items"]["properties"]), "beat key missing from the schema")
        self.assertLessEqual(sets["SHOT"], set(scene["shots"]["items"]["properties"]), "shot key missing from the schema")
        self.assertLessEqual(sets["TOP"], set(schema["properties"]), "top-level key missing from the schema")
        with open(os.path.join(ROOT, "engine", "rooms.py")) as fh:
            rooms = ast.parse(fh.read())
        for node in rooms.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PRESETS":
                presets = [k.value for k in node.value.keys]
                enum = scene["set"]["properties"]["preset"]["enum"]
                self.assertLessEqual(set(presets), set(enum), "a set the engine builds is missing from the schema")

    def test_relight_and_dof_exist_in_the_lint_and_the_schema(self):
        schema = json.loads(Path(os.path.join(ROOT, "schemas", "story.schema.json")).read_text())
        with open(os.path.join(ROOT, "engine", "tools", "story_lint.py")) as fh:
            lint = fh.read()
        scene = schema["$defs"]["scene"]["properties"]
        lint_scene = next(set(ast.literal_eval(n.value)) for n in ast.parse(lint).body
                          if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SCENE")
        for key in ("relight", "dof"):
            self.assertIn(key, lint_scene, f"{key} missing from story_lint SCENE")
            self.assertIn(key, scene, f"{key} missing from the schema's scene")
        story = json.loads(Path(os.path.join(ROOT, "stories", "six_more_minutes", "story.json")).read_text())
        story["scenes"][0]["relight"] = [{"t": 2.0, "mood": "night"}]
        story["scenes"][0]["dof"] = True
        import jsonschema
        jsonschema.validate(story, schema)
        story["scenes"][0]["relight"] = [{"t": 2.0, "mood": "nope"}]
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(story, schema)

    def test_the_newest_story_validates(self):
        story = os.path.join(ROOT, "stories", "six_more_minutes", "story.json")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "validate_story.py"), str(story)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ACCEPT", r.stdout)


class MotionCaptureTests(unittest.TestCase):
    """The two mocap converters read the frame rate the file states and the skeleton the file describes."""

    def _tools(self):
        for p in (os.path.join(ROOT, "engine"), os.path.join(ROOT, "engine", "tools")):
            if p not in sys.path:
                sys.path.insert(0, p)
        import bvh_to_anim, amc_to_anim
        return bvh_to_anim, amc_to_anim

    def test_bvh_frame_time_sets_the_clip_rate(self):
        bvh_to_anim, _ = self._tools()
        bvh = os.path.join(tempfile.mkdtemp(), "a.bvh")
        Path(bvh).write_text(
            "HIERARCHY\nROOT Hips\n{\n OFFSET 0 0 0\n CHANNELS 3 Zrotation Xrotation Yrotation\n"
            " JOINT LeftUpLeg\n {\n  OFFSET 0 -1 0\n  CHANNELS 3 Zrotation Xrotation Yrotation\n }\n}\n"
            "MOTION\nFrames: 2\nFrame Time: 0.008333\n0 0 0 0 0 0\n1 0 0 0 0 0\n", encoding="utf-8")
        kfs, fps = bvh_to_anim.convert(bvh, "x")
        self.assertEqual(fps, 120, "CMU records at 120 fps; ignoring Frame Time played every clip four times too slow")
        self.assertAlmostEqual(kfs[1]["t"], 1 / 120, places=3)

    def test_amc_skeleton_pose_reaches_the_clip(self):
        _, amc_to_anim = self._tools()
        d = tempfile.mkdtemp()
        asf, amc = os.path.join(d, "s.asf"), os.path.join(d, "m.amc")
        Path(asf).write_text(
            ":root\n order TX TY TZ RX RY RZ\n axis 0 0 0\n position 0 0 0\n orientation 0 0 0\n"
            ":bonedata\n begin\n id 1\n name rfemur\n direction 0 -1 0\n length 10\n axis 0 0 0\n dof rx\n end\n"
            " begin\n id 2\n name rtibia\n direction 0 -1 0\n length 10\n axis 0 0 0\n dof rx\n end\n"
            " begin\n id 3\n name rfoot\n direction 0 -1 0\n length 1\n axis 0 0 0\n end\n"
            ":hierarchy\n begin\n root rfemur\n rfemur rtibia\n rtibia rfoot\n end\n", encoding="utf-8")
        Path(amc).write_text(":FULLY-SPECIFIED\n:DEGREES\n1\nroot 0 17 0 0 0 0\nrfemur 30 0 0\nrtibia 0 0 0\n",
                             encoding="utf-8")
        kfs, _ = amc_to_anim.convert(asf, amc, "x", fps=120, src=120)
        part = kfs[0]["p"]["Right Leg"]
        angle = math.degrees(math.sqrt(sum(c * c for c in part["r"])))
        self.assertAlmostEqual(angle, 30, delta=1.5, msg="a 30 degree hip rotation must read back as a 30 degree leg")


def _part_dir(part, r):
    """The world direction an R6 part points in, read the way the engine reads a stored rotation."""
    sys.path.insert(0, os.path.join(ROOT, "engine"))
    import anims
    M = anims._rig_rot(r, anims.JOINT.get(part, anims._RJ)[1])
    return (-M[0][2], -M[1][2], -M[2][2])


class ClipLibraryTests(unittest.TestCase):
    """Every clip on disk must be playable: forward time, known parts, and no limb teleporting between keyframes."""

    def test_every_clip_is_playable(self):
        root = Path(ROOT) / "engine" / "assets" / "anims"
        clips = sorted(p for p in root.iterdir() if (p / "anim.json").exists())
        self.assertTrue(clips, "no clips found")
        parts = set()
        for d in clips:
            with self.subTest(clip=d.name):
                kfs = json.loads((d / "anim.json").read_text())["kf"]
                meta = json.loads((d / "meta.json").read_text())
                self.assertEqual(meta["slug"], d.name)
                self.assertGreaterEqual(len(kfs), 2)
                self.assertEqual(kfs[0]["t"], 0.0)
                self.assertLessEqual(kfs[-1]["t"], 6.5)
                for a, b in zip(kfs, kfs[1:]):
                    self.assertGreater(b["t"], a["t"], "keyframes must move forward")
                    for part, v in b["p"].items():
                        parts.add(part)
                        step = math.degrees(max(abs(p - q) for p, q in zip(a["p"][part]["r"], v["r"])))
                        if part in ("Torso", "Head"):
                            # an angle wrapped past +-180 reads as a full turn in one frame
                            self.assertLess(step, 170, f"{part} wraps a whole turn in one keyframe")
                        else:
                            # R6 limbs are cylinders: what the viewer sees is where the limb points
                            da, db = _part_dir(part, a["p"][part]["r"]), _part_dir(part, b["p"][part]["r"])
                            turned = math.degrees(math.acos(max(-1, min(1, sum(x * y for x, y in zip(da, db))))))
                            self.assertLess(turned, 135, f"{part} teleports {turned:.0f} deg in one keyframe")
        self.assertEqual(parts, {"Right Leg", "Left Leg", "Right Arm", "Left Arm", "Torso", "Head"})


if __name__ == "__main__":
    unittest.main()
