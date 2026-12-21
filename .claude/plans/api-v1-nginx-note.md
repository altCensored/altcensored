# Note for Claude ops: nginx for the altCensored API (`/api/v1/`)

Node: www. File: `/etc/nginx/includes/www.conf`, server block `server_name altcensored.com`.

## Why

altCensored is adding a public JSON API under `/api/v1/` (API-key header `X-API-Key`; app-side credits per key). API clients cannot solve the Anubis challenge, so today every call would get the 307 to `/.within.website/`. The path must bypass Anubis. The app checks the key and the credits before touching the database, so a request with no valid key is cheap.

## What to add

One new `location`, next to `location ^~ /embed/` (same pattern: Anubis off, proxy straight to the app). It must come before `location /` is reached; a `^~` prefix location does that.

```nginx
    location ^~ /api/v1/ {
      if ($any_block) { return 444; }
      limit_req zone=flood_guard64 burst=60 nodelay;
      auth_request off;
      include includes/proxy_all.conf;
      include includes/proxy_header.conf;
      proxy_redirect off;
      proxy_set_header Host $http_host;
      proxy_pass http://app_server;
    }
```

Notes:
- `$any_block` keeps blocked ASNs, countries, IPs and UAs out, as on every other location.
- `limit_req flood_guard64` is the existing unconditional per-IP flood shield (30r/s). Do NOT include `includes/rl_anon.conf` (pre_login, 10r/m): it would throttle legitimate keyed clients far too hard. Per-key limits are enforced by the app.
- nginx runs `limit_req` only in the first matching location, so the limit must be in this location itself.
- Only `/api/v1/` is exempted. The existing `/api/ping-view/` and `/api/video-sources/` stay as they are (they are served through `location /` with Anubis).

## Keyless availability route

`GET /api/v1/availability/<id>` takes no key and is covered by the same location. If you want a tighter limit on it than on keyed calls, add a nested location before the block above:

```nginx
    location ^~ /api/v1/availability/ {
      if ($any_block) { return 444; }
      limit_req zone=flood_guard64 burst=20 nodelay;
      include includes/rl_anon.conf;
      auth_request off;
      include includes/proxy_all.conf;
      include includes/proxy_header.conf;
      proxy_redirect off;
      proxy_set_header Host $http_host;
      proxy_pass http://app_server;
    }
```
(Here `rl_anon.conf` adds the 10r/m anonymous limit, which is not wanted on the keyed routes but fits a keyless lookup. Pick the numbers you prefer.)

## Verify (after `nginx -t` and reload)

```
curl -s -o /dev/null -w '%{http_code}\n' https://altcensored.com/api/v1/videos?id=x          # expect 401 from the app (no key), not 307
curl -s -o /dev/null -w '%{http_code}\n' https://altcensored.com/api/v1/availability/dQw4w9WgXcQ   # expect 200 or 404, not 307
```
Other paths must still return the Anubis 307 for anonymous clients.

## Not part of this change

- Do not change Redis config. The app keeps credit counters in Redis DB 1 (`apicred:*`); a `flushall` would reset them (only gives users a fresh allowance, keys keep working).
- Video-server protection for `videos.altcensored.com` is a separate question.
