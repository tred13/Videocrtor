#!/usr/bin/env python3
"""Blender stand-in for machines that have the `bpy` wheel but no Blender GUI.

Accepts the same command line the engine uses:

    blender -b --factory-startup -P script.py -- story.json --tier none

It imports bpy, puts the script's folder on sys.path (the engine does
`import look`, `import build` next to the script), keeps argv intact so
`sys.argv.index('--')` still works, then runs the script as __main__.

Point BLENDER at the wrapper in scripts/blender, not at this file.

Usage:
    BLENDER_PYTHON=/path/to/python-with-bpy scripts/blender -b --factory-startup \
        -P engine/story.py -- stories/<name>/story.json --tier none

    scripts/blender --help
    scripts/blender --version

Exit codes:
    0  the script ran and returned normally
    1  a failure (bpy missing for --version, or the script raised)
    2  bad command line (no -P script given)
"""
import glob
import os
import runpy
import sys

def _gpu_env():
    """Pick the NVIDIA EGL vendor before bpy loads, or EEVEE gets Mesa's software EGL and dies with
    EGL_BAD_MATCH (Colab installs libegl1 for bpy, which adds a 50_mesa.json next to 10_nvidia.json).
    When the image ships no NVIDIA vendor entry at all, write one: that is what made EEVEE run on a T4.
    OpenGL, not Vulkan: the T4 image cannot create a Vulkan 1.1 instance and EEVEE then never reaches EGL."""
    d = '/usr/share/glvnd/egl_vendor.d'
    nv = sorted(glob.glob(d + '/*[Nn][Vv][Ii][Dd][Ii][Aa]*.json'))
    if not nv:
        try:
            lib = next((l for l in _egl_libs() if os.path.exists(l)), None)
            if lib:
                os.makedirs(d, exist_ok=True)
                with open(f'{d}/10_nvidia.json', 'w') as fh:
                    fh.write('{"file_format_version": "1.0.0", "ICD": {"library_path": "%s"}}\n' % lib)
                nv = [f'{d}/10_nvidia.json']
        except OSError:
            pass   # no root (a local machine): leave the system alone, the user's driver already has an entry
    if nv and not os.environ.get('__EGL_VENDOR_LIBRARY_FILENAMES'):
        os.environ['__EGL_VENDOR_LIBRARY_FILENAMES'] = ':'.join(nv)
    os.environ.setdefault('BLENDER_GPU_BACKEND', 'opengl')


def _egl_libs():
    import subprocess
    try:
        out = subprocess.run(['ldconfig', '-p'], capture_output=True, text=True).stdout
        libs = [l.split()[-1] for l in out.splitlines() if 'libEGL_nvidia.so.0' in l]
        if libs: return libs
    except (OSError, IndexError):
        pass
    return ['/usr/lib/x86_64-linux-gnu/libEGL_nvidia.so.0']

_gpu_env()

VERSION = "1.0.0"

USAGE = """\
blender_shim {version} - run a Blender script headless through the bpy module

usage:
  blender_shim -b --factory-startup -P SCRIPT.py [-- ARGS...]
  blender_shim --help
  blender_shim --version

options:
  -P, --python SCRIPT   the Python file to run (required for a real run)
  --help, -h            show this help and exit
  --version, -V         print this shim's version and the bpy version, exit

notes:
  SCRIPT's directory is put on sys.path first, so the engine's sibling
  imports (`import look`, `import build`) resolve.
  Everything after -P is handed to the script unchanged, so
  `sys.argv.index('--')` still works.
  The `bpy` wheel is built for one Python version only (5.3.x is cp313,
  5.0.x is cp311); run this with the interpreter that has it, or point
  BLENDER_PYTHON at one.

examples:
  scripts/blender -b --factory-startup -P engine/story.py -- stories/group_project/story.json --tier none
  BLENDER_PYTHON=/tmp/v13/bin/python scripts/blender -b -P engine/story.py -- story.json --tier none
"""


def _say(stream, text):
    print(text, file=stream)


def main(argv):
    if argv[:1] in (["-h"], ["--help"]):
        _say(sys.stdout, USAGE.format(version=VERSION).rstrip())
        return 0

    if argv[:1] in (["-V"], ["--version"]):
        _say(sys.stdout, "blender_shim " + VERSION)
        try:
            import bpy
        except Exception as exc:  # ImportError or a missing shared library
            _say(sys.stderr, "bpy: not installed for {} ({})".format(sys.executable, exc))
            _say(sys.stderr, "install it with: {} -m pip install bpy".format(sys.executable))
            return 1
        _say(sys.stdout, "bpy " + bpy.app.version_string)
        return 0

    script = None
    i = 0
    while i < len(argv):
        if argv[i] in ("-P", "--python"):
            if i + 1 >= len(argv):
                _say(sys.stderr, "blender_shim: {} needs a script path after it".format(argv[i]))
                _say(sys.stderr, "run 'blender_shim --help' for usage")
                return 2
            script = argv[i + 1]
            i += 2
            continue
        i += 1

    if not script:
        _say(sys.stderr, "blender_shim: no -P script given")
        _say(sys.stderr, "run 'blender_shim --help' for usage")
        return 2

    if not os.path.isfile(script):
        _say(sys.stderr, "blender_shim: script not found: {}".format(script))
        return 2

    import bpy  # noqa: F401  (initialises Blender before the script runs)

    script = os.path.abspath(script)
    sys.path.insert(0, os.path.dirname(script))
    sys.argv = [script] + argv
    _say(sys.stderr, "blender_shim: bpy {} -> {}".format(bpy.app.version_string, script))
    runpy.run_path(script, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
