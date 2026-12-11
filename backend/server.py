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
    collect_backdrop_timeline,
    compute_keep_ranges,
    concat_videos,
    detect_hardware,
    find_ffmpeg,
    generate_ass,
    generate_srt,
    pick_impact_moments,
    prepare_hyperframes_clips,
    probe_video,
    release_whisper_memory,
    render_video,
    resolve_export_size,
    sync_edited_captions,
    transcribe_video,
)
from face_tracker import (
    compute_dynamic_caption_layout,
    extract_face_timeline,
    pick_blur_focus_indices,
    pick_contrast_cut_indices,
)
from storage import BROLLS_DIR, CARDS_DIR, STORAGE_ROOT, cleanup_stale_jobs, cleanup_temp_dir
from security import (
    ALLOWED_VIDEO_EXTS,
    apply_security_headers,
    check_owner,
    current_owner_id,
    enforce_rate_limit,
    ensure_session,
    is_safe_subpath,
    is_valid_id,
    new_secure_id,
    safe_public_error,
    sanitize_and_save_photo,
    sanitize_job_for_client,
    validate_video_magic,
)

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = BASE_DIR / "web"
JOBS_DIR = STORAGE_ROOT
JOBS_DIR.mkdir(parents=True, exist_ok=True)
_TTL_HOURS = float(os.environ.get("EU_EDITO_TTL_HOURS", "4.0"))
cleanup_stale_jobs(_TTL_HOURS)


def _recover_interrupted_jobs_on_boot():
    """If the container restarted while a job was rendering/transcribing, mark it cleanly so clients never stay stuck at 78%."""
    try:
        for item in list(JOBS_DIR.iterdir()):
            if item.name.startswith("_") or not item.is_dir():
                continue
            jfile = item / "job.json"
            if not jfile.exists():
                continue
            try:
                jd = json.loads(jfile.read_text(encoding="utf-8"))
                st = str(jd.get("status") or "")
                if st in ("rendering", "queued", "cutting", "transcribing"):
                    out_p = item / "eu_edito_pronto.mp4"
                    if st == "rendering" and out_p.exists() and out_p.stat().st_size > 65536:
                        jd["status"] = "done"
                        jd["progress"] = 100
                        jd["message"] = "Vídeo pronto em alta qualidade!"
                    else:
                        jd["status"] = "error"
                        jd["progress"] = 0
                        jd["message"] = "O servidor reiniciou durante o processamento. Clique em Gerar novamente."
                    jfile.write_text(json.dumps(jd, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
    except Exception:
        pass


_recover_interrupted_jobs_on_boot()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 850 * 1024 * 1024  # 850 MB (vídeos maiores e múltiplos takes)


@app.before_request
def _security_before_request():
    ensure_session()
    if request.path.startswith("/api/"):
        limited = enforce_rate_limit("default")
        if limited is not None:
            return limited


@app.after_request
def _security_after_request(resp):
    return apply_security_headers(resp)


@app.errorhandler(413)
def _err_too_large(_e):
    return jsonify({"error": "Arquivo acima do limite permitido (máximo 850 MB)."}), 413


@app.errorhandler(500)
def _err_internal(_e):
    return jsonify({"error": "Erro interno no servidor. Tente novamente em instantes."}), 500

HW_PROFILE = detect_hardware()
HW_PROFILE["max_export_res"] = "4k"
JOBS = {}
JOBS_LOCK = threading.Lock()


def _run_hf_selftest_bg():
    try:
        from hyperframes_studio import run_hyperframes_selftest
        run_hyperframes_selftest()
    except Exception:
        pass


threading.Thread(target=_run_hf_selftest_bg, daemon=True, name="hf-selftest").start()

# Render queue: the economic server (0.5 GB RAM) renders ONE video at a
# time; extra renders wait their turn instead of fighting over memory.
_RENDER_SEM = threading.Semaphore(1)
_RENDER_WAITING = []
_RENDER_WAIT_LOCK = threading.Lock()


def _render_queue_enter(job_id):
    if _RENDER_SEM.acquire(blocking=False):
        return
    with _RENDER_WAIT_LOCK:
        _RENDER_WAITING.append(job_id)
        pos = len(_RENDER_WAITING)
    _set_job(job_id, message=f"Na fila de renderização (posição {pos}) — um render por vez pra não travar o servidor…")
    _RENDER_SEM.acquire()
    with _RENDER_WAIT_LOCK:
        if job_id in _RENDER_WAITING:
            _RENDER_WAITING.remove(job_id)


def _render_queue_exit():
    _RENDER_SEM.release()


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
        if "created_at" not in cur:
            import time as _time

            cur["created_at"] = _time.time()
            cur["expires_at"] = cur["created_at"] + _TTL_HOURS * 3600
        cur.update(updates)
        JOBS[job_id] = cur
        jfile = JOBS_DIR / job_id / "job.json"
        jfile.parent.mkdir(parents=True, exist_ok=True)
        jfile.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")


def _get_job(job_id):
    if not is_valid_id(job_id):
        return None
    with JOBS_LOCK:
        if job_id in JOBS:
            return dict(JOBS[job_id])
    jdir = JOBS_DIR / job_id
    if not is_safe_subpath(JOBS_DIR, jdir):
        return None
    jfile = jdir / "job.json"
    if jfile.exists():
        try:
            return json.loads(jfile.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _get_owned_job(job_id):
    """Fetch a job ONLY if it exists AND belongs to the requesting signed session."""
    j = _get_job(job_id)
    if not j:
        return None
    if not check_owner(j.get("owner_id")):
        return None
    return j


def _cover_meta_path(item_id: str) -> Path:
    return JOBS_DIR / "_covers" / f"{item_id}.meta.json"


def _save_cover_owner(item_id: str, owner: str):
    p = _cover_meta_path(item_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"owner_id": owner}), encoding="utf-8")


def _check_cover_owner(item_id: str) -> bool:
    if not is_valid_id(item_id):
        return False
    p = _cover_meta_path(item_id)
    if not is_safe_subpath(JOBS_DIR / "_covers", p) or not p.exists():
        return False
    try:
        meta = json.loads(p.read_text(encoding="utf-8"))
        return check_owner(meta.get("owner_id"))
    except Exception:
        return False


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
    return jsonify({"ok": True})


@app.route("/api/hardware")
def api_hardware():
    from hyperframes_studio import get_selftest_status, is_hyperframes_available
    st = get_selftest_status()
    hf_ready = bool(st["ok"]) if st is not None else is_hyperframes_available()
    # Expose only safe UI flags — never leak host CPU/RAM architecture specs
    return jsonify({
        "max_export_res": HW_PROFILE.get("max_export_res", "4k"),
        "ttl_hours": _TTL_HOURS,
        "ffmpeg_major": HW_PROFILE.get("ffmpeg_major", 9),
        "hyperframes_ready": hf_ready,
        "hyperframes_selftest": (
            {"ok": bool(st["ok"]), "category": str(st.get("category") or "")}
            if st is not None else None
        ),
        "ai_providers": {
            "groq": bool((os.environ.get("GROQ_API_KEY") or "").strip()),
            "gemini": bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()),
        },
    })


@app.route("/api/library")
def api_library():
    from cover_studio import COVER_TEMPLATES
    lib = dict(get_public_library())
    lib["cover_templates"] = COVER_TEMPLATES
    return jsonify(lib)


@app.route("/api/upload", methods=["POST"])
def api_upload():
    limited = enforce_rate_limit("upload")
    if limited is not None:
        return limited
    files = [f for f in request.files.getlist("video") if f and f.filename]
    if not files:
        return jsonify({"error": "Nenhum vídeo enviado."}), 400
    if len(files) > 20:
        return jsonify({"error": "Máximo de 20 takes por projeto."}), 400
    job_id = new_secure_id()
    jdir = JOBS_DIR / job_id
    jdir.mkdir(parents=True, exist_ok=True)
    def _safe_video_name(raw_name, fallback_stem):
        orig_ext = Path(str(raw_name or "")).suffix.lower()
        cleaned = secure_filename(str(raw_name or ""))
        if not cleaned or cleaned in (".", ".."):
            cleaned = f"{fallback_stem}{orig_ext or '.mp4'}"
        elif not Path(cleaned).suffix:
            cleaned = f"{cleaned}{orig_ext or '.mp4'}"
        return cleaned

    try:
        if len(files) == 1:
            f = files[0]
            safe_name = _safe_video_name(f.filename, "video")
            ext = Path(safe_name).suffix.lower() or ".mp4"
            if ext not in ALLOWED_VIDEO_EXTS:
                cleanup_temp_dir(jdir)
                return jsonify({"error": "Formato de vídeo não suportado. Envie MP4, MOV, WebM ou MKV."}), 400
            src_path = jdir / f"input_{safe_name}"
            f.save(str(src_path))
            if not validate_video_magic(src_path):
                cleanup_temp_dir(jdir)
                return jsonify({"error": "Arquivo inválido ou corrompido. Envie um vídeo real."}), 400
            info = probe_video(src_path)
            if not info.get("width") or not info.get("height"):
                cleanup_temp_dir(jdir)
                return jsonify({"error": "Não foi possível ler o vídeo enviado."}), 400
            take_ranges = [{"index": 0, "filename": safe_name, "s": 0.0, "e": round(float(info.get("duration") or 0.0), 3), "duration": round(float(info.get("duration") or 0.0), 3)}]
        else:
            take_paths = []
            take_names = []
            for idx, f in enumerate(files):
                sname = _safe_video_name(f.filename, f"take_{idx+1}")
                ext = Path(sname).suffix.lower() or ".mp4"
                if ext not in ALLOWED_VIDEO_EXTS:
                    cleanup_temp_dir(jdir)
                    return jsonify({"error": f"O vídeo {idx + 1} não está em um formato suportado (MP4, MOV, WebM ou MKV)."}), 400
                tp = jdir / f"take_{idx:02d}_{sname}"
                f.save(str(tp))
                if not validate_video_magic(tp):
                    cleanup_temp_dir(jdir)
                    return jsonify({"error": f"O vídeo {idx + 1} parece inválido ou corrompido."}), 400
                take_paths.append(tp)
                take_names.append(sname)
            src_path = jdir / "input_merged.mp4"
            take_ranges = concat_videos(take_paths, take_names, src_path, HW_PROFILE)
            safe_name = f"{len(files)}_takes_combinados.mp4"
    except Exception as exc:
        import traceback
        print(f"[UPLOAD ERROR] job={job_id} files={len(files)}: {type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        cleanup_temp_dir(jdir)
        return jsonify({"error": safe_public_error(exc, f"Falha ao processar o vídeo enviado ({type(exc).__name__}).")}), 400

    _set_job(
        job_id,
        owner_id=current_owner_id(),
        status="uploaded",
        progress=10,
        message="Vídeo recebido com segurança. Pronto para processar.",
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
    j = _get_owned_job(job_id)
    if not j or not j.get("src_path"):
        return jsonify({"error": "Vídeo não encontrado."}), 404
    p = Path(j["src_path"])
    if not is_safe_subpath(JOBS_DIR, p) or not p.exists():
        return jsonify({"error": "Arquivo de origem não encontrado."}), 404
    return send_file(str(p), mimetype="video/mp4", conditional=True)


LAYERS_DIR = JOBS_DIR / "_layers"
LAYERS_DIR.mkdir(parents=True, exist_ok=True)


def _find_owned_layer_path(mid: str, expected_owner: str | None = None) -> Path | None:
    import hmac as _hmac
    mid_clean = secure_filename(str(mid or "").strip())
    if not mid_clean:
        return None
    for base_d in (LAYERS_DIR, JOBS_DIR / "_cards", JOBS_DIR / "_brolls"):
        p = base_d / mid_clean
        if p.exists() and is_safe_subpath(base_d, p):
            meta_p = base_d / f"{mid_clean}.meta.json"
            if meta_p.exists():
                try:
                    md = json.loads(meta_p.read_text(encoding="utf-8"))
                    stored = str(md.get("owner_id") or "")
                    if expected_owner is not None:
                        if not stored or not _hmac.compare_digest(stored, str(expected_owner)):
                            continue
                    elif not check_owner(stored):
                        continue
                except Exception:
                    continue
            return p
    return None


@app.route("/api/upload_layer", methods=["POST"])
@app.route("/api/upload_broll", methods=["POST"])
@app.route("/api/upload_card", methods=["POST"])
def api_upload_layer():
    """Secure session-isolated upload for Layer / B-roll media (photo sanitized without EXIF/GPS or video)."""
    limited = enforce_rate_limit("upload")
    if limited is not None:
        return limited
    f = request.files.get("file") or request.files.get("media") or request.files.get("video") or request.files.get("card")
    if not f or not f.filename:
        return jsonify({"error": "Selecione uma foto ou vídeo para a camada."}), 400
    orig_name = str(f.filename or "midia")
    ext = Path(orig_name).suffix.lower()
    owner = current_owner_id()
    uid = new_secure_id()[:14]
    LAYERS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if ext in (".jpg", ".jpeg", ".png", ".webp", ".gif") or (f.mimetype or "").startswith("image/"):
            lid = f"img_{uid}.jpg"
            out_p = LAYERS_DIR / lid
            w, h = sanitize_and_save_photo(f, out_p, max_bytes=20 * 1024 * 1024)
            kind = "image"
            dur = 0.0
        else:
            safe_ext = ext if ext in ALLOWED_VIDEO_EXTS else ".mp4"
            lid = f"vid_{uid}{safe_ext}"
            out_p = LAYERS_DIR / lid
            f.save(str(out_p))
            if out_p.stat().st_size > 160 * 1024 * 1024:
                out_p.unlink(missing_ok=True)
                return jsonify({"error": "Vídeo de B-roll muito grande (máximo 160 MB)."}), 400
            if not validate_video_magic(out_p):
                out_p.unlink(missing_ok=True)
                return jsonify({"error": "Arquivo de vídeo inválido ou corrompido."}), 400
            info = probe_video(out_p)
            if not info.get("width") or not info.get("height"):
                out_p.unlink(missing_ok=True)
                return jsonify({"error": "Não foi possível ler o vídeo B-roll enviado."}), 400
            w, h, dur = int(info["width"]), int(info["height"]), round(float(info.get("duration") or 0.0), 2)
            kind = "video"
        meta_p = LAYERS_DIR / f"{lid}.meta.json"
        meta_p.write_text(json.dumps({"owner_id": owner, "kind": kind, "name": orig_name[:60]}), encoding="utf-8")
        return jsonify({
            "ok": True,
            "id": lid,
            "kind": kind,
            "name": orig_name[:60],
            "width": w,
            "height": h,
            "duration": dur,
            "url": f"/api/layers/{lid}",
        })
    except Exception as exc:
        return jsonify({"error": safe_public_error(exc, "Falha ao enviar mídia da camada.")}), 400


@app.route("/api/layers/<layer_id>")
@app.route("/api/cards/<layer_id>")
def api_get_layer(layer_id):
    p = _find_owned_layer_path(layer_id)
    if not p or not p.exists():
        return jsonify({"error": "Mídia não encontrada."}), 404
    mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else ("image/png" if p.suffix.lower() == ".png" else "video/mp4")
    resp = send_file(str(p), mimetype=mime, conditional=True)
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


def _run_transcribe_pipeline(job_id, opts):
    try:
        j = _get_job(job_id)
        src_path = Path(j["src_path"])

        _set_job(job_id, status="probing", progress=18, message="Analisando formato do vídeo…")
        info = probe_video(src_path)

        groq_key = os.environ.get("GROQ_API_KEY", "").strip()
        accel_label = "Groq Whisper large-v3-turbo (nuvem ☁️)" if groq_key else HW_PROFILE["accel_label"]
        _set_job(job_id, status="transcribing", progress=45, message=f"Transcrevendo fala ({accel_label})…")
        from concurrent.futures import ThreadPoolExecutor

        ffmpeg_exe, _ = find_ffmpeg()
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_tx = pool.submit(transcribe_video, src_path, HW_PROFILE, opts.get("language", "pt"))
            fut_face = pool.submit(extract_face_timeline, src_path, ffmpeg_exe, info.get("duration"))
            words, dur = fut_tx.result()
            try:
                face_timeline = fut_face.result(timeout=20)
            except Exception:
                face_timeline = []
        duration = dur or info.get("duration") or 0.0

        _set_job(job_id, status="cutting", progress=85, message="Decupando pausas, erros repetidos e rastreamento facial…")
        cuts_on = bool(opts.get("cuts", True))
        remove_retakes = bool(opts.get("remove_retakes", True))
        rhythm = opts.get("rhythm", "natural")
        cut_meta = {}
        keep_ranges = compute_keep_ranges(
            words, duration, cuts_enabled=cuts_on, rhythm=rhythm,
            remove_retakes=remove_retakes, meta_out=cut_meta,
        )
        retakes_removed = int(cut_meta.get("retakes_removed") or 0)
        captions = build_captions(
            words, keep_ranges,
            max_chars=int(opts.get("max_chars", 30)),
            include_cut_blocks=True,
        )
        # A posição dinâmica ("legenda caminhante", dyn_pos) é exclusiva do modelo
        # Editorial Dinâmico (editorial-motion) e é calculada na renderização,
        # quando o modelo já foi escolhido. Não aplicar aqui: gravar dyn_pos em
        # todas as legendas na transcrição fazia TODOS os modelos variarem de
        # posição em vez de ficarem fixos na posição definida (pos_y/alinhamento).
        active_cap_pairs = [(ci, cap) for ci, cap in enumerate(captions) if not cap.get("cut")]
        active_only = [cap for _, cap in active_cap_pairs]
        contrast_local = pick_contrast_cut_indices(active_only)
        blur_local = pick_blur_focus_indices(active_only, exclude_indices=contrast_local)
        contrast_idxs = {active_cap_pairs[li][0] for li in contrast_local if 0 <= li < len(active_cap_pairs)}
        blur_idxs = {active_cap_pairs[li][0] for li in blur_local if 0 <= li < len(active_cap_pairs)}
        for ci, cap in enumerate(captions):
            if ci in contrast_idxs:
                cap["auto_contrast_cut"] = True
            if ci in blur_idxs:
                cap["auto_blur_focus"] = True

        done_msg = (
            f"Transcrição pronta! {retakes_removed} erro(s) repetido(s) cortado(s) automaticamente."
            if retakes_removed > 0
            else "Transcrição pronta! Confira e corrija as legendas antes de gerar o vídeo."
        )
        _set_job(
            job_id,
            status="review",
            progress=100,
            message=done_msg,
            info=info,
            duration=duration,
            keep_ranges=keep_ranges,
            retakes_removed=retakes_removed,
            face_timeline=face_timeline,
            captions=captions,
            transcript=" ".join(w["w"] for w in words),
        )
    except Exception as exc:
        import traceback
        print(f"[RENDER ERROR] job={job_id}: {type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        pub_msg = safe_public_error(exc, f"Falha ao renderizar o vídeo ({type(exc).__name__}). Tente novamente.")
        _set_job(job_id, status="error", progress=0, message=pub_msg)


def _run_render_pipeline(job_id, opts):
    try:
        _render_queue_enter(job_id)
        release_whisper_memory()
        j = _get_job(job_id)
        src_path = Path(j["src_path"])
        jdir = JOBS_DIR / job_id
        info = j.get("info") or probe_video(src_path)
        duration = float(j.get("duration") or info.get("duration") or 0.0)
        keep_ranges = j.get("keep_ranges") or [{"s": 0.0, "e": round(duration, 3)}]

        raw_captions = opts.get("captions")
        if raw_captions is not None:
            keep_ranges, raw_captions = apply_manual_caption_cuts(keep_ranges, raw_captions, duration=duration)
            captions = sync_edited_captions(raw_captions)
        else:
            captions = [c for c in (j.get("captions") or []) if not c.get("cut")]
        is_editorial_motion = opts.get("style") == "editorial-motion" or any(c.get("style_id") == "editorial-motion" for c in captions)
        if is_editorial_motion:
            ft = j.get("face_timeline") or []
            if not ft:
                try:
                    ffmpeg_exe, _ = find_ffmpeg()
                    ft = extract_face_timeline(src_path, ffmpeg_exe, duration)
                except Exception:
                    ft = []
            is_portrait = int(info.get("height") or 1920) >= int(info.get("width") or 1080)
            captions = compute_dynamic_caption_layout(captions, ft, is_portrait=is_portrait)
        else:
            # Qualquer outro modelo: legenda FIXA na posição definida pelo usuário.
            # Remove um dyn_pos herdado (de transcrição antiga ou do frontend) para
            # o generate_ass usar pos_y/alinhamento em vez da posição caminhante.
            captions = [{k: v for k, v in c.items() if k != "dyn_pos"} for c in captions]
        impacts = pick_impact_moments(captions)

        ass_path = jdir / "captions.ass"
        srt_path = jdir / "captions.srt"
        out_mp4 = jdir / "eu_edito_pronto.mp4"

        res_choice = opts.get("resolution", "1080p")
        out_w, out_h = resolve_export_size(info["width"], info["height"], res_choice)

        # Pre-render any HyperFrames Motion Pro scenes selected by AI Director or the user
        _set_job(job_id, status="rendering", progress=66, message="Gerando cenas dinâmicas (HyperFrames + FFmpeg 9)…")
        hf_clips, hf_skip_indices = prepare_hyperframes_clips(
            captions,
            jdir,
            accent_hex=str(opts.get("accent_color", "")),
            progress_cb=lambda p, m="Gerando cenas Motion Pro…": _set_job(job_id, status="rendering", progress=p, message=m),
        )
        release_whisper_memory()

        # Resolve subtitles, shared typography/animation overrides, vector graphic FX & media compositions
        def _sf(val, default):
            try:
                return default if val in (None, "") else float(val)
            except Exception:
                return default

        def _si(val, default):
            try:
                return default if val in (None, "") else int(float(val))
            except Exception:
                return default

        generate_srt(captions, srt_path)
        generate_ass(
            captions,
            ass_path,
            width=out_w,
            height=out_h,
            style_id=opts.get("style") or "classic",
            accent_hex=opts.get("accent_color") or "",
            text_color=opts.get("text_color") or "#FFFFFF",
            pos_y_pct=_sf(opts.get("pos_y"), 74.0),
            alignment=str(opts.get("alignment") or "center"),
            caption_lines=_si(opts.get("caption_lines"), 3),
            caption_scale=_sf(opts.get("caption_scale"), 100.0),
            letter_spacing=_sf(opts.get("letter_spacing"), 0.0),
            word_spacing=_sf(opts.get("word_spacing"), 1.0),
            line_spacing=_sf(opts.get("line_spacing"), 1.0),
            outline_val=_sf(opts.get("outline_val"), 0.8),
            shadow_val=_sf(opts.get("shadow_val"), 2.0),
            anim_in=str(opts.get("anim_in") or ""),
            anim_out=str(opts.get("anim_out") or "fade-out"),
            anim_dur=_sf(opts.get("anim_dur"), 0.28),
            anim_intensity=_sf(opts.get("anim_intensity"), 1.0),
            anim_blend=bool(opts.get("anim_blend", False)),
            main_font_id=opts.get("main_font") or "",
            small_font_id=opts.get("small_font") or "",
            caption_bold=bool(opts.get("caption_bold", False)),
            highlight_fx=str(opts.get("highlight_fx") or "auto"),
            gfx_cfg=opts.get("gfx_cfg") if isinstance(opts.get("gfx_cfg"), dict) else None,
            fullscreen_mode=str(opts.get("fullscreen_mode") or "auto"),
            cine_mode="off",
            cine_intensity=_si(opts.get("cine_intensity"), 45),
            cine_trans_dur=_sf(opts.get("cine_trans_dur"), 0.26),
            cine_hold_pad=_sf(opts.get("cine_hold_pad"), 0.12),
            cine_scale=_si(opts.get("cine_scale"), 116),
            cine_color=str(opts.get("cine_color") or ""),
            cine_bold=bool(opts.get("cine_bold", True)),
            cine_glow=bool(opts.get("cine_glow", True)),
            highlight_finish=str(opts.get("highlight_finish") or "balanced"),
            smart_harmony=bool(opts.get("smart_harmony", True)),
            hf_skip_indices=hf_skip_indices,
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
                mp = _find_owned_layer_path(mid, expected_owner=j.get("owner_id"))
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
            bp = _find_owned_layer_path(bid, expected_owner=j.get("owner_id")) if bid else None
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
        backdrop_windows = collect_backdrop_timeline(captions, style_id=opts.get("style", "classic"))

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
            backdrop_windows=backdrop_windows,
            hyperframes_clips=hf_clips,
            light_transitions=bool(opts.get("light_transitions", True)),
            progress_cb=lambda p: _set_job(
                job_id,
                status="rendering",
                progress=p,
                message=f"Renderizando vídeo em alta qualidade ({out_w}x{out_h}) · {p}%…",
            ),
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
        import traceback
        print(f"[RENDER ERROR] job={job_id}: {type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        pub_msg = safe_public_error(exc, f"Falha ao renderizar o vídeo ({type(exc).__name__}). Tente novamente.")
        _set_job(job_id, status="error", progress=0, message=pub_msg)
    finally:
        _render_queue_exit()


@app.route("/api/transcribe", methods=["POST"])
def api_transcribe():
    limited = enforce_rate_limit("transcribe")
    if limited is not None:
        return limited
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    j = _get_owned_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    _set_job(job_id, status="queued", progress=15, message="Iniciando transcrição…")
    threading.Thread(target=_run_transcribe_pipeline, args=(job_id, data), daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/render", methods=["POST"])
@app.route("/api/process", methods=["POST"])
def api_render():
    limited = enforce_rate_limit("render")
    if limited is not None:
        return limited
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    j = _get_owned_job(job_id) if job_id else None
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    _set_job(job_id, status="rendering", progress=60, message="Preparando renderização do vídeo…")
    threading.Thread(target=_run_render_pipeline, args=(job_id, data), daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/jobs/<job_id>", methods=["GET"])
def api_job_status(job_id):
    j = _get_owned_job(job_id)
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    return jsonify(sanitize_job_for_client(j))


@app.route("/api/jobs/<job_id>", methods=["DELETE"])
def api_delete_job(job_id):
    j = _get_owned_job(job_id)
    if not j:
        return jsonify({"error": "Job não encontrado."}), 404
    jdir = JOBS_DIR / job_id
    if is_safe_subpath(JOBS_DIR, jdir):
        cleanup_temp_dir(jdir)
    with JOBS_LOCK:
        JOBS.pop(job_id, None)
    return jsonify({"ok": True, "deleted": job_id})


@app.route("/api/privacy/purge_session", methods=["POST"])
def api_purge_session():
    """LGPD Right to Erasure: permanently wipe all videos, covers & data owned by this session."""
    owner = current_owner_id()
    removed_jobs = 0
    removed_covers = 0
    if owner:
        for item in list(JOBS_DIR.iterdir()):
            if item.name.startswith("_") or not item.is_dir():
                continue
            jfile = item / "job.json"
            if not jfile.exists():
                continue
            try:
                jd = json.loads(jfile.read_text(encoding="utf-8"))
                if check_owner(jd.get("owner_id")):
                    cleanup_temp_dir(item)
                    with JOBS_LOCK:
                        JOBS.pop(item.name, None)
                    removed_jobs += 1
            except Exception:
                pass
        for sub_d in (JOBS_DIR / "_covers", LAYERS_DIR):
            if sub_d.exists():
                for mf in list(sub_d.glob("*.meta.json")):
                    try:
                        md = json.loads(mf.read_text(encoding="utf-8"))
                        if check_owner(md.get("owner_id")):
                            stem = mf.name[:-len(".meta.json")]
                            (sub_d / stem).unlink(missing_ok=True)
                            for f in sub_d.glob(f"{stem}.*"):
                                f.unlink(missing_ok=True)
                            mf.unlink(missing_ok=True)
                            removed_covers += 1
                    except Exception:
                        pass
    return jsonify({"ok": True, "removed_jobs": removed_jobs, "removed_covers": removed_covers})


@app.route("/api/download/<job_id>/video")
def api_download_video(job_id):
    j = _get_owned_job(job_id)
    if not j:
        return jsonify({"error": "Vídeo não encontrado."}), 404
    p = JOBS_DIR / job_id / "eu_edito_pronto.mp4"
    if not is_safe_subpath(JOBS_DIR, p) or not p.exists():
        return jsonify({"error": "Vídeo ainda não está pronto."}), 404
    as_att = request.args.get("dl") == "1"
    mime = "application/octet-stream" if as_att else "video/mp4"
    resp = send_file(str(p), mimetype=mime, as_attachment=as_att, download_name=f"eu-edito-{job_id[:10]}.mp4")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.route("/api/download/<job_id>/srt")
def api_download_srt(job_id):
    j = _get_owned_job(job_id)
    if not j:
        return jsonify({"error": "SRT não encontrado."}), 404
    p = JOBS_DIR / job_id / "captions.srt"
    if not is_safe_subpath(JOBS_DIR, p) or not p.exists():
        return jsonify({"error": "SRT não encontrado."}), 404
    resp = send_file(str(p), mimetype="application/x-subrip", as_attachment=True, download_name=f"eu-edito-{job_id[:10]}.srt")
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.route("/api/ai_director", methods=["POST"])
def api_ai_director():
    limited = enforce_rate_limit("ai_director")
    if limited is not None:
        return limited
    from ai_director import run_ai_director
    data = request.get_json(silent=True) or {}
    caps = data.get("captions") or []
    job_id = data.get("job_id")
    video_path = None
    if job_id:
        j = _get_owned_job(job_id)
        if j:
            if not caps and isinstance(j.get("captions"), list):
                caps = j["captions"]
            if j.get("src_path") and Path(j["src_path"]).exists():
                video_path = j["src_path"]
    if not caps:
        return jsonify({"error": "Transcreva o vídeo primeiro para usar o Modo Diretor IA."}), 400
    try:
        res = run_ai_director(
            caps,
            preferred_provider=str(data.get("provider", "auto")),
            direction_profile=str(data.get("profile", "viral")),
            video_path=video_path,
        )
        return jsonify({"ok": True, **res})
    except Exception as exc:
        return jsonify({"error": safe_public_error(exc, "Erro no Modo Diretor IA.")}), 500


@app.route("/api/cover/suggest_frames", methods=["POST"])
def api_cover_suggest_frames():
    limited = enforce_rate_limit("cover")
    if limited is not None:
        return limited
    from cover_studio import suggest_best_cover_frames
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    j = _get_owned_job(job_id) if job_id else None
    if not j or not j.get("src_path") or not Path(j["src_path"]).exists():
        return jsonify({"error": "Envie um vídeo primeiro para sugerir os melhores frames."}), 404
    try:
        frames = suggest_best_cover_frames(j["src_path"], count=min(6, max(1, int(data.get("count", 4) or 4))))
        return jsonify({"ok": True, "frames": frames})
    except Exception as exc:
        return jsonify({"error": safe_public_error(exc, "Erro ao analisar frames do vídeo.")}), 500


@app.route("/api/cover/upload_photo", methods=["POST"])
def api_cover_upload_photo():
    limited = enforce_rate_limit("cover")
    if limited is not None:
        return limited
    f = request.files.get("photo")
    if not f or not f.filename:
        return jsonify({"error": "Nenhuma foto enviada."}), 400
    photo_id = new_secure_id("photo_")
    cdir = JOBS_DIR / "_covers"
    cdir.mkdir(parents=True, exist_ok=True)
    dst = cdir / f"{photo_id}.jpg"
    try:
        # Validates real image bytes + strips ALL EXIF / GPS location metadata!
        sanitize_and_save_photo(f, dst)
        _save_cover_owner(photo_id, current_owner_id())
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 400
    except Exception as exc:
        return jsonify({"error": safe_public_error(exc, "Não foi possível processar esta foto.")}), 400
    return jsonify({"ok": True, "photo_id": photo_id, "filename": secure_filename(f.filename) or "foto.jpg"})


@app.route("/api/cover/generate", methods=["POST"])
def api_cover_generate():
    limited = enforce_rate_limit("cover")
    if limited is not None:
        return limited
    from cover_studio import generate_cover_image
    data = request.get_json(silent=True) or {}
    job_id = data.get("job_id")
    photo_id = (data.get("photo_id") or "").strip()
    cdir = JOBS_DIR / "_covers"
    cdir.mkdir(parents=True, exist_ok=True)

    photo_path = None
    if photo_id:
        if not _check_cover_owner(photo_id):
            return jsonify({"error": "Foto não encontrada ou sem permissão."}), 403
        cand = cdir / f"{photo_id}.jpg"
        if is_safe_subpath(cdir, cand) and cand.exists():
            photo_path = str(cand)

    video_path = None
    if not photo_path and job_id:
        j = _get_owned_job(job_id)
        if j and j.get("src_path") and Path(j["src_path"]).exists():
            video_path = j["src_path"]

    if not photo_path and not video_path:
        return jsonify({"error": "Envie uma foto ou um vídeo para gerar a capa."}), 400

    cover_id = new_secure_id("cover_")
    out_jpg = cdir / f"{cover_id}.jpg"
    frame_time = data.get("frame_time")
    if frame_time is not None and frame_time != "":
        try:
            frame_time = float(frame_time)
        except Exception:
            frame_time = None
    else:
        frame_time = None

    try:
        low_ram = float(HW_PROFILE.get("ram_gb") or 1.0) <= 1.2
        info = generate_cover_image(
            out_path=str(out_jpg),
            template_id=str(data.get("template_id") or "model-3"),
            line1=str(data.get("line1") or "")[:80],
            line2=str(data.get("line2") or "")[:80],
            line3=str(data.get("line3") or "")[:80],
            handle_text=str(data.get("handle_text") or "")[:50],
            accent_hex=str(data.get("accent_hex") or ""),
            bg_darken=float(data.get("bg_darken", 0.42) or 0.42),
            video_path=video_path,
            frame_time=frame_time,
            photo_path=photo_path,
            low_ram=low_ram,
        )
        _save_cover_owner(cover_id, current_owner_id())
        return jsonify({
            "ok": True,
            "cover_id": cover_id,
            "cover_url": f"/api/cover/{cover_id}",
            "download_url": f"/api/cover/{cover_id}?dl=1",
            "width": info["width"],
            "height": info["height"],
            "template": info["template"],
        })
    except Exception as exc:
        return jsonify({"error": safe_public_error(exc, "Erro ao gerar capa.")}), 500


@app.route("/api/cover/<cover_id>")
def api_get_cover(cover_id):
    if not _check_cover_owner(cover_id):
        return jsonify({"error": "Capa não encontrada."}), 404
    p = JOBS_DIR / "_covers" / f"{cover_id}.jpg"
    if not is_safe_subpath(JOBS_DIR / "_covers", p) or not p.exists():
        return jsonify({"error": "Capa não encontrada."}), 404
    as_att = request.args.get("dl") == "1"
    mime = "application/octet-stream" if as_att else "image/jpeg"
    resp = send_file(str(p), mimetype=mime, as_attachment=as_att, download_name=f"capa-eu-edito-{cover_id[:10]}.jpg")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


if __name__ == "__main__":
    from waitress import create_server

    port = int(os.environ.get("PORT", "8090"))
    w_threads = max(8, min(24, int(os.cpu_count() or 2) * 3))
    print(f"Eu Edito Studio Server listening on 0.0.0.0:{port} ({HW_PROFILE['accel_label']} · {w_threads} http threads)")
    srv = create_server(app, host="0.0.0.0", port=port, threads=w_threads, channel_timeout=180, max_request_body_size=650 * 1024 * 1024)
    srv.run()
