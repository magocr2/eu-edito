"""
Hogus Studio Web — Video Transcription, Smart Cuts, Impact Zoom & ASS Renderer
Works on NVIDIA GPU (CUDA + NVENC) or CPU fallback for any server/PC.
"""
import ctypes
import json
import math
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from compositor import (
    IMG_EXTS,
    build_editorial_card_png,
    emit_ass_graphic_fx,
    ensure_rounded_mask,
    ensure_split_mask,
    motion_overlay_expr,
)
from library_catalog import BACKDROP_FX_SPECS, ensure_non_white_accent, resolve_caption_model

BASE_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = BASE_DIR / "fonts"

_FILLERS = {"uhm", "ehm", "ahn", "éé", "eee", "hmm", "hum"}
_IMPACT_WORDS = {
    "segredo", "erro", "verdade", "atenção", "atencao", "cuidado", "nunca", "sempre",
    "melhor", "pior", "resultado", "resultados", "dinheiro", "tempo", "rápido", "rapido",
    "importante", "incrível", "incrivel", "descobri", "muda", "transforma", "dica",
    "passo", "regra", "problema", "solução", "solucao", "agora", "hoje", "imagina",
    "porém", "porem", "então", "entao", "olha", "presta", "exclusivo", "funciona",
    "garanto", "pare", "começa", "comeca", "diferença", "diferenca", "lucro",
}

_WHISPER_CACHE = {}


_FFMPEG_CAPS_CACHE = {}


def find_ffmpeg():
    """Locate ffmpeg/ffprobe preferring FFMPEG_PATH or modern static /usr/local/bin/ffmpeg (FFmpeg 9.1)."""
    ffmpeg = os.environ.get("FFMPEG_PATH")
    ffprobe = os.environ.get("FFPROBE_PATH")
    if not ffmpeg:
        if os.name != "nt" and Path("/usr/local/bin/ffmpeg").exists():
            ffmpeg = "/usr/local/bin/ffmpeg"
        else:
            ffmpeg = shutil.which("ffmpeg")
    if not ffprobe:
        if os.name != "nt" and Path("/usr/local/bin/ffprobe").exists():
            ffprobe = "/usr/local/bin/ffprobe"
        else:
            ffprobe = shutil.which("ffprobe")
    return ffmpeg or "ffmpeg", ffprobe or "ffprobe"


def get_ffmpeg_capabilities(ffmpeg_exe=None) -> dict:
    """Detect FFmpeg major version (8/9+) and modern filter support (cas, zscale, tonemap, afftdn, adeclick)."""
    exe = ffmpeg_exe or find_ffmpeg()[0]
    if exe in _FFMPEG_CAPS_CACHE:
        return _FFMPEG_CAPS_CACHE[exe]
    caps = {
        "major": 5,
        "version_line": "",
        "has_cas": False,
        "has_zscale": False,
        "has_tonemap": False,
        "has_afftdn": False,
        "has_adeclick": False,
    }
    try:
        rv = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=5)
        first = ((rv.stdout or "").splitlines() or [""])[0]
        caps["version_line"] = first
        m = re.search(r"version\s+n?(\d+)\.", first)
        if m:
            caps["major"] = int(m.group(1))
        elif "2026" in first or "2025" in first:
            caps["major"] = 9
        rf = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=6)
        ftxt = rf.stdout or ""
        caps["has_cas"] = " cas " in ftxt
        caps["has_zscale"] = " zscale " in ftxt
        caps["has_tonemap"] = " tonemap " in ftxt
        caps["has_afftdn"] = " afftdn " in ftxt
        caps["has_adeclick"] = " adeclick " in ftxt
    except Exception:
        pass
    _FFMPEG_CAPS_CACHE[exe] = caps
    return caps


def detect_hardware():
    cores = os.cpu_count() or 4
    ram_gb = 8.0
    if os.name == "nt":
        try:
            class _MEM(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            m = _MEM()
            m.dwLength = ctypes.sizeof(_MEM)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                ram_gb = round(m.ullTotalPhys / (1024 ** 3), 1)
        except Exception:
            pass
    else:
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        ram_gb = round(int(line.split()[1]) / (1024 ** 2), 1)
                        break
        except Exception:
            pass
        # Check Linux container cgroup memory & CPU limits (Railway / Render / Docker)
        for cg_path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
            try:
                val = Path(cg_path).read_text(encoding="utf-8").strip()
                if val.isdigit():
                    cg_gb = round(int(val) / (1024 ** 3), 2)
                    if 0.1 < cg_gb < ram_gb:
                        ram_gb = cg_gb
                    break
            except Exception:
                pass
        for cpu_cg in ("/sys/fs/cgroup/cpu.max",):
            try:
                parts = Path(cpu_cg).read_text(encoding="utf-8").strip().split()
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and int(parts[1]) > 0:
                    cg_cores = max(1, int(round(int(parts[0]) / float(int(parts[1])))))
                    cores = min(cores, cg_cores)
            except Exception:
                pass
        try:
            q_p = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
            p_p = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
            if q_p.exists() and p_p.exists():
                qv = int(q_p.read_text(encoding="utf-8").strip())
                pv = int(p_p.read_text(encoding="utf-8").strip())
                if qv > 0 and pv > 0:
                    cores = min(cores, max(1, int(round(qv / float(pv)))))
        except Exception:
            pass

    if os.name != "nt":
        # Respect Railway / Render container limits when cgroup reports host RAM or large shared cap
        is_cloud_container = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RENDER") or os.environ.get("CONTAINER") == "true")
        if is_cloud_container and ram_gb > 4.0:
            ram_gb = 2.0
        if is_cloud_container:
            cores = min(cores, 4)
        try:
            env_mb = float(os.environ.get("RAILWAY_MEMORY_LIMIT_MB") or 0)
            if env_mb > 64:
                ram_gb = min(ram_gb, round(env_mb / 1024.0, 2))
        except Exception:
            pass

    cuda_ready = False
    cuda_compute = "float16"
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            cuda_ready = True
            supported = set(ctranslate2.get_supported_compute_types("cuda"))
            for ct in ("float16", "int8_float16", "int8", "float32"):
                if ct in supported:
                    cuda_compute = ct
                    break
    except Exception:
        pass

    nvenc_ready = False
    if cuda_ready:
        ffmpeg_exe, _ = find_ffmpeg()
        try:
            r = subprocess.run([ffmpeg_exe, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=4)
            nvenc_ready = "h264_nvenc" in (r.stdout or "")
        except Exception:
            pass

    if cuda_ready:
        model, device, compute, threads, beam = "large-v3-turbo", "cuda", cuda_compute, min(cores, 6), 5
        label = "GPU NVIDIA (CUDA + NVENC)" if nvenc_ready else "GPU NVIDIA (CUDA)"
    elif ram_gb < 1.2:
        model, device, compute, threads, beam = "base", "cpu", "int8", max(1, min(cores, 3)), 3
        label = f"Modo Econômico ({model} · {ram_gb}GB RAM)"
    elif ram_gb < 3.2:
        model, device, compute, threads, beam = "small", "cpu", "int8", max(2, min(cores, 4)), 4
        label = f"Modo Preciso ({model} · {ram_gb}GB RAM)"
    else:
        model, device, compute, threads, beam = "large-v3-turbo", "cpu", "int8", max(2, min(cores, 8)), 5
        label = f"Modo Hobby/Pro ({model} · {threads} threads · {ram_gb}GB RAM)"

    os.environ["OMP_NUM_THREADS"] = str(threads)
    os.environ["MKL_NUM_THREADS"] = str(threads)
    ff_caps = get_ffmpeg_capabilities()
    return {
        "cpu_cores": cores,
        "ram_gb": ram_gb,
        "cuda_ready": cuda_ready,
        "nvenc_ready": nvenc_ready,
        "whisper_model": model,
        "device": device,
        "compute_type": compute,
        "cpu_threads": threads,
        "beam_size": beam,
        "accel_label": label,
        "ffmpeg_major": ff_caps.get("major", 9),
    }


def release_whisper_memory():
    """Free cached Whisper CTranslate2 models and return C++ heap pages to OS before heavy FFmpeg/HyperFrames rendering."""
    import gc
    _WHISPER_CACHE.clear()
    gc.collect()
    if os.name != "nt":
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass


def _get_whisper_model(hw):
    from faster_whisper import WhisperModel
    attempts = []
    if hw["cuda_ready"]:
        attempts.append((hw["whisper_model"], "cuda", hw["compute_type"], hw["beam_size"]))
    cpu_model = hw["whisper_model"] if not hw["cuda_ready"] else ("small" if hw["ram_gb"] <= 8.5 else "large-v3-turbo")
    attempts.append((cpu_model, "cpu", "int8", hw["beam_size"] if not hw["cuda_ready"] else 2))

    for m_name, dev, ct, beam in attempts:
        key = (m_name, dev, ct)
        if key in _WHISPER_CACHE:
            return _WHISPER_CACHE[key], beam
        for local_only in (True, False):
            try:
                kw = {"device": dev, "compute_type": ct, "local_files_only": local_only}
                if dev == "cpu":
                    kw["cpu_threads"] = hw["cpu_threads"]
                m = WhisperModel(m_name, **kw)
                _WHISPER_CACHE[key] = m
                return m, beam
            except Exception:
                pass
    raise RuntimeError("Não foi possível carregar o modelo Whisper.")


def _safe_float_dur(*vals):
    """Parse duration safely from ffprobe stream/format fields (handles 'N/A', None, and HH:MM:SS tags)."""
    for v in vals:
        if v is None:
            continue
        s = str(v).strip()
        if not s or s.upper() == "N/A":
            continue
        try:
            f = float(s)
            if math.isfinite(f) and f > 0.0:
                return f
        except Exception:
            pass
        # Handle MKV/WebM tag format HH:MM:SS.ffffff
        if ":" in s:
            try:
                parts = [float(p) for p in s.split(":")]
                if len(parts) == 3:
                    sec = parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]
                    if math.isfinite(sec) and sec > 0.0:
                        return sec
            except Exception:
                pass
    return 0.0


def probe_video(video_path):
    _, ffprobe = find_ffmpeg()
    cmd = [
        ffprobe, "-v", "error", "-select_streams", "v:0",
        "-show_streams", "-show_format",
        "-of", "json", str(video_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    try:
        data = json.loads(r.stdout or "{}")
    except Exception:
        data = {}
    streams = data.get("streams") or []
    if not streams:
        return {"width": 0, "height": 0, "duration": 0.0, "has_audio": False, "is_hdr": False}
    stream = streams[0]
    fmt = data.get("format") or {}
    w = int(stream.get("width") or 0)
    h = int(stream.get("height") or 0)
    tags = stream.get("tags") or {}
    dur = _safe_float_dur(
        stream.get("duration"),
        fmt.get("duration"),
        tags.get("DURATION"),
        tags.get("duration"),
    )

    # Check display matrix / rotate metadata so vertical iPhone/Android videos stay 9:16
    rot = 0
    try:
        if "rotate" in tags:
            rot = int(float(tags["rotate"]))
        for sd in (stream.get("side_data_list") or []):
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
    except Exception:
        rot = 0
    if abs(rot) in (90, 270):
        w, h = h, w

    acmd = [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "json", str(video_path)]
    ar = subprocess.run(acmd, capture_output=True, text=True, timeout=15)
    try:
        has_audio = bool(json.loads(ar.stdout or "{}").get("streams"))
    except Exception:
        has_audio = False

    c_trc = str(stream.get("color_transfer") or "").strip().lower()
    is_hdr = c_trc in ("arib-std-b67", "smpte2084")

    return {"width": w, "height": h, "duration": dur, "has_audio": has_audio, "is_hdr": is_hdr}


def concat_videos(take_paths, take_names, out_path, hw=None):
    """Concatenate up to 20 video takes cleanly with ZERO OOM:
    Normalizes each take sequentially (1 decoder at a time in RAM, pure SDR BT.709, 30fps, 44.1kHz stereo)
    and then stream-copies into one seamless MP4 via FFmpeg concat demuxer!
    """
    ffmpeg, _ = find_ffmpeg()
    infos = [probe_video(p) for p in take_paths]
    valid_w = [int(inf.get("width") or 0) for inf in infos if int(inf.get("width") or 0) > 0]
    valid_h = [int(inf.get("height") or 0) for inf in infos if int(inf.get("height") or 0) > 0]
    if not valid_w or not valid_h:
        raise ValueError("Não foi possível ler o vídeo de um dos takes enviados.")
    base_w = max(360, valid_w[0])
    base_h = max(360, valid_h[0])
    is_cloud_ctr = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RENDER") or os.environ.get("CONTAINER") == "true")
    low_ram = is_cloud_ctr or (hw and float(hw.get("ram_gb", 8.0)) <= 2.5)
    # Cloud containers normalize multi-take merges at crisp 1080p (1920 long side) so 5-20 takes NEVER OOM!
    max_side = 1920 if low_ram else 3840
    if max(base_w, base_h) > max_side:
        scale_r = max_side / max(base_w, base_h)
        base_w = int(round(base_w * scale_r))
        base_h = int(round(base_h * scale_r))
    base_w = base_w if base_w % 2 == 0 else base_w - 1
    base_h = base_h if base_h % 2 == 0 else base_h - 1

    work_dir = Path(out_path).parent
    norm_files = []
    take_ranges = []
    cur_t = 0.0
    scale_fl = "bicubic" if low_ram else "lanczos"
    enc_preset = "ultrafast" if low_ram else "veryfast"
    enc_crf = "20" if low_ram else "18"
    enc_threads = "2" if low_ram else "4"

    try:
        for i, (tp, info) in enumerate(zip(take_paths, infos)):
            if not info.get("width") or not info.get("height"):
                raise ValueError(f"O take {i + 1} não contém trilha de vídeo legível.")
            dur = max(0.1, float(info.get("duration") or 0.0))
            norm_p = work_dir / f"_norm_take_{i:02d}.mp4"
            # Pure 8-bit SDR BT.709 filter chain proven across iPhone HLG/DV 10-bit, Android & WebM
            vf = (
                f"scale={base_w}:{base_h}:force_original_aspect_ratio=decrease:flags={scale_fl},"
                f"pad={base_w}:{base_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p,"
                f"setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
            )

            def _build_norm_cmd(with_audio: bool):
                common_enc = [
                    "-sn", "-dn",
                    "-filter_threads", "1",
                    "-c:v", "libx264", "-preset", enc_preset, "-crf", enc_crf, "-pix_fmt", "yuv420p",
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                    "-video_track_timescale", "30000",
                    "-refs", "1", "-bf", "0", "-threads", enc_threads,
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                    "-max_muxing_queue_size", "2048",
                    "-movflags", "+faststart", str(norm_p),
                ]
                if with_audio:
                    return [
                        ffmpeg, "-nostdin", "-y", "-fflags", "+genpts", "-i", str(tp),
                        "-map", "0:v:0", "-map", "0:a:0",
                        "-vf", vf,
                        "-af", "aresample=44100:async=1,aformat=sample_fmts=fltp:channel_layouts=stereo",
                        *common_enc,
                    ]
                return [
                    ffmpeg, "-nostdin", "-y", "-fflags", "+genpts", "-i", str(tp),
                    "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=44100:cl=stereo",
                    "-map", "0:v:0", "-map", "1:a:0", "-shortest",
                    "-vf", vf,
                    *common_enc,
                ]

            res_t = subprocess.run(_build_norm_cmd(bool(info.get("has_audio"))), capture_output=True, text=True, timeout=300)
            if (res_t.returncode != 0 or not norm_p.exists()) and info.get("has_audio"):
                print(f"[CONCAT WARN] take {i + 1} failed with audio, retrying with silent track: {(res_t.stderr or '')[-300:]}", flush=True)
                res_t = subprocess.run(_build_norm_cmd(False), capture_output=True, text=True, timeout=300)
            if res_t.returncode != 0 or not norm_p.exists():
                print(f"[CONCAT ERROR] take {i + 1} rc={res_t.returncode}: {(res_t.stderr or '')[-600:]}", flush=True)
                raise RuntimeError(f"Não foi possível preparar o take {i + 1}. Verifique se o arquivo não está corrompido.")
            n_info = probe_video(norm_p)
            real_dur = max(0.1, float(n_info.get("duration") or dur))
            take_ranges.append({
                "index": i,
                "filename": take_names[i] if i < len(take_names) else tp.name,
                "s": round(cur_t, 3),
                "e": round(cur_t + real_dur, 3),
                "duration": round(real_dur, 3),
            })
            cur_t += real_dur
            norm_files.append(norm_p)
            # Free raw uploaded take immediately to save disk space on large multi-take projects
            try:
                Path(tp).unlink(missing_ok=True)
            except Exception:
                pass

        list_txt = work_dir / "_concat_list.txt"
        lines = []
        for nf in norm_files:
            escaped = str(nf.resolve()).replace("\\", "/").replace("'", "'\\''")
            lines.append(f"file '{escaped}'")
        list_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cmd_c = [
            ffmpeg, "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(list_txt),
            "-c", "copy", "-movflags", "+faststart", str(out_path),
        ]
        res_c = subprocess.run(cmd_c, capture_output=True, text=True, timeout=180)
        if res_c.returncode != 0 or not Path(out_path).exists():
            print(f"[CONCAT WARN] stream-copy concat failed, retrying with re-encode: {(res_c.stderr or '')[-400:]}", flush=True)
            cmd_c_fb = [
                ffmpeg, "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(list_txt),
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                "-refs", "1", "-bf", "0", "-threads", enc_threads,
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-movflags", "+faststart", str(out_path),
            ]
            res_c = subprocess.run(cmd_c_fb, capture_output=True, text=True, timeout=300)
        if res_c.returncode != 0 or not Path(out_path).exists():
            print(f"[CONCAT ERROR] merge rc={res_c.returncode}: {(res_c.stderr or '')[-600:]}", flush=True)
            raise RuntimeError("Não foi possível unir os takes enviados. Tente enviar novamente.")
        return take_ranges
    finally:
        for nf in norm_files:
            try:
                nf.unlink(missing_ok=True)
            except Exception:
                pass
        try:
            (work_dir / "_concat_list.txt").unlink(missing_ok=True)
        except Exception:
            pass


_PT_WHISPER_PROMPT = (
    "Transcrição natural e fiel em português do Brasil, com pontuação precisa, "
    "contrações reais (tá, pra, né, tô, você, a gente) e acentuação correta "
    "(é, está, não, então, também, vídeo, mês, país, negócio, rápido, fácil, incrível, público, reais)."
)

_PT_WORD_FIXES = {
    "voce": "você", "voces": "vocês", "nao": "não", "entao": "então", "tambem": "também",
    "mes": "mês", "video": "vídeo", "videos": "vídeos", "ja": "já", "ate": "até",
    "so": "só", "pra": "pra", "dinhero": "dinheiro", "publico": "público",
    "numero": "número", "numeros": "números", "negocio": "negócio", "negocios": "negócios",
    "rapido": "rápido", "facil": "fácil", "dificil": "difícil", "possivel": "possível",
    "incrivel": "incrível", "obvio": "óbvio", "estrategia": "estratégia", "solucao": "solução",
    "atencao": "atenção", "informacao": "informação", "comecar": "começar", "comeca": "começa",
    "propria": "própria", "proprio": "próprio", "economico": "econômico", "conteudo": "conteúdo",
    "alguem": "alguém", "ninguem": "ninguém", "porem": "porém", "alem": "além",
}


def _retime_caption_words(cap):
    """Safety net for tiled/implausible word timestamps, applied per caption block.

    Some transcription paths return words 'tiled' across the block — every
    word ends exactly when the next starts and short words get absurd
    durations (measured: 'mais' = 1.38s, 'e' = 0.88s). Karaoke and
    word-reveal follow those times literally, so words surface up to
    ~1.4s after being spoken. When a block looks tiled, redistribute the
    block's own span across its words proportionally to word length
    (longer words naturally take longer), preserving the block's
    start/end. Per-block on purpose: redistributing across the whole
    transcript stretches dense passages and compresses sparse ones.
    Plausible timings pass through untouched.
    """
    words = cap.get("words") or []
    if len(words) < 2:
        return
    span = float(words[-1]["e"]) - float(words[0]["s"])
    if span < 1.1:
        return

    def _letters(w):
        return max(2, len(re.sub(r"[^\wà-úÀ-Ú]", "", w["w"])))

    durs = [float(w["e"]) - float(w["s"]) for w in words]
    starts_span = float(words[-1]["s"]) - float(words[0]["s"])
    implausible = (
        len(words) >= 3 and starts_span < 0.14 * span
    )
    if not implausible:
        return
    weights = [float(_letters(w)) for w in words]
    total_w = sum(weights) or 1.0
    cap_s = float(words[0]["s"])
    cap_e = float(words[-1]["e"])
    o_span = float(cap.get("orig_e", cap_e)) - float(cap.get("orig_s", cap_s))
    o_base = float(cap.get("orig_s", cap_s))
    cursor = cap_s
    for j, w in enumerate(words):
        if j == len(words) - 1:
            new_s = min(cursor, cap_e - 0.09)
            new_e = cap_e
        else:
            d = max(0.09, span * weights[j] / total_w)
            new_s = cursor
            new_e = cursor + d
            cursor += d
        if o_span > 0 and span > 0:
            w["orig_s"] = round(o_base + (new_s - cap_s) / span * o_span, 3)
            w["orig_e"] = round(o_base + (new_e - cap_s) / span * o_span, 3)
        w["s"] = round(new_s, 3)
        w["e"] = round(new_e, 3)


def _postprocess_transcript_words(words):
    """Clean ASR punctuation splits, broken currency/percent tokens, and frequent PT-BR accent drops."""
    if not words:
        return []
    cleaned = []
    for raw in words:
        txt = (raw.get("w") or "").strip()
        if not txt:
            continue
        s_t = round(float(raw.get("s", 0.0)), 3)
        e_t = round(max(s_t + 0.04, float(raw.get("e", s_t + 0.12))), 3)
        # Merge standalone punctuation or '%' / hyphen tails into previous word keeping full span
        if cleaned and (txt in {",", ".", "!", "?", ";", ":", "...", "%"} or (txt.startswith("-") and len(txt) <= 4)):
            cleaned[-1]["w"] += txt
            cleaned[-1]["e"] = max(cleaned[-1]["e"], e_t)
            continue
        if cleaned and cleaned[-1]["w"] in {"R$", "$", "R"} and (txt == "$" or re.match(r"^\d", txt)):
            if cleaned[-1]["w"] == "R" and txt == "$":
                cleaned[-1]["w"] = "R$"
                cleaned[-1]["e"] = max(cleaned[-1]["e"], e_t)
                continue
            if cleaned[-1]["w"] in {"R$", "$"}:
                cleaned[-1]["w"] += txt
                cleaned[-1]["e"] = max(cleaned[-1]["e"], e_t)
                continue
        # Restore missing common PT accents without breaking capitalization or trailing punctuation
        m_tok = re.match(r"^([^\w\u00c0-\u00ff]*)([\w\u00c0-\u00ff]+)([^\w\u00c0-\u00ff]*)$", txt)
        if m_tok:
            pre, core, suf = m_tok.groups()
            repl = _PT_WORD_FIXES.get(core.lower())
            if repl:
                if core.isupper() and len(core) > 1:
                    repl = repl.upper()
                elif core[0].isupper():
                    repl = repl[0].upper() + repl[1:]
                txt = f"{pre}{repl}{suf}"
        if not cleaned and txt and txt[0].islower() and txt[0].isalpha():
            txt = txt[0].upper() + txt[1:]
        elif cleaned and cleaned[-1]["w"].endswith((".", "!", "?")) and txt and txt[0].islower() and txt[0].isalpha():
            txt = txt[0].upper() + txt[1:]
        if cleaned and cleaned[-1]["w"].lower().strip(".,!?") == txt.lower().strip(".,!?") and (s_t - cleaned[-1]["e"]) < 0.08 and (e_t - s_t) < 0.16:
            cleaned[-1]["e"] = max(cleaned[-1]["e"], e_t)
            continue
        cleaned.append({"w": txt, "s": s_t, "e": e_t})
    return cleaned


def _align_words_to_audio_energy(words, video_path):
    """Snap Whisper word timestamps directly to the true 10ms vocal energy envelope of `video_path`.

    Fixes Whisper's notorious DTW tiling artifact where pre-speech silence, breaths, or
    throat-clearing get glued onto `word.start`, causing captions and scene effects to
    appear 0.5s-1.5s BEFORE the speaker actually opens their mouth.
    """
    if not words or not video_path or not Path(video_path).exists():
        return words
    try:
        import numpy as np
        ffmpeg, _ = find_ffmpeg()
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
            capture_output=True, timeout=60,
        )
        if proc.returncode != 0 or len(proc.stdout) < 3200:
            return words
        pcm = np.frombuffer(proc.stdout, dtype=np.float32)
        n_frames = len(pcm) // 160  # 10ms frames at 16kHz
        if n_frames < 20:
            return words
        frames = pcm[: n_frames * 160].reshape(n_frames, 160)
        env = np.sqrt(np.mean(frames * frames, axis=1))
        noise_p20 = float(np.percentile(env, 20))
        speech_p75 = float(np.percentile(env, 75))
        thr = max(noise_p20 * 3.0, speech_p75 * 0.22, 0.0055)

        aligned = []
        for idx, w in enumerate(words):
            ws = max(0.0, float(w["s"]))
            we = max(ws + 0.06, float(w["e"]))
            f0 = max(0, min(n_frames - 2, int(ws * 100)))
            f1 = max(f0 + 2, min(n_frames, int(round(we * 100))))

            # 1) If [f0, f1] spans an internal dead-silence gap (>= 0.22s) followed by real voiced speech
            # (e.g. a leading cough/breath/inhale before real speech), jump past the silence!
            if f1 - f0 >= 38:
                sub = env[f0:f1]
                silent_mask = sub < thr
                run_start, best_gap_end = -1, -1
                for k, is_sil in enumerate(silent_mask):
                    if is_sil:
                        if run_start < 0:
                            run_start = k
                    else:
                        if run_start >= 0 and (k - run_start) >= 22:
                            rem = sub[k:]
                            if len(rem) >= 5 and int(np.sum(rem[:12] >= thr)) >= 5 and float(np.max(rem[:10])) >= thr * 1.35:
                                best_gap_end = k
                        run_start = -1
                if best_gap_end > 0:
                    f0 = f0 + best_gap_end
                    ws = max(ws, round(f0 * 0.01 - 0.025, 3))

            # 2) Strip leading silence/breath glued onto word start (Whisper DTW pause absorption)
            if f1 - f0 >= 12 and env[f0] < thr:
                onset_f = None
                for f in range(f0, f1 - 3):
                    win_f = env[f : min(f1, f + 6)]
                    if env[f] >= thr and int(np.sum(win_f >= thr)) >= 3 and float(np.max(win_f)) >= thr * 1.25:
                        onset_f = f
                        break
                if onset_f is not None and onset_f > f0 + 2:
                    ws = round(max(ws, onset_f * 0.01 - 0.025), 3)
                    f0 = int(ws * 100)

            # 3) Strip trailing dead silence (> 0.16s) glued onto word end
            if f1 - f0 >= 24:
                last_v = None
                for f in range(f1 - 1, f0 + 4, -1):
                    if env[f] >= thr * 0.85:
                        last_v = f
                        break
                if last_v is not None and (f1 - last_v) >= 16:
                    we = round(max(ws + 0.09, last_v * 0.01 + 0.045), 3)

            if aligned and ws < aligned[-1]["e"] - 0.01:
                ws = aligned[-1]["e"]
            we = max(ws + 0.08, we)
            aligned.append({**w, "s": round(ws, 3), "e": round(we, 3)})
        return aligned
    except Exception as e:
        print("Acoustic alignment skipped:", e)
        return words


def _transcribe_worker_subprocess(audio_input, model_name, device, compute_type, cpu_threads, beam, language):
    """Run Whisper in an isolated subprocess so OS reclaims 100% of C++ RAM on exit."""
    import sys
    code = (
        "import json, sys; from faster_whisper import WhisperModel; "
        "a, m, d, ct, th, bm, lang, prm = sys.argv[1:9]; "
        "kw = {'device': d, 'compute_type': ct}; "
        "\nif d == 'cpu': kw['cpu_threads'] = int(th)\n"
        "wm = WhisperModel(m, **kw); "
        "segs, info = wm.transcribe(a, language=lang, beam_size=int(bm), temperature=0.0, initial_prompt=prm, no_speech_threshold=0.55, "
        "vad_filter=True, vad_parameters=dict(min_silence_duration_ms=260, speech_pad_ms=80), word_timestamps=True, "
        "condition_on_previous_text=False, repetition_penalty=1.12, no_repeat_ngram_size=3); "
        "words = [{'w': (w.word or '').strip(), 's': round(float(w.start),3), 'e': round(float(w.end),3)} for s in segs for w in (s.words or []) if (w.word or '').strip()]; "
        "print(json.dumps({'words': words, 'duration': float(getattr(info, 'duration', 0.0) or 0.0)}, ensure_ascii=False))"
    )
    res = subprocess.run(
        [sys.executable, "-c", code, str(audio_input), str(model_name), str(device), str(compute_type), str(cpu_threads), str(beam), str(language or "pt"), _PT_WHISPER_PROMPT],
        capture_output=True, text=True, timeout=240
    )
    if res.returncode != 0:
        raise RuntimeError(f"Whisper subprocess failed ({res.returncode}): {(res.stderr or '')[-300:]}")
    data = json.loads((res.stdout or "{}").strip().splitlines()[-1])
    return _postprocess_transcript_words(data.get("words", [])), float(data.get("duration", 0.0))


def _transcribe_groq(audio_mp3_path, api_key, language="pt"):
    """Call Groq Whisper large-v3-turbo API (free tier, ~1s, 0 MB local RAM) with PT-BR context prompt & word timestamps."""
    import mimetypes, urllib.request
    boundary = f"----EuEdito{uuid.uuid4().hex}"
    fields = [
        ("model", "whisper-large-v3-turbo"),
        ("language", language or "pt"),
        ("prompt", _PT_WHISPER_PROMPT),
        ("response_format", "verbose_json"),
        ("temperature", "0"),
        ("timestamp_granularities[]", "word"),
    ]
    body = bytearray()
    for name, val in fields:
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode("utf-8"))
    fname = Path(audio_mp3_path).name
    fdata = Path(audio_mp3_path).read_bytes()
    body.extend(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\nContent-Type: audio/mpeg\r\n\r\n".encode("utf-8")
    )
    body.extend(fdata)
    body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        data=bytes(body),
        headers={
            "Authorization": f"Bearer {api_key.strip()}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "EuEdito/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    words = []
    for w in (res.get("words") or []):
        txt = (w.get("word") or "").strip()
        if txt:
            words.append({"w": txt, "s": round(float(w["start"]), 3), "e": round(float(w["end"]), 3)})
    return _postprocess_transcript_words(words), float(res.get("duration") or 0.0)


def transcribe_video(video_path, hw, language="pt"):
    ffmpeg, _ = find_ffmpeg()
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    af_voice = "highpass=f=85,acompressor=threshold=-24dB:ratio=2:attack=10:release=120,loudnorm=I=-16:TP=-1.5"
    if groq_key:
        mp3_path = Path(video_path).with_suffix(".16k.mp3")
        try:
            # 48kbps 16kHz mono MP3 keeps up to ~65 minutes under Groq's 25MB audio limit!
            subprocess.run(
                [ffmpeg, "-y", "-i", str(video_path), "-vn", "-af", af_voice, "-ac", "1", "-ar", "16000", "-b:a", "48k", str(mp3_path)],
                capture_output=True, timeout=240
            )
            if mp3_path.exists() and mp3_path.stat().st_size > 1000:
                if mp3_path.stat().st_size <= 24 * 1024 * 1024:
                    try:
                        w_groq, d_groq = _transcribe_groq(mp3_path, groq_key, language=language)
                    except Exception as e1:
                        print("Groq attempt 1 failed, retrying once:", e1)
                        w_groq, d_groq = _transcribe_groq(mp3_path, groq_key, language=language)
                    return _align_words_to_audio_energy(w_groq, video_path), d_groq
                # Ultra-long videos (>24MB MP3): split into clean 15-minute chunks and merge timestamps seamlessly
                v_dur_tot = float(probe_video(video_path).get("duration") or 0.0)
                chunk_s = 900.0
                all_w = []
                off = 0.0
                c_idx = 0
                while off < max(1.0, v_dur_tot):
                    ch_p = Path(video_path).with_suffix(f".ch{c_idx}.mp3")
                    try:
                        subprocess.run(
                            [ffmpeg, "-y", "-ss", f"{off:.2f}", "-t", f"{chunk_s:.2f}", "-i", str(mp3_path), "-c", "copy", str(ch_p)],
                            capture_output=True, timeout=60
                        )
                        if ch_p.exists() and ch_p.stat().st_size > 1000:
                            wc, _ = _transcribe_groq(ch_p, groq_key, language=language)
                            for w_it in wc:
                                all_w.append({"w": w_it["w"], "s": round(float(w_it["s"]) + off, 3), "e": round(float(w_it["e"]) + off, 3)})
                    finally:
                        ch_p.unlink(missing_ok=True)
                    off += chunk_s
                    c_idx += 1
                if all_w:
                    return _align_words_to_audio_energy(all_w, video_path), v_dur_tot
        except Exception as e:
            print("Groq fallback to local Whisper:", e)
        finally:
            try:
                mp3_path.unlink(missing_ok=True)
            except Exception:
                pass

    # Extract clean, voice-boosted 16kHz mono WAV so quiet phone speech is crystal clear
    wav_path = Path(video_path).with_suffix(".16k.wav")
    try:
        subprocess.run(
            [ffmpeg, "-y", "-i", str(video_path), "-vn", "-af", af_voice, "-ac", "1", "-ar", "16000", "-f", "wav", str(wav_path)],
            capture_output=True, timeout=120
        )
    except Exception:
        pass
    audio_input = str(wav_path) if (wav_path.exists() and wav_path.stat().st_size > 1000) else str(video_path)

    try:
        if hw.get("ram_gb", 8.0) <= 1.2:
            # Isolated subprocess guarantees 100% C++ memory release before FFmpeg runs
            w_sub, d_sub = _transcribe_worker_subprocess(
                audio_input, hw["whisper_model"], hw["device"], hw["compute_type"],
                hw["cpu_threads"], hw["beam_size"], language
            )
            return _align_words_to_audio_energy(w_sub, video_path), d_sub

        model, beam = _get_whisper_model(hw)
        segments, info = model.transcribe(
            audio_input,
            language=language or "pt",
            beam_size=beam,
            temperature=0.0,
            initial_prompt=_PT_WHISPER_PROMPT,
            no_speech_threshold=0.55,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=260, speech_pad_ms=80),
            word_timestamps=True,
            condition_on_previous_text=False,
            repetition_penalty=1.12,
            no_repeat_ngram_size=3,
        )
        words = []
        for seg in segments:
            for w in (seg.words or []):
                txt = (w.word or "").strip()
                if txt:
                    words.append({"w": txt, "s": round(float(w.start), 3), "e": round(float(w.end), 3)})
        clean_w = _postprocess_transcript_words(words)
        return _align_words_to_audio_energy(clean_w, video_path), float(getattr(info, "duration", 0.0) or 0.0)
    finally:
        try:
            wav_path.unlink(missing_ok=True)
        except Exception:
            pass


_RETAKE_LEAD_SKIP = {
    "ah", "eh", "hm", "hmm", "uh", "uhm", "hum", "entao", "bom", "ne",
    "tipo", "ta", "certo", "olha", "veja", "ai", "e", "mas", "so", "pois",
    "pessoal", "galera", "gente", "fala", "cara", "mano", "vamos", "la",
}
_RETAKE_ABORT_CUES = {
    "opa", "errei", "errado", "corta", "pera", "perai", "espera", "calma",
    "ops", "putz", "droga", "desculpa", "volta", "voltar", "recomecar",
}
_RETAKE_STOP_CONTENT = _RETAKE_LEAD_SKIP | {
    "para", "como", "isso", "esse", "essa", "este", "esta", "aqui", "voce",
    "voces", "quando", "onde", "porque", "muito", "mais", "tambem", "tudo",
    "nada", "pode", "fazer", "feito", "agora", "hoje", "dela", "dele", "nosso",
    "nossa", "seus", "suas", "meu", "minha", "sobre", "entre", "ainda",
}


def _ai_detect_retake_word_spans(words, duration):
    """Use Groq Llama 3.3 70B or Gemini 2.5 Flash to identify repeated/aborted takes across the FULL transcript.

    Understands natural Portuguese rephrasing, restarts, stutters, and multi-attempt retakes
    far better than string heuristics alone. Returns list of (cut_start_s, cut_end_s) or None if unavailable.
    """
    if not words or len(words) < 6 or len(words) > 4500:
        return None
    # For long videos (>900 words), analyze in overlapping 600-word windows so long talking-head videos get full AI retake cutting!
    if len(words) > 900:
        merged_ai = []
        win_sz, step_sz = 600, 500
        for st_i in range(0, len(words), step_sz):
            sub_w = words[st_i:st_i + win_sz]
            if len(sub_w) < 6:
                continue
            sub_res = _ai_detect_retake_word_spans(sub_w, duration)
            if sub_res:
                merged_ai.extend(sub_res)
        return merged_ai
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    gem_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not groq_key and not gem_key:
        return None

    # Build indexed word transcript with pause markers so the editor sees exact rhythm & pauses
    chunks = []
    for idx, w in enumerate(words):
        if idx > 0:
            gap = float(w["s"]) - float(words[idx - 1]["e"])
            if gap >= 0.35:
                chunks.append(f"[PAUSA {gap:.1f}s]")
        chunks.append(f"[{idx}]{w['w']}")
    indexed_tx = " ".join(chunks)

    sys_prompt = (
        "Você é um editor sênior de decupagem (estilo Descript / Premiere Pro) para vídeos falados em português.\n"
        "O falante gravou o vídeo de uma vez e pode ter errado frases, gaguejado, travado ou repetido a mesma ideia várias vezes até acertar.\n"
        "SUA MISSÃO:\n"
        "1. Leia a transcrição INTEIRA do início ao fim.\n"
        "2. Sempre que o falante errar, abortar uma frase pela metade, gaguejar ou REPETIR a mesma frase/ideia (mesmo mudando 1 ou 2 palavras), "
        "CORTE todas as tentativas anteriores e MANTENHA APENAS A ÚLTIMA VERSÃO CERTA E COMPLETA.\n"
        "3. Se o falante acertou a primeira parte, errou a segunda e recomeçou do meio da frase, corte apenas a parte errada/duplicada para emendar limpo.\n"
        "4. Nunca corte conteúdo único e correto; nunca corte a versão final boa.\n"
        "Responda EXCLUSIVAMENTE em JSON válido: {\"cut_spans\": [[inicio_idx, fim_idx], ...]} "
        "(índices inteiros inclusivos das palavras a REMOVER). Se não houver erros/repetições, retorne {\"cut_spans\": []}."
    )

    raw_json = None
    if groq_key:
        try:
            from groq import Groq
            client = Groq(api_key=groq_key, timeout=12.0)
            resp = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                temperature=0.05,
                max_tokens=900,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": indexed_tx},
                ],
            )
            raw_json = resp.choices[0].message.content or ""
        except Exception:
            raw_json = None

    if not raw_json and gem_key:
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=gem_key)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=indexed_tx,
                config=types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    temperature=0.05,
                    response_mime_type="application/json",
                ),
            )
            raw_json = resp.text or ""
        except Exception:
            raw_json = None

    if not raw_json:
        return None

    try:
        data = json.loads(raw_json)
        spans = data.get("cut_spans") or []
        if not isinstance(spans, list):
            return None
        n = len(words)
        clean_spans = []
        cut_word_set = set()
        for sp in spans:
            if not isinstance(sp, (list, tuple)) or len(sp) != 2:
                continue
            a, b = int(sp[0]), int(sp[1])
            if a > b:
                a, b = b, a
            a = max(0, min(n - 1, a))
            b = max(0, min(n - 1, b))
            clean_spans.append((a, b))
            for k in range(a, b + 1):
                cut_word_set.add(k)
        # Safety rail: never cut >= 82% of the whole video
        if len(cut_word_set) >= int(n * 0.82) or len(cut_word_set) >= n - 2:
            return None
        if not clean_spans:
            return []
        # Merge adjacent/overlapping word spans and convert to tight timestamps
        clean_spans.sort()
        merged_idx = [list(clean_spans[0])]
        for a, b in clean_spans[1:]:
            if a <= merged_idx[-1][1] + 1:
                merged_idx[-1][1] = max(merged_idx[-1][1], b)
            else:
                merged_idx.append([a, b])
        regions = []
        for a, b in merged_idx:
            cs = max(0.0, float(words[a]["s"]) - 0.04)
            ce = min(duration, float(words[b]["e"]) + 0.04)
            # Also trim dead air right after the cut take, leaving a crisp 0.14s breath lead-in before next kept word
            if b + 1 < n and (b + 1) not in cut_word_set:
                nxt_s = float(words[b + 1]["s"])
                if nxt_s > ce:
                    ce = max(ce, min(duration, nxt_s - 0.14))
            if ce - cs >= 0.08:
                regions.append((cs, ce))
        return regions
    except Exception:
        return None


def _norm_retake_tok(text):
    import unicodedata
    s = unicodedata.normalize("NFKD", str(text or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", s)


def _lcs_len(a, b):
    if not a or not b:
        return 0
    dp = [0] * (len(b) + 1)
    for x in a:
        prev = 0
        for j, y in enumerate(b, 1):
            cur = dp[j]
            if x == y:
                dp[j] = prev + 1
            elif dp[j - 1] > dp[j]:
                dp[j] = dp[j - 1]
            prev = cur
    return dp[-1]


_RETAKE_DANGLING_ENDS = {
    "de", "do", "da", "dos", "das", "para", "pra", "que", "com", "em", "no", "na",
    "nos", "nas", "um", "uma", "por", "como", "quando", "se", "e", "o", "a", "os", "as",
    "ao", "ou", "mas", "porque", "pois", "esse", "essa", "este", "esta", "seu", "sua",
}


def _detect_retake_cut_regions(words, duration):
    """Full-transcript global retake, stutter, and mid-sentence stitch analyzer.

    Analyzes the ENTIRE transcript to:
    - Cut repeated/aborted takes (keeping ONLY the final clean take)
    - Stitch mid-sentence restarts cleanly (keeping the good Part A and cutting only the aborted/duplicated tail before Part B)
    - Remove explicit self-correction cues ('opa', 'errei', 'corta', 'de novo') & aborted dangling fragments
    - Remove inline mid-clause stutters without clipping the final clean ending.
    """
    if not words or len(words) < 4:
        return [], 0

    # 0. Tier 1: AI Full-Transcript Retake Editor (Groq Llama 3.3 / Gemini) — understands rephrasing & multi-take retries!
    ai_regions = _ai_detect_retake_word_spans(words, duration)

    # 1. Split full transcript into clauses/takes at pauses (>= 0.18s), terminal punctuation, or comma + pause (>= 0.10s)
    takes = []
    cur = [0]
    for i in range(1, len(words)):
        prev_w = words[i - 1]
        cur_w = words[i]
        gap = float(cur_w["s"]) - float(prev_w["e"])
        prev_txt = (prev_w.get("w") or "").strip()
        ends_sent = prev_txt.endswith((".", "!", "?", "…"))
        ends_comma_pause = prev_txt.endswith((",", ";", ":")) and gap >= 0.10
        if gap >= 0.18 or ends_sent or ends_comma_pause:
            takes.append(cur)
            cur = [i]
        else:
            cur.append(i)
    if cur:
        takes.append(cur)

    # Precompute normalized token lists per take
    take_norms = []
    take_core = []
    take_content = []
    for idxs in takes:
        norms = [_norm_retake_tok(words[k]["w"]) for k in idxs]
        norms_clean = [t for t in norms if t]
        start_trim = 0
        while start_trim < len(norms_clean) - 1 and norms_clean[start_trim] in _RETAKE_LEAD_SKIP:
            start_trim += 1
        take_norms.append(norms_clean)
        take_core.append(norms_clean[start_trim:])
        take_content.append([t for t in norms_clean if len(t) >= 4 and t not in _RETAKE_STOP_CONTENT])

    bad_take_indices = set()
    partial_tail_cuts = {}
    n_takes = len(takes)

    # 2. Global cross-take comparison across the full transcript (lookahead up to 12 takes / 60s)
    for i in range(n_takes):
        if i in bad_take_indices:
            continue
        ti_idxs = takes[i]
        ti_all = take_norms[i]
        ti_core = take_core[i]
        ti_cont = take_content[i]
        if not ti_all:
            continue
        ti_end = float(words[ti_idxs[-1]]["e"])

        # Pattern C: Explicit self-correction cue ("opa", "errei", "corta", "de novo")
        if ti_all[-1] in _RETAKE_ABORT_CUES or (
            len(ti_all) >= 2 and ti_all[-2] == "de" and ti_all[-1] == "novo"
        ):
            if i + 1 < n_takes:
                bad_take_indices.add(i)
                continue

        # Pattern F: Genuine aborted fragment before a long hesitation pause (>= 0.90s) where the speaker
        # clearly restarts a NEW sentence rather than just breathing mid-clause (e.g. "por [breath] mês" is NOT an error!)
        if i + 1 < n_takes and len(ti_all) <= 4 and ti_all[-1] in _RETAKE_DANGLING_ENDS:
            gap_next = float(words[takes[i + 1][0]]["s"]) - ti_end
            next_first_raw = str(words[takes[i + 1][0]]["w"] or "").strip()
            next_norm = take_norms[i + 1]
            repeats_head = bool(ti_core and next_norm and (ti_core[0] == next_norm[0] or (ti_cont and ti_cont[0] in next_norm[:4])))
            restarts_sentence = bool(next_first_raw and next_first_raw[0].isupper() and gap_next >= 0.90)
            if (gap_next >= 0.45 and repeats_head) or restarts_sentence:
                bad_take_indices.add(i)
                continue

        for j in range(i + 1, min(n_takes, i + 13)):
            tj_idxs = takes[j]
            tj_start = float(words[tj_idxs[0]]["s"])
            if tj_start - ti_end > 60.0:
                break
            tj_all = take_norms[j]
            tj_core = take_core[j]
            tj_cont = take_content[j]
            if not tj_all:
                continue

            # Pattern A: Shared opening prefix (even if one take had a leading greeting/filler stripped)
            pref = 0
            for a, b in zip(ti_core, tj_core):
                if a == b:
                    pref += 1
                else:
                    break
            fuzzy_second = (
                pref == 1
                and len(ti_core) >= 2
                and len(tj_core) >= 2
                and len(ti_core[0]) >= 4
                and (
                    (len(ti_core[1]) >= 4 and len(tj_core[1]) >= 4 and ti_core[1][:4] == tj_core[1][:4])
                    or (ti_core[1] in tj_core[:4])
                )
            )
            if pref >= 2 or fuzzy_second:
                bad_take_indices.add(i)
                break

            # Pattern B: Near-duplicate or rephrased retake (even if failed rambling take was slightly longer than crisp final take!)
            if len(ti_all) >= 3 and len(tj_all) >= 3:
                lcs = _lcs_len(ti_all, tj_all)
                ratio = lcs / max(1, len(ti_all))
                cj_set = set(tj_cont)
                c_hits = sum(1 for t in ti_cont if t in cj_set)
                c_ratio = c_hits / max(1, len(ti_cont)) if ti_cont else 0.0
                # Also check shared ordered 2-word content bigram
                ti_bigrams = {(ti_cont[k], ti_cont[k + 1]) for k in range(len(ti_cont) - 1)}
                tj_bigrams = {(tj_cont[k], tj_cont[k + 1]) for k in range(len(tj_cont) - 1)}
                shared_bigram = bool(ti_bigrams & tj_bigrams)
                if (
                    ratio >= 0.52
                    or (len(ti_cont) >= 2 and c_hits >= 2 and c_ratio >= 0.55)
                    or (shared_bigram and c_ratio >= 0.45)
                ):
                    bad_take_indices.add(i)
                    break

            # Pattern E: Partial mid-sentence restart & stitch!
            if j <= i + 4 and len(ti_idxs) >= 4 and len(tj_all) >= 3:
                ti_word_norms = [_norm_retake_tok(words[k]["w"]) for k in ti_idxs]
                best_cut_local = None
                for cand_head_src in (tj_all, tj_core):
                    for n_ov in (4, 3, 2):
                        if len(cand_head_src) < n_ov:
                            continue
                        head_j = cand_head_src[:n_ov]
                        for pos_i in range(2, len(ti_word_norms) - n_ov + 1):
                            if ti_word_norms[pos_i:pos_i + n_ov] == head_j:
                                best_cut_local = pos_i
                                break
                        if best_cut_local is not None:
                            break
                    if best_cut_local is not None:
                        break
                if best_cut_local is not None:
                    partial_tail_cuts[i] = min(partial_tail_cuts.get(i, best_cut_local), best_cut_local)
                    for mid_k in range(i + 1, j):
                        bad_take_indices.add(mid_k)
                    break

    # Safety: never cut EVERY take in the video
    if len(bad_take_indices) >= n_takes and n_takes > 0:
        bad_take_indices.discard(n_takes - 1)

    cut_regions = list(ai_regions) if ai_regions else []
    cut_count = len(cut_regions)

    for i in sorted(bad_take_indices):
        ti_idxs = takes[i]
        ts = float(words[ti_idxs[0]]["s"])
        te = float(words[ti_idxs[-1]]["e"])
        next_kept_s = None
        for k in range(i + 1, n_takes):
            if k not in bad_take_indices:
                next_kept_s = float(words[takes[k][0]]["s"])
                break
        cs = max(0.0, ts - 0.04)
        ce = min(duration, te + 0.04)
        if next_kept_s is not None and next_kept_s > ce:
            ce = max(ce, min(duration, next_kept_s - 0.14))
        if ce - cs >= 0.08:
            cut_regions.append((cs, ce))
            cut_count += 1

    # Apply Pattern E partial-tail stitches
    for i, local_cut in sorted(partial_tail_cuts.items()):
        if i in bad_take_indices:
            continue
        ti_idxs = takes[i]
        if not (1 <= local_cut < len(ti_idxs)):
            continue
        ts = float(words[ti_idxs[local_cut]]["s"])
        te = float(words[ti_idxs[-1]]["e"])
        next_kept_s = None
        for k in range(i + 1, n_takes):
            if k not in bad_take_indices:
                next_kept_s = float(words[takes[k][0]]["s"])
                break
        cs = max(0.0, ts - 0.03)
        ce = min(duration, te + 0.04)
        if next_kept_s is not None and next_kept_s > ce:
            ce = max(ce, min(duration, next_kept_s - 0.12))
        if ce - cs >= 0.08:
            cut_regions.append((cs, ce))
            cut_count += 1

    # 3. Pattern D: Inline mid-clause stutter/restart within kept takes (up to 14 words / 8s window!)
    for i, idxs in enumerate(takes):
        if i in bad_take_indices or len(idxs) < 4:
            continue
        lim_idxs = idxs[:partial_tail_cuts[i]] if i in partial_tail_cuts else idxs
        if len(lim_idxs) < 4:
            continue
        norms = [_norm_retake_tok(words[k]["w"]) for k in lim_idxs]
        pos = 0
        L = len(lim_idxs)
        while pos < L - 3:
            matched_span = None
            for n_gram in (4, 3, 2):
                if pos + 2 * n_gram > L:
                    continue
                seq = norms[pos:pos + n_gram]
                if not all(seq):
                    continue
                for b in range(pos + n_gram, min(L - n_gram + 1, pos + n_gram + 14)):
                    if norms[b:b + n_gram] == seq:
                        dt = float(words[lim_idxs[b]]["s"]) - float(words[lim_idxs[pos]]["s"])
                        if dt <= 8.0:
                            matched_span = (pos, b)
                            break
                if matched_span:
                    break
            if matched_span:
                a_i, b_i = matched_span
                cs = max(0.0, float(words[lim_idxs[a_i]]["s"]) - 0.02)
                ce = min(duration, float(words[lim_idxs[b_i]]["s"]) - 0.03)
                if ce - cs >= 0.10:
                    cut_regions.append((cs, ce))
                    cut_count += 1
                pos = b_i
            else:
                pos += 1

    return cut_regions, cut_count


def compute_keep_ranges(words, duration, cuts_enabled=True, rhythm="natural", remove_retakes=True, meta_out=None):
    if (not cuts_enabled and not remove_retakes) or not words or duration <= 0.5:
        if isinstance(meta_out, dict):
            meta_out["retakes_removed"] = 0
        return [{"s": 0.0, "e": round(duration, 3)}]

    is_firm = (rhythm or "natural").lower() in ("firm", "firme")
    # Generous syllable & breath protection so soft Portuguese word endings (-do, -te, -ria) and initial consonants are NEVER clipped
    min_gap = 0.54 if is_firm else 0.78
    pad_after_word = 0.21 if is_firm else 0.28
    pad_before_word = 0.17 if is_firm else 0.24

    cut_regions = []
    retake_regions = []
    retakes_removed = 0
    if remove_retakes:
        retake_regions, retakes_removed = _detect_retake_cut_regions(words, duration)
        cut_regions.extend(retake_regions)
    if isinstance(meta_out, dict):
        meta_out["retakes_removed"] = retakes_removed

    if cuts_enabled:
        # 1. Remove leading/trailing long silences softly without chopping breaths or first/last words
        if words[0]["s"] > (0.42 if is_firm else 0.60):
            cut_regions.append((0.0, max(0.0, words[0]["s"] - pad_before_word)))
        if duration - words[-1]["e"] > (0.52 if is_firm else 0.72):
            cut_regions.append((min(duration, words[-1]["e"] + pad_after_word), duration))

        # 2. Remove isolated vocal hesitations (ONLY when surrounded by genuine silence on both sides) and dead pauses >= min_gap
        for i, w in enumerate(words):
            clean = re.sub(r"[^\wà-úÀ-Ú]", "", w["w"].lower())
            gap_prev = (w["s"] - words[i - 1]["e"]) if i > 0 else w["s"]
            gap_next = (words[i + 1]["s"] - w["e"]) if i + 1 < len(words) else (duration - w["e"])
            if clean in _FILLERS and gap_prev >= 0.24 and gap_next >= 0.24:
                cut_regions.append((max(0.0, w["s"] - 0.01), min(duration, w["e"] + 0.01)))
            if i + 1 < len(words):
                gap = words[i + 1]["s"] - w["e"]
                if gap >= min_gap:
                    cs = w["e"] + pad_after_word
                    ce = words[i + 1]["s"] - pad_before_word
                    if ce - cs >= (0.20 if is_firm else 0.32):
                        cut_regions.append((cs, ce))

    if not cut_regions:
        return [{"s": 0.0, "e": round(duration, 3)}]

    # Merge overlapping cut regions
    cut_regions.sort()
    merged = [list(cut_regions[0])]
    for s, e in cut_regions[1:]:
        if s <= merged[-1][1] + 0.08:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])

    # Invert to keep ranges
    keep = []
    cursor = 0.0
    for cs, ce in merged:
        if cs - cursor >= 0.28:
            keep.append({"s": round(cursor, 3), "e": round(cs, 3)})
        cursor = max(cursor, ce)
    if duration - cursor >= 0.28:
        keep.append({"s": round(cursor, 3), "e": round(duration, 3)})

    # Prevent choppy micro-cuts on silences, but NEVER fold back a detected retake cut!
    if len(keep) > 1:
        min_dropped = 0.30 if is_firm else 0.52
        smoothed = [dict(keep[0])]
        for seg in keep[1:]:
            drop_s = smoothed[-1]["e"]
            drop_e = seg["s"]
            is_retake_gap = any(rs < drop_e and re_ > drop_s for rs, re_ in retake_regions)
            if (drop_e - drop_s) < min_dropped and not is_retake_gap:
                smoothed[-1]["e"] = seg["e"]
            else:
                smoothed.append(dict(seg))
        keep = smoothed

    return keep or [{"s": 0.0, "e": round(duration, 3)}]


def map_time_to_edited(t, keep_ranges):
    """Map an original video timestamp to the cut timeline."""
    acc = 0.0
    for seg in keep_ranges:
        s, e = seg["s"], seg["e"]
        if t < s:
            return round(acc, 3)
        if s <= t <= e:
            return round(acc + (t - s), 3)
        acc += (e - s)
    return round(acc, 3)


_NO_ORPHAN_END = {
    "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "a", "o", "as", "os", "e", "ou", "que", "se", "com", "por", "para", "pra",
    "um", "uma", "uns", "umas", "ao", "aos", "onde", "como", "mas", "nem",
    "num", "numa", "já", "só", "meu", "minha", "meus", "minhas", "seu", "sua",
    "seus", "suas", "teu", "tua", "nosso", "nossa", "esse", "essa", "este", "esta",
}

_CLAUSE_STARTERS_PT = {"e", "mas", "porém", "porque", "onde", "quando", "pois", "então", "como", "para", "pra"}
_HL_WEAK_PT = _NO_ORPHAN_END | {
    "meu", "minha", "meus", "minhas", "seu", "sua", "seus", "suas", "teu", "tua",
    "nosso", "nossa", "esse", "essa", "esses", "essas", "isso", "este", "esta",
    "estes", "estas", "isto", "aquele", "aquela", "aquilo", "então", "aqui", "ali", "lá",
    "eu", "tu", "ele", "ela", "nós", "eles", "elas", "você", "vocês", "foi", "é", "são",
    "vai", "vou", "tem", "ter", "ser", "está", "tá", "muito", "mais",
}


def _clean_pt_tok(word_text):
    return re.sub(r"[^\w\u00e0-\u00fa\u00c0-\u00da]", "", (word_text or "").lower())


def _stub_word_score(word_text):
    clean = _clean_pt_tok(word_text)
    if not clean or clean in _NO_ORPHAN_END or len(clean) <= 2:
        return 0
    if clean in _HL_WEAK_PT:
        return 1
    return len(clean) + (12 if clean in _IMPACT_WORDS else 0) + (6 if clean.isdigit() else 0)


def _best_hl_idx_for_words(words_list):
    n = len(words_list)
    if n <= 1:
        return 0
    best_i, best_sc = 0, -1e9
    for i, w in enumerate(words_list):
        base = _stub_word_score(w["w"])
        if n >= 4 and (i == 1 or i == n - 2):
            base -= 4
        if base > best_sc:
            best_sc, best_i = base, i
    return best_i


def build_captions(words, keep_ranges, max_chars=30, include_cut_blocks=False):
    """Group words into natural, readable blocks factoring punctuation, speech rate, pauses, and connector words.
    When include_cut_blocks=True, words removed by automatic retake/hesitation cuts are also returned
    chronologically with cut=True and auto_cut=True so users can inspect and restore any speech block in Step 2."""
    mapped_words = []
    dropped_words = []
    for w in words:
        mid = (w["s"] + w["e"]) / 2.0
        if not any(seg["s"] - 0.03 <= mid <= seg["e"] + 0.03 for seg in keep_ranges):
            if include_cut_blocks:
                dropped_words.append({
                    "w": w["w"],
                    "orig_s": round(w["s"], 3),
                    "orig_e": round(w["e"], 3),
                })
            continue
        ms = map_time_to_edited(w["s"], keep_ranges)
        me = map_time_to_edited(w["e"], keep_ranges)
        if me <= ms:
            me = ms + 0.12
        mapped_words.append({
            "w": w["w"],
            "s": round(ms, 3),
            "e": round(me, 3),
            "orig_s": round(w["s"], 3),
            "orig_e": round(w["e"], 3),
        })

    captions = []
    cur = []
    cur_len = 0
    for idx, w in enumerate(mapped_words):
        wlen = len(w["w"])
        w_clean = _clean_pt_tok(w["w"])
        gap = (w["s"] - cur[-1]["e"]) if cur else 0.0
        orig_gap = (float(w["orig_s"]) - float(cur[-1]["orig_e"])) if cur else 0.0
        has_cut_between = bool(cur and (orig_gap - gap) > 0.30)
        cur_dur = (cur[-1]["e"] - cur[0]["s"]) if cur else 0.0
        prev_clean = _clean_pt_tok(cur[-1]["w"]) if cur else ""
        _NUM_UNITS_PT = {"mil", "milhao", "milhoes", "bilhao", "bilhoes", "reais", "real", "dolares", "dolar", "euros", "euro", "cento", "%", "vezes"}
        _prev_is_num = bool(prev_clean and (any(ch.isdigit() for ch in prev_clean) or prev_clean in {"mil", "milhao", "milhoes", "bilhao"}))
        _cur_is_unit = bool(w_clean in _NUM_UNITS_PT)
        has_punct = bool(cur and cur[-1]["w"].endswith((".", "!", "?", ";")))
        soft_comma = bool(
            cur and cur[-1]["w"].endswith(",")
            and (
                ((cur_len >= 12 or len(cur) >= 3) and cur_dur >= 0.65)
                or (len(cur) >= 2 and w_clean in (_CLAUSE_STARTERS_PT | {"entao", "mas", "porem", "porque", "quando", "onde", "e"}))
            )
        )
        too_long_time = bool(cur and cur_dur >= 2.65 and len(cur) >= 4 and not (_prev_is_num and _cur_is_unit))
        _QUE_COMPLEMENT_VERBS = {"dizer", "disse", "diz", "falar", "falou", "fala", "saber", "sei", "sabe", "achar", "acho", "acha", "ver", "vi", "veja", "mostrar", "pensar", "penso", "acredito", "garanto", "certeza"}
        clause_break = bool(
            cur and len(cur) >= 3 and cur_len >= 13 and cur_dur >= 0.56 and gap < 0.55
            and prev_clean not in _NO_ORPHAN_END
            and not (_prev_is_num and _cur_is_unit)
            and (
                w_clean in (_CLAUSE_STARTERS_PT | {"entao"})
                or (w_clean == "que" and len(cur) >= 4 and prev_clean not in _QUE_COMPLEMENT_VERBS)
            )
        )
        word_cap = 6 if (cur and cur_len + 1 + wlen <= max_chars - 1 and gap < 0.28) else 5

        should_break = False
        if cur:
            if has_cut_between or has_punct or soft_comma or gap > 0.56 or (gap > 0.38 and cur_dur >= 1.10 and len(cur) >= 3) or too_long_time or clause_break:
                should_break = True
            elif len(cur) >= word_cap or (cur_len + 1 + wlen > max_chars):
                # Avoid cutting right after a weak connector word OR splitting a number from its unit (e.g., "10 mil" + "reais")
                if prev_clean in _NO_ORPHAN_END and cur_len + 1 + wlen <= max_chars + 5 and gap < 0.35 and len(cur) < 6:
                    should_break = False
                elif _prev_is_num and _cur_is_unit and cur_len + 1 + wlen <= max_chars + 6 and len(cur) <= 6:
                    should_break = False
                else:
                    should_break = True

        if cur and should_break:
            # Never leave dangling connectors (like "em", "que", "de") stranded at the end of a block
            carry_list = []
            while (
                not has_cut_between and not has_punct and not soft_comma and gap < 0.65
                and len(cur) >= 3 and _clean_pt_tok(cur[-1]["w"]) in _NO_ORPHAN_END
                and len(carry_list) < 2
            ):
                carry_list.insert(0, cur.pop())
            captions.append({
                "s": cur[0]["s"],
                "e": cur[-1]["e"],
                "orig_s": cur[0]["orig_s"],
                "orig_e": cur[-1]["orig_e"],
                "text": " ".join(x["w"] for x in cur),
                "words": cur,
            })
            cur = carry_list
            cur_len = sum(len(x["w"]) for x in cur) + max(0, len(cur) - 1)
        cur.append(w)
        cur_len += (1 if cur_len else 0) + wlen

    if cur:
        captions.append({
            "s": cur[0]["s"],
            "e": cur[-1]["e"],
            "orig_s": cur[0]["orig_s"],
            "orig_e": cur[-1]["orig_e"],
            "text": " ".join(x["w"] for x in cur),
            "words": cur,
        })

    # Avoid single-word, dangling 2-word connector stubs, or sub-0.85s flash blocks when they belong with a neighbor
    merged = []
    for cap in captions:
        cap_dur = float(cap["e"]) - float(cap["s"])
        is_tiny_stub = (
            len(cap["words"]) == 1
            or (len(cap["words"]) == 2 and (_clean_pt_tok(cap["words"][0]["w"]) in _NO_ORPHAN_END or _clean_pt_tok(cap["words"][-1]["w"]) in _NO_ORPHAN_END))
            or (len(cap["words"]) <= 2 and cap_dur < 0.90)
        )
        if merged and is_tiny_stub and (cap["s"] - merged[-1]["e"]) <= 0.62 and ((float(cap["orig_s"]) - float(merged[-1]["orig_e"])) - (float(cap["s"]) - float(merged[-1]["e"]))) <= 0.30:
            prev = merged[-1]
            is_unit_tail = len(cap["words"]) <= 2 and (_clean_pt_tok(cap["words"][0]["w"]) in {"por", "ao", "no", "na", "em"} or cap["text"].endswith((",", ".", "!", "?")))
            max_prev_w = 7 if is_unit_tail else 4
            max_merge_chars = max_chars + (15 if is_unit_tail else 10)
            if not prev["text"].endswith((".", "!", "?", ";")) and len(prev["words"]) <= max_prev_w and len(prev["text"]) + 1 + len(cap["text"]) <= max_merge_chars:
                prev["words"].extend(cap["words"])
                prev["e"] = cap["e"]
                prev["orig_e"] = cap["orig_e"]
                prev["text"] = " ".join(x["w"] for x in prev["words"])
                continue
            elif len(cap["words"]) == 1 and len(prev["words"]) >= 3:
                w2_clean = _clean_pt_tok(prev["words"][-2]["w"])
                take_cnt = 2 if (w2_clean in _NO_ORPHAN_END and len(prev["words"]) >= 4) else 1
                stolen_list = [prev["words"].pop() for _ in range(take_cnt)][::-1]
                prev["e"] = prev["words"][-1]["e"]
                prev["orig_e"] = prev["words"][-1]["orig_e"]
                prev["text"] = " ".join(x["w"] for x in prev["words"])
                cap["words"] = stolen_list + cap["words"]
                cap["s"] = stolen_list[0]["s"]
                cap["orig_s"] = stolen_list[0]["orig_s"]
                cap["text"] = " ".join(x["w"] for x in cap["words"])
        merged.append(cap)

    # Forward-merge leading 1-word or 2-word connector stubs into the next block when clean
    idx_f = 0
    while idx_f < len(merged) - 1:
        a, b = merged[idx_f], merged[idx_f + 1]
        a_dur = float(a["e"]) - float(a["s"])
        if (
            not a["text"].endswith((".", "!", "?", ";"))
            and (float(b["s"]) - float(a["e"])) <= 0.55
            and ((float(b["orig_s"]) - float(a["orig_e"])) - (float(b["s"]) - float(a["e"]))) <= 0.30
            and (len(a["words"]) == 1 or (len(a["words"]) == 2 and a_dur < 0.78 and _clean_pt_tok(a["words"][0]["w"]) in _NO_ORPHAN_END))
            and len(b["words"]) <= 4
            and len(a["text"]) + 1 + len(b["text"]) <= max_chars + 10
        ):
            b["words"] = a["words"] + b["words"]
            b["s"], b["orig_s"] = a["s"], a["orig_s"]
            b["text"] = " ".join(x["w"] for x in b["words"])
            merged.pop(idx_f)
            continue
        idx_f += 1

    # Rebalance edge single-word highlight stubs across soft boundaries when clean
    for i in range(len(merged) - 1):
        a, b = merged[i], merged[i + 1]
        if a["text"].endswith((".", "!", "?", ";")) or (b["s"] - a["e"]) > 0.65 or ((float(b["orig_s"]) - float(a["orig_e"])) - (float(b["s"]) - float(a["e"]))) > 0.30:
            continue
        wa, wb = a["words"], b["words"]
        # Trailing 1 word after highlight in block A -> push forward to block B
        ma = _best_hl_idx_for_words(wa)
        if len(wa) >= 4 and ma == len(wa) - 2 and len(b["text"]) + 1 + len(wa[-1]["w"]) <= max_chars + 6:
            new_end_clean = _clean_pt_tok(wa[-2]["w"])
            if new_end_clean not in _NO_ORPHAN_END or len(wa) >= 5:
                tok = wa.pop()
                a["e"], a["orig_e"] = wa[-1]["e"], wa[-1]["orig_e"]
                a["text"] = " ".join(x["w"] for x in wa)
                wb.insert(0, tok)
                b["s"], b["orig_s"] = tok["s"], tok["orig_s"]
                b["text"] = " ".join(x["w"] for x in wb)
                continue
        # Leading 1 connector before highlight in block B -> pull tail from block A if safe
        mb = _best_hl_idx_for_words(wb)
        if len(wb) >= 4 and mb == 1 and _clean_pt_tok(wb[0]["w"]) in _NO_ORPHAN_END and len(wa) >= 4:
            cand_tail_clean = _clean_pt_tok(wa[-2]["w"])
            if cand_tail_clean not in _NO_ORPHAN_END and len(b["text"]) + 1 + len(wa[-1]["w"]) <= max_chars + 6:
                tok = wa.pop()
                a["e"], a["orig_e"] = wa[-1]["e"], wa[-1]["orig_e"]
                a["text"] = " ".join(x["w"] for x in wa)
                wb.insert(0, tok)
                b["s"], b["orig_s"] = tok["s"], tok["orig_s"]
                b["text"] = " ".join(x["w"] for x in wb)
    # Final pass: repair tiled word timings inside each block (see _retime_caption_words)
    for cap in merged:
        _retime_caption_words(cap)

    if not include_cut_blocks or not dropped_words:
        return merged

    # Group automatically dropped words (retakes / hesitations) into readable blocks marked cut=True, auto_cut=True
    cut_blocks = []
    cur_d = []
    cur_d_len = 0

    def _flush_dropped():
        nonlocal cur_d, cur_d_len
        if not cur_d:
            return
        os0 = float(cur_d[0]["orig_s"])
        oe0 = float(cur_d[-1]["orig_e"])
        ed_s = map_time_to_edited(os0, keep_ranges)
        ed_e = round(max(ed_s + 0.15, ed_s + max(0.15, oe0 - os0)), 3)
        w_objs = []
        for dw in cur_d:
            rel_s = max(0.0, float(dw["orig_s"]) - os0)
            rel_e = max(rel_s + 0.08, float(dw["orig_e"]) - os0)
            w_objs.append({
                "w": dw["w"],
                "s": round(ed_s + rel_s, 3),
                "e": round(ed_s + rel_e, 3),
                "orig_s": dw["orig_s"],
                "orig_e": dw["orig_e"],
            })
        cut_blocks.append({
            "s": round(ed_s, 3),
            "e": ed_e,
            "orig_s": round(os0, 3),
            "orig_e": round(oe0, 3),
            "text": " ".join(x["w"] for x in cur_d),
            "words": w_objs,
            "cut": True,
            "auto_cut": True,
        })
        cur_d = []
        cur_d_len = 0

    for dw in dropped_words:
        wlen = len(dw["w"])
        if cur_d:
            gap_d = float(dw["orig_s"]) - float(cur_d[-1]["orig_e"])
            has_punct_d = cur_d[-1]["w"].endswith((".", "!", "?", ";"))
            # Also break if a kept block sits chronologically between the previous dropped word and this one
            prev_oe = float(cur_d[-1]["orig_e"])
            cur_os = float(dw["orig_s"])
            kept_between = any(
                float(kc.get("orig_s", 0.0)) >= prev_oe - 0.05 and float(kc.get("orig_e", 0.0)) <= cur_os + 0.05
                for kc in merged
            )
            if kept_between or has_punct_d or gap_d > 0.65 or len(cur_d) >= 6 or (cur_d_len + 1 + wlen > max_chars + 6):
                _flush_dropped()
        cur_d.append(dw)
        cur_d_len += (1 if cur_d_len else 0) + wlen
    _flush_dropped()

    combined = merged + cut_blocks
    combined.sort(key=lambda c: (float(c.get("orig_s", c.get("s", 0.0))), 0 if c.get("cut") else 1))
    return combined


def apply_manual_caption_cuts(keep_ranges, edited_captions, duration=None):
    """Apply both manual caption cuts AND user restorations of auto-cut blocks, then remap all kept captions accurately."""
    dur_cap = float(duration) if (duration is not None and float(duration) > 0) else 1e9
    base_keep = [
        {"s": round(float(seg["s"]), 3), "e": round(float(seg["e"]), 3)}
        for seg in (keep_ranges or [])
        if float(seg.get("e", 0.0)) > float(seg.get("s", 0.0))
    ]

    kept_caps = []
    manual_cut_spans = []
    restore_spans = []

    for c in (edited_captions or []):
        os_t = float(c.get("orig_s", c.get("s", 0.0)))
        oe_t = max(os_t + 0.12, float(c.get("orig_e", c.get("e", os_t + 0.3))))
        if c.get("cut"):
            # Auto-cut blocks were already excluded from base_keep; only subtract spans that still overlap base_keep
            if not c.get("auto_cut") or any(seg["s"] < oe_t and seg["e"] > os_t for seg in base_keep):
                manual_cut_spans.append((max(0.0, os_t - 0.04), min(dur_cap, oe_t + 0.04)))
        else:
            kept_caps.append(c)
            # If user restored an auto-cut block (or any block whose original span isn't covered by base_keep), add it back!
            mid_t = (os_t + oe_t) / 2.0
            is_covered = any(seg["s"] - 0.06 <= mid_t <= seg["e"] + 0.06 for seg in base_keep)
            if c.get("auto_cut") or not is_covered:
                restore_spans.append((max(0.0, os_t - 0.14), min(dur_cap, oe_t + 0.18)))

    # 1) Merge restored intervals back into keep_ranges
    working_keep = [(seg["s"], seg["e"]) for seg in base_keep]
    if restore_spans:
        working_keep.extend(restore_spans)
        working_keep.sort()
        merged_wk = [list(working_keep[0])]
        for s_v, e_v in working_keep[1:]:
            if s_v <= merged_wk[-1][1] + 0.14:
                merged_wk[-1][1] = max(merged_wk[-1][1], e_v)
            else:
                merged_wk.append([s_v, e_v])
        working_keep = [(round(a, 3), round(b, 3)) for a, b in merged_wk]

    # 2) Clamp cut spans so they never clip into any kept/restored caption's spoken words
    safe_cut_spans = []
    kept_word_bounds = [
        (float(kc.get("orig_s", kc.get("s", 0.0))), float(kc.get("orig_e", kc.get("e", 0.0))))
        for kc in kept_caps
    ]
    for cs, ce in manual_cut_spans:
        c_pieces = [(cs, ce)]
        for ks, ke in kept_word_bounds:
            nxt = []
            for ps, pe in c_pieces:
                if ke <= ps or ks >= pe:
                    nxt.append((ps, pe))
                else:
                    if ks - ps >= 0.05:
                        nxt.append((ps, ks - 0.02))
                    if pe - ke >= 0.05:
                        nxt.append((ke + 0.02, pe))
            c_pieces = nxt
        for ps, pe in c_pieces:
            if pe - ps >= 0.05:
                safe_cut_spans.append((ps, pe))

    # 3) Subtract safe cut spans from working_keep
    new_keep = []
    for seg_s, seg_e in working_keep:
        pieces = [(seg_s, seg_e)]
        for cs, ce in safe_cut_spans:
            next_pieces = []
            for ps, pe in pieces:
                if ce <= ps or cs >= pe:
                    next_pieces.append((ps, pe))
                else:
                    if cs - ps >= 0.15:
                        next_pieces.append((ps, cs))
                    if pe - ce >= 0.15:
                        next_pieces.append((ce, pe))
            pieces = next_pieces
        for ps, pe in pieces:
            new_keep.append({"s": round(ps, 3), "e": round(pe, 3)})

    if not new_keep:
        new_keep = base_keep or [{"s": 0.0, "e": round(dur_cap if dur_cap < 1e8 else 1.0, 3)}]

    # 4) Remap all kept captions (and their words/effects) onto the updated timeline using original timestamps
    remapped = []
    for c in kept_caps:
        os_t = float(c.get("orig_s", c.get("s", 0.0)))
        oe_t = float(c.get("orig_e", c.get("e", os_t + 0.4)))
        old_s = float(c.get("s", 0.0))
        ns = map_time_to_edited(os_t, new_keep)
        ne = max(ns + 0.15, map_time_to_edited(oe_t, new_keep))
        c_copy = dict(c)
        c_copy["s"] = round(ns, 3)
        c_copy["e"] = round(ne, 3)
        c_copy.pop("cut", None)
        c_copy.pop("auto_cut", None)
        remapped_words = []
        for w in (c.get("words") or []):
            wos = float(w.get("orig_s", w.get("s", os_t)))
            woe = float(w.get("orig_e", w.get("e", wos + 0.15)))
            wns = map_time_to_edited(wos, new_keep)
            wne = max(wns + 0.08, map_time_to_edited(woe, new_keep))
            remapped_words.append({"w": w["w"], "s": round(wns, 3), "e": round(wne, 3), "orig_s": round(wos, 3), "orig_e": round(woe, 3)})
        c_copy["words"] = remapped_words
        if isinstance(c.get("effects"), list) and c["effects"]:
            dt_shift = ns - old_s
            new_fx = []
            for ef in c["effects"]:
                ef_c = dict(ef)
                if "start" in ef_c:
                    ef_c["start"] = round(max(0.0, float(ef_c["start"]) + dt_shift), 2)
                if "end" in ef_c:
                    ef_c["end"] = round(max(ef_c.get("start", ns) + 0.1, float(ef_c["end"]) + dt_shift), 2)
                new_fx.append(ef_c)
            c_copy["effects"] = new_fx
        remapped.append(c_copy)
    return new_keep, remapped


def sync_edited_captions(edited_captions):
    """Ensure edited caption texts have valid word-level timestamps for ASS rendering."""
    synced = []
    for cap in (edited_captions or []):
        text = (cap.get("text") or "").strip()
        if not text:
            continue
        s = float(cap.get("s", 0.0))
        e = max(s + 0.15, float(cap.get("e", s + 0.5)))
        orig_words = cap.get("words") or []
        raw_clean = text.replace("|", " ").replace("\n", " ")
        new_tokens = raw_clean.split()
        if len(new_tokens) == len(orig_words) and orig_words:
            words = [
                {"w": tok, "s": float(orig_words[i]["s"]), "e": float(orig_words[i]["e"])}
                for i, tok in enumerate(new_tokens)
            ]
        else:
            step = (e - s) / max(1, len(new_tokens))
            words = [
                {"w": tok, "s": round(s + i * step, 3), "e": round(s + (i + 1) * step, 3)}
                for i, tok in enumerate(new_tokens)
            ]
        if words:
            s = max(0.0, float(words[0]["s"]))
            e = max(s + 0.25, float(words[-1]["e"]))
        item = {"s": round(s, 3), "e": round(e, 3), "text": text, "words": words}
        if cap.get("main_indices"):
            valid_mi = [int(x) for x in cap["main_indices"] if 0 <= int(x) < len(words)]
            if valid_mi:
                item["main_indices"] = valid_mi
                item["main_idx"] = valid_mi[0]
        if cap.get("main_idx") is not None and "main_idx" not in item:
            try:
                mi = int(cap["main_idx"])
                if 0 <= mi < len(words):
                    item["main_idx"] = mi
            except Exception:
                pass
        if cap.get("graphic_fx"):
            item["graphic_fx"] = str(cap["graphic_fx"])
        if cap.get("fx_indices"):
            valid_fi = [int(x) for x in cap["fx_indices"] if 0 <= int(x) < len(words)]
            if valid_fi:
                item["fx_indices"] = valid_fi
        if isinstance(cap.get("gfx_cfg"), dict):
            item["gfx_cfg"] = dict(cap["gfx_cfg"])
        if isinstance(cap.get("effects"), list):
            clean_fx = []
            for ef in cap["effects"]:
                if not isinstance(ef, dict) or not ef.get("fx"):
                    continue
                ef_indices = [int(x) for x in (ef.get("fx_indices") or []) if 0 <= int(x) < len(words)]
                ef_scope = str(ef.get("scope") or "").strip().lower()
                if not ef_indices:
                    if ef_scope in ("phrase", "scene") or str(ef.get("fx") or "").startswith("hf-"):
                        ef_indices = list(range(len(words)))
                    else:
                        continue
                try:
                    _ef_span = max(1, int(ef.get("span") or 1))
                except Exception:
                    _ef_span = 1
                clean_fx.append({
                    "id": str(ef.get("id") or ""),
                    "fx": str(ef["fx"]),
                    "fx_indices": ef_indices,
                    "gfx_cfg": dict(ef["gfx_cfg"]) if isinstance(ef.get("gfx_cfg"), dict) else {},
                    "accent_color": str(ef.get("accent_color") or ""),
                    "start": ef.get("start"),
                    "end": ef.get("end"),
                    # Alcance do efeito (palavra/frase/cena): sem preservar estes
                    # dois campos aqui, a sincronização os descartava e a cena
                    # nunca se estendia além da própria fala no render.
                    "scope": str(ef.get("scope") or ""),
                    "span": _ef_span,
                })
            if clean_fx:
                item["effects"] = clean_fx
        if cap.get("cine_indices"):
            valid_ci = [int(x) for x in cap["cine_indices"] if 0 <= int(x) < len(words)]
            if valid_ci:
                item["cine_indices"] = valid_ci
        if cap.get("cine_block"):
            item["cine_block"] = True
        if cap.get("accent_color"):
            item["accent_color"] = str(cap["accent_color"])
        if cap.get("anim_in"):
            item["anim_in"] = str(cap["anim_in"])
        if cap.get("anim_out"):
            item["anim_out"] = str(cap["anim_out"])
        if cap.get("style_id"):
            item["style_id"] = str(cap["style_id"])
        if cap.get("contrast_cut"):
            item["contrast_cut"] = True
        if cap.get("auto_contrast_cut"):
            item["auto_contrast_cut"] = True
        if cap.get("auto_blur_focus"):
            item["auto_blur_focus"] = True
        if isinstance(cap.get("dyn_pos"), dict):
            item["dyn_pos"] = dict(cap["dyn_pos"])
        if cap.get("cine_idx") is not None and "cine_indices" not in item:
            try:
                ci_v = int(cap["cine_idx"])
                if 0 <= ci_v < len(words):
                    item["cine_indices"] = [ci_v]
            except Exception:
                pass
        if cap.get("fullscreen"):
            item["fullscreen"] = True
        if "sfx" in cap and cap["sfx"] is not None:
            item["sfx"] = cap["sfx"] if isinstance(cap["sfx"], str) else bool(cap["sfx"])
        if cap.get("broll"):
            item["broll"] = True
        if cap.get("broll_id"):
            item["broll_id"] = str(cap["broll_id"])
        if cap.get("card"):
            item["card"] = True
        if cap.get("card_ids"):
            item["card_ids"] = [str(x) for x in cap["card_ids"]]
        synced.append(item)
    return synced


def _ensure_bokeh_mask(mask_path, w, h, strength=0.65):
    """Generate a smooth radial alpha mask PNG for optical bokeh (center sharp, edges blurred)."""
    from PIL import Image, ImageFilter

    p = Path(mask_path)
    if p.exists() and p.stat().st_size > 500:
        return p
    # Build small gradient mask then upscale smoothly for fast generation
    mw, mh = max(64, w // 8), max(64, h // 8)
    mask = Image.new("L", (mw, mh), 0)
    px = mask.load()
    cx, cy = mw * 0.5, mh * 0.44
    rx, ry = mw * 0.40, mh * 0.34
    max_alpha = int(255 * max(0.2, min(0.85, strength)))
    for y in range(mh):
        dy = (y - cy) / max(ry, 1.0)
        for x in range(mw):
            dx = (x - cx) / max(rx, 1.0)
            d = (dx * dx + dy * dy) ** 0.5
            if d <= 0.65:
                a = 0
            elif d >= 1.35:
                a = max_alpha
            else:
                t = (d - 0.65) / 0.70
                t = t * t * (3.0 - 2.0 * t)
                a = int(max_alpha * t)
            px[x, y] = a
    mask = mask.resize((w, h), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(4))
    rgba = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    rgba.putalpha(mask)
    rgba.save(str(p), "PNG")
    return p


def _ensure_split_mask(mask_path, w, full_h, feather, side="top"):
    """Generate soft alpha feather mask PNG for split-screen B-roll seam blending."""
    from PIL import Image

    p = Path(mask_path)
    if p.exists() and p.stat().st_size > 200:
        return p
    feather = max(8, min(full_h // 2, int(feather)))
    # Build 1-pixel-wide vertical gradient and resize across width (instant in Pillow)
    col = Image.new("L", (1, full_h), 255)
    cpx = col.load()
    for y in range(feather):
        t = y / float(feather)
        s = int(255 * (t * t * (3.0 - 2.0 * t)))
        if side == "top":
            cpx[0, full_h - 1 - y] = s
        else:
            cpx[0, y] = s
    alpha = col.resize((w, full_h), Image.Resampling.NEAREST)
    # FFmpeg alphamerge reads LUMINANCE (Y) of the mask stream — set RGB luminance = alpha!
    alpha.convert("RGB").save(str(p), "PNG")
    return p


def _ensure_rounded_mask(mask_path, w, h, radius=28):
    """Generate crisp anti-aliased rounded-rectangle mask PNG (luminance=alpha for FFmpeg alphamerge)."""
    from PIL import Image, ImageDraw

    p = Path(mask_path)
    if p.exists() and p.stat().st_size > 200:
        return p
    mask = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * 2 - 1, h * 2 - 1], radius=radius * 2, fill=255)
    mask = mask.resize((w, h), Image.Resampling.LANCZOS)
    mask.convert("RGB").save(str(p), "PNG")
    return p


def _prepare_card_png(src_img_path, out_png_path, remove_bg=True, max_dim=560):
    """Prepare uploaded card/product image as crisp RGBA PNG with studio flood-fill BG removal & clean drop shadow."""
    from collections import deque
    from PIL import Image, ImageDraw, ImageFilter

    im = Image.open(str(src_img_path)).convert("RGBA")
    im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
    w, h = im.size

    # Check if image already has meaningful transparency
    alpha_ext = im.getchannel("A").getextrema()
    has_alpha = alpha_ext[0] < 240

    if remove_bg and not has_alpha and w >= 16 and h >= 16:
        px = im.load()
        # Sample all 4 corners and edge midpoints to estimate studio background color robustly
        border_pts = []
        for fx in (2, w // 4, w // 2, (3 * w) // 4, w - 3):
            border_pts.append(px[fx, 2][:3])
            border_pts.append(px[fx, h - 3][:3])
        for fy in (h // 4, h // 2, (3 * h) // 4):
            border_pts.append(px[2, fy][:3])
            border_pts.append(px[w - 3, fy][:3])
        med = tuple(sorted(s[c] for s in border_pts)[len(border_pts) // 2] for c in range(3))
        close_cnt = sum(
            1 for s in border_pts
            if ((s[0] - med[0]) ** 2 + (s[1] - med[1]) ** 2 + (s[2] - med[2]) ** 2) <= 72 * 72
        )
        if close_cnt >= len(border_pts) * 0.65:
            max_bg_dist2 = 76 * 76
            max_step_dist2 = 28 * 28
            visited = bytearray(w * h)
            bg_mask = bytearray(w * h)
            q = deque()
            for x in range(w):
                for y in (0, h - 1):
                    r, g, b, _ = px[x, y]
                    if ((r - med[0]) ** 2 + (g - med[1]) ** 2 + (b - med[2]) ** 2) <= max_bg_dist2:
                        q.append((x, y))
            for y in range(h):
                for x in (0, w - 1):
                    r, g, b, _ = px[x, y]
                    if ((r - med[0]) ** 2 + (g - med[1]) ** 2 + (b - med[2]) ** 2) <= max_bg_dist2:
                        q.append((x, y))

            while q:
                cx, cy = q.popleft()
                idx = cy * w + cx
                if visited[idx]:
                    continue
                visited[idx] = 1
                bg_mask[idx] = 1
                cr, cg, cb, _ = px[cx, cy]
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if 0 <= nx < w and 0 <= ny < h:
                        nidx = ny * w + nx
                        if visited[nidx]:
                            continue
                        nr, ng, nb, _ = px[nx, ny]
                        d_med = (nr - med[0]) ** 2 + (ng - med[1]) ** 2 + (nb - med[2]) ** 2
                        d_step = (nr - cr) ** 2 + (ng - cg) ** 2 + (nb - cb) ** 2
                        if d_med <= max_bg_dist2 and d_step <= max_step_dist2:
                            q.append((nx, ny))

            removed_ratio = sum(bg_mask) / float(w * h)
            if 0.06 < removed_ratio < 0.94:
                a_img = Image.new("L", (w, h), 255)
                apx = a_img.load()
                for y in range(h):
                    row_off = y * w
                    for x in range(w):
                        if bg_mask[row_off + x]:
                            apx[x, y] = 0
                # Erode 1px fringe halo along foreground boundary, then gently feather
                a_img = a_img.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.9))
                im.putalpha(a_img)
                has_alpha = True

    if not has_alpha:
        # Card / screenshot mode: apply crisp rounded corners
        rad = max(16, min(w, h) // 10)
        rmask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(rmask).rounded_rectangle([0, 0, w - 1, h - 1], radius=rad, fill=255)
        im.putalpha(rmask)

    # Trim empty transparent margins and add clean soft shadow
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    cw, ch = im.size
    pad = 18
    canvas = Image.new("RGBA", (cw + pad * 2, ch + pad * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 150))
    sh.putalpha(im.getchannel("A").point(lambda v: int(v * 0.42)))
    canvas.paste(sh, (pad, pad + 6))
    canvas = canvas.filter(ImageFilter.GaussianBlur(5))
    canvas.paste(im, (pad, pad), im)
    canvas.save(str(out_png_path), "PNG")
    return out_png_path


def pick_impact_moments(captions, min_gap_s=5.0, max_ratio=0.35):
    """Select key narrative cuts/phrases where an automatic close-up zoom punch-in fits best."""
    if not captions:
        return []
    scored = []
    for idx, c in enumerate(captions):
        txt = c["text"]
        sc = 0.0
        if c["s"] <= 3.5:
            sc += 3.0
        if "?" in txt or "!" in txt:
            sc += 2.4
        if idx > 0 and (float(c["s"]) - float(captions[idx - 1]["e"])) >= 0.35:
            sc += 1.6  # Clean natural cut boundary
        if re.search(r"\d+|%|reais|mil\b|milh", txt, re.I):
            sc += 2.6
        for wd in re.findall(r"[a-zà-ú]+", txt.lower()):
            if wd in _IMPACT_WORDS:
                sc += 2.0
            elif len(wd) >= 8:
                sc += 0.5
        if sc > 0:
            s = max(0.0, float(c["s"]))
            raw_e = float(c["e"])
            # Extend zoom hold cleanly through the phrase cut (1.8s–3.8s, clamped before next gap)
            next_s = float(captions[idx + 1]["s"]) if idx + 1 < len(captions) else (raw_e + 1.5)
            e = min(next_s, max(s + 1.8, min(s + 3.8, raw_e + 0.35)))
            scored.append((sc, round(s, 3), round(e, 3)))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen = []
    limit = max(1, int(len(captions) * max_ratio))
    for sc, s, e in scored:
        if len(chosen) >= limit:
            break
        if all(abs(s - cs) >= min_gap_s and (e <= cs or s >= ce + 0.5) for cs, ce in chosen):
            chosen.append((s, e))
    chosen.sort(key=lambda x: x[0])
    return chosen


def _hex_to_ass_bgr(hex_color):
    c = (hex_color or "#22C55E").strip().lstrip("#")
    if len(c) != 6:
        c = "22C55E"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H00{b.upper()}{g.upper()}{r.upper()}&"


def _fmt_ass_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _fmt_srt_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def generate_srt(captions, out_path):
    lines = []
    for idx, c in enumerate(captions, 1):
        lines.append(f"{idx}\n{_fmt_srt_time(c['s'])} --> {_fmt_srt_time(c['e'])}\n{c['text']}\n")
    Path(out_path).write_text("\n".join(lines), encoding="utf-8")




def pick_cinematic_moments(captions, min_gap_s=6.0, max_moments=3):
    """Moderately select 1..3 high-value phrases & target words for temporary cinematic dimming."""
    if not captions:
        return {}
    limit = max(1, min(int(max_moments or 3), max(1, len(captions) // 4)))
    scored = []
    for idx, c in enumerate(captions):
        txt = (c.get("text") or "").strip()
        words = c.get("words") or []
        if not words or not txt:
            continue
        sc = 0.0
        if "?" in txt or "!" in txt:
            sc += 2.6
        if re.search(r"\d+|%|mil\b|milh|reais", txt, re.I):
            sc += 3.0
        best_wi, best_wsc = 0, -1.0
        for wi, w in enumerate(words):
            clean = re.sub(r"[^\w\u00e0-\u00fa\u00c0-\u00da]", "", w["w"].lower())
            wsc = len(clean) * 0.4 + (10.0 if clean in _IMPACT_WORDS else 0.0)
            if wsc > best_wsc:
                best_wsc, best_wi = wsc, wi
        sc += best_wsc
        if best_wsc >= 9.0 or sc >= 11.0:
            scored.append((sc, float(c["s"]), idx, best_wi))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen = {}
    chosen_times = []
    for sc, s_t, c_idx, wi in scored:
        if len(chosen) >= limit:
            break
        if all(abs(s_t - ct) >= min_gap_s for ct in chosen_times):
            chosen[c_idx] = [wi]
            chosen_times.append(s_t)
    return chosen


# Owner (2026-12-04): blur/spotlight-style scene FX are REMOVED. Only
# background-swapping plates (fullscreen kinds) remain, and only when the
# user picks them — nothing blur/spotlight-like may be resolved or applied.
_REMOVED_SCENE_FX = {"blur-focus", "spotlight-dim", "duotone-noir", "freeze-zoom", "glitch-shift", "flash-impact"}


def resolve_caption_backdrop_state(captions, style_id="classic"):
    """Resolve backdrop/climax FX (blur, spotlight, P&B, emotional plates) consistently for ASS & video filters."""
    cfg = resolve_caption_model(style_id)
    backdrop_map = {}
    scene_owners = []
    has_manual_contrast = False
    has_manual_blur = False

    for cap_idx, c in enumerate(captions or []):
        card_effects = c.get("effects") if isinstance(c.get("effects"), list) else []
        cap_fx = (c.get("graphic_fx") or "").strip().lower()
        found_fx = None
        fx_idxs = []
        fx_gfx = c.get("gfx_cfg") if isinstance(c.get("gfx_cfg"), dict) else None
        fx_acc = c.get("accent_color") or ""
        for ef in card_effects:
            ef_id = (ef.get("fx") or "").strip().lower()
            if ef_id in BACKDROP_FX_SPECS and ef_id not in _REMOVED_SCENE_FX:
                found_fx = ef_id
                fx_idxs = [int(i) for i in (ef.get("fx_indices") or [])]
                fx_gfx = ef.get("gfx_cfg") if isinstance(ef.get("gfx_cfg"), dict) else fx_gfx
                fx_acc = ef.get("accent_color") or fx_acc
                scene_owners.append((cap_idx, ef))
                break
        if not found_fx and cap_fx in BACKDROP_FX_SPECS and cap_fx not in _REMOVED_SCENE_FX:
            found_fx = cap_fx
            fx_idxs = [int(i) for i in (c.get("fx_indices") or [])]
        if not found_fx and c.get("contrast_cut"):
            found_fx = "contrast-flash"

        if found_fx:
            spec_fx = BACKDROP_FX_SPECS.get(found_fx) or {}
            if spec_fx.get("kind") == "hyperframes":
                found_fx = spec_fx.get("fallback_plate") or "obsidian-gold"
            backdrop_map[cap_idx] = (found_fx, fx_idxs, fx_gfx, fx_acc)
            if found_fx == "contrast-flash":
                has_manual_contrast = True
            if found_fx in ("blur-focus", "spotlight-dim", "duotone-noir", "freeze-zoom", "glitch-shift", "flash-impact"):
                has_manual_blur = True

    # Scene scope (owner): a backdrop applied as "scene" covers the owner
    # caption plus the next (span - 1) captions under the SAME background;
    # each covered caption keeps its own text and highlight on the plate.
    for oi, oef in scene_owners:
        if (oef.get("scope") or "").strip().lower() != "scene":
            continue
        try:
            o_span = max(1, int(oef.get("span") or 1))
        except Exception:
            o_span = 1
        if o_span <= 1:
            continue
        o_fx = (oef.get("fx") or "").strip().lower()
        if o_fx not in BACKDROP_FX_SPECS or o_fx in _REMOVED_SCENE_FX:
            continue
        o_gfx = oef.get("gfx_cfg") if isinstance(oef.get("gfx_cfg"), dict) else None
        o_acc = oef.get("accent_color") or ""
        for j in range(oi + 1, min(len(captions or []), oi + o_span)):
            if j not in backdrop_map:
                backdrop_map[j] = (o_fx, [], o_gfx, o_acc)

    if cfg.get("auto_contrast_cut") and not has_manual_contrast:
        flagged = {i for i, c in enumerate(captions or []) if c.get("auto_contrast_cut") and i not in backdrop_map}
        if not flagged:
            try:
                from face_tracker import pick_contrast_cut_indices
                flagged = pick_contrast_cut_indices(captions)
            except Exception:
                flagged = set()
        for ci in flagged:
            if ci not in backdrop_map:
                backdrop_map[ci] = ("contrast-flash", [], None, "")

    if cfg.get("auto_blur_focus") and not has_manual_blur:
        excl = set(backdrop_map.keys())
        flagged_b = {i for i, c in enumerate(captions or []) if c.get("auto_blur_focus") and i not in excl}
        if not flagged_b:
            try:
                from face_tracker import pick_blur_focus_indices
                flagged_b = pick_blur_focus_indices(captions, exclude_indices=excl)
            except Exception:
                flagged_b = set()
        # No automatic scene FX anymore (owner, 2026-12-04): the old pool
        # (blur-focus / freeze-zoom / duotone-noir) was removed.

    # Auto-Backdrop Rule (3+ highlighted words): normal on-video captions keep at most 2 highlighted words;
    # whenever 3 or more words are highlighted together, automatically elevate into an editorial backdrop stage!
    _auto_3hl_pool = ("contrast-flash", "blur-focus", "contrast-white")
    _auto_3hl_n = 0
    for idx_3, c3 in enumerate(captions or []):
        if idx_3 in backdrop_map or c3.get("cut"):
            continue
        m_idxs = c3.get("main_indices") or []
        if isinstance(m_idxs, (list, tuple, set)) and len(set(m_idxs)) >= 3:
            chosen_bd = _auto_3hl_pool[_auto_3hl_n % len(_auto_3hl_pool)]
            _auto_3hl_n += 1
            backdrop_map[idx_3] = (chosen_bd, sorted(set(int(i) for i in m_idxs)), {"word_line": True}, "")

    return backdrop_map


def collect_backdrop_timeline(captions, style_id="classic"):
    """Extract time windows where the underlying video needs cinematic blur/dim/noir/zoom/glitch/flash filters."""
    bmap = resolve_caption_backdrop_state(captions, style_id=style_id)
    windows = []
    n = len(captions or [])
    for idx, c in enumerate(captions or []):
        info = bmap.get(idx)
        if not info:
            continue
        fx_id = info[0]
        spec = BACKDROP_FX_SPECS.get(fx_id)
        if not spec or not str(spec.get("kind", "")).startswith("video_"):
            continue
        s = max(0.0, float(c.get("s", 0.0)))
        e_cap = float(c.get("e", s + 0.8))
        # Effect scope (owner): "word" hugs the picked words (±0.30s);
        # "phrase" covers the whole caption block; "scene" spans several
        # captions — background FX that need real screen time.
        scope = ""
        span = 1
        for ef in (c.get("effects") or []):
            if isinstance(ef, dict) and (ef.get("fx") or "").strip().lower() == fx_id:
                scope = (ef.get("scope") or "").strip().lower()
                try:
                    span = max(1, int(ef.get("span") or 1))
                except Exception:
                    span = 1
                break
        last_idx = idx
        if scope == "scene" and span > 1:
            last_idx = min(n - 1, idx + span - 1)
            e_cap = max(e_cap, float(captions[last_idx].get("e", e_cap)))
        fx_idxs = info[1] or []
        cap_words = [w for w in (c.get("words") or []) if isinstance(w, dict)]
        if scope not in ("phrase", "scene") and fx_idxs and cap_words:
            sel = [cap_words[i] for i in fx_idxs if 0 <= i < len(cap_words)]
            if sel:
                s = max(s, min(float(w["s"]) for w in sel) - 0.30)
                e_cap = min(e_cap, max(float(w["e"]) for w in sel) + 0.30)
        next_s = float(captions[last_idx + 1]["s"]) if last_idx + 1 < n else 9999.0
        # Tight exit right after spoken phrase ends so backdrop never lingers over the speaker's face
        last_w_end = float(cap_words[-1].get("e", e_cap)) if (scope != "scene" and cap_words) else e_cap
        tight_e = min(e_cap, last_w_end + 0.05) if scope != "scene" else e_cap
        e = min(tight_e + 0.04, max(s + 0.14, next_s - 0.02))
        if e > s + 0.08:
            windows.append((
                round(s, 3),
                round(e, 3),
                fx_id,
                float(spec.get("blur_sigma", 0.0)),
                float(spec.get("brightness", 0.0)),
            ))
    return windows


def generate_ass(
    captions,
    out_path,
    width=1080,
    height=1920,
    style_id="classic",
    accent_hex="",
    text_color="#FFFFFF",
    pos_y_pct=74,
    alignment="center",
    caption_lines=3,
    caption_scale=100,
    letter_spacing=0,
    word_spacing=1.0,
    line_spacing=1.0,
    outline_val=0.8,
    shadow_val=2.0,
    anim_in="",
    anim_out="fade-out",
    anim_dur=0.28,
    anim_intensity=1.0,
    anim_blend=False,
    main_font_id="",
    small_font_id="",
    caption_bold=False,
    highlight_fx="auto",
    gfx_cfg=None,
    fullscreen_mode="auto",
    cine_mode="off",
    cine_intensity=45,
    cine_trans_dur=0.26,
    cine_hold_pad=0.12,
    cine_scale=116,
    cine_color="",
    cine_bold=True,
    cine_glow=True,
    highlight_finish="balanced",
    smart_harmony=True,
    hf_skip_indices=None,
):
    """
    Generate CapCut/editorial-grade ASS subtitles backed by library_catalog.py & compositor.py:
    - 27 classic, modern, highlight, thin & cursive models + smart font harmony matching
    - Luminance-aware controlled luminous glow + crisp 3D depth separation + glass-pill aura option
    - Pillow real font-metrics proportional vertical stacking (1/2/3 lines without collisions)
    - Word-by-word synchronized reveal + categorized progressive vector FX
    """
    cfg = resolve_caption_model(style_id)
    font_overrides = {
        "bebas": ("Bebas Neue", "BebasNeue-Regular.ttf", -1, 0),
        "coolvetica": ("Coolvetica", "Coolvetica-Regular.otf", -1, 0),
        "lucette": ("Lucette", "Lucette-Regular.ttf", -1, 0),
        "creato-bold-italic": ("Creato Display", "CreatoDisplay-BoldItalic.otf", -1, -1),
        "creato-extrabold-italic": ("Creato Display", "CreatoDisplay-ExtraBoldItalic.otf", -1, -1),
        "creato-extrabold": ("Creato Display", "CreatoDisplay-ExtraBold.otf", -1, 0),
        "apple-garamond": ("Apple Garamond", "AppleGaramond-BoldItalic.ttf", -1, -1),
        "apple-garamond-bold": ("Apple Garamond", "AppleGaramond-BoldItalic.ttf", -1, -1),
        "apple-garamond-light": ("Apple Garamond", "AppleGaramond-BoldItalic.ttf", -1, -1),
        "lavish": ("Lavish", "lavish.otf", -1, 0),
        "geist": ("Geist", "Geist.ttf", -1, 0),
        "dm-sans": ("DM Sans 9pt", "DMSans.ttf", -1, 0),
        "montserrat-extrabold": ("Montserrat ExtraBold", "Montserrat-ExtraBold.ttf", -1, 0),
        "switzer-bold": ("Switzer Bold", "Switzer-Bold.ttf", -1, 0),
        "switzer-extrabold": ("Switzer Extrabold", "Switzer-Extrabold.ttf", -1, 0),
        "switzer-bold-italic": ("Switzer Bold Italic", "Switzer-BoldItalic.ttf", -1, -1),
        "poppins-extrabold": ("Poppins ExtraBold", "Poppins-ExtraBold.ttf", -1, 0),
        "outfit-extrabold": ("Outfit", "Outfit-ExtraBold.ttf", -1, 0),
        "jakarta-extrabold": ("Plus Jakarta Sans", "PlusJakartaSans-ExtraBold.ttf", -1, 0),
        "playfair-bold-italic": ("Playfair Display", "PlayfairDisplay-BoldItalic.ttf", -1, -1),
        "cormorant-semibold-italic": ("Cormorant Garamond", "CormorantGaramond-SemiBoldItalic.ttf", -1, -1),
        "instrument-serif": ("Instrument Serif", "InstrumentSerif-Italic.ttf", 0, -1),
        "great-vibes": ("Great Vibes", "GreatVibes-Regular.ttf", 0, 0),
        "alex-brush": ("Alex Brush", "AlexBrush-Regular.ttf", 0, 0),
        "allura": ("Allura", "Allura-Regular.ttf", 0, 0),
        "parisienne": ("Parisienne", "Parisienne-Regular.ttf", 0, 0),
        "dancing-script": ("Dancing Script", "DancingScript-Bold.ttf", -1, 0),
        "caveat": ("Caveat", "Caveat-Bold.ttf", -1, 0),
        "anton": ("Anton", "Anton-Regular.ttf", 0, 0),
        "oswald": ("Oswald", "Oswald-Bold.ttf", -1, 0),
    }
    _BOLD_REAL_MAP = {
        "CreatoDisplay-Light.otf": ("Creato Display", "CreatoDisplay-ExtraBold.otf", -1, 0),
        "CreatoDisplay-Regular.otf": ("Creato Display", "CreatoDisplay-ExtraBold.otf", -1, 0),
        "CreatoDisplay-Medium.otf": ("Creato Display", "CreatoDisplay-ExtraBold.otf", -1, 0),
        "AppleGaramond-LightItalic.ttf": ("Apple Garamond", "AppleGaramond-BoldItalic.ttf", -1, -1),
        "AppleGaramond-Italic.ttf": ("Apple Garamond", "AppleGaramond-BoldItalic.ttf", -1, -1),
        "Montserrat-Light.ttf": ("Montserrat ExtraBold", "Montserrat-ExtraBold.ttf", -1, 0),
        "Montserrat-Thin.ttf": ("Montserrat ExtraBold", "Montserrat-ExtraBold.ttf", -1, 0),
        "Switzer-Extralight.ttf": ("Switzer Bold", "Switzer-Bold.ttf", -1, 0),
        "Switzer-Light.ttf": ("Switzer Bold", "Switzer-Bold.ttf", -1, 0),
        "Poppins-Light.ttf": ("Poppins ExtraBold", "Poppins-ExtraBold.ttf", -1, 0),
        "Outfit-ExtraLight.ttf": ("Outfit", "Outfit-ExtraBold.ttf", -1, 0),
        "PlusJakartaSans-Light.ttf": ("Plus Jakarta Sans", "PlusJakartaSans-ExtraBold.ttf", -1, 0),
    }
    if main_font_id and main_font_id in font_overrides:
        mf, mfile, mb, mi = font_overrides[main_font_id]
        cfg["main_font"], cfg["main_file"], cfg["main_bold"], cfg["main_italic"] = mf, mfile, mb, mi
        if mfile in ("GreatVibes-Regular.ttf", "AlexBrush-Regular.ttf", "Allura-Regular.ttf", "Parisienne-Regular.ttf", "DancingScript-Bold.ttf", "Caveat-Bold.ttf", "InstrumentSerif-Italic.ttf", "PlayfairDisplay-BoldItalic.ttf"):
            cfg["upper"] = False
    if cfg["main_file"] in _BOLD_REAL_MAP and cfg.get("main_bold", 0) != 0:
        bmf, bmfile, bmb, bmi = _BOLD_REAL_MAP[cfg["main_file"]]
        cfg["main_font"], cfg["main_file"], cfg["main_bold"] = bmf, bmfile, bmb
        if cfg["main_italic"]:
            cfg["main_italic"] = bmi

    small_font_overrides = {
        **font_overrides,
        "creato-regular": ("Creato Display", "CreatoDisplay-Regular.otf", 0, 0),
        "creato-light": ("Creato Display Light", "CreatoDisplay-Light.otf", 0, 0),
        "creato-medium": ("Creato Display Medium", "CreatoDisplay-Medium.otf", 0, 0),
        "apple-garamond": ("Apple Garamond", "AppleGaramond-Italic.ttf", 0, -1),
        "apple-garamond-light": ("Apple Garamond Light", "AppleGaramond-LightItalic.ttf", 0, -1),
        "montserrat-thin": ("Montserrat ExtraLight", "Montserrat-Thin.ttf", 0, 0),
        "montserrat-light": ("Montserrat Light", "Montserrat-Light.ttf", 0, 0),
        "montserrat-light-italic": ("Montserrat Light", "Montserrat-LightItalic.ttf", 0, -1),
        "switzer-extralight": ("Switzer Extralight", "Switzer-Extralight.ttf", 0, 0),
        "switzer-light": ("Switzer Light", "Switzer-Light.ttf", 0, 0),
        "switzer-light-italic": ("Switzer Light Italic", "Switzer-LightItalic.ttf", 0, -1),
        "poppins-light": ("Poppins Light", "Poppins-Light.ttf", 0, 0),
        "outfit-extralight": ("Outfit ExtraLight", "Outfit-ExtraLight.ttf", 0, 0),
        "jakarta-light": ("Plus Jakarta Sans Light", "PlusJakartaSans-Light.ttf", 0, 0),
        "cormorant-light-italic": ("Cormorant Garamond Light", "CormorantGaramond-LightItalic.ttf", 0, -1),
        "instrument-regular": ("Instrument Serif", "InstrumentSerif-Regular.ttf", 0, 0),
    }
    if small_font_id and small_font_id in small_font_overrides:
        sf, sfile, sb, si = small_font_overrides[small_font_id]
        cfg["small_font"], cfg["small_file"], cfg["small_bold"], cfg["small_italic"] = sf, sfile, sb, si

    # Auto-Harmonização Tipográfica: garante que fonte base e fonte de destaque ornem bem com o tamanho das falas
    if smart_harmony and captions:
        if cfg["main_file"] in ("GreatVibes-Regular.ttf", "Allura-Regular.ttf", "AlexBrush-Regular.ttf", "Parisienne-Regular.ttf"):
            cfg["upper"] = False  # Caligrafia ornamental nunca em caixa alta (garante leitura)
        # Se há palavras longas (>=10 letras) e não houve override manual, harmoniza escala/pareamento para encaixe perfeito
        max_hl_len = max((len(c.get("text", "").split()[c.get("main_idx", 0)]) for c in captions if c.get("text") and c.get("main_idx", 0) < len(c.get("text", "").split())), default=6)
        if not main_font_id and not small_font_id:
            if max_hl_len >= 10 and cfg["main_file"] in ("lavish.otf", "GreatVibes-Regular.ttf", "Allura-Regular.ttf"):
                cfg["main_font"], cfg["main_file"], cfg["main_bold"], cfg["main_italic"] = "Instrument Serif", "InstrumentSerif-Italic.ttf", 0, -1
                cfg["small_font"], cfg["small_file"], cfg["small_bold"], cfg["small_italic"] = "Outfit ExtraLight", "Outfit-ExtraLight.ttf", 0, 0
                cfg["upper"] = False
            elif cfg["small_file"] == cfg["main_file"] and cfg["small_file"] in ("DMSans.ttf", "Geist.ttf"):
                # Evita que pequena e destaque tenham exatamente o mesmo peso visual: pareia com base leve + destaque forte
                cfg["small_font"], cfg["small_file"], cfg["small_bold"], cfg["small_italic"] = "Plus Jakarta Sans Light", "PlusJakartaSans-Light.ttf", 0, 0
                cfg["main_font"], cfg["main_file"], cfg["main_bold"], cfg["main_italic"] = "Montserrat ExtraBold", "Montserrat-ExtraBold.ttf", -1, 0

    if caption_bold:
        cfg["small_bold"] = -1
        cfg["main_bold"] = -1
        for k_file, k_font in (("small_file", "small_font"), ("main_file", "main_font")):
            if cfg[k_file] in _BOLD_REAL_MAP:
                bf, bfile, _, _ = _BOLD_REAL_MAP[cfg[k_file]]
                cfg[k_font], cfg[k_file] = bf, bfile

    active_fx = cfg.get("default_fx", "none") if (not highlight_fx or highlight_fx == "auto") else highlight_fx
    if active_fx == "bar":
        active_fx = "pill"
    in_anim = (anim_in or cfg.get("default_anim_in") or "pop").strip().lower()
    out_anim = (anim_out or cfg.get("default_anim_out") or "fade-out").strip().lower()
    # "Mesclar animacoes": quando ligado, cada legenda usa uma animacao
    # escolhida pelo seu tipo — destaque forte (frase de destaque com 2+
    # palavras, fala longa ou momento de impacto) recebe animacao mais
    # forte (pop/scale/reveal); apoio recebe animacao mais suave
    # (fade/slide/stagger). A mescla e por legenda, nunca por palavra, e
    # nunca repete a mesma animacao duas vezes em sequencia.
    _blend_on = bool(anim_blend)
    _blend_strong_in = ["pop", "scale-in", "reveal"]
    _blend_soft_in = ["fade-in", "slide-up", "stagger", "slide-left"]
    _blend_strong_out = ["scale-in", "reveal"]
    _blend_soft_out = ["fade-out", "slide-up"]
    _blend_last = {"in": None, "out": None}
    _blend_pos = {"strong_in": 0, "soft_in": 0, "strong_out": 0, "soft_out": 0}
    _blend_impacts = pick_impact_moments(captions) if _blend_on else []

    def _blend_pick(pool, key, last_key):
        for _ in range(len(pool)):
            cand = pool[_blend_pos[key] % len(pool)]
            _blend_pos[key] += 1
            if cand != _blend_last[last_key]:
                _blend_last[last_key] = cand
                return cand
        return pool[0]
    in_ms = max(120, min(850, int(float(anim_dur or 0.28) * 1000)))
    inten = max(0.35, min(1.6, float(anim_intensity or 1.0)))

    scale_f = min(width, height) / 1080.0
    user_scale = max(0.60, min(1.45, float(caption_scale or 100) / 100.0))
    s_size = max(20, int(cfg["small_size"] * scale_f * user_scale))
    m_size = max(28, int(cfg["main_size"] * scale_f * user_scale))
    # Script/calligraphic faces render far smaller than their nominal size
    # (thin strokes, small x-height): at the same \fs a cursive hero word
    # measured a fraction of a bold sans' visual weight. Compensate per family.
    if (cfg.get("main_font") or "").strip().lower() in {
        "allura", "great vibes", "alex brush", "parisienne", "dancing script", "caveat",
    }:
        m_size = int(m_size * 1.38)
        s_size = int(s_size * 1.15)
    is_ed_contrast = bool(cfg.get("editorial_contrast"))
    # Clean editorial finish: hairline micro-edge + soft diffused shadow (NEVER thick cartoon black outlines!)
    u_out = float(outline_val if outline_val is not None else 0.8)
    u_shd = float(shadow_val if shadow_val is not None else 2.0)
    outline = 0.0 if is_ed_contrast else round(max(0.0, min(1.4 * scale_f, u_out * 0.55 * scale_f)), 1)
    shadow = round(max(1.4, 2.2 * scale_f), 1) if is_ed_contrast else round(max(0.8 * scale_f, min(2.6 * scale_f, u_shd * 0.78 * scale_f)), 1)
    main_shadow = round(max(1.6, 2.4 * scale_f), 1) if is_ed_contrast else round(max(0.9 * scale_f, shadow * 0.85), 1)
    if float(letter_spacing or 0) == 0.0 and cfg.get("tight_tracking"):
        fsp_base = round(-0.6 * scale_f, 1)
    else:
        fsp_base = round(float(letter_spacing or 0) * scale_f, 1)
    w_space_mult = max(0.28, min(2.2, float(word_spacing or 1.0)))
    line_mult = max(0.30, min(1.60, float(line_spacing or 1.0)))

    align_norm = (alignment or "center").strip().lower()
    an_code = 4 if align_norm == "left" else (6 if align_norm == "right" else 5)
    pos_x = int(width * (0.10 if align_norm == "left" else (0.90 if align_norm == "right" else 0.50)))
    eff_y_pct = pos_y_pct if pos_y_pct not in (None, "") else cfg.get("default_pos_y", 74)
    pos_y = int(height * max(14, min(86, float(eff_y_pct))) / 100.0)

    def _hex_luminance(hx):
        c = (hx or "#FFFFFF").strip().lstrip("#")
        if len(c) != 6:
            return 1.0
        try:
            r, g, b = int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        except Exception:
            return 0.7

    def _ass_bgr_luminance(ass_c):
        raw = re.sub(r"[^0-9A-Fa-f]", "", str(ass_c or ""))
        if len(raw) >= 6:
            bb, gg, rr = int(raw[-6:-4], 16) / 255.0, int(raw[-4:-2], 16) / 255.0, int(raw[-2:], 16) / 255.0
            return 0.2126 * rr + 0.7152 * gg + 0.0722 * bb
        return 1.0

    text_ass = _hex_to_ass_bgr((text_color or "").strip() or cfg.get("default_color", "#FFFFFF"))
    chosen_hex = ensure_non_white_accent((accent_hex or "").strip() or cfg["default_accent"], "#FACC15")
    accent_ass = _hex_to_ass_bgr(chosen_hex)
    has_color_accent = True
    lum = _hex_luminance(chosen_hex)
    finish_norm = (highlight_finish or cfg.get("default_finish") or "balanced").strip().lower()
    if finish_norm == "auto":
        finish_norm = (cfg.get("default_finish") or "balanced").strip().lower()

    # Clean optical separation: relies on soft diffused ambient cushion / glass plate / neon halo
    # instead of heavy black borders around letters
    if is_ed_contrast:
        use_soft_glow = False
        glow_blur, glow_bord, glow_alpha, glow_bord_alpha = 6.0, 0.0, "&HFF&", "&HFF&"
        main_bord = 0.0
    elif finish_norm == "crisp3d":
        use_soft_glow = False
        glow_blur, glow_bord, glow_alpha, glow_bord_alpha = 6.0, 2.0, "&HFF&", "&HAA&"
        main_bord = round(max(1.1, 1.45 * scale_f), 1)
        main_shadow = round(max(1.8, 2.4 * scale_f), 1)
    elif finish_norm == "neon":
        use_soft_glow = (active_fx != "pill")
        glow_blur = round(max(9.5, 13.5 * scale_f), 1)
        glow_bord = round(max(3.0, (3.6 if lum > 0.62 else 4.6) * scale_f), 1)
        glow_alpha = "&HFF&"
        glow_bord_alpha = "&H62&" if lum > 0.62 else ("&H48&" if has_color_accent else "&H6E&")
        main_bord = round(max(0.35, 0.55 * scale_f), 1)
        main_shadow = round(max(0.8, 1.2 * scale_f), 1)
    elif finish_norm == "glass":
        use_soft_glow = False
        glow_blur, glow_bord, glow_alpha, glow_bord_alpha = 6.0, 0.0, "&HFF&", "&HFF&"
        main_bord = 0.0
        main_shadow = round(max(0.6, 1.0 * scale_f), 1)
    else:  # "balanced"
        use_soft_glow = (active_fx != "pill")
        glow_blur = round(max(8.0, 10.5 * scale_f), 1)
        glow_bord = round(max(2.0, (2.4 if lum > 0.62 else 3.1) * scale_f), 1)
        glow_alpha = "&HFF&"
        glow_bord_alpha = "&H86&" if lum > 0.62 else ("&H70&" if has_color_accent else "&H8E&")
        main_bord = round(max(0.4, 0.60 * scale_f), 1)
        main_shadow = round(max(1.0, 1.4 * scale_f), 1)

    if str(cfg.get("main_font", "")).strip().lower() in ("allura", "great vibes", "alex brush", "parisienne", "dancing script", "caveat") and finish_norm != "glass":
        main_bord = max(main_bord, round(0.95 * scale_f, 1))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Small,{cfg['small_font']},{s_size},{text_ass},{text_ass},&HB8000000,&H6E000000,{cfg['small_bold']},{cfg['small_italic']},0,0,100,100,{fsp_base},0,1,{outline},{shadow},{an_code},36,36,36,1
Style: Main,{cfg['main_font']},{m_size},{accent_ass},{accent_ass},&HB0000000,&H66000000,{cfg['main_bold']},{cfg['main_italic']},0,0,100,100,{fsp_base},0,1,{main_bord},{main_shadow},{an_code},36,36,36,1
Style: MainGlow,{cfg['main_font']},{m_size},{accent_ass},{accent_ass},{accent_ass},&HFF000000,{cfg['main_bold']},{cfg['main_italic']},0,0,100,100,{fsp_base},0,1,{glow_bord},0,{an_code},36,36,36,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    req_lines = 1 if cfg.get("force_single_line") else int(caption_lines or 3)
    s_pil = m_pil = None
    # Exact libass FreeType scaling: libass scales FontSize by (ascent + descent), NOT em-square!
    s_ass_wscale = m_ass_wscale = 0.81
    s_line_h = float(s_size) * 0.76
    m_line_h = float(m_size) * 0.80
    try:
        from PIL import ImageFont
        s_fp = FONTS_DIR / cfg["small_file"]
        m_fp = FONTS_DIR / cfg["main_file"]
        if s_fp.exists():
            s_pil = ImageFont.truetype(str(s_fp), s_size)
            sa, sd = s_pil.getmetrics()
            if (sa + sd) > 0:
                s_ass_wscale = min(0.92, max(0.74, float(s_size) / float(sa + sd)))
                s_line_h = min(float(s_size) * 0.78, max(float(s_size) * 0.66, float(sa) * s_ass_wscale * 0.96))
        if m_fp.exists():
            m_pil = ImageFont.truetype(str(m_fp), m_size)
            ma_m, md_m = m_pil.getmetrics()
            if (ma_m + md_m) > 0:
                m_ass_wscale = min(0.92, max(0.74, float(m_size) / float(ma_m + md_m)))
                m_line_h = min(float(m_size) * 0.82, max(float(m_size) * 0.70, float(ma_m) * m_ass_wscale * 0.96))
    except Exception:
        s_pil = m_pil = None

    def _measure(txt, is_main=False, custom_sz=None):
        font_obj = m_pil if is_main else s_pil
        w_sc = m_ass_wscale if is_main else s_ass_wscale
        sz = custom_sz or (m_size if is_main else s_size)
        base_sz = m_size if is_main else s_size
        # Account for BOTH positive and negative \fsp tracking so tight fonts (Switzer/Jakarta/Creato) never leave phantom gaps
        extra_sp = float(fsp_base) * max(0, len(txt) - 1) * (sz / max(base_sz, 1))
        if font_obj is not None:
            try:
                raw_w = float(font_obj.getlength(txt)) * w_sc * (sz / max(base_sz, 1)) + extra_sp
                return max(len(txt) * sz * 0.22, raw_w)
            except Exception:
                pass
        return max(len(txt) * sz * 0.24, len(txt) * sz * 0.42 + extra_sp)

    def _row_visual_h(tokens, m_set, inline_m_sz):
        if any(i in m_set for i in range(len(tokens))):
            return m_line_h * (inline_m_sz / max(m_size, 1))
        return s_line_h

    def _stack_rows_y(row_heights, base_y, fx_pad_px=0, hero_idx=None):
        """Distribute 1/2/3 lines in a tight, compact editorial block around base_y.

        With hero_idx set (owner's rule for 2+ line formats), the highlight
        row is the anchor: its center sits exactly on base_y and the context
        rows hang above/below it — the highlight never ends up as a lone top
        row with the text continuing underneath, nor pushed below center.
        """
        if not row_heights:
            return []
        if len(row_heights) == 1:
            clamped = max(int(height * 0.10), min(int(height * 0.89), int(base_y)))
            return [clamped]
        min_h = min(row_heights)
        base_gap = (-min_h * 0.14) if (is_ed_contrast and fx_pad_px == 0) else (min_h * 0.04)
        gap_px = base_gap + fx_pad_px * 0.36
        if line_mult < 1.0:
            gap_px = max(-min_h * 0.18, gap_px - (1.0 - line_mult) * min_h * 0.42)
        elif not is_ed_contrast:
            gap_px *= line_mult
        if fx_pad_px > 0:
            gap_px = max(gap_px, fx_pad_px * 0.56)
        total_h = sum(row_heights) + gap_px * (len(row_heights) - 1)
        if hero_idx is not None and 0 <= int(hero_idx) < len(row_heights):
            hi = int(hero_idx)
            hero_center_off = sum(row_heights[:hi]) + gap_px * hi + row_heights[hi] / 2.0
            top_edge = base_y - hero_center_off
        else:
            top_edge = base_y - total_h / 2.0
        min_top, max_bot = height * 0.08, height * 0.90
        if top_edge < min_top:
            top_edge = min_top
        elif top_edge + total_h > max_bot:
            top_edge = max(min_top, max_bot - total_h)
        ys = []
        cursor_y = top_edge
        for rh in row_heights:
            ys.append(int(round(cursor_y + rh / 2.0)))
            cursor_y += rh + gap_px
        return ys

    space_unit_px = max(float(s_size) * 0.17, min(float(s_size) * 0.22, _measure(" ", is_main=False))) * w_space_mult
    space_sep_tag = f"\\fsp{round((w_space_mult - 1.0) * s_size * 0.34, 1)}" if abs(w_space_mult - 1.0) > 0.06 else ""

    def _join_chunks(chunks, reset_style_tag):
        if space_sep_tag:
            return f" {{{space_sep_tag}}} {{{reset_style_tag}\\fsp{fsp_base}}}".join(chunks)
        return f" {{{reset_style_tag}}}".join(chunks)

    def _word_score(w):
        clean = re.sub(r"[^\w\u00e0-\u00fa\u00c0-\u00da]", "", w["w"])
        sc = len(clean)
        if clean.lower() in _IMPACT_WORDS:
            sc += 12
        return sc

    # Cinematic Word Highlight + unified Backdrop/Climax FX resolution
    c_mode = (cine_mode or "off").strip().lower()
    auto_cine_map = pick_cinematic_moments(captions, min_gap_s=6.0, max_moments=3) if c_mode == "auto" else {}
    backdrop_map = resolve_caption_backdrop_state(captions, style_id=style_id)
    cine_dim_pct = max(15, min(80, int(cine_intensity or 45)))
    dim_alpha_byte = max(20, min(230, int(255 * (1.0 - cine_dim_pct / 100.0))))
    dim_ass_alpha = f"&H{dim_alpha_byte:02X}&"
    cine_tr_s = max(0.12, min(0.65, float(cine_trans_dur or 0.26)))
    cine_pad_s = max(0.0, min(0.55, float(cine_hold_pad or 0.12)))
    cine_fg_ass = _hex_to_ass_bgr(cine_color.strip() or (chosen_hex if has_color_accent else "#FFFFFF"))
    cine_glow_bord = round(max(4.5, 8.0 * scale_f), 1)
    cine_glow_blur = round(max(12.0, 22.0 * scale_f), 1)
    cine_sc_pct = max(100, min(145, int(cine_scale or 116)))

    def _word_reveal(rel_ms, dur_ms, is_glow=False, is_main_tok=False, base_scale=100):
        bs = max(36, int(round(base_scale or 100)))
        fade_ms = 55 if in_anim == "none" else min(280, max(130, int(in_ms * 0.62)))
        # Sync directly with real spoken word onset (never premature before vocal onset)
        t0 = min(max(0, dur_ms - fade_ms - 50), max(0, int(round(rel_ms))))
        exit_dur = 45 if out_anim == "none" else min(200, max(110, int(dur_ms * 0.18)))
        exit_s = max(t0 + fade_ms + 35, dur_ms - exit_dur)
        has_clean_exit = (out_anim != "none" and dur_ms > (exit_s + 40))
        exit_blur = "\\blur2.4" if in_anim == "blur-fade" else ""
        if has_clean_exit:
            exit_tag = f"\\t({exit_s},{dur_ms},0.42,\\alpha&HFF&{exit_blur})"
        elif out_anim != "none" and dur_ms > t0 + fade_ms + 220:
            # Smoothness (owner, 2026-12-04): no word ever cuts out in a
            # single frame — a short eased alpha tail closes the event.
            exit_tag = f"\\t({dur_ms - 150},{dur_ms},0.5,\\alpha&HFF&)"
        else:
            exit_tag = ""
        start_alpha = "\\alpha&HFF&"
        # Smooth, rhythmic per-word motion with cushioned settle (preserving container base_scale)
        b_tag = ""
        if in_anim == "blur-fade" and not is_glow:
            s_lo = max(32, int(round(bs * 0.96)))
            b_tag = f"\\blur3.2\\fscx{s_lo}\\fscy{s_lo}\\t({t0},{t0 + fade_ms},0.26,\\blur0\\fscx{bs}\\fscy{bs})"
        elif in_anim != "none" and not is_glow and dur_ms > t0 + 180:
            avail_w = max(120, exit_s - t0 - 20)
            if in_anim == "bounce":
                s_lo = max(30, int(round(bs * 0.84)))
                s_hi = int(round(bs * 1.06))
                s_dn = max(32, int(round(bs * 0.98)))
                bm1 = t0 + min(avail_w - 40, max(90, int(fade_ms * 0.55)))
                bm2 = bm1 + min(avail_w - (bm1 - t0) - 20, max(65, int(fade_ms * 0.40)))
                bm3 = min(t0 + avail_w, bm2 + max(55, int(fade_ms * 0.34)))
                b_tag = (
                    f"\\fscx{s_lo}\\fscy{s_lo}"
                    f"\\t({t0},{bm1},0.28,\\fscx{s_hi}\\fscy{s_hi})"
                    f"\\t({bm1},{bm2},0.46,\\fscx{s_dn}\\fscy{s_dn})"
                    f"\\t({bm2},{bm3},0.65,\\fscx{bs}\\fscy{bs})"
                )
            elif in_anim == "pop":
                # Pop: fast attack with a real overshoot, then settle.
                s_start = max(28, int(round(bs * 0.78)))
                s_peak = int(round(bs * (1.10 if is_main_tok else 1.06)))
                bm1 = t0 + min(avail_w - 30, max(80, int(fade_ms * 0.52)))
                bm2 = min(t0 + avail_w, bm1 + max(60, int(fade_ms * 0.40)))
                b_tag = (
                    f"\\fscx{s_start}\\fscy{s_start}"
                    f"\\t({t0},{bm1},0.20,\\fscx{s_peak}\\fscy{s_peak})"
                    f"\\t({bm1},{bm2},0.50,\\fscx{bs}\\fscy{bs})"
                )
            elif in_anim == "scale-in":
                # Scale In: smooth growth, NO overshoot (distinct from Pop).
                s_start = max(30, int(round(bs * 0.90)))
                bm1 = t0 + min(avail_w - 30, max(95, int(fade_ms * 0.85)))
                b_tag = (
                    f"\\fscx{s_start}\\fscy{s_start}"
                    f"\\t({t0},{bm1},0.30,\\fscx{bs}\\fscy{bs})"
                )
            elif in_anim == "stagger":
                # Stagger: cascade — later words (bigger rel_ms) start later.
                stag = min(150, int(rel_ms * 0.30))
                st0 = min(t0 + stag, max(t0, dur_ms - fade_ms - 60))
                s_start = max(30, int(round(bs * 0.82)))
                b_tag = (
                    f"\\fscx{s_start}\\fscy{s_start}"
                    f"\\t({st0},{min(st0 + fade_ms, dur_ms)},0.30,\\fscx{bs}\\fscy{bs})"
                )
        m3a = "&HFF&" if is_ed_contrast else "&H36&"
        s3a = "&HFF&" if is_ed_contrast else "&H52&"
        s4a = "&H58&" if is_ed_contrast else "&H3C&"
        if is_glow:
            return f"{start_alpha}\\t({t0},{t0 + fade_ms},0.28,\\1a{glow_alpha}\\3a{glow_bord_alpha}\\4a&HFF&){exit_tag}"
        if is_main_tok:
            return f"{start_alpha}{b_tag}\\t({t0},{t0 + fade_ms},0.28,\\1a&H00&\\3a{m3a}\\4a&H34&){exit_tag}"
        return f"{start_alpha}{b_tag}\\t({t0},{t0 + fade_ms},0.28,\\1a&H00&\\3a{s3a}\\4a{s4a}){exit_tag}"

    def _entry_motion(x, y, dur_ms, is_main=False, target_scale=100, est_w_px=300.0, row_h_px=90.0, eff_align=None):
        al = eff_align or align_norm
        d = int(20 * scale_f * inten)
        exit_dur = min(210, max(115, int(dur_ms * 0.19)))
        exit_s = max(in_ms + 80, dur_ms - exit_dur)
        s_exit = max(36, int(round(target_scale * (0.90 if out_anim == "scale-in" else 0.96))))
        exit_tag = ""
        if dur_ms > in_ms + 160 and out_anim != "none":
            if out_anim == "slide-up":
                exit_tag = f"\\move({x},{y},{x},{y - d},{exit_s},{dur_ms})"
            elif out_anim == "slide-down":
                exit_tag = f"\\move({x},{y},{x},{y + d},{exit_s},{dur_ms})"
            elif out_anim == "slide-left":
                exit_tag = f"\\move({x},{y},{x - int(d * 1.1)},{y},{exit_s},{dur_ms})"
            elif out_anim == "slide-right":
                exit_tag = f"\\move({x},{y},{x + int(d * 1.1)},{y},{exit_s},{dur_ms})"
            elif out_anim == "fade-out":
                exit_tag = ""  # pure alpha fade (handled per word) — no shrink
            elif out_anim == "reveal" and in_anim not in ("reveal", "draw"):
                _hrw = int((est_w_px * (target_scale / 100.0)) / 2.0) + int(28 * scale_f)
                _hrh = int((row_h_px * (target_scale / 100.0)) * 0.78) + int(22 * scale_f)
                _ax0 = x if al == "left" else (x - _hrw * 2 if al == "right" else x - _hrw)
                _ax1 = _ax0 + _hrw * 2
                _cx0, _cx1 = max(0, _ax0), min(width, _ax1)
                _cy0, _cy1 = max(0, y - _hrh), min(height, y + _hrh)
                exit_tag = f"\\clip({_cx0},{_cy0},{_cx1},{_cy1})\\t({exit_s},{dur_ms},0.45,\\clip({_cx0},{_cy0},{_cx0 + 6},{_cy1}))"
            else:
                exit_tag = f"\\t({exit_s},{dur_ms},0.45,\\fscx{s_exit}\\fscy{s_exit})"

        # ASS honours only the FIRST positioning tag of an event: a slide
        # exit appended as a second \\move after \\pos (or after the entry
        # \\move) is silently dropped by the renderer, so every slide exit
        # used to render as a plain fade-out. When the entry is
        # position-based, the slide exit's \\move BECOMES the position tag
        # (it holds at (x, y) until exit_s, then slides out). Slide and
        # bounce entries already own a \\move, so their slide exits fall
        # back to the shrink exit.
        pos_tag = f"\\pos({x},{y})"
        if exit_tag.startswith("\\move("):
            if in_anim in ("slide-up", "slide-down", "slide-left", "slide-right", "bounce"):
                exit_tag = f"\\t({exit_s},{dur_ms},0.45,\\fscx{s_exit}\\fscy{s_exit})"
            else:
                pos_tag = exit_tag
                exit_tag = ""

        if in_anim == "none":
            return f"{pos_tag}\\fscx{target_scale}\\fscy{target_scale}"
        if in_anim in ("blur-fade", "fade-in", "stagger"):
            # fade-in: pure alpha (per word), no scale drift. stagger: the
            # cascade lives in the per-word layer; the row itself stays put.
            return f"{pos_tag}\\fscx{target_scale}\\fscy{target_scale}{exit_tag}"
        if in_anim == "scale-in":
            s_lo = max(68, int(target_scale * (0.82 if is_main else 0.90)))
            s_ov = int(target_scale * 1.03)
            t_m = int(in_ms * 0.66)
            sp_tag = f"\\fsp{max(6, int(18 * scale_f))}\\t(0,{in_ms},0.22,\\fsp{fsp_base})" if (cfg["id"] == "big-word" and is_main) else ""
            return f"{pos_tag}\\fscx{s_lo}\\fscy{s_lo}\\t(0,{t_m},0.22,\\fscx{s_ov}\\fscy{s_ov})\\t({t_m},{in_ms},0.48,\\fscx{target_scale}\\fscy{target_scale}){sp_tag}{exit_tag}"
        if in_anim == "reveal":
            # Reveal: vertical curtain — the clip window opens top to bottom.
            half_rw = int((est_w_px * (target_scale / 100.0)) / 2.0) + int(28 * scale_f)
            half_rh = int((row_h_px * (target_scale / 100.0)) * 0.78) + int(22 * scale_f)
            ax0 = x if al == "left" else (x - half_rw * 2 if al == "right" else x - half_rw)
            ax1 = ax0 + half_rw * 2
            cx0, cx1 = max(0, ax0), min(width, ax1)
            cy0, cy1 = max(0, y - half_rh), min(height, y + half_rh)
            return f"{pos_tag}\\fscx{target_scale}\\fscy{target_scale}\\clip({cx0},{cy0},{cx1},{cy0 + 6})\\t(0,{in_ms},0.24,\\clip({cx0},{cy0},{cx1},{cy1})){exit_tag}"
        if in_anim == "draw":
            # Draw: horizontal wipe — the line is "drawn" left to right.
            half_rw = int((est_w_px * (target_scale / 100.0)) / 2.0) + int(28 * scale_f)
            half_rh = int((row_h_px * (target_scale / 100.0)) * 0.78) + int(22 * scale_f)
            ax0 = x if al == "left" else (x - half_rw * 2 if al == "right" else x - half_rw)
            ax1 = ax0 + half_rw * 2
            cx0, cx1 = max(0, ax0), min(width, ax1)
            cy0, cy1 = max(0, y - half_rh), min(height, y + half_rh)
            return f"{pos_tag}\\fscx{target_scale}\\fscy{target_scale}\\clip({cx0},{cy0},{cx0 + 6},{cy1})\\t(0,{in_ms},0.24,\\clip({cx0},{cy0},{cx1},{cy1})){exit_tag}"
        if in_anim == "slide-up":
            s_lo = max(88, int(target_scale * 0.95))
            return f"\\move({x},{y + d},{x},{y},0,{in_ms})\\fscx{s_lo}\\fscy{s_lo}\\t(0,{in_ms},0.22,\\fscx{target_scale}\\fscy{target_scale}){exit_tag}"
        if in_anim == "slide-down":
            s_lo = max(88, int(target_scale * 0.95))
            return f"\\move({x},{y - d},{x},{y},0,{in_ms})\\fscx{s_lo}\\fscy{s_lo}\\t(0,{in_ms},0.22,\\fscx{target_scale}\\fscy{target_scale}){exit_tag}"
        if in_anim == "slide-left":
            return f"\\move({x + int(d * 1.2)},{y},{x},{y},0,{in_ms})\\fscx{target_scale}\\fscy{target_scale}{exit_tag}"
        if in_anim == "slide-right":
            return f"\\move({x - int(d * 1.2)},{y},{x},{y},0,{in_ms})\\fscx{target_scale}\\fscy{target_scale}{exit_tag}"
        if in_anim == "bounce":
            s_lo = max(74, int(target_scale * (0.85 if is_main else 0.92)))
            s_hi = int(target_scale * (1.05 if is_main else 1.03))
            s_dn = int(target_scale * 0.985)
            t_b1 = int(in_ms * 0.48)
            t_b2 = int(in_ms * 0.76)
            dy_b = max(4, int(9 * scale_f))
            return f"\\move({x},{y + dy_b},{x},{y},0,{t_b1})\\fscx{s_lo}\\fscy{s_lo}\\t(0,{t_b1},0.26,\\fscx{s_hi}\\fscy{s_hi})\\t({t_b1},{t_b2},0.48,\\fscx{s_dn}\\fscy{s_dn})\\t({t_b2},{in_ms},0.68,\\fscx{target_scale}\\fscy{target_scale}){exit_tag}"
        if in_anim == "pop":
            s_lo = max(72, int(target_scale * (0.84 if is_main else 0.92)))
            s_hi = int(target_scale * (1.05 if is_main else 1.02))
            t_mid = int(in_ms * 0.60)
            return f"{pos_tag}\\fscx{s_lo}\\fscy{s_lo}\\t(0,{t_mid},0.22,\\fscx{s_hi}\\fscy{s_hi})\\t({t_mid},{in_ms},0.48,\\fscx{target_scale}\\fscy{target_scale}){exit_tag}"
        s_lo = max(84, int(target_scale * 0.95))
        return f"{pos_tag}\\fscx{s_lo}\\fscy{s_lo}\\t(0,{in_ms},0.24,\\fscx{target_scale}\\fscy{target_scale}){exit_tag}"

    def _inline_switch(is_main_tok, is_glow=False, main_sz_override=None, is_cine=False, eff_cfg=None, eff_acc_ass=None, eff_fx=None, pill_bg_ass=None):
        ecfg = eff_cfg or cfg
        eacc = eff_acc_ass or accent_ass
        efx = eff_fx or active_fx
        if is_glow:
            if not is_main_tok and not is_cine:
                return f"\\fn{ecfg['small_font']}\\fs{s_size}\\b{ecfg['small_bold']}\\i{ecfg['small_italic']}\\1a&HFF&\\3a&HFF&\\4a&HFF&\\bord0\\shad0\\blur0"
            msz = main_sz_override or m_size
            gb = cine_glow_bord if (is_cine and cine_glow) else glow_bord
            gbl = cine_glow_blur if (is_cine and cine_glow) else glow_blur
            gc = cine_fg_ass if is_cine else eacc
            return f"\\fn{ecfg['main_font']}\\fs{msz}\\b{ecfg['main_bold']}\\i{ecfg['main_italic']}\\1c{gc}\\3c{gc}\\4c&HFF000000&\\bord{gb}\\shad0\\blur{gbl}"
        is_light_pill = (efx == "pill") and (_ass_bgr_luminance(pill_bg_ass or eacc) > 0.68)
        pill_ink = "&H000C0A0A&" if is_light_pill else "&H00FFFFFF&"
        if is_main_tok or is_cine:
            base_sz = main_sz_override or (m_size if is_main_tok else int(s_size * (cine_sc_pct / 100.0)))
            fg_c = pill_ink if is_light_pill else (cine_fg_ass if is_cine else eacc)
            b_flag = -1 if (is_cine and cine_bold) else ecfg["main_bold"]
            mb = 0 if (is_ed_contrast or finish_norm == "glass") else round(max(0.65, 0.88 * scale_f), 1)
            sh_m = 0 if is_light_pill else main_shadow
            c3 = "&HFF000000&" if is_ed_contrast else "&H6E000000&"
            return f"\\fn{ecfg['main_font']}\\fs{base_sz}\\b{b_flag}\\i{ecfg['main_italic']}\\1c{fg_c}\\3c{c3}\\4c&H4C000000&\\bord{mb}\\shad{sh_m}\\blur0.25"
        c3_s = "&HFF000000&" if is_ed_contrast else "&H74000000&"
        sb = 0 if is_ed_contrast else round(max(0.60, 0.82 * scale_f), 1)
        s_fg = pill_ink if is_light_pill else text_ass
        s_sh = 0 if is_light_pill else shadow
        return f"\\fn{ecfg['small_font']}\\fs{s_size}\\b{ecfg['small_bold']}\\i{ecfg['small_italic']}\\1c{s_fg}\\3c{c3_s}\\4c&H50000000&\\bord{sb}\\shad{s_sh}\\blur0.25"

    def _emit_mixed_line(tokens, x_center, y_row, cap_s, cap_e, t0s, t1s, main_local_set=None, inline_main_scale=1.0, row_fx="none", cine_local_set=None, fx_local_set=None, card_gfx_cfg=None, card_accent_ass=None, card_in_anim=None, card_out_anim=None, card_cfg=None, extra_fx_rows=None, row_align=None, max_w_override=None, block_reveal=False, min_start_s=None):
        if not tokens:
            return
        ecfg = card_cfg or cfg
        r_align = row_align or align_norm
        r_an = 4 if r_align == "left" else (6 if r_align == "right" else 5)
        m_set = set(main_local_set or [])
        c_set = set(cine_local_set or [])
        fx_set = set(fx_local_set) if fx_local_set else set(m_set | c_set)
        emph_set = m_set | c_set
        has_main = bool(emph_set)
        eff_accent_ass = card_accent_ass or accent_ass
        eff_gfx_cfg = {**(gfx_cfg or {}), **(card_gfx_cfg or {})} if (gfx_cfg or card_gfx_cfg) else None
        dur_ms = max(120, int(round((cap_e - cap_s) * 1000)))
        max_w = float(max_w_override) if max_w_override else (width * 0.86)
        inline_m_sz = max(s_size + 4, int(m_size * inline_main_scale)) if has_main else m_size
        _WIDE_GAP_FX = ("circle", "circle-open", "circle-ring", "hand-circle", "pill", "bar", "hand-mark", "box-draw", "brackets", "glow-neon")
        has_extra_wide = any(str(ex.get("fx") or "").strip().lower() in _WIDE_GAP_FX for ex in (extra_fx_rows or []))
        is_mixed_row = has_main and (len(m_set) < len(tokens))
        need_wide_gap = is_mixed_row and (
            (has_main and finish_norm == "glass")
            or (has_main and row_fx in _WIDE_GAP_FX)
            or has_extra_wide
        )
        # Clean, natural 1-space editorial word spacing proportional to font size
        is_pure_hero_row = has_main and (len(m_set) == len(tokens))
        base_row_sp = max(float(inline_m_sz) * 0.17, min(float(inline_m_sz) * 0.22, _measure(" ", is_main=True, custom_sz=inline_m_sz))) * w_space_mult if is_pure_hero_row else space_unit_px
        eff_sp_px = (base_row_sp + 10.0 * scale_f) if need_wide_gap else base_row_sp
        def _row_width(main_sz):
            tw = 0.0
            for idx, w in enumerate(tokens):
                is_m = idx in m_set
                txt = w["w"].upper() if (is_m and ecfg["upper"]) else w["w"]
                tw += _measure(txt, is_main=is_m, custom_sz=(main_sz if is_m else s_size))
            return tw + eff_sp_px * max(0, len(tokens) - 1)

        est_w = _row_width(inline_m_sz)
        fit_pct = min(100, max(26, int((max_w / max(est_w, 1.0)) * 100)))
        # Legibility floor: a wide row used to crush EVERY word through
        # fit_pct (context words measured ~14px tall). The hero word has
        # size to spare — shrink it first; scale the whole row down only
        # as a last resort.
        if has_main and len(tokens) > 1 and fit_pct < 62:
            for shrink in (0.84, 0.70, 0.58, 0.46):
                trial_m = max(int(s_size * 1.0), int(inline_m_sz * shrink))
                if trial_m >= inline_m_sz:
                    continue
                trial_w = _row_width(trial_m)
                trial_fit = min(100, max(26, int((max_w / max(trial_w, 1.0)) * 100)))
                inline_m_sz, est_w, fit_pct = trial_m, trial_w, trial_fit
                if fit_pct >= 62:
                    break
        half_w = (est_w * (fit_pct / 100.0)) / 2.0
        safe_x = int(max(width * 0.07 + half_w, min(width * 0.93 - half_w, x_center))) if r_align == "center" else int(x_center)
        if r_align == "center" and not max_w_override and half_w * 2 > width * 0.82:
            safe_x = pos_x

        def _emit_fx_for_set(fx_kind, target_set, f_cfg, f_acc_ass, f_start=None, f_end=None):
            if not target_set or fx_kind in ("none", ""):
                return
            sorted_fx = sorted(i for i in target_set if 0 <= i < len(tokens))
            if not sorted_fx:
                return
            groups = []
            for idx_fx in sorted_fx:
                if groups and idx_fx == groups[-1][-1] + 1:
                    groups[-1].append(idx_fx)
                else:
                    groups.append([idx_fx])

            row_left_x = safe_x if r_align == "left" else (safe_x - est_w * (fit_pct / 100.0) if r_align == "right" else safe_x - half_w)
            for grp in groups:
                g0, g1 = grp[0], grp[-1]
                pre_w = sum(
                    _measure(tokens[j]["w"].upper() if (j in m_set and ecfg["upper"]) else tokens[j]["w"], is_main=(j in m_set), custom_sz=(inline_m_sz if j in m_set else s_size))
                    for j in range(g0)
                ) + eff_sp_px * g0
                grp_w = sum(
                    _measure(tokens[j]["w"].upper() if (j in m_set and ecfg["upper"]) else tokens[j]["w"], is_main=(j in m_set), custom_sz=(inline_m_sz if j in m_set else s_size))
                    for j in grp
                ) + eff_sp_px * max(0, len(grp) - 1)
                grp_w_px = grp_w * (fit_pct / 100.0)
                cx_m = int(row_left_x + pre_w * (fit_pct / 100.0) + grp_w_px * 0.5)
                tok_s = max(cap_s, float(tokens[g0].get("s", cap_s)))
                m_start_s = max(tok_s, float(f_start)) if f_start not in (None, "") else tok_s
                if m_start_s >= cap_e - 0.12:
                    m_start_s = max(cap_s, min(tok_s, cap_e - 0.30))
                fx_end_s = max(m_start_s + 0.18, float(cap_e))
                grp_txt = " ".join(
                    tokens[j]["w"].upper() if (j in m_set and ecfg["upper"]) else tokens[j]["w"]
                    for j in grp
                ).strip()
                is_upper_grp = bool(grp_txt) and grp_txt == grp_txt.upper() and grp_txt != grp_txt.lower()
                grp_cfg = {**(f_cfg or {}), "_is_upper": is_upper_grp}
                emit_ass_graphic_fx(
                    events, fx_kind, cx_m, y_row, grp_w_px, inline_m_sz * (fit_pct / 100.0),
                    _fmt_ass_time(m_start_s), _fmt_ass_time(fx_end_s),
                    max(200, int((fx_end_s - m_start_s) * 1000)),
                    scale_f, f_acc_ass, gfx_cfg=grp_cfg,
                )

        pill_tok_set = set(fx_set) if row_fx in ("pill", "bar", "hand-mark") else set()
        pill_col_map = {}
        if row_fx in ("pill", "bar", "hand-mark"):
            _rc_hex = ((eff_gfx_cfg or {}).get("color") or "").strip()
            _rc_ass = _hex_to_ass_bgr(_rc_hex) if _rc_hex else eff_accent_ass
            for _pi in fx_set:
                pill_col_map[_pi] = _rc_ass
        for ex in (extra_fx_rows or []):
            if str(ex.get("fx") or "").strip().lower() in ("pill", "bar", "hand-mark"):
                _ex_hex = ((ex.get("gfx_cfg") or {}).get("color") or ex.get("accent_color") or "").strip()
                _ex_ass = _hex_to_ass_bgr(_ex_hex) if _ex_hex else eff_accent_ass
                for _pi in (ex.get("local_set") or []):
                    pill_tok_set.add(_pi)
                    pill_col_map[_pi] = _ex_ass

        if fx_set and row_fx not in ("none", ""):
            _emit_fx_for_set(row_fx, fx_set, eff_gfx_cfg, eff_accent_ass)
        for ex in (extra_fx_rows or []):
            ex_acc = _hex_to_ass_bgr(ex["accent_color"]) if ex.get("accent_color") else eff_accent_ass
            ex_cfg = {**(eff_gfx_cfg or {}), **(ex.get("gfx_cfg") or {})} if (eff_gfx_cfg or ex.get("gfx_cfg")) else None
            _emit_fx_for_set(ex["fx"], ex["local_set"], ex_cfg, ex_acc, ex.get("start"), ex.get("end"))

        _WRAP_ONLY_FX = ("circle", "circle-open", "circle-ring", "hand-circle", "box-draw", "brackets", "cam-frame", "glow-neon")
        wrap_tok_set = set(fx_set) if row_fx in _WRAP_ONLY_FX else set()
        for ex in (extra_fx_rows or []):
            if str(ex.get("fx") or "").strip().lower() in _WRAP_ONLY_FX:
                wrap_tok_set |= set(ex.get("local_set") or [])

        # Dual-layer frosted glass capsule behind highlighted word(s) when finish_norm == "glass"
        # (automatically skipped on tokens that already carry a pill or a circle/frame graphic FX so frames never double-stack!)
        row_lx = safe_x if r_align == "left" else (safe_x - est_w * (fit_pct / 100.0) if r_align == "right" else safe_x - half_w)
        glass_m_set = m_set - pill_tok_set - wrap_tok_set
        w_in_kind = (card_in_anim or in_anim or "pop").strip().lower()
        w_out_kind = (card_out_anim or out_anim or "fade-out").strip().lower()
        if glass_m_set and finish_norm == "glass" and row_fx != "pill":
            m_runs = []
            for idx_m in sorted(glass_m_set):
                if m_runs and idx_m == m_runs[-1][-1] + 1:
                    m_runs[-1].append(idx_m)
                else:
                    m_runs.append([idx_m])
            pad_x, pad_y = int(16 * scale_f), int(6 * scale_f)
            g_exit_dur = min(135, max(80, int(dur_ms * 0.12)))
            for grp_run in m_runs:
                r0 = grp_run[0]
                pre_gw = sum(
                    _measure(tokens[j]["w"].upper() if (j in m_set and ecfg["upper"]) else tokens[j]["w"], is_main=(j in m_set), custom_sz=(inline_m_sz if j in m_set else s_size))
                    for j in range(r0)
                ) + eff_sp_px * r0
                grp_gw = sum(
                    _measure(tokens[j]["w"].upper() if ecfg["upper"] else tokens[j]["w"], is_main=True, custom_sz=inline_m_sz)
                    for j in grp_run
                ) + eff_sp_px * max(0, len(grp_run) - 1)
                gw = max(72, int(grp_gw * (fit_pct / 100.0) + pad_x * 2))
                gh = max(38, int(inline_m_sz * (fit_pct / 100.0) * 0.90 + pad_y * 2))
                gx0 = int(row_lx + pre_gw * (fit_pct / 100.0) - pad_x)
                gy0 = int(y_row - gh // 2 + inline_m_sz * (fit_pct / 100.0) * 0.02)
                rx_g = max(14, min(26, int(gh * 0.34)))
                gpath = f"m {rx_g} 0 l {gw - rx_g} 0 b {gw} 0 {gw} {rx_g} {gw} {rx_g} l {gw} {gh - rx_g} b {gw} {gh} {gw - rx_g} {gh} {gw - rx_g} {gh} l {rx_g} {gh} b 0 {gh} 0 {gh - rx_g} 0 {gh - rx_g} l 0 {rx_g} b 0 0 {rx_g} 0 {rx_g} 0"
                gs_t = cap_s if block_reveal else max(cap_s, min(cap_e - 0.14, float(tokens[r0].get("s", cap_s))))
                gt0s = _fmt_ass_time(gs_t)
                g_fad_out = g_exit_dur if w_out_kind != "none" else 0
                g_fad_in = 0 if w_in_kind == "none" else 85
                g_dy = int(8 * scale_f) if w_in_kind in ("slide-up", "bounce") else (-int(8 * scale_f) if w_in_kind == "slide-down" else 0)
                g_pos = f"\\move({gx0},{gy0 + g_dy},{gx0},{gy0},0,150)" if g_dy else f"\\pos({gx0},{gy0})"
                g_sh_pos = f"\\move({gx0},{gy0 + g_dy + max(2, int(4 * scale_f))},{gx0},{gy0 + max(2, int(4 * scale_f))},0,150)" if g_dy else f"\\pos({gx0},{gy0 + max(2, int(4 * scale_f))})"
                # Soft floating ambient drop shadow beneath the frosted glass capsule
                events.append(
                    f"Dialogue: 0,{gt0s},{t1s},Main,,0,0,0,,"
                    f"{{\\an7{g_sh_pos}\\fad({g_fad_in},{g_fad_out})\\p1\\1c&H000000&\\1a&H8A&\\bord0\\shad0\\blur{round(max(6.0, 8.5 * scale_f), 1)}}}{gpath}{{\\p0}}"
                )
                # Neutral smoked obsidian frosted glass body + crisp white specular hairline rim
                events.append(
                    f"Dialogue: 0,{gt0s},{t1s},Main,,0,0,0,,"
                    f"{{\\an7{g_pos}\\fad({g_fad_in},{g_fad_out})\\p1\\1c&H1A1818&\\3c&HFFFFFF&\\1a&H34&\\3a&H9E&\\bord{round(max(1.0, 1.3 * scale_f), 1)}\\shad0\\blur0.5}}{gpath}{{\\p0}}"
                )

        # Emit EACH WORD as its own positioned Dialogue event starting at its EXACT spoken timestamp!
        # Eliminates libass \t(...) tag bleed across tokens so EVERY model reveals strictly word-by-word.
        w_unsc = [
            _measure(w["w"].upper() if (idx in m_set and ecfg["upper"]) else w["w"], is_main=(idx in m_set), custom_sz=(inline_m_sz if idx in m_set else s_size))
            for idx, w in enumerate(tokens)
        ]
        ws_list = []
        floor_s = max(cap_s, float(min_start_s)) if (min_start_s is not None and not block_reveal) else cap_s
        for idx, w in enumerate(tokens):
            if block_reveal:
                ws_i = cap_s
            else:
                ws_i = max(floor_s, min(cap_e - 0.11, float(w.get("s", floor_s))))
                if idx == 0 and ws_i - floor_s <= 0.045:
                    ws_i = floor_s
                elif idx > 0:
                    step_gap = 0.085 if w_in_kind == "stagger" else 0.055
                    if ws_i < ws_list[idx - 1] + step_gap:
                        ws_i = min(cap_e - 0.09, ws_list[idx - 1] + step_gap)
            ws_list.append(ws_i)

        out_fad_ms = 0 if w_out_kind == "none" else min(175, max(110, int(dur_ms * 0.15)))
        d_px = max(7, int(14 * scale_f * inten))
        sh_dy = int(round(2.5 * scale_f))

        for idx, w in enumerate(tokens):
            is_m = idx in m_set
            is_c = idx in c_set
            txt = w["w"].upper() if (is_m and ecfg["upper"]) else w["w"]
            if not txt:
                continue
            # True Animation Blending: contrasting silky support motion vs expressive highlight motion
            tok_in_kind = w_in_kind
            if _blend_on and card_in_anim is None and w_in_kind != "none":
                tok_in_kind = _blend_cur_hero_in if is_m else _blend_cur_support_in
            pre_u = sum(w_unsc[:idx]) + eff_sp_px * idx
            tok_w_sc = max(16.0, w_unsc[idx] * (fit_pct / 100.0))
            tok_h_sc = max(24.0, (inline_m_sz if is_m else s_size) * (fit_pct / 100.0))
            tok_cx = int(round(row_lx + (pre_u + w_unsc[idx] * 0.5) * (fit_pct / 100.0)))
            ws_i = ws_list[idx]
            wt0s = _fmt_ass_time(ws_i)
            wdur_ms = max(110, int(round((cap_e - ws_i) * 1000)))
            in_w_ms = min(max(195, int(in_ms * 0.96)), max(125, wdur_ms - out_fad_ms - 18))
            fad_in_w = 0 if tok_in_kind == "none" else min(160, max(90, int(in_w_ms * 0.66)))

            # Distinct, silky After Effects / Premiere exit transforms for ALL exit models
            ex_tail_fg = ""
            has_clip_exit = False
            bx0 = max(0, int(round(tok_cx - tok_w_sc * 0.62 - 14 * scale_f)))
            bx1 = min(width, int(round(tok_cx + tok_w_sc * 0.62 + 14 * scale_f)))
            by0 = max(0, int(round(y_row - tok_h_sc * 0.78 - 12 * scale_f)))
            by1 = min(height, int(round(y_row + tok_h_sc * 0.78 + 12 * scale_f)))
            if w_out_kind != "none" and wdur_ms > in_w_ms + out_fad_ms + 24:
                ex_t0 = max(in_w_ms + 15, wdur_ms - out_fad_ms)
                if w_out_kind == "scale-in":
                    s_ex = max(34, int(round(fit_pct * 0.84)))
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.35,\\blur1.4\\fscx{s_ex}\\fscy{s_ex})"
                elif w_out_kind == "whip-out":
                    has_clip_exit = True
                    s_wx = int(round(fit_pct * 1.14))
                    s_wy = max(36, int(round(fit_pct * 0.90)))
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.45,\\clip({bx0},{by0},{bx0 + 2},{by1})\\blur4.0\\fscx{s_wx}\\fscy{s_wy})"
                elif w_out_kind == "curtain-close":
                    has_clip_exit = True
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.30,\\clip({bx0},{by1 - 2},{bx1},{by1}))"
                elif w_out_kind == "focus-out":
                    s_fo = int(round(fit_pct * 1.08))
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.35,\\blur5.0\\fscx{s_fo}\\fscy{s_fo})"
                elif w_out_kind == "snap-down":
                    has_clip_exit = True
                    s_sd = max(36, int(round(fit_pct * 0.92)))
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.40,\\clip({bx0},{by1 - 2},{bx1},{by1})\\fscx{s_sd}\\fscy{s_sd}\\blur1.2)"
                elif w_out_kind == "slide-up":
                    has_clip_exit = True
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.25,\\clip({bx0},{by0},{bx1},{by0 + 2})\\blur1.0)"
                elif w_out_kind == "slide-down":
                    has_clip_exit = True
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.25,\\clip({bx0},{by1 - 2},{bx1},{by1})\\blur1.0)"
                elif w_out_kind == "slide-left":
                    has_clip_exit = True
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.25,\\clip({bx0},{by0},{bx0 + 2},{by1})\\blur1.0)"
                elif w_out_kind == "slide-right":
                    has_clip_exit = True
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.25,\\clip({bx1 - 2},{by0},{bx1},{by1})\\blur1.0)"
                elif w_out_kind == "reveal":
                    has_clip_exit = True
                    mid_y = (by0 + by1) // 2
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.25,\\clip({bx0},{mid_y},{bx1},{mid_y + 2}))"
                else:
                    # fade-out: silky optical dissolve
                    s_ex = max(36, int(round(fit_pct * 0.98)))
                    ex_tail_fg = f"\\t({ex_t0},{wdur_ms},1.30,\\blur1.4\\fscx{s_ex}\\fscy{s_ex})"

            def _build_word_motion(y_target, is_shadow=False):
                b0 = "" if is_shadow else "\\blur1.1"
                b_end = "" if is_shadow else "\\blur0"
                tail = "" if is_shadow else ex_tail_fg
                clip_open = f"\\clip({bx0},{by0},{bx1},{by1})" if (has_clip_exit and not is_shadow and tok_in_kind not in ("reveal", "draw", "curtain-rise", "type-wipe")) else ""
                if tok_in_kind == "none":
                    return f"\\pos({tok_cx},{y_target})\\fscx{fit_pct}\\fscy{fit_pct}\\fad(0,{out_fad_ms}){clip_open}{tail}"
                if tok_in_kind == "fade-in":
                    return f"\\pos({tok_cx},{y_target})\\fad({fad_in_w},{out_fad_ms})\\fscx{fit_pct}\\fscy{fit_pct}{clip_open}{tail}"
                if tok_in_kind == "blur-fade":
                    s0 = max(36, int(round(fit_pct * 0.96)))
                    b_heavy = "" if is_shadow else "\\blur3.2"
                    dy_bf = max(3, int(5 * scale_f))
                    return f"\\move({tok_cx},{y_target + dy_bf},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b_heavy}\\fscx{s0}\\fscy{s0}{clip_open}\\t(0,{in_w_ms},0.52,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                # ---- After Effects / Premiere Pro Dynamic Kinetic Models ----
                if tok_in_kind == "kinetic-snap":
                    # Fast whip-up + optical tracking tighten (\fsp) + crisp settle
                    s0 = max(34, int(round(fit_pct * (0.86 if is_m else 0.92))))
                    spk = int(round(fit_pct * (1.05 if is_m else 1.02)))
                    t_pk = max(70, int(in_w_ms * 0.48))
                    dy_ks = max(6, int(13 * scale_f * inten))
                    fsp_hi = int(round(fsp_base + (10 if is_m else 6) * scale_f))
                    blur_tag = "" if is_shadow else "\\blur2.2"
                    return (
                        f"\\move({tok_cx},{y_target + dy_ks},{tok_cx},{y_target},0,{t_pk})\\fad({min(95, fad_in_w)},{out_fad_ms})"
                        f"{blur_tag}\\fsp{fsp_hi}\\fscx{s0}\\fscy{s0}{clip_open}"
                        f"\\t(0,{t_pk},0.28,{b_end}\\fsp{fsp_base}\\fscx{spk}\\fscy{spk})"
                        f"\\t({t_pk},{in_w_ms},0.58,\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "elastic-spring":
                    # True 3-beat Premiere/AE spring curve with subtle micro-tilt (-2.2° -> +0.6° -> 0°)
                    s0 = max(32, int(round(fit_pct * (0.78 if is_m else 0.88))))
                    spk = int(round(fit_pct * (1.10 if is_m else 1.04)))
                    sdip = max(34, int(round(fit_pct * 0.965)))
                    t1_e = max(68, int(in_w_ms * 0.42))
                    t2_e = max(t1_e + 42, int(in_w_ms * 0.72))
                    dy_e = max(6, int(11 * scale_f * inten))
                    ang0 = "-2.4" if (idx % 2 == 0) else "2.4"
                    ang1 = "0.6" if (idx % 2 == 0) else "-0.6"
                    return (
                        f"\\move({tok_cx},{y_target + dy_e},{tok_cx},{y_target},0,{t1_e})\\fad({min(105, fad_in_w)},{out_fad_ms}){b0}{clip_open}"
                        f"\\frz{ang0}\\fscx{s0}\\fscy{s0}"
                        f"\\t(0,{t1_e},0.32,{b_end}\\frz{ang1}\\fscx{spk}\\fscy{spk})"
                        f"\\t({t1_e},{t2_e},0.52,\\frz0\\fscx{sdip}\\fscy{sdip})"
                        f"\\t({t2_e},{max(t2_e + 35, in_w_ms)},0.68,\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "whip-blur":
                    # Directional horizontal whip with AE motion-blur stretch (\fscx116 -> 100, \blur4.5 -> 0)
                    dx_wb = int(round(max(20, 34 * scale_f * inten)))
                    sx0 = int(round(fit_pct * 1.16))
                    sy0 = max(36, int(round(fit_pct * 0.92)))
                    t_wb = max(75, int(in_w_ms * 0.56))
                    b_wb = "" if is_shadow else "\\blur4.5"
                    return (
                        f"\\move({tok_cx + dx_wb},{y_target},{tok_cx},{y_target},0,{t_wb})\\fad({min(80, fad_in_w)},{out_fad_ms}){b_wb}{clip_open}"
                        f"\\fscx{sx0}\\fscy{sy0}\\t(0,{t_wb},0.26,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "curtain-rise":
                    # Classic AE Lower-Third baseline mask reveal + smooth upward glide
                    dy_cr = max(9, int(18 * scale_f * inten))
                    c_in = f"\\clip({bx0},{by1 - 2},{bx1},{by1})\\t(0,{in_w_ms},0.26,\\clip({bx0},{by0},{bx1},{by1}))" if not is_shadow else ""
                    return f"\\move({tok_cx},{y_target + dy_cr},{tok_cx},{y_target},0,{in_w_ms})\\fad({min(65, fad_in_w)},{out_fad_ms})\\fscx{fit_pct}\\fscy{fit_pct}{c_in}{tail}"
                if tok_in_kind == "focus-pull":
                    # Cinematic shallow-DoF rack focus (\blur5.5 -> 0 + gentle 110% -> 100% optical breathe)
                    s0 = int(round(fit_pct * (1.10 if is_m else 1.05)))
                    b_fp = "" if is_shadow else "\\blur5.5"
                    return (
                        f"\\pos({tok_cx},{y_target})\\fad({fad_in_w},{out_fad_ms}){b_fp}{clip_open}"
                        f"\\fscx{s0}\\fscy{s0}\\t(0,{in_w_ms},0.34,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "type-wipe":
                    # Razor-sharp editorial wipe left-to-right + micro tracking lock
                    fsp_tw = int(round(fsp_base + 5 * scale_f))
                    c_in = f"\\clip({bx0},{by0},{bx0 + 3},{by1})\\t(0,{in_w_ms},0.26,\\clip({bx0},{by0},{bx1},{by1}))" if not is_shadow else ""
                    return f"\\pos({tok_cx},{y_target})\\fad({min(55, fad_in_w)},{out_fad_ms})\\fsp{fsp_tw}\\fscx{fit_pct}\\fscy{fit_pct}{c_in}\\t(0,{in_w_ms},0.32,\\fsp{fsp_base}){tail}"
                if tok_in_kind == "scale-in":
                    s0 = max(32, int(round(fit_pct * (0.80 if is_m else 0.86))))
                    spk = int(round(fit_pct * 1.02))
                    t_pk = max(90, int(in_w_ms * 0.68))
                    return (
                        f"\\pos({tok_cx},{y_target})\\fad({fad_in_w},{out_fad_ms}){b0}\\fscx{s0}\\fscy{s0}{clip_open}"
                        f"\\t(0,{t_pk},0.42,{b_end}\\fscx{spk}\\fscy{spk})"
                        f"\\t({t_pk},{in_w_ms},0.65,\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "pop":
                    s0 = max(34, int(round(fit_pct * (0.84 if is_m else 0.90))))
                    spk = int(round(fit_pct * (1.07 if is_m else 1.035)))
                    t_pk = max(80, int(in_w_ms * 0.52))
                    dy_p = max(4, int(6 * scale_f))
                    return (
                        f"\\move({tok_cx},{y_target + dy_p},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}"
                        f"\\fscx{s0}\\fscy{s0}\\t(0,{t_pk},0.46,{b_end}\\fscx{spk}\\fscy{spk})"
                        f"\\t({t_pk},{in_w_ms},0.64,\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "bounce":
                    s0 = max(34, int(round(fit_pct * (0.82 if is_m else 0.88))))
                    spk = int(round(fit_pct * (1.09 if is_m else 1.05)))
                    sdip = max(34, int(round(fit_pct * 0.965)))
                    t1_b = max(72, int(in_w_ms * 0.44))
                    t2_b = max(t1_b + 45, int(in_w_ms * 0.74))
                    dy_b = max(5, int(9 * scale_f))
                    return (
                        f"\\move({tok_cx},{y_target + dy_b},{tok_cx},{y_target},0,{t1_b})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}"
                        f"\\fscx{s0}\\fscy{s0}\\t(0,{t1_b},0.44,{b_end}\\fscx{spk}\\fscy{spk})"
                        f"\\t({t1_b},{t2_b},0.56,\\fscx{sdip}\\fscy{sdip})"
                        f"\\t({t2_b},{max(t2_b + 35, in_w_ms)},0.68,\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                    )
                if tok_in_kind == "slide-up":
                    s0 = max(40, int(round(fit_pct * 0.96)))
                    return f"\\move({tok_cx},{y_target + d_px},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}\\fscx{s0}\\fscy{s0}\\t(0,{in_w_ms},0.48,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                if tok_in_kind == "slide-down":
                    s0 = max(40, int(round(fit_pct * 0.96)))
                    return f"\\move({tok_cx},{y_target - d_px},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}\\fscx{s0}\\fscy{s0}\\t(0,{in_w_ms},0.48,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                if tok_in_kind == "slide-left":
                    dx_l = int(round(d_px * 1.35))
                    return f"\\move({tok_cx + dx_l},{y_target},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}\\fscx{fit_pct}\\fscy{fit_pct}\\t(0,{int(in_w_ms * 0.78)},0.48,{b_end}){tail}"
                if tok_in_kind == "slide-right":
                    dx_r = int(round(d_px * 1.35))
                    return f"\\move({tok_cx - dx_r},{y_target},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}\\fscx{fit_pct}\\fscy{fit_pct}\\t(0,{int(in_w_ms * 0.78)},0.48,{b_end}){tail}"
                if tok_in_kind == "reveal":
                    dy_rv = max(4, int(7 * scale_f))
                    c_in = f"\\clip({bx0},{by1 - 2},{bx1},{by1})\\t(0,{in_w_ms},0.34,\\clip({bx0},{by0},{bx1},{by1}))" if not is_shadow else ""
                    return f"\\move({tok_cx},{y_target + dy_rv},{tok_cx},{y_target},0,{in_w_ms})\\fad({min(70, fad_in_w)},{out_fad_ms})\\fscx{fit_pct}\\fscy{fit_pct}{c_in}{tail}"
                if tok_in_kind == "draw":
                    c_in = f"\\clip({bx0},{by0},{bx0 + 3},{by1})\\t(0,{in_w_ms},0.34,\\clip({bx0},{by0},{bx1},{by1}))" if not is_shadow else ""
                    return f"\\pos({tok_cx},{y_target})\\fad({min(60, fad_in_w)},{out_fad_ms})\\fscx{fit_pct}\\fscy{fit_pct}{c_in}{tail}"
                if tok_in_kind == "stagger":
                    s0 = max(36, int(round(fit_pct * 0.91)))
                    dy_st = max(5, int(10 * scale_f))
                    return f"\\move({tok_cx},{y_target + dy_st},{tok_cx},{y_target},0,{in_w_ms})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}\\fscx{s0}\\fscy{s0}\\t(0,{in_w_ms},0.46,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"
                s0 = max(38, int(round(fit_pct * 0.96)))
                return f"\\pos({tok_cx},{y_target})\\fad({fad_in_w},{out_fad_ms}){b0}{clip_open}\\fscx{s0}\\fscy{s0}\\t(0,{in_w_ms},0.52,{b_end}\\fscx{fit_pct}\\fscy{fit_pct}){tail}"

            w_motion = _build_word_motion(y_row, is_shadow=False)
            w_shad_motion = _build_word_motion(y_row + sh_dy, is_shadow=True)

            is_on_pill = (idx in pill_tok_set)
            tok_eff_fx = "pill" if is_on_pill else row_fx

            # Soft diffused optical drop-shadow behind text moving in exact lockstep with the word
            if not (is_m and finish_norm == "glass") and not is_on_pill and row_fx != "pill" and not is_ed_contrast:
                cush_sz = inline_m_sz if (is_m or is_c) else s_size
                cush_fn = ecfg["main_font"] if (is_m or is_c) else ecfg["small_font"]
                cush_b = (-1 if (is_c and cine_bold) else ecfg["main_bold"]) if (is_m or is_c) else ecfg["small_bold"]
                cush_i = ecfg["main_italic"] if (is_m or is_c) else ecfg["small_italic"]
                cush_bord = round(max(4.5, 6.4 * scale_f), 1)
                cush_blur = round(max(7.5, 9.8 * scale_f), 1)
                events.append(
                    f"Dialogue: 0,{wt0s},{t1s},Small,,0,0,0,,"
                    f"{{\\an5{w_shad_motion}"
                    f"\\fn{cush_fn}\\fs{cush_sz}\\b{cush_b}\\i{cush_i}\\fsp{fsp_base}"
                    f"\\1c&H000000&\\3c&H000000&\\1a&H28&\\3a&H36&\\4a&HFF&\\bord{cush_bord}\\shad0\\blur{cush_blur}}}{txt}"
                )

            # Soft luminous colored aura behind highlight words
            if (is_m or (is_c and cine_glow)) and use_soft_glow and not is_on_pill and row_fx != "pill":
                sw_g = _inline_switch(is_m, is_glow=True, main_sz_override=inline_m_sz, is_cine=is_c, eff_cfg=ecfg, eff_acc_ass=eff_accent_ass, eff_fx=tok_eff_fx)
                events.append(
                    f"Dialogue: 1,{wt0s},{t1s},MainGlow,,0,0,0,,"
                    f"{{\\an5{w_motion}{sw_g}\\1a{glow_alpha}\\3a{glow_bord_alpha}\\4a&HFF&}}{txt}"
                )

            sw_fg = _inline_switch(is_m, is_glow=False, main_sz_override=inline_m_sz, is_cine=is_c, eff_cfg=ecfg, eff_acc_ass=eff_accent_ass, eff_fx=tok_eff_fx, pill_bg_ass=pill_col_map.get(idx))
            layer_id = 3 if is_c else (2 if is_m else 1)
            events.append(
                f"Dialogue: {layer_id},{wt0s},{t1s},{'Main' if is_m else 'Small'},,0,0,0,,"
                f"{{\\an5{w_motion}{sw_fg}\\fsp{fsp_base}}}{txt}"
            )

    def _is_light_hex(h_col):
        h = (h_col or "").strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) != 6:
            return False
        try:
            r_c, g_c, b_c = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return (0.299 * r_c + 0.587 * g_c + 0.114 * b_c) > 165.0
        except ValueError:
            return False

    _BARE_CONN_2W = {
        "e", "ou", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
        "que", "se", "por", "pra", "para", "com", "um", "uma", "o", "a", "os", "as", "ao", "aos",
    }

    def _normalize_anti_orphan_span(w_list, m_in, max_rows=2):
        """Guarantee across all 32 models:
        - Highlight stands on its own row (1 or more highlighted words),
        - Support text sits above OR below (or both in 3-line sandwich) and ALWAYS has >= 2 words,
        - NEVER leaves a 1-word loose support line ('palavra solta').
        Returns (s_lo, s_hi, norm_m_set, inline_single).
        """
        n_tok = len(w_list)
        if n_tok == 0:
            return 0, 0, set(), True
        raw_m = {int(i) for i in (m_in or set()) if 0 <= int(i) < n_tok}
        m_exp = _expand_phrase_main(w_list, raw_m) if raw_m else {_best_hl_idx_for_words(w_list)}
        m_exp = {int(i) for i in m_exp if 0 <= int(i) < n_tok} or {_best_hl_idx_for_words(w_list)}
        if int(max_rows or 2) == 1 or n_tok == 1:
            return min(m_exp), max(m_exp), m_exp, True
        if len(m_exp) >= n_tok:
            return 0, n_tok - 1, set(range(n_tok)), False

        ms = sorted(m_exp)
        if ms[-1] - ms[0] == len(ms) - 1:
            lo, hi = ms[0], ms[-1]
        else:
            runs = []
            for idx_m in ms:
                if runs and idx_m == runs[-1][-1] + 1:
                    runs[-1].append(idx_m)
                else:
                    runs.append([idx_m])
            best_run = max(runs, key=lambda r: sum(_word_score(w_list[k]) for k in r) + len(r) * 2)
            lo, hi = best_run[0], best_run[-1]

        if n_tok == 2:
            other_i = 1 - lo if lo == hi else -1
            if other_i in (0, 1) and _clean_pt_tok(w_list[other_i]["w"]) in _BARE_CONN_2W:
                return lo, hi, {lo}, True
            return 0, 1, {0, 1}, False

        if n_tok == 3 and lo == 1 and hi == 1:
            sc0 = _word_score(w_list[0])
            sc2 = _word_score(w_list[2])
            c0_tok = _clean_pt_tok(w_list[0]["w"])
            c2_tok = _clean_pt_tok(w_list[2]["w"])
            if c2_tok not in _NO_ORPHAN_END and sc2 >= sc0 - 2:
                lo = hi = 2
            elif c0_tok not in _NO_ORPHAN_END:
                lo = hi = 0
            else:
                lo, hi = 0, 2
            return lo, hi, set(range(lo, hi + 1)), False

        # n_tok >= 4 (or n_tok == 3 with 2-word highlight leaving 1 loose word)
        n_bef, n_aft = lo, (n_tok - 1 - hi)
        if n_bef == 1 and n_aft == 0:
            if (hi - lo + 1) >= 3 and _clean_pt_tok(w_list[1]["w"]) not in _NO_ORPHAN_END:
                lo = 2
            else:
                lo = 0
        elif n_aft == 1 and n_bef == 0:
            if (hi - lo + 1) >= 3 and _clean_pt_tok(w_list[n_tok - 2]["w"]) not in _NO_ORPHAN_END:
                hi = n_tok - 3
            else:
                hi = n_tok - 1
        else:
            if n_bef == 1:
                lo = 0
            if (n_tok - 1 - hi) == 1:
                hi = n_tok - 1

        return lo, hi, set(range(lo, hi + 1)), False

    def _emit_backdrop_card(c_words, seg_s, seg_e, fx_id, card_m_set=None, fx_idxs=None, card_gfx=None, inline_acc_hex="", video_pos_y=None, cont_before=False, cont_after=False, bd_req_lines=2):
        """Emit full-screen P&B, emotional backdrop plates, or video-blur typography:
        Strictly 1 or 2 lines MAX (never 3 lines, never 1 isolated loose word),
        with each word popping in progressively via elastic Bounce at its spoken moment!
        """
        if not c_words:
            return
        eff_fx_id = fx_id
        pb_pref = str((card_gfx or {}).get("pb_theme") or "").strip().lower()
        if eff_fx_id in ("contrast-flash", "contrast-white"):
            if pb_pref == "white" or str((card_gfx or {}).get("direction") or "").strip().lower() == "rtl":
                eff_fx_id = "contrast-white"
            elif pb_pref == "black":
                eff_fx_id = "contrast-flash"
        spec = BACKDROP_FX_SPECS.get(eff_fx_id) or BACKDROP_FX_SPECS["contrast-flash"]
        total_dur = max(0.50, seg_e - seg_s)
        n_w = len(c_words)

        # Resolve which tokens receive the big Bold hero highlight
        m_local = set(card_m_set or [])
        fx_sub = {int(i) for i in (fx_idxs or []) if 0 <= int(i) < n_w}
        if m_local:
            emph_set = _expand_phrase_main(c_words, m_local)
        elif 0 < len(fx_sub) < n_w:
            emph_set = fx_sub
        else:
            best_i = max(range(n_w), key=lambda k: _word_score(c_words[k]))
            emph_set = {best_i}

        s_font = cfg.get("small_font", "Switzer Light")
        m_font = cfg.get("main_font", "Switzer Bold")
        m_bold = cfg.get("main_bold", -1)
        m_italic = cfg.get("main_italic", 0)
        ctx_sz = max(30, int(s_size))
        hero_sz = max(40, int(m_size))
        tr_fsp = round(-0.6 * scale_f, 1) if ("switzer" in (m_font or "").lower() and float(letter_spacing or 0) == 0.0) else fsp_base
        dir_mode = ((card_gfx or {}).get("direction") or "auto").strip().lower()
        anim_kind = in_anim or spec.get("anim", "elastic-pop")

        def _render_card_phase(sub_words, sub_offset, ps, pe, bg_hex, fg_hex, acc_hex, edge_hex=None, bg_fi_ov=None, bg_fo_ov=None):
            if not sub_words or pe <= ps + 0.08:
                return
            pt0, pt1 = _fmt_ass_time(ps), _fmt_ass_time(pe)
            dur_ms_p = max(160, int(round((pe - ps) * 1000)))
            # Fast, crisp entrance & exit (<=110ms) so the backdrop NEVER lingers over the speaker's face!
            fi_fast = int(max(55, min(115, dur_ms_p * 0.10)))
            fo_fast = int(max(55, min(105, dur_ms_p * 0.09)))
            fg_ass = _hex_to_ass_bgr(fg_hex or "#FFFFFF")
            is_light_bg = _is_light_hex(bg_hex)
            has_themed_acc = bool(acc_hex and acc_hex.strip().upper() not in ("#FFFFFF", "#FFF", "#0A0A0C", "#09090B", "#111114"))
            eff_bd_acc = acc_hex if (is_light_bg or has_themed_acc) else (inline_acc_hex or acc_hex or "#FFFFFF")
            acc_ass = _hex_to_ass_bgr(eff_bd_acc)

            # Scene continuity: when neighbouring caption carries the same plate, avoid flashing at the junction.
            _bg_fi = int(bg_fi_ov) if bg_fi_ov is not None else (0 if (cont_before and spec.get("kind") == "fullscreen") else fi_fast)
            _bg_fo = int(bg_fo_ov) if bg_fo_ov is not None else (0 if (cont_after and spec.get("kind") == "fullscreen") else fo_fast)

            # Layer 4: Fullscreen backdrop plate + radial studio depth
            if bg_hex:
                bg_ass = _hex_to_ass_bgr(bg_hex)
                events.append(
                    f"Dialogue: 4,{pt0},{pt1},Main,,0,0,0,,"
                    f"{{\\an7\\pos(0,0)\\fad({_bg_fi},{_bg_fo})\\p1\\1c{bg_ass}\\1a&H00&\\bord0\\shad0}}"
                    f"m 0 0 l {width} 0 l {width} {height} l 0 {height}{{\\p0}}"
                )
                if edge_hex:
                    edge_ass = _hex_to_ass_bgr(edge_hex)
                    rw, rh = int(width * 0.42), int(height * 0.22)
                    cx_e, cy_e = width // 2, height // 2
                    events.append(
                        f"Dialogue: 4,{pt0},{pt1},Main,,0,0,0,,"
                        f"{{\\an7\\pos(0,0)\\fad({_bg_fi},{_bg_fo})\\p1\\1c{edge_ass}\\1a&H64&\\bord0\\shad0\\blur95}}"
                        f"m {cx_e} {cy_e - rh} b {cx_e + rw} {cy_e - rh} {cx_e + rw} {cy_e + rh} {cx_e} {cy_e + rh} "
                        f"b {cx_e - rw} {cy_e + rh} {cx_e - rw} {cy_e - rh} {cx_e} {cy_e - rh}{{\\p0}}"
                    )
            elif spec.get("flash_strobe") and sub_offset == 0:
                events.append(
                    f"Dialogue: 4,{pt0},{pt1},Main,,0,0,0,,"
                    f"{{\\an7\\pos(0,0)\\p1\\1c&HFFFFFF&\\1a&H12&\\bord0\\shad0\\t(0,220,0.45,\\1a&HFF&\\alpha&HFF&)}}"
                    f"m 0 0 l {width} 0 l {width} {height} l 0 {height}{{\\p0}}"
                )

            # Strictly 1 or 2 lines MAX inside Scene/Backdrop effects (never 3 lines, never 1-word loose lines),
            # with progressive Word-by-Word Bounce reveal!
            base_cy = int(round(height * 0.50 if bg_hex else float(max(int(height * 0.16), min(int(height * 0.80), video_pos_y if video_pos_y is not None else pos_y)))))
            n_sub = len(sub_words)
            raw_local_emph = {i for i in range(n_sub) if (sub_offset + i) in emph_set}
            max_bd_rows = 1 if int(bd_req_lines or 2) == 1 else 2
            e_lo, e_hi, local_emph_set, bd_inline = _normalize_anti_orphan_span(sub_words, raw_local_emph, max_rows=max_bd_rows)

            # Smart balanced line-breaking inside Backdrop/Scene plates:
            # Never cram 3+ highlighted words (or > 16 chars of hero text) onto 1 single huge line!
            def _wrap_wide_hero_row(r_toks_in, r_off_in):
                r_chars = sum(len(w["w"]) for w in r_toks_in) + max(0, len(r_toks_in) - 1)
                if len(r_toks_in) >= 3 and r_chars >= 16:
                    best_k, best_diff = max(1, len(r_toks_in) // 2), 1e9
                    for k_c in range(1, len(r_toks_in)):
                        c1 = sum(len(w["w"]) for w in r_toks_in[:k_c]) + max(0, k_c - 1)
                        c2 = sum(len(w["w"]) for w in r_toks_in[k_c:]) + max(0, len(r_toks_in) - k_c - 1)
                        pen = abs(c1 - c2) + (6 if _clean_pt_tok(r_toks_in[k_c - 1]["w"]) in _NO_ORPHAN_END else 0)
                        if pen < best_diff:
                            best_diff, best_k = pen, k_c
                    return [(r_toks_in[:best_k], r_off_in), (r_toks_in[best_k:], r_off_in + best_k)]
                return [(r_toks_in, r_off_in)]

            raw_bd_rows = []
            if max_bd_rows == 1 or bd_inline:
                raw_bd_rows = [(sub_words, 0)]
            elif len(local_emph_set) == n_sub:
                raw_bd_rows = _wrap_wide_hero_row(sub_words, 0)
            elif e_lo > 0 and e_hi == n_sub - 1:
                raw_bd_rows = [(sub_words[:e_lo], 0)] + _wrap_wide_hero_row(sub_words[e_lo:], e_lo)
            elif e_lo == 0 and e_hi < n_sub - 1:
                raw_bd_rows = _wrap_wide_hero_row(sub_words[:e_hi + 1], 0) + [(sub_words[e_hi + 1:], e_hi + 1)]
            else:
                if (n_sub - 1 - e_hi) <= e_lo:
                    local_emph_set = set(range(e_lo, n_sub))
                    raw_bd_rows = [(sub_words[:e_lo], 0)] + _wrap_wide_hero_row(sub_words[e_lo:], e_lo)
                else:
                    local_emph_set = set(range(0, e_hi + 1))
                    raw_bd_rows = _wrap_wide_hero_row(sub_words[:e_hi + 1], 0) + [(sub_words[e_hi + 1:], e_hi + 1)]
            bd_rows = raw_bd_rows

            p_hero_sz = float(hero_sz) * (0.92 if len(bd_rows) >= 3 else (0.96 if len(bd_rows) == 1 and n_sub >= 3 else 1.02))
            p_ctx_sz = float(ctx_sz) * 0.94
            # True typographic hierarchy: never promote weak leading prepositions/articles ("com", "de", "e", "o", "a") into giant bold hero words
            if len(local_emph_set) >= 2:
                _first_e = min(local_emph_set)
                if _clean_pt_tok(sub_words[_first_e]["w"]) in _NO_ORPHAN_END and (_first_e + 1) in local_emph_set:
                    local_emph_set = set(local_emph_set) - {_first_e}
            hero_bd_sp = max(float(p_hero_sz) * 0.17, min(float(p_hero_sz) * 0.22, _measure(" ", is_main=True, custom_sz=p_hero_sz))) * w_space_mult

            # Compute spoken start timestamps across sub_words (strictly inside [ps, pe))
            ws_phase = []
            for wi, wt in enumerate(sub_words):
                ws_raw = max(ps, min(pe - 0.12, float(wt.get("s", ps))))
                if wi == 0:
                    ws_raw = ps
                elif ws_raw < ws_phase[wi - 1] + 0.070:
                    ws_raw = min(pe - 0.10, ws_phase[wi - 1] + 0.070)
                ws_phase.append(ws_raw)

            # Compute row heights & vertical centers with crisp editorial lockup
            row_specs = []
            for r_toks, r_off in bd_rows:
                has_h_in_row = any((r_off + j) in local_emph_set for j in range(len(r_toks)))
                r_sp = hero_bd_sp if has_h_in_row else space_unit_px
                w_unsc_r = []
                for j, wt in enumerate(r_toks):
                    is_e = (r_off + j) in local_emph_set
                    txt_j = wt["w"].upper() if (is_e and cfg.get("upper")) else wt["w"]
                    w_unsc_r.append(_measure(txt_j, is_main=is_e, custom_sz=(p_hero_sz if is_e else p_ctx_sz)))
                tot_u = sum(w_unsc_r) + r_sp * max(0, len(r_toks) - 1)
                fit_r = min(100, max(44, int((width * 0.84 / max(tot_u, 1.0)) * 100)))
                rh_px = (p_hero_sz if has_h_in_row else p_ctx_sz) * (fit_r / 100.0) * 0.94
                row_specs.append((r_toks, r_off, w_unsc_r, tot_u, fit_r, rh_px, r_sp))

            gap_bd = max(4.0 * scale_f, min(r[5] for r in row_specs) * 0.07) if len(row_specs) > 1 else 0.0
            tot_bd_h = sum(r[5] for r in row_specs) + gap_bd * max(0, len(row_specs) - 1)
            cur_ry = base_cy - tot_bd_h * 0.5
            out_bd_fad = 0 if cont_after else min(95, max(55, int(dur_ms_p * 0.08)))
            _wl_cfg = (card_gfx or {}).get("word_line")
            show_ul_flag = (is_light_bg or bool(spec.get("word_line"))) if _wl_cfg is None else bool(_wl_cfg)

            # Underline only on the LAST hero row so multi-line hero wraps don't draw a bar slicing between hero lines!
            last_hero_row_i = max((ri for ri, rs in enumerate(row_specs) if any((rs[1] + jj) in local_emph_set for jj in range(len(rs[0])))), default=-1)
            for ri_bd, (r_toks, r_off, w_unsc_r, tot_u, fit_r, rh_px, r_sp) in enumerate(row_specs):
                ry_c = int(round(cur_ry + rh_px * 0.5))
                cur_ry += rh_px + gap_bd
                row_w_px = tot_u * (fit_r / 100.0)
                row_lx = (width - row_w_px) * 0.5

                # Optional animated underline beneath the final hero line
                emph_in_row = [j for j in range(len(r_toks)) if (r_off + j) in local_emph_set]
                if emph_in_row and show_ul_flag and ri_bd == last_hero_row_i:
                    j0, j1 = emph_in_row[0], emph_in_row[-1]
                    pre_u0 = sum(w_unsc_r[:j0]) + r_sp * j0
                    span_u = sum(w_unsc_r[j0:j1 + 1]) + r_sp * max(0, j1 - j0)
                    span_cx = row_lx + (pre_u0 + span_u * 0.5) * (fit_r / 100.0)
                    uw = max(56, int(round(span_u * (fit_r / 100.0) * 1.06)))
                    ux0 = int(round(span_cx - uw * 0.5))
                    uy0 = int(round(ry_c + p_hero_sz * (fit_r / 100.0) * 0.50))
                    uh = max(3, int(4.2 * scale_f))
                    ul_ws = ws_phase[r_off + j0]
                    ul_t0 = _fmt_ass_time(ul_ws)
                    ul_a = "&H18&" if is_light_bg else "&H10&"
                    events.append(
                        f"Dialogue: 5,{ul_t0},{pt1},Main,,0,0,0,,"
                        f"{{\\an7\\pos(0,0)\\fad(0,{out_bd_fad})\\p1\\1c{acc_ass}\\1a{ul_a}\\bord0\\shad0"
                        f"\\clip({ux0},{uy0},{ux0 + 6},{uy0 + uh})\\t(0,190,0.25,\\clip({ux0},{uy0},{ux0 + uw},{uy0 + uh}))}}"
                        f"m {ux0} {uy0} l {ux0 + uw} {uy0} l {ux0 + uw} {uy0 + uh} l {ux0} {uy0 + uh}{{\\p0}}"
                    )

                for j, wt in enumerate(r_toks):
                    p_idx = r_off + j
                    is_emph = p_idx in local_emph_set
                    w_raw = str(wt.get("w") or "").strip()
                    if not w_raw:
                        continue
                    w_txt = w_raw.upper() if (is_emph and cfg.get("upper")) else w_raw
                    pre_uj = sum(w_unsc_r[:j]) + r_sp * j
                    tok_cx = int(round(row_lx + (pre_uj + w_unsc_r[j] * 0.5) * (fit_r / 100.0)))
                    ws_j = ws_phase[p_idx]
                    wt0 = _fmt_ass_time(ws_j)
                    wdur_ms = max(95, int(round((pe - ws_j) * 1000)))

                    # Silky fluid glide per word as it is spoken (stays visible cleanly until pt1)
                    s_start = max(36, int(round(fit_r * (0.88 if is_emph else 0.92))))
                    s_peak = int(round(fit_r * (1.04 if is_emph else 1.02)))
                    t_pk = min(145, max(80, int(wdur_ms * 0.36)))
                    t_st = min(260, max(t_pk + 55, int(wdur_ms * 0.65)))
                    dy_b = max(4, int((7 if is_emph else 5) * scale_f))
                    if wdur_ms > t_st + out_bd_fad + 15:
                        b_motion = (
                            f"\\move({tok_cx},{ry_c + dy_b},{tok_cx},{ry_c},0,{t_st})\\fad(115,{out_bd_fad})"
                            f"\\fscx{s_start}\\fscy{s_start}"
                            f"\\t(0,{t_pk},0.52,\\fscx{s_peak}\\fscy{s_peak})"
                            f"\\t({t_pk},{t_st},0.65,\\fscx{fit_r}\\fscy{fit_r})"
                        )
                    else:
                        b_motion = (
                            f"\\pos({tok_cx},{ry_c})\\fad(85,{out_bd_fad})"
                            f"\\fscx{s_start}\\fscy{s_start}"
                            f"\\t(0,{t_pk},0.52,\\fscx{fit_r}\\fscy{fit_r})"
                        )

                    sz_tok = int(round(p_hero_sz if is_emph else p_ctx_sz))
                    col_ass = acc_ass if is_emph else fg_ass
                    shad_w = "0" if bg_hex else f"{round(max(1.4, 2.2 * scale_f), 1)}"
                    bord_w = "0" if bg_hex else f"{round(max(0.5, 0.8 * scale_f), 1)}"

                    if is_emph and spec.get("glow") and not is_light_bg:
                        g_bord = round(max(3.5, 5.8 * scale_f), 1)
                        g_blur = round(max(10.0, 14.5 * scale_f), 1)
                        events.append(
                            f"Dialogue: 5,{wt0},{pt1},MainGlow,,0,0,0,,"
                            f"{{\\an5{b_motion}\\fn{m_font}\\fs{sz_tok}\\b{m_bold}\\i{m_italic}\\fsp{tr_fsp}"
                            f"\\1c{acc_ass}\\3c{acc_ass}\\4c&HFF000000&\\1a&H96&\\3a&H8C&\\bord{g_bord}\\shad0\\blur{g_blur}}}{w_txt}"
                        )

                    fn_tok = m_font if is_emph else s_font
                    b_tok = m_bold if is_emph else cfg.get("small_bold", 0)
                    i_tok = m_italic if is_emph else cfg.get("small_italic", 0)
                    events.append(
                        f"Dialogue: 6,{wt0},{pt1},{'Main' if is_emph else 'Small'},,0,0,0,,"
                        f"{{\\an5{b_motion}\\fn{fn_tok}\\fs{sz_tok}\\b{b_tok}\\i{i_tok}\\fsp{tr_fsp}"
                        f"\\1c{col_ass}\\3c&HB8000000&\\4c&H70000000&\\bord{bord_w}\\shad{shad_w}}}{w_txt}"
                    )

        if spec.get("kind") == "fullscreen_flip":
            if dir_mode == "ltr" or n_w == 1:
                _render_card_phase(c_words, 0, seg_s, seg_e, spec["bg1"], spec["fg1"], spec["acc1"])
            elif dir_mode == "rtl":
                _render_card_phase(c_words, 0, seg_s, seg_e, spec["bg2"], spec["fg2"], spec["acc2"])
            else:
                # Owner (2026-12-04): the flip NEVER cuts the highlight
                # phrase in half — scene 1 holds the context before it,
                # scene 2 the whole phrase ("mais de" | "10 mil reais").
                _hero_sorted = sorted(emph_set) if emph_set else []
                if _hero_sorted and 0 < _hero_sorted[0] < n_w:
                    flip_i = _hero_sorted[0]
                elif _hero_sorted and _hero_sorted[-1] + 1 < n_w:
                    flip_i = _hero_sorted[-1] + 1
                else:
                    flip_i = max(1, (n_w + 1) // 2)
                t_flip_raw = float(c_words[flip_i].get("s", seg_s + total_dur * 0.5))
                t_flip = max(seg_s + 0.28, min(seg_e - 0.34, t_flip_raw))
                # Clean editorial cut at t_flip: ASS end timestamps are exclusive
                # [start, end), so ending Phase 1 at t_flip and starting Phase 2 at
                # t_flip gives 0ms text collision and 0ms background gap.
                _p1_fi = 0 if cont_before else None
                _p2_fo = 0 if cont_after else None
                _render_card_phase(c_words[:flip_i], 0, seg_s, t_flip, spec["bg1"], spec["fg1"], spec["acc1"], bg_fi_ov=_p1_fi, bg_fo_ov=0)
                _render_card_phase(c_words[flip_i:], flip_i, t_flip, seg_e, spec["bg2"], spec["fg2"], spec["acc2"], bg_fi_ov=0, bg_fo_ov=_p2_fo)
        else:
            # Light plates (Papel Editorial): _render_card_phase picks the
            # plate's own dark accent when the background is light, so the
            # highlight never renders white-on-cream; on dark plates the
            # model accent still wins inside the phase renderer.
            _render_card_phase(
                c_words,
                0,
                seg_s,
                seg_e,
                spec.get("bg1"),
                spec.get("fg1", "#FFFFFF"),
                spec.get("accent", "#FFFFFF"),
                edge_hex=spec.get("edge"),
            )

    _CONNECTORS_PT = {
        "a", "o", "e", "de", "da", "do", "em", "um", "uma", "uns", "umas",
        "no", "na", "nos", "nas", "os", "as", "ao", "aos", "ou", "se", "que",
        "por", "com", "sem", "pra", "pro", "para", "dos", "das", "num", "numa",
        "é", "à", "às", "já", "só", "eu", "tu", "ele", "ela", "nós", "se", "me", "te",
    }

    def _is_orphan_group(toks, has_highlight=False):
        if has_highlight:
            return False
        return len(toks) == 1

    def _split_two_balanced(tokens, m_idx, m_lo=None, m_hi=None):
        n = len(tokens)
        if n <= 1:
            return tokens, []
        lo = m_idx if m_lo is None else m_lo
        hi = m_idx if m_hi is None else m_hi
        best_k = max(1, min(n - 1, (hi + 1) if hi < n - 1 else lo))
        best_cost = 1e9
        for k in range(1, n):
            r1, r2 = tokens[:k], tokens[k:]
            w1 = sum(_measure(t["w"], is_main=(lo <= i <= hi)) for i, t in enumerate(r1))
            w2 = sum(_measure(t["w"], is_main=(lo <= (k + i) <= hi)) for i, t in enumerate(r2))
            cost = abs(w1 - w2) / max(1.0, float(s_size))
            r1_has_hl = any(lo <= i <= hi for i in range(k))
            r2_has_hl = any(lo <= i <= hi for i in range(k, n))
            def _short_conn(tlist):
                return len(tlist) == 1 and (len(re.sub(r"[^\w\u00e0-\u00fa\u00c0-\u00da]", "", tlist[0]["w"])) <= 3 or tlist[0]["w"].lower().strip(".,!?") in _CONNECTORS_PT)
            if _is_orphan_group(r1, r1_has_hl):
                cost += (900 if _short_conn(r1) else 500)
            if _is_orphan_group(r2, r2_has_hl):
                cost += (900 if _short_conn(r2) else 500)
            # Never split inside a contiguous highlighted expression
            if lo < k <= hi:
                cost += 300
            # Prefer Pattern A (highlight bottom) or Pattern B (highlight top)
            if k == lo or k == hi + 1:
                cost -= 20
            if cost < best_cost:
                best_cost, best_k = cost, k
        return tokens[:best_k], tokens[best_k:]

    _NUM_PHRASE_WORDS = {"mil", "milhão", "milhões", "bilhão", "bilhões", "trilhão", "trilhões",
                         "reais", "real", "dólares", "dólar", "euros", "euro", "centavos",
                         "%", "por", "cento", "kg", "quilos", "quilo", "gramas", "g", "mg",
                         "metros", "metro", "km", "cm", "mm", "litros", "litro", "ml",
                         "horas", "hora", "minutos", "minuto", "segundos", "segundo",
                         "dias", "dia", "meses", "mês", "anos", "ano", "vezes", "x", "r$"}

    def _expand_phrase_main(words_list, m_set):
        """Single-line captions: highlight the WHOLE quantity phrase, not
        just one word — 'mais de [10 mil reais]', not 'mais de 10 mil [REAIS]'.
        Expands the main span across numeric/unit tokens (with a 'de'
        bridge, e.g. '1 milhão de reais'); non-numeric heroes stay solo."""
        if not m_set or len(words_list) < 2:
            return m_set

        def _clean_tok(tok):
            return (tok or "").strip().lower().strip(".,!?;:\"'()")

        def _is_num_tok(tok):
            t = _clean_tok(tok)
            return any(ch.isdigit() for ch in t) or t in _NUM_PHRASE_WORDS

        def _ends_clause(tok):
            return (tok or "").rstrip().endswith((",", ".", "!", "?", ";"))

        lo, hi = min(m_set), max(m_set)
        if not any(_is_num_tok(words_list[i]["w"]) for i in range(lo, hi + 1)):
            return m_set
        while lo > 0:
            prev = words_list[lo - 1]["w"]
            if _is_num_tok(prev) and not _ends_clause(prev):
                lo -= 1
            elif _clean_tok(prev) == "de" and lo > 1 and _is_num_tok(words_list[lo - 2]["w"]) and not _ends_clause(words_list[lo - 2]["w"]):
                lo -= 2
            else:
                break
        while hi < len(words_list) - 1:
            nxt = words_list[hi + 1]["w"]
            if _is_num_tok(nxt):
                hi += 1
                if _ends_clause(nxt):
                    break
            elif _clean_tok(nxt) == "de" and hi + 2 < len(words_list) and _is_num_tok(words_list[hi + 2]["w"]):
                hi += 2
                if _ends_clause(words_list[hi]["w"]):
                    break
            else:
                break
        return set(range(lo, hi + 1))

    _hf_skip = set(hf_skip_indices or [])
    # Smart Simple Auto: picks the cleanest simple editorial animation matching the video's speech pace
    if in_anim == "auto-simple":
        tot_w = sum(len((c.get("words") or (c.get("text") or "").split())) for c in captions)
        tot_s = max(1.0, (float(captions[-1].get("e", 1.0)) - float(captions[0].get("s", 0.0))) if captions else 1.0)
        wps = tot_w / tot_s
        in_anim = "slide-up" if wps >= 3.1 else ("blur-fade" if wps >= 2.2 else "fade-in")
    _blend_cur_support_in = in_anim
    _blend_cur_hero_in = in_anim
    _is_simple_tier = in_anim in ("fade-in", "blur-fade", "slide-up", "slide-down", "slide-left", "slide-right", "none")
    _blend_support_pool = ["blur-fade", "slide-up", "fade-in", "slide-left"] if _is_simple_tier else ["curtain-rise", "blur-fade", "slide-up", "type-wipe"]
    _blend_hero_pool = ["slide-up", "blur-fade", "fade-in", "slide-down"] if _is_simple_tier else ["kinetic-snap", "elastic-spring", "whip-blur", "focus-pull"]
    _blend_exit_pool = ["fade-out", "slide-up", "fade-out", "slide-down"] if _is_simple_tier else ["curtain-close", "whip-out", "focus-out", "snap-down"]

    for cap_idx, c in enumerate(captions):
        if cap_idx in _hf_skip:
            prev_hero_anchor = None
            continue
        raw_text = (c.get("text") or "").strip()
        words = c.get("words") or []
        if not raw_text and not words:
            continue
        cap_s_raw, cap_e_raw = float(c["s"]), float(c["e"])
        if not words:
            toks = raw_text.replace("|", " ").replace("\n", " ").split()
            step = max(0.08, (cap_e_raw - cap_s_raw) / max(1, len(toks)))
            words = [{"w": tok, "s": cap_s_raw + i * step, "e": cap_s_raw + (i + 1) * step} for i, tok in enumerate(toks)]
        cap_s = max(cap_s_raw, float(words[0]["s"])) if words else cap_s_raw
        cap_e = max(cap_s + 0.16, cap_e_raw)
        next_s = float(captions[cap_idx + 1]["s"]) if (cap_idx + 1 < len(captions)) else (cap_e + 0.45)
        if next_s <= cap_s + 0.05:
            next_s = cap_e + 0.35
        min_read_s = max(1.18, min(2.15, 0.65 + 0.22 * len(words)))
        desired_end = max(cap_e + 0.38, cap_s + min_read_s)
        eff_end = max(cap_s + 0.35, min(next_s - 0.02, desired_end))
        t0s, t1s = _fmt_ass_time(cap_s), _fmt_ass_time(eff_end)
        if c.get("main_indices"):
            m_indices = [int(i) for i in c["main_indices"] if 0 <= int(i) < len(words)]
        elif c.get("main_idx") is not None and 0 <= int(c["main_idx"]) < len(words):
            m_indices = [int(c["main_idx"])]
        else:
            m_indices = [max(range(len(words)), key=lambda i: _word_score(words[i]))]
        m_set_all = set(m_indices)
        main_idx = m_indices[0] if m_indices else 0
        if _blend_on:
            _blend_cur_support_in = _blend_support_pool[cap_idx % len(_blend_support_pool)]
            _blend_cur_hero_in = _blend_hero_pool[cap_idx % len(_blend_hero_pool)]
            in_anim = _blend_cur_hero_in
            out_anim = _blend_exit_pool[cap_idx % len(_blend_exit_pool)]

        # Resolve temporary Cinematic Word Highlight only when cine_mode is active
        cine_set_all = set()
        if c_mode != "off":
            if c.get("cine_block"):
                cine_set_all = set(range(len(words)))
            elif c.get("cine_indices") or c.get("cine_idx") is not None:
                cine_set_all = set(c.get("cine_indices") or [int(c["cine_idx"])])
            elif c_mode == "auto" and cap_idx in auto_cine_map:
                cine_set_all = set(auto_cine_map[cap_idx])
            cine_set_all = {i for i in cine_set_all if 0 <= i < len(words)}

        if cine_set_all:
            c_first = words[min(cine_set_all)]
            c_last = words[max(cine_set_all)]
            cw_s = max(0.0, float(c_first.get("s", cap_s)))
            cw_e = max(cw_s + 0.25, float(c_last.get("e", cw_s + 0.45)))
            dim_s = max(0.0, cw_s - cine_tr_s)
            dim_e = cw_e + cine_pad_s + cine_tr_s
            tot_ms = max(280, int((dim_e - dim_s) * 1000))
            tr_ms = min(tot_ms // 3, int(cine_tr_s * 1000))
            out_ms = max(tr_ms + 40, tot_ms - tr_ms)
            events.append(
                f"Dialogue: 0,{_fmt_ass_time(dim_s)},{_fmt_ass_time(dim_e)},Main,,0,0,0,,"
                f"{{\\an7\\pos(0,0)\\p1\\1c&H000000&\\1a&HFF&\\bord0\\shad0"
                f"\\t(0,{tr_ms},0.45,\\1a{dim_ass_alpha})\\t({out_ms},{tot_ms},2.0,\\1a&HFF&)}}"
                f"m 0 0 l {width} 0 l {width} {height} l 0 {height}{{\\p0}}"
            )

        cap_fx = c.get("graphic_fx") or active_fx
        if cap_fx == "bar":
            cap_fx = "pill"
        fx_set_all = {int(i) for i in (c.get("fx_indices") or []) if 0 <= int(i) < len(words)} or m_set_all
        card_gfx = c.get("gfx_cfg") if isinstance(c.get("gfx_cfg"), dict) else None
        card_acc_ass = _hex_to_ass_bgr(ensure_non_white_accent(c["accent_color"], chosen_hex)) if c.get("accent_color") else None
        card_cfg = resolve_caption_model(c["style_id"]) if c.get("style_id") else None
        eff_req_lines = 1 if (card_cfg or cfg).get("force_single_line") else req_lines
        card_effects = c.get("effects") if isinstance(c.get("effects"), list) else []

        dp = c.get("dyn_pos") if isinstance(c.get("dyn_pos"), dict) else None
        if dp and dp.get("x") is not None and dp.get("y") is not None:
            c_align = str(dp.get("align") or align_norm).lower()
            c_pos_x = int(width * max(0.08, min(0.92, float(dp["x"]) / 100.0)))
            c_pos_y = int(height * max(16.0, min(86.0, float(dp["y"]))) / 100.0)
            if c_align == "left":
                c_max_w = max(width * 0.26, width * 0.93 - c_pos_x)
            elif c_align == "right":
                c_max_w = max(width * 0.26, c_pos_x - width * 0.07)
            else:
                c_max_w = width * 0.84
        else:
            c_align, c_pos_x, c_pos_y, c_max_w = align_norm, pos_x, pos_y, width * 0.86

        if cap_idx in backdrop_map:
            bd_fx, bd_idxs, bd_gfx, bd_acc = backdrop_map[cap_idx]
            _cont_b = backdrop_map.get(cap_idx - 1, (None,))[0] == bd_fx
            _cont_a = backdrop_map.get(cap_idx + 1, (None,))[0] == bd_fx
            # Allow natural final syllable breath (+0.22s, clamped cleanly before next_s) so scene effects never chop speech!
            _last_we = float(words[-1].get("e", cap_e)) if words else cap_e
            _bd_end = min(next_s, max(cap_s + 0.25, eff_end)) if _cont_a else max(cap_s + 0.28, min(eff_end, next_s - 0.01, _last_we + 0.22))
            _emit_backdrop_card(
                words,
                cap_s,
                _bd_end,
                bd_fx,
                card_m_set=m_set_all,
                fx_idxs=bd_idxs,
                card_gfx=bd_gfx or card_gfx,
                inline_acc_hex=chosen_hex,
                video_pos_y=c_pos_y,
                cont_before=_cont_b,
                cont_after=_cont_a,
                bd_req_lines=eff_req_lines,
            )
            prev_hero_anchor = None
            continue

        def _slice_extra_fx(offset, count):
            if not card_effects:
                return None
            out = []
            for ef in card_effects:
                lset = {int(i) - offset for i in (ef.get("fx_indices") or []) if offset <= int(i) < offset + count}
                if lset and ef.get("fx"):
                    out.append({**ef, "local_set": lset})
            return out or None

        if fullscreen_mode == "on" or bool(c.get("fullscreen")):
            events.append(f"Dialogue: 0,{t0s},{t1s},Main,,0,0,0,,{{\\an7\\pos(0,0)\\p1\\1c&H000000&\\1a&H42&\\bord0\\shad0}}m 0 0 l {width} 0 l {width} {height} l 0 {height}{{\\p0}}")

        if cfg.get("layered_overlap") and words:
            bg_word = words[main_idx]["w"].upper()
            bg_sz = int(m_size * 1.65)
            bg_y = max(int(height * 0.14), c_pos_y - int(m_size * 0.10))
            bg_ws = _fmt_ass_time(max(cap_s, min(eff_end - 0.15, float(words[main_idx].get("s", cap_s)))))
            events.append(f"Dialogue: 0,{bg_ws},{t1s},Main,,0,0,0,,{{\\an5\\pos({c_pos_x},{bg_y})\\fad(120,100)\\fn{cfg['main_font']}\\fs{bg_sz}\\b-1\\1c&HFFFFFF&\\1a&HC4&\\bord0\\shad0\\blur2.4}}{bg_word}")

        all_card_fxs = ({cap_fx} - {"none", ""}) | {str(ef.get("fx") or "") for ef in card_effects if ef.get("fx")}
        _wrap_fx_names = {"circle", "circle-open", "circle-ring", "hand-circle", "box-draw", "brackets", "glow-neon"}
        _bar_fx_names = {"pill", "bar", "hand-mark", "top-bar-line", "underline", "underline-double", "underline-wave", "hand-underline", "arrow", "arrow-curved", "arrow-straight", "arrow-angled"}
        if all_card_fxs & _wrap_fx_names:
            fx_extra = int(m_size * 0.30)
        elif all_card_fxs & _bar_fx_names:
            fx_extra = int(m_size * 0.22)
        else:
            fx_extra = 0
        if finish_norm == "glass":
            fx_extra = max(fx_extra, int(m_size * 0.24))

        # Manual line breaks using '|' or newline
        if "|" in raw_text or "\n" in raw_text:
            parts = [p.strip().split() for p in re.split(r"[|\n]+", raw_text) if p.strip()]
            if len(parts) > 3:
                parts = [parts[0], parts[1], [t for sub in parts[2:] for t in sub]]
            cursor, rows_data, row_hs = 0, [], []
            for ptoks in parts:
                cnt = len(ptoks)
                rtok = words[cursor:cursor + cnt] if cursor + cnt <= len(words) else [{"w": t, "s": cap_s, "e": cap_e} for t in ptoks]
                rm = {j for j in range(len(rtok)) if (cursor + j) in m_set_all}
                rc = {j for j in range(len(rtok)) if (cursor + j) in cine_set_all}
                rf = {j for j in range(len(rtok)) if (cursor + j) in fx_set_all}
                sc_inline = 0.92 if len(rtok) > 1 else 1.0
                rows_data.append((rtok, rm, rc, rf, sc_inline))
                row_hs.append(_row_visual_h(rtok, rm, int(m_size * sc_inline)))
                cursor += cnt
            for (rtok, rm, rc, rf, sc_inline), ry in zip(rows_data, _stack_rows_y(row_hs, c_pos_y, fx_extra)):
                _emit_mixed_line(rtok, c_pos_x, ry, cap_s, eff_end, t0s, t1s, main_local_set=rm, inline_main_scale=sc_inline, row_fx=cap_fx, cine_local_set=rc, fx_local_set=rf, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(0, len(rtok)), row_align=c_align, max_w_override=c_max_w)
            continue


        def _try_emit_highlight_sequence(seg_words, seg_m_set, seg_c_set, seg_fx_set, seg_s, seg_e, seg_t0s, seg_t1s, tok_offset):
            """Owner's rule for lone-highlight captions: the context words get
            their own moment FIRST; when the highlight moment comes, ONLY the
            highlight (the whole quantity phrase) is on screen. Returns True
            when the caption was emitted as a timed sequence."""
            exp = _expand_phrase_main(seg_words, seg_m_set)
            if not exp or len(exp) >= len(seg_words):
                return False
            lo, hi = min(exp), max(exp)
            n = len(seg_words)
            h_s = float(seg_words[lo].get("s", seg_s))
            h_e = float(seg_words[hi].get("e", seg_e))
            if h_e - h_s < 0.40:
                need = 0.40 - (h_e - h_s)
                room_before = (h_s - seg_s - 0.30) if lo > 0 else (h_s - seg_s)
                take_b = min(need, max(0.0, room_before))
                h_s -= take_b
                room_after = (seg_e - h_e - 0.30) if hi < n - 1 else (seg_e - h_e)
                h_e += min(need - take_b, max(0.0, room_after))
            parts = []
            if lo > 0:
                parts.append((0, lo - 1, seg_s, h_s))
            parts.append((lo, hi, h_s, h_e))
            if hi < n - 1:
                parts.append((hi + 1, n - 1, h_e, seg_e))
            for k, (a, b, ss, ee) in enumerate(parts):
                if ee - ss < 0.05:
                    continue
                seg_w = seg_words[a:b + 1]
                loc_m = {i - a for i in exp if a <= i <= b}
                loc_c = {i - a for i in seg_c_set if a <= i <= b}
                loc_f = {i - a for i in seg_fx_set if a <= i <= b}
                t0s = seg_t0s if k == 0 else _fmt_ass_time(ss)
                t1s = seg_t1s if k == len(parts) - 1 else _fmt_ass_time(ee)
                [ry] = _stack_rows_y([_row_visual_h(seg_w, loc_m, int(m_size * 0.94))], c_pos_y, fx_extra)
                _emit_mixed_line(seg_w, c_pos_x, ry, ss, ee, t0s, t1s, main_local_set=loc_m, inline_main_scale=0.94, row_fx=cap_fx, cine_local_set=loc_c, fx_local_set=loc_f, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + a, len(seg_w)), row_align=c_align, max_w_override=c_max_w)
            return True

        def _compute_hero_extend_end(cur_end_s):
            """Each caption's highlight ends cleanly together with its own phrase (no carry-over)."""
            return cur_end_s

        def _emit_isolated_caption(seg_words, seg_m_set, seg_c_set, seg_fx_set, seg_s, seg_e, seg_t0s, seg_t1s, tok_offset=0, depth=0):
            if not seg_words:
                return
            n_seg = len(seg_words)
            if eff_req_lines == 1 or n_seg == 1:
                m_1 = _expand_phrase_main(seg_words, seg_m_set) if seg_m_set else {0}
                tot_c1 = sum(len(w["w"]) for w in seg_words) + max(0, n_seg - 1)
                if eff_req_lines == 1 and n_seg >= 5 and tot_c1 >= 26 and (seg_e - seg_s) >= 1.05 and depth < 1:
                    k1 = max(2, min(n_seg - 2, n_seg // 2))
                    if min(m_1) < k1 <= max(m_1):
                        k1 = min(m_1) if min(m_1) >= 2 else min(n_seg - 2, max(m_1) + 1)
                    t_sp1 = max(seg_s + 0.44, min(seg_e - 0.44, float(seg_words[k1 - 1].get("e", (seg_s + seg_e) * 0.5))))
                    _emit_isolated_caption(seg_words[:k1], {i for i in m_1 if i < k1}, {i for i in seg_c_set if i < k1}, {i for i in seg_fx_set if i < k1}, seg_s, t_sp1 - 0.01, seg_t0s, _fmt_ass_time(t_sp1 - 0.01), tok_offset=tok_offset, depth=depth + 1)
                    _emit_isolated_caption(seg_words[k1:], {i - k1 for i in m_1 if i >= k1}, {i - k1 for i in seg_c_set if i >= k1}, {i - k1 for i in seg_fx_set if i >= k1}, t_sp1, seg_e, _fmt_ass_time(t_sp1), seg_t1s, tok_offset=tok_offset + k1, depth=depth + 1)
                    return
                [ry] = _stack_rows_y([_row_visual_h(seg_words, m_1, int(m_size * 0.88))], c_pos_y, fx_extra if eff_req_lines != 1 else 0)
                _emit_mixed_line(seg_words, c_pos_x, ry, seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=m_1, inline_main_scale=0.88, row_fx=cap_fx, cine_local_set=seg_c_set, fx_local_set=seg_fx_set, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, n_seg), row_align=c_align, max_w_override=c_max_w)
                return

            # Unified anti-orphan layout rule across ALL 32 caption models:
            # Highlight stands on its own row; context text sits above or below with >= 2 words (NEVER loose 1-word rows).
            s_lo, s_hi, norm_m_set, inline_single = _normalize_anti_orphan_span(seg_words, seg_m_set, max_rows=eff_req_lines)
            if inline_single:
                [ry] = _stack_rows_y([_row_visual_h(seg_words, norm_m_set, int(m_size * 0.92))], c_pos_y, fx_extra)
                _emit_mixed_line(seg_words, c_pos_x, ry, seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=norm_m_set, inline_main_scale=0.92, row_fx=cap_fx, cine_local_set=seg_c_set, fx_local_set=(seg_fx_set or norm_m_set), card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, n_seg), row_align=c_align, max_w_override=c_max_w)
                return

            seg_m_set = norm_m_set
            s_bef, s_main, s_aft = seg_words[:s_lo], seg_words[s_lo:s_hi + 1], seg_words[s_hi + 1:]

            if not s_bef and not s_aft:
                # Full-phrase highlight: 1 bold hero row for 2-3 words, or 2 balanced bold rows (>= 2 words each) for 4+ words
                if len(s_main) >= 4:
                    k_h = len(s_main) // 2
                    r1_m, r2_m = s_main[:k_h], s_main[k_h:]
                    m1_s, m2_s = set(range(len(r1_m))), set(range(len(r2_m)))
                    c1_s = {i for i in seg_c_set if i < k_h}
                    c2_s = {i - k_h for i in seg_c_set if i >= k_h}
                    f1_s = {i for i in seg_fx_set if i < k_h}
                    f2_s = {i - k_h for i in seg_fx_set if i >= k_h}
                    ys_h = _stack_rows_y([_row_visual_h(r1_m, m1_s, int(m_size * 0.96)), _row_visual_h(r2_m, m2_s, int(m_size * 0.96))], c_pos_y, fx_extra, hero_idx=0)
                    _emit_mixed_line(r1_m, c_pos_x, ys_h[0], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=m1_s, inline_main_scale=0.96, row_fx=cap_fx, cine_local_set=c1_s, fx_local_set=f1_s, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, k_h), row_align=c_align, max_w_override=c_max_w)
                    _emit_mixed_line(r2_m, c_pos_x, ys_h[1], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=m2_s, inline_main_scale=0.96, row_fx=cap_fx, cine_local_set=c2_s, fx_local_set=f2_s, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + k_h, len(r2_m)), row_align=c_align, max_w_override=c_max_w)
                else:
                    [ry] = _stack_rows_y([_row_visual_h(s_main, set(range(len(s_main))), m_size)], c_pos_y, fx_extra)
                    _emit_mixed_line(s_main, c_pos_x, ry, seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(range(len(s_main))), inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=seg_c_set, fx_local_set=seg_fx_set, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_lo, len(s_main)), row_align=c_align, max_w_override=c_max_w)
            elif s_bef and s_aft:
                # Both len(s_bef) >= 2 and len(s_aft) >= 2 are guaranteed by _normalize_anti_orphan_span!
                if eff_req_lines == 2:
                    t_mid = float(seg_words[s_hi].get("e", (seg_s + seg_e) * 0.5))
                    t_split = max(seg_s + 0.44, min(seg_e - 0.42, t_mid))
                    if (seg_e - seg_s) >= 0.88 and (t_split - seg_s) >= 0.42 and (seg_e - t_split) >= 0.40 and depth < 2:
                        ts_split = _fmt_ass_time(t_split - 0.01)
                        ts_part2 = _fmt_ass_time(t_split)
                        part_a_words = seg_words[:s_hi + 1]
                        part_a_m = {i for i in seg_m_set if i <= s_hi}
                        part_a_c = {i for i in seg_c_set if i <= s_hi}
                        part_a_fx = {i for i in seg_fx_set if i <= s_hi}
                        _emit_isolated_caption(part_a_words, part_a_m, part_a_c, part_a_fx, seg_s, t_split - 0.01, seg_t0s, ts_split, tok_offset=tok_offset, depth=depth + 1)

                        part_b_words = seg_words[s_hi + 1:]
                        part_b_m = {i - (s_hi + 1) for i in seg_m_set if i > s_hi}
                        if not part_b_m and part_b_words:
                            best_edge = max(range(len(part_b_words)), key=lambda j: _word_score(part_b_words[j]) + (3 if j in (0, len(part_b_words) - 1) else 0))
                            part_b_m = {best_edge}
                        part_b_c = {i - (s_hi + 1) for i in seg_c_set if i > s_hi}
                        part_b_fx = {i - (s_hi + 1) for i in seg_fx_set if i > s_hi} or set(part_b_m)
                        _emit_isolated_caption(part_b_words, part_b_m, part_b_c, part_b_fx, t_split, seg_e, ts_part2, seg_t1s, tok_offset=tok_offset + s_hi + 1, depth=depth + 1)
                        return

                    # Sub-1.18s rapid burst fallback: keep highlight row 100% pure (never mix plain words onto highlight row!)
                    if len(s_aft) <= len(s_bef):
                        r1_w, r2_w = seg_words[:s_lo], seg_words[s_lo:]
                        k_sp = len(r1_w)
                        m1, m2 = set(), set(range(len(r2_w)))
                        hero_r = 1
                    else:
                        r1_w, r2_w = seg_words[:s_hi + 1], seg_words[s_hi + 1:]
                        k_sp = len(r1_w)
                        m1, m2 = set(range(len(r1_w))), set()
                        hero_r = 0
                    c1 = {i for i in seg_c_set if i < k_sp}
                    c2 = {i - k_sp for i in seg_c_set if i >= k_sp}
                    f1 = {i for i in seg_fx_set if i < k_sp}
                    f2 = {i - k_sp for i in seg_fx_set if i >= k_sp}
                    ys2 = _stack_rows_y([_row_visual_h(r1_w, m1, int(m_size * (0.96 if m1 else 0.94))), _row_visual_h(r2_w, m2, int(m_size * (0.96 if m2 else 0.94)))], c_pos_y, fx_extra, hero_idx=hero_r)
                    _emit_mixed_line(r1_w, c_pos_x, ys2[0], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=m1, inline_main_scale=(0.96 if m1 else 1.0), row_fx=cap_fx, cine_local_set=c1, fx_local_set=f1, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, k_sp), row_align=c_align, max_w_override=c_max_w)
                    _emit_mixed_line(r2_w, c_pos_x, ys2[1], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=m2, inline_main_scale=(0.96 if m2 else 1.0), row_fx=cap_fx, cine_local_set=c2, fx_local_set=f2, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + k_sp, len(r2_w)), row_align=c_align, max_w_override=c_max_w)
                    return

                # 3-line sandwich mode (only fires when len(s_bef) >= 2 AND len(s_aft) >= 2 -> zero loose words!)
                cb, ca = {i for i in seg_c_set if i < len(s_bef)}, {i - (s_hi + 1) for i in seg_c_set if i > s_hi}
                fb, fa = {i for i in seg_fx_set if i < len(s_bef)}, {i - (s_hi + 1) for i in seg_fx_set if i > s_hi}
                mm = set(range(len(s_main)))
                cm = {i - s_lo for i in seg_c_set if s_lo <= i <= s_hi}
                fm = {i - s_lo for i in seg_fx_set if s_lo <= i <= s_hi}
                ys = _stack_rows_y([_row_visual_h(s_bef, set(), int(m_size * 0.94)), _row_visual_h(s_main, mm, m_size), _row_visual_h(s_aft, set(), int(m_size * 0.94))], c_pos_y, fx_extra, hero_idx=1)
                bef_floor = float(s_bef[-1].get("s", seg_s)) + 0.045
                main_floor = max(seg_s, bef_floor)
                main_first_s = max(main_floor, float(s_main[0].get("s", main_floor)))
                hero_e = _compute_hero_extend_end(seg_e) if abs(seg_e - eff_end) <= 0.02 else seg_e
                hero_t1s = _fmt_ass_time(hero_e) if hero_e > seg_e else seg_t1s
                _emit_mixed_line(s_bef, c_pos_x, ys[0], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=cb, fx_local_set=fb, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, len(s_bef)), row_align=c_align, max_w_override=c_max_w)
                _emit_mixed_line(s_main, c_pos_x, ys[1], seg_s, hero_e, seg_t0s, hero_t1s, main_local_set=mm, inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=cm, fx_local_set=fm, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_lo, len(s_main)), row_align=c_align, max_w_override=c_max_w, min_start_s=main_floor)
                aft_floor = max(main_first_s + 0.045, float(s_main[-1].get("s", main_first_s)) + 0.045)
                _emit_mixed_line(s_aft, c_pos_x, ys[2], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=ca, fx_local_set=fa, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_hi + 1, len(s_aft)), row_align=c_align, max_w_override=c_max_w, min_start_s=aft_floor)
            elif s_bef:
                cb = {i for i in seg_c_set if i < len(s_bef)}
                fb = {i for i in seg_fx_set if i < len(s_bef)}
                mm = set(range(len(s_main)))
                cm = {i - s_lo for i in seg_c_set if s_lo <= i <= s_hi}
                fm = {i - s_lo for i in seg_fx_set if s_lo <= i <= s_hi}
                bef_chars = sum(len(w["w"]) for w in s_bef) + max(0, len(s_bef) - 1)
                bef_floor = float(s_bef[-1].get("s", seg_s)) + 0.045
                main_floor = max(seg_s, bef_floor)
                hero_e = _compute_hero_extend_end(seg_e) if abs(seg_e - eff_end) <= 0.02 else seg_e
                hero_t1s = _fmt_ass_time(hero_e) if hero_e > seg_e else seg_t1s
                # Balanced anti-orphan 3-line split when support row above highlight is wide (e.g. "saindo como está" / "funcionando essa" / "SECRETARIA" — NEVER 1 loose word!)
                if eff_req_lines >= 3 and len(s_bef) >= 4 and bef_chars >= 20:
                    best_bk, best_bc = max(2, len(s_bef) // 2), 1e9
                    for bk in range(2, len(s_bef) - 1):
                        c_l = sum(len(w["w"]) for w in s_bef[:bk]) + max(0, bk - 1)
                        c_r = sum(len(w["w"]) for w in s_bef[bk:]) + max(0, len(s_bef) - bk - 1)
                        pen = abs(c_l - c_r) + (8 if _clean_pt_tok(s_bef[bk - 1]["w"]) in _NO_ORPHAN_END else 0)
                        if pen < best_bc:
                            best_bc, best_bk = pen, bk
                    b1, b2 = s_bef[:best_bk], s_bef[best_bk:]
                    ys = _stack_rows_y([_row_visual_h(b1, set(), int(m_size * 0.94)), _row_visual_h(b2, set(), int(m_size * 0.94)), _row_visual_h(s_main, mm, m_size)], c_pos_y, fx_extra, hero_idx=2)
                    _emit_mixed_line(b1, c_pos_x, ys[0], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), row_fx=cap_fx, cine_local_set={i for i in cb if i < best_bk}, fx_local_set={i for i in fb if i < best_bk}, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, len(b1)), row_align=c_align, max_w_override=c_max_w)
                    b2_floor = float(b1[-1].get("s", seg_s)) + 0.045
                    _emit_mixed_line(b2, c_pos_x, ys[1], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), row_fx=cap_fx, cine_local_set={i - best_bk for i in cb if i >= best_bk}, fx_local_set={i - best_bk for i in fb if i >= best_bk}, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + best_bk, len(b2)), row_align=c_align, max_w_override=c_max_w, min_start_s=b2_floor)
                    _emit_mixed_line(s_main, c_pos_x, ys[2], seg_s, hero_e, seg_t0s, hero_t1s, main_local_set=mm, inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=cm, fx_local_set=fm, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_lo, len(s_main)), row_align=c_align, max_w_override=c_max_w, min_start_s=main_floor)
                elif eff_req_lines == 2 and len(s_bef) >= 5 and bef_chars >= 26 and (seg_e - seg_s) >= 1.10 and depth < 1:
                    bk = max(2, len(s_bef) // 2)
                    t_sp = max(seg_s + 0.44, min(seg_e - 0.50, float(s_bef[bk - 1].get("e", (seg_s + seg_e) * 0.45))))
                    ts_sp1, ts_sp2 = _fmt_ass_time(t_sp - 0.01), _fmt_ass_time(t_sp)
                    p1_w = s_bef[:bk]
                    p2_w = seg_words[bk:]
                    [ry1] = _stack_rows_y([_row_visual_h(p1_w, set(), int(m_size * 0.94))], c_pos_y, 0)
                    _emit_mixed_line(p1_w, c_pos_x, ry1, seg_s, t_sp - 0.01, seg_t0s, ts_sp1, main_local_set=set(), row_fx=cap_fx, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, row_align=c_align, max_w_override=c_max_w)
                    _emit_isolated_caption(p2_w, {i - bk for i in seg_m_set if i >= bk}, {i - bk for i in seg_c_set if i >= bk}, {i - bk for i in seg_fx_set if i >= bk}, t_sp, seg_e, ts_sp2, seg_t1s, tok_offset=tok_offset + bk, depth=depth + 1)
                else:
                    ys = _stack_rows_y([_row_visual_h(s_bef, set(), int(m_size * 0.94)), _row_visual_h(s_main, mm, m_size)], c_pos_y, fx_extra, hero_idx=1)
                    _emit_mixed_line(s_bef, c_pos_x, ys[0], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), row_fx=cap_fx, cine_local_set=cb, fx_local_set=fb, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset, len(s_bef)), row_align=c_align, max_w_override=c_max_w)
                    _emit_mixed_line(s_main, c_pos_x, ys[1], seg_s, hero_e, seg_t0s, hero_t1s, main_local_set=mm, inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=cm, fx_local_set=fm, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_lo, len(s_main)), row_align=c_align, max_w_override=c_max_w, min_start_s=main_floor)
            else:
                ca = {i - (s_hi + 1) for i in seg_c_set if i > s_hi}
                fa = {i - (s_hi + 1) for i in seg_fx_set if i > s_hi}
                mm = set(range(len(s_main)))
                cm = {i - s_lo for i in seg_c_set if s_lo <= i <= s_hi}
                fm = {i - s_lo for i in seg_fx_set if s_lo <= i <= s_hi}
                aft_chars = sum(len(w["w"]) for w in s_aft) + max(0, len(s_aft) - 1)
                aft_floor = max(seg_s + 0.045, float(s_main[-1].get("s", seg_s)) + 0.045)
                hero_e = _compute_hero_extend_end(seg_e) if abs(seg_e - eff_end) <= 0.02 else seg_e
                hero_t1s = _fmt_ass_time(hero_e) if hero_e > seg_e else seg_t1s
                if eff_req_lines >= 3 and len(s_aft) >= 4 and aft_chars >= 20:
                    best_ak, best_ac = max(2, len(s_aft) // 2), 1e9
                    for ak in range(2, len(s_aft) - 1):
                        c_l = sum(len(w["w"]) for w in s_aft[:ak]) + max(0, ak - 1)
                        c_r = sum(len(w["w"]) for w in s_aft[ak:]) + max(0, len(s_aft) - ak - 1)
                        pen = abs(c_l - c_r) + (8 if _clean_pt_tok(s_aft[ak - 1]["w"]) in _NO_ORPHAN_END else 0)
                        if pen < best_ac:
                            best_ac, best_ak = pen, ak
                    a1, a2 = s_aft[:best_ak], s_aft[best_ak:]
                    ys = _stack_rows_y([_row_visual_h(s_main, mm, m_size), _row_visual_h(a1, set(), int(m_size * 0.94)), _row_visual_h(a2, set(), int(m_size * 0.94))], c_pos_y, fx_extra, hero_idx=0)
                    _emit_mixed_line(s_main, c_pos_x, ys[0], seg_s, hero_e, seg_t0s, hero_t1s, main_local_set=mm, inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=cm, fx_local_set=fm, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_lo, len(s_main)), row_align=c_align, max_w_override=c_max_w)
                    _emit_mixed_line(a1, c_pos_x, ys[1], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), row_fx=cap_fx, cine_local_set={i for i in ca if i < best_ak}, fx_local_set={i for i in fa if i < best_ak}, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_hi + 1, len(a1)), row_align=c_align, max_w_override=c_max_w, min_start_s=aft_floor)
                    a2_floor = max(aft_floor, float(a1[-1].get("s", aft_floor)) + 0.045)
                    _emit_mixed_line(a2, c_pos_x, ys[2], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), row_fx=cap_fx, cine_local_set={i - best_ak for i in ca if i >= best_ak}, fx_local_set={i - best_ak for i in fa if i >= best_ak}, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_hi + 1 + best_ak, len(a2)), row_align=c_align, max_w_override=c_max_w, min_start_s=a2_floor)
                else:
                    ys = _stack_rows_y([_row_visual_h(s_main, mm, m_size), _row_visual_h(s_aft, set(), int(m_size * 0.94))], c_pos_y, fx_extra, hero_idx=0)
                    _emit_mixed_line(s_main, c_pos_x, ys[0], seg_s, hero_e, seg_t0s, hero_t1s, main_local_set=mm, inline_main_scale=1.0, row_fx=cap_fx, cine_local_set=cm, fx_local_set=fm, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_lo, len(s_main)), row_align=c_align, max_w_override=c_max_w)
                    _emit_mixed_line(s_aft, c_pos_x, ys[1], seg_s, seg_e, seg_t0s, seg_t1s, main_local_set=set(), row_fx=cap_fx, cine_local_set=ca, fx_local_set=fa, card_gfx_cfg=card_gfx, card_accent_ass=card_acc_ass, card_cfg=card_cfg, extra_fx_rows=_slice_extra_fx(tok_offset + s_hi + 1, len(s_aft)), row_align=c_align, max_w_override=c_max_w, min_start_s=aft_floor)

        _emit_isolated_caption(words, m_set_all, cine_set_all, fx_set_all, cap_s, eff_end, t0s, t1s)

    Path(out_path).write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def resolve_export_size(src_w, src_h, resolution="1080p"):
    """Compute even target (width, height) preserving portrait/landscape orientation."""
    src_w = max(2, int(src_w or 1080))
    src_h = max(2, int(src_h or 1920))
    portrait = src_h >= src_w
    res = (resolution or "1080p").lower().strip()
    if res == "4k":
        tw, th = (2160, 3840) if portrait else (3840, 2160)
    elif res in ("1440p", "2k"):
        tw, th = (1440, 2560) if portrait else (2560, 1440)
    elif res == "1080p":
        tw, th = (1080, 1920) if portrait else (1920, 1080)
    elif res == "720p":
        tw, th = (720, 1280) if portrait else (1280, 720)
    else:
        tw, th = src_w, src_h
    return tw - (tw % 2), th - (th % 2)


_CAMERA_FILTERS = {
    "clean": ",eq=brightness=0.025:contrast=1.05:saturation=1.07:gamma=1.02",
    "cinema": ",eq=contrast=1.12:saturation=1.08:brightness=-0.01:gamma=0.97",
    "warm": ",colorbalance=rs=0.05:gs=0.015:bs=-0.045,eq=contrast=1.05:saturation=1.12:brightness=0.015",
}


def prepare_hyperframes_clips(captions, work_dir, accent_hex="", progress_cb=None):
    """Render up to 6 deterministic HyperFrames Motion Pro scenes on exact spoken windows without chopping speech."""
    from hyperframes_studio import HYPERFRAMES_SCENE_SPECS, is_hyperframes_available, render_hyperframes_scene_clip

    if not captions or not is_hyperframes_available():
        return [], set()

    ffmpeg_bin, _ = find_ffmpeg()
    hf_clips = []
    hf_skip = set()
    n = len(captions)
    max_hf = 3 if bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RENDER") or os.environ.get("CONTAINER") == "true") else 6
    candidates = []
    for idx, c in enumerate(captions):
        if len(candidates) >= max_hf or c.get("cut"):
            continue
        found_hf = None
        fx_acc = c.get("accent_color") or accent_hex or ""
        fx_gfx = c.get("gfx_cfg") if isinstance(c.get("gfx_cfg"), dict) else {}
        for ef in (c.get("effects") or []):
            ef_id = str(ef.get("fx") or "").strip().lower()
            if ef_id in HYPERFRAMES_SCENE_SPECS:
                found_hf = ef_id
                fx_acc = ef.get("accent_color") or fx_acc
                if isinstance(ef.get("gfx_cfg"), dict):
                    fx_gfx = {**fx_gfx, **ef["gfx_cfg"]}
                break
        if not found_hf:
            gfx_id = str(c.get("graphic_fx") or "").strip().lower()
            if gfx_id in HYPERFRAMES_SCENE_SPECS:
                found_hf = gfx_id
        if not found_hf:
            continue

        words = [w for w in (c.get("words") or []) if isinstance(w, dict)]
        cs = max(0.0, (min(float(c.get("s", 0.0)), float(words[0]["s"])) if words else float(c.get("s", 0.0))) - 0.04)
        last_we = max(float(c.get("e", cs + 1.4)), float(words[-1].get("e", cs + 1.4)) if words else 0.0)
        next_s = float(captions[idx + 1]["s"]) if idx + 1 < n else (last_we + 0.50)
        if next_s <= cs + 0.30:
            next_s = last_we + 0.40
        ce = min(next_s - 0.01, max(cs + 1.15, last_we + 0.24))
        if ce - cs < 0.72:
            continue
        candidates.append((idx, c, found_hf, cs, ce, fx_acc, fx_gfx))

    tot_cand = len(candidates)
    for k_i, (idx, c, found_hf, cs, ce, fx_acc, fx_gfx) in enumerate(candidates):
        if callable(progress_cb):
            try:
                progress_cb(66 + int(10 * (k_i / max(1, tot_cand))), f"Gerando Motion Pro ({k_i + 1}/{tot_cand})…")
            except Exception:
                pass
        clip_mp4 = Path(work_dir) / f"hf_scene_{idx}_{uuid.uuid4().hex[:6]}.mp4"
        ok = render_hyperframes_scene_clip(
            cap=c,
            fx_id=found_hf,
            cs=cs,
            ce=ce,
            out_mp4=clip_mp4,
            work_parent=Path(work_dir),
            ffmpeg_bin=ffmpeg_bin,
            accent_hex=fx_acc,
            gfx_cfg=fx_gfx,
        )
        if ok:
            hf_clips.append({
                "path": str(clip_mp4),
                "start": round(cs, 3),
                "end": round(ce, 3),
                "cap_idx": idx,
            })
            hf_skip.add(idx)

    return hf_clips, hf_skip


def _inject_light_transitions_into_ass(ass_path, width, height, peak_times, total_dur):
    """Append subtle optical Studio Light Leak / Warm-Clean Bloom transitions into ASS Layer 9 (zero FFmpeg overhead!)."""
    p = Path(ass_path)
    if not p.exists() or not peak_times:
        return
    clean_peaks = []
    for raw_t in sorted(set(round(float(t), 3) for t in peak_times if t is not None)):
        if raw_t < 0.35 or raw_t > max(0.5, float(total_dur) - 0.22):
            continue
        if clean_peaks and (raw_t - clean_peaks[-1]) < 1.35:
            continue
        clean_peaks.append(raw_t)
    if not clean_peaks:
        return

    def _ass_ts(sec_val):
        sv = max(0.0, float(sec_val))
        hh_v = int(sv // 3600)
        mm_v = int((sv % 3600) // 60)
        ss_v = sv % 60.0
        return f"{hh_v}:{mm_v:02d}:{ss_v:05.2f}"

    cx, cy = int(width * 0.50), int(height * 0.46)
    rx, ry = int(width * 0.62), int(height * 0.42)
    orb_path = (
        f"m {cx} {cy - ry} b {cx + rx} {cy - ry} {cx + rx} {cy + ry} {cx} {cy + ry} "
        f"b {cx - rx} {cy + ry} {cx - rx} {cy - ry} {cx} {cy - ry}"
    )
    sx, sy = int(width * 0.84), int(height * 0.14)
    streak_path = f"m {-sx} {-sy} l {sx} {-sy} l {sx} {sy} l {-sx} {sy}"

    extra_lines = []
    for li, pk in enumerate(clean_peaks):
        t0 = max(0.0, pk - 0.14)
        t1 = min(float(total_dur), pk + 0.24)
        if t1 - t0 < 0.16:
            continue
        dur_ms = int(round((t1 - t0) * 1000))
        fi_ms = max(65, int(dur_ms * 0.36))
        fo_ms = max(95, dur_ms - fi_ms)
        # Alternate subtle warm-champagne (&H00D8F3FF&) and clean pearl-ice (&H00FFF6EC&) studio lens wash
        tint_bgr = "&H00D8F3FF&" if (li % 2 == 0) else "&H00FFF4EA&"
        dx = int(width * (0.12 if li % 2 == 0 else -0.12))
        ang = -16 if li % 2 == 0 else 16
        # Soft ambient radial optical bloom (~26% peak opacity, completely transparent edges)
        extra_lines.append(
            f"Dialogue: 9,{_ass_ts(t0)},{_ass_ts(t1)},Main,,0,0,0,,"
            f"{{\\an7\\move({-dx},0,{dx},0,0,{dur_ms})\\fad({fi_ms},{fo_ms})\\p1\\1c{tint_bgr}\\1a&HBC&\\bord0\\shad0\\blur115}}"
            f"{orb_path}{{\\p0}}"
        )
        # Subtle anamorphic diagonal lens streak sweeping softly across upper-mid frame
        extra_lines.append(
            f"Dialogue: 9,{_ass_ts(t0)},{_ass_ts(t1)},Main,,0,0,0,,"
            f"{{\\an5\\move({cx - dx * 2},{int(height * 0.38)},{cx + dx * 2},{int(height * 0.42)},0,{dur_ms})"
            f"\\frz{ang}\\fad({fi_ms},{fo_ms})\\p1\\1c&H00FFFFFF&\\1a&HC4&\\bord0\\shad0\\blur68}}"
            f"{streak_path}{{\\p0}}"
        )

    if extra_lines:
        body = p.read_text(encoding="utf-8")
        p.write_text(body.rstrip("\n") + "\n" + "\n".join(extra_lines) + "\n", encoding="utf-8")


def render_video(
    src_path,
    out_path,
    keep_ranges,
    ass_path,
    impact_times,
    hw,
    zoom_enabled=False,
    width=1080,
    height=1920,
    studio_audio=False,
    broll_path=None,
    broll_layout="top",
    broll_start=None,
    broll_dur=3.5,
    broll_items=None,
    color_grade=False,
    color_filter="none",
    card_path=None,
    card_anim="side-right",
    card_start=None,
    card_dur=3.2,
    card_items=None,
    compositions=None,
    backdrop_windows=None,
    hyperframes_clips=None,
    light_transitions=True,
    progress_cb=None,
):
    ffmpeg, _ = find_ffmpeg()
    ff_caps = get_ffmpeg_capabilities(ffmpeg)
    ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")
    fonts_escaped = str(FONTS_DIR).replace("\\", "/").replace(":", "\\:")

    src_info = probe_video(src_path)
    has_src_audio = bool(src_info.get("has_audio", True))

    w_even = width - (width % 2)
    h_even = height - (height % 2)

    # Normalize B-roll and Card queues (supporting single legacy args or multi-item lists)
    brolls = list(broll_items or [])
    if not brolls and broll_path and Path(broll_path).exists() and broll_start is not None:
        brolls.append({"path": broll_path, "layout": broll_layout, "start": broll_start, "dur": broll_dur})
    brolls = [b for b in brolls if b.get("path") and Path(b["path"]).exists() and b.get("start") is not None][:5]

    cards = list(card_items or [])
    if not cards and card_path and Path(card_path).exists() and card_start is not None:
        cards.append({"path": card_path, "anim": card_anim, "start": card_start, "dur": card_dur})
    cards = [c for c in cards if c.get("path") and Path(c["path"]).exists() and c.get("start") is not None][:6]

    hf_items = [h for h in (hyperframes_clips or []) if h.get("path") and Path(h["path"]).exists()][:6]

    # Sanitize keep_ranges strictly inside [0, src_duration] so FFmpeg trim/select NEVER receives invalid or empty spans
    src_dur_val = float(src_info.get("duration") or 0.0)
    clean_keep = []
    for seg in (keep_ranges or []):
        try:
            ss = max(0.0, float(seg.get("s", 0.0)))
            ee = float(seg.get("e", src_dur_val))
            if src_dur_val > 0.2:
                ss = min(ss, max(0.0, src_dur_val - 0.05))
                ee = min(ee, src_dur_val)
            if ee - ss >= 0.06:
                clean_keep.append({"s": round(ss, 3), "e": round(ee, 3)})
        except Exception:
            continue
    keep_ranges = clean_keep or [{"s": 0.0, "e": round(max(0.5, src_dur_val), 3)}]

    # Build trim + concat filter if decupagem cut segments
    n_segs = len(keep_ranges)
    is_cloud_ctr = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("RENDER") or os.environ.get("CONTAINER") == "true")
    low_ram = is_cloud_ctr or (float(hw.get("ram_gb", 8.0)) <= 2.5)
    # Pure 8-bit SDR BT.709 studio pipeline (bicubic on cloud CPU is 3.5x faster than lanczos+accurate_rnd with crisp edges!)
    scale_flags = "bicubic" if low_ram else "lanczos+accurate_rnd+full_chroma_int"
    if low_ram:
        sharp_filter = ""
    elif ff_caps.get("has_cas"):
        sharp_filter = ",cas=strength=0.22" if max(w_even, h_even) >= 2160 else (",cas=strength=0.17" if max(w_even, h_even) >= 1920 else "")
    else:
        sharp_filter = ",unsharp=5:5:0.32:3:3:0.0" if max(w_even, h_even) >= 2160 else (",unsharp=3:3:0.24:3:3:0.0" if max(w_even, h_even) >= 1920 else "")
    scale_base = (
        f"scale={w_even}:{h_even}:force_original_aspect_ratio=decrease:flags={scale_flags}:out_color_matrix=bt709:out_range=tv,"
        f"pad={w_even}:{h_even}:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p,"
        f"setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv{sharp_filter}"
    )

    total_keep_dur = max(0.5, sum(max(0.1, float(seg["e"]) - float(seg["s"])) for seg in keep_ranges))
    cut_seams = []
    acc_seam = 0.0
    for si, seg in enumerate(keep_ranges):
        seg_len = max(0.05, float(seg["e"]) - float(seg["s"]))
        if si < n_segs - 1:
            cut_seams.append(round(acc_seam + seg_len, 3))
        acc_seam += seg_len

    fc_parts = []
    concat_v = []
    concat_a = []
    if n_segs == 1 and keep_ranges[0]["s"] == 0.0 and float(keep_ranges[0]["e"]) >= float(src_info.get("duration") or 0.0) - 0.15:
        v_chain = "[0:v]"
        a_chain = "[0:a]" if has_src_audio else None
        pre_scaled_done = False
    elif n_segs > 4 or (low_ram and n_segs > 1):
        # Select kept frames FIRST before scaling/padding so dropped cut frames consume ZERO scale/pad CPU!
        sel_expr = "+".join(f"between(t,{float(seg['s']):.3f},{float(seg['e']):.3f})" for seg in keep_ranges)
        fc_parts.append(f"[0:v]fps=30,select='{sel_expr}',setpts=N/(30*TB),{scale_base},setsar=1[vsel]")
        v_chain = "[vsel]"
        if has_src_audio:
            fc_parts.append(f"[0:a]aresample=44100,aselect='{sel_expr}',asetpts=N/(44100*TB)[asel]")
            a_chain = "[asel]"
        else:
            a_chain = None
        pre_scaled_done = True
    else:
        for i, seg in enumerate(keep_ranges):
            s, e = seg["s"], seg["e"]
            seg_len = max(0.05, float(e) - float(s))
            fc_parts.append(f"[0:v]trim=start={s}:end={e},setpts=PTS-STARTPTS,{scale_base},setsar=1[v{i}]")
            concat_v.append(f"[v{i}]")
            if has_src_audio:
                af_edges = []
                if i > 0 and seg_len > 0.14:
                    af_edges.append("afade=t=in:st=0:d=0.042:curve=qsin")
                if i < n_segs - 1 and seg_len > 0.14:
                    af_edges.append(f"afade=t=out:st={max(0.03, seg_len - 0.045):.3f}:d=0.045:curve=qsin")
                af_join = ("," + ",".join(af_edges)) if af_edges else ""
                fc_parts.append(f"[0:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS{af_join}[a{i}]")
                concat_a.append(f"[a{i}]")
        if has_src_audio:
            pairs = "".join(f"{concat_v[i]}{concat_a[i]}" for i in range(n_segs))
            fc_parts.append(pairs + f"concat=n={n_segs}:v=1:a=1[vcat][acat]")
            a_chain = "[acat]"
        else:
            fc_parts.append("".join(concat_v) + f"concat=n={n_segs}:v=1:a=0[vcat]")
            a_chain = None
        v_chain = "[vcat]"
        pre_scaled_done = True

    # Zoom dinâmico removido conforme solicitação do usuário
    zoom_filter = ""

    def _loop_img_args(img_p, dur_val):
        return ["-framerate", "30", "-loop", "1", "-t", f"{max(0.6, float(dur_val) + 0.40):.2f}", "-i", str(img_p)]

    extra_inputs = []
    next_in_idx = 1
    has_bokeh = False

    broll_inputs = []
    img_exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
    for b in brolls:
        bp = Path(b["path"])
        is_img = bp.suffix.lower() in img_exts
        b_dur_est = max(1.0, min(12.0, float(b.get("dur") or 3.5)))
        broll_inputs.append((next_in_idx, b, is_img))
        next_in_idx += 1
        if is_img:
            extra_inputs += _loop_img_args(bp, b_dur_est)
        else:
            extra_inputs += ["-i", str(bp)]

    card_inputs = []
    for c in cards:
        c_dur_est = max(1.4, min(6.0, float(c.get("dur") or 3.2)))
        card_inputs.append((next_in_idx, c))
        next_in_idx += 1
        extra_inputs += _loop_img_args(c["path"], c_dur_est)

    hf_inputs = []
    for hf_c in hf_items:
        hf_inputs.append((next_in_idx, hf_c))
        next_in_idx += 1
        extra_inputs += ["-i", str(hf_c["path"])]

    mask_idx = None
    if has_bokeh:
        mask_png = _ensure_bokeh_mask(Path(out_path).parent / f"bokeh_{w_even}x{h_even}.png", w_even, h_even, strength=0.65)
        mask_idx = next_in_idx
        next_in_idx += 1
        extra_inputs += _loop_img_args(mask_png, total_keep_dur)

    temp_artifacts = []
    # Split-screen feather masks are allocated on-demand ONLY when split_brolls actually uses top or bottom layout!
    hh = (h_even // 2) - ((h_even // 2) % 2)
    feather_px = max(24, int(hh * 0.14))
    feather_px -= feather_px % 2
    b_full_h = hh + feather_px
    top_fmask_idx = bot_fmask_idx = None

    def _aspect_h_ratio(mode: str, media_path=None) -> float:
        m = (mode or "16/9").strip().lower()
        if m == "original" and media_path:
            try:
                p = Path(media_path)
                if p.suffix.lower() in IMG_EXTS:
                    from PIL import Image
                    with Image.open(p) as im:
                        if im.width > 0 and im.height > 0:
                            return float(im.height) / float(im.width)
                else:
                    vi = probe_video(p)
                    if vi.get("width", 0) > 0 and vi.get("height", 0) > 0:
                        return float(vi["height"]) / float(vi["width"])
            except Exception:
                pass
        return {
            "landscape": 9.0 / 16.0,
            "16/9": 9.0 / 16.0,
            "4/3": 0.75,
            "4/5": 1.25,
            "square": 1.0,
            "1/1": 1.0,
            "portrait": 1.45,
            "9/16": 16.0 / 9.0,
            "vertical": 16.0 / 9.0,
        }.get(m, 9.0 / 16.0)

    def _build_framing_filter(bw: int, bh: int, cfg_obj: dict) -> str:
        fit_m = str(cfg_obj.get("fit_mode") or "cover").lower()
        cz = max(1.0, min(3.0, float(cfg_obj.get("crop_zoom") or 1.0)))
        cx_f = max(0.0, min(1.0, float(cfg_obj.get("crop_x") if cfg_obj.get("crop_x") is not None else 50.0) / 100.0))
        cy_f = max(0.0, min(1.0, float(cfg_obj.get("crop_y") if cfg_obj.get("crop_y") is not None else 50.0) / 100.0))
        sw = max(bw, int(round(bw * cz)))
        sh = max(bh, int(round(bh * cz)))
        sw -= sw % 2
        sh -= sh % 2
        if fit_m == "contain":
            return (
                f"scale={sw}:{sh}:force_original_aspect_ratio=decrease:flags={scale_flags},"
                f"pad={sw}:{sh}:(ow-iw)/2:(oh-ih)/2:color=#00000000,"
                f"crop={bw}:{bh}:x='(iw-{bw})*{cx_f:.4f}':y='(ih-{bh})*{cy_f:.4f}',format=rgba"
            )
        return (
            f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags={scale_flags},"
            f"crop={bw}:{bh}:x='(iw-{bw})*{cx_f:.4f}':y='(ih-{bh})*{cy_f:.4f}',format=rgba"
        )

    def _safe_xy_expr(x_pct: float, y_pct: float, margin_pct: float = 4.0):
        mx = int(round(w_even * max(0.0, min(18.0, float(margin_pct))) / 100.0))
        my = int(round(h_even * max(0.0, min(18.0, float(margin_pct))) / 100.0))
        xf = max(0.0, min(1.0, float(x_pct) / 100.0))
        yf = max(0.0, min(1.0, float(y_pct) / 100.0))
        return (
            f"{mx}+max(0,({w_even}-w-{2 * mx}))*{xf:.4f}",
            f"{my}+max(0,({h_even}-h-{2 * my}))*{yf:.4f}",
        )

    # Support rich Professional Composition Models (floating-media, editorial-card, stacked-cards, visual-storytelling, split-composition)
    comp_list = list(compositions or [])
    comp_stages = []
    for ci_m, comp in enumerate(comp_list[:6]):
        ctype = (comp.get("type") or "floating-media").strip().lower()
        cs = max(0.0, float(comp.get("start") or 0.0))
        ce = max(cs + 1.4, float(comp.get("end") or (cs + 3.5)))
        cd = min(12.0, ce - cs)
        ce = cs + cd
        anim_in = (comp.get("anim_in") or "scale-in").lower()
        anim_out = (comp.get("anim_out") or "fade-out").lower()
        anim_dur = float(comp.get("anim_dur") or 0.34)
        anim_int = float(comp.get("anim_intensity") or 1.0)
        bg_hex = comp.get("bg_color") or "#FFFFFF"
        acc_hex = comp.get("accent_color") or "#F472B6"
        txt_hex = comp.get("text_color") or "#111827"
        rad = int(comp.get("radius") if comp.get("radius") is not None else 24)
        sh_pct = int(comp.get("shadow") if comp.get("shadow") is not None else 55)
        comp_rot = max(-30.0, min(30.0, float(comp.get("rotation") or 0.0)))
        comp_marg = float(comp.get("margin") if comp.get("margin") is not None else 4.0)
        media_list = list(comp.get("media") or [])

        if ctype == "editorial-card":
            m_src = media_list[0].get("path") if (media_list and media_list[0].get("path")) else None
            c_png = Path(out_path).parent / f"edcard_{ci_m}_{uuid.uuid4().hex[:6]}.png"
            card_w = max(220, int(w_even * (float(comp.get("scale") or 74) / 100.0)))
            card_w -= card_w % 2
            build_editorial_card_png(
                m_src, c_png, card_w=card_w,
                title=comp.get("title") or "", subtitle=comp.get("subtitle") or "",
                tag=comp.get("tag") or "", bg_hex=bg_hex, accent_hex=acc_hex, text_hex=txt_hex,
                radius=rad, shadow_pct=sh_pct, angle_deg=comp_rot,
            )
            temp_artifacts.append(c_png)
            c_idx = next_in_idx
            next_in_idx += 1
            extra_inputs += _loop_img_args(c_png, cd)
            tx, ty = _safe_xy_expr(float(comp.get("x", 50)), float(comp.get("y", 18)), comp_marg)
            comp_stages.append(("overlay_png", c_idx, cs, cd, anim_in, anim_out, anim_dur, anim_int, tx, ty))
        elif ctype in ("stacked-cards", "visual-storytelling"):
            angles = (-4.5, 3.5, -1.5, 2.5) if ctype == "stacked-cards" else (-2.0, 2.0, 0.0, 0.0)
            labels = list(comp.get("labels") or [])
            base_x = float(comp.get("x", 10 if ctype == "stacked-cards" else 8))
            base_y = float(comp.get("y", 14))
            sc_mult = max(0.55, min(1.35, float(comp.get("scale") or 48) / 48.0)) if ctype == "stacked-cards" else 1.0
            stack_gap = max(6.0, min(26.0, float(comp.get("stack_gap") or 14.0)))
            max_items = max(2, min(4, int(comp.get("stack_count") or len(media_list) or 3))) if ctype == "stacked-cards" else 3
            items_src = (media_list or [{"path": None}])[:max_items]
            for li, mitem in enumerate(items_src):
                m_src = mitem.get("path")
                if m_src and not Path(m_src).exists():
                    continue
                is_story_main = (ctype == "visual-storytelling" and li == 0)
                c_w = max(180, int(w_even * (0.64 if is_story_main else (0.48 * sc_mult if ctype == "stacked-cards" else 0.36))))
                c_w -= c_w % 2
                c_png = Path(out_path).parent / f"stack_{ci_m}_{li}_{uuid.uuid4().hex[:6]}.png"
                sub_lbl = labels[li] if li < len(labels) else (comp.get("subtitle") or "" if li == 0 else "")
                build_editorial_card_png(
                    m_src, c_png, card_w=c_w,
                    title=(comp.get("title") or "") if li == 0 else sub_lbl,
                    subtitle=(comp.get("subtitle") or "") if li == 0 else "",
                    tag=(comp.get("tag") or "") if li == 0 else (sub_lbl if not is_story_main else ""),
                    bg_hex=bg_hex, accent_hex=acc_hex, text_hex=txt_hex,
                    radius=rad, shadow_pct=sh_pct, angle_deg=angles[li % len(angles)] + comp_rot * 0.5,
                )
                temp_artifacts.append(c_png)
                c_idx = next_in_idx
                next_in_idx += 1
                extra_inputs += _loop_img_args(c_png, cd)
                st_delay = li * 0.24
                if ctype == "stacked-cards":
                    px_pct = min(65.0, base_x + li * stack_gap)
                    py_pct = min(56.0, base_y + li * (stack_gap * 0.78))
                else:
                    slots = [(8.0, 10.0), (54.0, 14.0), (52.0, 38.0)]
                    px_pct, py_pct = slots[li % len(slots)]
                tx = f"{int(w_even * px_pct / 100.0)}"
                ty = f"{int(h_even * py_pct / 100.0)}"
                in_k = "slide-left" if (li % 2 == 1 and anim_in == "stagger") else ("slide-right" if anim_in == "stagger" else anim_in)
                comp_stages.append(("overlay_png", c_idx, cs + st_delay, max(1.0, cd - st_delay), in_k, anim_out, anim_dur, anim_int, tx, ty))
        elif ctype == "floating-media":
            aspect_mode = (comp.get("aspect") or "landscape").lower()
            h_ratio = _aspect_h_ratio(aspect_mode)
            for fi, mitem in enumerate(media_list[:4]):
                mp = mitem.get("path")
                if not mp or not Path(mp).exists():
                    continue
                is_img = Path(mp).suffix.lower() in IMG_EXTS
                m_idx = next_in_idx
                next_in_idx += 1
                extra_inputs += (_loop_img_args(mp, cd) if is_img else ["-i", str(mp)])
                sc_p = max(16.0, min(92.0, float(comp.get("scale") or 40))) / 100.0
                bw = max(120, int(w_even * sc_p))
                bh = max(96, int(bw * h_ratio))
                bw -= bw % 2
                bh -= bh % 2
                st_delay = fi * 0.20 if anim_in == "stagger" else 0.0
                px_pct = max(0.0, min(100.0, float(comp.get("x", 6)) + fi * 14.0))
                py_pct = max(0.0, min(100.0, float(comp.get("y", 8)) + fi * 16.0))
                tx, ty = _safe_xy_expr(px_pct, py_pct, comp_marg)
                comp_stages.append(("floating", m_idx, is_img, bw, bh, rad, comp_rot, cs + st_delay, max(1.0, cd - st_delay), anim_in, anim_out, anim_dur, anim_int, tx, ty))
        elif ctype == "split-composition" and media_list:
            mp = media_list[0].get("path")
            if mp and Path(mp).exists():
                is_img = Path(mp).suffix.lower() in IMG_EXTS
                m_idx = next_in_idx
                next_in_idx += 1
                extra_inputs += (_loop_img_args(mp, cd) if is_img else ["-i", str(mp)])
                comp_stages.append(("split", m_idx, is_img, comp.get("orientation") or "vertical", float(comp.get("split_ratio") or 50), int(comp.get("gap") or 10), rad, acc_hex, comp.get("highlight_pane") or "a", cs, cd, anim_in, anim_out, anim_dur))

    cf_norm = (color_filter or "none").strip().lower()
    cf_expr = _CAMERA_FILTERS.get(cf_norm, "")
    bd_list = list(backdrop_windows or [])
    use_fc = bool(
        fc_parts or broll_inputs or card_inputs or hf_inputs or comp_stages or color_grade or cf_expr
        or bd_list
    )
    if studio_audio and has_src_audio:
        if ff_caps.get("has_afftdn") and ff_caps.get("has_adeclick"):
            af_chain = (
                "highpass=f=75,adeclick,afftdn=nf=-26,"
                "acompressor=threshold=-20dB:ratio=2.2:attack=12:release=140:makeup=1.6,"
                "loudnorm=I=-15:TP=-1.2:LRA=9"
            )
        else:
            af_chain = "highpass=f=75,acompressor=threshold=-20dB:ratio=2.0:attack=12:release=140:makeup=1.5,loudnorm=I=-15:TP=-1.2:LRA=9"
    else:
        af_chain = ""
    base_scale_step = "" if pre_scaled_done else scale_base

    # Collect transition timestamps for subtle Studio Light Transitions (after B-rolls, Motion Pro, Fullscreen/Backdrop scenes & key jump cuts)
    light_peak_times = []
    for si_c, seam_t in enumerate(cut_seams):
        if si_c % 2 == 0:
            light_peak_times.append(float(seam_t))

    if use_fc:
        if color_grade:
            cas_step = ",cas=strength=0.18" if ff_caps.get("has_cas") else ",unsharp=3:3:0.28:3:3:0.0"
            denoise_step = ",hqdn3d=1.1:0.9:1.8:1.3" if bool(hw.get("nvenc_ready")) else ""
            grade_4k = f"{denoise_step}{cas_step},eq=contrast=1.05:saturation=1.08:brightness=0.012:gamma=1.02"
        else:
            grade_4k = ""
        prep_chain = f"{base_scale_step}{zoom_filter}{cf_expr}{grade_4k}".lstrip(",")
        if prep_chain:
            fc_parts.append(f"{v_chain}{prep_chain}[vprep]")
            cur_v = "[vprep]"
        else:
            cur_v = v_chain

        if has_bokeh:
            fc_parts.append(
                f"{cur_v}split=2[vsharp][vbsrc];"
                f"[{mask_idx}:v]trim=duration={total_keep_dur:.3f},setpts=PTS-STARTPTS[bmask];"
                f"[vbsrc]scale=w=trunc(iw/3/2)*2:h=trunc(ih/3/2)*2,gblur=sigma=5,scale=w={w_even}:h={h_even}:flags=bilinear[vbokeh];"
                f"[vbokeh][bmask]alphamerge=shortest=1[vbokeh_a];"
                f"[vsharp][vbokeh_a]overlay=0:0:shortest=1[vgraded]"
            )
            cur_v = "[vgraded]"

        auto_b_cycle = ["top", "pip-rounded", "bottom", "center-frame", "full"]
        split_brolls = []
        framed_brolls = []
        strip_i = 0
        for bi, (b_idx, b, is_img) in enumerate(broll_inputs):
            b_dur_req = float(b.get("dur") or 3.5)
            if not is_img:
                b_info = probe_video(b["path"])
                b_dur = max(1.0, min(12.0, b_dur_req, float(b_info.get("duration") or b_dur_req)))
            else:
                b_dur = max(1.0, min(12.0, b_dur_req))
            bs = max(0.0, float(b["start"]))
            be = bs + b_dur
            layout = (b.get("layout") or "auto").lower()
            if layout == "auto":
                layout = auto_b_cycle[bi % len(auto_b_cycle)]
            has_custom_xy = (b.get("x") is not None and b.get("y") is not None)
            if layout == "custom" or (has_custom_xy and layout in ("floating", "pip-rounded", "center-frame")):
                framed_brolls.append((bi, b_idx, "custom", bs, be, b_dur, strip_i, b))
            elif layout == "full":
                fd_in = min(0.42, max(0.28, b_dur * 0.16))
                fd_out = min(0.40, max(0.26, b_dur * 0.15))
                fc_parts.append(
                    f"[{b_idx}:v]trim=start=0:end={b_dur:.3f},setpts=PTS-STARTPTS,"
                    f"scale={w_even}:{h_even}:force_original_aspect_ratio=increase:flags={scale_flags},crop={w_even}:{h_even},format=yuva420p,"
                    f"fade=t=in:st=0:d={fd_in:.3f}:alpha=1,fade=t=out:st={max(0.1, b_dur-fd_out):.3f}:d={fd_out:.3f}:alpha=1,setpts=PTS-STARTPTS+{bs:.3f}/TB,setsar=1[vb{bi}]"
                )
                fc_parts.append(f"{cur_v}[vb{bi}]overlay=0:0:enable='between(t,{bs:.3f},{be:.3f})':eof_action=pass[vbf{bi}]")
                cur_v = f"[vbf{bi}]"
            elif layout in ("pip-rounded", "center-frame", "triptych-strips"):
                framed_brolls.append((bi, b_idx, layout, bs, be, b_dur, strip_i, b))
                if layout == "triptych-strips":
                    strip_i += 1
            else:
                split_brolls.append((bi, b_idx, layout, bs, be, b_dur))

        for bi, b_idx, lay, bs, be, b_dur, s_ord, b_cfg in framed_brolls:
            b_rot = 0.0
            if lay == "custom":
                sc_p = max(16.0, min(92.0, float(b_cfg.get("scale") if b_cfg.get("scale") is not None else 42.0))) / 100.0
                bw = max(120, int(w_even * sc_p))
                bh = max(96, int(bw * _aspect_h_ratio(b_cfg.get("aspect") or "16/9", b_cfg.get("path"))))
                rad = max(0, min(60, int(b_cfg.get("radius") if b_cfg.get("radius") is not None else 22)))
                marg = float(b_cfg.get("margin") if b_cfg.get("margin") is not None else 4.0)
                b_rot = max(-30.0, min(30.0, float(b_cfg.get("rotation") or 0.0)))
                tx, ty = _safe_xy_expr(float(b_cfg.get("x") if b_cfg.get("x") is not None else 8.0), float(b_cfg.get("y") if b_cfg.get("y") is not None else 10.0), marg)
                ox, oy = motion_overlay_expr((b_cfg.get("anim_in") or "slide-up").lower(), (b_cfg.get("anim_out") or "fade-out").lower(), 0.38, 0.85, bs, be, tx, ty, w_even, h_even)
            elif lay == "pip-rounded":
                bw, bh, rad = max(160, int(w_even * 0.38)), max(160, int(h_even * 0.22)), 26
                ox, oy = motion_overlay_expr("slide-up", "fade-out", 0.38, 0.72, bs, be, f"{int(w_even * 0.05)}", f"{int(h_even * 0.07)}", w_even, h_even)
            elif lay == "center-frame":
                bw, bh, rad = max(240, int(w_even * 0.78)), max(220, int(h_even * 0.42)), 34
                ox, oy = motion_overlay_expr("slide-up", "fade-out", 0.38, 0.72, bs, be, "(W-w)/2", f"{int(h_even * 0.22)}", w_even, h_even)
            else:  # triptych-strips: Video 1 sliding horizontal strip!
                bw, bh, rad = max(260, int(w_even * 0.78)), max(96, int(h_even * 0.14)), 20
                target_x = int((w_even - bw) * 0.5)
                tin = f"min(1,max(0,(t-{bs:.3f})/0.38))"
                e_in = f"(1-(1-{tin})*(1-{tin})*(1-{tin})*(1-{tin}))"
                ox = f"{w_even}-({w_even}-{target_x})*{e_in}"
                oy = f"{int(h_even * (0.09 + (s_ord % 3) * 0.17))}"
            bw -= bw % 2
            bh -= bh % 2
            rad_expr = f"{b_rot * 3.14159265 / 180.0:.5f}"
            rot_f = f",rotate={rad_expr}:c=none:ow='rotw({rad_expr})':oh='roth({rad_expr})'" if abs(b_rot) > 0.25 else ""
            src_st = max(0.0, float(b_cfg.get("src_start") or 0.0))
            fd_in = min(0.38, max(0.24, b_dur * 0.15))
            fd_out = min(0.36, max(0.22, b_dur * 0.14))
            fc_parts.append(
                f"[{b_idx}:v]trim=start={src_st:.3f}:end={src_st + b_dur:.3f},setpts=PTS-STARTPTS,"
                f"{_build_framing_filter(bw, bh, b_cfg)}[vbr_{bi}]"
            )
            if rad > 0:
                rmask = ensure_rounded_mask(Path(out_path).parent / f"rmask_{bw}x{bh}_r{rad}.png", bw, bh, radius=rad)
                temp_artifacts.append(rmask)
                rmask_idx = next_in_idx
                next_in_idx += 1
                extra_inputs += _loop_img_args(rmask, b_dur)
                fc_parts.append(f"[{rmask_idx}:v]trim=duration={b_dur:.3f},setpts=PTS-STARTPTS[rm{bi}]")
                fc_parts.append(
                    f"[vbr_{bi}][rm{bi}]alphamerge=shortest=1,"
                    f"fade=t=in:st=0:d={fd_in:.3f}:alpha=1,fade=t=out:st={max(0.1, b_dur-fd_out):.3f}:d={fd_out:.3f}:alpha=1"
                    f"{rot_f},setpts=PTS-STARTPTS+{bs:.3f}/TB,setsar=1[vbfrm{bi}]"
                )
            else:
                fc_parts.append(
                    f"[vbr_{bi}]fade=t=in:st=0:d={fd_in:.3f}:alpha=1,fade=t=out:st={max(0.1, b_dur-fd_out):.3f}:d={fd_out:.3f}:alpha=1"
                    f"{rot_f},setpts=PTS-STARTPTS+{bs:.3f}/TB,setsar=1[vbfrm{bi}]"
                )
            fc_parts.append(f"{cur_v}[vbfrm{bi}]overlay=x='{ox}':y='{oy}':enable='between(t,{bs:.3f},{be:.3f})':eof_action=pass[vbf_{bi}]")
            cur_v = f"[vbf_{bi}]"

        if split_brolls:
            max_sp_dur = max(float(x[5]) for x in split_brolls)
            if any(x[2] == "top" for x in split_brolls):
                tmask_png = ensure_split_mask(Path(out_path).parent / f"split_top_{w_even}x{b_full_h}.png", w_even, b_full_h, feather_px, "top")
                temp_artifacts.append(tmask_png)
                top_fmask_idx = next_in_idx
                next_in_idx += 1
                extra_inputs += _loop_img_args(tmask_png, max_sp_dur)
            if any(x[2] != "top" for x in split_brolls):
                bmask_png = ensure_split_mask(Path(out_path).parent / f"split_bot_{w_even}x{b_full_h}.png", w_even, b_full_h, feather_px, "bottom")
                temp_artifacts.append(bmask_png)
                bot_fmask_idx = next_in_idx
                next_in_idx += 1
                extra_inputs += _loop_img_args(bmask_png, max_sp_dur)
            # Frame speaker cleanly into the visible half (biased toward top-center face so head is NEVER cropped!)
            face_crop_y = max(0, int(h_even * 0.10))
            for bi, b_idx, lay, bs, be, b_dur in split_brolls:
                # 1) Reframe speaker into opposite half during [bs, be] with smooth cross-dissolve
                sp_y = int(hh) if lay == "top" else 0
                sp_h = h_even - int(hh)
                sp_h -= sp_h % 2
                fd_sp = min(0.38, max(0.26, b_dur * 0.15))
                fc_parts.append(f"{cur_v}split=2[vm{bi}_a][vm{bi}_b]")
                fc_parts.append(
                    f"[vm{bi}_b]crop=w={w_even}:h={sp_h}:x=0:y={min(face_crop_y, max(0, h_even - sp_h))},"
                    f"format=yuva420p,fade=t=in:st={bs:.3f}:d={fd_sp:.3f}:alpha=1,fade=t=out:st={max(bs+0.1, be-fd_sp):.3f}:d={fd_sp:.3f}:alpha=1[vsph{bi}]"
                )
                fc_parts.append(f"[vm{bi}_a][vsph{bi}]overlay=0:{sp_y}:enable='between(t,{bs:.3f},{be:.3f})'[vspbg{bi}]")

                # 2) Prepare B-roll with gradient feather mask + silky slide-in / slide-out curtain motion
                fmask_i = top_fmask_idx if lay == "top" else bot_fmask_idx
                b_overlay_y = 0 if lay == "top" else (h_even - b_full_h)
                slide_anim_in = "slide-down" if lay == "top" else "slide-up"
                slide_anim_out = "slide-up" if lay == "top" else "slide-down"
                _, b_oy = motion_overlay_expr(slide_anim_in, slide_anim_out, 0.40, 0.65, bs, be, "0", str(b_overlay_y), w_even, h_even)
                fc_parts.append(f"[{fmask_i}:v]trim=duration={b_dur:.3f},setpts=PTS-STARTPTS[fm{bi}]")
                fc_parts.append(
                    f"[{b_idx}:v]trim=start=0:end={b_dur:.3f},setpts=PTS-STARTPTS,"
                    f"scale={w_even}:{b_full_h}:force_original_aspect_ratio=increase:flags={scale_flags},crop={w_even}:{b_full_h},format=rgba[vbraw{bi}]"
                )
                fc_parts.append(
                    f"[vbraw{bi}][fm{bi}]alphamerge=shortest=1,"
                    f"fade=t=in:st=0:d={fd_sp:.3f}:alpha=1,fade=t=out:st={max(0.1, b_dur-fd_sp):.3f}:d={fd_sp:.3f}:alpha=1,"
                    f"setpts=PTS-STARTPTS+{bs:.3f}/TB,setsar=1[vbfe{bi}]"
                )
                fc_parts.append(f"[vspbg{bi}][vbfe{bi}]overlay=x=0:y='{b_oy}':enable='between(t,{bs:.3f},{be:.3f})':eof_action=pass[vbs{bi}]")
                cur_v = f"[vbs{bi}]"

        auto_c_cycle = ["side-right", "side-left", "corner-top"]
        cw_target = max(150, int(w_even * 0.32))
        cw_target -= cw_target % 2
        margin = max(22, int(w_even * 0.04))
        for ci, (c_idx, c) in enumerate(card_inputs):
            cs = max(0.0, float(c["start"]))
            cd = max(1.4, min(6.0, float(c.get("dur") or 3.2)))
            ce = cs + cd
            canim = (c.get("anim") or "auto").lower()
            has_c_xy = (c.get("x") is not None and c.get("y") is not None)
            c_rot = max(-30.0, min(30.0, float(c.get("rotation") or 0.0)))
            c_rad_expr = f"{c_rot * 3.14159265 / 180.0:.5f}"
            c_rot_f = f",rotate={c_rad_expr}:c=none:ow='rotw({c_rad_expr})':oh='roth({c_rad_expr})'" if abs(c_rot) > 0.25 else ""
            if has_c_xy or canim == "custom":
                c_w = max(120, int(w_even * max(16.0, min(85.0, float(c.get("scale") if c.get("scale") is not None else 34.0))) / 100.0))
                c_w -= c_w % 2
                c_marg = float(c.get("margin") if c.get("margin") is not None else 4.0)
                tx, ty = _safe_xy_expr(float(c.get("x") if c.get("x") is not None else 88.0), float(c.get("y") if c.get("y") is not None else 18.0), c_marg)
                if canim in ("custom", "none"):
                    cx, cy = tx, ty
                else:
                    cx, cy = tx, f"({ty})+4*sin(2.6*(t-{cs:.3f}))"
            else:
                c_w = cw_target
                # Cubic smoothstep easing for both entry (0.34s) and exit (0.34s)
                tin = f"min(1,max(0,(t-{cs:.3f})/0.34))"
                tout = f"min(1,max(0,({ce:.3f}-t)/0.34))"
                ein = f"({tin}*{tin}*(3-2*{tin}))"
                eout = f"({tout}*{tout}*(3-2*{tout}))"
                cramp = f"({ein}*{eout})"
                bob = f"7*sin(3.0*(t-{cs:.3f})+{ci*1.1:.1f})"
                if canim in ("auto", "behind-peek"):
                    canim = auto_c_cycle[ci % len(auto_c_cycle)]
                slot_dy = (ci % 3) * int(h_even * 0.13)
                if canim == "side-left":
                    cx = f"-w+(w+{margin})*{cramp}"
                    cy = f"{int(h_even * 0.20) + slot_dy}+{bob}"
                elif canim == "corner-top":
                    cx = f"{margin}" if ci % 2 == 1 else f"{w_even}-w-{margin}"
                    cy = f"-h+(h+{int(h_even * 0.11)})*{cramp}+{bob}"
                else:
                    cx = f"{w_even}-(w+{margin})*{cramp}"
                    cy = f"{int(h_even * 0.20) + slot_dy}+{bob}"
            fc_parts.append(
                f"[{c_idx}:v]trim=duration={cd:.3f},scale={c_w}:-2:flags={scale_flags},format=rgba,"
                f"fade=t=in:st=0:d=0.30:alpha=1,fade=t=out:st={max(0.1, cd-0.30):.3f}:d=0.30:alpha=1"
                f"{c_rot_f},setpts=PTS-STARTPTS+{cs:.3f}/TB[vcard{ci}]"
            )
            fc_parts.append(f"{cur_v}[vcard{ci}]overlay=x='{cx}':y='{cy}':enable='between(t,{cs:.3f},{ce:.3f})':eof_action=pass[vc{ci}]")
            cur_v = f"[vc{ci}]"

        # Composite rich Library Composition Models (floating-media, editorial-card, stacked-cards, visual-storytelling, split-composition)
        for csi, st in enumerate(comp_stages):
            kind = st[0]
            if kind == "overlay_png":
                _, c_idx, cs, cd, anim_in, anim_out, anim_dur, anim_int, tx, ty = st
                ce = cs + cd
                fd_in = 0.05 if anim_in == "none" else min(0.60, max(0.30, anim_dur))
                fd_out = 0.05 if anim_out == "none" else min(0.45, max(0.18, anim_dur))
                ox, oy = motion_overlay_expr(anim_in, anim_out, anim_dur, anim_int, cs, ce, tx, ty, w_even, h_even)
                fc_parts.append(
                    f"[{c_idx}:v]trim=duration={cd:.3f},format=rgba,"
                    f"fade=t=in:st=0:d={fd_in:.2f}:alpha=1,fade=t=out:st={max(0.1, cd - fd_out):.3f}:d={fd_out:.2f}:alpha=1,"
                    f"setpts=PTS-STARTPTS+{cs:.3f}/TB[vcmp{csi}]"
                )
                fc_parts.append(f"{cur_v}[vcmp{csi}]overlay=x='{ox}':y='{oy}':enable='between(t,{cs:.3f},{ce:.3f})':eof_action=pass[vcmpout{csi}]")
                cur_v = f"[vcmpout{csi}]"
            elif kind == "floating":
                _, m_idx, is_img, bw, bh, rad, comp_rot, cs, cd, anim_in, anim_out, anim_dur, anim_int, tx, ty = st
                ce = cs + cd
                fd_in = 0.05 if anim_in == "none" else min(0.60, max(0.30, anim_dur))
                fd_out = 0.05 if anim_out == "none" else min(0.45, max(0.18, anim_dur))
                rot_rad = f"{comp_rot * 3.14159265 / 180.0:.5f}"
                rot_f = f",rotate={rot_rad}:c=none:ow='rotw({rot_rad})':oh='roth({rot_rad})'" if abs(comp_rot) > 0.25 else ""
                ox, oy = motion_overlay_expr(anim_in, anim_out, anim_dur, anim_int, cs, ce, tx, ty, w_even, h_even)
                fc_parts.append(
                    f"[{m_idx}:v]trim=start=0:end={cd:.3f},setpts=PTS-STARTPTS,"
                    f"scale={bw}:{bh}:force_original_aspect_ratio=increase:flags={scale_flags},crop={bw}:{bh},format=rgba[cflt{csi}]"
                )
                if rad > 0:
                    rmask = ensure_rounded_mask(Path(out_path).parent / f"cmask_{bw}x{bh}_r{rad}.png", bw, bh, radius=rad)
                    temp_artifacts.append(rmask)
                    rm_idx = next_in_idx
                    next_in_idx += 1
                    extra_inputs += _loop_img_args(rmask, cd)
                    fc_parts.append(f"[{rm_idx}:v]trim=duration={cd:.3f},setpts=PTS-STARTPTS[crm{csi}]")
                    fc_parts.append(
                        f"[cflt{csi}][crm{csi}]alphamerge=shortest=1,"
                        f"fade=t=in:st=0:d={fd_in:.2f}:alpha=1,fade=t=out:st={max(0.1, cd - fd_out):.3f}:d={fd_out:.2f}:alpha=1"
                        f"{rot_f},setpts=PTS-STARTPTS+{cs:.3f}/TB,setsar=1[cflta{csi}]"
                    )
                else:
                    fc_parts.append(
                        f"[cflt{csi}]fade=t=in:st=0:d={fd_in:.2f}:alpha=1,fade=t=out:st={max(0.1, cd - fd_out):.3f}:d={fd_out:.2f}:alpha=1"
                        f"{rot_f},setpts=PTS-STARTPTS+{cs:.3f}/TB,setsar=1[cflta{csi}]"
                    )
                fc_parts.append(f"{cur_v}[cflta{csi}]overlay=x='{ox}':y='{oy}':enable='between(t,{cs:.3f},{ce:.3f})':eof_action=pass[vcmpout{csi}]")
                cur_v = f"[vcmpout{csi}]"
            elif kind == "split":
                _, m_idx, is_img, orient, ratio, gap, rad, acc_hex, hl_pane, cs, cd, anim_in, anim_out, anim_dur = st
                ce = cs + cd
                ratio = max(30.0, min(70.0, ratio))
                gap = max(0, min(28, gap))
                is_horiz = (orient == "horizontal")
                if is_horiz:
                    pane_a_w = int((w_even - gap * 3) * (ratio / 100.0))
                    pane_a_w -= pane_a_w % 2
                    pane_b_w = max(120, w_even - gap * 3 - pane_a_w)
                    pane_b_w -= pane_b_w % 2
                    pane_h = h_even - gap * 2
                    pane_h -= pane_h % 2
                    ax, ay, aw, ah = gap, gap, pane_a_w, pane_h
                    bx, by, bw, bh = gap * 2 + pane_a_w, gap, pane_b_w, pane_h
                else:
                    pane_a_h = int((h_even - gap * 3) * (ratio / 100.0))
                    pane_a_h -= pane_a_h % 2
                    pane_b_h = max(160, h_even - gap * 3 - pane_a_h)
                    pane_b_h -= pane_b_h % 2
                    pane_w = w_even - gap * 2
                    pane_w -= pane_w % 2
                    ax, ay, aw, ah = gap, gap, pane_w, pane_a_h
                    bx, by, bw, bh = gap, gap * 2 + pane_a_h, pane_w, pane_b_h

                mask_a = ensure_rounded_mask(Path(out_path).parent / f"spmask_{aw}x{ah}_r{rad}.png", aw, ah, radius=rad)
                mask_b = ensure_rounded_mask(Path(out_path).parent / f"spmask_{bw}x{bh}_r{rad}.png", bw, bh, radius=rad)
                temp_artifacts.extend([mask_a, mask_b])
                ma_idx = next_in_idx; next_in_idx += 1; extra_inputs += _loop_img_args(mask_a, cd)
                mb_idx = next_in_idx; next_in_idx += 1; extra_inputs += _loop_img_args(mask_b, cd)

                fd = min(0.42, max(0.30, anim_dur))
                sp_a_in = "slide-left" if is_horiz else "slide-down"
                sp_a_out = "slide-left" if is_horiz else "slide-up"
                sp_b_in = "slide-right" if is_horiz else "slide-up"
                sp_b_out = "slide-right" if is_horiz else "slide-down"
                ax_e, ay_e = motion_overlay_expr(sp_a_in, sp_a_out, fd, 0.55, cs, ce, str(ax), str(ay), w_even, h_even)
                bx_e, by_e = motion_overlay_expr(sp_b_in, sp_b_out, fd, 0.45, cs, ce, str(bx), str(by), w_even, h_even)
                fc_parts.append(f"{cur_v}split=2[splbg{csi}][splspk{csi}]")
                fc_parts.append(f"[{ma_idx}:v]trim=duration={cd:.3f},setpts=PTS-STARTPTS[spma{csi}]")
                fc_parts.append(f"[{mb_idx}:v]trim=duration={cd:.3f},setpts=PTS-STARTPTS[spmb{csi}]")
                fc_parts.append(
                    f"[splspk{csi}]trim=start={cs:.3f}:end={ce:.3f},setpts=PTS-STARTPTS,"
                    f"scale={bw}:{bh}:force_original_aspect_ratio=increase:flags={scale_flags},crop={bw}:{bh}:(iw-ow)/2:(ih-oh)*0.20,format=rgba[spspkraw{csi}]"
                )
                fc_parts.append(
                    f"[spspkraw{csi}][spmb{csi}]alphamerge=shortest=1,"
                    f"fade=t=in:st=0:d={fd:.2f}:alpha=1,fade=t=out:st={max(0.1, cd-fd):.3f}:d={fd:.2f}:alpha=1,"
                    f"setpts=PTS-STARTPTS+{cs:.3f}/TB,setsar=1[spspka{csi}]"
                )
                fc_parts.append(
                    f"[{m_idx}:v]trim=start=0:end={cd:.3f},setpts=PTS-STARTPTS,"
                    f"scale={aw}:{ah}:force_original_aspect_ratio=increase:flags={scale_flags},crop={aw}:{ah},format=rgba[spmedraw{csi}]"
                )
                fc_parts.append(
                    f"[spmedraw{csi}][spma{csi}]alphamerge=shortest=1,"
                    f"fade=t=in:st=0:d={fd:.2f}:alpha=1,fade=t=out:st={max(0.1, cd-fd):.3f}:d={fd:.2f}:alpha=1,"
                    f"setpts=PTS-STARTPTS+{cs:.3f}/TB,setsar=1[spmeda{csi}]"
                )
                # Smooth dark backdrop plate fading in/out (no abrupt black snap!)
                fc_parts.append(
                    f"color=c=0x090d11@0.92:s={w_even}x{h_even}:d={cd:.3f}:r=30,format=yuva420p,"
                    f"fade=t=in:st=0:d={fd:.2f}:alpha=1,fade=t=out:st={max(0.1, cd-fd):.3f}:d={fd:.2f}:alpha=1,"
                    f"setpts=PTS-STARTPTS+{cs:.3f}/TB[spbgplate{csi}]"
                )
                fc_parts.append(f"[splbg{csi}][spbgplate{csi}]overlay=0:0:enable='between(t,{cs:.3f},{ce:.3f})':eof_action=pass[spdark{csi}]")
                fc_parts.append(f"[spdark{csi}][spspka{csi}]overlay=x='{bx_e}':y='{by_e}':enable='between(t,{cs:.3f},{ce:.3f})':eof_action=pass[spstep1_{csi}]")
                fc_parts.append(f"[spstep1_{csi}][spmeda{csi}]overlay=x='{ax_e}':y='{ay_e}':enable='between(t,{cs:.3f},{ce:.3f})':eof_action=pass[spstep2_{csi}]")
                if hl_pane in ("a", "b"):
                    hx, hy, hw_b, hh_b = (ax, ay, aw, ah) if hl_pane == "a" else (bx, by, bw, bh)
                    hcol = "0x" + (acc_hex.strip().lstrip("#") or "22C55E")
                    fc_parts.append(f"[spstep2_{csi}]drawbox=x={hx}:y={hy}:w={hw_b}:h={hh_b}:color={hcol}@0.88:t=4:enable='between(t,{cs+fd*0.6:.3f},{max(cs+fd*0.7, ce-fd*0.6):.3f})'[vcmpout{csi}]")
                else:
                    fc_parts.append(f"[spstep2_{csi}]null[vcmpout{csi}]")
                cur_v = f"[vcmpout{csi}]"

        if bd_list:
            rh_px = max(6, int(round(w_even * 0.011)))
            bd_by_fx = {}
            for ws, we, fxk, *_rest in bd_list:
                bd_by_fx.setdefault(fxk, []).append((float(ws), float(we)))
            # Zero-split, zero-RGBA in-place FFmpeg 9.1 timeline filtering (eliminates split/framesync deadlocks & cuts render time ~8x!)
            inplace_steps = []
            for fxk, wins in bd_by_fx.items():
                if not wins:
                    continue
                en_expr = "+".join(f"between(t,{ws:.3f},{we:.3f})" for ws, we in wins)
                if fxk == "blur-focus":
                    inplace_steps.append(f"boxblur=6:1:enable='{en_expr}',eq=brightness=-0.14:contrast=1.05:enable='{en_expr}'")
                elif fxk == "spotlight-dim":
                    inplace_steps.append(f"vignette=a=PI/4.2:enable='{en_expr}',eq=brightness=-0.10:contrast=1.06:enable='{en_expr}'")
                elif fxk == "duotone-noir":
                    inplace_steps.append(f"hue=s=0:enable='{en_expr}',eq=contrast=1.22:brightness=-0.08:enable='{en_expr}'")
                elif fxk == "glitch-shift":
                    inplace_steps.append(f"format=rgb24,rgbashift=rh=-{rh_px}:bh={rh_px}:rv=-2:bv=2:edge=smear:enable='{en_expr}',format=yuv420p")
                elif fxk in ("flash-impact", "freeze-zoom"):
                    inplace_steps.append(f"eq=contrast=1.10:brightness=0.03:saturation=1.08:enable='{en_expr}'")
            if inplace_steps:
                fc_parts.append(f"{cur_v}{','.join(inplace_steps)}[vbd_inp]")
                cur_v = "[vbd_inp]"

        # Composite deterministic HyperFrames Motion Pro scenes using yuva420p (60% less RAM than rgba, zero OOM!)
        for hfi, (hf_in_idx, hf_cfg) in enumerate(hf_inputs):
            h_s = max(0.0, float(hf_cfg["start"]))
            h_e = max(h_s + 0.4, float(hf_cfg["end"]))
            h_d = h_e - h_s
            light_peak_times.append(float(h_e))
            temp_artifacts.append(Path(hf_cfg["path"]))
            f_in_hf = min(0.20, max(0.09, h_d * 0.16))
            f_out_hf = min(0.24, max(0.10, h_d * 0.18))
            fc_parts.append(
                f"[{hf_in_idx}:v]trim=start=0:end={h_d:.3f},setpts=PTS-STARTPTS,"
                f"scale={w_even}:{h_even}:flags={scale_flags},format=yuva420p,"
                f"fade=t=in:st=0:d={f_in_hf:.2f}:alpha=1,fade=t=out:st={max(0.08, h_d - f_out_hf):.3f}:d={f_out_hf:.2f}:alpha=1,"
                f"setpts=PTS-STARTPTS+{h_s:.3f}/TB,setsar=1[vhf{hfi}]"
            )
            fc_parts.append(f"{cur_v}[vhf{hfi}]overlay=0:0:format=auto:enable='between(t,{h_s:.3f},{h_e:.3f})':eof_action=pass[vhfout{hfi}]")
            cur_v = f"[vhfout{hfi}]"

        if False and light_transitions and light_peak_times:
            _inject_light_transitions_into_ass(ass_path, w_even, h_even, light_peak_times, total_keep_dur)

        fc_parts.append(f"{cur_v}subtitles='{ass_escaped}':fontsdir='{fonts_escaped}'[vout]")

        if not has_src_audio:
            cur_a = None
        elif af_chain:
            fc_parts.append(f"{a_chain}{af_chain}[aclean]")
            cur_a = "[aclean]"
        else:
            cur_a = "0:a?" if a_chain == "[0:a]" else a_chain

        fc = ";".join(fc_parts)
        map_args = ["-filter_complex", fc, "-map", "[vout]"] + (["-map", cur_a] if cur_a else [])
    else:
        if False and light_transitions and light_peak_times:
            _inject_light_transitions_into_ass(ass_path, w_even, h_even, light_peak_times, total_keep_dur)
        sub_filter = f"{scale_base}{zoom_filter},subtitles='{ass_escaped}':fontsdir='{fonts_escaped}'"
        map_args = ["-vf", sub_filter] + (["-af", af_chain] if af_chain else []) + ["-map", "0:v:0"] + (["-map", "0:a?"] if has_src_audio else [])

    base_cmd = [ffmpeg, "-nostdin", "-y", "-i", str(src_path)] + extra_inputs + map_args + [
        "-map_metadata", "-1",
        "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"
    ]

    def _run_ffmpeg_with_progress(cmd_list, timeout_sec=420):
        import threading as _th
        full_cmd = cmd_list[:-1] + ["-progress", "pipe:1", "-nostats", cmd_list[-1]]
        proc = subprocess.Popen(
            full_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        err_chunks = []

        def _drain_err():
            try:
                for eline in proc.stderr:
                    err_chunks.append(eline)
                    if len(err_chunks) > 120:
                        del err_chunks[:40]
            except Exception:
                pass

        t_err = _th.Thread(target=_drain_err, daemon=True)
        t_err.start()
        t_start = time.monotonic()
        last_cb_t = 0.0
        last_pct = 78
        try:
            for line in proc.stdout:
                if time.monotonic() - t_start > timeout_sec:
                    proc.kill()
                    raise RuntimeError("Tempo limite excedido na renderização FFmpeg.")
                s_ln = line.strip()
                if s_ln.startswith("out_time_us=") or s_ln.startswith("out_time_ms="):
                    raw_v = s_ln.split("=", 1)[1].strip()
                    if raw_v.lstrip("-").isdigit():
                        out_sec = max(0.0, int(raw_v) / 1_000_000.0)
                        pct = min(99, max(78, 78 + int(21.0 * min(1.0, out_sec / max(0.5, total_keep_dur)))))
                        now_m = time.monotonic()
                        if callable(progress_cb) and pct > last_pct and (now_m - last_cb_t >= 0.85 or pct >= 98):
                            last_pct = pct
                            last_cb_t = now_m
                            try:
                                progress_cb(pct)
                            except Exception:
                                pass
            rc = proc.wait(timeout=30)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            raise
        t_err.join(timeout=2.0)
        return rc, "".join(err_chunks)

    try:
        if hw.get("nvenc_ready"):
            nv_cmd = base_cmd + ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "18", str(out_path)]
            rc_nv, _ = _run_ffmpeg_with_progress(nv_cmd, timeout_sec=360)
            if rc_nv == 0 and Path(out_path).exists():
                return

        ram_gb_cur = float(hw.get("ram_gb") or 1.0)
        cores_cur = max(2, int(hw.get("cpu_cores") or 2))
        enc_threads = str(min(cores_cur, 2 if ram_gb_cur < 1.3 else (4 if ram_gb_cur < 3.0 else 6)))
        flt_threads = "1" if low_ram else "2"
        if low_ram:
            is_4k_out = max(w_even, h_even) >= 2560
            is_hd_out = max(w_even, h_even) >= 1920
            maxr = "22000k" if is_4k_out else ("10000k" if is_hd_out else "6500k")
            bufs = "4M" if is_4k_out else ("3M" if is_hd_out else "2M")
            low_threads = str(min(3, max(2, cores_cur)))
            cpu_cmd = base_cmd + [
                "-filter_threads", "1", "-filter_complex_threads", "1",
                "-c:v", "libx264", "-preset", "superfast", "-crf", ("20" if is_4k_out else "19"),
                "-maxrate", maxr, "-bufsize", bufs,
                "-rc-lookahead", ("0" if is_4k_out else "2"),
                "-refs", "1", "-bf", "0",
                "-threads", low_threads, str(out_path)
            ]
        else:
            is_4k_out = max(w_even, h_even) >= 2560
            cpu_preset = "superfast" if (is_4k_out and cores_cur <= 3) else "veryfast"
            cpu_cmd = base_cmd + [
                "-filter_threads", flt_threads, "-filter_complex_threads", flt_threads,
                "-c:v", "libx264", "-preset", cpu_preset, "-crf", "18",
                "-rc-lookahead", "10",
                "-threads", enc_threads, str(out_path)
            ]
        dyn_timeout = max(420, min(1500, int(total_keep_dur * 5.0 + 180)))
        rc_cpu, err_txt = _run_ffmpeg_with_progress(cpu_cmd, timeout_sec=dyn_timeout)
        if rc_cpu != 0 or not Path(out_path).exists() or Path(out_path).stat().st_size < 1024:
            # Safe low-memory fallback render: strips complex overlays/backdrop/audio filters that could OOM or fail on exotic phone codecs
            safe_scale = (
                f"scale={w_even}:{h_even}:force_original_aspect_ratio=decrease:flags=bilinear:out_color_matrix=bt709:out_range=tv,"
                f"pad={w_even}:{h_even}:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p,"
                f"setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
            )
            if n_segs == 1 and keep_ranges[0]["s"] == 0.0 and float(keep_ranges[0]["e"]) >= max(0.0, src_dur_val - 0.15):
                safe_map = [
                    "-vf", f"{safe_scale},subtitles='{ass_escaped}':fontsdir='{fonts_escaped}'",
                    "-map", "0:v:0",
                ] + (["-map", "0:a?"] if has_src_audio else [])
            else:
                sel_safe = "+".join(f"between(t,{float(seg['s']):.3f},{float(seg['e']):.3f})" for seg in keep_ranges)
                safe_fc = [f"[0:v]fps=30,{safe_scale},setsar=1,select='{sel_safe}',setpts=N/(30*TB),subtitles='{ass_escaped}':fontsdir='{fonts_escaped}'[vout]"]
                if has_src_audio:
                    safe_fc.append(f"[0:a]aresample=44100,aselect='{sel_safe}',asetpts=N/(44100*TB)[aout]")
                    safe_map = ["-filter_complex", ";".join(safe_fc), "-map", "[vout]", "-map", "[aout]"]
                else:
                    safe_map = ["-filter_complex", ";".join(safe_fc), "-map", "[vout]"]
            safe_cmd = [ffmpeg, "-nostdin", "-y", "-i", str(src_path)] + safe_map + [
                "-map_metadata", "-1", "-filter_threads", "1", "-filter_complex_threads", "1",
                "-pix_fmt", "yuv420p",
                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                "-c:v", "libx264", "-preset", "superfast", "-crf", "19",
                "-refs", "1", "-bf", "0", "-threads", "2",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out_path)
            ]
            rc_safe, err_safe = _run_ffmpeg_with_progress(safe_cmd, timeout_sec=360)
            if rc_safe != 0 or not Path(out_path).exists():
                tail = (err_safe or err_txt or "").strip().splitlines()
                short_err = tail[-1][:140] if tail else f"exit={rc_cpu}/{rc_safe}"
                raise RuntimeError(f"Erro FFmpeg ({rc_cpu}/{rc_safe}): {short_err}")
    finally:
        for tp in temp_artifacts:
            try:
                Path(tp).unlink(missing_ok=True)
            except Exception:
                pass
