"""
Studio Audio Engine (v40) for EU EDITO:
- 16 curated CC0 SFX (wyzowl/sfx-kit + devhims/better-sfx)
- 8 curated CC0 background music beds (btahir/open-lofi)
- Automatic SFX cue placement synced to backdrop scene plates & graphic word FX
- Broadcast-grade FFmpeg sidechain auto-ducking + peak-safe mixing
"""
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SFX_DIR = ROOT_DIR / "assets" / "sfx"
MUSIC_DIR = ROOT_DIR / "assets" / "music"

MUSIC_TRACKS = [
    {"id": "none", "name": "Sem música de fundo", "mood": "Silencioso", "file": ""},
    {"id": "lofi-clean", "name": "Lo-Fi Clean", "mood": "Criador · Moderno", "file": "lofi-clean.mp3"},
    {"id": "ambient-focus", "name": "Foco Editorial", "mood": "Autoridade · Calmo", "file": "ambient-focus.mp3"},
    {"id": "warm-studio", "name": "Estúdio Quente", "mood": "Conversa · Natural", "file": "warm-studio.mp3"},
    {"id": "night-drive", "name": "Noturno Cinema", "mood": "Storytelling · Grave", "file": "night-drive.mp3"},
    {"id": "calm-creator", "name": "Manhã Leve", "mood": "Educativo · Limpo", "file": "calm-creator.mp3"},
    {"id": "modern-minimal", "name": "Minimal Tech", "mood": "Negócios · Direto", "file": "modern-minimal.mp3"},
    {"id": "cinematic-drift", "name": "Clímax Profundo", "mood": "Épico · Reflexivo", "file": "cinematic-drift.mp3"},
    {"id": "soft-motivation", "name": "Ritmo Criativo", "mood": "Dinâmico · Leve", "file": "soft-motivation.mp3"},
]

SFX_CATALOG = [
    {"id": "whoosh_fast", "name": "Whoosh Rápido", "file": "whoosh_fast.mp3", "gain": 0.48},
    {"id": "whoosh_soft", "name": "Whoosh Suave", "file": "whoosh_soft.mp3", "gain": 0.42},
    {"id": "reverse_whoosh", "name": "Reverse Whoosh", "file": "reverse_whoosh.mp3", "gain": 0.46},
    {"id": "riser_soft", "name": "Riser Suave", "file": "riser_soft.mp3", "gain": 0.42},
    {"id": "riser_strong", "name": "Riser Clímax", "file": "riser_strong.mp3", "gain": 0.46},
    {"id": "impact_deep", "name": "Impacto Grave", "file": "impact_deep.mp3", "gain": 0.56},
    {"id": "cinematic_slam", "name": "Golpe Cinema", "file": "cinematic_slam.mp3", "gain": 0.54},
    {"id": "bass_drop", "name": "Sub Bass", "file": "bass_drop.mp3", "gain": 0.48},
    {"id": "pop_clean", "name": "Pop Limpo", "file": "pop_clean.mp3", "gain": 0.36},
    {"id": "pop_subtle", "name": "Pop Sutil", "file": "pop_subtle.mp3", "gain": 0.30},
    {"id": "marker_draw", "name": "Caneta Traço", "file": "marker_draw.mp3", "gain": 0.34},
    {"id": "highlighter", "name": "Marca-Texto", "file": "highlighter.mp3", "gain": 0.32},
    {"id": "paper_slide", "name": "Papel Editorial", "file": "paper_slide.mp3", "gain": 0.44},
    {"id": "shimmer_gold", "name": "Brilho Dourado", "file": "shimmer_gold.mp3", "gain": 0.46},
    {"id": "shutter_flip", "name": "Corte P&B", "file": "shutter_flip.mp3", "gain": 0.44},
    {"id": "success_chime", "name": "Conquista", "file": "success_chime.mp3", "gain": 0.44},
]

_SFX_BY_ID = {s["id"]: s for s in SFX_CATALOG}
_MUSIC_BY_ID = {m["id"]: m for m in MUSIC_TRACKS}

# Tailor-made SFX triggers for each scene backdrop plate & word graphic FX
_SCENE_SFX_MAP = {
    "contrast-flash": ("impact_deep", 0.55),
    "obsidian-gold": ("shimmer_gold", 0.48),
    "crimson-alert": ("cinematic_slam", 0.52),
    "emerald-win": ("success_chime", 0.46),
    "sapphire-tech": ("whoosh_fast", 0.46),
    "violet-dream": ("reverse_whoosh", 0.46),
    "editorial-paper": ("paper_slide", 0.45),
}

_WORD_FX_SFX_MAP = {
    "underline": ("marker_draw", 0.30),
    "underline-double": ("marker_draw", 0.30),
    "underline-wave": ("marker_draw", 0.28),
    "underline-glow": ("whoosh_soft", 0.32),
    "top-bar-line": ("whoosh_soft", 0.30),
    "hand-underline": ("marker_draw", 0.30),
    "hand-mark": ("highlighter", 0.30),
    "strike-diag": ("marker_draw", 0.30),
    "circle": ("marker_draw", 0.30),
    "circle-open": ("marker_draw", 0.30),
    "circle-ring": ("pop_clean", 0.32),
    "hand-circle": ("marker_draw", 0.30),
    "box-draw": ("marker_draw", 0.30),
    "brackets": ("pop_subtle", 0.30),
    "cam-frame": ("shutter_flip", 0.36),
    "pill": ("pop_clean", 0.30),
    "glow-neon": ("shimmer_gold", 0.32),
    "arrow-curved": ("whoosh_soft", 0.32),
    "arrow-straight": ("whoosh_soft", 0.32),
    "arrow-angled": ("whoosh_soft", 0.32),
    "arrow": ("whoosh_soft", 0.32),
}


def resolve_music_path(music_id: str):
    spec = _MUSIC_BY_ID.get((music_id or "").strip().lower())
    if not spec or not spec.get("file"):
        return None
    p = MUSIC_DIR / spec["file"]
    return p if p.exists() and p.stat().st_size > 1000 else None


def resolve_sfx_path(sfx_id: str):
    spec = _SFX_BY_ID.get((sfx_id or "").strip().lower())
    if not spec or not spec.get("file"):
        return None
    p = SFX_DIR / spec["file"]
    return p if p.exists() and p.stat().st_size > 500 else None


def get_audio_catalog():
    """Return UI-ready catalog of available curated CC0 tracks & SFX."""
    tracks = []
    for m in MUSIC_TRACKS:
        if m["id"] == "none" or resolve_music_path(m["id"]):
            tracks.append({
                "id": m["id"],
                "name": m["name"],
                "mood": m["mood"],
                "preview_url": f"/assets/music/{m['file']}" if m["file"] else "",
            })
    sfx = []
    for s in SFX_CATALOG:
        if resolve_sfx_path(s["id"]):
            sfx.append({
                "id": s["id"],
                "name": s["name"],
                "preview_url": f"/assets/sfx/{s['file']}",
            })
    return {"music": tracks, "sfx": sfx}


def collect_sfx_events(captions, out_duration: float, sfx_enabled: bool = True, max_cues: int = 20, motion_cards=None, auto_brolls=None):
    """
    Build time-ordered list of studio SFX cues synced to scene backdrop entries,
    contrast-flash flips, graphic word FX, 3D motion cards, CTA cards, and auto B-rolls.
    Returns list of dicts: {"t": float, "sfx_id": str, "path": Path, "gain": float}.
    """
    if not sfx_enabled:
        return []

    raw_cues = []
    active_scene_until_idx = -1

    for mc in (motion_cards or []):
        t_mc = max(0.0, float(mc.get("start") or 0.0))
        if t_mc < max(0.2, out_duration - 0.15):
            k_mc = str(mc.get("kind") or "callout").lower()
            if k_mc in ("cta", "checklist"):
                raw_cues.append({"t": t_mc, "sfx_id": "success_chime", "gain": 0.42, "priority": 2})
            elif k_mc == "alert":
                raw_cues.append({"t": t_mc, "sfx_id": "impact_sub", "gain": 0.44, "priority": 2})
            elif k_mc == "notif":
                raw_cues.append({"t": t_mc, "sfx_id": "sparkle_ping", "gain": 0.42, "priority": 2})
            elif k_mc in ("stat", "step"):
                raw_cues.append({"t": t_mc, "sfx_id": "pop_clean", "gain": 0.40, "priority": 2})
            else:
                raw_cues.append({"t": t_mc, "sfx_id": "whoosh_soft", "gain": 0.36, "priority": 2})

    for ab in (auto_brolls or []):
        t_ab = max(0.0, float(ab.get("start") or 0.0))
        if t_ab < max(0.2, out_duration - 0.15):
            raw_cues.append({"t": t_ab, "sfx_id": "whoosh_fast", "gain": 0.44, "priority": 2})

    for idx, cap in enumerate(captions or []):
        if cap.get("cut"):
            continue
        cap_s = max(0.0, float(cap.get("s", 0.0)))
        cap_e = max(cap_s + 0.1, float(cap.get("e", cap_s + 1.0)))
        if cap_s >= max(0.2, out_duration - 0.15):
            continue

        effects = list(cap.get("effects") or [])
        if not effects and cap.get("graphic_fx") and cap.get("graphic_fx") != "none":
            effects = [{"fx": cap.get("graphic_fx"), "fx_indices": cap.get("fx_indices") or [], "scope": "word"}]

        # Check explicit backdrop scene effects first
        fired_scene = False
        for ef in effects:
            fx_id = str(ef.get("fx") or "").strip().lower()
            if fx_id in _SCENE_SFX_MAP:
                fired_scene = True
                # Avoid re-firing on inner phrases of a multi-phrase scene
                if idx <= active_scene_until_idx:
                    continue
                span = int(ef.get("span") or 1) if ef.get("scope") == "scene" else 1
                if span > 1:
                    active_scene_until_idx = max(active_scene_until_idx, idx + span - 1)
                sfx_id, gain = _SCENE_SFX_MAP[fx_id]
                raw_cues.append({"t": cap_s, "sfx_id": sfx_id, "gain": gain, "priority": 3})

                # Contrast-flash gets a crisp secondary shutter cue right at the Black->White flip
                if fx_id == "contrast-flash":
                    words = cap.get("words") or []
                    n_w = len(words)
                    if n_w >= 2:
                        m_idxs = sorted(i for i in (cap.get("main_indices") or []) if 0 <= i < n_w)
                        if m_idxs and 0 < m_idxs[0] < n_w:
                            flip_i = m_idxs[0]
                        elif m_idxs and m_idxs[-1] + 1 < n_w:
                            flip_i = m_idxs[-1] + 1
                        else:
                            flip_i = max(1, (n_w + 1) // 2)
                        t_flip_raw = float(words[flip_i].get("s", cap_s + (cap_e - cap_s) * 0.5))
                        t_flip = max(cap_s + 0.28, min(cap_e - 0.34, t_flip_raw))
                        raw_cues.append({"t": t_flip, "sfx_id": "shutter_flip", "gain": 0.42, "priority": 2})

        # Graphic word FX cues (subtle tactile sound when a highlight drawing enters)
        if not fired_scene:
            for ef in effects:
                fx_id = str(ef.get("fx") or "").strip().lower()
                if fx_id in _WORD_FX_SFX_MAP:
                    sfx_id, gain = _WORD_FX_SFX_MAP[fx_id]
                    words = cap.get("words") or []
                    w_idxs = [int(i) for i in (ef.get("fx_indices") or []) if 0 <= int(i) < len(words)]
                    t_cue = float(words[w_idxs[0]].get("s", cap_s)) if w_idxs else cap_s
                    raw_cues.append({"t": max(0.0, t_cue), "sfx_id": sfx_id, "gain": gain, "priority": 1})
                    break  # max 1 word-FX SFX per caption to keep mix clean

    # Sort by timestamp, deduplicate close triggers (<0.42s apart, keeping higher priority)
    raw_cues.sort(key=lambda c: (c["t"], -c["priority"]))
    final_cues = []
    for cue in raw_cues:
        p = resolve_sfx_path(cue["sfx_id"])
        if not p:
            continue
        if final_cues and abs(cue["t"] - final_cues[-1]["t"]) < 0.42:
            if cue["priority"] > final_cues[-1]["priority"]:
                final_cues[-1] = {**cue, "path": p}
            continue
        final_cues.append({**cue, "path": p})
        if len(final_cues) >= max_cues:
            break

    return final_cues


def append_studio_audio_mix(
    fc_parts: list,
    extra_inputs: list,
    next_in_idx: int,
    voice_label: str,
    has_src_audio: bool,
    out_duration: float,
    music_id: str = "none",
    music_volume: float = 0.16,
    auto_duck: bool = True,
    sfx_enabled: bool = False,
    sfx_volume: float = 0.55,
    captions=None,
    motion_cards=None,
    auto_brolls=None,
):
    """
    Append background music (with voice-driven sidechain auto-ducking) and
    synchronized SFX cues onto an existing FFmpeg filter_complex graph.

    Returns (new_audio_label_or_None, updated_next_in_idx, added_anything_bool).
    """
    music_path = resolve_music_path(music_id)
    sfx_cues = collect_sfx_events(
        captions or [], out_duration, sfx_enabled=bool(sfx_enabled),
        motion_cards=motion_cards, auto_brolls=auto_brolls,
    )
    if not music_path and not sfx_cues:
        return voice_label, next_in_idx, False

    dur_safe = max(0.5, float(out_duration or 1.0))
    mus_vol = max(0.04, min(0.42, float(music_volume or 0.16)))
    sfx_vol_mult = max(0.15, min(1.0, float(sfx_volume or 0.55)))

    mix_labels = []
    voice_sc_label = None

    if has_src_audio and voice_label:
        # Normalize voice to clean 48kHz stereo before sidechaining/mixing
        fc_parts.append(f"{voice_label}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[avox_norm]")
        if music_path and auto_duck:
            fc_parts.append("[avox_norm]asplit=2[avox_mix][avox_sc]")
            mix_labels.append("[avox_mix]")
            voice_sc_label = "[avox_sc]"
        else:
            mix_labels.append("[avox_norm]")

    # 1. Background music with smooth fade-in/out + voice-driven sidechain ducking
    if music_path:
        m_idx = next_in_idx
        extra_inputs.extend(["-stream_loop", "-1", "-i", str(music_path)])
        next_in_idx += 1
        fade_out_st = max(0.0, dur_safe - 1.8)
        fc_parts.append(
            f"[{m_idx}:a]atrim=0:{dur_safe:.3f},asetpts=PTS-STARTPTS,"
            f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"afade=t=in:st=0:d=0.75,afade=t=out:st={fade_out_st:.3f}:d=1.80,"
            f"volume={mus_vol:.3f}[amus_bed]"
        )
        if voice_sc_label:
            # Smooth radio/studio ducking: lowers music ~6-8 dB while speaking, lifts gently on pauses
            fc_parts.append(
                f"[amus_bed]{voice_sc_label}sidechaincompress="
                f"threshold=0.025:ratio=5.5:attack=45:release=360:knee=4:makeup=1[amus_duck]"
            )
            mix_labels.append("[amus_duck]")
        else:
            mix_labels.append("[amus_bed]")

    # 2. Synchronized SFX cues delayed to exact milliseconds
    if sfx_cues:
        sfx_labels = []
        for ci, cue in enumerate(sfx_cues):
            s_idx = next_in_idx
            extra_inputs.extend(["-i", str(cue["path"])])
            next_in_idx += 1
            delay_ms = max(0, int(round(cue["t"] * 1000)))
            g = round(cue["gain"] * sfx_vol_mult, 3)
            lbl = f"[asfx_{ci}]"
            fc_parts.append(
                f"[{s_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={g},adelay={delay_ms}|{delay_ms},apad=whole_dur={dur_safe:.3f},atrim=0:{dur_safe:.3f}[asfx_{ci}]"
            )
            sfx_labels.append(lbl)
        if len(sfx_labels) == 1:
            mix_labels.append(sfx_labels[0])
        else:
            fc_parts.append(
                f"{''.join(sfx_labels)}amix=inputs={len(sfx_labels)}:duration=first:dropout_transition=0:normalize=0[asfx_bus]"
            )
            mix_labels.append("[asfx_bus]")

    # 3. Final studio bus merge (normalize=0 preserves full voice punch, alimiter prevents clipping)
    if len(mix_labels) == 1:
        fc_parts.append(f"{mix_labels[0]}alimiter=limit=0.95:attack=4:release=40[astudio_out]")
    else:
        fc_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95:attack=4:release=40[astudio_out]"
        )

    return "[astudio_out]", next_in_idx, True
