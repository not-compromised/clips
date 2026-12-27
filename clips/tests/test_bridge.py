"""The Clips window served as a web page (tools/council/bridge.py) has to work on another device, such as
a phone: its videos and pictures come from the page's own address, not from the machine it runs on."""
import json
import os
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

    def short(self):
        with urllib.request.urlopen(self.page + "api/state", data=b"[]", timeout=20) as r:
            text = r.read().decode()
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

    def test_nothing_outside_the_shorts_folder_is_served(self):
        for path in ("media/../secret.mp4", "media/%2e%2e/secret.mp4", "media/..%2fsecret.mp4", "media/BIG%20JUMP.txt"):
            with self.subTest(path):
                with self.assertRaises(urllib.error.HTTPError) as said:
                    urllib.request.urlopen(self.page + path, timeout=20)
                self.assertEqual(404, said.exception.code)
                said.exception.close()


if __name__ == "__main__":
    unittest.main()
