# voices/refs licences

Every clip here is an 8 s excerpt of a **public domain** LibriVox recording, taken from
[Short Poetry Collection 282](https://archive.org/details/spc282_2612_librivox).
The item's own licence field reads `creativecommons.org/publicdomain/mark/1.0/`, so the
recordings are free for any use, including commercial, with no attribution required.
Attribution is given anyway, because a reader deserves to be named.

Nothing here was synthesised, cloned from a public figure, or taken from a film or game.
Each clip is one reader, one clean voice, normalised to -1 dBFS peak, 8.0 s, 24 kHz mono.

| file | reader | poem | measured pitch | what it sounds like | use it for |
| --- | --- | --- | --- | --- | --- |
| `voice_deep_102.wav` | td | Absence | 102 Hz | lowest and calmest of the set, slow delivery | villain, coach, parent, old man, deep narrator |
| `voice_low_136.wav` | ehb | Sonnet 3 | 136 Hz | low adult, measured and level | teacher, boss, serious sidekick, doctor |
| `voice_mid_146.wav` | pfs | The Skeleton in Armor | 146 Hz | mid-low adult, storytelling warmth | narrator, older brother, shopkeeper |
| `voice_mid_166.wav` | ids | Address to a Haggis | 166 Hz | middle register, quick and casual | teen boy, student, class clown |
| `voice_bright_183.wav` | asm | Pirates | 183 Hz | bright and energetic | excited kid, sports kid, announcer |
| `voice_bright_195.wav` | eef | Demon Gibblet | 195 Hz | bright young adult | teen girl, reporter, best friend |
| `voice_light_211.wav` | mlm | Gifts | 211 Hz | light and soft | young girl, quiet friend, child |
| `voice_light_226.wav` | mm | Wanderer | 226 Hz | highest of the set, airy | small child, cartoon sidekick |

Pitch is measured, not guessed: median F0 over the voiced frames of the clip, by
autocorrelation. It tells you the register; the column beside it tells you the archetype.
Listen to a clip before you commit a character to it — the register is objective, the
"feels right for a villain" part is a judgement.

## Picking voices for a cast

- Spread the cast across the table. Two characters within ~15 Hz of each other blur into
  one person on a phone speaker; the table is sorted so neighbours differ by more than that.
- One reference per character. Two characters pointing at the same file give one voice.
- `pitch` in `voices/voices.json` is relative to the reference: leave it at `0.0` when a
  reference is present, and reserve it for characters that have no reference at all.
- Short lines carry tone, not identity: a 3-word line sounds the same whoever says it.
  Give the low and the high voice the lines that matter.

## Adding your own

Drop a WAV in this folder and point a character at it:

```json
"Sara": { "reference": "voices/refs/sara.wav", "seed": 44, "pitch": 0.0 }
```

Requirements: one speaker, no music or room echo, 3 to 10 seconds, mono, 16 kHz or better,
and a licence you can prove. Keep the source and licence line in this file next to the
entry, the same way the table above does.
