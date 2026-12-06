"""
Studio Cover / Reels Thumbnail Engine (v40) for EU EDITO:
- Smart Best-Frame Picker using MediaPipe FaceLandmarker (52 ARKit blendshapes) + OpenCV sharpness
  -> Avoids blinks, grimaces, and mid-speech open-mouth frames; prefers confident smile or neutral pose
- Lightweight pure-ONNX portrait matting (silueta.onnx on low-RAM / isnet-general-use.onnx on >=1.5GB RAM)
  -> Separates subject cleanly for studio background dimming, blur, and rim-light glow behind shoulders
- 3 Reference Cover Templates rendered at 1080x1920 via resvg-py (Rust SVG rasterizer + real app fonts)
  -> Works identically for both extracted video frames AND user-uploaded photos
"""
import base64
import gc
import io
import os
import tempfile
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

ROOT_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT_DIR / "fonts"
MODELS_DIR = ROOT_DIR / "assets" / "models"
FACE_LANDMARKER_PATH = MODELS_DIR / "face_landmarker.task"
ONNX_CACHE_DIR = Path(tempfile.gettempdir()) / "eu_edito_onnx"
ONNX_CACHE_DIR.mkdir(parents=True, exist_ok=True)

COVER_TEMPLATES = [
    {
        "id": "model-1",
        "name": "Modelo 1 · Impacto Pílula",
        "desc": "Título gigante condensado + pílula colorida em destaque",
        "default_accent": "#2563EB",
        "line1_placeholder": "VOCÊ SABIA",
        "line2_placeholder": "desse segredo?",
        "line3_placeholder": "",
    },
    {
        "id": "model-2",
        "name": "Modelo 2 · Adesivo Viral",
        "desc": "Faixa superior + letras estilo adesivo branco + base limpa",
        "default_accent": "#06B6D4",
        "line1_placeholder": "importância de ter um",
        "line2_placeholder": "vídeo profissional",
        "line3_placeholder": "no seu perfil hoje:",
    },
    {
        "id": "model-3",
        "name": "Modelo 3 · Editorial Cinema",
        "desc": "Fundo escuro cinematográfico + barra dourada + palavra gigante",
        "default_accent": "#FACC15",
        "line1_placeholder": "DICAS DE EDIÇÃO",
        "line2_placeholder": "MELHORE SEUS",
        "line3_placeholder": "VÍDEOS",
    },
]

_FACE_LANDMARKER = None


def _get_face_landmarker():
    global _FACE_LANDMARKER
    if _FACE_LANDMARKER is not None:
        return _FACE_LANDMARKER
    if not FACE_LANDMARKER_PATH.exists():
        return None
    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_py
        from mediapipe.tasks.python import vision as mp_vis

        base_opts = mp_py.BaseOptions(model_asset_path=str(FACE_LANDMARKER_PATH))
        opts = mp_vis.FaceLandmarkerOptions(
            base_options=base_opts,
            output_face_blendshapes=True,
            num_faces=1,
            min_face_detection_confidence=0.45,
            min_face_presence_confidence=0.45,
        )
        _FACE_LANDMARKER = mp_vis.FaceLandmarker.create_from_options(opts)
        return _FACE_LANDMARKER
    except Exception as e:
        print("MediaPipe FaceLandmarker init fallback:", e)
        return None


def analyze_face_in_bgr(frame_bgr):
    """
    Detect face bounding box (normalized 0..1) and expression quality metrics.
    Returns dict: {"found": bool, "box": {x,y,w,h}, "score": float, "eyes_open": float, "smile": float, "grimace": float, "sharpness": float, "label": str}
    """
    h, w = frame_bgr.shape[:2]
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    det = _get_face_landmarker()

    if det is not None:
        try:
            import mediapipe as mp
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            res = det.detect(mp_img)
            if res.face_landmarks and len(res.face_landmarks) > 0:
                lms = res.face_landmarks[0]
                xs = [lm.x for lm in lms]
                ys = [lm.y for lm in lms]
                x0, x1 = max(0.0, min(xs)), min(1.0, max(xs))
                y0, y1 = max(0.0, min(ys)), min(1.0, max(ys))
                fw, fh = max(0.05, x1 - x0), max(0.05, y1 - y0)
                # Expand slightly to include forehead/hairline & chin accurately
                y0_exp = max(0.0, y0 - fh * 0.22)
                fh_exp = min(1.0 - y0_exp, fh * 1.26)
                box = {"x": round(x0, 4), "y": round(y0_exp, 4), "w": round(fw, 4), "h": round(fh_exp, 4)}

                # Laplacian sharpness inside face crop
                fx0, fy0 = max(0, int(x0 * w)), max(0, int(y0 * h))
                fx1, fy1 = min(w, int(x1 * w)), min(h, int(y1 * h))
                face_gray = gray[fy0:fy1, fx0:fx1] if (fx1 > fx0 + 8 and fy1 > fy0 + 8) else gray
                sharp_raw = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
                sharpness = min(1.0, sharp_raw / 220.0)

                bs = {}
                if res.face_blendshapes and len(res.face_blendshapes) > 0:
                    bs = {c.category_name: float(c.score) for c in res.face_blendshapes[0]}

                blink = (bs.get("eyeBlinkLeft", 0.0) + bs.get("eyeBlinkRight", 0.0)) * 0.5
                eyes_open = max(0.0, 1.0 - blink)
                smile = (bs.get("mouthSmileLeft", 0.0) + bs.get("mouthSmileRight", 0.0)) * 0.5
                jaw_open = bs.get("jawOpen", 0.0)
                grimace = (
                    jaw_open * 1.45
                    + bs.get("mouthPucker", 0.0) * 0.85
                    + bs.get("mouthFunnel", 0.0) * 0.85
                    + (bs.get("mouthFrownLeft", 0.0) + bs.get("mouthFrownRight", 0.0)) * 0.45
                    + (bs.get("browDownLeft", 0.0) + bs.get("browDownRight", 0.0)) * 0.35
                )

                # Framing score: prefer well-centered face in upper-middle third
                cx = x0 + fw * 0.5
                center_bonus = max(0.0, 1.0 - abs(cx - 0.50) * 2.2)

                # Heavily penalize blinking or wide open talking mouth
                blink_pen = 0.25 if eyes_open < 0.72 else 1.0
                mouth_pen = 0.45 if jaw_open > 0.26 else (0.78 if jaw_open > 0.16 else 1.0)
                expr_score = max(0.05, 0.55 + smile * 0.65 - grimace * 0.60)
                total = (expr_score * 0.48 + eyes_open * 0.24 + sharpness * 0.20 + center_bonus * 0.08) * blink_pen * mouth_pen

                if eyes_open >= 0.80 and smile >= 0.25 and jaw_open <= 0.18:
                    label = "Sorriso natural · Olhos abertos"
                elif eyes_open >= 0.80 and jaw_open <= 0.14:
                    label = "Expressão confiante · Alta nitidez"
                elif eyes_open >= 0.72:
                    label = "Bom enquadramento · Rosto limpo"
                else:
                    label = "Frame alternativo"

                return {
                    "found": True,
                    "box": box,
                    "score": round(float(total), 4),
                    "eyes_open": round(eyes_open, 3),
                    "smile": round(smile, 3),
                    "grimace": round(grimace, 3),
                    "sharpness": round(sharpness, 3),
                    "label": label,
                }
        except Exception as e:
            print("FaceLandmarker detect error:", e)

    # OpenCV Haar cascade fallback if MediaPipe unavailable
    try:
        casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = casc.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(int(w * 0.12), int(h * 0.10)))
        if len(faces) > 0:
            fx, fy, fw, fh = max(faces, key=lambda r: r[2] * r[3])
            sharp = min(1.0, float(cv2.Laplacian(gray[fy:fy + fh, fx:fx + fw], cv2.CV_64F).var()) / 220.0)
            return {
                "found": True,
                "box": {"x": round(fx / w, 4), "y": round(fy / h, 4), "w": round(fw / w, 4), "h": round(fh / h, 4)},
                "score": round(0.55 + sharp * 0.35, 4),
                "eyes_open": 0.9,
                "smile": 0.2,
                "grimace": 0.1,
                "sharpness": round(sharp, 3),
                "label": "Rosto detectado · Boa nitidez",
            }
    except Exception:
        pass

    sharp = min(1.0, float(cv2.Laplacian(gray, cv2.CV_64F).var()) / 240.0)
    return {
        "found": False,
        "box": {"x": 0.26, "y": 0.14, "w": 0.48, "h": 0.34},
        "score": round(0.30 + sharp * 0.25, 4),
        "eyes_open": 0.8,
        "smile": 0.0,
        "grimace": 0.0,
        "sharpness": round(sharp, 3),
        "label": "Enquadramento padrão",
    }


def suggest_best_cover_frames(video_path: str, count: int = 4):
    """
    Scan evenly sampled frames across the video and return top `count` distinct frames
    ranked by expression quality (no blinks/grimaces, smile/neutral preferred) + sharpness.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError("Não foi possível abrir o vídeo para sugerir frames.")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = total_frames / max(fps, 1.0)
        if duration <= 0.2:
            duration = 3.0

        n_samples = min(28, max(10, int(duration * 1.8)))
        t_start = min(0.35, duration * 0.06)
        t_end = max(t_start + 0.2, duration - min(0.35, duration * 0.06))
        sample_ts = np.linspace(t_start, t_end, n_samples)

        candidates = []
        for ts in sample_ts:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(ts) * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            # Downscale slightly for fast face analysis
            h, w = frame.shape[:2]
            if max(h, w) > 720:
                sc = 720.0 / max(h, w)
                small = cv2.resize(frame, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
            else:
                small = frame
            info = analyze_face_in_bgr(small)
            candidates.append({"t": round(float(ts), 2), "frame": small, **info})

        candidates.sort(key=lambda c: c["score"], reverse=True)
        picked = []
        min_gap = max(0.8, duration / max(count + 2, 4))
        for cand in candidates:
            if all(abs(cand["t"] - p["t"]) >= min_gap for p in picked):
                picked.append(cand)
            if len(picked) >= count:
                break
        if len(picked) < count:
            for cand in candidates:
                if cand not in picked:
                    picked.append(cand)
                if len(picked) >= count:
                    break

        results = []
        for p in picked:
            # Encode compact 216x384 preview thumbnail JPEG in base64
            th = _smart_crop_9_16(p["frame"], p["box"], out_w=216, out_h=384)
            ok_enc, buf = cv2.imencode(".jpg", th, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
            b64 = base64.b64encode(buf.tobytes()).decode("ascii") if ok_enc else ""
            results.append({
                "t": p["t"],
                "score": p["score"],
                "label": p["label"],
                "face_found": p["found"],
                "face_box": p["box"],
                "thumb_data_url": f"data:image/jpeg;base64,{b64}",
            })
        return results
    finally:
        cap.release()


def _ensure_onnx_model(low_ram: bool = True):
    """Download MIT/Apache ONNX portrait matting model lazily on demand."""
    if low_ram:
        fname = "silueta.onnx"
        url = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/silueta.onnx"
        inp_size = 320
    else:
        fname = "isnet-general-use.onnx"
        url = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx"
        inp_size = 1024
    dst = ONNX_CACHE_DIR / fname
    if dst.exists() and dst.stat().st_size > 10_000_000:
        return dst, inp_size
    tmp = dst.with_suffix(".tmp")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "eu-edito/1.0"})
        with urllib.request.urlopen(req, timeout=90) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(131072)
                if not chunk:
                    break
                f.write(chunk)
        tmp.replace(dst)
        return dst, inp_size
    except Exception as e:
        print("ONNX model download skipped (will use studio vignette fallback):", e)
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        return None, inp_size


def segment_person_mask(pil_rgb: Image.Image, low_ram: bool = True):
    """
    Pure onnxruntime portrait segmentation returning a refined uint8 alpha mask (0..255)
    matching `pil_rgb.size`. Returns None gracefully if ONNX is unavailable.
    """
    model_path, inp_sz = _ensure_onnx_model(low_ram=low_ram)
    if not model_path:
        return None
    sess = None
    try:
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = 2 if low_ram else 4
        so.inter_op_num_threads = 1
        sess = ort.InferenceSession(str(model_path), sess_options=so, providers=["CPUExecutionProvider"])
        inp_name = sess.get_inputs()[0].name

        w_orig, h_orig = pil_rgb.size
        resized = pil_rgb.resize((inp_sz, inp_sz), Image.Resampling.BILINEAR)
        arr = np.asarray(resized, dtype=np.float32) / 255.0
        # Standard ImageNet normalization used by silueta & isnet-general-use
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32) if inp_sz == 320 else np.array([0.5, 0.5, 0.5], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32) if inp_sz == 320 else np.array([1.0, 1.0, 1.0], dtype=np.float32)
        arr = (arr - mean) / std
        tensor = np.transpose(arr, (2, 0, 1))[None, :, :, :].astype(np.float32)

        out = sess.run(None, {inp_name: tensor})[0]
        pred = np.squeeze(out)
        if pred.ndim == 3:
            pred = pred[0]
        p_min, p_max = float(pred.min()), float(pred.max())
        if p_max - p_min < 1e-5:
            return None
        norm = (pred - p_min) / (p_max - p_min)
        mask_u8 = (np.clip(norm, 0.0, 1.0) * 255.0).astype(np.uint8)
        mask_full = cv2.resize(mask_u8, (w_orig, h_orig), interpolation=cv2.INTER_CUBIC)
        # Gentle studio edge smoothing to eliminate staircase artifacts around hair
        mask_full = cv2.GaussianBlur(mask_full, (5, 5), 1.2)
        # Reject empty or full-frame broken masks
        cov = float((mask_full > 128).mean())
        if cov < 0.06 or cov > 0.94:
            return None
        return mask_full
    except Exception as e:
        print("ONNX portrait cutout fallback:", e)
        return None
    finally:
        del sess
        gc.collect()


def _smart_crop_9_16(frame_bgr, face_box=None, out_w=1080, out_h=1920):
    """
    Crop any image/frame cleanly to 9:16 portrait while keeping detected face
    horizontally centered and well-framed in the upper-middle studio zone.
    """
    h, w = frame_bgr.shape[:2]
    target_ar = out_w / float(out_h)
    cur_ar = w / float(h)

    fcx = (face_box["x"] + face_box["w"] * 0.5) if face_box else 0.5
    fcy = (face_box["y"] + face_box["h"] * 0.5) if face_box else 0.34

    if cur_ar > target_ar + 0.01:
        # Wider than 9:16 -> crop width centered around face X
        crop_w = int(round(h * target_ar))
        cx = int(round(fcx * w))
        x0 = max(0, min(w - crop_w, cx - crop_w // 2))
        cropped = frame_bgr[:, x0:x0 + crop_w]
    elif cur_ar < target_ar - 0.01:
        # Taller than 9:16 -> crop height keeping face in upper third (~32%)
        crop_h = int(round(w / target_ar))
        cy = int(round(fcy * h))
        y0 = max(0, min(h - crop_h, cy - int(crop_h * 0.33)))
        cropped = frame_bgr[y0:y0 + crop_h, :]
    else:
        cropped = frame_bgr

    return cv2.resize(cropped, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)


def _hex_to_rgb(hx: str, default=(37, 99, 235)):
    s = (hx or "").strip().lstrip("#")
    if len(s) != 6:
        return default
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        return default


def _build_studio_portrait(frame_bgr, template_id: str, accent_hex: str, bg_darken: float, low_ram: bool):
    """
    Produce a studio-graded 1080x1920 RGB portrait + detected face_box in 1080x1920 coordinates:
    - Smart 9:16 crop keeping face centered
    - ONNX subject matting -> separates person from background
    - Subtle background blur + darkening + colored studio rim-light behind shoulders
    - Gentle subject crispness & contrast polish
    """
    init_face = analyze_face_in_bgr(frame_bgr)
    cropped_bgr = _smart_crop_9_16(frame_bgr, init_face["box"], out_w=1080, out_h=1920)
    # Re-detect exact face coordinates on the final 1080x1920 canvas
    final_face = analyze_face_in_bgr(cropped_bgr)
    fbox = final_face["box"]

    pil_src = Image.fromarray(cv2.cvtColor(cropped_bgr, cv2.COLOR_BGR2RGB))
    mask_u8 = segment_person_mask(pil_src, low_ram=low_ram)
    acc_rgb = _hex_to_rgb(accent_hex, (250, 204, 21))

    dark_val = max(0.0, min(0.85, float(bg_darken)))
    # Studio foreground polish (clean skin, subtle micro-contrast)
    fg_img = ImageEnhance.Contrast(pil_src).enhance(1.07)
    fg_img = ImageEnhance.Color(fg_img).enhance(1.05)
    fg_img = fg_img.filter(ImageFilter.UnsharpMask(radius=1.4, percent=75, threshold=3))

    if mask_u8 is not None:
        # Background treatment: depth blur + studio darkening
        blur_r = 7.0 if template_id == "model-2" else 11.0
        bg_img = pil_src.filter(ImageFilter.GaussianBlur(radius=blur_r))
        bg_dark_mult = max(0.20, 1.0 - dark_val * (0.85 if template_id != "model-2" else 0.55))
        bg_img = ImageEnhance.Brightness(bg_img).enhance(bg_dark_mult)
        bg_img = ImageEnhance.Contrast(bg_img).enhance(1.12)
        bg_arr = np.asarray(bg_img, dtype=np.float32)

        # Colored studio rim-light aura hugging the subject silhouette behind shoulders/head
        m_f = mask_u8.astype(np.float32) / 255.0
        dilated = cv2.dilate(m_f, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (39, 39)))
        aura = cv2.GaussianBlur(dilated, (0, 0), sigmaX=58, sigmaY=58)
        aura_strength = 0.42 if template_id == "model-1" else (0.28 if template_id == "model-3" else 0.22)
        acc_vec = np.array(acc_rgb, dtype=np.float32).reshape(1, 1, 3)
        bg_arr = np.clip(bg_arr + aura[:, :, None] * acc_vec * aura_strength, 0, 255)

        fg_arr = np.asarray(fg_img, dtype=np.float32)
        alpha = m_f[:, :, None]
        comp = fg_arr * alpha + bg_arr * (1.0 - alpha)
        base_img = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8), mode="RGB")
    else:
        # Clean studio vignette fallback if segmentation unavailable
        base_img = ImageEnhance.Brightness(fg_img).enhance(max(0.55, 1.0 - dark_val * 0.35))

    return base_img, fbox


def _wrap_lines(text: str, max_chars: int, max_lines: int = 2):
    words = (text or "").strip().split()
    if not words:
        return []
    lines = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if cur and len(cand) > max_chars and len(lines) < max_lines - 1:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines[:max_lines]


def _build_cover_svg(template_id: str, line1: str, line2: str, line3: str, handle_text: str, accent_hex: str, fbox: dict, bg_darken: float):
    """
    Generate a crisp 1080x1920 SVG overlay matching the 3 studio reference templates,
    anchored cleanly below the detected chin so the face is NEVER covered.
    """
    W, H = 1080, 1920
    acc = (accent_hex or "#FACC15").strip()
    if not acc.startswith("#") or len(acc) != 7:
        acc = "#FACC15"

    # Compute safe chest anchor Y right below chin (never over face, never buried in bottom Reels UI)
    chin_y = int((float(fbox.get("y", 0.16)) + float(fbox.get("h", 0.30))) * H)
    # Sweet spot: comfortably below chin (chest/torso) clamped to 55%..72% of height
    anchor_y = max(int(H * 0.56), min(int(H * 0.72), chin_y + 230))
    veil_op = max(0.55, min(0.95, 0.55 + float(bg_darken) * 0.50))

    t1 = (line1 or "").strip()
    t2 = (line2 or "").strip()
    t3 = (line3 or "").strip()
    hdl = (handle_text or "").strip()

    if template_id == "model-1":
        # Reference 1 ("оказались / на допросе?"):
        # Huge condensed Anton white headline + vibrant blue/accent rounded pill with crisp white stroke
        main_txt = (t1 or "VOCÊ SABIA").upper()
        sub_txt = t2 or "desse segredo?"
        # Auto-fit huge condensed headline width
        main_fs = min(215, max(108, int(920 / max(1, len(main_txt) * 0.44))))
        sub_fs = min(62, max(40, int(680 / max(1, len(sub_txt) * 0.54))))
        pill_w = min(840, max(440, int(len(sub_txt) * sub_fs * 0.62) + 120))
        pill_h = int(sub_fs * 1.85)
        pill_x = (W - pill_w) // 2
        pill_y = anchor_y + 28
        head_y = anchor_y + 10

        return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="v1" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#05070D" stop-opacity="0.32"/>
      <stop offset="28%" stop-color="#05070D" stop-opacity="0.0"/>
      <stop offset="52%" stop-color="#05070D" stop-opacity="0.18"/>
      <stop offset="76%" stop-color="#04050A" stop-opacity="{veil_op:.2f}"/>
      <stop offset="100%" stop-color="#030408" stop-opacity="0.96"/>
    </linearGradient>
    <radialGradient id="g1" cx="50%" cy="{int((anchor_y / H)*100)}%" r="48%">
      <stop offset="0%" stop-color="{acc}" stop-opacity="0.30"/>
      <stop offset="100%" stop-color="{acc}" stop-opacity="0.0"/>
    </radialGradient>
    <linearGradient id="pillGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{acc}"/>
      <stop offset="100%" stop-color="#0F172A" stop-opacity="0.32"/>
    </linearGradient>
    <filter id="ds1" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="14" stdDeviation="16" flood-color="#000000" flood-opacity="0.72"/>
    </filter>
    <filter id="glow1" x="-30%" y="-30%" width="160%" height="160%">
      <feDropShadow dx="0" dy="8" stdDeviation="20" flood-color="{acc}" flood-opacity="0.55"/>
    </filter>
  </defs>
  <rect width="{W}" height="{H}" fill="url(#v1)"/>
  <rect width="{W}" height="{H}" fill="url(#g1)"/>
  <text x="{W//2}" y="{head_y}" text-anchor="middle" font-family="Anton" font-size="{main_fs}" letter-spacing="-2" fill="#FFFFFF" filter="url(#ds1)">{xml_escape(main_txt)}</text>
  <g filter="url(#glow1)">
    <rect x="{pill_x}" y="{pill_y}" width="{pill_w}" height="{pill_h}" rx="28" fill="{acc}"/>
    <rect x="{pill_x}" y="{pill_y}" width="{pill_w}" height="{pill_h}" rx="28" fill="url(#pillGrad)" opacity="0.45"/>
    <rect x="{pill_x}" y="{pill_y}" width="{pill_w}" height="{pill_h}" rx="28" fill="none" stroke="#FFFFFF" stroke-width="3.5" stroke-opacity="0.92"/>
  </g>
  <text x="{W//2}" y="{pill_y + int(pill_h * 0.66)}" text-anchor="middle" font-family="Montserrat" font-weight="800" font-size="{sub_fs}" fill="#FFFFFF">{xml_escape(sub_txt)}</text>
  {f'<text x="{W//2}" y="160" text-anchor="middle" font-family="Montserrat" font-weight="300" font-size="30" letter-spacing="3" fill="#FFFFFF" opacity="0.80">{xml_escape(hdl)}</text>' if hdl else ''}
</svg>"""

    if template_id == "model-2":
        # Reference 2 ("importância de ter um / recuperador de carrinho / na sua loja virtual:"):
        # Colored top ribbon + chunky white-sticker outlined headline (with colored key word) + clean white bottom bar
        top_txt = t1 or "importância de ter um"
        hero_lines = _wrap_lines(t2 or "vídeo profissional", max_chars=14, max_lines=2)
        bot_txt = t3 or "no seu perfil hoje:"
        kicker_txt = hdl

        ribbon_fs = min(44, max(30, int(740 / max(1, len(top_txt) * 0.56))))
        ribbon_w = min(860, max(440, int(len(top_txt) * ribbon_fs * 0.58) + 84))
        ribbon_h = int(ribbon_fs * 1.65)
        ribbon_x = (W - ribbon_w) // 2
        ribbon_y = anchor_y - 115

        max_h_len = max((len(ln) for ln in hero_lines), default=10)
        hero_fs = min(116, max(72, int(860 / max(1, max_h_len * 0.62))))
        line_step = int(hero_fs * 1.04)

        hero_svg_parts = []
        y_cursor = ribbon_y + ribbon_h + int(hero_fs * 0.96)
        for li, ln in enumerate(hero_lines):
            # Highlight the last word of the last hero line in vibrant accent color (just like "de carrinho" in Ref 2!)
            words_ln = ln.split()
            if li == len(hero_lines) - 1 and len(words_ln) >= 2:
                head_w = " ".join(words_ln[:-1])
                acc_w = words_ln[-1]
                # Draw chunky white sticker silhouette behind, then crisp dark + accent fill on top
                hero_svg_parts.append(
                    f'<text x="{W//2}" y="{y_cursor}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="{hero_fs}" letter-spacing="-2" '
                    f'fill="#FFFFFF" stroke="#FFFFFF" stroke-width="38" stroke-linejoin="round" paint-order="stroke fill" filter="url(#stk2)">'
                    f'{xml_escape(head_w)} {xml_escape(acc_w)}</text>'
                )
                hero_svg_parts.append(
                    f'<text x="{W//2}" y="{y_cursor}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="{hero_fs}" letter-spacing="-2">'
                    f'<tspan fill="#111827">{xml_escape(head_w)} </tspan><tspan fill="{acc}">{xml_escape(acc_w)}</tspan></text>'
                )
            else:
                col_fill = acc if (li == len(hero_lines) - 1 and len(hero_lines) > 1) else "#111827"
                hero_svg_parts.append(
                    f'<text x="{W//2}" y="{y_cursor}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="{hero_fs}" letter-spacing="-2" '
                    f'fill="#FFFFFF" stroke="#FFFFFF" stroke-width="38" stroke-linejoin="round" paint-order="stroke fill" filter="url(#stk2)">'
                    f'{xml_escape(ln)}</text>'
                )
                hero_svg_parts.append(
                    f'<text x="{W//2}" y="{y_cursor}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="{hero_fs}" letter-spacing="-2" fill="{col_fill}">'
                    f'{xml_escape(ln)}</text>'
                )
            y_cursor += line_step

        bot_fs = min(44, max(30, int(740 / max(1, len(bot_txt) * 0.56))))
        bot_w = min(840, max(420, int(len(bot_txt) * bot_fs * 0.58) + 88))
        bot_h = int(bot_fs * 1.72)
        bot_x = (W - bot_w) // 2
        bot_y = y_cursor - int(hero_fs * 0.48)

        return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="v2" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B0F17" stop-opacity="0.34"/>
      <stop offset="22%" stop-color="#0B0F17" stop-opacity="0.0"/>
      <stop offset="68%" stop-color="#0B0F17" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#070A10" stop-opacity="{min(0.86, veil_op):.2f}"/>
    </linearGradient>
    <filter id="stk2" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.45"/>
    </filter>
    <filter id="card2" x="-15%" y="-15%" width="130%" height="130%">
      <feDropShadow dx="0" dy="8" stdDeviation="10" flood-color="#000000" flood-opacity="0.35"/>
    </filter>
  </defs>
  <rect width="{W}" height="{H}" fill="url(#v2)"/>
  {f'<text x="{W//2}" y="158" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="30" fill="#FFFFFF" opacity="0.92" filter="url(#card2)">{xml_escape(kicker_txt)}</text>' if kicker_txt else ''}
  <g filter="url(#card2)">
    <rect x="{ribbon_x}" y="{ribbon_y}" width="{ribbon_w}" height="{ribbon_h}" rx="8" fill="{acc}"/>
    <text x="{W//2}" y="{ribbon_y + int(ribbon_h * 0.68)}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="{ribbon_fs}" fill="#0F172A">{xml_escape(top_txt)}</text>
  </g>
  {''.join(hero_svg_parts)}
  {f'''<g filter="url(#card2)">
    <rect x="{bot_x}" y="{bot_y}" width="{bot_w}" height="{bot_h}" rx="8" fill="#FFFFFF"/>
    <text x="{W//2}" y="{bot_y + int(bot_h * 0.68)}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="{bot_fs}" fill="#111827">{xml_escape(bot_txt)}</text>
  </g>''' if bot_txt else ''}
</svg>"""

    # Default: Reference 3 ("DICAS DE EDIÇÃO / MELHORE SEUS / VÍDEOS / COM O EU EDITO")
    eyebrow = (t1 or "DICAS DE EDIÇÃO").upper()
    mid_line = (t2 or "MELHORE SEUS").upper()
    hero_word = (t3 or "VÍDEOS").upper()
    footer_txt = (hdl or "COM O EU EDITO").upper()

    eye_fs = min(44, max(28, int(740 / max(1, len(eyebrow) * 0.72))))
    mid_fs = min(104, max(62, int(890 / max(1, len(mid_line) * 0.66))))
    hero_fs = min(215, max(96, int(920 / max(1, len(hero_word) * 0.66))))
    foot_fs = min(50, max(34, int(760 / max(1, len(footer_txt) * 0.64))))

    eye_y = anchor_y - 120
    bar_y = eye_y + 24
    bar_w = min(680, max(340, int(len(eyebrow) * eye_fs * 0.74)))
    bar_x = (W - bar_w) // 2
    mid_y = bar_y + int(mid_fs * 1.18)
    hero_y = mid_y + int(hero_fs * 0.96)
    foot_y = hero_y + int(foot_fs * 1.85)

    # Split footer into prefix + emphasized underlined suffix if >= 2 words
    f_words = footer_txt.split()
    if len(f_words) >= 3:
        foot_pre = " ".join(f_words[:-2])
        foot_hi = " ".join(f_words[-2:])
    elif len(f_words) == 2:
        foot_pre = f_words[0]
        foot_hi = f_words[1]
    else:
        foot_pre = ""
        foot_hi = footer_txt

    pre_est = (len(foot_pre) + 1) * (foot_fs * 0.65 + 2.5) if foot_pre else 0.0
    hi_est = len(foot_hi) * (foot_fs * 0.67 + 2.5)
    tot_est = pre_est + hi_est
    foot_left = (W - tot_est) * 0.5
    ul_x = int(round(foot_left + pre_est))
    foot_hi_w = max(120, int(round(hi_est)))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="v3" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#050608" stop-opacity="0.18"/>
      <stop offset="35%" stop-color="#050608" stop-opacity="0.0"/>
      <stop offset="52%" stop-color="#050608" stop-opacity="0.48"/>
      <stop offset="70%" stop-color="#050608" stop-opacity="{min(0.95, veil_op + 0.14):.2f}"/>
      <stop offset="100%" stop-color="#030406" stop-opacity="0.98"/>
    </linearGradient>
    <linearGradient id="bar3" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{acc}"/>
      <stop offset="56%" stop-color="{acc}"/>
      <stop offset="57%" stop-color="#FFFFFF" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.24"/>
    </linearGradient>
    <filter id="ds3" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="14" flood-color="#000000" flood-opacity="0.78"/>
    </filter>
    <filter id="glow3" x="-25%" y="-25%" width="150%" height="150%">
      <feDropShadow dx="0" dy="0" stdDeviation="20" flood-color="{acc}" flood-opacity="0.34"/>
    </filter>
  </defs>
  <rect width="{W}" height="{H}" fill="url(#v3)"/>
  <path d="M 920 -30 Q 1040 160 1120 340" fill="none" stroke="{acc}" stroke-width="4" opacity="0.72"/>
  <path d="M 720 1950 Q 940 1830 1120 1620" fill="none" stroke="{acc}" stroke-width="4" opacity="0.72"/>
  <text x="{W//2}" y="{eye_y}" text-anchor="middle" font-family="Montserrat" font-weight="300" font-size="{eye_fs}" letter-spacing="8" fill="#F8FAFC" opacity="0.96" filter="url(#ds3)">{xml_escape(eyebrow)}</text>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="9" rx="4.5" fill="url(#bar3)"/>
  <text x="{W//2}" y="{mid_y}" text-anchor="middle" font-family="Montserrat" font-weight="800" font-size="{mid_fs}" letter-spacing="-1" fill="#FFFFFF" filter="url(#ds3)">{xml_escape(mid_line)}</text>
  <text x="{W//2}" y="{hero_y}" text-anchor="middle" font-family="Montserrat" font-weight="800" font-size="{hero_fs}" letter-spacing="-3" fill="{acc}" filter="url(#glow3)">{xml_escape(hero_word)}</text>
  <text x="{W//2}" y="{foot_y}" text-anchor="middle" font-size="{foot_fs}" letter-spacing="2.5" fill="#FFFFFF" filter="url(#ds3)">
    {f'<tspan font-family="Montserrat" font-weight="300">{xml_escape(foot_pre)} </tspan>' if foot_pre else ''}<tspan font-family="Creato Display" font-weight="800" font-style="italic">{xml_escape(foot_hi)}</tspan>
  </text>
  <rect x="{ul_x}" y="{foot_y + 14}" width="{foot_hi_w}" height="6" rx="3" fill="{acc}"/>
</svg>"""


def generate_cover_image(
    out_path: str,
    template_id: str = "model-3",
    line1: str = "",
    line2: str = "",
    line3: str = "",
    handle_text: str = "",
    accent_hex: str = "",
    bg_darken: float = 0.42,
    video_path: str = None,
    frame_time: float = None,
    photo_path: str = None,
    low_ram: bool = True,
):
    """
    Generate a 1080x1920 studio-quality Reels cover JPEG from either a user photo
    or a chosen video frame timestamp, rendered cleanly with MediaPipe + ONNX cutout + resvg-py.
    """
    import resvg_py

    tpl_norm = (template_id or "model-3").strip().lower()
    if tpl_norm not in ("model-1", "model-2", "model-3"):
        tpl_norm = "model-3"
    tpl_def = next(t for t in COVER_TEMPLATES if t["id"] == tpl_norm)
    eff_accent = (accent_hex or "").strip() or tpl_def["default_accent"]

    frame_bgr = None
    if photo_path and Path(photo_path).exists():
        # Read user photo via Pillow first to honor EXIF phone orientation!
        from PIL import ImageOps
        pil_in = ImageOps.exif_transpose(Image.open(photo_path)).convert("RGB")
        frame_bgr = cv2.cvtColor(np.asarray(pil_in), cv2.COLOR_RGB2BGR)
    elif video_path and Path(video_path).exists():
        cap = cv2.VideoCapture(str(video_path))
        try:
            if frame_time is None:
                cands = suggest_best_cover_frames(video_path, count=1)
                frame_time = cands[0]["t"] if cands else 0.5
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(frame_time)) * 1000.0)
            ok, frame_bgr = cap.read()
            if not ok or frame_bgr is None:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame_bgr = cap.read()
        finally:
            cap.release()

    if frame_bgr is None:
        raise RuntimeError("Nenhuma imagem ou frame de vídeo disponível para gerar a capa.")

    portrait_rgb, fbox = _build_studio_portrait(frame_bgr, tpl_norm, eff_accent, bg_darken, low_ram=low_ram)
    svg_str = _build_cover_svg(tpl_norm, line1, line2, line3, handle_text, eff_accent, fbox, bg_darken)

    png_bytes = resvg_py.svg_to_bytes(
        svg_string=svg_str,
        width=1080,
        height=1920,
        font_dirs=[str(FONTS_DIR)],
    )
    overlay_rgba = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    final_rgba = Image.alpha_composite(portrait_rgb.convert("RGBA"), overlay_rgba)
    final_rgb = final_rgba.convert("RGB")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    final_rgb.save(str(out_path), format="JPEG", quality=94, subsampling=0, optimize=True)
    return {"path": str(out_path), "width": 1080, "height": 1920, "template": tpl_norm, "face_box": fbox}
