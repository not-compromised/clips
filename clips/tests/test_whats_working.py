"""What's working: every number the tab shows, worked out from small invented judging files, including the
cases with too little judging and Compare cuts votes from before they stored the clip and pace."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app  # noqa: E402
import insights  # noqa: E402
import shorts  # noqa: E402
import style  # noqa: E402

TODAY = dt.date(2026, 12, 17)  # a Thursday; its week starts Monday Dec 14


def six(overall, **rows):
    sc = {r: overall for r in insights.ROWS}
    sc.update(rows)
    return sc


def short(date, first=None, final=None, rounds=0, game="GTA VI", notes=(), ab=None, finish_note="", not_sent=0,
          version=None):
    """One scores.json entry as the app writes it. rounds: how many times it went for changes."""
    e = {"info": {"date": date, "game": game}, "v": 3}
    rs = []
    for n in range(not_sent):
        rs.append({"version": 1, "scores": first, "note": "", "at": date + "T10:00:00", "not_sent": True})
    for n in range(rounds):
        rs.append({"version": n + 1 if not not_sent else n + 2, "scores": first if n == 0 else six(6),
                   "note": notes[n] if n < len(notes) else "", "at": f"{date}T1{n}:00:00"})
    if rs:
        e["rounds"] = rs
        e["version"] = len(rs) + 1
    elif first:
        e["scores"] = first
    if version:
        e["version"] = version
    if final:
        e["final_scores"] = final
        e["sent"] = date + "T20:00:00"
        e["note"] = finish_note
    if ab:
        e["ab"] = ab
    return e


def build(scores, **kw):
    kw.setdefault("today", TODAY)
    return insights.build(scores, **kw)


class FirstCutAndFinished(unittest.TestCase):
    def test_first_cut_is_version_one_and_finished_is_final_scores(self):
        e = short("2026-12-01", first=six(4), final=six(8), rounds=2)
        self.assertEqual(insights.first_cut(e)["Overall"], 4)
        self.assertEqual(insights.finished_scores(e)["Overall"], 8)
        self.assertEqual(insights.reedits(e), 2)

    def test_finished_with_no_rounds_uses_its_own_scores_as_first_cut(self):
        e = short("2026-12-01", first=six(7), final=six(7))
        self.assertEqual(insights.first_cut(e)["Overall"], 7)
        self.assertEqual(insights.reedits(e), 0)

    def test_a_round_not_sent_is_not_a_reedit_but_still_its_first_cut(self):
        # Use B as version 2 from Compare cuts rolls the first cut's scores into a round marked not_sent.
        e = short("2026-12-01", first=six(5), final=six(7), not_sent=1)
        self.assertEqual(insights.reedits(e), 0)
        self.assertEqual(insights.first_cut(e)["Overall"], 5)

    def test_half_scored_first_cut_does_not_count(self):
        e = {"info": {"date": "2026-12-01"}, "scores": {"Hook": 3}}
        self.assertIsNone(insights.first_cut(e))
        self.assertEqual(build({"k": e})["judged"], 0)

    def test_week_runs_monday_to_sunday_by_the_clip_date(self):
        self.assertEqual(insights.week_of("2026-12-13"), "2026-12-07")  # Sunday
        self.assertEqual(insights.week_of("2026-12-14"), "2026-12-14")  # Monday
        e = short("2026-12-13", first=six(5))
        e["rounds"] = [{"version": 1, "scores": six(5), "note": "x", "at": "2026-12-16T10:00:00"}]
        w = build({"k": e})["weekly"]
        self.assertEqual(w[0]["week"], "2026-12-07")  # judged on the 16th, clipped in the week of the 7th
        self.assertEqual(w[0]["nFirst"], 1)


def four_weeks():
    """Three first cuts a week for four weeks; Overall climbs 4, 5, 6, 7. Captions stays at 3."""
    data = {}
    for w, (day, overall) in enumerate([("2026-11-23", 4), ("2026-11-30", 5), ("2026-12-07", 6), ("2026-12-14", 7)]):
        for n in range(3):
            rounds = 0 if (w >= 2 and n == 0) else 1
            data[f"c{w}{n}"] = short(day, first=six(overall, Captions=3), final=six(min(10, overall + 2)),
                                     rounds=rounds, notes=["the captions are late"])
    return data


class GettingBetter(unittest.TestCase):
    def test_four_weeks_compare_the_first_two_with_the_last_two(self):
        r = build(four_weeks())
        self.assertEqual(r["then"]["weeks"], ["2026-11-23", "2026-11-30"])
        self.assertEqual(r["now"]["weeks"], ["2026-12-07", "2026-12-14"])
        self.assertEqual(r["then"]["first"]["Overall"], 4.5)
        self.assertEqual(r["now"]["first"]["Overall"], 6.5)
        self.assertEqual(r["trend"], "better")
        self.assertEqual(r["weakest"], ("Captions", 3.0))

    def test_slipping_and_holding_steady(self):
        def scored(late):
            data = {f"a{n}": short("2026-11-23", first=six(6)) for n in range(3)}
            data.update({f"b{n}": short("2026-12-14", first=six(late)) for n in range(3)})
            return data
        self.assertEqual(build(scored(5.4))["trend"], "slipping")  # down 0.6
        self.assertEqual(build(scored(5.6))["trend"], "steady")  # down 0.4
        self.assertEqual(build(scored(6.4))["trend"], "steady")
        self.assertEqual(build(scored(6.5))["trend"], "better")

    def test_the_gap_is_finished_minus_first_cut_on_the_same_shorts(self):
        r = build(four_weeks())
        self.assertEqual(r["now"]["gap"], 2.0)
        self.assertEqual(r["now"]["gaps"]["Captions"], 5.5)  # 3 to 8 on the 6s, 3 to 9 on the 7s
        self.assertEqual(r["then"]["gap"], 2.0)

    def test_the_current_week_is_marked_and_quiet_weeks_are_kept(self):
        data = {"a": short("2026-11-30", first=six(5)), "b": short("2026-11-30", first=six(5)),
                "c": short("2026-11-30", first=six(5))}
        w = build(data)["weekly"]
        self.assertEqual([x["week"] for x in w], ["2026-11-30", "2026-12-07", "2026-12-14"])
        self.assertEqual([x["current"] for x in w], [False, False, True])
        self.assertIsNone(w[1]["first"])
        self.assertEqual(w[0]["first"]["Overall"], 5)

    def test_two_or_three_weeks_compare_the_first_week_with_the_last(self):
        data = {f"a{n}": short("2026-11-30", first=six(4)) for n in range(3)}
        data.update({f"b{n}": short("2026-12-14", first=six(6)) for n in range(3)})
        r = build(data)
        self.assertEqual(r["then"]["weeks"], ["2026-11-30"])
        self.assertEqual(r["now"]["weeks"], ["2026-12-14"])
        self.assertEqual(r["trend"], "better")


class TooLittle(unittest.TestCase):
    def test_nothing_judged(self):
        r = build({})
        self.assertEqual((r["judged"], r["trend"], r["weakest"], r["weekly"], r["asks"], r["topAsk"]),
                         (0, None, None, [], [], None))
        self.assertEqual(r["where"]["found"], 0)

    def test_one_week_gives_no_trend_but_a_weakest_row_once_there_are_three(self):
        data = {f"a{n}": short("2026-12-14", first=six(5, Hook=2)) for n in range(2)}
        r = build(data)
        self.assertIsNone(r["trend"])
        self.assertIsNone(r["weakest"])  # two shorts are too few to name a weakest row
        data["a3"] = short("2026-12-15", first=six(5, Hook=2))
        r = build(data)
        self.assertIsNone(r["trend"])
        self.assertEqual(r["weakest"], ("Hook", 2.0))
        self.assertEqual(r["chartWeeks"], 1)

    def test_moment_is_never_the_weakest_row(self):
        # Moment is the clip itself: no edit can raise it, so it is never what to fix next.
        data = {f"a{n}": short("2026-12-14", first=six(7, Moment=3, Hook=6)) for n in range(3)}
        r = build(data)
        self.assertEqual(r["weakest"], ("Hook", 6.0))
        self.assertEqual(r["games"][0]["weak"], ("Hook", 6.0))

    def test_two_weeks_with_one_thin_side_give_no_trend(self):
        data = {f"a{n}": short("2026-11-30", first=six(3)) for n in range(2)}
        data.update({f"b{n}": short("2026-12-14", first=six(9)) for n in range(3)})
        r = build(data)
        self.assertIsNone(r["then"]["first"])  # two shorts: not a number to go by
        self.assertIsNone(r["trend"])

    def test_a_thin_latest_week_does_not_stand_for_now(self):
        # Three weeks of judging, the current one with a single short so far: it compares the two full weeks.
        data = {f"a{n}": short("2026-11-30", first=six(4)) for n in range(3)}
        data.update({f"b{n}": short("2026-12-07", first=six(6)) for n in range(3)})
        data["c"] = short("2026-12-15", first=six(1))
        r = build(data)
        self.assertEqual((r["then"]["weeks"], r["now"]["weeks"], r["trend"]), (["2026-11-30"], ["2026-12-07"], "better"))
        self.assertEqual(r["weeks"], 3)

    def test_finished_on_first_cut_lately_needs_three_finished_each_side(self):
        data = {f"a{n}": short("2026-11-30", first=six(4), final=six(6), rounds=1) for n in range(3)}
        data.update({f"b{n}": short("2026-12-07", first=six(6), final=six(6) if n == 0 else None) for n in range(3)})
        r = build(data)
        self.assertEqual((r["work"]["now"], r["work"]["then"]), (None, None))  # not "0 of the last 1"
        self.assertEqual((r["work"]["done"], r["work"]["zero"]), (4, 1))

    def test_a_gap_needs_three_finished_shorts(self):
        data = {f"a{n}": short("2026-12-14", first=six(5), final=six(8) if n < 2 else None) for n in range(4)}
        self.assertIsNone(build(data)["now"]["gap"])

    def test_a_week_with_too_few_shorts_is_not_a_point_on_the_chart(self):
        data = {"a": short("2026-12-07", first=six(5))}
        data.update({f"b{n}": short("2026-12-14", first=six(6)) for n in range(3)})
        self.assertEqual(build(data)["chartWeeks"], 1)


class Work(unittest.TestCase):
    def test_finished_by_how_many_reedits(self):
        data = {"z": short("2026-12-14", first=six(8), final=six(8)),
                "o": short("2026-12-14", first=six(5), final=six(7), rounds=1),
                "t": short("2026-12-14", first=six(3), final=six(7), rounds=2),
                "t3": short("2026-12-14", first=six(3), final=six(7), rounds=3),
                "open": short("2026-12-14", first=six(3), rounds=1)}
        items = [{"key": k, "info": {"date": "2026-12-14"}} for k in data]
        r = build(data, items=items)
        week = r["weekly"][-1]
        self.assertEqual((week["zero"], week["one"], week["more"], week["done"], week["open"]), (1, 1, 2, 4, 1))
        self.assertEqual((r["work"]["done"], r["work"]["zero"]), (4, 1))

    def test_then_and_now_count_finished_on_first_cut(self):
        r = build(four_weeks())
        self.assertEqual(r["work"]["then"], {"done": 6, "zero": 0})
        self.assertEqual(r["work"]["now"], {"done": 6, "zero": 2})


class Wins(unittest.TestCase):
    def ab(self, a, b, picked):
        return {"2": {"A": {"style": a}, "B": {"style": b}, "picked": picked}}

    def test_ab_wins_per_style_and_per_game(self):
        data = {
            "1": short("2026-12-14", first=six(5), ab=self.ab("Teaser first", "Tight", "A")),
            "2": short("2026-12-14", first=six(5), ab=self.ab("Teaser first", "Tight", "A")),
            "3": short("2026-12-14", first=six(5), ab=self.ab("Tight", "Teaser first", "B")),
            "4": short("2026-12-14", first=six(5), ab=self.ab("Tight", "Full story", "A"), game="Rocket League"),
            "5": short("2026-12-14", first=six(5), ab=self.ab("Tight", "Full story", None)),  # not picked yet
        }
        r = build(data)
        teaser = next(x for x in r["wins"][""]["ab"] if x["value"] == "Teaser first")
        self.assertEqual((teaser["won"], teaser["total"], teaser["clear"]), (3, 3, True))
        tight = next(x for x in r["wins"][""]["ab"] if x["value"] == "Tight")
        self.assertEqual((tight["won"], tight["total"], tight["clear"]), (1, 4, False))
        rl = r["wins"]["Rocket League"]["ab"]
        self.assertEqual([(x["value"], x["won"], x["total"]) for x in rl], [("Tight", 1, 1), ("Full story", 0, 1)])  # most tried, then most won

    def test_the_rule_is_compare_cuts_own(self):
        self.assertFalse(insights.clear(2, 2))  # not tried 3 times
        self.assertTrue(insights.clear(2, 3))
        self.assertFalse(insights.clear(3, 5))
        self.assertTrue(insights.clear(4, 6))

    def test_compare_cuts_by_style_opening_pace_and_game_with_old_votes(self):
        scores = {"k1": short("2026-12-14", first=six(5)), "k2": short("2026-12-14", first=six(5), game="Fortnite")}
        votes = {
            "new1": {"pick": "B", "key": "k1", "game": "GTA VI", "pace": "Shorten still stretches",
                     "choices": {"Style": "Chaos", "Opening": "Reaction"}},
            "new2": {"pick": "A", "key": "k2", "game": "Fortnite", "pace": "Normal pace",
                     "choices": {"Style": "Chaos", "Opening": "Cold open"}},
            "old": {"pick": "B", "choices": {"Style": "Chaos", "Opening": "Reaction"}},  # before 2026-12-18
        }
        r = build(scores, choices=votes)
        everything = r["wins"][""]
        self.assertEqual(everything["votes"], 3)
        chaos = everything["cuts"]["Style"][0]
        self.assertEqual((chaos["value"], chaos["won"], chaos["total"], chaos["clear"]), ("Chaos", 2, 3, True))
        self.assertEqual(everything["noPace"], 1)
        self.assertEqual([(x["value"], x["won"]) for x in everything["cuts"]["Pace"]],
                         [("Shorten still stretches", 1), ("Normal pace", 0)])
        gta = r["wins"]["GTA VI"]
        self.assertEqual((gta["votes"], gta["noGame"]), (1, 1))  # the old vote can't say its game
        self.assertEqual(gta["cuts"]["Opening"], [{"value": "Reaction", "won": 1, "total": 1, "clear": False}])

    def test_a_vote_with_its_clip_but_no_game_finds_the_game_in_the_judging(self):
        scores = {"k2": short("2026-12-14", first=six(5), game="Fortnite")}
        r = build(scores, choices={"v": {"pick": "B", "key": "k2", "choices": {"Style": "Comedy"}}})
        self.assertEqual(r["wins"]["Fortnite"]["votes"], 1)

    def test_a_game_with_its_own_winner(self):
        data = {}
        for n in range(3):
            data[f"g{n}"] = short("2026-12-14", first=six(5), ab=self.ab("Teaser first", "Tight", "A"))
            data[f"r{n}"] = short("2026-12-14", first=six(5), ab=self.ab("Full story", "Tight", "A"), game="Rocket League")
            data[f"s{n}"] = short("2026-12-14", first=six(5), ab=self.ab("Full story", "Tight", "B"))
        own = build(data)["ownWinner"]
        self.assertEqual(own, {"game": "Rocket League", "value": "Full story", "won": 3, "total": 3,
                               "allWon": 3, "allTotal": 6})


class Notes(unittest.TestCase):
    def test_notes_group_by_request_most_asked_first_with_ids(self):
        data = {
            "a": short("2026-12-07", first=six(4), rounds=1, notes=["captions only halfway through"]),
            "b": short("2026-12-08", first=six(4), rounds=2, notes=["no hook or hype", "it wrote Skippy as tip in the subtitles"]),
            "c": short("2026-12-14", first=six(4), final=six(8), finish_note="big text gives away the ending"),
            "d": short("2026-12-15", first=six(4), rounds=1, notes=["cut the driving. zoom in on my face when i scream"]),
            "e": short("2026-12-15", first=six(4), rounds=1, notes=["make it purple"]),
            "f": short("2026-12-16", first=six(4), rounds=1, notes=["it wrote Skippy as tip"]),
        }
        ids = {"a": "C-1", "b": "C-2", "c": "C-3", "d": "C-4", "e": "C-5", "f": "C-6"}
        asks = build(data, ids=ids)["asks"]
        self.assertEqual([(a["key"], a["notes"]) for a in asks],
                         [("captions", 3), ("hook", 1), ("title", 1), ("slow", 1), ("framing", 1), ("other", 1)])  # ties by name
        captions = asks[0]
        self.assertEqual(captions["ids"], ["C-6", "C-2", "C-1"])  # newest first
        self.assertEqual(captions["latest"], "it wrote Skippy as tip")
        self.assertEqual(asks[-1]["latest"], "make it purple")  # never dropped

    def test_draft_and_never_sent_notes_are_not_requests(self):
        e = short("2026-12-14", first=six(4))
        e["note"] = "captions are wrong"  # typed, not sent yet
        e2 = short("2026-12-14", first=six(4), not_sent=1)
        e2["rounds"][0]["note"] = "captions are wrong"
        self.assertEqual(build({"a": e, "b": e2})["asks"], [])

    def test_timed_marks_are_read_without_their_time(self):
        self.assertEqual(insights.groups_of("[Short v2 B @ 0:12.4] Use this as the hook", [
            (k, n, s, __import__("re").compile(w, 2)) for k, n, s, w in insights.GROUPS], {}), {"hook"})

    def test_a_file_can_add_groups_and_place_single_notes(self):
        data = {"a": short("2026-12-14", first=six(4), rounds=1, notes=["make it purple"]),
                "b": short("2026-12-14", first=six(4), rounds=1, notes=["more purple please"]),
                "c": short("2026-12-14", first=six(4), rounds=1, notes=["the vibe is off"])}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note-groups.json"
            path.write_text(json.dumps({"groups": [{"key": "colour", "name": "Colours", "say": "Purple", "words": "purple"}],
                                        "labels": {"the vibe is off": "colour"}}), encoding="utf-8")
            asks = build(data, labels_path=path)["asks"]
            self.assertEqual([(a["key"], a["name"], a["notes"]) for a in asks], [("colour", "Colours", 3)])
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual([a["key"] for a in build(data, labels_path=path)["asks"]], ["other"])

    def test_a_malformed_groups_file_still_shows_the_page(self):
        data = {"a": short("2026-12-14", first=six(4), rounds=1, notes=["make it purple"])}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note-groups.json"
            for bad in ('{"labels": ["oops"]}', '{"groups": "x", "labels": {"make it purple": 3}}', '[1, 2]'):
                path.write_text(bad, encoding="utf-8")
                self.assertEqual([a["key"] for a in build(data, labels_path=path)["asks"]], ["other"], bad)

    def test_notes_count_in_the_week_of_their_clip(self):
        e = short("2026-12-07", first=six(4), rounds=1, notes=["captions late"])
        e["rounds"][0]["at"] = "2026-12-16T10:00:00"  # sent the next week
        r = build({"a": e})
        self.assertEqual(r["asks"][0]["perWeek"], [1, 0])

    def test_trend_needs_three_notes_and_compares_halves(self):
        data = {f"a{n}": short("2026-11-30", first=six(4), rounds=1, notes=["captions late"]) for n in range(4)}
        data["b"] = short("2026-12-14", first=six(4), rounds=1, notes=["captions late"])
        for n, e in enumerate(data.values()):
            for r in e["rounds"]:
                r["at"] = e["info"]["date"] + "T10:00:00"
        asks = build(data)["asks"]
        self.assertEqual(asks[0]["perWeek"], [4, 0, 1])
        self.assertEqual(asks[0]["trend"], "fewer lately")
        one = build({"a": short("2026-12-14", first=six(4), rounds=1, notes=["captions late"])})["asks"][0]
        self.assertIsNone(one["trend"])

    def test_the_most_common_request_and_the_weakest_rows_notes(self):
        r = build(four_weeks())
        self.assertEqual(r["topAsk"], {"key": "captions", "name": "Fix the captions", "notes": 10, "of": 10})
        self.assertEqual(r["weakAsk"], {"key": "captions", "notes": 10, "of": 10, "listed": True})


class Games(unittest.TestCase):
    def test_each_game_needs_three_judged_shorts(self):
        data = {f"g{n}": short("2026-12-14", first=six(6, Framing=3), final=six(8)) for n in range(3)}
        data["f"] = short("2026-12-14", first=six(2), game="Fortnite")
        games = build(data)["games"]
        self.assertEqual(games[0], {"game": "GTA VI", "made": 3, "judged": 3, "finished": 3, "first": 6.0, "fin": 8.0,
                                    "weak": ("Framing", 3.0)})
        self.assertEqual((games[1]["game"], games[1]["first"], games[1]["weak"]), ("Fortnite", None, None))


class Where(unittest.TestCase):
    def test_counts_match_the_tabs(self):
        items = [
            {"key": "t", "sent": False, "posted": {}},
            {"key": "p", "sent": False, "pair": [{}, {}], "posted": {}},
            {"key": "r", "sent": False, "changes": True, "reedit": {"status": "working"}, "posted": {}},
            {"key": "ended", "sent": False, "changes": True, "reedit": {"status": "failed"}, "posted": {}},
            {"key": "f", "sent": True, "posted": {"youtube": "2026-12-15"}},
            {"key": "f2", "sent": True, "posted": {}},
            {"key": "d", "sent": True, "posted": {"youtube": "x", "tiktok": "y"}},
        ]
        seen = {"a": {"done": "x"}, "b": {"skipped": "subs"}, "c": {"failed": "x", "tries": 3}, "d": {"making": True}}
        w = insights.where(items, [{"key": "s"}], seen)
        self.assertEqual(w, dict(found=4, skipped=1, failed=1, made=8, todo=2, pick=1, reedit=1, finished=2, oneSide=1,
                                 posted=1, aside=1))


class MakeThisMyDefault(unittest.TestCase):
    """Only a winner My style can hold gets the button, and only under All games."""

    def data(self):
        scores = {f"k{n}": short("2026-12-14", first=six(5), rounds=1, notes=["cut the driving"]) for n in range(3)}
        votes = {f"v{n}": {"pick": "B", "key": f"k{n}", "game": "GTA VI", "pace": "Shorten still stretches",
                           "choices": {"Style": "Chaos", "Opening": "Cold open"}} for n in range(3)}
        return build(scores, choices=votes)

    def test_a_clear_winner_with_a_setting_is_offered_against_my_style(self):
        r = insights.with_style(self.data(), style.merged())
        cuts = r["wins"][""]["cuts"]
        self.assertEqual(cuts["Opening"][0]["style"], {"setting": "opening", "to": "Never", "mine": False})
        self.assertEqual(cuts["Pace"][0]["style"], {"setting": "shorten_pauses", "to": True, "mine": False})
        self.assertNotIn("style", cuts["Style"][0])  # Chaos is a bundle of look, colours, font and zooms
        self.assertNotIn("style", r["wins"]["GTA VI"]["cuts"]["Opening"][0])  # My style is one for every game
        slow = next(a for a in r["asks"] if a["key"] == "slow")
        self.assertEqual(slow["style"], {"setting": "shorten_pauses", "to": True, "mine": False})

    def test_two_clear_winners_that_want_opposite_values_offer_neither(self):
        scores = {f"k{n}": short("2026-12-14", first=six(5)) for n in range(6)}
        votes = {f"v{n}": {"pick": "B", "key": f"k{n}", "pace": "Normal pace" if n < 3 else "Shorten still stretches",
                           "choices": {"Opening": "Cold open" if n < 3 else "Reaction"}} for n in range(6)}
        r = insights.with_style(build(scores, choices=votes), style.merged())
        cuts = r["wins"][""]["cuts"]
        self.assertTrue(all(row["clear"] for row in cuts["Opening"] + cuts["Pace"]))
        self.assertFalse(any("style" in row for row in cuts["Opening"] + cuts["Pace"]))

    def test_a_pace_winner_and_the_slow_parts_ask_that_disagree_offer_neither(self):
        scores = {f"k{n}": short("2026-12-14", first=six(5), rounds=1, notes=["cut the driving"]) for n in range(3)}
        votes = {f"v{n}": {"pick": "B", "key": f"k{n}", "pace": "Normal pace", "choices": {"Opening": "Cold open"}} for n in range(3)}
        r = insights.with_style(build(scores, choices=votes), style.merged())
        self.assertNotIn("style", r["wins"][""]["cuts"]["Pace"][0])
        self.assertFalse(any("style" in a for a in r["asks"]))
        self.assertEqual(r["wins"][""]["cuts"]["Opening"][0]["style"]["to"], "Never")  # another setting is unaffected

    def test_an_ask_needs_three_notes_and_framing_gets_no_button(self):
        scores = {"k1": short("2026-12-14", first=six(5), rounds=1, notes=["cut the driving"]),
                  "k2": short("2026-12-14", first=six(5), rounds=1, notes=["too long in the middle"])}
        scores.update({f"z{n}": short("2026-12-14", first=six(5), rounds=1, notes=["zoom in closer"]) for n in range(3)})
        r = insights.with_style(build(scores), style.merged())
        self.assertFalse(any("style" in a for a in r["asks"]))

    def test_already_my_style_says_so(self):
        r = insights.with_style(self.data(), style.merged({"opening": "Never", "shorten_pauses": True}))
        self.assertTrue(r["wins"][""]["cuts"]["Opening"][0]["style"]["mine"])
        self.assertTrue(r["wins"][""]["cuts"]["Pace"][0]["style"]["mine"])

    def test_every_offered_value_is_one_my_style_accepts(self):
        for setting, value in list(insights.STYLE_FOR.values()) + list(insights.ASK_STYLE.values()):
            self.assertEqual(style.check(setting, value), (setting, value))

    def test_nothing_is_offered_while_the_saved_style_cant_be_read(self):
        r = insights.with_style(self.data(), style.merged(), problem="Your saved style can't be read")
        self.assertNotIn("style", r["wins"][""]["cuts"]["Opening"][0])
        self.assertFalse(any("style" in a for a in r["asks"]))

    def test_a_winner_not_clear_yet_gets_no_button(self):
        r = build({"k": short("2026-12-14", first=six(5))},
                  choices={"v": {"pick": "B", "key": "k", "pace": "Normal pace", "choices": {"Opening": "Cold open"}}})
        r = insights.with_style(r, style.merged())
        self.assertNotIn("style", r["wins"][""]["cuts"]["Opening"][0])


class TheAppsWindow(unittest.TestCase):
    """whats_working() reads the trial folder's own files, and a vote now keeps its clip, game and pace."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        out = os.path.join(self.tmp.name, "shorts")
        os.makedirs(out)
        saved = {n: getattr(app, n) for n in ("SCORES", "OLD_SCORES", "DROPS", "REEDITS", "IDS", "TRIAL", "STYLE")}
        saved_out = shorts.OUT_DIR
        self.addCleanup(lambda: [setattr(app, n, v) for n, v in saved.items()] and None)
        self.addCleanup(setattr, shorts, "OUT_DIR", saved_out)
        app.use_folder(out)
        patcher = mock.patch.object(app, "task_state", lambda: {"exists": False, "on": False})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.out = out
        for n, day in enumerate(["2026-12-07", "2026-12-08", "2026-12-14"]):
            Path(out, f"S{n}.mp4").write_bytes(b"video")
            Path(out, f"S{n}.txt").write_text(f"Title: none yet\nGame: GTA VI\nTwitch clip: https://clips.twitch.tv/Clip{n}\n"
                                              f"Clipped by: someone on {day}\n", encoding="utf-8")

    def test_reads_scores_votes_seen_and_ids(self):
        app.save_scores({"Clip0": short("2026-12-07", first=six(4), final=six(8), rounds=1, notes=["captions wrong"])})
        Path(self.out, "seen.json").write_text(json.dumps({"Clip0": {"done": "x"}, "Gone": {"skipped": "subs"}}))
        Path(self.out, "cut-choices.json").write_text("{broken")
        r = app.Api().whats_working()
        self.assertEqual(r["where"]["found"], 2)
        self.assertEqual(r["where"]["skipped"], 1)
        self.assertEqual((r["where"]["made"], r["where"]["todo"], r["where"]["finished"]), (3, 2, 1))
        self.assertEqual(r["asks"][0]["ids"], ["C-1"])  # numbered oldest clip first
        self.assertEqual(r["wins"][""]["votes"], 0)
        json.dumps(r)  # the window gets it as JSON

    def test_make_this_my_default_saves_to_my_style_and_its_undo_puts_it_back(self):
        app.save_scores({f"Clip{n}": short("2026-12-07", first=six(5), rounds=1, notes=["cut the driving"]) for n in range(3)})
        api = app.Api()
        ask = next(a for a in api.whats_working()["asks"] if a["key"] == "slow")
        self.assertEqual(ask["style"], {"setting": "shorten_pauses", "to": True, "mine": False})
        done = api.style_set(ask["style"]["setting"], ask["style"]["to"], "you")
        self.assertTrue(done["ok"])
        self.assertEqual(style.read(app.style_path())["history"][-1]["by"], "you")
        self.assertTrue(next(a for a in api.whats_working()["asks"] if a["key"] == "slow")["style"]["mine"])
        self.assertTrue(api.style_undo(done["revision"])["ok"])
        self.assertFalse(style.read(app.style_path())["values"]["shorten_pauses"])

    def test_a_style_file_that_cant_be_read_offers_no_default(self):
        app.save_scores({f"Clip{n}": short("2026-12-07", first=six(5), rounds=1, notes=["cut the driving"]) for n in range(3)})
        Path(app.style_path()).write_text("{broken", encoding="utf-8")
        r = app.Api().whats_working()
        self.assertTrue(r["styleProblem"])
        self.assertFalse(any("style" in a for a in r["asks"]))


if __name__ == "__main__":
    unittest.main()
