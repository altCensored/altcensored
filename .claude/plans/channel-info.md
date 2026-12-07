# Channel info: Stats and Status (as built)

Done: PR #34 and #35, deployed 2026-12-07. No ytac change: `mv_channel` already had `deleted_date` and `deleted_reason`.

## Where
Native `<details>`, no JavaScript. Macros `channel_info(channel, card=false)` and `channel_card(channel)` in `alt2/templates/_helpers.html`; styles in `default.css`.

## What shows
| | List and search cards | Channel page |
|---|---|---|
| Stats heading | censored watchable here (`limited`, red crossed-out eye) / all recorded (`total`), on its own line | same, beside the heading |
| Stats rows | Views, Subs (short numbers) | Archived*, Views, Subscribers (full) |
| Status heading | none | removal date†, `Dec 5, 2026` |
| Status rows | removal date† (`Dec 2026`), Archive* | Created, Added; Monitor*, Archive*; quoted red reason† |
| Starts open | Status | Status |

\* live channels only. † deleted channels only.

- Deleted channels have the red X after the title.
- Card titles are cut at 40 characters; the channel page shows the full name.
- Card images keep their earlier size (45% of the card), four to a row.
- Channel page: YouTube and SocialBlade always visible; share buttons under the image, 3 + 3 on phones, one line on desktop.
- "Stats" is "Stats" in every language.

## Open
- No tests for the cards or the channel page.
- The channel page image is smaller than before the change.
- Not shown: newest video date, channel handle (in `mv_channel`); "emptied" and "last seen alive" (would need ytac).
