# Handoff to ytac: store the IA video filename

From the altCensored session, 2026-12-21. The work is in `ytac-suite/ytac-archive`
(read at `52e7c64`, 2026.12.21.3).

## Goal
The IA pass stores each item's video filename in `video.videofile`. altCensored can then drop
its live archive.org lookup (`get_ia_item` in `alt2/services/archive.py`), which calls IA and
writes to the database from a page visit.

## Today
- `refresh_ia` (`ytac_archive/maint/resync.py`) already reads the file list. It sets the IA flags
  and `thumbnail_ytdlp`, not `videofile`. Nothing in ytac or ytac-archive writes `videofile`.
- The player (`_resolve_video_url`, altCensored `alt2/video.py`) takes the name from `videofile`,
  else from the stem of `thumbnail_ytdlp` (if it is not a URL or `maxresdefault`), else does the
  live lookup. It strips the extension and tries `.webm`, `.mp4`, `.mkv`, `.ogv`.

## Change
In `refresh_ia`, when the item has a video file, set `video.videofile`.

- **Which files:** the existing `has_video` rule (`source == 'original'`, not `.part`), limited to
  `.webm .mp4 .mkv .ogv`. The player tries no other extension.
- **Which one, if several:** prefer a stem equal to the video ID, else the first in the list.
  (`get_video_files_2` in altCensored takes the last; nothing depends on that.)
- **Format:** the full name **with** extension, URL-quoted like the stored image name. The player
  runs `splitext` on it, so a name saved without extension is cut at its last dot
  (`get_ia_item` saves it that way today; don't copy that).
- **Don't clear it** when no file qualifies. A set `videofile` overrides the image name, and the
  flags already record "no video".

`refresh_ia` is shared by resync, `maint ia`, `maint deleted`, deleted sources, iascan and upload,
so this one change covers all of them. Check the direct `ia_exists = True` paths in `upload.py`
(upload success, "already on IA", arrived after timeout): those rows get no filename until a
later `refresh_ia`.

## Tests
`tests/test_resync.py`: id-named file preferred; other name stored quoted with extension;
`.part`, derivative and unsupported extensions ignored; no video file leaves `videofile` as is.

## Backfill
Production, listed IA videos (`mv_video`, `ia_exists`, not `ia_novideo`), 2026-12-21:

| Group (no `videofile`, not on AC) | Videos |
|---|---|
| total | 412,242 |
| image stem = video ID | 181,278 |
| other image stem (probably matches the video, not verified) | 230,534 |
| image is `__ia_thumb.jpg`: player asks for `__ia_thumb.mp4`, so likely broken now | 424 |
| no usable image (live lookup) | 6 |

The code change only fills rows as `refresh_ia` next visits them. Decide with the user how to
backfill: the 424 and the 6 first; a full pass is one IA request per video. Run the query again
before using these numbers. A production write needs a backup and the user's OK.

## altCensored side (not part of this task)
Remove `get_ia_item` only after the change is released and the 424 and 6 are filled. The app's
models don't change (`videofile` exists), so no schema change or ytac upgrade is needed.
