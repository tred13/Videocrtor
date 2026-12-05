#!/usr/bin/env python3
"""Gate for stories/<name>/story.json.

Hard errors (the file is rejected):
  malformed JSON, no title/cast/scenes, unknown character references,
  non-English text, bad colours, beats or shots out of time order,
  scene too long, duplicate characters, one line without "talk".

Soft warnings (the engine may still accept them):
  keys this template does not use, a mood the engine does not know,
  a missing "shots" list when "camera" is given instead.

After the checks the engine's own story_lint runs and its errors are ours.

Usage:
    python scripts/validate_story.py stories/<name>/story.json
    python scripts/validate_story.py stories/<name>/story.json --no-engine-lint
"""
import json
import os
import re
import subprocess
import sys

PRESETS = {
    "living_room", "bedroom", "kitchen", "bathroom", "store", "hallway",
    "school_hallway", "classroom", "classroom2", "office", "street", "city",
    "vice", "park", "forest", "wasteland", "room",
}
FORMATS = {
    "skit", "pov", "time_skit", "in_this_world", "narrated_twist",
    "versus", "choice", "rich_poor", "what_if",
}
STORY_MOODS = {"battle", "cheery", "chill", "tense"}
SHOTS = {"wide", "full", "medium", "close", "high", "low"}
TOP_KEYS = {"title", "format", "header", "mood", "fps", "cast", "scenes"}
CAST_KEYS = {"name", "shirt", "pants", "hair", "hair_style", "face", "face_family", "skin", "outfit", "accessories"}

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
ASCII_TEXT = re.compile(r"^[\x20-\x7E]+$")

errors = []
warns = []


def err(msg):
    errors.append(msg)


def warn(msg):
    warns.append(msg)


def english(value, where):
    if not isinstance(value, str):
        err("%s: must be a string" % where)
        return
    if not value.strip():
        warn("%s: empty" % where)
    elif not ASCII_TEXT.match(value):
        err("%s: English only (found %r)" % (where, value))


def hex_color(value, where):
    if not isinstance(value, str) or not HEX.match(value):
        err("%s: must be a colour like #C4281C" % where)


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_cast_root(story):
    cast = story.get("cast")
    if not isinstance(cast, list) or not cast:
        err("cast: must be a non-empty list")
        return set()
    if len(cast) > 6:
        err("cast: at most 6 characters, found %d" % len(cast))
    names = set()
    for i, member in enumerate(cast):
        where = "cast[%d]" % i
        if not isinstance(member, dict):
            err("%s: must be an object" % where)
            continue
        extra = set(member) - CAST_KEYS
        missing = {"name", "shirt", "pants", "hair", "hair_style", "face"} - set(member)
        if extra:
            err("%s: unknown keys %s" % (where, sorted(extra)))
        if missing:
            err("%s: missing %s" % (where, sorted(missing)))
        name = member.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            err("%s.name: letters and digits only (e.g. Max)" % where)
        elif name in names:
            err("%s.name: duplicate character %r" % (where, name))
        else:
            names.add(name)
        for key in ("shirt", "pants", "hair"):
            hex_color(member.get(key), "%s.%s" % (where, key))
        if "hair_style" in member:
            english(member["hair_style"], "%s.hair_style" % where)
        if "face" in member:
            english(member["face"], "%s.face" % where)
        if "face_family" in member and member["face_family"] not in ("classic", "drawn"):
            err("%s.face_family: classic or drawn" % where)
        if "outfit" in member:
            o = member["outfit"]
            if not isinstance(o, dict):
                err("%s.outfit: must be an object like {\"shirt\": \"lib:hoodie\"}" % where)
            else:
                for k, v in o.items():
                    if k not in ("shirt", "pants"):
                        err("%s.outfit: unknown piece %r (shirt or pants)" % (where, k))
                    elif not isinstance(v, str) or not v.startswith("lib:"):
                        err("%s.outfit.%s: must be a library tag like lib:hoodie" % (where, k))
    return names


def check_scene(scene, index, names):
    where = "scenes[%d]" % index
    if not isinstance(scene, dict):
        err("%s: must be an object" % where)
        return
    if "set" not in scene:
        err("%s: missing 'set'" % where)
    scene_set = scene.get("set")
    if isinstance(scene_set, dict):
        if scene_set.get("preset") not in PRESETS:
            err("%s.set.preset: %r is not one of %s" % (where, scene_set.get("preset"), sorted(PRESETS)))
        extra_set = set(scene_set) - {"preset", "time", "mood", "weather"}
        if extra_set:
            warn("%s.set: extra keys %s" % (where, sorted(extra_set)))
    elif "set" in scene:
        err("%s.set: must be {\"preset\": ...}" % where)

    seconds = scene.get("seconds")
    if not number(seconds):
        err("%s.seconds: must be a number" % where)
        seconds = 0
    elif not 1 <= seconds <= 30:
        err("%s.seconds: between 1 and 30, got %s" % (where, seconds))

    cast = scene.get("cast")
    if not isinstance(cast, list) or not cast:
        err("%s.cast: list at least one character" % where)
        cast = []
    elif len(cast) > 6:
        err("%s.cast: at most 6 characters" % where)
    for i, item in enumerate(cast):
        if not isinstance(item, dict):
            err("%s.cast[%d]: must be an object" % (where, i))
            continue
        if item.get("name") not in names:
            err("%s.cast[%d].name: %r is not in the root cast" % (where, i, item.get("name")))
        pos = item.get("at")
        if not (isinstance(pos, list) and len(pos) == 2 and all(number(v) for v in pos)):
            err("%s.cast[%d].at: [x, y] in studs" % (where, i))
        elif any(abs(v) > 60 for v in pos):
            err("%s.cast[%d].at: outside the 60-stud limit" % (where, i))

    beats = scene.get("beats")
    if not isinstance(beats, list) or len(beats) < 2:
        err("%s.beats: at least 2 beats" % where)
        beats = []
    elif len(beats) > 24:
        err("%s.beats: at most 24" % where)
    last_t = -1.0
    for i, beat in enumerate(beats):
        bwhere = "%s.beats[%d]" % (where, i)
        if not isinstance(beat, dict):
            err("%s: must be an object" % bwhere)
            continue
        t = beat.get("t")
        if not number(t):
            err("%s.t: must be a number" % bwhere)
        elif t < last_t:
            err("%s.t: beats must be in time order" % bwhere)
        elif seconds and t > seconds:
            err("%s.t: %.2f is after the scene ends (%.2f)" % (bwhere, t, seconds))
        else:
            last_t = t
        if beat.get("who") not in names:
            err("%s.who: %r is not in the root cast" % (bwhere, beat.get("who")))
        if "say" in beat:
            english(beat["say"], "%s.say" % bwhere)
            if "talk" not in beat:
                err("%s: a spoken line needs \"talk\": seconds" % bwhere)
        if "talk" in beat and (not number(beat["talk"]) or not 0.2 <= beat["talk"] <= 6):
            err("%s.talk: between 0.2 and 6 seconds" % bwhere)
        if "visemes" in beat:   # written by scripts/voices.py --sync (Rhubarb), not by hand: [seconds, A-F|G|H|X]
            ok = isinstance(beat["visemes"], list) and all(
                isinstance(v, list) and len(v) == 2 and number(v[0]) and v[1] in ("A", "B", "C", "D", "E", "F", "G", "H", "X")
                for v in beat["visemes"])
            if not ok:
                err("%s.visemes: [[seconds, A-F|G|H|X], ...] from scripts/voices.py --sync" % bwhere)

    shots = scene.get("shots")
    if shots is None:
        if "camera" not in scene:
            warn("%s: no shots and no camera, the engine uses its default camera" % where)
        return
    if not isinstance(shots, list) or not shots:
        err("%s.shots: at least one shot" % where)
        return
    if isinstance(shots[0], dict) and shots[0].get("t") != 0:
        err("%s.shots[0].t: the first shot must start at 0" % where)
    last_s = -1.0
    for i, shot in enumerate(shots):
        swhere = "%s.shots[%d]" % (where, i)
        if not isinstance(shot, dict):
            err("%s: must be an object" % swhere)
            continue
        if shot.get("kind") not in SHOTS:
            err("%s.kind: one of %s" % (swhere, sorted(SHOTS)))
        t = shot.get("t")
        if not number(t):
            err("%s.t: must be a number" % swhere)
        elif t < last_s:
            err("%s.t: shots must be in time order" % swhere)
        else:
            last_s = t
        on = shot.get("on")
        if not isinstance(on, list) or not on:
            err("%s.on: list of characters" % swhere)
        else:
            for who in on:
                if who not in names:
                    warn("%s.on: %r is not in the root cast (creature or set piece?)" % (swhere, who))


def engine_lint(path):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    engine = os.path.join(root, "engine")
    lint = os.path.join(engine, "tools", "story_lint.py")
    if not os.path.exists(lint):
        warn("engine lint skipped: engine/tools/story_lint.py not found")
        return
    proc = subprocess.run(
        [sys.executable, lint, os.path.abspath(path)],
        cwd=engine, capture_output=True, text=True,
    )
    output = (proc.stdout + proc.stderr).strip()
    ok = False
    for line in output.splitlines():
        if line.startswith("LINT OK"):
            ok = True
            print("engine: LINT OK")
        elif line.startswith("ERROR"):
            err("engine " + line.strip())
    if not ok and proc.returncode != 0:
        for line in output.splitlines():
            if "FAIL" in line:
                err("engine " + line.strip())


def main(argv):
    if not argv:
        print(__doc__.strip())
        return 2
    path = argv[0]
    try:
        with open(path, encoding="utf-8") as handle:
            story = json.load(handle)
    except json.JSONDecodeError as exc:
        print("REJECT json: %s" % exc)
        return 1
    except OSError as exc:
        print("REJECT file: %s" % exc)
        return 1

    if not isinstance(story, dict):
        print("REJECT: the story must be a JSON object")
        return 1

    extra = set(story) - TOP_KEYS
    if extra:
        warn("top-level keys %s are engine-only, not in this template" % sorted(extra))
    for key in ("title", "cast", "scenes"):
        if key not in story:
            err("missing %r" % key)
    if "title" in story:
        english(story["title"], "title")
    if "header" in story:
        english(story["header"], "header")
    if "format" in story and story["format"] not in FORMATS:
        err("format: %r is not one of %s" % (story["format"], sorted(FORMATS)))
    if "mood" in story and story["mood"] not in STORY_MOODS:
        err("mood: %r is not one of %s (the music track would not exist)" % (story["mood"], sorted(STORY_MOODS)))
    if "fps" in story and story["fps"] not in (24, 30):
        err("fps: 24 or 30")

    names = check_cast_root(story)

    scenes = story.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        err("scenes: must be a non-empty list")
        scenes = []
    elif len(scenes) > 8:
        err("scenes: at most 8, found %d" % len(scenes))
    for i, scene in enumerate(scenes):
        check_scene(scene, i, names)

    total = sum(s.get("seconds", 0) for s in scenes if isinstance(s, dict) and number(s.get("seconds")))
    if total > 60:
        err("total length %.1f s: keep the Short at 60 s or less" % total)

    if "--no-engine-lint" not in argv:
        engine_lint(path)

    for line in warns:
        print("WARN  " + line)
    for line in errors:
        print("ERROR " + line)
    if errors:
        print("REJECT | %d error(s), %d warning(s) | %s" % (len(errors), len(warns), path))
        return 1
    print("ACCEPT | 0 error(s), %d warning(s) | %.1f s | %s" % (len(warns), total, path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
