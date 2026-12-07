# Channel info: collapsible Stats and Status (channel index and channel page)

## Context
Channel cards (`/channel/*`) and the channel page (`/channel/<id>`) list their facts as one unorganised text column. Group everything shown today, plus **Removed date** and **Reason**, into two collapsibles, **Stats** and **Status**, with icons, readable on mobile and desktop. You check a preview from a Tailscale node before the work is finished.

No ytac change is needed: `mv_channel` already has `deleted_date` and `deleted_reason` (3035 of 3053 deleted channels have a reason).

## Design
Chosen: native `<details>` (as on About) in one shared Jinja macro plus CSS. No JavaScript, one repo.
Rejected: a JS accordion (more parts, CSP nonce); new fields or labels from ytac (second repo and a release).

### Content
| Group | Rows (icon: `ion-md-*`) |
|---|---|
| Stats (`stats`) | Censored (`eye-off`), Archived* (`archive`), Total (`videocam`), Views (`eye`), Subscribers (`people`) |
| Status (`information-circle`) | Created (`calendar`), Added (`add-circle`), Removed† (`trash`, red), Reason† (`alert`), Monitor* (`pulse`), Archive* (`film`) |

\* live channels only (as today). † deleted channels only; the row is left out if the value is empty.

- "Removed" replaces today's "Deleted" label (same `deleted_date`).
- Reason is YouTube's own English sentence, shown as stored and wrapped.
- "Added" appears on index cards too (today only on the channel page).

### Layout
- **Index card:** thumbnail left; right of it the title, Censored count, and for deleted channels the existing X graphic with the removed date. Below, full card width: Stats and Status, closed.
- **Channel page:** thumbnail left; YouTube and SocialBlade links stay visible; Stats and Status in the other half, open. Stacks on mobile.
- Each row is icon + label on the left, value on the right. Views and subscribers stay short (`viewdisplay`) on cards and full (`commafy`) on the channel page.

## Changes
Branch `channel-info`. The templates and `default.css` are CRLF: edit byte-for-byte.
- `alt2/templates/_helpers.html`: new macro `channel_info(channel, full=false, open=false)`, next to `channel_thumb`. Dates use `%Y` (today's `%G` prints the wrong year around New Year).
- `alt2/templates/channel/channel_index.html`, `channel_item.html`: replace the text blocks with the macro.
- `alt2/static/css/default.css` (and `dark.css` only if needed); bump `?v=` in `base.html`.

## Step 1: preview (stop for your review)
1. Make the template and CSS changes; commit, push to `origin`, `codeberg`, `bbucket_key`; open a draft PR.
2. Write `~/preview-channel.sh`. You run it with `!bash ~/preview-channel.sh` (long-running, so I don't start it); Ctrl-C stops it.
   - Serves this clone on `http://100.64.0.2:8770` (tailnet only).
   - Real data, read-only (`service=ytac-www`, `claude_ro`); in-memory cache and limiter, Redis unreachable, as in `scripts/check_ytac.sh`. Production is not touched.
   - `app.debug = True` only to stop the HTTPS redirect, with `use_debugger=False`.
   - **Needs your OK:** for thumbnails it reads only the `VIDEOSERVER_URL` and `*PROXY*` lines of `/opt/altcen/altcensored.env`.
3. You check on phone and desktop, light and dark: `/channel`, `/channel/deleted`, a live and a deleted channel page. Open/closed defaults, icons and order are easy to change here.

## Step 2: finish (after you approve the look)
- Translations for the new strings "Status", "Removed", "Reason" in `messages.pot` and the 7 catalogs; compile `.mo` (`Stats` already exists).
- Tests in `tests/test_pages.py` (marked `writes`): a deleted channel shows removed date and reason; a live one shows Monitor/Archive and neither removal row.
- Run `tests/run.sh`, push, then wait for your test approval before merge. Deploy (per `CLAUDE.md`) when you say so.

## Verification
- Before the preview: render `/channel`, `/channel/deleted` and both kinds of channel page with the Flask test client against read-only data; check status 200 and the expected rows.
- Your visual check from a Tailscale node, then the test suite.

## Not included
`mv_channel` also has the newest video date and the channel handle; say if you want them. "Emptied" and "last seen alive" are not in the view and would need a ytac change.
