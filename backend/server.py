"""
Hogus Studio Web — Cloud & Local PWA API Server
Serves the mobile/desktop PWA and processes videos into ready-to-post MP4 + SRT.
"""
import json
import os
import socket
import threading
import uuid
from pathlib import Path
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.utils import secure_filename

from library_catalog import get_public_library
from processor import (
    _prepare_card_png,
    apply_manual_caption_cuts,
    build_captions,
    compute_keep_ranges,
    concat_videos,
    detect_hardware,
    generate_ass,
    generate_srt,
    pick_impact_moments,
    probe_video,
    render_video,
    resolve_export_size,
    sync_edited_captions,
    generate_thumbnail_png,
    suggest_best_thumbnail_frame,
    transcribe_video,
)
from storage import BROLLS_DIR, CARDS_DIR, STORAGE_ROOT, cleanup_stale_jobs

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"
JOBS_DIR = STORAGE_ROOT
JOBS_DIR.mkdir(parents=True, exist_ok=True)
_TTL_HOURS = float(os.environ.get("EU_EDITO_TTL_HOURS", "4.0"))
cleanup_stale_jobs(_TTL_HOURS)

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 600 * 1024 * 1024  # 600 MB

HW_PROFILE = detect_hardware()
HW_PROFILE["max_export_res"] = "4k"
JOBS = {}
JOBS_LOCK = threading.Lock()


def _periodic_cleanup_loop():
    import time as _time
    while True:
        _time.sleep(1200)
        pruned = cleanup_stale_jobs(_TTL_HOURS)
        if pruned:
            with JOBS_LOCK:
                for jid in pruned:
                    JOBS.pop(jid, None)


threading.Thread(target=_periodic_cleanup_loop, daemon=True).start()


def _set_job(job_id, **updates):
    with JOBS_LOCK:
        cur = JOBS.get(job_id, {"id": job_id})
        cur.update(updates)
        JOBS[job_id] = cur
        jfile = JOBS_DIR / job_id / "job.json"
        jfile.parent.mkdir(parents=True, exist_ok=True)
        jfile.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")


def _get_job(job_id):
    with JOBS_LOCK:
        if job_id in JOBS:
            return dict(JOBS[job_id])
    jfile = JOBS_DIR / job_id / "job.json"
    if jfile.exists():
        return json.loads(jfile.read_text(encoding="utf-8"))
    return None


@app.route("/")
def index():
    return send_from_directory(str(WEB_DIR), "index.html")


@app.route("/manifest.json")
def manifest():
    return send_from_directory(str(WEB_DIR), "manifest.json", mimetype="application/manifest+json")


@app.route("/sw.js")
def sw():
    return send_from_directory(str(WEB_DIR), "sw.js", mimetype="application/javascript")


@app.route("/assets/<path:filename>")
def assets(filename):
    return send_from_directory(str(WEB_DIR), filename)


@app.route("/fonts/<path:filename>")
def fonts_route(filename):
    return send_from_directory(str(BASE_DIR / "fonts"), filename)


@app.route("/health")
def health():
    return jsonify({"ok": True, "hardware": HW_PROFILE["accel_label"]})


@app.route("/api/hardware")
def api_hardware():
    return jsonify(HW_PROFILE)


@app.route("/api/library")
def api_library():
    return jsonify(get_public_library())


@app.route("/api/upload", methods=["POST"])
def api_upload():
    files = [f for f in request.files.getlist("video") if f and f.filename]
    if not files:
        return jsonify({"error": "Nenhum vídeo enviado."}), 400
    job_id = uuid.uuid4().hex[:12]
    jdir = JOBS_DIR / job_id
    jdir.mkdir(parents=True, exist_ok=True)
    if len(files) == 1:
        f = files[0]
        safe_name = secure_filename(f.filename) or "video.mp4"
        src_path = jdir / f"input_{safe_name}"
        f.save(str(src_path))
        info = probe_video(src_path)
        take_ranges = [{"index": 0, "filename": safe_name, "s": 0.0, "e": round(float(info.get("duration") or 0.0), 3), "duration": round(float(info.get("duration") or 0.0), 3)}]
    else:
        take_paths = []
        take_names = []
        for idx, f in enumerate(files):
            sname = secure_filename(f.filename) or f"take_{idx+1}.mp4"
            tp = jdir / f"take_{idx:02d}_{sname}"
            f.save(str(tp))
            take_paths.append(tp)
            take_names.append(sname)
        src_path = jdir / "input_merged.mp4"
        take_ranges = concat_videos(take_paths, take_names, src_path, HW_PROFILE)
        safe_name = f"{len(files)}_takes_combinados.mp4"

    _set_job(
        job_id,
        status="uploaded",
        progress=10,
        message="Vídeo recebido. Pronto para processar.",
        filename=safe_name,
        src_path=str(src_path),
        take_ranges=take_ranges,
        source_url=f"/api/jobs/{job_id}/source",
    )
    return jsonify({
        "job_id": job_id,
        "filename": safe_name,
        "take_count": len(files),
        "take_ranges": take_ranges,
        "source_url": f"/api/jobs/{job_id}/source",
    })


@app.route("/api/jobs/<job_id>/source")
def api_job_source(job_id):
    j = _get_job(job_id)
    if not j or not j.get("src_path"):
        return jsonify({"error": "Vídeo não encontrado."}), 404
    p = Path(j["src_path"])
    if not p.exists():
        return jsonify({"error": "Arquivo de origem não encontrado."}), 404
    return send_file(str(p), mimetype="video/mp4", conditional=True)


@app.route("/api/upload_broll", methods=["POST"])
def api_upload_broll():
    f = request.files.get("broll")
    if not f or not f.filename:
        return jsonify({"error": "Nenhum B-roll enviado."}), 400
    bdir = JOBS_DIR / "_brolls"
    bdir.mkdir(parents=True, exist_ok=True)
    safe_name = secure_filename(f.filename) or "broll.mp4"
    bid = f"{uuid.uuid4().hex[:10]}_{safe_name}"
    f.save(str(bdir / bid))
    return jsonify({"broll_id": bid, "filename": safe_name})


@app.route("/api/upload_card", methods=["POST"])
def api_upload_card():
    f = request.files.get("card")
    if not f or not f.filename:
        return jsonify({"error": "Nenhuma imagem enviada."}), 400
    cdir = JOBS_DIR / "_cards"
    cdir.mkdir(parents=True, exist_ok=True)
    safe_name = secure_filename(f.filename) or "card.png"
    uid = uuid.uuid4().hex[:10]
    raw_path = cdir / f"raw_{uid}_{safe_name}"
    out_name = f"{uid}_card.png"
    out_path = cdir / out_name
    f.save(str(raw_path))
    rem_bg = request.form.get("remove_bg", "1") != "0"
    _prepare_card_png(raw_path, out_path, remove_bg=rem_bg)
    try:
        raw_path.unlink(missing_ok=True)
    except Exception:
        pass
    return jsonify({"card_id": out_name, "filename": safe_name, "url": f"/api/cards/{out_name}"})


@app.route("/api/cards/<card_id>")
def api_get_card(card_id):
    p = JOBS_DIR / "_cards" / secure_filename(card_id)
    if not p.exists():
        return jsonify({"error": "Card não encontrado."}), 404
    return send_file(str(p), mimetype="image/png")


def _run_transcribe_pipeline(job_id, opts):
    try:
        j = _get_job(job_id)
        src_path = Path(j["src_path"])

        _set_job(job_id, status="probing", progress=18, message="Analisando formato do vídeo…")
        info = probe_video(src_path)

        groq_key = os.environ.get("GROQ_API_KEY", "").strip()
        accel_label = "Groq Whisper large-v3-turbo (nuvem ☁️)" if groq_key else HW_PROFILE["accel_label"]
        _set_job(job_id, status="transcribing", progress=45, message=f"Transcrevendo fala ({accel_label})…")
        words, dur = transcribe_video(src_path, HW_PROFILE, language=opts.get("language", "pt"))
        duration = dur or info.get("duration") or 0.0

        _set_job(job_id, status="cutting", progress=85, message="Preparando decupagem e legendas para revisão…")
        cuts_on = bool(opts.get("cuts", True))
        rhythm = opts.get("rhythm", "natural")
        keep_ranges = compute_keep_ranges(words, duration, cuts_enabled=cuts_on, rhythm=rhythm)
        captions = build_captions(words, keep_ranges, max_chars=int(opts.get("max_chars", 26)))

        _set_job(
            job_id,
            status="review",
            progress=100,
            message="Transcrição pronta! Confira e corrija as legendas antes de gerar o vídeo.",
            info=info,
            duration=duration,
            keep_ranges=keep_ranges,
            captions=captions,
            transcript=" ".join(w["w"] for w in words),
        )
    except Exception as exc:
        _set_job(job_id, status="error", progress=0, message=str(exc))


def _run_render_pipeline(job_id, opts):
    try:
        j = _get_job(job_id)
        src_path = Path(j["src_path"])
        jdir = JOBS_DIR / job_id
        info = j.get("info") or probe_video(src_path)
        duration = float(j.get("duration") or info.get("duration") or 0.0)
        keep_ranges = j.get("keep_ranges") or [{"s": 0.0, "e": round(duration, 3)}]

        raw_captions = opts.get("captions")
        if raw_captions is not None:
            keep_ranges, raw_captions = apply_manual_caption_cuts(keep_ranges, raw_captions)
            captions = sync_edited_captions(raw_captions)
        else:
            captions = j.get("captions") or []
        impacts = pick_impact_moments(captions)

        ass_path = jdir / "captions.ass"
        srt_path = jdir / "captions.srt"
        out_mp4 = jdir / "eu_edito_pronto.mp4"

        res_choice = opts.get("resolution", "1080p")
        out_w, out_h = resolve_export_size(info["width"], info["height"], res_choice)

        # Resolve subtitles, shared typography/animation overrides, vector graphic FX & media compositions
        generate_srt(captions, srt_path)
        generate_ass(
            captions,
            ass_path,
            width=out_w,
            height=out_h,
            style_id=opts.get("style", "classic"),
            accent_hex=opts.get("accent_color", ""),
            text_color=opts.get("text_color", "#FFFFFF"),
            pos_y_pct=float(opts.get("pos_y", 74)),
            alignment=str(opts.get("alignment", "center")),
            caption_lines=int(opts.get("caption_lines", 3)),
            caption_scale=float(opts.get("caption_scale", 100)),
            letter_spacing=float(opts.get("letter_spacing", 0)),
            word_spacing=float(opts.get("word_spacing", 1.0)),
            line_spacing=float(opts.get("line_spacing", 1.0)),
            outline_val=float(opts.get("outline_val", 0.8)),
            shadow_val=float(opts.get("shadow_val", 2.0)),
            anim_in=str(opts.get("anim_in", "")),
            anim_out=str(opts.get("anim_out", "fade-out")),
            anim_dur=float(opts.get("anim_dur", 0.28)),
            anim_intensity=float(opts.get("anim_intensity", 1.0)),
            main_font_id=opts.get("main_font", ""),
            small_font_id=opts.get("small_font", ""),
            caption_bold=bool(opts.get("caption_bold", False)),
            highlight_fx=str(opts.get("highlight_fx", "auto")),
            gfx_cfg=opts.get("gfx_cfg") if isinstance(opts.get("gfx_cfg"), dict) else None,
            fullscreen_mode=str(opts.get("fullscreen_mode", "auto")),
            cine_mode="off",
            cine_intensity=int(opts.get("cine_intensity", 45)),
            cine_trans_dur=float(opts.get("cine_trans_dur", 0.26)),
            cine_hold_pad=float(opts.get("cine_hold_pad", 0.12)),
            cine_scale=int(opts.get("cine_scale", 116)),
            cine_color=str(opts.get("cine_color", "")),
            cine_bold=bool(opts.get("cine_bold", True)),
            cine_glow=bool(opts.get("cine_glow", True)),
            highlight_finish=str(opts.get("highlight_finish", "balanced")),
            smart_harmony=bool(opts.get("smart_harmony", True)),
        )

        # Resolve Professional Visual Compositions (floating-media, editorial-card, stacked-cards, visual-storytelling, split-composition)
        resolved_compositions = []
        raw_comps = list(opts.get("compositions") or [])
        fallback_slots = [imp[0] for imp in impacts] if impacts else [c["s"] for c in captions[::3]]
        for comp_i, comp in enumerate(raw_comps[:6]):
            resolved_media = []
            for m in (comp.get("media") or [])[:4]:
                mid = secure_filename(str(m.get("id") or "").strip())
                if not mid:
                    continue
                cand_c = JOBS_DIR / "_cards" / mid
                cand_b = JOBS_DIR / "_brolls" / mid
                mp = cand_c if cand_c.exists() else (cand_b if cand_b.exists() else None)
                if mp:
                    resolved_media.append({"path": mp, "id": mid})
            exp_s = comp.get("start")
            exp_e = comp.get("end")
            if exp_s not in (None, "") and float(exp_s) >= 0.0:
                cs = float(exp_s)
                ce = float(exp_e) if (exp_e not in (None, "") and float(exp_e) > cs + 0.5) else (cs + 3.5)
            else:
                cs = float(fallback_slots[min(comp_i, len(fallback_slots) - 1)]) if fallback_slots else (comp_i * 3.5)
                ce = cs + 3.5
            resolved_compositions.append({
                **comp,
                "start": cs,
                "end": ce,
                "media": resolved_media,
            })

        # Resolve multiple B-rolls with explicit start/end, per-caption timing, or automatic placement
        raw_brolls = list(opts.get("brolls") or [])
        if not raw_brolls and opts.get("broll_id"):
            raw_brolls = [{"id": opts["broll_id"], "layout": opts.get("broll_layout", "auto")}]
        def _broll_payload(b_obj, b_path, st_val, dur_val):
            return {
                "path": b_path,
                "layout": b_obj.get("layout", "auto"),
                "start": st_val,
                "dur": dur_val,
                "x": b_obj.get("x"),
                "y": b_obj.get("y"),
                "scale": b_obj.get("scale"),
                "aspect": b_obj.get("aspect"),
                "rotation": b_obj.get("rotation"),
                "margin": b_obj.get("margin"),
                "radius": b_obj.get("radius"),
                "anim_in": b_obj.get("anim_in"),
                "anim_out": b_obj.get("anim_out"),
                "fit_mode": b_obj.get("fit_mode", "cover"),
                "crop_zoom": b_obj.get("crop_zoom", 1.0),
                "crop_x": b_obj.get("crop_x", 50),
                "crop_y": b_obj.get("crop_y", 50),
                "src_start": b_obj.get("src_start", 0),
                "src_end": b_obj.get("src_end", ""),
            }

        broll_items = []
        b_slot_idx = 0
        for b in raw_brolls[:5]:
            bid = secure_filename(str(b.get("id") or "").strip())
            bp = (JOBS_DIR / "_brolls" / bid) if bid else None
            if not bp or not bp.exists():
                continue
            exp_s = b.get("start")
            exp_e = b.get("end")
            if exp_s not in (None, "") and float(exp_s) >= 0.0:
                s_t = float(exp_s)
                e_t = float(exp_e) if (exp_e not in (None, "") and float(exp_e) > s_t + 0.5) else (s_t + 3.5)
                broll_items.append(_broll_payload(b, bp, s_t, e_t - s_t))
                continue
            marked = [c for c in captions if c.get("broll_id") == bid or (len(raw_brolls) == 1 and c.get("broll"))]
            if marked:
                for mc in marked:
                    broll_items.append(_broll_payload(b, bp, float(mc["s"]), max(2.2, min(4.8, float(mc["e"]) - float(mc["s"]) + 0.8))))
            elif fallback_slots:
                st_t = float(fallback_slots[min(b_slot_idx, len(fallback_slots) - 1)])
                b_slot_idx += 1
                broll_items.append(_broll_payload(b, bp, st_t, 3.5))

        # Resolve multiple floating Cards (supporting 1 or many at the same moment or spread automatically)
        raw_cards = list(opts.get("cards") or [])
        if not raw_cards and opts.get("card_id"):
            raw_cards = [{"id": opts["card_id"], "anim": opts.get("card_anim", "auto")}]

        def _card_payload(c_obj, c_path, st_val, dur_val):
            return {
                "path": c_path,
                "anim": c_obj.get("anim", "auto"),
                "start": st_val,
                "dur": dur_val,
                "x": c_obj.get("x"),
                "y": c_obj.get("y"),
                "scale": c_obj.get("scale"),
                "rotation": c_obj.get("rotation"),
                "margin": c_obj.get("margin"),
                "radius": c_obj.get("radius"),
            }

        card_items = []
        c_slot_idx = 1 if len(fallback_slots) > 1 else 0
        for crd in raw_cards[:6]:
            cid = secure_filename(str(crd.get("id") or "").strip())
            cp = (JOBS_DIR / "_cards" / cid) if cid else None
            if not cp or not cp.exists():
                continue
            exp_cs = crd.get("start")
            exp_ce = crd.get("end")
            if exp_cs not in (None, "") and float(exp_cs) >= 0.0:
                cs_t = float(exp_cs)
                ce_t = float(exp_ce) if (exp_ce not in (None, "") and float(exp_ce) > cs_t + 0.5) else (cs_t + 3.2)
                card_items.append(_card_payload(crd, cp, cs_t, ce_t - cs_t))
                continue
            marked_c = [
                c for c in captions
                if cid in (c.get("card_ids") or []) or (len(raw_cards) == 1 and c.get("card"))
            ]
            if marked_c:
                for mc in marked_c:
                    card_items.append(_card_payload(crd, cp, float(mc["s"]), max(2.0, min(4.5, float(mc["e"]) - float(mc["s"]) + 0.8))))
            elif fallback_slots:
                st_t = float(fallback_slots[min(c_slot_idx, len(fallback_slots) - 1)])
                c_slot_idx += 1
                card_items.append(_card_payload(crd, cp, st_t, 3.2))

        # B-rolls & Cards already resolved above; skip duplicate motion resolution block
        _set_job(job_id, status="rendering", progress=78, message=f"Renderizando vídeo em alta qualidade ({out_w}x{out_h})…")
        render_video(
            src_path,
            out_mp4,
            keep_ranges,
            ass_path,
            impacts,
            HW_PROFILE,
            zoom_enabled=False,
            width=out_w,
            height=out_h,
            studio_audio=bool(opts.get("studio_audio", False)),
            broll_items=broll_items,
            color_grade=bool(opts.get("color_grade", False)),
            color_filter=str(opts.get("color_filter", "none")),
            card_items=card_items,
            compositions=resolved_compositions,
        )

        edited_dur = round(sum(s["e"] - s["s"] for s in keep_ranges), 1)
        removed_s = round(max(0.0, duration - edited_dur), 1)
        _set_job(
            job_id,
            status="done",
            progress=100,
            message="Vídeo pronto em alta qualidade!",
            video_url=f"/api/download/{job_id}/video",
            srt_url=f"/api/download/{job_id}/srt",
            stats={
                "captions": len(captions),
                "duration": edited_dur,
                "removed_seconds": removed_s,
                "impacts": len(impacts),
                "resolution": f"{out_w}x{out_h}",
            },
            transcript=" ".join(c["text"] for c in captions),
        )
    except Exception as exc:
        _set_job(job_id, status="error", progress=0, message=str(exc))


@app.route("/api/transcribe", methods=["POST"])
def api_transcribe():
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    j = _get_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    _set_job(job_id, status="queued", progress=15, message="Iniciando transcrição…")
    threading.Thread(target=_run_transcribe_pipeline, args=(job_id, data), daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/render", methods=["POST"])
@app.route("/api/process", methods=["POST"])
def api_render():
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    j = _get_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    _set_job(job_id, status="rendering", progress=60, message="Preparando renderização do vídeo…")
    threading.Thread(target=_run_render_pipeline, args=(job_id, data), daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/jobs/<job_id>")
def api_job_status(job_id):
    j = _get_job(job_id)
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    return jsonify(j)


@app.route("/api/download/<job_id>/video")
def api_download_video(job_id):
    p = JOBS_DIR / job_id / "eu_edito_pronto.mp4"
    if not p.exists():
        return jsonify({"error": "Vídeo ainda não está pronto."}), 404
    as_att = request.args.get("dl") == "1"
    # Force octet-stream on ?dl=1 so mobile Android downloads directly to Downloads/Gallery instead of opening WhatsApp/video intents
    mime = "application/octet-stream" if as_att else "video/mp4"
    resp = send_file(str(p), mimetype=mime, as_attachment=as_att, download_name=f"eu-edito-{job_id}.mp4")
    if as_att:
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


@app.route("/api/thumbnail/suggest", methods=["POST"])
def api_thumbnail_suggest():
    data = request.get_json(silent=True) or {}
    job_id = secure_filename(str(data.get("job_id") or ""))
    j = _get_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    src_mp4 = Path(j["src_path"]) if j.get("src_path") else None
    if not src_mp4 or not src_mp4.exists():
        return jsonify({"error": "Vídeo de origem não encontrado."}), 404
    try:
        res = suggest_best_thumbnail_frame(src_mp4)
        return jsonify({"ok": True, **res})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/thumbnail/photo", methods=["POST"])
def api_thumbnail_photo():
    job_id = secure_filename(str(request.form.get("job_id") or ""))
    j = _get_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    f = request.files.get("file") or request.files.get("photo")
    if not f or not f.filename:
        return jsonify({"error": "Nenhuma imagem enviada."}), 400
    jdir = JOBS_DIR / job_id
    jdir.mkdir(parents=True, exist_ok=True)
    ext = Path(secure_filename(f.filename)).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    photo_path = jdir / f"thumb_photo{ext}"
    f.save(str(photo_path))
    try:
        from PIL import Image, ImageOps
        with Image.open(photo_path) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            norm_path = jdir / "thumb_photo.jpg"
            im.save(str(norm_path), "JPEG", quality=94)
        if photo_path != norm_path:
            photo_path.unlink(missing_ok=True)
        j["thumb_photo_path"] = str(norm_path)
        if job_id in JOBS:
            JOBS[job_id]["thumb_photo_path"] = str(norm_path)
        return jsonify({"ok": True, "has_photo": True})
    except Exception:
        photo_path.unlink(missing_ok=True)
        return jsonify({"error": "Arquivo de imagem inválido."}), 400


@app.route("/api/thumbnail", methods=["POST"])
def api_thumbnail():
    import time as _time
    data = request.get_json(silent=True) or {}
    job_id = secure_filename(str(data.get("job_id") or ""))
    j = _get_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    jdir = JOBS_DIR / job_id
    rendered_mp4 = jdir / "eu_edito_pronto.mp4"
    src_mp4 = Path(j["src_path"]) if j.get("src_path") else None
    custom_photo = Path(j["thumb_photo_path"]) if j.get("thumb_photo_path") else (jdir / "thumb_photo.jpg")
    use_photo = bool(data.get("use_photo")) and custom_photo.exists()
    frame_src = custom_photo if use_photo else (rendered_mp4 if (rendered_mp4.exists() and data.get("use_rendered")) else src_mp4)
    if not frame_src or not frame_src.exists():
        return jsonify({"error": "Mídia de origem não encontrada."}), 404
    out_png = jdir / "thumb.png"
    try:
        meta = generate_thumbnail_png(
            frame_src,
            out_png,
            time_s=float(data.get("time_s", 1.0)),
            title=str(data.get("title") or ""),
            badge=str(data.get("badge") or ""),
            sub=str(data.get("sub") or ""),
            thumb_style=str(data.get("thumb_style") or "editorial_pill"),
            accent_hex=str(data.get("accent_color") or "#FACC15"),
            color_filter=str(data.get("color_filter") or "none"),
            color_grade=bool(data.get("color_grade", False)),
            is_photo=use_photo,
        )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({
        "ok": True,
        "thumb_url": f"/api/download/{job_id}/thumb?v={int(_time.time() * 1000)}",
        "face": (meta or {}).get("face"),
        "style": (meta or {}).get("style"),
    })


@app.route("/api/download/<job_id>/thumb")
def api_download_thumb(job_id):
    p = JOBS_DIR / secure_filename(job_id) / "thumb.png"
    if not p.exists():
        return jsonify({"error": "Capa ainda não foi gerada."}), 404
    as_att = request.args.get("dl") == "1"
    return send_file(str(p), mimetype="image/png", as_attachment=as_att, download_name=f"eu-edito-capa-{job_id}.png")


@app.route("/api/download/<job_id>/srt")
def api_download_srt(job_id):
    p = JOBS_DIR / job_id / "captions.srt"
    if not p.exists():
        return jsonify({"error": "SRT não encontrado."}), 404
    return send_file(str(p), mimetype="application/x-subrip", as_attachment=True, download_name=f"eu-edito-{job_id}.srt")


if __name__ == "__main__":
    from waitress import create_server

    port = int(os.environ.get("PORT", "8090"))
    print(f"Eu Edito Studio Server listening on 0.0.0.0:{port} ({HW_PROFILE['accel_label']})")
    srv = create_server(app, host="0.0.0.0", port=port, threads=8)
    srv.run()
