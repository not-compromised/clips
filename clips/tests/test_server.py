"""Make new shorts on: my server (decisions/2026-12-18-clips-server.md). The PC and the server each run
here with their own folders, the server's service on 127.0.0.1. Same rules as test_clips.py: no
internet, no FFmpeg, no speech model, no window."""
import collections
import contextlib
import datetime as dt
import http.client
import http.server
import json
import os
import random
import subprocess
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import compare  # noqa: E402
import server  # noqa: E402
import serverlink  # noqa: E402
import shorts  # noqa: E402
import style  # noqa: E402
from test_features import Stubbed  # noqa: E402

TOKEN = "k3Y-" + "a1B2c3D4e5" * 4
START = dt.datetime(2026, 12, 18, 16, 0, 0)


def clip(n):
    slug = f"Clip{n}-Slug_{n:03d}"
    return {"slug": slug, "url": f"https://clips.twitch.tv/{slug}", "title": f"Moment {n}"}


class Pair(Stubbed):
    """The PC (this test's folders, as in every other test) and a server with folders of its own."""

    def setUp(self):
        super().setUp()
        root = self.tmp.name
        self.srv_state = os.path.join(root, "server", "state")
        self.srv_out = os.path.join(root, "server", "shorts to post")
        os.makedirs(self.srv_state)
        os.makedirs(self.srv_out)
        self.stub(shorts, ELSEWHERE=os.path.join(shorts.STATE, "made-elsewhere.json"),
                  CAPTION_NAMES=os.path.join(shorts.STATE, "caption names.txt"), SERVER=False,
                  recent_clips=lambda days=7: list(self.twitch), clip_details=lambda slug: {"createdAt": "2026-12-18T10:00:00Z"},
                  last_stream_title=lambda: "", match_priority_to_stream=lambda: "offline", is_live=lambda: False,
                  download=self.fake_download, make_short=self.fake_make)
        self.stub(compare, recover=lambda s: None)
        self.stub(server, memory=lambda: (8 * 1024**3, True))
        self.clock = START
        self.stub(serverlink, now=lambda: self.clock, saved_line=lambda trial=False: self.line_now(),
                  installed_version=lambda: "", ASK_EVERY=0)
        self.twitch, self.makes, self.up = [], [], True
        self.pc_has_connected()
        self.start_service()

    def pc_has_connected(self, chosen="server"):
        server.write_json(os.path.join(self.srv_state, "pc.json"), {"chosen": chosen, "at": START.isoformat()})

    def start_service(self):
        self.service = server.serve(port=0, expected=TOKEN, place=server.Place(self.srv_state, self.srv_out))
        threading.Thread(target=self.service.serve_forever, daemon=True).start()
        self.port = self.service.server_address[1]
        self.addCleanup(self.service.server_close)
        self.addCleanup(self.service.shutdown)
        self.line = f"clips-server http://127.0.0.1:{self.port} {TOKEN}"

    def line_now(self):
        return self.line if self.up else f"clips-server http://127.0.0.1:9 {TOKEN}"

    def fake_download(self, url, slug):
        os.makedirs(shorts.WORK, exist_ok=True)
        path = os.path.join(shorts.WORK, slug + ".mp4")
        with open(path, "wb") as f:
            f.write(b"clip")
        return path

    def fake_make(self, src, title=None, info=None, **kw):
        side = "server" if shorts.SERVER else "pc"
        slug = shorts.clip_slug(info["url"])
        self.makes.append((side, slug, kw))
        out = shorts.unique_path(shorts.OUT_DIR, title or slug, ".mp4")
        with open(os.path.splitext(out)[0] + ".txt", "w", encoding="utf-8") as f:
            f.write(f"Title: {title or ''}\nTwitch clip: {info['url']}\nClipped by: someone on 2026-12-18\n"
                    f"My style: {style.snapshot(*shorts.my_style())}\n")
        with open(out, "wb") as f:
            f.write(f"short of {slug} made on {side}".encode() * 50)
        return out

    @contextlib.contextmanager
    def as_server(self):
        names = {"STATE": self.srv_state, "OUT_DIR": self.srv_out, "WORK": os.path.join(self.srv_state, "..", "work"),
                 "SEEN": os.path.join(self.srv_state, "seen.json"), "LOG": os.path.join(self.srv_state, "log.txt"),
                 "LOCK": os.path.join(self.srv_state, "running.lock"), "ELSEWHERE": os.path.join(self.srv_state, "made-elsewhere.json"),
                 "CAPTION_NAMES": os.path.join(self.srv_state, "caption names.txt"), "SERVER": True}
        before = {k: getattr(shorts, k) for k in names}
        for k, v in names.items():
            setattr(shorts, k, v)
        try:
            yield
        finally:
            for k, v in before.items():
                setattr(shorts, k, v)

    def server_checks(self):
        with self.as_server():
            shorts.watch_once()

    def pc_checks(self, ask=False):
        shorts.watch_once(ask=ask)

    def choose(self, place):
        serverlink.set_where(serverlink.pc_paths(), place)

    def pc_keys(self):
        keys = []
        for name in os.listdir(shorts.OUT_DIR):
            if name.endswith(".mp4") and not name.endswith(".part.mp4"):
                keys.append(shorts.short_key(name, shorts.read_txt(os.path.join(shorts.OUT_DIR, name[:-4] + ".txt"))))
        return collections.Counter(keys)

    def last(self):
        with open(os.path.join(shorts.STATE, "last.json"), encoding="utf-8") as f:
            return json.load(f)["text"]

    def request(self, method, path, body=None, token=TOKEN, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if token is not None:
            h["Authorization"] = f"Bearer {token}"
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        data = r.read()
        conn.close()
        return r.status, data


class TheToken(Pair):
    def test_every_request_needs_the_token(self):
        for path in ("/v1/status", "/v1/shorts/" + "a" * 64 + "/video"):
            self.assertEqual(self.request("GET", path, token=None)[0], 401, path)
            self.assertEqual(self.request("GET", path, token="wrong")[0], 401, path)
            self.assertEqual(self.request("GET", path, token=TOKEN + "x")[0], 401, path)
            self.assertEqual(self.request("GET", path, token=None, headers={"Authorization": TOKEN})[0], 401, path)
        for path in ("/v1/sync", "/v1/confirm", "/v1/check"):
            self.assertEqual(self.request("POST", path, b"{}", token=None)[0], 401, path)
        code, data = self.request("GET", "/v1/status")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data)["api"], server.API)

    def test_the_service_answers_on_this_machine_only(self):
        self.assertEqual(self.service.server_address[0], "127.0.0.1")


class BadInput(Pair):
    def test_bad_input_is_refused_and_nothing_outside_the_shorts_folder_is_served(self):
        secret = os.path.join(self.srv_state, "..", "secret.txt")
        with open(secret, "w") as f:
            f.write("not for the PC")
        for path in ("/v1/shorts/../secret.txt/video", "/v1/shorts/%2e%2e%2fsecret.txt/text",
                     "/v1/shorts/" + "0" * 64 + "/video", "/v1/shorts/" + "A" * 64 + "/video", "/v1/nothing", "/"):
            code, data = self.request("GET", path)
            self.assertEqual(code, 404, path)
            self.assertNotIn(b"not for the PC", data)
        self.assertEqual(self.request("POST", "/v1/sync", b"not json")[0], 400)
        self.assertEqual(self.request("POST", "/v1/sync", b"[]")[0], 400)
        self.assertEqual(self.request("POST", "/v1/sync", json.dumps({"have": ["../../etc"]}).encode())[0], 400)
        self.assertEqual(self.request("POST", "/v1/sync", json.dumps({"have": "x"}).encode())[0], 400)
        self.assertEqual(self.request("POST", "/v1/sync", json.dumps({"names": "x" * (server.MAX_NAMES + 1)}).encode())[0], 400)
        self.assertEqual(self.request("POST", "/v1/confirm", json.dumps({"ids": ["../x"]}).encode())[0], 400)
        self.assertEqual(self.request("POST", "/v1/sync", b"{}", headers={"Content-Length": str(server.MAX_BODY + 1)})[0], 413)
        self.assertEqual(self.request("PUT", "/v1/sync", b"{}")[0], 405)
        self.assertEqual(self.request("DELETE", "/v1/status")[0], 405)

    def test_a_style_it_cannot_read_is_reported_not_a_crash(self):
        for sent in ("text", {"values": "x"}, {"values": {"zoom_amount": "Lots", "x" * 500: 1}, "schema": "two"}):
            code, data = self.request("POST", "/v1/sync", json.dumps({"style": sent}).encode())
            self.assertEqual(code, 200, sent)
            self.assertTrue(json.loads(data)["style_left_out"], sent)
        self.assertEqual(style.read(style.path_in(self.srv_state))["problem"], None)


class OneShortPerClip(Pair):
    """The person's rule: switching the setting either way, or both sides making a clip during an outage,
    never yields a duplicate."""

    def test_the_server_makes_and_the_pc_only_fetches(self):
        self.choose("server")
        self.twitch = [clip(1)]
        self.server_checks()
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})
        self.assertEqual([m[0] for m in self.makes], ["server"])
        self.assertEqual(self.last(), "1 new short from your server")
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})

    def test_both_sides_making_a_clip_in_an_outage_gives_one_short(self):
        self.choose("server")
        self.twitch = [clip(1)]
        self.up = False
        self.pc_checks()
        self.clock += dt.timedelta(minutes=31)
        self.pc_checks()
        self.server_checks()
        self.assertEqual(sorted(m[0] for m in self.makes), ["pc", "server"])
        self.up = True
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})
        with self.as_server():
            self.assertEqual(server.listed(server.refresh(server.Place())), [])

    def test_a_clip_the_pc_made_meanwhile_is_not_made_by_the_server(self):
        self.choose("pc")
        self.twitch = [clip(1)]
        self.pc_checks()
        self.choose("server")
        self.pc_checks()
        self.server_checks()
        self.assertEqual([m[0] for m in self.makes], ["pc"])
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})

    def test_every_order_of_switches_and_outages(self):
        steps = ("new clip", "server checks", "pc checks", "away", "back", "20 minutes", "this pc", "my server")
        for seed in range(40):
            with self.subTest(seed=seed):
                self.setUp_again()
                rng = random.Random(seed)
                n = 0
                for _ in range(30):
                    step = rng.choice(steps)
                    if step == "new clip":
                        n += 1
                        self.twitch.append(clip(n))
                    elif step == "server checks":
                        self.server_checks()
                    elif step == "pc checks":
                        self.pc_checks()
                    elif step in ("away", "back"):
                        self.up = step == "back"
                    elif step == "20 minutes":
                        self.clock += dt.timedelta(minutes=20)
                    else:
                        self.choose("pc" if step == "this pc" else "server")
                    self.assertLessEqual(max(self.pc_keys().values(), default=1), 1, (seed, step))
                self.up = True
                self.choose("server")
                self.pc_checks()
                self.server_checks()
                self.pc_checks()
                made = {m[1] for m in self.makes}
                self.assertEqual(dict(self.pc_keys()), {k: 1 for k in made}, seed)
                self.assertEqual(made, {c["slug"] for c in self.twitch}, seed)

    def setUp_again(self):
        self.stub(serverlink, now=lambda: self.clock)
        for folder in (shorts.OUT_DIR, shorts.STATE, self.srv_out, self.srv_state):
            if os.path.isdir(folder):
                for name in os.listdir(folder):
                    path = os.path.join(folder, name)
                    if os.path.isfile(path):
                        os.remove(path)
        self.twitch, self.makes, self.up, self.clock = [], [], True, START


class Checksums(Pair):
    def test_a_download_that_fails_its_checksum_is_not_kept_and_comes_again(self):
        self.choose("server")
        self.twitch = [clip(1)]
        self.server_checks()
        with self.as_server():
            server.refresh(server.Place())
        video = os.path.join(self.srv_out, "Moment 1.mp4")
        with open(video, "rb") as f:
            good = f.read()
        st = os.stat(video)
        with open(video, "wb") as f:
            f.write(b"X" * len(good))
        os.utime(video, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.pc_checks()
        self.assertEqual(os.listdir(shorts.OUT_DIR), [])
        self.assertEqual(self.last(), "1 short from your server arrived damaged and was not kept; it is fetched again at the next check")
        self.assertEqual(serverlink.summary(serverlink.pc_paths())["state"], "ok")
        with self.as_server():
            self.assertEqual(len(server.listed(server.ledger(server.Place()))), 1)
        with open(video, "wb") as f:
            f.write(good)
        os.utime(video, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})
        with open(os.path.join(shorts.OUT_DIR, "Moment 1.mp4"), "rb") as f:
            self.assertEqual(f.read(), good)

    def test_the_token_never_follows_a_redirect(self):
        heard = []

        class Elsewhere(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                heard.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.end_headers()

        other = http.server.HTTPServer(("127.0.0.1", 0), Elsewhere)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)

        class Away(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{other.server_address[1]}/v1/status")
                self.end_headers()

        moved = http.server.HTTPServer(("127.0.0.1", 0), Away)
        threading.Thread(target=moved.serve_forever, daemon=True).start()
        self.addCleanup(moved.server_close)
        self.addCleanup(moved.shutdown)
        with self.assertRaises(serverlink.Unreachable):
            serverlink.ask_status(f"clips-server http://127.0.0.1:{moved.server_address[1]} {TOKEN}")
        self.assertEqual(heard, [])


class TakingOver(Pair):
    def test_the_pc_takes_over_after_30_minutes_and_hands_back(self):
        self.choose("server")
        self.up = False
        self.twitch = [clip(1)]
        self.pc_checks()
        self.assertEqual(self.makes, [])
        self.assertEqual(self.last(), "can't reach your server since 4:00 PM; this PC takes over at 4:30 PM if it is still away")
        summary = serverlink.summary(serverlink.pc_paths())
        self.assertEqual(summary["state"], "down")
        self.assertIn("Can't reach your server since 4:00 PM", summary["line"])
        self.clock += dt.timedelta(minutes=29)
        self.pc_checks()
        self.assertEqual(self.makes, [])
        self.clock += dt.timedelta(minutes=1)
        self.pc_checks()
        self.assertEqual([m[0] for m in self.makes], ["pc"])
        self.assertEqual(serverlink.summary(serverlink.pc_paths())["line"],
                         "Can't reach your server since 4:00 PM: this PC is making new shorts until it is back.")
        self.up = True
        self.pc_checks()
        self.twitch.append(clip(2))
        self.server_checks()
        self.pc_checks()
        self.assertEqual([m[0] for m in self.makes], ["pc", "server"])
        self.assertEqual(serverlink.summary(serverlink.pc_paths())["state"], "ok")
        with open(shorts.LOG, encoding="utf-8") as f:
            log = f.read()
        self.assertIn("your server has not answered since 4:00 PM: this PC makes new shorts until it is back", log)
        self.assertIn("your server answers again", log)
        self.twitch.append(clip(3))
        self.pc_checks()
        self.assertEqual(len(self.makes), 2)

    def test_check_now_asks_the_server_and_waits_for_its_shorts(self):
        self.choose("server")
        self.twitch = [clip(1)]
        asked = []
        self.stub(server, check_now=lambda place: (asked.append(1), self.server_checks(), {"started": True})[-1])
        self.pc_checks(ask=True)
        self.assertEqual(asked, [1])
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})


class OldServerNewStyle(Pair):
    def test_a_server_given_a_newer_style_uses_what_it_knows_and_says_what_it_left_out(self):
        self.choose("server")
        with open(style.path_in(shorts.STATE), "w", encoding="utf-8") as f:
            json.dump({"schema": style.SCHEMA + 1, "revision": 7,
                       "values": {"zoom_amount": "More", "sparkle_level": "High", "caption_size": "Huge"}}, f)
        self.twitch = [clip(1)]
        self.pc_checks()
        self.server_checks()
        kept = style.read(style.path_in(self.srv_state))
        self.assertIsNone(kept["problem"])
        self.assertEqual(kept["values"]["zoom_amount"], "More")
        self.assertEqual(kept["revision"], 7)
        self.pc_checks()
        with open(os.path.join(shorts.OUT_DIR, "Moment 1.txt"), encoding="utf-8") as f:
            self.assertIn('"zoom_amount":"More"', f.read())
        warned = " ".join(serverlink.summary(serverlink.pc_paths())["warnings"])
        self.assertIn("too old for all of My style", warned)
        self.assertIn("sparkle_level", warned)

    def test_an_older_server_is_named_in_plain_words(self):
        said = serverlink.warnings({"version": "v1.0.8", "style_schema": style.SCHEMA}, "1.0.9")
        self.assertEqual(said, ["Your server runs Clips 1.0.8, older than this Clips (1.0.9). "
                                "It puts in the newest release by itself within 6 hours."])
        self.assertEqual(serverlink.warnings({"version": "v1.0.9", "style_schema": style.SCHEMA}, "1.0.9"), [])

    def test_the_server_always_works_at_full_quality(self):
        with open(os.path.join(self.srv_state, "stream-editing.json"), "w", encoding="utf-8") as f:
            json.dump({"mode": "Performance"}, f)
        self.stub(shorts, match_priority_to_stream=lambda: "live")
        self.twitch = [clip(1)]
        self.server_checks()
        self.assertEqual(self.makes[0][2], {})


class Memory(Pair):
    def test_the_server_waits_when_memory_is_short_and_says_why(self):
        self.stub(server, memory=lambda: (int(2.1 * 1024**3), False))
        self.twitch = [clip(1)]
        self.server_checks()
        self.assertEqual(self.makes, [])
        with open(os.path.join(self.srv_state, "last.json"), encoding="utf-8") as f:
            said = json.load(f)["text"]
        self.assertEqual(said, "waiting: only 2.1 GB of memory is free and a short needs 5.0 GB "
                               "(one peaks at about 4.7 GB); trying again at the next check")
        with self.as_server():
            self.assertEqual(shorts.load_seen(), {})
        self.stub(server, memory=lambda: (8 * 1024**3, True))
        self.server_checks()
        self.assertEqual(len(self.makes), 1)


class ContainerMemory(unittest.TestCase):
    def test_file_cache_the_container_can_give_back_counts_as_free(self):
        # Found 2026-12-18 on the server: 5 GB of cache made 8.4 GB available read as 3.3 GB, so no short started.
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        os.makedirs(os.path.join(root, "proc"))
        cgroup = os.path.join(root, "sys", "fs", "cgroup")
        os.makedirs(cgroup)
        gib = 1024 ** 3
        for name, text in (("proc/meminfo", f"MemAvailable: {int(8.4 * 1024 * 1024)} kB\n"),
                           ("sys/fs/cgroup/memory.max", str(int(9.2 * gib))),
                           ("sys/fs/cgroup/memory.current", str(int(5.8 * gib))),
                           ("sys/fs/cgroup/memory.stat", f"anon {int(0.8 * gib)}\nfile {int(4.8 * gib)}\ninactive_file {int(4.0 * gib)}\n")):
            with open(os.path.join(root, name), "w") as f:
                f.write(text)
        self.assertAlmostEqual(compare.memory_available(root) / gib, 7.4, places=1)


class KeptUntilConfirmed(Pair):
    def test_shorts_stay_until_the_pc_confirms_then_a_set_number_of_days(self):
        self.twitch = [clip(1)]
        self.server_checks()
        place = server.Place(self.srv_state, self.srv_out)
        book = server.refresh(place)
        later = dt.datetime.now() + dt.timedelta(days=server.UNCONFIRMED_DAYS - 1)
        self.assertEqual(server.tidy(place, book, later), [])
        self.assertTrue(os.path.exists(os.path.join(self.srv_out, "Moment 1.mp4")))
        server.confirm(place, list(book))
        book = server.ledger(place)
        self.assertEqual(server.tidy(place, book, dt.datetime.now() + dt.timedelta(days=server.KEEP_DAYS - 1)), [])
        self.assertEqual(server.tidy(place, book, dt.datetime.now() + dt.timedelta(days=server.KEEP_DAYS + 1)), ["Moment 1.mp4"])
        self.assertEqual(sorted(os.listdir(self.srv_out)), [])
        with self.as_server():
            shorts.watch_once()
        self.assertEqual(len(self.makes), 1)


@unittest.skipIf(os.name == "nt", "the server is a Linux server")
class KeepsItselfUpToDate(Pair):
    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                              capture_output=True, text=True).stdout.strip()

    def release(self, tag, on_main=True, install="echo installed $*"):
        work = os.path.join(self.tmp.name, "upstream")
        if not os.path.isdir(work):
            self.git("init", "-q", "-b", "main", work)
            self.git("commit", "-q", "--allow-empty", "-m", "start", cwd=work)
        os.makedirs(os.path.join(work, "tools", "server"), exist_ok=True)
        with open(os.path.join(work, "tools", "server", "install.sh"), "w") as f:
            f.write(f"#!/bin/bash\n{install}\n")
        self.git("add", "-A", cwd=work)
        self.git("commit", "-q", "-m", tag, cwd=work)
        self.git("tag", tag, cwd=work)
        if not on_main:
            self.git("reset", "-q", "--hard", "HEAD~1", cwd=work)
        return work

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp.name, "server home")
        os.makedirs(os.path.join(self.home, "versions", "v1.0.8", "clips"))
        with open(os.path.join(self.home, "versions", "v1.0.8", "RELEASE"), "w") as f:
            f.write("v1.0.8\n")
        self.stub(server, HOME=self.home)
        self.stub(shorts, HERE=os.path.join(self.home, "versions", "v1.0.8", "clips"))

    def update(self, tag, upstream):
        bare = os.path.join(self.home, "repo")
        if not os.path.isdir(bare):
            self.git("clone", "-q", "--bare", upstream, bare)
        self.stub(server, latest_release=lambda: tag)
        with self.as_server():
            code = server.update()
            said = server.read_json(server.Place().file("update.json"), {})
        return code, said["text"]

    def test_a_newer_release_on_main_is_put_in(self):
        upstream = self.release("v1.0.9")
        self.assertEqual(self.update("v1.0.9", upstream), (0, "updated from v1.0.8 to v1.0.9"))

    def test_a_release_not_on_main_or_failing_its_self_test_is_not(self):
        upstream = self.release("v1.0.9", on_main=False)
        self.assertEqual(self.update("v1.0.9", upstream), (1, "v1.0.9 is not on main; not put in"))
        upstream = self.release("v1.1.0", install="echo FAILED: the text reader; exit 1")
        code, said = self.update("v1.1.0", upstream)
        self.assertEqual(code, 1)
        self.assertTrue(said.startswith("v1.1.0 failed its self-test and was taken out again; still on v1.0.8"), said)

    def test_never_while_a_short_is_being_made_and_not_when_up_to_date(self):
        upstream = self.release("v1.0.9")
        with self.as_server():
            os.makedirs(shorts.STATE, exist_ok=True)
            check = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "shorts.py", "watch"])
            self.addCleanup(check.wait)
            self.addCleanup(check.kill)
            with open(shorts.LOCK, "w") as f:
                f.write(str(check.pid))
        self.assertEqual(self.update("v1.0.9", upstream),
                         (0, "v1.0.9 is out; a short is being made, so it goes in at the next update check"))
        self.assertEqual(self.update("v1.0.8", upstream), (0, "up to date (v1.0.8)"))


class TheLine(unittest.TestCase):
    def test_the_line_the_install_prints_is_read_and_anything_else_is_refused_plainly(self):
        self.assertEqual(serverlink.parse_line(f"  clips-server https://box.example.ts.net:8743 {TOKEN}\n"),
                         ("https://box.example.ts.net:8743", TOKEN))
        self.assertEqual(serverlink.parse_line(f"clips-server http://127.0.0.1:8742/ {TOKEN}")[0], "http://127.0.0.1:8742")
        for bad in ("", "hello", f"clips-server https://box:8743 short", f"clips-server http://box.example.ts.net {TOKEN}",
                    f"clips-server https://user:pw@box {TOKEN}", f"clips-server https://box/../x {TOKEN}",
                    f"clips-server ftp://box {TOKEN}", f"clips-server https://box:99999 {TOKEN}"):
            with self.assertRaises(ValueError, msg=bad) as e:
                serverlink.parse_line(bad)
            self.assertTrue(str(e.exception).startswith("That") or str(e.exception).startswith("The address"), bad)


class CheckNowOnThePC(Pair):
    def test_asking_the_server_does_not_wait_behind_a_make(self):
        # Found in self-review: Check now waits up to 15 minutes for the server, and held the window's one-make queue.
        self.choose("server")
        started = threading.Event()

        class Ran:
            stdout = []

            def __init__(self, args, **kw):
                started.set()

            def wait(self):
                return 0

        self.stub(app.subprocess, Popen=Ran)
        with app._one_at_a_time:
            job = app.Api().check_now()
            self.assertTrue(started.wait(5), "Check now waited for the make")
        self.assertTrue(job["ok"])


class TheWindow(Pair):
    """In a trial window, pasting the line connects, and Check now brings the server's short into To judge
    with an ID, the same way the window lists the PC's own."""

    def test_paste_then_check_now(self):
        self.stub(serverlink, saved_line=self.saved[(serverlink, "saved_line")])
        trial = os.path.join(self.tmp.name, "trial")
        os.makedirs(trial)
        for name in ("SCORES", "OLD_SCORES", "DROPS", "REEDITS", "IDS", "TRIAL", "STYLE"):
            self.saved.setdefault((app, name), getattr(app, name))
        self.saved.setdefault((shorts, "OUT_DIR"), shorts.OUT_DIR)
        app.use_folder(trial)
        self.stub(app, thumb_for=lambda path, name, stamp: ("", 0), task_state=lambda: {"exists": False, "on": False})
        self.addCleanup(serverlink._memory.clear)
        api = app.Api()
        self.assertEqual(api.state()["maker"]["where"], "pc")
        refused = api.connect_server("clips-server http://127.0.0.1:9 " + TOKEN)
        self.assertFalse(refused["ok"])
        self.assertTrue(refused["error"].startswith("Not connected: your server didn't answer"))
        self.twitch = [clip(1)]
        self.server_checks()
        done = api.connect_server(self.line)
        self.assertTrue(done["ok"], done)
        self.assertRegex(done["message"], r"^Connected: my server last checked \d{1,2}:\d\d [AP]M$")
        self.server_checks()
        job = api.check_now()
        self.assertTrue(job["ok"])
        for _ in range(200):
            if app._jobs[job["job"]]["state"] != "running":
                break
            threading.Event().wait(0.05)
        self.assertEqual(app._jobs[job["job"]]["state"], "done", app._jobs[job["job"]])
        items = api.state()["items"]
        self.assertEqual([(i["key"], i["id"]) for i in items], [(clip(1)["slug"], "C-1")])
        self.assertEqual(api.state()["maker"]["state"], "ok")
        self.assertFalse(os.path.exists(os.path.join(shorts.STATE, "seen.json")))


class FirstContact(Pair):
    """Found in review: a new server made the last week of clips again, because it hadn't heard from the PC."""

    def test_a_new_server_makes_nothing_until_the_pc_says_what_it_has(self):
        os.remove(os.path.join(self.srv_state, "pc.json"))
        self.choose("pc")
        self.twitch = [clip(1), clip(2)]
        self.pc_checks()
        self.assertEqual([m[0] for m in self.makes], ["pc", "pc"])
        self.server_checks()
        self.assertEqual(len(self.makes), 2)
        with open(os.path.join(self.srv_state, "last.json"), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["text"].startswith("waiting: no PC has connected yet"))
        self.addCleanup(serverlink._memory.clear)
        done = serverlink.connect(serverlink.pc_paths(), self.line, trial=True)
        self.assertTrue(done["ok"], done)
        self.twitch.append(clip(3))
        self.server_checks()
        self.assertEqual([m[1] for m in self.makes[2:]], [clip(3)["slug"]])

    def test_a_clip_the_pc_reports_while_the_server_works_through_others_is_left_alone(self):
        self.twitch = [clip(1), clip(2)]
        real = self.fake_make

        def make_then_pc_reports(src, title=None, info=None, **kw):
            out = real(src, title, info, **kw)
            server.take_have(server.Place(self.srv_state, self.srv_out), [clip(2)["slug"]])
            return out

        self.fake_make = make_then_pc_reports
        self.stub(shorts, make_short=lambda *a, **kw: self.fake_make(*a, **kw))
        self.server_checks()
        self.assertEqual([m[1] for m in self.makes], [clip(1)["slug"]])


class ChoosingThisPC(Pair):
    """Found in review: choosing This PC left the server making every clip, and its disk filling."""

    def test_the_server_stops_while_the_pc_makes_them_and_starts_again_when_chosen(self):
        self.choose("server")
        self.pc_checks()
        done = serverlink.choose(serverlink.pc_paths(), "pc")
        self.assertEqual(done, {"ok": True})
        self.twitch = [clip(1)]
        self.server_checks()
        self.assertEqual(self.makes, [])
        with open(os.path.join(self.srv_state, "last.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["text"], "waiting: the PC makes new shorts itself (chosen in its window)")
        self.pc_checks()
        self.assertEqual([m[0] for m in self.makes], ["pc"])
        self.choose("server")
        self.twitch.append(clip(2))
        self.pc_checks()
        self.server_checks()
        self.pc_checks()
        self.assertEqual([m[0] for m in self.makes], ["pc", "server"])
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1, clip(2)["slug"]: 1})

    def test_if_the_server_was_away_the_pc_watcher_tells_it_later(self):
        self.choose("server")
        self.pc_checks()
        self.up = False
        self.assertTrue(serverlink.choose(serverlink.pc_paths(), "pc")["note"].startswith("Your server couldn't be told"))
        self.up = True
        self.pc_checks()
        self.twitch = [clip(1)]
        self.server_checks()
        self.assertEqual(self.makes, [])
        with open(os.path.join(self.srv_state, "last.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["text"], "waiting: the PC makes new shorts itself (chosen in its window)")

    def test_shorts_the_pc_never_fetches_go_after_30_days(self):
        self.twitch = [clip(1)]
        self.server_checks()
        place = server.Place(self.srv_state, self.srv_out)
        book = server.refresh(place)
        later = dt.datetime.now() + dt.timedelta(days=server.UNCONFIRMED_DAYS + 1)
        self.assertEqual(server.tidy(place, book, later), ["Moment 1.mp4"])


class YearsOfClips(Pair):
    """Found in review: every clip ever seen was sent, so after about a year the server refused the list."""

    def test_only_recent_clips_are_sent(self):
        self.choose("server")
        old = (START - dt.timedelta(days=200)).isoformat()
        shorts.save_seen({f"Old{i}": {"done": f"old {i}.mp4", "at": old} for i in range(server.MAX_HAVE + 10)})
        self.twitch = [clip(1)]
        self.server_checks()
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})
        self.assertEqual(serverlink.summary(serverlink.pc_paths())["state"], "ok")


class CutOff(Stubbed):
    """Found in review: a server that stopped answering partway didn't count toward the 30 minutes."""

    def test_an_answer_that_stops_partway_counts_as_not_answering(self):
        self.stub(serverlink, TIMEOUT=0.5, FETCH_TIMEOUT=0.5)
        let_go = threading.Event()
        self.addCleanup(let_go.set)

        class Stalls(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "1000")
                self.end_headers()
                self.wfile.write(b'{"api": 1')
                self.wfile.flush()
                let_go.wait(10)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stalls)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        link = serverlink.Server(f"clips-server http://127.0.0.1:{srv.server_address[1]} {TOKEN}")
        with self.assertRaises(serverlink.Unreachable):
            link.call("GET", "/v1/status")
        dest = os.path.join(self.tmp.name, "x.part.mp4")
        with self.assertRaises(serverlink.Unreachable):
            link.fetch("/v1/shorts/x/video", 1000, "0" * 64, dest)
        self.assertFalse(os.path.exists(dest))


class CheckNowOnTheServer(Pair):
    """Found in review: a check started by Check now ran inside the service, so restarting the service killed its make."""

    def test_check_now_starts_the_watch_unit_when_there_is_one(self):
        ran = []
        self.stub(server.subprocess, run=lambda args, **kw: ran.append(args), Popen=lambda *a, **kw: self.fail("spawned in the service"))
        os.environ["CLIPS_WATCH_UNIT"] = "clips-watch.service"
        self.addCleanup(os.environ.pop, "CLIPS_WATCH_UNIT", None)
        self.assertEqual(server.check_now(server.Place(self.srv_state, self.srv_out)), {"started": True})
        self.assertEqual(ran, [["systemctl", "--user", "start", "--no-block", "clips-watch.service"]])


class SwitchingBack(Pair):
    """Found in review round 2."""

    def test_a_short_that_never_arrived_is_made_here_once_this_pc_is_chosen(self):
        self.choose("server")
        self.twitch = [clip(1)]
        self.server_checks()

        def damaged(*a, **kw):
            raise serverlink.Damaged()

        real = serverlink.take_short
        self.stub(serverlink, take_short=damaged)
        self.pc_checks()
        self.stub(serverlink, take_short=real)
        self.assertEqual(self.pc_keys(), {})
        self.assertEqual(serverlink.choose(serverlink.pc_paths(), "pc"), {"ok": True})
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})
        self.choose("server")
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})

    def test_this_pc_chosen_during_check_now_with_a_damaged_download_still_makes_it(self):
        # Found in review round 3: Check now's last sync put the clip back in made-elsewhere after This PC was chosen.
        self.choose("server")
        self.pc_checks()
        self.twitch = [clip(1)]

        def check_now(place):
            self.server_checks()
            serverlink.choose(serverlink.pc_paths(), "pc")
            return {"started": True}

        def damaged(*a, **kw):
            raise serverlink.Damaged()

        real = serverlink.take_short
        self.stub(server, check_now=check_now)
        self.stub(serverlink, take_short=damaged)
        self.pc_checks(ask=True)
        self.stub(serverlink, take_short=real)
        self.pc_checks()
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})

    def test_choosing_my_server_again_tells_it_at_once(self):
        self.choose("server")
        self.pc_checks()
        serverlink.choose(serverlink.pc_paths(), "pc")
        self.assertEqual(serverlink.choose(serverlink.pc_paths(), "server"), {"ok": True})
        self.twitch = [clip(1)]
        self.server_checks()
        self.assertEqual([m[0] for m in self.makes], ["server"])

    def test_check_now_tells_the_server_before_asking_it_to_check(self):
        self.choose("server")
        self.pc_checks()
        serverlink.choose(serverlink.pc_paths(), "pc")
        self.choose("server")
        self.twitch = [clip(1)]
        self.stub(server, check_now=lambda place: (self.server_checks(), {"started": True})[-1])
        self.pc_checks(ask=True)
        self.assertEqual([m[0] for m in self.makes], ["server"])
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})
        self.assertFalse(any("waiting" in w for w in serverlink.summary(serverlink.pc_paths())["warnings"]))

    def test_a_make_in_the_window_that_died_is_not_reported_as_had(self):
        old = (START - dt.timedelta(hours=2)).isoformat()
        fresh = (START - dt.timedelta(minutes=5)).isoformat()
        shorts.save_seen({"Died": {"making": True, "at": old}, "Going": {"making": True, "at": fresh}})
        self.assertEqual(serverlink.keys_here(serverlink.pc_paths()), {"Going"})

    def test_a_full_disk_here_is_not_the_server_being_away(self):
        self.twitch = [clip(1)]
        self.server_checks()
        (sha, e), = server.refresh(server.Place(self.srv_state, self.srv_out)).items()
        real = open

        class Full:
            def __init__(self, path, mode):
                self.f = real(path, mode)

            def write(self, data):
                raise OSError(28, "No space left on device")

            def close(self):
                self.f.close()

        serverlink.open = Full
        self.addCleanup(delattr, serverlink, "open")
        dest = os.path.join(self.tmp.name, "x.part.mp4")
        with self.assertRaises(OSError) as caught:
            serverlink.Server(self.line).fetch(f"/v1/shorts/{sha}/video", e["size"], sha, dest)
        self.assertNotIsInstance(caught.exception, serverlink.Unreachable)
        self.assertFalse(os.path.exists(dest))


class WhatsWorkingCounts(Pair):
    """What's working's "Where are your shorts?" counts every clip the server found, as it does the PC's own."""

    def test_clips_the_server_made_skipped_or_gave_up_on_are_counted_on_the_page(self):
        self.stub(serverlink, saved_line=self.saved[(serverlink, "saved_line")])
        trial = os.path.join(self.tmp.name, "trial")
        os.makedirs(trial)
        for name in ("SCORES", "OLD_SCORES", "DROPS", "REEDITS", "IDS", "TRIAL", "STYLE"):
            self.saved.setdefault((app, name), getattr(app, name))
        self.saved.setdefault((shorts, "OUT_DIR"), shorts.OUT_DIR)
        app.use_folder(trial)
        self.stub(app, thumb_for=lambda path, name, stamp: ("", 0), task_state=lambda: {"exists": False, "on": True})
        self.addCleanup(serverlink._memory.clear)
        api = app.Api()
        self.assertTrue(api.connect_server(self.line)["ok"])
        self.twitch = [clip(1), clip(2), clip(3)]
        real = self.fake_make

        def make(src, title=None, info=None, **kw):
            if shorts.clip_slug(info["url"]) == clip(2)["slug"]:
                raise shorts.SkipClip("Twitch's subtitles")
            return real(src, title, info, **kw)

        self.stub(shorts, make_short=make)
        with self.as_server():
            shorts.save_seen({clip(3)["slug"]: {"failed": "boom", "tries": shorts.MAX_TRIES,
                                                "at": dt.datetime.now().isoformat(timespec="seconds")}})
        self.server_checks()
        job = api.check_now()
        for _ in range(200):
            if app._jobs[job["job"]]["state"] != "running":
                break
            threading.Event().wait(0.05)
        where = api.whats_working()["where"]
        self.assertEqual((where["found"], where["made"], where["skipped"], where["failed"], where["todo"]), (3, 1, 1, 1, 1))
        self.assertNotIn(clip(3)["slug"], serverlink.shorts_elsewhere(app.link_paths()))


    def test_a_clip_the_server_gave_up_on_is_made_here_under_this_pc(self):
        self.choose("server")
        self.twitch = [clip(1)]
        with self.as_server():
            shorts.save_seen({clip(1)["slug"]: {"failed": "boom", "tries": shorts.MAX_TRIES,
                                                "at": dt.datetime.now().isoformat(timespec="seconds")}})
        self.pc_checks()
        self.assertEqual(self.makes, [])
        serverlink.choose(serverlink.pc_paths(), "pc")
        self.clock += shorts.RETRY_AFTER
        self.stub(shorts, RETRY_AFTER=dt.timedelta(0))
        self.pc_checks()
        self.assertEqual([m[:2] for m in self.makes], [("pc", clip(1)["slug"])])
        self.assertEqual(self.pc_keys(), {clip(1)["slug"]: 1})


if __name__ == "__main__":
    unittest.main()
