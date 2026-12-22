"""Find the webcam in a horizontal (16:9) stream clip and choose a 16:9 crop of it.

How: sample frames, find faces, keep the face that stays put the whole clip and
moves a little (a person, not a picture in the game), then look for the straight
edges of the cam box around that face in the clip's median frame.
"""
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "assets", "face_detection_yunet_2023mar.onnx")

CAM_HEIGHTS = 4.0   # default cam crop height, in face heights
FACE_FROM_TOP = 0.40  # where the face's centre sits in the default crop
EDGE_MIN = 0.55     # share of a line that must be edge to count as the cam border


def sample_frames(path, n=24, window=None):
    """n pictures spread evenly over the video, or over `window` (start, end) seconds of it: the part a
    short keeps of the stream around a clip, where the cam may have moved from the minute before."""
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    first = 0
    if window:
        fps = cap.get(cv2.CAP_PROP_FPS) or 60
        first = min(total - 1, max(0, int(window[0] * fps)))
        total = max(1, min(total, int(window[1] * fps)) - first)
    frames = []
    for i in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, first + int((i + 0.5) * total / n))
        ok, fr = cap.read()
        if ok:
            frames.append(fr)
    cap.release()
    return frames


def detect_faces(frames):
    h, w = frames[0].shape[:2]
    det = cv2.FaceDetectorYN.create(MODEL, "", (w, h), 0.6, 0.3, 50)
    found = []
    for i, fr in enumerate(frames):
        _, faces = det.detect(fr)
        if faces is not None:
            for f in faces:
                found.append((i, float(f[0]), float(f[1]), float(f[2]), float(f[3]), float(f[-1])))
    return found


def pick_streamer(found, n_frames):
    """Group faces by place; return the median box of the streamer's face, or None."""
    clusters = []
    for d in found:
        _, x, y, w, h, _ = d
        cx, cy = x + w / 2, y + h / 2
        for c in clusters:
            m = np.median(np.array([[e[1] + e[3] / 2, e[2] + e[4] / 2, e[4]] for e in c]), axis=0)
            if abs(cx - m[0]) < 1.2 * max(h, m[2]) and abs(cy - m[1]) < 1.2 * max(h, m[2]):
                c.append(d)
                break
        else:
            clusters.append([d])
    best = None
    for c in clusters:
        frames_seen = len({e[0] for e in c})
        if frames_seen < 0.3 * n_frames:
            continue
        a = np.array([e[1:5] for e in c])
        # A face that never moves by even a pixel is a picture in the game, not a person.
        if a[:, 0].std() < 1.0 and a[:, 1].std() < 1.0 and a[:, 3].std() < 1.0:
            continue
        key = (frames_seen, float(np.mean([e[5] for e in c])), float(np.median(a[:, 3])))
        if best is None or key > best[0]:
            best = (key, np.median(a, axis=0))
    return None if best is None else tuple(float(v) for v in best[1])


def _row_strength(img, y, x0, x1):
    """Share of pixels along row y (x0..x1) where the picture changes sharply between y-1 and y+1."""
    H = img.shape[0]
    a, b = img[max(y - 2, 0), x0:x1], img[min(y + 1, H - 1), x0:x1]
    return float((np.abs(a - b).max(axis=-1) > 28).mean())


def _col_strength(img, x, y0, y1):
    W = img.shape[1]
    a, b = img[y0:y1, max(x - 2, 0)], img[y0:y1, min(x + 1, W - 1)]
    return float((np.abs(a - b).max(axis=-1) > 28).mean())


def find_border(med, face):
    """Edges of the cam box around the face: (left, top, right, bottom); None for a side not found."""
    img = med.astype(np.int16)
    H, W = img.shape[:2]
    fx, fy, fw, fh = face
    cx = fx + fw / 2
    # Horizontal borders are tested along a stretch 4 face-heights wide, centred on the face.
    hx0, hx1 = int(max(0, cx - 2 * fh)), int(min(W, cx + 2 * fh))
    # Vertical borders along a stretch from just above the face to 2 face-heights below it.
    vy0, vy1 = int(max(0, fy - 0.5 * fh)), int(min(H, fy + 2.5 * fh))

    def best(cands, strength):
        scored = [(strength(v), v) for v in cands]
        scored = [s for s in scored if s[0] >= EDGE_MIN]
        if not scored:
            return None
        top_s = max(s[0] for s in scored)
        # Among near-equal lines take the one closest to the face (listed first).
        for s in scored:
            if s[0] >= top_s - 0.05:
                return s[1]

    top_c = list(range(int(fy - 0.3 * fh), int(max(1, fy - 3.0 * fh)), -1))
    bot_c = list(range(int(fy + fh + 0.8 * fh), int(min(H - 1, fy + fh + 3.5 * fh))))
    lef_c = list(range(int(fx - 0.5 * fh), int(max(1, fx - 6.0 * fh)), -1))
    rig_c = list(range(int(fx + fw + 0.5 * fh), int(min(W - 1, fx + fw + 6.0 * fh))))

    top = best(top_c, lambda y: _row_strength(img, y, hx0, hx1))
    bottom = best(bot_c, lambda y: _row_strength(img, y, hx0, hx1))
    left = best(lef_c, lambda x: _col_strength(img, x, vy0, vy1))
    right = best(rig_c, lambda x: _col_strength(img, x, vy0, vy1))
    # The picture's own edge is a border too, when the cam sits in a corner.
    if top is None and fy - 3.0 * fh <= 0:
        top = 0
    if bottom is None and fy + fh + 3.5 * fh >= H - 1:
        bottom = H
    if left is None and fx - 6.0 * fh <= 0:
        left = 0
    if right is None and fx + fw + 6.0 * fh >= W - 1:
        right = W
    return left, top, right, bottom


def choose_crop(face, border, W, H):
    """A 16:9 crop around the face that stays inside the cam box."""
    fx, fy, fw, fh = face
    cx, cy = fx + fw / 2, fy + fh / 2
    ch = min(H, CAM_HEIGHTS * fh)
    cw = ch * 16 / 9
    x0, y0 = cx - cw / 2, cy - FACE_FROM_TOP * ch
    x1, y1 = x0 + cw, y0 + ch
    left, top, right, bottom = border
    inset = 6  # stay clear of the border's own line
    if left is not None:
        x0 = max(x0, left + (inset if left > 0 else 0))
    if right is not None:
        x1 = min(x1, right - (inset if right < W else 0))
    if top is not None:
        y0 = max(y0, top + (inset if top > 0 else 0))
    if bottom is not None:
        y1 = min(y1, bottom - (inset if bottom < H else 0))
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    # Back to 16:9 inside what is left, keeping the face in view.
    w, h = x1 - x0, y1 - y0
    if w / h > 16 / 9:
        nw = h * 16 / 9
        nx = min(max(cx - nw / 2, x0), x1 - nw)
        x0, x1 = nx, nx + nw
    else:
        nh = w * 9 / 16
        ny = min(max(cy - FACE_FROM_TOP * nh, y0), y1 - nh)
        y0, y1 = ny, ny + nh
    # Even numbers for the video filters.
    x, y = int(round(x0)) // 2 * 2, int(round(y0)) // 2 * 2
    w, h = int(x1 - x0) // 2 * 2, int(y1 - y0) // 2 * 2
    return x, y, w, h


def _caption_box_in(frame):
    """True if the frame shows the stream's live captions: white words on a band near the bottom, the
    spoken word on a solid Twitch-purple box (about RGB 144, 70, 254)."""
    H, W = frame.shape[:2]
    y0, y1 = int(H * 0.86), int(H * 0.98)
    x0, x1 = int(W * 0.15), int(W * 0.85)
    band = frame[y0:y1, x0:x1].astype(np.int16)
    b, g, r = band[..., 0], band[..., 1], band[..., 2]
    purple = (b > 205) & (g > 35) & (g < 115) & (r > 100) & (r < 190)
    white = (b > 200) & (g > 200) & (r > 200)
    scale = H / 1080
    # The word's letters cut the box into a strip above and a strip below them; join the strips.
    tall = max(3, int(50 * scale))
    joined = cv2.morphologyEx(purple.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((tall, 3), np.uint8))
    n, _labels, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if not (45 * scale <= h <= 100 * scale and 25 * scale <= w <= 600 * scale):
            continue
        box_purple = purple[y:y + h, x:x + w].mean()
        box_white = white[y:y + h, x:x + w].mean()
        # A purple box with white letters on it. Measured on 2026-11-28: clips with the captions
        # show purple 0.18-0.36 and white 0.11-0.19 here; clips without show no such box at all.
        if box_purple >= 0.12 and box_white >= 0.06:
            return True
    return False


def has_live_captions(path, n=40, need=2):
    """Whether the clip carries the stream's own live captions (Twitch's subtitles)."""
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    found = 0
    for i in range(n):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int((i + 0.5) * total / n))
        ok, fr = cap.read()
        if ok and _caption_box_in(fr):
            found += 1
            if found >= need:
                break
    cap.release()
    return found >= need


def find_cam(path, debug=False, window=None):
    frames = sample_frames(path, window=window)
    if not frames:
        raise RuntimeError(f"could not read frames from {path}")
    H, W = frames[0].shape[:2]
    face = pick_streamer(detect_faces(frames), len(frames))
    info = {"size": (W, H), "face": face, "rect": None, "crop": None}
    med = np.median(np.stack(frames), axis=0).astype(np.uint8)
    if debug:
        info["median"] = med
    if face is None:
        return info
    border = find_border(med, face)
    info["border"] = border
    l, t, r, b = border
    info["rect"] = (l if l is not None else 0, t if t is not None else 0,
                    r if r is not None else W, b if b is not None else H)
    info["crop"] = choose_crop(face, border, W, H)
    return info
