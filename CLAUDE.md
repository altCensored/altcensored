# CLAUDE.md

After pushing to `origin` (GitHub), also push to `codeberg` and `bbucket_key` (Bitbucket).

## Deploying

- the app runs from `/opt/altcen/altcensored` (branch `master`), served by `gunicorn.service` as root.
- The checkout is root-owned, so use `sudo git` there (plain `git` as `lc` fails with "dubious ownership").
- Update: `ssh lc@100.64.0.2` (not needed when already on www, which is that node), then in the checkout `sudo git fetch origin master && sudo git merge --ff-only FETCH_HEAD`, then `sudo systemctl reload gunicorn` (graceful SIGHUP).
- When ytac changes the schema, upgrade ytac in `/opt/altcen/altcensored/venv` in the same step (check `sudo venv/bin/pip show ytac`), or pages 500: the app's models come from that package. Command, in the checkout: `sudo venv/bin/pip install "ytac @ git+file:///home/lc/src/ytac-suite/ytac@<commit>"`.
- Verify through the socket, since the public host answers curl with an Anubis 307: `curl --unix-socket /run/gunicorn.sock -H 'Host: altcensored.com' -H 'X-Forwarded-Proto: https' http://localhost/<path>`.
- The reload is graceful, so a request sent right after it may still get the old code: check again before concluding a change failed.
- To check playback, call `/api/video-sources/<id>` through the socket (the `/watch` HTML has no video file URL), then range-request `<video_url>.mp4` or `.webm`.
- `RuntimeError: greenlet is being finalized` tracebacks right after a reload come from old workers exiting, not from the new code.


Push to `codeberg` and `bbucket_key` without `-u`: keep the branch's upstream on `origin`, or `gh pr create` fails with `could not resolve remote "bbucket_key"`.

After merging a PR, also delete the branch on `codeberg` and `bbucket_key`: `gh pr merge --delete-branch` only removes it from `origin`.

Merge, then clean up with `&&`, never `;`: a draft PR makes `gh pr merge` fail, and `;` would still delete the local, `codeberg` and `bbucket_key` branches. Run `gh pr ready` first.

Page data is cached in Redis (`cache.memoize`, 1 hour, e.g. `channeli`), so a changed row can keep serving for an hour. To clear the cache, run `redis-cli -n 1 flushdb` (DB 1 holds the cache and rate limiter only). Never `flushall`: it also wipes DB 0, the API credit counters (`apicred:*`), which refills every user's monthly credits.

An inline `<script>` in a template needs `nonce="{{ csp_nonce() }}"`, or the content security policy blocks it silently.

## Kodi add-on releases

The source is in `~/src/plugin.video.altcensored` (public repo). For a release: bump the version in `addon.xml` and `default.py`, zip the folder (see its README), commit the zip to `alt2/static/static/`, update the link in `alt2/templates/about/about_index.html`, deploy, and check the download with `wget` (the bot check blocks `wget` outside `/static/`). Never reuse a zip name: `/static/` is cached for 30 days.
