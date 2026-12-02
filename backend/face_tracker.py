"""OpenCV face, upper-body & skin occupancy tracking for collision-free editorial caption placement."""

import os
import re
import subprocess
import tempfile

_CASCADE_CACHE = {}
_GRID_W = 12
_GRID_H = 16


def _get_cascade(name):
    import cv2

    if name not in _CASCADE_CACHE:
        path = os.path.join(cv2.data.haarcascades, name)
        clf = cv2.CascadeClassifier(path) if os.path.exists(path) else None
        _CASCADE_CACHE[name] = clf if (clf is not None and not clf.empty()) else None
    return _CASCADE_CACHE[name]


def _detect_person_state(bgr_img):
    """Detect face box + hair/neck/shoulder/torso/skin occupancy grid in normalized frame space."""
    import cv2
    import numpy as np

    h, w = bgr_img.shape[:2]
    gray = cv2.equalizeHist(cv2.cvtColor(bgr_img, cv2.COLOR_BGR2GRAY))

    faces = []
    for cname in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):
        clf = _get_cascade(cname)
        if clf is not None:
            det = clf.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(int(w * 0.11), int(h * 0.09)))
            if len(det) > 0:
                faces = list(det)
                break

    has_face = bool(faces)
    if has_face:
        fx, fy, fw, fh = max(faces, key=lambda b: int(b[2]) * int(b[3]))
        fx_n, fy_n = fx / float(w), fy / float(h)
        fw_n, fh_n = fw / float(w), fh / float(h)
        cx, cy = fx_n + fw_n * 0.5, fy_n + fh_n * 0.5
        chin_y = min(0.84, fy_n + fh_n)
    else:
        fx_n, fy_n, fw_n, fh_n = 0.30, 0.20, 0.40, 0.24
        cx, cy, chin_y = 0.50, 0.32, 0.44

    # Upper-body Haar detector (helps when speaker wears jackets/shirts over dark background)
    ub_box = None
    ub_clf = _get_cascade("haarcascade_upperbody.xml")
    if ub_clf is not None:
        ub_det = ub_clf.detectMultiScale(gray, scaleFactor=1.10, minNeighbors=3, minSize=(int(w * 0.24), int(h * 0.18)))
        if len(ub_det) > 0:
            ux, uy, uw, uh = max(ub_det, key=lambda b: int(b[2]) * int(b[3]))
            ub_box = (ux / float(w), uy / float(h), uw / float(w), uh / float(h))

    # Build normalized person occupancy mask [h, w] in [0..1]
    occ = np.zeros((h, w), dtype=np.float32)

    # 1) Skin mask (YCrCb + HSV) catches face, neck, shirtless torso, arms & gesturing hands
    ycrcb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2YCrCb)
    hsv = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2HSV)
    skin_ycrcb = cv2.inRange(ycrcb, (40, 132, 76), (255, 176, 128))
    skin_hsv = cv2.inRange(hsv, (0, 26, 42), (26, 200, 255))
    skin = cv2.bitwise_and(skin_ycrcb, skin_hsv)
    k7 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    skin = cv2.morphologyEx(skin, cv2.MORPH_CLOSE, k7)
    skin = cv2.dilate(skin, k7, iterations=1)
    occ = np.maximum(occ, (skin > 0).astype(np.float32) * 0.92)

    # 2) Compare against nearest perimeter wall reference (left vs right edge handles split-lighting walls)
    lab = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2LAB).astype(np.float32)
    top_strip_h = max(6, int(h * 0.14))
    side_strip_w = max(6, int(w * 0.12))
    bg_left = np.median(lab[:top_strip_h, :side_strip_w].reshape(-1, 3), axis=0)
    bg_right = np.median(lab[:top_strip_h, w - side_strip_w:].reshape(-1, 3), axis=0)
    dist_l = np.linalg.norm(lab - bg_left, axis=2)
    dist_r = np.linalg.norm(lab - bg_right, axis=2)
    bg_dist = np.minimum(dist_l, dist_r)
    # Edges emphasize clothed torso silhouette when contrast against curtain/wall is moderate
    edges = cv2.Canny(gray, 38, 110).astype(np.float32) / 255.0
    edges_blur = cv2.GaussianBlur(edges, (11, 11), 0)
    fg_cloth = np.clip((bg_dist - 18.0) / 28.0, 0.0, 1.0) * 0.65 + np.clip(edges_blur * 1.35, 0.0, 1.0) * 0.35

    # Constrain clothing signal inside anatomically plausible body envelope around detected head/upper-body
    yy, xx = np.mgrid[0:h, 0:w]
    xx_n = xx / float(w)
    yy_n = yy / float(h)
    if ub_box is not None:
        ux0, uy0, uw0, uh0 = ub_box
        torso_env = ((xx_n >= max(0.0, ux0 - 0.04)) & (xx_n <= min(1.0, ux0 + uw0 + 0.04)) & (yy_n >= max(0.0, uy0))).astype(np.float32)
    elif has_face:
        sh_half = max(fw_n * 1.18, 0.21)
        y_slope = np.clip((yy_n - chin_y) / 0.42, 0.0, 1.0) * 0.10
        torso_env = ((yy_n >= max(0.0, chin_y - 0.02)) & (np.abs(xx_n - cx) <= (sh_half + y_slope))).astype(np.float32)
    else:
        torso_env = np.zeros((h, w), dtype=np.float32)

    occ = np.maximum(occ, np.clip(fg_cloth * torso_env * 1.12, 0.0, 0.88))
    if ub_box is not None:
        ux0, uy0, uw0, uh0 = ub_box
        x_a, x_b = max(0, int(ux0 * w)), min(w, int((ux0 + uw0) * w))
        y_a, y_b = max(0, int(uy0 * h)), min(h, int(min(1.0, uy0 + uh0 * 1.20) * h))
        occ[y_a:y_b, x_a:x_b] = np.maximum(occ[y_a:y_b, x_a:x_b], 0.58)

    # 3) Protect true head + hair + chin box strictly without over-expanding horizontally into empty side wall
    if has_face:
        hx0 = max(0.0, fx_n - fw_n * 0.05)
        hx1 = min(1.0, fx_n + fw_n * 1.05)
        hy0 = max(0.0, fy_n - fh_n * 0.28)
        hy1 = min(0.95, fy_n + fh_n * 1.14)
        occ[int(hy0 * h):max(1, int(hy1 * h)), int(hx0 * w):max(1, int(hx1 * w))] = 1.0
        # Core chest column directly beneath chin
        cx0 = max(0.0, cx - max(fw_n * 0.80, 0.15))
        cx1 = min(1.0, cx + max(fw_n * 0.80, 0.15))
        occ[int(min(0.98, chin_y) * h):, int(cx0 * w):max(1, int(cx1 * w))] = np.maximum(
            occ[int(min(0.98, chin_y) * h):, int(cx0 * w):max(1, int(cx1 * w))],
            0.70,
        )
    else:
        hx0, hy0, hx1, hy1 = 0.30, 0.16, 0.70, 0.44

    grid_arr = cv2.resize(occ, (_GRID_W, _GRID_H), interpolation=cv2.INTER_AREA)
    grid = [[round(float(v), 2) for v in row] for row in grid_arr]

    return {
        "has_face": bool(has_face),
        "cx": round(float(cx), 4),
        "cy": round(float(cy), 4),
        "fx": round(float(fx_n), 4),
        "fy": round(float(fy_n), 4),
        "fw": round(float(fw_n), 4),
        "fh": round(float(fh_n), 4),
        "chin_y": round(float(chin_y), 4),
        "hx0": round(float(hx0), 4),
        "hy0": round(float(hy0), 4),
        "hx1": round(float(hx1), 4),
        "hy1": round(float(hy1), 4),
        "grid": grid,
    }


def extract_face_timeline(video_path, ffmpeg_exe="ffmpeg", duration=None):
    """Sample frames cleanly with 1 fast FFmpeg pass and track face + body occupancy across time."""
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
                state = _detect_person_state(bgr)
                state["t"] = t_sec
                samples.append(state)
    return samples


def _empty_state():
    return {
        "has_face": False,
        "cx": 0.50, "cy": 0.34,
        "fx": 0.30, "fy": 0.16, "fw": 0.40, "fh": 0.28, "chin_y": 0.44,
        "hx0": 0.26, "hy0": 0.12, "hx1": 0.74, "hy1": 0.46,
        "grid": [[0.0] * _GRID_W for _ in range(_GRID_H)],
    }


def _envelope_for_window(timeline, t_start, t_end):
    """Merge face + body grid across [t_start, t_end] so moving limbs & leaned head stay protected."""
    if not timeline:
        return _empty_state()
    in_win = [b for b in timeline if (t_start - 0.18) <= float(b.get("t", 0.0)) <= (t_end + 0.18)]
    if not in_win:
        mid = (t_start + t_end) * 0.5
        in_win = [min(timeline, key=lambda b: abs(float(b.get("t", 0.0)) - mid))]

    valid_faces = [b for b in in_win if b.get("has_face")] or [b for b in timeline if b.get("has_face")]
    if valid_faces:
        # Take conservative union of face/head boxes across the spoken phrase
        hx0 = min(float(b.get("hx0", b["fx"])) for b in valid_faces)
        hy0 = min(float(b.get("hy0", b["fy"])) for b in valid_faces)
        hx1 = max(float(b.get("hx1", b["fx"] + b["fw"])) for b in valid_faces)
        hy1 = max(float(b.get("hy1", b["chin_y"])) for b in valid_faces)
        fx = min(float(b["fx"]) for b in valid_faces)
        fy = min(float(b["fy"]) for b in valid_faces)
        fx1 = max(float(b["fx"] + b["fw"]) for b in valid_faces)
        chin_y = max(float(b["chin_y"]) for b in valid_faces)
        cx = sum(float(b["cx"]) for b in valid_faces) / len(valid_faces)
        cy = sum(float(b["cy"]) for b in valid_faces) / len(valid_faces)
        has_face = True
    else:
        d = _empty_state()
        hx0, hy0, hx1, hy1 = d["hx0"], d["hy0"], d["hx1"], d["hy1"]
        fx, fy, fx1, chin_y, cx, cy = d["fx"], d["fy"], d["fx"] + d["fw"], d["chin_y"], d["cx"], d["cy"]
        has_face = False

    merged_grid = [[0.0] * _GRID_W for _ in range(_GRID_H)]
    for b in in_win:
        g = b.get("grid")
        if not g:
            continue
        for r in range(min(_GRID_H, len(g))):
            for c_i in range(min(_GRID_W, len(g[r]))):
                val = float(g[r][c_i])
                if val > merged_grid[r][c_i]:
                    merged_grid[r][c_i] = val

    return {
        "has_face": has_face,
        "cx": cx, "cy": cy,
        "fx": fx, "fy": fy, "fw": fx1 - fx, "fh": chin_y - fy, "chin_y": chin_y,
        "hx0": hx0, "hy0": hy0, "hx1": hx1, "hy1": hy1,
        "grid": merged_grid,
    }


def _box_occupancy(grid, x0, y0, x1, y1):
    """Return (avg_occ, peak_occ) inside normalized rect [x0, y0, x1, y1]."""
    c0 = max(0, min(_GRID_W - 1, int(x0 * _GRID_W)))
    c1 = max(c0 + 1, min(_GRID_W, int(round(x1 * _GRID_W)) + 1))
    r0 = max(0, min(_GRID_H - 1, int(y0 * _GRID_H)))
    r1 = max(r0 + 1, min(_GRID_H, int(round(y1 * _GRID_H)) + 1))
    vals = [grid[r][c] for r in range(r0, r1) for c in range(c0, c1)]
    if not vals:
        return 0.0, 0.0
    return sum(vals) / len(vals), max(vals)


def _rects_overlap(ax0, ay0, ax1, ay1, bx0, by0, bx1, by1):
    return not (ax1 <= bx0 or ax0 >= bx1 or ay1 <= by0 or ay0 >= by1)


def compute_dynamic_caption_layout(captions, timeline, is_portrait=True):
    """Find collision-free editorial positions avoiding BOTH face/hair AND torso/arms/hands."""
    if not captions:
        return captions
    out = []
    last_zone = ""
    last_side = ""

    for idx, c in enumerate(captions):
        c_copy = dict(c)
        t_s = float(c_copy.get("orig_s", c_copy.get("s", 0.0)))
        t_e = float(c_copy.get("orig_e", c_copy.get("e", t_s + 0.8)))
        env = _envelope_for_window(timeline, t_s, t_e)
        grid = env["grid"]
        hx0, hy0, hx1, hy1 = env["hx0"], env["hy0"], env["hx1"], env["hy1"]
        cx, cy, chin_y = env["cx"], env["cy"], env["chin_y"]

        raw_words = (c_copy.get("text") or "").replace("|", " ").split()
        n_words = len(raw_words)
        max_wlen = max((len(w) for w in raw_words), default=5)
        total_chars = sum(len(w) for w in raw_words) + max(0, n_words - 1)

        # Estimate caption box footprint in normalized screen units
        cen_w = min(0.76, max(0.30, total_chars * 0.023 + 0.06))
        cen_h = 0.095 if n_words <= 4 else 0.125
        side_w = min(0.36, max(0.24, max(max_wlen * 0.029 + 0.05, (total_chars / 2.2) * 0.022 + 0.05)))
        side_h = 0.115 if n_words <= 4 else 0.145

        pad_fx, pad_fy = 0.018, 0.025
        safe_hx0, safe_hy0 = max(0.0, hx0 - pad_fx), max(0.0, hy0 - pad_fy)
        safe_hx1, safe_hy1 = min(1.0, hx1 + pad_fx), min(1.0, hy1 + pad_fy)

        candidates = []

        def _try_candidate(z_name, px, py, align, bw, bh, base_prior=0.0):
            if align == "left":
                bx0, bx1 = px, px + bw
            elif align == "right":
                bx0, bx1 = px - bw, px
            else:
                bx0, bx1 = px - bw * 0.5, px + bw * 0.5
            by0, by1 = py - bh * 0.5, py + bh * 0.5

            if bx0 < 0.04 or bx1 > 0.96 or by0 < 0.09 or by1 > 0.89:
                return
            if env["has_face"] and _rects_overlap(bx0, by0, bx1, by1, safe_hx0, safe_hy0, safe_hx1, safe_hy1):
                return

            avg_o, peak_o = _box_occupancy(grid, bx0, by0, bx1, by1)
            cost = avg_o * 6.0 + peak_o * 3.2 + base_prior
            if z_name == last_zone:
                cost += 1.45
            if align in ("left", "right") and align == last_side:
                cost += 0.35
            candidates.append((cost, avg_o, peak_o, z_name, round(px * 100.0, 1), round(py * 100.0, 1), align))

        # 1) Empty wall beside face/upper body on right & left
        if is_portrait and n_words <= 6:
            rx_start = max(safe_hx1 + 0.015, 0.51)
            if n_words <= 5 and 0.95 - rx_start >= max(0.22, side_w * 0.88):
                for ry in (0.24, 0.31, 0.37, 0.44):
                    _try_candidate("side_right", min(0.66, rx_start), ry, "left", side_w, side_h, base_prior=0.05 if idx > 0 else 0.35)
            # Also try upper-right open corner beside hair/head even on close centered shots
            if safe_hx1 <= 0.76:
                tr_x = max(0.56, min(0.66, safe_hx1))
                _try_candidate("top_right", tr_x, 0.21, "left", min(0.30, 0.94 - tr_x), side_h, base_prior=0.16 if idx > 0 else 0.34)

            lx_end = min(safe_hx0 - 0.015, 0.49)
            if n_words <= 5 and lx_end - 0.05 >= max(0.22, side_w * 0.88):
                for ly in (0.24, 0.31, 0.37, 0.44):
                    _try_candidate("side_left", max(0.34, lx_end), ly, "right", side_w, side_h, base_prior=0.05 if idx > 0 else 0.35)
            if safe_hx0 >= 0.24:
                tl_x = min(0.44, max(0.34, safe_hx0))
                _try_candidate("top_left", tl_x, 0.21, "right", min(0.30, tl_x - 0.06), side_h, base_prior=0.16 if idx > 0 else 0.34)

        # 2) Clean top headroom above hair (only when speaker has generous ceiling room)
        if safe_hy0 >= 0.185:
            _try_candidate("head_above", max(0.36, min(0.64, cx)), max(0.13, safe_hy0 - 0.055), "center", min(0.68, cen_w), cen_h, base_prior=0.22)

        # 3) Bottom safe band below hands/gestures + balanced chest/torso fallback
        for by_pct in (0.79, 0.74, 0.83):
            _try_candidate("bottom_safe", 0.50, by_pct, "center", cen_w, cen_h, base_prior=0.25 if idx == 0 else 0.38)

        chest_y0 = max(safe_hy1 + 0.06, min(0.66, chin_y + 0.13))
        _try_candidate("torso_center", max(0.40, min(0.60, cx)), chest_y0, "center", cen_w, cen_h, base_prior=0.45 if idx == 0 else 0.72)

        if candidates:
            candidates.sort(key=lambda item: item[0])
            _, avg_o, peak_o, z_name, px_pct, py_pct, align = candidates[0]
        else:
            z_name, px_pct, py_pct, align = ("bottom_safe", 50.0, 79.0, "center")
            avg_o = peak_o = 0.0

        last_zone = z_name
        last_side = align if align in ("left", "right") else last_side
        c_copy["dyn_pos"] = {
            "x": px_pct, "y": py_pct, "align": align, "zone": z_name,
            "body_occ": round(float(avg_o), 2),
        }
        out.append(c_copy)
    return out


_PUNCH_PT = {
    "resolve", "problema", "problemas", "maiores", "melhor", "segredo", "agora",
    "dinheiro", "valor", "valioso", "resultado", "verdade", "erro", "nunca", "sempre",
    "futuro", "diferenca", "diferença", "mudar", "muda", "capacidade", "preparado", "preparadas",
    "renda", "sucesso", "faturar", "mil", "milhão", "reais", "importante", "atenção",
}


def pick_contrast_cut_indices(captions):
    """Pick 1 impactful mid-video phrase ideal for Black->White full-screen contrast cutaway."""
    if not captions or len(captions) < 3:
        return set()
    best_idx, best_sc = -1, -1.0
    n = len(captions)
    for idx, c in enumerate(captions):
        if idx == 0 or (n >= 5 and idx == n - 1):
            continue
        txt = (c.get("text") or "").strip()
        words = txt.split()
        if not (2 <= len(words) <= 6):
            continue
        dur = float(c.get("e", 0)) - float(c.get("s", 0))
        if dur < 0.70:
            continue
        sc = 0.0
        pos_ratio = idx / float(max(1, n - 1))
        if 0.38 <= pos_ratio <= 0.85:
            sc += 4.0
        if re.search(r"\d+|%|mil\b|reais", txt, re.I):
            sc += 3.6
        for wd in re.findall(r"[a-zà-ú]+", txt.lower()):
            if wd in _PUNCH_PT:
                sc += 3.2
        if 3 <= len(words) <= 4:
            sc += 2.0
        if sc > best_sc:
            best_sc, best_idx = sc, idx
    return {best_idx} if best_idx >= 0 and best_sc >= 4.0 else set()


def pick_blur_focus_indices(captions, exclude_indices=None):
    """Pick 1 earlier/emotional phrase ideal for cinematic video-blur emphasis ('desfoque')."""
    if not captions or len(captions) < 4:
        return set()
    excl = set(exclude_indices or set())
    best_idx, best_sc = -1, -1.0
    n = len(captions)
    for idx, c in enumerate(captions):
        if idx in excl or idx == 0 or idx >= n - 1:
            continue
        if any(abs(idx - ei) <= 1 for ei in excl):
            continue
        txt = (c.get("text") or "").strip()
        words = txt.split()
        if not (2 <= len(words) <= 5):
            continue
        dur = float(c.get("e", 0)) - float(c.get("s", 0))
        if dur < 0.65:
            continue
        sc = 1.5
        pos_ratio = idx / float(max(1, n - 1))
        if 0.18 <= pos_ratio <= 0.65:
            sc += 3.0
        for wd in re.findall(r"[a-zà-ú]+", txt.lower()):
            if wd in _PUNCH_PT:
                sc += 2.8
        if sc > best_sc:
            best_sc, best_idx = sc, idx
    return {best_idx} if best_idx >= 0 and best_sc >= 3.8 else set()
