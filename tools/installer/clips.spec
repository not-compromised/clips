# PyInstaller: one folder holding Clips.exe (the window, no console) and clips-cli.exe (the same
# program with a console, which the window starts to make shorts so it can read their progress).
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

root = os.path.abspath(os.path.join(SPECPATH, "..", "..", "clips"))
datas = [(os.path.join(root, "ui"), "ui"), (os.path.join(root, "assets"), "assets"),
         (os.path.join(SPECPATH, "bin"), "bin")]
binaries = []
hiddenimports = ["app", "shorts", "camfind", "gametext", "updates", "backup", "serverlink"] + collect_submodules("winrt")
for package in ("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "webview", "pythonnet",
                "clr_loader", "velopack", "keyring", "hf_xet", "winrt"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis([os.path.join(root, "launch.py")], pathex=[root], datas=datas, binaries=binaries,
             hiddenimports=hiddenimports, excludes=["tkinter"])
pyz = PYZ(a.pure)
window = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Clips", console=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="clips-cli", console=True)
COLLECT(window, cli, a.binaries, a.datas, name="Clips")
