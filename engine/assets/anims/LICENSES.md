# assets/anims licences

`walk/` and `run/` are hand-built by `engine/tools/make_cycle.py` (measured off the user's reference loops); no third-party files.
`walk_cmu/`, `wave_hello/` and `punch/` are derived from the CMU Graphics Lab Motion Capture Database (http://mocap.cs.cmu.edu),
converted by `engine/tools/amc_to_anim.py`. Downloaded 2026-12-05.

## CMU Motion Capture Database - subject 02, subject 141
Terms (mocap.cs.cmu.edu, "free for all uses"; https://mocap.cs.cmu.edu/faqs.php): the data is free for commercial and
non-commercial use; the files themselves may not be resold as-is. Only the joint rotations are kept here, resampled to
30 fps and reduced to the six R6 parts; the original ASF/AMC files are not redistributed.

- walk_cmu/ <- subjects/02/02.asf + 02_01.amc, 0.99-2.08 s (one full stride, loops)
- punch/ <- subjects/02/02.asf + 02_05.amc, 2.33-3.58 s (right straight punch, arm returns)
- wave_hello/ <- subjects/141/141.asf + 141_16.amc, 0.05-2.05 s ("wave hello", arm returns to rest)
