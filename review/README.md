# Cut room

Compare two edits with the same source timeline in a private browser session. The Windows app and its installer never load this tool. A preference records what someone liked. It has no effect on GitHub, judging, training, posting or updates.

## Prepare a comparison

Use a private directory outside this checkout, readable and writable only by the service account. Copy `example.json` there as `reviews.json` and supply the named MP4s. The example describes three synthetic renders, which are distributed separately. Replace its entries with your own comparisons. Use short, browser-playable vertical MP4s, each at most 32 MiB. Keep the catalog small because all cuts are held in memory.

Each pair needs the same start, duration and edit timing. Compare framing, captions or zooms. A teaser or a trimmed section in just one cut breaks alignment. Mark the exact PR revision or release and describe what to look for at each cue. The player is muted and checks duration before playback. It cannot check that two frames represent the same event.

Add an entry and restart the service to show another pair. Keep earlier entries and their files for existing links. Changed cuts or descriptions get a new review ID. Notes stay in `feedback.sqlite` and reappear if the exact entry and media return. Preserve the database across restarts and protect it like the footage.

## Private serving

Use Node 22.13 or newer with built-in SQLite. In the same private folder, create `access.json` with `origin` set to the exact HTTPS origin without a trailing slash and `reviewers` mapping verified Tailscale login names to distinct, stable display names. The names appear beside notes. Keep these files and any footage out of Git.

Run `node review/server.mjs /path/to/private-folder` from the project root. The process listens on loopback port 3968. It trusts the local host and requires an identity-aware TLS proxy that strips client identity headers, sets Tailscale-User-Login from the authenticated peer and preserves Host. Use a dedicated shared node with access limited to the reviewers. Do not expose this port directly, forward arbitrary client headers, use a public tunnel or share a general-purpose gateway. Verify each person's identity, a denied request and actual playback from both accounts before sharing media. An ordinary TCP forward alone cannot supply that identity.

## Check

- Run `node --test review/server.test.mjs` for access, seeking, retry, persistence and revision isolation checks.
- With Playwright and Chromium from the project's browser test setup, and FFmpeg installed, run `python review/check_browser.py`. It generates three test patterns in a temporary folder, chooses an unused loopback port and simulates two reviewers. To capture the example comparison instead, pass a directory containing the three named synthetic MP4s as the last argument. This saves desktop and mobile captures in the working directory.
