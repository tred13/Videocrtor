"""check_update.py - is a newer NoCodeHack engine on GitHub? Reads one public file (the version number); sends nothing.
  python tools/check_update.py      -> "UPDATE <new> (you have <old>)" or "OK <version>"; offline/any error -> "OK (no check)"."""
import urllib.request
from pathlib import Path

URLS = ('https://raw.githubusercontent.com/nocodehack/nocodehack-roblox-engine/main/skills/roblox-engine/engine/VERSION',
        'https://gitlab.com/nocodehack.io/nocodehack-roblox-engine/-/raw/main/skills/roblox-engine/engine/VERSION',
        'https://guide.nocodehack.io/roblox-engine/VERSION')  # GitHub, then the GitLab mirror, then own site


def ver(s): return tuple(int(x) for x in s.strip().split('.'))


if __name__ == '__main__':
    mine = (Path(__file__).resolve().parents[1] / 'VERSION')
    mine = mine.read_text().strip() if mine.exists() else '0.0.0'
    new = None
    for u in URLS:
        try: new = urllib.request.urlopen(u, timeout=5).read().decode().strip(); ver(new); break
        except Exception: new = None
    if not new: print('OK (no check)'); raise SystemExit
    ok = ver(new) > ver(mine)
    print(f'UPDATE {new} (you have {mine})' if ok else f'OK {mine}')
