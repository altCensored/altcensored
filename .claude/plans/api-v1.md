# Public API v1 (simplified, modelled on Filmot)

Reference: https://filmot.com/openapi.json (Filmot API v1: `X-API-Key` header, monthly credits, `X-API-Credit-*` response headers, `429` over quota).

Goal: a cheap JSON path for scrapers and tools, a reason to register (a key needs a verified account), and a correct answer to "does altCensored have this video?" for finder tools.

Status: design under review, step by step (video, channel, key, credits and availability route agreed; two small questions open). No code yet.

## Endpoints (base `/api/v1`, JSON only)

| Endpoint | Credits | Notes |
|---|---|---|
| `GET /videos?id=a,b,c` | 1 | Up to 50 IDs. Unknown IDs omitted. |
| `GET /channels?id=UC..,UC..` | 1 | Up to 20 IDs. Unknown IDs omitted. |
| `GET /channels/<id>/videos?page=` | 1 per page | 50 per page, newest first (same query as the channel page, `channeli_videos_newest`). No page cap; credits are the only limit. |

Out of scope: search (no subtitle text in the DB; metadata search not wanted), CSV/ZIP export, paid tiers.

## Video object

Source: `MvVideo` (only `allow = true` rows; includes `limited`). Data can lag until `ytac_refresh` runs.

Base fields: `id` (extractor_data), `title`, `uploaddate` (published), `duration`, `channelid` (source_extractor_data), `channelname` (source_title), `deleted`, `deleteddate`, `limited`, `ac`, `ia`, `watch`.

Optional via `columns=`: `description`, `category`, `viewcount` (YouTube count), `tags`. `view_count_ac` is not exposed.

Availability (booleans only, never file URLs):
```json
"ac": {"available": true},
"ia": {"available": false, "reason": "dark"},
"watch": "https://altcensored.com/watch?v=<id>"
```
- `ac.available` = `ac_exists` flag. No live S3 check (too slow for 50 IDs); the page keeps its own check.
- `ia.available` = a filename is on record (`videofile` or derived from the thumbnail) and none of `ia_dark`, `ia_restricted`, `ia_loggedin`, `ia_novideo` is set. `reason` is one of `dark`, `restricted`, `loggedin`, `novideo`, `unknown`. It means "on record", not "archive.org serves it now".
- No `videofile`, S3 path, `archive.org/download/...` link or IA item link in any response. The AC path is guessable from the ID, so protecting the files is the video server's job (separate check, outside this repo).

## Channel object

Source: `MvChannel`. Includes removed channels (their `allow = false` is set automatically by ytac on removal, not a block).

Fields: `id` (extractor_data), `name` (title), `handle` (uploader_id, to confirm), `joindate` (published_at), `subcount` (channel_follower_count), `totalviewcount` (view_count), `videocount` (videos we serve for the channel, from `mv_video`; matches `/channels/<id>/videos`), `youtubevideocount` (video_count: YouTube's own count at last sync), `lastvideodate` (newest_video), `deleted`, `deleteddate`, `deletedreason`, `limited`. Optional `description`.

Archive counts (`total`, `archived`, `archive_full`, `archive_part`) are NOT exposed (decided). Never exposed: `delta`, `added_date`, `*_was`, `archive_latest`, `url`, thumbnail URLs.

## Key (decided: stateless, no schema change)

`ac_<userid>_<hmac>` where hmac = HMAC-SHA256(`SECRET_KEY`, `userid:version`), truncated. `version` is an int in `altcen_user.settings` (jsonb); Regenerate bumps it. Only email-verified users get a key. The key is shown once, when created or regenerated, never again; a lost key is regenerated.

UI (decided, final): a separate "API key" section on `/settings/update_user` (`alt2/settings.py`, `templates/settings/settings_user_update.html`), below the account form, with its own POST route (CSRF; not part of the account form). Create/Regenerate button, the new key shown once with a copy button, and this month's credits used of 1000. Private, logged-in only. Eye-catching: `ion-md-key` icon (Ionicons v4) and bold text "API-Keys". Not on the public `/user/<username>` page; no new icon on `/settings/` (keeps the three-header layout).

A Redis flush never breaks keys (they are computed, not stored); it only resets the usage counters, which gives everyone a fresh allowance.


## Credits

- Redis counter `apicred:<userid>:<YYYYMM>`, TTL to the end of the month, free allowance from config (1000/month, decided).
- Response headers: `X-API-Credit-Cost`, `X-API-Credits-Remaining`, `X-API-Credits-Reset`. Over quota: `429` JSON with `cost`, `used`, `limit`, `remaining`, `reset_at`.
- Best effort: Redis uses RDB snapshots only (no AOF), so a crash can return up to an hour of used credits. A clean restart saves a final snapshot.
- Never run `redis-cli flushall` once this ships: it refills every user's credits. Clear only cache keys.

## Requirements

1. Check key (one HMAC) and credits (Redis) before any database work. No/invalid key = `401`, cheap.
2. Enforce the caps above (50 / 20 IDs, 50 per page); reject larger requests with `400`.
3. Keep the Flask-Limiter per-IP limit on the API blueprint.
4. nginx must exempt `/api/v1/*` from Anubis (outside this repo; separate note).
5. No response may contain `videofile`, a storage path or a download URL.
6. Mention the API in `robots.txt`/about so scrapers use it.

## Open availability route (decided: yes)

`GET /api/v1/availability/<id>`: no key, no credits. Returns only `{id, ac, ia, watch}` (same booleans as above). One indexed `MvVideo` row; per-IP rate limit and a short cache. Exists so finder tools that will not register can list us correctly.

## Decided

- Stateless key (no schema change); 1000 free credits per month.

## Open questions

- None. The nginx/Anubis exemption is written up for Claude ops in `.claude/plans/api-v1-nginx-note.md`.

## Tests

Valid/invalid/missing key, unverified user, regenerated key stops working, credit decrement and headers, 429 at quota, ID caps, hidden videos (`allow = false`) excluded, `limited` and removed channels included, channel pagination without cap, no file URL or filename in any response.
