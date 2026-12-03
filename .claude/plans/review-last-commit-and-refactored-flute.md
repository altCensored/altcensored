# Plan: extend unique-tiebreaker sorts to remaining listings

## Context
Commit `cfae722` fixed OFFSET paging repeating/skipping rows: sorting on low-cardinality keys
(`deleted_date`, `view_count`, `view_count_ac`) leaves ties in arbitrary order, and Postgres may order
them differently per query (different LIMIT/OFFSET => different plan). Fix = append a unique column
(`MvVideo.id.desc()`) to every ORDER BY that feeds LIMIT/OFFSET.

## Review of cfae722
- Correct and minimal; `id` is the PK of `mv_video`/`mv_channel`/`playlist` (ytac.db models), so it is unique.
- Mixed tiebreaker styles exist: `id` (new) vs `extractor_data` (older: `videos_newest`, `channels_newest/deleted/limited`,
  video.py:220/308). Both are unique; `extractor_data` is a string (slower compare, but already used). Leave as is, no churn.
- Gaps (nits):
  1. Test only covers the 4 `videos_*` fns; `channels_*`, `channeli_videos_*`, category.py, playlists, users untested.
  2. Test asserts `"id DESC" in order or "extractor_data DESC"` - loose substring (would also pass on `view_count_ac DESC`? no, but fragile). Prefer asserting the *last* ORDER BY term.
  3. `channeli_videos_newest` etc. are cached 1h via `cache.memoize`; the fix only takes effect after cache expiry/flush (deploy note).
- Performance: unverified. Check `EXPLAIN` for the new composite sorts on 481k rows (mv_video is a materialized view; a
  composite index `(view_count DESC, id DESC)` etc. may be needed if the old single-col index was being used).

## Remaining sorts to fix (ties possible, no unique tiebreaker)
| Where | Sort key | Fix |
|---|---|---|
| `alt2/video.py:468` `search_latest` | `MvVideo.id.desc()` | already unique, no change |
| `alt2/video.py:474` `search_new` | `published.desc()` | add `, MvVideo.id.desc()` |
| `alt2/video.py:480` `search_popular` | `view_count.desc()` | add `, MvVideo.id.desc()` |
| `alt2/video.py:~461` `search` default | `ts_rank(...) DESC` text() | append `, mv_video.id DESC` (rank ties very common) |
| `alt2/video.py:416-422` channel/playlist/user search | `rank_c/p/u` | append `, mv_channel.id DESC` / `mv_playlist.id DESC` / `mv_altcen_user.id DESC` (users query is paged; channels/playlists unpaged but ordering stability still nice) |
| `alt2/playlist.py:38` | `Playlist.updated.desc()` | add `, Playlist.id.desc()` |
| `alt2/playlist.py:61` | `Playlist.view_counter.desc()` | add `, Playlist.id.desc()` |
| `alt2/user.py:312` | `Playlist.view_counter.desc()` | add `, Playlist.id.desc()` |
| `alt2/util.py:634` `users_popular` | `User.view_counter.desc()` | add `, User.id.desc()` |
| `alt2/util.py:518,626`, category.py:39, user.py:59/67/315 | `id.desc()` | already unique |
| `alt2/util.py:551` `channels_limited` | `limited.desc(), extractor_data.desc()` | already unique |
| `alt2/util.py:555` `channels_archived` | **no ORDER BY at all** | add `.order_by(MvChannel.id.desc())` (unordered + OFFSET = arbitrary pages) |
| `alt2/admin.py:292` channel table sort | user-chosen columns | append `MvChannel.id` after the loop (admin pagination uses `start`) |

Not changed: `sitemap.py` (already ordered by unique col), `admin.py` `func.random()` (intentional),
playlist/history/watchlater `case(...)` orderings (keyed on unique `extractor_data`; deterministic).

NULL note: `view_count`/`published` ordering in Postgres puts NULLs first on DESC; unchanged by this work (the
`nullslast` use on `deleted_date`/`view_count_ac` was already deliberate). Tiebreaker handles NULL ties too.

## Implementation steps
1. New branch off master (e.g. `fix-sort-tiebreakers-2`); never on master.
2. Apply the edits in the table (video.py, playlist.py, user.py, util.py, admin.py).
3. Extract a tiny helper only if it reduces repetition (optional): none required; keep one-line appends.
4. Tests (`tests/test_listings.py`): generalize the existing test into a parametrized check that, for each listing fn
   (videos_*, channels_*, channeli_videos_*, users_*) and the search/playlist routes' statements, the final ORDER BY term
   is a PK/unique column; add a DB-backed paging test (seed ties, assert page 1 ∪ page 2 has no duplicates) using existing
   `tests/seed.py` fixtures.
5. Commit to branch; report; wait for approval before push/merge (push also to codeberg + bbucket_key per CLAUDE.md).

## Verification
- `pytest tests/test_listings.py tests/test_util.py tests/test_playlist.py tests/test_user.py` locally.
- Integration against www2 test DB via `tests/run_www2.sh` (branch must be pushed first - needs approval).
- `EXPLAIN (ANALYZE)` on production read replica for `search_popular`, `users_popular`, new `channels_archived` order; add
  indexes only if a regression shows.
- After deploy (`sudo git fetch/merge --ff-only`, `systemctl reload gunicorn`), flush listing cache or wait 1h, then curl
  via the unix socket `/popular`, `/popular/page/2`, `/search/popular?q=...` and check for duplicate ids across pages.
