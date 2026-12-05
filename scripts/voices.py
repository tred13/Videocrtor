"""Build the voice track of a story: one Chatterbox line per beat, placed at its beat time.

The engine renders pictures only; this stage adds speech and muxes the two together.

    python3 scripts/voices.py stories/group_project/story.json --video stories/group_project/preview.mp4

Voice settings per character live in voices/voices.json. A character without a reference
clip uses Chatterbox's built-in voice, coloured by its seed/exaggeration/cfg_weight/
temperature: that is a variation, not a different person. Distinct voices need a short
reference WAV per character under voices/refs/.
"""
import argparse, json, math, os, shutil, struct, subprocess, sys, tempfile, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RHUBARB = os.environ.get('RHUBARB_BIN') or shutil.which('rhubarb') or ''   # https://github.com/DanielSWolf/rhubarb-lip-sync


def energy_shapes(path, step=0.04):
    """Mouth shapes from the WAV's own loudness, used when Rhubarb is missing: open on a voiced 40 ms, closed on a gap.
    Coarser than phonemes but still driven by the audio, so the mouth can never run on a timer against the voice."""
    with wave.open(str(path), 'rb') as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        return []
    import array
    a = array.array('h'); a.frombytes(raw)
    if ch > 1: a = a[::ch]
    win = max(1, int(step * sr))
    levels = [max(abs(v) for v in a[i:i + win]) for i in range(0, len(a) - win, win)]
    if not levels:
        return []
    loud = max(levels); quiet = sorted(levels)[len(levels) // 10]
    on = quiet + (loud - quiet) * 0.22
    if loud - quiet < max(64, loud * 0.05):   # flat or clipped line: no contrast to split on, open above half the peak
        on = loud * 0.5
    cues, last = [], 'X'
    for i, lv in enumerate(levels):
        shape = 'C' if lv > on else 'X'
        if shape != last:
            cues.append([round(i * step, 3), shape]); last = shape
    return cues


def rhubarb_shapes(path, fps=24):
    """Mouth shapes for one spoken WAV, from Rhubarb Lip Sync (A-F + X silence), as [[seconds, shape], ...].
    Rhubarb is the reference tool for this: it reads the audio, not the text, so the mouth follows what was actually
    spoken rather than a guessed rhythm. Returns [] when Rhubarb is not installed (the render then flaps on a timer)."""
    if not RHUBARB:
        return []
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / 'cues.json'
        r = subprocess.run([RHUBARB, '-f', 'json', '--machineReadable', '--extendedShapes', 'GHX',
                            '-o', str(out), str(path)], capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            print(f'  rhubarb failed on {path.name}: {(r.stderr or r.stdout).strip()[:200]}')
            return []
        data = json.loads(out.read_text(encoding='utf-8'))
    cues, last = [], None
    for cu in data.get('mouthCues', []):
        shape = cu['value']; t = round(float(cu['start']), 3)
        if shape != last:
            cues.append([t, shape]); last = shape
    return cues


def timeline(story):
    """Every spoken line with its absolute start in the joined video."""
    lines, start = [], 0.0
    for sc in story['scenes']:
        for b in sc.get('beats', []):
            say = b.get('say')
            if not say:
                continue
            lines.append({'who': b['who'], 'text': say, 'start': round(start + float(b['t']), 3),
                          'talk': float(b.get('talk') or max(0.6, 0.06 * len(say)))})
        start += float(sc['seconds'])
    return lines, round(start, 3)


def voice_table():
    p = ROOT / 'voices' / 'voices.json'
    data = json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
    return data.get('characters', {}), data.get('defaults', {})


def settings_for(who, chars, defaults):
    c = chars.get(who, {})
    out = {'seed': int(c.get('seed', defaults.get('seed', 42))),
           'exaggeration': float(c.get('exaggeration', defaults.get('exaggeration', 0.5))),
           'cfg_weight': float(c.get('cfg_weight', defaults.get('cfg_weight', 0.5))),
           'temperature': float(c.get('temperature', defaults.get('temperature', 0.8))),
           'pitch': float(c.get('pitch', defaults.get('pitch', 0.0))),
           'reference': c.get('reference') or ''}
    if out['reference'] and not (ROOT / out['reference']).exists():
        print(f'  voice: {who}: reference {out["reference"]} missing, using the built-in voice')
        out['reference'] = ''
    return out


def apply_pitch(path, semitones, sr):
    """Shift the pitch of a line without changing its length: the mouth timing stays valid.
    asetrate + atempo is a formant-shifting shift, not a re-synthesis: it separates two characters
    enough to hear the difference, and a real reference clip is still the better answer."""
    if not semitones:
        return path
    k = 2.0 ** (semitones / 12.0); tmp = path.with_name(path.stem + '_p.wav')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(path), '-af',
                    f'asetrate={int(sr * k)},aresample={sr},atempo={1 / k:.6f}', str(tmp)], check=True)
    os.replace(tmp, path)
    return path


def write_wav(path, samples, sr):
    """int16 mono WAV from float samples in [-1, 1]."""
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b''.join(struct.pack('<h', max(-32768, min(32767, int(s * 32767)))) for s in samples))


def trim_leading_silence(path, sr_hint=None):
    """Cut the dead air before a line starts, so the mouth opens on the first sound, not 100-400 ms before it.
    Chatterbox pads every take; the engine places the WAV at the beat time, so that pad made the mouth lead the voice
    (and a late onset made it trail). Rhubarb cues are read AFTER this, so they stay on the audio either way."""
    with wave.open(str(path), 'rb') as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        return 0.0
    import array
    a = array.array('h'); a.frombytes(raw)
    if ch > 1: a = a[::ch]
    peak = max(1, max(abs(v) for v in a[:sr])) if len(a) > sr else 1
    thresh = max(250, int(peak * 0.04))
    start = next((i for i, v in enumerate(a) if abs(v) > thresh), 0)
    pre = int(0.03 * sr)   # 30 ms of the breath before the first consonant: cutting it flush clicks
    start = max(0, start - pre)
    if start < int(0.02 * sr):
        return 0.0         # already tight
    kept = a[start:]
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(kept.tobytes())
    return round(start / sr, 3)


def wav_seconds(path):
    """Real spoken length of a line, as the mouth animation has to match it."""
    with wave.open(str(path), 'rb') as w:
        return round(w.getnframes() / float(w.getframerate()), 3)


def sync_story(story, made, sp, shapes=None):
    """Write story.synced.json: every talk beat carries the length Chatterbox actually spoke.
    The engine mouth follows 'talk', so the render has to run on this file, not on the authored one."""
    out = json.loads(json.dumps(story)); beats = [(i, j, b) for i, sc in enumerate(out['scenes'])
                                                 for j, b in enumerate(sc.get('beats', [])) if b.get('say')]
    rows, clamped, overrun = [], [], []
    for idx_n, ((i, j, b), (p, ln, _s, _sr)) in enumerate(zip(beats, made)):
        raw = wav_seconds(p); talk = min(6.0, max(0.2, round(raw, 2)))
        if talk != round(raw, 2):
            clamped.append((ln['who'], ln['text'], raw, talk))
        b['talk'] = talk
        if shapes is not None and shapes.get(idx_n):
            b['visemes'] = [[round(min(float(t), talk), 3), sh] for t, sh in shapes[idx_n]]
        rows.append((ln['start'], ln['who'], float(story['scenes'][i]['beats'][j].get('talk') or 0), talk, ln['text']))
        nxt = min([x['t'] for x in out['scenes'][i]['beats'] if x.get('t', 0) > b['t']] + [float(out['scenes'][i]['seconds'])])
        if b['t'] + talk > nxt + 0.05:
            overrun.append((ln['who'], ln['text'], round(b['t'] + talk - nxt, 2)))
    dst = sp.with_name(sp.stem + '.synced.json')
    dst.write_text(json.dumps(out, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'\ntalk  start   who      was  ->  real   text')
    for start, who, was, real, text in rows:
        flag = '  (clamped)' if any(c[1] == text for c in clamped) else ''
        print(f'      {start:6.2f}  {who:<8} {was:5.2f} -> {real:5.2f}   {text}{flag}')
    for who, text, extra in overrun:
        print(f'  WARN {who} overruns the next beat by {extra:.2f}s: "{text}" - spacing in story.json is too tight')
    print(f'SYNC {dst}')
    return dst


def stub_line(text, seconds, sr=24000, pitch=170.0):
    """A tone of the line's length - a dry run of the timing without loading the model."""
    n = int(seconds * sr)
    return [0.18 * math.sin(2 * math.pi * pitch * i / sr) for i in range(n)], sr


def real_lines(lines, chars, defaults, device, outdir):
    import torch
    from chatterbox.tts import ChatterboxTTS
    print(f'chatterbox: loading on {device}')
    model = ChatterboxTTS.from_pretrained(device=device)
    made = []
    for i, ln in enumerate(lines):
        s = settings_for(ln['who'], chars, defaults)
        torch.manual_seed(s['seed'])
        wav = model.generate(ln['text'], audio_prompt_path=s['reference'] or None,
                             exaggeration=s['exaggeration'], cfg_weight=s['cfg_weight'],
                             temperature=s['temperature'])
        p = outdir / f'line{i:02d}_{ln["who"]}.wav'
        write_wav(p, wav.squeeze(0).cpu().tolist(), model.sr)
        apply_pitch(p, s['pitch'], model.sr)
        made.append((p, ln, s, model.sr))
        print(f'  {i:02d} {ln["who"]:<8} {ln["start"]:>6.2f}s  {ln["text"]}')
    return made


def stub_lines(lines, chars, defaults, outdir):
    made = []
    for i, ln in enumerate(lines):
        s = settings_for(ln['who'], chars, defaults)
        samples, sr = stub_line(ln['text'], ln['talk'], pitch=140 + 40 * (s['seed'] % 5))
        p = outdir / f'line{i:02d}_{ln["who"]}.wav'
        write_wav(p, samples, sr)
        apply_pitch(p, s['pitch'], sr)
        made.append((p, ln, s, sr))
        print(f'  {i:02d} {ln["who"]:<8} {ln["start"]:>6.2f}s  {ln["text"]}')
    return made


def build_track(made, total, out):
    """Place every line at its start time and mix them into one track of the story's length."""
    args, filt, labels = [], [], []
    for i, (p, ln, _s, _sr) in enumerate(made):
        args += ['-i', str(p)]
        ms = int(round(ln['start'] * 1000))
        filt.append(f'[{i}:a]aresample=48000,adelay={ms}|{ms}[a{i}]')
        labels.append(f'[a{i}]')
    filt.append(''.join(labels) + f'amix=inputs={len(made)}:normalize=0:dropout_transition=0,'
                f'apad,atrim=0:{total},alimiter=limit=0.95[out]')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *args, '-filter_complex', ';'.join(filt),
                    '-map', '[out]', '-ar', '48000', '-ac', '1', str(out)], check=True)
    return out


def mux(video, audio, out):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(video), '-i', str(audio),
                    '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac',
                    '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(out)], check=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('story')
    ap.add_argument('--video', default='', help='rendered mp4 to add the voices to (default: <tier>.mp4 beside the story)')
    ap.add_argument('--tier', default='preview')
    ap.add_argument('--out', default='', help='final mp4 (default: <name>/<tier>_final.mp4)')
    ap.add_argument('--device', default='cuda' if _has_cuda() else 'cpu')
    ap.add_argument('--stub', action='store_true', help='tones instead of speech: checks the timing only')
    ap.add_argument('--sync', action='store_true', help='speak every line, measure it, write <story>.synced.json and stop before muxing: render that file, then run again with --reuse')
    ap.add_argument('--reuse', action='store_true', help='do not speak again: build the track from the WAVs already in <story>/voice/')
    a = ap.parse_args()

    sp = Path(a.story).resolve()
    story = json.loads(sp.read_text(encoding='utf-8'))
    d = sp.parent
    chars, defaults = voice_table()
    lines, total = timeline(story)
    if not lines:
        sys.exit('no spoken lines in this story')
    print(f'{len(lines)} lines | {total:.1f}s | characters: {", ".join(sorted({l["who"] for l in lines}))}')

    outdir = d / 'voice'; outdir.mkdir(exist_ok=True)
    if a.reuse:
        made = []
        for i, ln in enumerate(lines):
            p = outdir / f'line{i:02d}_{ln["who"]}.wav'
            if not p.exists():
                sys.exit(f'--reuse needs the spoken lines already there: {p} is missing (run the sync step first)')
            made.append((p, ln, {}, 0))
    else:
        made = stub_lines(lines, chars, defaults, outdir) if a.stub else real_lines(lines, chars, defaults, a.device, outdir)
    if a.sync:
        trimmed = [trim_leading_silence(p) for p, _l, _s, _r in made]   # the mouth starts on the first sound, not on the pad
        if any(trimmed):
            print('trimmed lead-in silence: ' + ', '.join(f'{t:.2f}s' for t in trimmed if t))
        shapes = {n: (rhubarb_shapes(p) or energy_shapes(p)) for n, (p, _l, _s, _r) in enumerate(made)}   # Rhubarb phonemes; loudness when it is missing
        got = sum(1 for v in shapes.values() if v)
        print(('lip sync: Rhubarb phonemes for %d/%d lines' if RHUBARB else
               'lip sync: rhubarb missing -> loudness-driven mouth for %d/%d lines (install it for phoneme shapes: '
               'https://github.com/DanielSWolf/rhubarb-lip-sync/releases)') % (got, len(made)))
        report = [(ln['start'], ln['who'], ln['talk'], wav_seconds(p), len(shapes[n]))
                  for n, (p, ln, _s, _r) in enumerate(made)]
        drift = [abs(real - was) for _st, _w, was, real, _c in report if was > 0]
        print('SYNC REPORT  start  who       authored  spoken  cues')
        for st, who, was, real, cues in report:
            print(f'             {st:6.2f}  {who:<8}  {was:5.2f}  {real:5.2f}  {cues:4d}'
                  + ('' if cues else '   <- no shapes: mouth will flap, not read the sound'))
        if drift:
            print(f'SYNC REPORT  mean |authored - spoken| = {sum(drift) / len(drift):.2f}s, worst {max(drift):.2f}s')
        no_cues = sorted({r[1] for r in report if not r[4]})
        print('SYNC VERDICT ' + ('rhubarb ' + ('OK' if not no_cues else f'PARTIAL: no cues for {no_cues}') if RHUBARB
                                 else 'rhubarb MISSING -> mouth is a guess, install it before judging lip sync'))
        sync_story(story, made, sp, shapes)

    track = build_track(made, total, outdir / 'voice_track.wav')
    print('track:', track)
    if a.sync:
        print(f'next: render {sp.stem}.synced.json, then rerun with --reuse --video <tier>.mp4')
        return

    video = Path(a.video) if a.video else d / f'{a.tier}.mp4'
    if not video.exists():
        sys.exit(f'no video at {video} - render first, or pass --video')
    out = Path(a.out) if a.out else d / f'{a.tier}_final.mp4'
    mux(video, track, out)
    dur = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of',
                          'csv=p=0', str(out)], capture_output=True, text=True).stdout.strip()
    print(f'FINAL {out} | {float(dur):.1f}s')


def _has_cuda():
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


if __name__ == '__main__':
    main()
