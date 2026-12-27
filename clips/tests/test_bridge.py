"""The Clips window served as a web page (tools/council/bridge.py) has to work on another device, such as
a phone: its videos and pictures come from the page's own address, not from the machine it runs on."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BRIDGE = os.path.join(ROOT, "tools", "council", "bridge.py")
VIDEO = bytes(range(256)) * 8


class PageOnAnotherDevice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        folder = os.path.join(tmp.name, "shorts")
        os.makedirs(os.path.join(folder, "state"))
        with open(os.path.join(folder, "BIG JUMP.mp4"), "wb") as f:
            f.write(VIDEO)
        with open(os.path.join(tmp.name, "secret.mp4"), "wb") as f:
            f.write(b"outside the folder")
        with open(os.path.join(folder, "BIG JUMP.txt"), "w", encoding="utf-8") as f:
            f.write("Title: BIG JUMP\nGame: GTA VI\nTrimmed: nothing.\nSaid in it: (no speech found)\n\nCaption to paste:\nBIG JUMP\n")
        env = {**os.environ, "CLIPS_DATA": os.path.join(tmp.name, "data")}
        bridge = subprocess.Popen([sys.executable, "-B", BRIDGE, folder, "--port", "0"], env=env,
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(bridge.stdout.close)
        self.addCleanup(bridge.wait)
        self.addCleanup(bridge.kill)
        self.page = bridge.stdout.readline().strip()

    def ask(self, name, *args):
        with urllib.request.urlopen(self.page + "api/" + name, data=json.dumps(args).encode(), timeout=20) as r:
            return r.read().decode()

    def short(self):
        text = self.ask("state")
        self.assertNotIn("127.0.0.1", text)
        return json.loads(text)["items"][0]

    def test_a_short_plays_from_the_pages_own_address_and_can_be_skipped_through(self):
        file = self.short()["file"]
        self.assertEqual("/media/BIG%20JUMP.mp4", file.split("?")[0])
        ask = urllib.request.Request(self.page.rstrip("/") + file, headers={"Range": "bytes=256-259"})
        with urllib.request.urlopen(ask, timeout=20) as r:
            self.assertEqual((206, b"\x00\x01\x02\x03", "bytes 256-259/2048"),
                             (r.status, r.read(), r.headers["Content-Range"]))

    def test_a_phone_shows_the_whole_window(self):
        with urllib.request.urlopen(self.page, timeout=20) as r:
            self.assertIn('<meta name="viewport" content="width=900">', r.read().decode())

    def test_the_videos_tab_lists_made_up_streams(self):
        streams = json.loads(self.ask("saved_streams"))["streams"]
        self.assertEqual(["Made-up stream: GTA VI", "Made-up stream: Rocket League"], [s["title"] for s in streams])

    def test_nothing_pressed_in_the_page_reaches_another_program(self):
        with socket.create_server(("127.0.0.1", 0)) as elsewhere:
            elsewhere.settimeout(1)
            line = f"clips-server http://127.0.0.1:{elsewhere.getsockname()[1]} " + "k" * 43
            said = json.loads(self.ask("connect_server", line))
            self.assertEqual((False, "Not connected: your server didn't answer: is it on and on your tailnet?."),
                             (said["ok"], said["error"]))
            with self.assertRaises(TimeoutError):
                elsewhere.accept()

    def test_try_another_cut_shows_its_steps(self):
        name = "BIG JUMP.mp4"
        seen = json.loads(self.ask("cut_preview", name))
        started = json.loads(self.ask("cut_preview", name, "prepare", {"id": seen["id"]}))
        self.assertEqual("Check captions and openings",
                         json.loads(self.ask("state"))["jobs"][0]["label"] if started["ok"] else started["error"])

    def test_nothing_outside_the_shorts_folder_is_served(self):
        for path in ("media/../secret.mp4", "media/%2e%2e/secret.mp4", "media/..%2fsecret.mp4", "media/BIG%20JUMP.txt"):
            with self.subTest(path):
                with self.assertRaises(urllib.error.HTTPError) as said:
                    urllib.request.urlopen(self.page + path, timeout=20)
                self.assertEqual(404, said.exception.code)
                said.exception.close()


if __name__ == "__main__":
    unittest.main()
