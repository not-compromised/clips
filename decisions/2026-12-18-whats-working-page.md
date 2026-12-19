# What's working: one page that says whether the shorts are getting better, from the judging already kept

Date: 2026-12-18
Covers: clips/insights.py (every number), clips/app.py (`whats_working`, Compare cuts votes), clips/ui/ww.js and ww.css (the tab), APP\state\cut-choices.json, APP\state\note-groups.json (optional)

The person scores every short, sends it for re-edits, picks A or B and presses Finished, but nothing showed whether the program itself is improving or what to fix next. The owner approved a mock-up of a fourth tab, **What's working**, built from that judging alone. Its sections, in order: a one-sentence answer; First cut against Finished by week; how many re-edits a finished short takes; what wins (A or B styles, Compare cuts style, opening and pace, by game); what the notes keep asking for; which game does best; where every short is; and a greyed slot for views from YouTube and TikTok, which is not built.

- **First cut leads, not Finished.** The page asks whether the program gets better, so its headline number is the score given to what the program made by itself (version 1). Finished scores come after the person's re-edits and say more about their patience than the program. The gap between the two is shown as the work re-edits still do. The older "Average" in Judged keeps its Finished scores; the two are different numbers on purpose.
- **Week of the clip.** Each short, and each note on it, counts in the week it was clipped (Monday to Sunday), so a short judged late does not make an old week look like a new one.
- **The weakest row is one an edit can move**: Hook, Framing, Captions or Big text. Moment is the clip itself; it stays in the table with that said.
- **Little data reads as little data.** An average needs 3 shorts behind it (`MIN_SHORTS`). A week with fewer has no point on the chart; the chart appears once two weeks each have 3; "then against now" compares the first two weeks that have 3 judged first cuts with the last two (one each while there are fewer than four such weeks), so a thin current week never stands for "now". The answer says "too early to say" rather than drawing a trend from one short. A change in Overall under 0.5 is "holding steady".
- **What wins uses Compare cuts' own rule** (tried 3 times, won at least 2 of every 3), so the page and Compare cuts' suggestions never disagree.
- **New in each Compare cuts vote**: the clip's key, its game, the pace (Shorten still stretches or Normal pace) and the time. Shorten still stretches is recorded only when the clip had still stretches to shorten: Chaos ticks the box by itself. Votes from before 2026-12-18 have none of these; they still count under All games, and the page says how many can't be placed by game or pace. A vote with the key but no game finds the game in the clip's judging.
- **Notes are grouped by a fixed word table** in `insights.GROUPS`, covering what the person has asked for (captions wrong or late, the hook, big text, slow parts, zooms and framing, sound). A note is split into sentences; each goes to the first group whose words it has. Notes that fit none are listed under Other, never dropped. `state/note-groups.json` can add groups (`{"groups": [{"key", "name", "say", "words"}]}`) and place single notes (`{"labels": {"<note text>": "<group key>"}}`), so a later agent pass can sort the Other notes without a release. That pass is not built.
- **Readouts work by tap and keyboard too**, not only by hover: a tap shows the week until a tap elsewhere; the arrow keys step through the weeks once the chart has focus.
- **Colours**: the window's own meanings stay (yellow for where to look, green for done). Blue (First cut) and three greys (no, one, two or more re-edits) are added for this page's charts only.
- **Nothing on the page changes a short.** Its buttons only go to the shorts in their tab.

Turned down:
- **Leading with Finished scores** (what the old Judged average shows): they rise with every re-edit, so they can't say whether the program improved.
- **Averages of one or two shorts** on the chart or in the answer: with a few weeks of judging they swing by whole points and read as a trend.
- **An agent sorting the notes now**: a word table is free, instant and testable; the file leaves room for an agent later.
- **Signing in to YouTube and TikTok** for views: left as a greyed slot until asked for.
- **"Make this my default" buttons** from the mock-up: they need the saved style another change is building ("My style"); they come with or after it.
