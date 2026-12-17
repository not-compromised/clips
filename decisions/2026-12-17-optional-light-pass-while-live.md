# An optional light first pass while live

Date: 2026-12-17 (proposed in PR #10; it takes effect only if the person merges that PR)
Covers: clips/compare.py (mode, headroom, light, recover), clips/shorts.py (make_short quick), Activity → Editing while live

This amends decision 2026-12-12-second-listen-while-live. Full quality remains the default and keeps that decision exactly: a short made during a stream gets the same work as one made after it, only slower to arrive.

The two new choices are opt-in:

- **Performance:** while live, a new short gets one turbo listen, with no automatic teaser, zooms or speech levelling. The full cut is made on a later offline watcher check, as a separate comparison. It never replaces the short on its own: the person compares the two cuts and only **Use B as version 2** adds the full cut.
- **Balanced:** the full work while live when Windows reports the processor more than half idle over half a second and at least 4 GiB free. Otherwise it does the same as Performance. An unknown stream state or an unreadable reading counts as busy.

The light pass is recorded only on the short's `Preview:` line. Its `Opening:` line keeps what was asked for, so a later remake does not inherit "no teaser" (found in review, 2026-12-17).

The 2026-12-12 decision turned down "a quick version while live that is re-listened and remade after the stream", because it shows a short that later changes. Here the first short never changes. The full cut arrives only as a comparison the person chooses, and only when they pick one of these modes.

Measured on 2026-12-17 with synthetic footage and a synthetic game load (PR #10 has the numbers and method). These are a starting point and do not stand in for a real game on the streaming PC.
