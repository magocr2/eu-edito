"""Fast OpenCV face-timeline tracking and dynamic editorial caption placement."""

import os
import re
import subprocess
import tempfile

_CASCADE_CACHE = {}


def _get_cascade(name):
    import cv2

    if name not in _CASCADE_CACHE:
        path = os.path.join(cv2.data.haarcascades, name)
        clf = cv2.CascadeClassifier(path) if os.path.exists(path) else None
        _CASCADE_CACHE[name] = clf if (clf is not None and not clf.empty()) else None
    return _CASCADE_CACHE[name]


def _detect_face_box(bgr_img):
    """Return normalized primary face box dict from BGR image, or centered fallback."""
    import cv2

    h, w = bgr_img.shape[:2]
    gray = cv2.equalizeHist(cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY))
    faces = []
    for cname in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):
        clf = _get_cascade(cname)
        if clf is not None:
            det = clf.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(int(w * 0.12), int(h * 0.10)))
            if len(det) > 0:
                faces = list(det)
                break
    if not faces:
        return {"has_face": False, "cx": 0.5, "cy": 0.34, "fx": 0.30, "fy": 0.16, "fw": 0.40, "fh": 0.28, "chin_y": 0.44}

    fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
    fx_n, fy_n = fx / float(w), fy / float(h)
    fw_n, fh_n = fw / float(w), fh / float(h)
    return {
        "has_face": True,
        "cx": round(fx_n + fw_n * 0.5, 4),
        "cy": round(fy_n + fh_n * 0.5, 4),
        "fx": round(fx_n, 4),
        "fy": round(fy_n, 4),
        "fw": round(fw_n, 4),
        "fh": round(fh_n, 4),
        "chin_y": round(min(0.84, fy_n + fh_n), 4),
    }


def extract_face_timeline(video_path, ffmpeg_exe="ffmpeg", duration=None):
    """Sample frames cleanly with 1 fast FFmpeg pass and track face position across time."""
    import cv2

    dur = max(0.5, float(duration or 12.0))
    n_samples = max(4, min(28, int(round(dur * 1.4))))
    fps_val = max(0.35, min(2.0, n_samples / dur))
    samples = []
    with tempfile.TemporaryDirectory(prefix="euedito_facetrack_") as tmpdir:
        out_pat = os.path.join(tmpdir, "ft_%03d.jpg")
        r = subprocess.run(
            [ffmpeg_exe, "-y", "-i", str(video_path), "-vf", f"fps={fps_val:.3f},scale=-2:240", "-frames:v", str(n_samples), "-q:v", "6", out_pat],
            capture_output=True, timeout=25,
        )
        if r.returncode == 0:
            files = sorted(fn for fn in os.listdir(tmpdir) if fn.endswith(".jpg"))
            for i, fn in enumerate(files):
                bgr = cv2.imread(os.path.join(tmpdir, fn))
                if bgr is None:
                    continue
                t_sec = round((i + 0.5) / fps_val, 3)
                box = _detect_face_box(bgr)
                box["t"] = t_sec
                samples.append(box)
    return samples


def _nearest_face(timeline, t_sec):
    if not timeline:
        return {"has_face": False, "cx": 0.5, "cy": 0.34, "fx": 0.30, "fy": 0.16, "fw": 0.40, "fh": 0.28, "chin_y": 0.44}
    best = min(timeline, key=lambda b: abs(b["t"] - t_sec))
    if not best.get("has_face"):
        valid = [b for b in timeline if b.get("has_face")]
        if valid:
            return min(valid, key=lambda b: abs(b["t"] - t_sec))
    return best


def compute_dynamic_caption_layout(captions, timeline, is_portrait=True):
    """Compute editorial face-aware dynamic positions (dyn_pos: {x, y, align, zone}) for each block."""
    if not captions:
        return captions
    out = []
    last_zone = ""
    for idx, c in enumerate(captions):
        c_copy = dict(c)
        mid_t = (float(c_copy.get("orig_s", c_copy.get("s", 0.0))) + float(c_copy.get("orig_e", c_copy.get("e", 0.6)))) * 0.5
        f = _nearest_face(timeline, mid_t)
        fx, fy, fw, fh = f["fx"], f["fy"], f["fw"], f["fh"]
        cx, cy, chin_y = f["cx"], f["cy"], f["chin_y"]
        n_words = len((c_copy.get("text") or "").split())

        right_room = 1.0 - (fx + fw)
        left_room = fx
        can_side_r = is_portrait and f.get("has_face") and right_room >= 0.30 and n_words <= 4
        can_side_l = is_portrait and f.get("has_face") and left_room >= 0.30 and n_words <= 4

        chest_y = max(0.50, min(0.64, chin_y + 0.09))
        lower_y = max(0.60, min(0.75, chin_y + 0.17))

        # Cycle organically across non-overlapping face & chest regions matching reference editorial dynamics
        zone_pool = []
        if can_side_r and idx > 0:
            side_rx = min(0.62, max(0.54, fx + fw + 0.015))
            side_ry = max(0.28, min(0.49, cy + 0.01))
            zone_pool.append(("side_right", round(side_rx * 100, 1), round(side_ry * 100, 1), "left"))
        zone_pool.append(("torso_center", round(max(42.0, min(58.0, cx * 100)), 1), round(chest_y * 100, 1), "center"))
        if can_side_l and idx > 0:
            side_lx = max(0.38, min(0.46, fx - 0.015))
            side_ly = max(0.28, min(0.49, cy + 0.01))
            zone_pool.append(("side_left", round(side_lx * 100, 1), round(side_ly * 100, 1), "right"))
        zone_pool.append(("lower_chest", 50.0, round(lower_y * 100, 1), "center"))

        # Pick next complementary zone avoiding immediate repetition
        pick = zone_pool[idx % len(zone_pool)]
        if pick[0] == last_zone and len(zone_pool) > 1:
            for alt in zone_pool:
                if alt[0] != last_zone:
                    pick = alt
                    break
        z_name, px_pct, py_pct, align = pick
        last_zone = z_name
        c_copy["dyn_pos"] = {"x": px_pct, "y": py_pct, "align": align, "zone": z_name}
        out.append(c_copy)
    return out


_PUNCH_PT = {
    "resolve", "problema", "problemas", "maiores", "melhor", "segredo", "agora",
    "dinheiro", "valor", "valioso", "resultado", "verdade", "erro", "nunca", "sempre",
    "futuro", "diferenca", "diferença", "mudar", "muda", "capacidade", "preparado", "preparadas",
}


def pick_contrast_cut_indices(captions):
    """Pick 1 impactful mid-video phrase ideal for Black->White full-screen contrast cutaway."""
    if not captions or len(captions) < 3:
        return set()
    best_idx, best_sc = -1, -1.0
    n = len(captions)
    for idx, c in enumerate(captions):
        # Skip intro block 0 and final tail block unless video is tiny
        if idx == 0 or (n >= 5 and idx == n - 1):
            continue
        txt = (c.get("text") or "").strip()
        words = txt.split()
        if not (2 <= len(words) <= 6):
            continue
        dur = float(c.get("e", 0)) - float(c.get("s", 0))
        if dur < 0.75:
            continue
        sc = 0.0
        pos_ratio = idx / float(max(1, n - 1))
        if 0.35 <= pos_ratio <= 0.80:
            sc += 4.0
        if re.search(r"\d+|%|mil\b|reais", txt, re.I):
            sc += 3.5
        for wd in re.findall(r"[a-zà-ú]+", txt.lower()):
            if wd in _PUNCH_PT:
                sc += 3.2
        if 3 <= len(words) <= 4:
            sc += 2.0
        if sc > best_sc:
            best_sc, best_idx = sc, idx
    return {best_idx} if best_idx >= 0 and best_sc >= 4.0 else set()
