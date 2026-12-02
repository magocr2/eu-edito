"""Smart face/expression analysis and 3-model Reels/Shorts cover generator."""

import os
import subprocess
import tempfile
from pathlib import Path

FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

_CAMERA_FILTERS = {
    "clean": ",eq=brightness=0.03:contrast=1.06:saturation=1.08,unsharp=3:3:0.25:3:3:0.0",
    "cinema": ",eq=contrast=1.14:saturation=1.08:brightness=-0.015:gamma=0.96",
    "warm": ",colorbalance=rs=0.055:gs=0.015:bs=-0.05,eq=contrast=1.05:saturation=1.14:brightness=0.02",
}

_CASCADE_CACHE = {}


def _get_cascade(name):
    import cv2

    if name not in _CASCADE_CACHE:
        path = os.path.join(cv2.data.haarcascades, name)
        clf = cv2.CascadeClassifier(path) if os.path.exists(path) else None
        _CASCADE_CACHE[name] = clf if (clf is not None and not clf.empty()) else None
    return _CASCADE_CACHE[name]


def _load_pil_font(candidates, size):
    from PIL import ImageFont

    sz = max(12, int(size))
    for fn in candidates:
        fp = FONTS_DIR / fn
        if fp.exists():
            try:
                return ImageFont.truetype(str(fp), sz)
            except Exception:
                pass
    return ImageFont.load_default()


def _parse_hex_rgb(hx, fallback=(250, 204, 21)):
    c = (hx or "").strip().lstrip("#")
    if len(c) == 6:
        try:
            return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
        except Exception:
            pass
    return fallback


def _is_light_rgb(rgb):
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255.0 > 0.58


def analyze_face_and_expression(bgr_img):
    """Detect primary face bbox and score eyes-open, smile, sharpness & absence of grimace."""
    import cv2
    import numpy as np

    h, w = bgr_img.shape[:2]
    scale = min(1.0, 480.0 / max(1, max(h, w)))
    sw, sh = max(64, int(w * scale)), max(64, int(h * scale))
    small = cv2.resize(bgr_img, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 0.99 else bgr_img
    gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    raw_gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    faces = []
    is_frontal = True
    for cname in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml"):
        clf = _get_cascade(cname)
        if clf is not None:
            det = clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(int(sw * 0.10), int(sh * 0.10)))
            if len(det) > 0:
                faces = list(det)
                break
    if not faces:
        pclf = _get_cascade("haarcascade_profileface.xml")
        if pclf is not None:
            det = pclf.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(int(sw * 0.10), int(sh * 0.10)))
            if len(det) > 0:
                faces = list(det)
                is_frontal = False

    center_sharp = float(cv2.Laplacian(raw_gray[sh // 6 : (5 * sh) // 6, sw // 6 : (5 * sw) // 6], cv2.CV_64F).var())
    if not faces:
        return {
            "has_face": False,
            "cx": 0.5,
            "cy": 0.34,
            "fx": 0.28,
            "fy": 0.14,
            "fw": 0.44,
            "fh": 0.32,
            "chin_y": 0.46,
            "eyes_open": 0,
            "smiling": False,
            "grimace_penalty": False,
            "sharpness": round(center_sharp, 1),
            "quality_score": min(35.0, center_sharp / 8.0),
        }

    def _face_rank(box):
        bx, by, bw, bh = box
        cx_n = (bx + bw * 0.5) / sw
        return (bw * bh) * max(0.3, 1.0 - abs(cx_n - 0.5) * 0.8)

    fx, fy, fw, fh = max(faces, key=_face_rank)
    face_gray = raw_gray[fy : fy + fh, fx : fx + fw]
    face_eq = gray[fy : fy + fh, fx : fx + fw]
    sharp = float(cv2.Laplacian(face_gray, cv2.CV_64F).var()) if face_gray.size else center_sharp
    mean_luma = float(np.mean(face_gray)) if face_gray.size else 120.0

    # Eye openness detection in upper 58% of face box
    eye_roi = face_eq[0 : max(8, int(fh * 0.58)), :]
    eye_hits = []
    for ename in ("haarcascade_eye_tree_eyeglasses.xml", "haarcascade_eye.xml"):
        eclf = _get_cascade(ename)
        if eclf is not None and eye_roi.size:
            det_e = eclf.detectMultiScale(eye_roi, scaleFactor=1.1, minNeighbors=3, minSize=(max(8, fw // 9), max(8, fh // 9)))
            if len(det_e) > 0:
                eye_hits = list(det_e)
                break
    # Deduplicate overlapping left/right eye detections
    distinct_eyes = []
    for ex, ey, ew, eh in sorted(eye_hits, key=lambda b: b[0]):
        ecx = ex + ew * 0.5
        if not distinct_eyes or abs(ecx - distinct_eyes[-1]) > fw * 0.18:
            distinct_eyes.append(ecx)
    eyes_open = min(2, len(distinct_eyes))

    # Smile detection in lower 46% of face box
    smile_roi = face_eq[max(0, int(fh * 0.54)) : fh, :]
    smiling = False
    sclf = _get_cascade("haarcascade_smile.xml")
    if sclf is not None and smile_roi.size:
        det_s = sclf.detectMultiScale(
            smile_roi, scaleFactor=1.15, minNeighbors=22,
            minSize=(max(14, fw // 4), max(10, fh // 7)),
        )
        smiling = len(det_s) > 0

    # Detect wide gaping mid-speech mouth ("O" shape / grimace) to avoid awkward talking frames
    mouth_y0, mouth_y1 = int(fh * 0.64), int(fh * 0.90)
    mouth_x0, mouth_x1 = int(fw * 0.28), int(fw * 0.72)
    grimace_penalty = False
    if mouth_y1 > mouth_y0 + 4 and mouth_x1 > mouth_x0 + 4:
        cheek_roi = face_gray[int(fh * 0.44) : int(fh * 0.60), int(fw * 0.22) : int(fw * 0.78)]
        mouth_roi = face_gray[mouth_y0:mouth_y1, mouth_x0:mouth_x1]
        base_lum = float(np.median(cheek_roi)) if cheek_roi.size else mean_luma
        dark_mask = mouth_roi < max(20.0, base_lum * 0.56)
        dark_frac = float(np.mean(dark_mask)) if dark_mask.size else 0.0
        ys_dark, xs_dark = np.where(dark_mask)
        if dark_frac > 0.26 and len(ys_dark) > 8:
            mh = int(ys_dark.max() - ys_dark.min() + 1)
            mw = max(1, int(xs_dark.max() - xs_dark.min() + 1))
            if (mh / float(mw)) > 0.48 and not smiling:
                grimace_penalty = True

    fx_n, fy_n = fx / float(sw), fy / float(sh)
    fw_n, fh_n = fw / float(sw), fh / float(sh)
    cx_n = fx_n + fw_n * 0.5
    cy_n = fy_n + fh_n * 0.5
    chin_y_n = min(0.86, fy_n + fh_n)

    score = 120.0 if is_frontal else 65.0
    score += 42.0 if eyes_open >= 2 else (18.0 if eyes_open == 1 else -32.0)
    score += 40.0 if smiling else 10.0
    if grimace_penalty:
        score -= 48.0
    if sharp < 30.0:
        score -= 35.0
    else:
        score += min(38.0, sharp / 14.0)
    if 0.14 <= fh_n <= 0.56:
        score += 18.0
    if mean_luma < 42.0 or mean_luma > 238.0:
        score -= 20.0
    score -= abs(cx_n - 0.5) * 30.0

    return {
        "has_face": True,
        "cx": round(cx_n, 4),
        "cy": round(cy_n, 4),
        "fx": round(fx_n, 4),
        "fy": round(fy_n, 4),
        "fw": round(fw_n, 4),
        "fh": round(fh_n, 4),
        "chin_y": round(chin_y_n, 4),
        "eyes_open": eyes_open,
        "smiling": smiling,
        "grimace_penalty": grimace_penalty,
        "sharpness": round(sharp, 1),
        "quality_score": round(score, 2),
    }


def suggest_best_thumbnail_frame(video_path, ffmpeg_exe="ffmpeg", probe_fn=None):
    """Sample candidate timestamps across video and select sharpest smiling/neutral face frame."""
    import cv2

    dur = 4.0
    if probe_fn is not None:
        info = probe_fn(video_path)
        dur = max(0.3, float(info.get("duration") or 4.0))

    n_samples = 11 if dur >= 3.0 else max(4, min(8, int(dur * 2.5)))
    start_t = min(0.25, dur * 0.08)
    end_t = max(start_t + 0.15, dur - min(0.35, dur * 0.08))
    times = [round(start_t + (end_t - start_t) * (i / max(1, n_samples - 1)), 2) for i in range(n_samples)]

    best = None
    with tempfile.TemporaryDirectory(prefix="euedito_frames_") as tmpdir:
        # Fast multi-pass single-frame extraction scaled to 360px height
        for idx, ts in enumerate(times):
            out_jpg = os.path.join(tmpdir, f"f_{idx:02d}.jpg")
            r = subprocess.run(
                [ffmpeg_exe, "-y", "-ss", f"{ts:.2f}", "-i", str(video_path), "-vf", "scale=-2:360", "-frames:v", "1", "-q:v", "4", out_jpg],
                capture_output=True, timeout=12,
            )
            if r.returncode != 0 or not os.path.exists(out_jpg):
                continue
            bgr = cv2.imread(out_jpg)
            if bgr is None:
                continue
            info_f = analyze_face_and_expression(bgr)
            cand = {"time_s": ts, "face": info_f}
            if best is None or info_f["quality_score"] > best["face"]["quality_score"]:
                best = cand

    if best is None:
        return {
            "best_time_s": round(min(0.8, dur * 0.25), 2),
            "face": {"has_face": False, "chin_y": 0.46},
            "reason": "Quadro inicial selecionado.",
        }

    f = best["face"]
    if f["has_face"] and f["smiling"] and f["eyes_open"] >= 2:
        reason = "Expressão sorridente e rosto nítido sem cobrir o rosto."
    elif f["has_face"] and not f["grimace_penalty"]:
        reason = "Melhor expressão neutra/calma e foco nítido."
    elif f["has_face"]:
        reason = "Quadro mais nítido com rosto centralizado."
    else:
        reason = "Quadro com melhor nitidez e iluminação."

    return {"best_time_s": best["time_s"], "face": f, "reason": reason}


def _prepare_cover_canvas(media_path, ffmpeg_exe, target_w=1080, target_h=1920, is_photo=False, time_s=1.0, color_filter="none", color_grade=False):
    """Extract frame or smart-crop uploaded photo into crisp 9:16 portrait canvas with studio polish."""
    import cv2
    from PIL import Image, ImageEnhance, ImageFilter

    cf = (color_filter or "none").strip().lower()
    if is_photo:
        bgr = cv2.imread(str(media_path))
        if bgr is None:
            pil_in = Image.open(str(media_path)).convert("RGB")
            import numpy as np
            bgr = cv2.cvtColor(np.array(pil_in), cv2.COLOR_RGB2BGR)
        ih, iw = bgr.shape[:2]
        face = analyze_face_and_expression(bgr)
        target_ar = target_w / float(target_h)
        cur_ar = iw / float(max(1, ih))
        if cur_ar > target_ar:
            # Wide/square photo -> crop horizontally centered near detected face X
            crop_h = ih
            crop_w = int(round(crop_h * target_ar))
            fcx = face["cx"] if face["has_face"] else 0.5
            x0 = int(max(0, min(iw - crop_w, round(fcx * iw - crop_w * 0.5))))
            y0 = 0
        else:
            # Very tall photo -> crop vertically keeping face cleanly in upper-middle band
            crop_w = iw
            crop_h = int(round(crop_w / target_ar))
            fcy = face["cy"] if face["has_face"] else 0.34
            x0 = 0
            y0 = int(max(0, min(ih - crop_h, round(fcy * ih - crop_h * 0.34))))
        cropped = bgr[y0 : y0 + crop_h, x0 : x0 + crop_w]
        resized = cv2.resize(cropped, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)
        pil_rgb = Image.fromarray(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB))
        # Apply requested camera preset tone cleanly to custom photo too
        if cf == "clean":
            pil_rgb = ImageEnhance.Brightness(pil_rgb).enhance(1.06)
            pil_rgb = ImageEnhance.Contrast(pil_rgb).enhance(1.06)
            pil_rgb = ImageEnhance.Color(pil_rgb).enhance(1.08)
        elif cf == "cinema":
            pil_rgb = ImageEnhance.Contrast(pil_rgb).enhance(1.16)
            pil_rgb = ImageEnhance.Brightness(pil_rgb).enhance(0.96)
        elif cf == "warm":
            r, g, b = pil_rgb.split()
            r = r.point(lambda p: min(255, int(p * 1.05)))
            b = b.point(lambda p: int(p * 0.94))
            pil_rgb = Image.merge("RGB", (r, g, b))
            pil_rgb = ImageEnhance.Color(pil_rgb).enhance(1.12)
        if color_grade:
            pil_rgb = ImageEnhance.Contrast(pil_rgb).enhance(1.07).filter(ImageFilter.UnsharpMask(radius=1.4, percent=70, threshold=3))
        import numpy as np
        out_bgr = cv2.cvtColor(np.array(pil_rgb), cv2.COLOR_RGB2BGR)
        face_final = analyze_face_and_expression(out_bgr)
        return pil_rgb.convert("RGBA"), face_final

    # Video frame extraction
    cf_expr = _CAMERA_FILTERS.get(cf, "")
    grade_expr = ",unsharp=5:5:0.45:3:3:0.0,eq=contrast=1.06:saturation=1.10" if color_grade else ""
    vf = f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={target_w}:{target_h}{cf_expr}{grade_expr}"
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        raw_path = Path(tf.name)
    try:
        r = subprocess.run(
            [ffmpeg_exe, "-y", "-ss", f"{max(0.0, float(time_s)):.2f}", "-i", str(media_path), "-vf", vf, "-frames:v", "1", str(raw_path)],
            capture_output=True, text=True, timeout=30,
        )
        if r.returncode != 0 or not raw_path.exists():
            raise RuntimeError(f"Erro ao extrair quadro da capa: {(r.stderr or '')[-240:]}")
        bgr = cv2.imread(str(raw_path))
        face_final = analyze_face_and_expression(bgr) if bgr is not None else {"has_face": False, "chin_y": 0.45, "fy": 0.14, "fh": 0.30, "cx": 0.5}
        pil_img = Image.open(raw_path).convert("RGBA")
        return pil_img, face_final
    finally:
        raw_path.unlink(missing_ok=True)


def _wrap_text(draw, text, font, max_w, max_lines=3):
    words = (text or "").strip().split()
    if not words:
        return []
    lines, cur = [], []
    for wt in words:
        cand = " ".join(cur + [wt])
        if draw.textlength(cand, font=font) <= max_w or not cur:
            cur.append(wt)
        else:
            lines.append(" ".join(cur))
            cur = [wt]
    if cur:
        lines.append(" ".join(cur))
    return lines[:max_lines]


def _apply_face_safe_scrim(img, chin_y_n, block_top_px, fy_n=0.14, has_top_caption=False):
    """Darken only the chest/background under typography proportionally to local brightness, keeping face bright."""
    import numpy as np
    from PIL import Image, ImageDraw

    w, h = img.size
    rgb_arr = np.array(img.convert("RGB"))
    band_top = max(int(chin_y_n * h), block_top_px - int(h * 0.08))
    band_top = max(int(h * 0.38), min(int(h * 0.72), band_top))
    sample = rgb_arr[band_top:h, int(w * 0.12) : int(w * 0.88)]
    avg_luma = float(np.mean(sample)) if sample.size else 90.0
    max_alpha = int(max(165, min(232, 145 + (avg_luma / 255.0) * 95)))

    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scrim)
    fade_start = max(int(chin_y_n * h) - int(h * 0.01), band_top - int(h * 0.10))
    for y in range(fade_start, h):
        ratio = (y - fade_start) / max(1.0, float(h - fade_start))
        a = int(min(max_alpha, (ratio ** 1.35) * max_alpha))
        sdraw.line([(0, y), (w, y)], fill=(5, 8, 10, a))

    if has_top_caption or fy_n > 0.16:
        top_h = int(min(max(h * 0.18, fy_n * h * 0.92), h * 0.24))
        for y in range(0, top_h):
            ratio = 1.0 - (y / max(1.0, float(top_h)))
            sdraw.line([(0, y), (w, y)], fill=(5, 8, 10, int((ratio ** 1.2) * 140)))

    return Image.alpha_composite(img, scrim)


def _compute_safe_block_geometry(h, face, desired_block_h):
    """Anchor cover block cleanly on torso below detected chin without overlapping face or bottom Reels UI."""
    chin_px = int((face.get("chin_y") or 0.45) * h)
    fh_px = int((face.get("fh") or 0.28) * h)
    min_top = chin_px + max(int(h * 0.028), int(fh_px * 0.12)) if face.get("has_face") else int(h * 0.50)
    max_bot = int(h * 0.90)
    avail = max(int(h * 0.18), max_bot - min_top)
    fit_scale = min(1.0, max(0.68, avail / max(1.0, float(desired_block_h))))
    eff_bh = int(desired_block_h * fit_scale)
    ideal_top = int(h * 0.72 - eff_bh * 0.5)
    top_y = max(min_top, min(max_bot - eff_bh, ideal_top))
    return top_y, fit_scale


def generate_thumbnail_png(
    media_path,
    out_png,
    ffmpeg_exe="ffmpeg",
    probe_fn=None,
    time_s=1.0,
    title="",
    badge="",
    sub="",
    thumb_style="editorial_pill",
    accent_hex="#FACC15",
    color_filter="none",
    color_grade=False,
    is_photo=False,
):
    """Render one of 3 Reels/Shorts cover models anchored safely below detected face/chin."""
    from PIL import Image, ImageDraw, ImageFilter

    img, face = _prepare_cover_canvas(
        media_path, ffmpeg_exe, target_w=1080, target_h=1920,
        is_photo=is_photo, time_s=time_s, color_filter=color_filter, color_grade=color_grade,
    )
    w, h = img.size
    style = (thumb_style or "editorial_pill").strip().lower()
    # Map legacy names seamlessly to the 3 new studio reference styles
    if style in ("editorial", "editorial_pill", "model1"):
        style = "editorial_pill"
    elif style in ("impact", "sticker_stack", "model2"):
        style = "sticker_stack"
    else:
        style = "studio_gold"

    t_clean = (title or "").strip() or "ISSO MUDA TUDO"
    b_clean = (badge or "").strip()
    s_clean = (sub or "").strip()
    acc_rgb = _parse_hex_rgb(accent_hex, (37, 99, 235) if style == "editorial_pill" else (250, 204, 21))

    # Measure candidate height first to keep layout safely below chin and above bottom margin
    est_h = int(h * (0.24 if style == "editorial_pill" else (0.30 if style == "sticker_stack" else 0.30)))
    block_top, fit_sc = _compute_safe_block_geometry(h, face, est_h)

    has_top_note = bool(style == "sticker_stack" and s_clean and face.get("fy", 0.2) > 0.16)
    img = _apply_face_safe_scrim(img, face.get("chin_y") or 0.45, block_top, fy_n=face.get("fy") or 0.14, has_top_caption=has_top_note)
    draw = ImageDraw.Draw(img)

    if style == "editorial_pill":
        # MODELO 1 (ref: condensed ultra-bold white word(s) + solid colored pill tucked underneath)
        main_txt = t_clean.upper()
        font_sz = int(w * 0.145 * fit_sc)
        f_title = _load_pil_font(["Anton-Regular.ttf", "BebasNeue-Regular.ttf", "Montserrat-ExtraBold.ttf"], font_sz)
        lines = _wrap_text(draw, main_txt, f_title, int(w * 0.88), max_lines=2)
        while len(lines) > 1 and font_sz > int(w * 0.09) and any(draw.textlength(l, font=f_title) > w * 0.88 for l in lines):
            font_sz = int(font_sz * 0.90)
            f_title = _load_pil_font(["Anton-Regular.ttf", "BebasNeue-Regular.ttf", "Montserrat-ExtraBold.ttf"], font_sz)
            lines = _wrap_text(draw, main_txt, f_title, int(w * 0.88), max_lines=2)

        line_h = int(font_sz * 1.02)
        total_th = len(lines) * line_h
        block_top, _ = _compute_safe_block_geometry(h, face, total_th + int(h * 0.06))

        # Subtle horizontal flare behind top of text
        flare = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        fdraw = ImageDraw.Draw(flare)
        fy_bar = block_top + int(line_h * 0.15)
        fdraw.ellipse([int(w * 0.24), fy_bar - 18, int(w * 0.76), fy_bar + 18], fill=(210, 230, 255, 115))
        flare = flare.filter(ImageFilter.GaussianBlur(radius=16))
        img = Image.alpha_composite(img, flare)
        draw = ImageDraw.Draw(img)

        for i, ln in enumerate(lines):
            ly = block_top + int((i + 0.5) * line_h)
            draw.text((w // 2 + 4, ly + 8), ln, font=f_title, fill=(0, 0, 0, 175), anchor="mm")
            draw.text(
                (w // 2, ly), ln, font=f_title, fill=(248, 250, 252, 255), anchor="mm",
                stroke_width=max(2, int(w * 0.003)), stroke_fill=(8, 10, 14, 190),
            )

        pill_txt = (b_clean or s_clean or "VEJA AGORA").strip()
        f_pill = _load_pil_font(["Poppins-Bold.ttf", "Montserrat-ExtraBold.ttf"], int(w * 0.044 * fit_sc))
        pw = min(int(w * 0.82), int(draw.textlength(pill_txt, font=f_pill) + w * 0.11))
        ph = int(w * 0.088 * fit_sc)
        px0 = (w - pw) // 2
        py0 = block_top + total_th - int(ph * 0.22)
        pill_rgb = acc_rgb if accent_hex and accent_hex.upper() != "#FACC15" else (29, 78, 216)
        draw.rounded_rectangle([px0, py0, px0 + pw, py0 + ph], radius=int(ph * 0.34), fill=(*pill_rgb, 245), outline=(255, 255, 255, 170), width=2)
        p_fg = (10, 12, 14, 255) if _is_light_rgb(pill_rgb) else (255, 255, 255, 255)
        draw.text((w // 2, py0 + ph // 2), pill_txt, font=f_pill, fill=p_fg, anchor="mm")

    elif style == "sticker_stack":
        # MODELO 2 (ref: top accent tag + white-sticker cutout bold headline w/ colored keyword + bottom white strip)
        words_t = t_clean.lower().split()
        f_main = _load_pil_font(["Montserrat-ExtraBold.ttf", "Poppins-ExtraBold.ttf"], int(w * 0.095 * fit_sc))
        lines = _wrap_text(draw, " ".join(words_t), f_main, int(w * 0.80), max_lines=2)
        line_h = int(w * 0.096 * fit_sc)
        kicker_h = int(w * 0.064 * fit_sc) if b_clean else 0
        bot_txt = s_clean
        bot_h = int(w * 0.068 * fit_sc) if bot_txt else 0
        total_h = kicker_h + len(lines) * line_h + bot_h + int(w * 0.03)
        block_top, _ = _compute_safe_block_geometry(h, face, total_h)

        cy = block_top
        tag_rgb = acc_rgb if accent_hex else (6, 182, 212)
        if b_clean:
            f_tag = _load_pil_font(["Montserrat-ExtraBold.ttf", "Poppins-Bold.ttf"], int(w * 0.042 * fit_sc))
            kw = min(int(w * 0.84), int(draw.textlength(b_clean, font=f_tag) + w * 0.07))
            kx0 = (w - kw) // 2
            draw.rectangle([kx0, cy, kx0 + kw, cy + kicker_h], fill=(*tag_rgb, 245))
            k_fg = (12, 16, 18, 255) if _is_light_rgb(tag_rgb) else (255, 255, 255, 255)
            draw.text((w // 2, cy + kicker_h // 2), b_clean, font=f_tag, fill=k_fg, anchor="mm")
            cy += kicker_h + int(w * 0.012)

        # Render puffy white sticker cutout outline + colored keyword in final word
        sticker_w = max(8, int(w * 0.022 * fit_sc))
        last_line_idx = len(lines) - 1
        for i, ln in enumerate(lines):
            ly = cy + line_h // 2
            draw.text(
                (w // 2, ly), ln, font=f_main, fill=(255, 255, 255, 255), anchor="mm",
                stroke_width=sticker_w + 4, stroke_fill=(255, 255, 255, 255),
            )
            # Overlay colored final word on last line cleanly inside the sticker stroke
            toks = ln.split()
            if i == last_line_idx and len(toks) >= 2:
                prefix = " ".join(toks[:-1]) + " "
                last_w = toks[-1]
                tot_lw = draw.textlength(ln, font=f_main)
                lx0 = (w - tot_lw) / 2.0
                pw_pre = draw.textlength(prefix, font=f_main)
                draw.text((lx0, ly), prefix, font=f_main, fill=(14, 18, 22, 255), anchor="lm")
                draw.text((lx0 + pw_pre, ly), last_w, font=f_main, fill=(*tag_rgb, 255), anchor="lm")
            else:
                c_line = tag_rgb if i == last_line_idx else (14, 18, 22)
                draw.text((w // 2, ly), ln, font=f_main, fill=(*c_line, 255), anchor="mm")
            cy += line_h

        if bot_txt:
            cy += int(w * 0.010)
            f_bot = _load_pil_font(["Montserrat-ExtraBold.ttf", "Poppins-Bold.ttf"], int(w * 0.044 * fit_sc))
            bw = min(int(w * 0.84), int(draw.textlength(bot_txt, font=f_bot) + w * 0.07))
            bx0 = (w - bw) // 2
            draw.rectangle([bx0, cy, bx0 + bw, cy + bot_h], fill=(252, 252, 253, 250))
            draw.text((w // 2, cy + bot_h // 2), bot_txt, font=f_bot, fill=(14, 18, 22, 255), anchor="mm")

    else:
        # MODELO 3 (ref: eyebrow + thin accent rule + white line / huge yellow-accent line + CTA with underline)
        # Subtle thin diagonal framing lines tucked neatly into outer corners matching ref 3
        arc_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        adraw = ImageDraw.Draw(arc_layer)
        adraw.line([(int(w * 0.82), 0), (w, int(h * 0.09))], fill=(*acc_rgb, 145), width=2)
        adraw.line([(0, int(h * 0.89)), (int(w * 0.22), h)], fill=(*acc_rgb, 145), width=2)
        img = Image.alpha_composite(img, arc_layer)
        draw = ImageDraw.Draw(img)

        words_u = t_clean.upper().split()
        top_part = " ".join(words_u[:-1]) if len(words_u) >= 2 else ""
        big_word = words_u[-1] if words_u else "DESTAQUE"

        f_top_l = _load_pil_font(["Montserrat-ExtraBold.ttf", "Poppins-ExtraBold.ttf"], int(w * 0.074 * fit_sc))
        while top_part and draw.textlength(top_part, font=f_top_l) > w * 0.86 and f_top_l.size > int(w * 0.042):
            f_top_l = _load_pil_font(["Montserrat-ExtraBold.ttf", "Poppins-ExtraBold.ttf"], int(f_top_l.size * 0.88))
        f_big = _load_pil_font(["Montserrat-ExtraBold.ttf", "Anton-Regular.ttf"], int(w * 0.145 * fit_sc))
        while draw.textlength(big_word, font=f_big) > w * 0.86 and f_big.size > int(w * 0.08):
            f_big = _load_pil_font(["Montserrat-ExtraBold.ttf", "Anton-Regular.ttf"], int(f_big.size * 0.88))

        eye_txt = (b_clean or "DICAS DE HOJE").upper()
        sub_txt = (s_clean or "").upper()
        eye_h = int(w * 0.056 * fit_sc)
        top_h = int(w * 0.082 * fit_sc) if top_part else 0
        big_h = int(f_big.size * 0.98)
        sub_h = int(w * 0.070 * fit_sc) if sub_txt else 0
        total_h = eye_h + top_h + big_h + sub_h + int(w * 0.03)
        block_top, _ = _compute_safe_block_geometry(h, face, total_h)

        cy = block_top
        f_eye = _load_pil_font(["Poppins-Light.ttf", "Montserrat-Light.ttf", "Montserrat-Bold.ttf"], int(w * 0.034 * fit_sc))
        spaced_eye = " ".join(eye_txt) if len(eye_txt) <= 18 else eye_txt
        draw.text((w // 2, cy + eye_h // 2 - 4), spaced_eye, font=f_eye, fill=(244, 246, 248, 245), anchor="mm", stroke_width=1, stroke_fill=(0, 0, 0, 140))
        rule_w = int(w * 0.44)
        rx0, ry = (w - rule_w) // 2, cy + eye_h - int(w * 0.010)
        draw.rectangle([rx0, ry, rx0 + int(rule_w * 0.56), ry + 5], fill=(*acc_rgb, 245))
        draw.rectangle([rx0 + int(rule_w * 0.56), ry, rx0 + rule_w, ry + 5], fill=(int(acc_rgb[0] * 0.55), int(acc_rgb[1] * 0.55), int(acc_rgb[2] * 0.55), 210))
        cy += eye_h + int(w * 0.008)

        if top_part:
            draw.text(
                (w // 2, cy + top_h // 2), top_part, font=f_top_l, fill=(255, 255, 255, 255), anchor="mm",
                stroke_width=max(2, int(w * 0.003)), stroke_fill=(6, 8, 10, 210),
            )
            cy += top_h

        # Soft golden/accent glow behind oversized keyword
        glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow_layer)
        gdraw.text((w // 2, cy + big_h // 2), big_word, font=f_big, fill=(*acc_rgb, 110), anchor="mm")
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=14))
        img = Image.alpha_composite(img, glow_layer)
        draw = ImageDraw.Draw(img)
        draw.text(
            (w // 2, cy + big_h // 2), big_word, font=f_big, fill=(*acc_rgb, 255), anchor="mm",
            stroke_width=max(3, int(w * 0.004)), stroke_fill=(6, 8, 10, 220),
        )
        cy += big_h

        if sub_txt:
            cy += int(w * 0.016)
            f_sub = _load_pil_font(["Montserrat-ExtraBold.ttf", "Poppins-Bold.ttf"], int(w * 0.044 * fit_sc))
            draw.text((w // 2, cy + sub_h // 2), sub_txt, font=f_sub, fill=(248, 250, 252, 250), anchor="mm", stroke_width=2, stroke_fill=(6, 8, 10, 200))
            sw_txt = min(int(w * 0.72), int(draw.textlength(sub_txt, font=f_sub) * 0.65))
            ux0 = (w - sw_txt) // 2
            uy = cy + sub_h - int(w * 0.008)
            draw.rectangle([ux0, uy, ux0 + sw_txt, uy + 5], fill=(*acc_rgb, 240))

    img.convert("RGB").save(str(out_png), "PNG", optimize=True)
    return {"ok": True, "face": face, "style": style}
