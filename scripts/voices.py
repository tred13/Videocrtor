"""Build the voice track of a story: one Chatterbox line per beat, placed at its beat time.

The engine renders pictures only; this stage adds speech and muxes the two together.

    python3 scripts/voices.py stories/group_project/story.json --video stories/group_project/preview.mp4

Voice settings per character live in voices/voices.json. A character without a reference
clip uses Chatterbox's built-in voice, coloured by its seed/exaggeration/cfg_weight/
temperature: that is a variation, not a different person. Distinct voices need a short
reference WAV per character under voices/refs/.
"""
import argparse, json, math, os, struct, subprocess, sys, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
           'reference': c.get('reference') or ''}
    if out['reference'] and not (ROOT / out['reference']).exists():
        print(f'  voice: {who}: reference {out["reference"]} missing, using the built-in voice')
        out['reference'] = ''
    return out


def write_wav(path, samples, sr):
    """int16 mono WAV from float samples in [-1, 1]."""
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b''.join(struct.pack('<h', max(-32768, min(32767, int(s * 32767)))) for s in samples))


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
    made = stub_lines(lines, chars, defaults, outdir) if a.stub else real_lines(lines, chars, defaults, a.device, outdir)

    track = build_track(made, total, outdir / 'voice_track.wav')
    print('track:', track)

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
