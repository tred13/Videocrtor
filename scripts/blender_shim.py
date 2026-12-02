#!/usr/bin/env python3
"""Blender stand-in for machines that have the `bpy` wheel but no Blender GUI.

Accepts the same command line the engine uses:

    blender -b --factory-startup -P script.py -- story.json --tier none

It imports bpy, puts the script's folder on sys.path (the engine does
`import look`, `import build` next to the script), keeps argv intact so
`sys.argv.index('--')` still works, then runs the script as __main__.

Point BLENDER at the wrapper in scripts/blender, not at this file.
"""
import os
import runpy
import sys

script = None
i = 1
while i < len(sys.argv):
    if sys.argv[i] in ("-P", "--python"):
        script = sys.argv[i + 1]
        i += 2
        continue
    i += 1

if not script:
    sys.exit("blender_shim: no -P script given")

import bpy  # noqa: F401  (initialises Blender before the script runs)

script = os.path.abspath(script)
sys.path.insert(0, os.path.dirname(script))
sys.argv = [script] + sys.argv[1:]
print("blender_shim: bpy", bpy.app.version_string, "->", script)
runpy.run_path(script, run_name="__main__")
