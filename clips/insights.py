"""What's working: from the judging Clips already keeps, whether the shorts are getting better and what to
change next. Only reads; nothing here changes a short. The window's What's working tab shows what build()
returns. Why it is worked out this way: decisions/2026-12-18-whats-working-page.md.

Where each number comes from:
- the week of a short: the clip's date (the .txt's "Clipped by ... on <date>", kept in each scores entry's
  info), Monday to Sunday;
- first cut: the six scores given to version 1 (the rounds entry with version 1, or the entry's own scores
  while it is still on version 1);
- finished: final_scores of a short that was Finished (sent);
- re-edits: the rounds that went to T3 (a round marked not_sent never did);
- A or B wins: ab[version].picked, with each side's style;
- Compare cuts wins: state/cut-choices.json, where B is the other cut and A the first cut.
"""
import datetime as dt
import json
import os
import re

ROWS = ["Moment", "Hook", "Framing", "Captions", "Title", "Overall"]
EDIT_ROWS = ["Hook", "Framing", "Captions", "Title"]  # the rows an edit can move; Moment is the clip itself
MIN_SHORTS = 3  # an average of fewer shorts is not shown as a number to go by
STEADY = 0.5  # a change in Overall smaller than this is "holding steady"
CUT_KINDS = ("Style", "Opening", "Pace")
PACES = ("Shorten still stretches", "Normal pace")
ACTIVE = ("waiting", "sent", "working")  # a re-edit still on its way to T3 or with it (state/reedits.json)

# The requests the person keeps making, found by words in their notes. A note is split into its sentences and
# lines; each goes to the first group whose words it has. Notes that match none are kept under "Other".
# state/note-groups.json can add groups and place single notes (see load_labels).
GROUPS = [
    ("captions", "Fix the captions", "Wrong or late words, missing lines, names misheard",
     r"caption|subtitle|\bsubs\b|misheard|mishear|transcri|spell|wrong words?|words? (are |is )?wrong|"
     r"what i said|wrong name|\blyrics?\b|\bwrote\b|\bheard\b"),
    ("hook", "A better hook", "Starts slow, open on the big moment",
     r"\bhook|hype|teaser|intro\b|start(s|ed|ing)? (on|with|slow|too|at)|open(s|ing)? (on|with)|"
     r"first (\d|three|two|few) sec|build ?up|boring start|nobody waits"),
    ("title", "Better big text", "Too long, gives the ending away, looks made by a program",
     r"big text|\btitle"),
    ("slow", "Cut the slow parts", "Driving, menus, dead air",
     r"\bslow|too long|dead air|\bcut (out )?the|\btrim|drag|faster|shorter|pace|boring|middle|menu|waiting around"),
    ("framing", "Zooms and framing", "Zoom in on the face or the action, nothing cut off",
     r"zoom|punch|closer|crop|framing|frame|cut off|can'?t see|\bcam\b|camera|my face|on the ball"),
    ("sound", "Sound", "Game too loud, can't hear you or chat",
     r"\bloud|quiet|sound|audio|volume|can'?t hear|\bmusic|\bmic\b|\bhear\b"),
]
ROW_GROUP = {"Captions": "captions", "Hook": "hook", "Title": "title", "Framing": "framing"}
OTHER = "other"
MARK = re.compile(r"^\s*\[[^\]]*\]\s*")  # "[Short v2 B @ 0:12.4] " before a timed mark


def mean(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return round(sum(values) / len(values), 1) if values else None


def full(scores):
    return isinstance(scores, dict) and all(isinstance(scores.get(r), (int, float)) and scores[r] for r in ROWS)


def week_of(day):
    """The Monday of a date's week, as text."""
    d = dt.date.fromisoformat(day[:10])
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def label(week):
    d = dt.date.fromisoformat(week)
    return f"{d:%b} {d.day}"


def first_cut(entry):
    """The six scores given to the program's own cut (version 1), or None while they are not all given."""
    for r in entry.get("rounds") or []:
        if r.get("version", 1) == 1 and full(r.get("scores")):
            return r["scores"]
    if not entry.get("rounds") and entry.get("version", 1) == 1 and full(entry.get("scores")):
        return entry["scores"]
    return None


def finished(entry):
    return bool(entry.get("sent"))


def finished_scores(entry):
    if not finished(entry):
        return None
    sc = entry.get("final_scores") or entry.get("scores")
    return sc if full(sc) else None


def reedits(entry):
    """How many times this short went to T3 for changes."""
    return sum(1 for r in entry.get("rounds") or [] if not r.get("not_sent"))


def date_of(entry, item=None):
    info = (item or {}).get("info") or entry.get("info") or {}
    day = info.get("date") or ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        rounds = entry.get("rounds") or []
        day = (item or {}).get("made") or (rounds[0].get("at") if rounds else "") or entry.get("updated") or ""
    return day[:10] if re.match(r"\d{4}-\d{2}-\d{2}", day) else ""


# ---------------------------------------------------------------- notes
def load_labels(path):
    """Groups and single notes a later agent pass may add, in state/note-groups.json:
        {"groups": [{"key": "pace", "name": "Faster pace", "say": "...", "words": "regex"}],
         "labels": {"<the note's text>": "<group key>"}}
    A label decides that whole note. Anything unreadable is left out, so the page still shows."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return [], {}
    if not isinstance(data, dict):
        return [], {}
    groups = []
    for g in data.get("groups") if isinstance(data.get("groups"), list) else []:
        if isinstance(g, dict) and isinstance(g.get("key"), str) and isinstance(g.get("name"), str):
            try:
                words = re.compile(g["words"], re.I) if g.get("words") else None
            except (re.error, TypeError):
                words = None
            groups.append((g["key"], g["name"], str(g.get("say") or ""), words))
    raw = data.get("labels")
    labels = {k.strip(): v for k, v in raw.items() if isinstance(v, str)} if isinstance(raw, dict) else {}
    return groups, labels


def groups_of(text, table, labels):
    """The requests in one note: a set of group keys, OTHER when none match."""
    text = (text or "").strip()
    if not text:
        return set()
    if text in labels:
        return {labels[text]}
    found = set()
    for part in re.split(r"[\n.;!?]+", text):
        part = MARK.sub("", part).strip().lower()
        if not part:
            continue
        for key, _, _, words in table:
            if words is not None and words.search(part):
                found.add(key)
                break
    return found or {OTHER}


def notes_of(entry):
    """(text, when) of every note sent with Send for changes, and the note left when it was Finished."""
    out = [(r.get("note") or "", r.get("at") or "") for r in entry.get("rounds") or [] if not r.get("not_sent")]
    if finished(entry):
        out.append((entry.get("note") or "", entry.get("sent") or ""))
    return [(t, at) for t, at in out if t.strip()]


# ---------------------------------------------------------------- the page
def build(scores, items=(), aside=(), choices=None, seen=None, ids=None, labels_path=None,
          today=None):
    """Everything the What's working tab shows. scores: scores.json; items and aside: the shorts the window
    lists (state()["items"], state()["aside"]), for where each one is; ids: {key: "C-142"}."""
    today = today or dt.date.today()
    ids = ids or {}
    by_key = {i["key"]: i for i in items}
    keys = list(scores) + [k for k in by_key if k not in scores]

    shorts = []
    for key in keys:
        entry = scores.get(key) or {}
        item = by_key.get(key)
        day = date_of(entry, item)
        info = (item or {}).get("info") or entry.get("info") or {}
        shorts.append(dict(key=key, id=ids.get(key, ""), week=week_of(day) if day else "", game=info.get("game") or "",
                           first=first_cut(entry), fin=finished_scores(entry), done=finished(entry),
                           reedits=reedits(entry), entry=entry, listed=item is not None))
    dated = [s for s in shorts if s["week"]]
    this_week = week_of(today.isoformat())
    weeks = sorted({s["week"] for s in dated if s["first"] or s["done"]} | ({this_week} if dated else set()))
    if weeks:  # every week from the first to this one, so a quiet week shows as a gap, not as nothing
        w, last, weeks = dt.date.fromisoformat(weeks[0]), dt.date.fromisoformat(max(weeks[-1], this_week)), []
        while w <= last:
            weeks.append(w.isoformat())
            w += dt.timedelta(days=7)

    # Then and now: the first two and last two weeks with MIN_SHORTS judged first cuts or more, one each while there
    # are fewer than four such weeks, so a week with one or two judged shorts never stands for "now".
    judged_weeks = [w for w in weeks if sum(1 for s in dated if s["week"] == w and s["first"]) >= MIN_SHORTS]
    if len(judged_weeks) >= 4:
        then_w, now_w = judged_weeks[:2], judged_weeks[-2:]
    elif len(judged_weeks) >= 2:
        then_w, now_w = judged_weeks[:1], judged_weeks[-1:]
    else:
        then_w, now_w = [], judged_weeks[-1:]

    def side(ws):
        group = [s for s in dated if s["week"] in ws]
        first = [s["first"] for s in group if s["first"]]
        fin = [s for s in group if s["fin"]]
        paired = [s for s in fin if s["first"]]
        out = {"weeks": ws, "nFirst": len(first), "nFin": len(fin), "nPaired": len(paired),
               "finishedFirstTime": sum(1 for s in group if s["done"] and not s["reedits"]),
               "nDone": sum(1 for s in group if s["done"])}
        out["first"] = {r: mean(x[r] for x in first) for r in ROWS} if len(first) >= MIN_SHORTS else None
        out["fin"] = {r: mean(s["fin"][r] for s in fin) for r in ROWS} if len(fin) >= MIN_SHORTS else None
        out["gap"] = (mean(s["fin"]["Overall"] - s["first"]["Overall"] for s in paired)
                      if len(paired) >= MIN_SHORTS else None)
        out["gaps"] = ({r: mean(s["fin"][r] - s["first"][r] for s in paired) for r in ROWS}
                       if len(paired) >= MIN_SHORTS else None)
        return out

    then, now = side(then_w), side(now_w)
    trend = None
    if then["first"] and now["first"]:
        delta = round(now["first"]["Overall"] - then["first"]["Overall"], 1)
        trend = "better" if delta >= STEADY else "slipping" if delta <= -STEADY else "steady"
    all_first = [s["first"] for s in shorts if s["first"]]
    # The weakest row an edit can move (not Moment, the clip itself): on the latest first cuts when there are enough,
    # else on all of them so far.
    pool = now["first"] or ({r: mean(x[r] for x in all_first) for r in ROWS} if len(all_first) >= MIN_SHORTS else None)
    weakest = min(((r, pool[r]) for r in EDIT_ROWS), key=lambda rv: rv[1]) if pool else None

    weekly = []
    for w in weeks:
        group = [s for s in dated if s["week"] == w]
        first = [s["first"] for s in group if s["first"]]
        fin = [s["fin"] for s in group if s["fin"]]
        done = [s for s in group if s["done"]]
        weekly.append(dict(
            week=w, label=label(w), current=w == this_week,
            nFirst=len(first), nFin=len(fin),
            first={r: mean(x[r] for x in first) for r in ROWS} if first else None,
            fin={r: mean(x[r] for x in fin) for r in ROWS} if fin else None,
            zero=sum(1 for s in done if s["reedits"] == 0), one=sum(1 for s in done if s["reedits"] == 1),
            more=sum(1 for s in done if s["reedits"] >= 2), done=len(done),
            open=sum(1 for s in group if not s["done"] and s["listed"])))
    # A week's point goes on the chart only with MIN_SHORTS shorts behind it.
    chart_weeks = sum(1 for w in weekly if w["nFirst"] >= MIN_SHORTS)

    done_all = [s for s in shorts if s["done"]]
    work = dict(done=len(done_all), zero=sum(1 for s in done_all if not s["reedits"]),
                one=sum(1 for s in done_all if s["reedits"] == 1), more=sum(1 for s in done_all if s["reedits"] >= 2),
                then=None, now=None)
    if then_w and then["nDone"] >= MIN_SHORTS and now["nDone"] >= MIN_SHORTS:  # counts too small say nothing about lately
        work.update(then=dict(done=then["nDone"], zero=then["finishedFirstTime"]),
                    now=dict(done=now["nDone"], zero=now["finishedFirstTime"]))

    # Notes
    extra, labels = load_labels(labels_path) if labels_path else ([], {})
    table = [(k, n, s, re.compile(w, re.I)) for k, n, s, w in GROUPS]
    known = {k for k, *_ in table}
    table += [g for g in extra if g[0] not in known]
    names = {k: (n, s) for k, n, s, _ in table}
    hits = {}
    for s in shorts:
        for text, at in notes_of(s["entry"]):
            for key in groups_of(text, table, labels):
                hits.setdefault(key if key in names else OTHER, []).append(dict(id=s["id"], key=s["key"], text=text.strip(),
                                                                                at=at, week=s["week"]))
    asks = []
    for key, found in hits.items():
        found.sort(key=lambda h: h["at"])
        per_week = [sum(1 for h in found if h["week"] == w) for w in weeks]
        half = len(weeks) // 2
        early, late = sum(per_week[:half]), sum(per_week[half:])
        trend_words = None
        if len(found) >= MIN_SHORTS and half:
            trend_words = "fewer lately" if late < early * 0.5 else "more lately" if late > early * 1.5 else "steady"
        shorts_in = list(dict.fromkeys(h["key"] for h in found))
        clip_ids = list(dict.fromkeys(h["id"] for h in reversed(found) if h["id"]))
        name, say = names.get(key, ("Other", "Notes that fit none of the above"))
        asks.append(dict(key=key, name=name, say=say, notes=len(found), shorts=len(shorts_in), latest=found[-1]["text"],
                         perWeek=per_week, trend=trend_words, ids=clip_ids))
    asks.sort(key=lambda a: (a["key"] == OTHER, -a["notes"], a["name"]))
    sent_notes = [groups_of(t, table, labels) for s in shorts for r in s["entry"].get("rounds") or []
                  if not r.get("not_sent") for t in [r.get("note") or ""] if t.strip()]
    top_ask = None
    if len(sent_notes) >= MIN_SHORTS:
        counts = {}
        for g in sent_notes:
            for k in g - {OTHER}:
                counts[k] = counts.get(k, 0) + 1
        if counts:
            k = max(counts, key=lambda k: (counts[k], k))
            top_ask = dict(key=k, name=names[k][0], notes=counts[k], of=len(sent_notes))

    weak_ask = None
    if weakest and weakest[0] in ROW_GROUP:
        g = ROW_GROUP[weakest[0]]
        weak_ask = dict(key=g, notes=sum(1 for x in sent_notes if g in x), of=len(sent_notes),
                        listed=any(a["key"] == g for a in asks))

    games = {}
    for s in shorts:
        games.setdefault(s["game"] or "", []).append(s)
    by_game = []
    for game, group in games.items():
        first = [s["first"] for s in group if s["first"]]
        fin = [s["fin"] for s in group if s["fin"]]
        rows = {r: mean(x[r] for x in first) for r in ROWS} if len(first) >= MIN_SHORTS else None
        by_game.append(dict(game=game or "No game", made=len(group), judged=len(first),
                            finished=sum(1 for s in group if s["done"]),
                            first=rows["Overall"] if rows else None,
                            fin=mean(x["Overall"] for x in fin) if len(fin) >= MIN_SHORTS else None,
                            weak=min(((r, rows[r]) for r in EDIT_ROWS), key=lambda rv: rv[1]) if rows else None))
    by_game.sort(key=lambda g: (-g["made"], g["game"]))

    game_names = [g["game"] for g in by_game if g["game"] != "No game"]
    wins = {"": wins_for("", shorts, choices or {}, scores)}
    for g in game_names:
        wins[g] = wins_for(g, shorts, choices or {}, scores)
    # A game with its own clear A or B winner, that differs from the winner over all games.
    own = None
    overall = next((x for x in wins[""]["ab"] if x["clear"]), None)
    for g in by_game:
        if g["game"] in wins:
            mine = next((x for x in wins[g["game"]]["ab"] if x["clear"]), None)
            if mine and (not overall or mine["value"] != overall["value"]):
                every = next(x for x in wins[""]["ab"] if x["value"] == mine["value"])
                own = dict(game=g["game"], value=mine["value"], won=mine["won"], total=mine["total"],
                           allWon=every["won"], allTotal=every["total"])
                break

    return dict(
        judged=len(all_first), made=len(items) + len(aside), finished=len(done_all), weeks=sum(1 for w in weekly if w["nFirst"]),
        since=label(week_of(min(s["week"] for s in dated))) if dated else None,
        trend=trend, then=then, now=now, weakest=weakest, weekly=weekly, chartWeeks=chart_weeks, work=work,
        asks=asks, topAsk=top_ask, weakAsk=weak_ask, games=by_game, gameNames=game_names, wins=wins, ownWinner=own,
        where=where(items, aside, seen), minShorts=MIN_SHORTS,
    )


def clear(won, total):
    """Compare cuts' own rule for a suggestion (compare.recommendations): tried 3 times, won 2 of every 3."""
    return total >= 3 and 3 * won >= 2 * total


# What wins that My style can hold, as (setting, value). Only a winner that is honestly the same choice
# gets "Make this my default": a Compare cuts style is a bundle of a look, colours, a font and zoom spacing,
# an A or B re-edit style is a plan for one short, and My style is one style for every game.
STYLE_FOR = {
    ("Opening", "Cold open"): ("opening", "Never"),
    ("Opening", "Reaction"): ("opening", "Automatic"),
    ("Pace", "Shorten still stretches"): ("shorten_pauses", True),
    ("Pace", "Normal pace"): ("shorten_pauses", False),
}
# Cut the slow parts asks for less dead air, which the still-stretches setting is. Zooms and framing mixes crops
# and camera complaints with zoom requests, so it gets no button.
ASK_STYLE = {"slow": ("shorten_pauses", True)}


def with_style(data, values, problem=None):
    """Marks what "Make this my default" may offer against My style's values: a clear Compare cuts winner under
    All games, when no other clear winner of its kind asks for a different value, and an ask with a matching
    setting and at least MIN_SHORTS notes, get {"setting", "to", "mine"}. Nothing while the style can't be read."""
    if problem:
        return data
    for kind, rows in data["wins"][""]["cuts"].items():
        offer = [(row, STYLE_FOR[(kind, row["value"])]) for row in rows if row["clear"] and (kind, row["value"]) in STYLE_FOR]
        if len({to for _, to in offer}) != 1:
            continue  # none, or two clear winners that want opposite values
        for row, to in offer:
            row["style"] = {"setting": to[0], "to": to[1], "mine": values.get(to[0]) == to[1]}
    for ask in data["asks"]:
        to = ASK_STYLE.get(ask["key"])
        if to and ask["notes"] >= MIN_SHORTS:
            ask["style"] = {"setting": to[0], "to": to[1], "mine": values.get(to[0]) == to[1]}
    return data


def tally(pairs):
    t = {}
    for value, won in pairs:
        x = t.setdefault(value, [0, 0])
        x[0] += bool(won)
        x[1] += 1
    return sorted(({"value": v, "won": w, "total": n, "clear": clear(w, n)} for v, (w, n) in t.items()),
                  key=lambda x: (-x["total"], -x["won"], x["value"]))


def wins_for(game, shorts, choices, scores):
    ab = []
    for s in shorts:
        if game and s["game"] != game:
            continue
        for pair in (s["entry"].get("ab") or {}).values():
            picked = pair.get("picked")
            if picked not in ("A", "B"):
                continue
            for side in ("A", "B"):
                style = (pair.get(side) or {}).get("style")
                if style:
                    ab.append((style, side == picked))
    cuts, no_game, no_pace = {k: [] for k in CUT_KINDS}, 0, 0
    votes = 0
    for vote in choices.values():
        if not isinstance(vote, dict) or vote.get("pick") not in ("A", "B"):
            continue
        vote_game = vote.get("game")
        if vote_game is None and vote.get("key") in scores:
            vote_game = ((scores[vote["key"]].get("info") or {}).get("game")) or ""
        if game and vote_game is None:
            no_game += 1
            continue
        if game and vote_game != game:
            continue
        votes += 1
        won = vote["pick"] == "B"
        picks = vote.get("choices") or {}
        for kind in ("Style", "Opening"):
            if picks.get(kind):
                cuts[kind].append((picks[kind], won))
        if vote.get("pace") in PACES:
            cuts["Pace"].append((vote["pace"], won))
        else:
            no_pace += 1
    return dict(ab=tally(ab), votes=votes, cuts={k: tally(v) for k, v in cuts.items()},
                noGame=no_game, noPace=no_pace)


def where(items, aside, seen):
    """How many shorts are at each step, as the window's tabs count them."""
    seen = seen or {}
    todo = pick = away = done = posted = 0
    one_side = 0
    for i in items:
        posted_on = i.get("posted") or {}
        if i.get("sent"):
            if posted_on.get("youtube") and posted_on.get("tiktok"):
                posted += 1
            else:
                done += 1
                one_side += bool(posted_on.get("youtube") or posted_on.get("tiktok"))
        elif i.get("pair"):
            pick += 1
        elif i.get("changes") and ((i.get("reedit") or {}).get("status") in ACTIVE):
            away += 1  # with T3 now; one that ended without A and B waits in To judge for "Back to judging"
        else:
            todo += 1
    values = [v for v in seen.values() if isinstance(v, dict)]
    return dict(found=len(values), skipped=sum(1 for v in values if "skipped" in v),
                failed=sum(1 for v in values if "failed" in v and "done" not in v and "skipped" not in v),
                made=len(items) + len(aside), todo=todo, pick=pick, reedit=away, finished=done, oneSide=one_side,
                posted=posted, aside=len(aside))
