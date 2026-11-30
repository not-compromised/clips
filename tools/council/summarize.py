"""measurements.json (from capture.js) as a page a judge can read: measurements.md beside it.

    python tools/council/summarize.py <evidence folder>
"""
import json
import os
import sys


def main(folder):
    rows = json.load(open(os.path.join(folder, "measurements.json"), encoding="utf-8"))
    out = ["# Measurements", "",
           "Taken in the page by tools/council/capture.js (Chromium through tools/council/bridge.py, trial mode, "
           "synthetic shorts). Sizes are the window's inside: 900x600 window = 884x561, 1380x900 = 1364x861, "
           "1920x1080 maximized = 1920x1001, 2560x1440 at 150% maximized = 1707x898 page pixels at 1.5x. "
           "Font: Selawik, Microsoft's open stand-in with Segoe UI's measurements (Segoe UI itself is Windows-only).",
           "",
           "Columns: page h-overflow (document wider than the window); panel scroll (the right-hand panel's "
           "scrollHeight against clientHeight); rows/note/main button fully visible inside the panel; frame = the "
           "9:16 picture's size and its share of the window height, and whether the whole frame is in view; header "
           "lines and overlap; targets under 32 px tall (count and smallest); lowest body-text contrast and how "
           "many distinct texts are under 4.5:1; text boxes whose words are cut off.", "",
           "| Shot | Size | Page h-overflow | Panel scroll | 6 rows | Note | Main button | Frame (share, whole) | Header lines, overlap | Targets < 32 px (smallest) | Lowest contrast (# < 4.5) | Cut-off text |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    rounds = []
    for r in rows:
        if r["name"] == "judging-round":
            rounds.append(r)
            continue
        p = r.get("panel") or {}
        rws = r.get("rows") or {}
        frames = "; ".join(f"{x['frame']} ({x['frameShareOfWindowHeight']:.0%}, {'yes' if x['wholeFrameInView'] else 'NO'})" for x in r["players"])
        c = r["contrast"]
        main = r.get("mainButton")
        out.append("| {} | {} | {} | {} | {} | {} | {} | {} | {}, {} | {} ({}) | {} ({}) | {} |".format(
            r["file"], r["size"], "YES" if r["page"]["horizontalOverflow"] else "no",
            f"{p.get('scrollHeight')}/{p.get('clientHeight')}" + (" SCROLLS" if p.get("scrolls") else "") if p else "–",
            ("all" if rws.get("allVisible") else "NOT all") if rws.get("count") else "–",
            ("yes" if r["note"]["visible"] else "NO") if r.get("note") else "–",
            (f"{'yes' if main['visible'] else 'NO'}: {main['text'][:34]}") if main else "–",
            frames or "–", r["header"]["rows"], "OVERLAP" if r["header"]["overlap"] else "none",
            len(r["smallTargets"]), r["smallestTarget"], c["lowestBody"], len(c["under45"]),
            "; ".join(x[:30] for x in r["clippedText"][:3]) or "none"))
    out += ["", "## Small targets and low contrast, per shot", ""]
    for r in rows:
        if r["name"] == "judging-round":
            continue
        small = {}
        for t in r["smallTargets"]:
            k = f"{t['h']} px"
            small.setdefault(k, []).append(t["what"] or "?")
        lows = ", ".join(f"“{t['text']}” {t['ratio']}:1{' (disabled)' if t['disabled'] else ''}" for t in r["contrast"]["under45"])
        out.append(f"- **{r['file']}**: " + ("; ".join(f"{k}: {len(v)} ({', '.join(sorted(set(v))[:6])}{'…' if len(set(v)) > 6 else ''})" for k, v in sorted(small.items())) or "no small targets")
                   + (f". Under 4.5:1: {lows}" if lows else "") + f". Smallest text {r['text']['smallestFontPx']} px.")
    out += ["", "## One short judged end to end with the keyboard", ""]
    for r in rounds:
        out.append(f"- {r['window']}: {r['clicks']} click and {r['keystrokes']} key presses, plus typing the note.")
        out += [f"  - {s}" for s in r["steps"]]
    with open(os.path.join(folder, "measurements.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    shots = ["# Screenshots", "", "Each still is the whole window at one size. min = 900x600 window, default = 1380x900, "
             "fhd = 1920x1080 maximized, qhd150 = 2560x1440 at 150% maximized (stored at 1.5x pixels).", ""]
    seen = {}
    for r in rows:
        if r["name"] != "judging-round":
            seen.setdefault(r["name"], [r["says"], []])[1].append(r["file"])
    for name, (says, files) in seen.items():
        shots.append(f"- **{name}**: {says}. Files: " + ", ".join(files))
    with open(os.path.join(folder, "index.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(shots) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
