# Incident: Blu-ray conversion copied looping decoy playlists

> **Sanitized incident report.** The failing workflow is my own media-library post-processing
> step, not OpenClaw itself. I investigated and fixed it with Claude Code. Titles, file names,
> paths, and logs are left out on purpose. Sizes are rounded and illustrative.

## Summary

After a download finishes, my media workflow converts Blu-ray disc folders into single video
files and then deletes the disc folders. On several concert discs it chose the wrong title. The
discs contained **decoy playlists**: one short clip listed about 200 times, so each claimed to
be a 10-hour programme. The converter picked "the longest playlist" as the main title, wrote
60–190 GB files of the same clip looping, and filed the real concert as an extra.

No original data was lost: the real concert had also been converted, and the disc folders were
only deleted after every output passed its check. But the library used about **700 GB more**
than it should have, and the main entry for each concert played a loop.

## Timeline (relative, sanitized)

| Step | Result |
|---|---|
| Download finished, conversion hook started | ✅ |
| Playlists read, main title chosen | ❌ chose a 200× looping decoy as the main title |
| Lossless copy of each chosen playlist | ✅ (technically correct copies of the wrong thing) |
| Length check of each output against its playlist | ✅ passed, which is why it wasn't caught |
| Disc folders deleted | ✅ only after all checks passed |
| Noticed in the library: main video loops, real concert listed as "extra 1" | ❌ |
| Conversions in progress stopped, half-written files removed | ✅ |
| Real concert renamed into place, loop files deleted, fixed converter rerun one disc at a time | ✅ |

## Root cause

Two rules were each reasonable on their own:

1. **Main title = longest playlist.** True for ordinary discs, false for discs that ship decoys.
2. **Verify each output against its playlist's length.** This proves the copy is complete. It
   cannot prove the *playlist* was the right one, because the check compares the output with
   the same input that was chosen wrongly.

A decoy is easy to recognise once you look at the clip list rather than the duration: a real
programme plays each clip once, while a decoy repeats one clip over and over.

A second, smaller bug showed up during clean-up. Disc folders with generic names such as
`BDROM` produced output files named `BDROM`. The fix names those after the folder above them.

## Fix

- A playlist where **at least half the entries repeat an earlier clip** is skipped before the
  main title is chosen, however long it claims to be. See `is_decoy` in
  [`demo/media_library.py`](../demo/media_library.py).
- Generic disc-folder names take their parent folder's name.
- The clean-up was a reviewed one-off script: stop the running conversions, remove half-written
  temporary files, keep the real title and delete the loops, then rerun the fixed converter one
  disc at a time.

## Follow-up: stale "converting" status

Stopping the conversions mid-run left their status as "converting" for good, so the status view
claimed work was happening when nothing was. The status view now checks whether the job's lock
file is actually held. If not, the job shows as **waiting** instead of converting.

## Prevention and tests

- `test_loop_of_one_clip_is_a_decoy` and `test_decoy_never_wins_even_if_longest`: a decoy is
  never chosen, even when it is the longest playlist.
- `test_real_programme_is_not_a_decoy`: ordinary multi-clip titles are unaffected.
- `test_truncated_copy_keeps_the_disc`: a failed check still leaves the original disc in place.

## Lessons

- **A check that compares an output with its own input can't catch a wrong choice of input.**
  Verification needs at least one test that is independent of the decision being checked.
- **Destructive steps stay last.** Deleting the disc folders only after every check passed is
  why this cost disk space, not data.
- **Status must reflect reality, not the last thing written.** A recorded "converting" means
  nothing unless something is still holding the job.
