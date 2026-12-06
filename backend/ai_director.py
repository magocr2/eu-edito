"""
AI Creative Director Engine v2 (v42) for EU EDITO:
- 3 Direction Profiles: 'viral' (Retenção Máxima), 'editorial' (Autoridade), 'storytelling' (Conversa)
- Orchestrates FULL dynamic edit:
  * Scene backdrop plates (Clímax P&B, Impacto Dourado, etc.)
  * Auto Punch-In camera motion + Focus Vignette + recommended Camera Filter (analyzed from actual video frames!)
  * 3D Glassmorphism Motion Cards (stat numbers, callouts, closing CTA — NO 3s opening hook banner!)
  * Contextual Pexels B-Roll queries (active whenever PEXELS_API_KEY is configured)
  * Music mood + Auto-SFX + 3 Cover Pro ideas
- Providers: Groq (Llama 3.3 70B) -> Gemini 2.5 Flash (Multimodal Vision + Text!) -> 100% Free Local Semantic+Visual Engine
"""
import json
import os
import re
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np
from pydantic import BaseModel, Field

VALID_SCENE_FX = {
    "contrast-flash",
    "obsidian-gold",
    "crimson-alert",
    "emerald-win",
    "sapphire-tech",
    "violet-dream",
    "editorial-paper",
}

VALID_MUSIC_IDS = {
    "lofi-clean",
    "ambient-focus",
    "warm-studio",
    "night-drive",
    "calm-creator",
    "modern-minimal",
    "cinematic-drift",
    "soft-motivation",
}

VALID_ICONS = {
    "fire", "rocket", "money_wings", "coin", "chart_up", "chart_down",
    "brain", "bulb", "warning", "check", "cross", "clock", "stopwatch", "hourglass",
    "trophy", "medal", "crown", "gem", "sparkles", "zap", "star", "party",
    "camera", "clapper", "phone", "laptop", "mic", "megaphone", "bookmark",
    "bell", "speech", "heart", "thumbs_up", "muscle", "handshake",
    "lock", "shield", "key", "magnet", "pin", "gift", "books", "globe",
    "calendar", "eyes", "hundred", "exploding_head",
}

VALID_CARD_KINDS = {"stat", "callout", "cta", "step", "alert", "checklist", "quote", "notif"}

VALID_WORD_FX = {
    "underline", "underline-glow", "underline-wave", "hand-underline",
    "hand-mark", "hand-circle", "circle", "box-draw", "pill", "glow-neon",
}

VALID_FILTERS = {"none", "clean", "cinema", "warm"}


class ScenePick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card")
    fx: str = Field(description="One of the 7 backdrop scene plates")
    scope: str = Field(default="phrase", description="phrase or scene")
    span: int = Field(default=1, description="Number of captions (1 for phrase, 2 for scene)")
    reason: str = Field(default="", description="Short PT-BR reason")


class WordFxPick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card (not a scene_pick)")
    fx: str = Field(default="underline-glow", description="Vector word effect id")
    word_indices: List[int] = Field(default_factory=list, description="1-2 word indices in that caption")
    reason: str = Field(default="", description="Short PT-BR reason")


class MotionCardPick(BaseModel):
    cap_idx: int = Field(description="0-based index of caption where card enters (never index 0 / first 3s)")
    kind: str = Field(default="callout", description="stat, callout, step, alert, checklist, quote, notif, or cta")
    title: str = Field(description="Short punchy title (2-4 words, e.g. 'R$ 10 MIL' or 'SALVE ESSE VÍDEO')")
    subtitle: str = Field(default="", description="Optional short subtitle (2-4 words)")
    icon: str = Field(default="sparkles", description="3D Fluent icon slug")
    accent: str = Field(default="#FACC15")
    start: float = 0.0
    end: float = 0.0


class AutoBrollPick(BaseModel):
    cap_idx: int = Field(description="0-based index of explanatory caption for B-roll")
    query: str = Field(description="2-4 English keywords for Pexels vertical video search")
    start: float = 0.0
    end: float = 0.0
    reason: str = ""


class HighlightRefinement(BaseModel):
    cap_idx: int
    main_indices: List[int] = Field(default_factory=list)
    corrected_text: Optional[str] = None


class CoverConcept(BaseModel):
    template_id: str = Field(description="model-1, model-2, or model-3")
    line1: str = Field(description="Short top line (2-4 words)")
    line2: str = Field(description="Main punchy headline (2-4 words)")
    line3: str = Field(default="", description="Hero word or closing badge (1-4 words)")
    accent: str = Field(default="#FACC15")


class DirectorResult(BaseModel):
    provider: str = "local"
    direction_profile: str = "viral"
    summary: str = ""
    music_id: str = "lofi-clean"
    sfx_enabled: bool = True
    punch_in_mode: str = "subtle"
    focus_vignette: bool = True
    recommended_filter: str = "none"
    recommended_anim_in: str = "pop"
    recommended_lines: int = 2
    scene_picks: List[ScenePick] = Field(default_factory=list)
    word_fx_picks: List[WordFxPick] = Field(default_factory=list)
    motion_cards: List[MotionCardPick] = Field(default_factory=list)
    auto_brolls: List[AutoBrollPick] = Field(default_factory=list)
    highlight_fixes: List[HighlightRefinement] = Field(default_factory=list)
    cover_ideas: List[CoverConcept] = Field(default_factory=list)


def _analyze_video_lighting(video_path: str | None) -> tuple[str, list[bytes]]:
    """
    100% free local visual analysis of 3 sampled frames using OpenCV:
    measures brightness/contrast/warmth to suggest the ideal studio camera filter
    AND extracts 3 lightweight JPEG frames for Gemini 2.5 Flash multimodal vision.
    """
    if not video_path or not Path(video_path).exists():
        return "none", []
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return "none", []
    frames_jpg = []
    lums = []
    warms = []
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        tot = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        dur = tot / max(fps, 1.0)
        ts_list = [dur * 0.22, dur * 0.52, dur * 0.80] if dur > 1.0 else [0.2]
        for ts in ts_list:
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000.0)
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            small = cv2.resize(fr, (240, 426), interpolation=cv2.INTER_AREA)
            lums.append(float(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).mean()))
            b_m, g_m, r_m = small[:, :, 0].mean(), small[:, :, 1].mean(), small[:, :, 2].mean()
            warms.append(float(r_m - b_m))
            ok_e, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            if ok_e:
                frames_jpg.append(buf.tobytes())
    finally:
        cap.release()

    if not lums:
        return "none", frames_jpg
    avg_lum = sum(lums) / len(lums)
    avg_warm = sum(warms) / len(warms)
    if avg_lum < 78:
        rec_filter = "clean"      # Dim video -> lift clarity cleanly
    elif avg_warm < -6:
        rec_filter = "warm"       # Cool blue light -> warm studio skin tone
    elif avg_lum > 105:
        rec_filter = "cinema"     # Well-lit -> rich cinema contrast
    else:
        rec_filter = "none"
    return rec_filter, frames_jpg


_SYSTEM_PROMPT = """Você é o Diretor Criativo Sênior de Reels, TikTok e Shorts do aplicativo EU EDITO (Brasil).
Receberá as falas numeradas (cap_idx: 0..N-1) e o PERFIL DE DIREÇÃO escolhido pelo criador:
- 'viral': Ritmo dinâmico, punch_in_mode='viral', 2 cenas de impacto, 2-3 motion_cards (stat/callout + cta final), 1-2 auto_brolls.
- 'editorial': Elegante e autoridade, punch_in_mode='subtle', focus_vignette=true, 1-2 cenas sofisticadas (editorial-paper/sapphire-tech/obsidian-gold), 1-2 motion_cards limpos + cta.
- 'storytelling': Imersivo e natural, punch_in_mode='subtle', focus_vignette=true, 1 cena forte no clímax, 1 motion_card sutil + cta final.

IMPORTANTE: NUNCA crie banner de gancho nos primeiros 3 segundos (cap_idx=0 ou start < 3.0s) — o criador NÃO quer banner de gancho inicial.

Responda EXCLUSIVAMENTE em JSON válido com esta estrutura:
{
  "summary": "1 frase curta explicando a direção completa escolhida em PT-BR",
  "music_id": "lofi-clean | ambient-focus | warm-studio | night-drive | calm-creator | modern-minimal | cinematic-drift | soft-motivation",
  "sfx_enabled": true,
  "punch_in_mode": "viral | subtle | off",
  "focus_vignette": true,
  "recommended_filter": "none | clean | cinema | warm",
  "recommended_anim_in": "pop | blur-fade",
  "recommended_lines": 2,
  "scene_picks": [{"cap_idx": 3, "fx": "contrast-flash", "scope": "phrase", "span": 1, "reason": "virada principal"}],
  "word_fx_picks": [{"cap_idx": 1, "fx": "underline-glow", "word_indices": [2], "reason": "ênfase na palavra-chave"}],
  "motion_cards": [
    {"cap_idx": 2, "kind": "stat", "title": "R$ 10 MIL", "subtitle": "POR MÊS", "icon": "money_wings", "accent": "#22C55E"},
    {"cap_idx": 4, "kind": "step", "title": "DOMINE O RITMO", "subtitle": "PASSO 01", "icon": "rocket", "accent": "#FACC15"},
    {"cap_idx": 7, "kind": "cta", "title": "SALVE ESSE VÍDEO", "subtitle": "para aplicar depois", "icon": "bookmark", "accent": "#22C55E"}
  ],
  "auto_brolls": [
    {"cap_idx": 1, "query": "smartphone video editing", "reason": "ilustra o app"}
  ],
  "highlight_fixes": [{"cap_idx": 0, "main_indices": [2], "corrected_text": null}],
  "cover_ideas": [
    {"template_id": "model-1", "line1": "2 PALAVRAS", "line2": "subtítulo curto?", "line3": "", "accent": "#2563EB"},
    {"template_id": "model-2", "line1": "como criar um", "line2": "vídeo viral", "line3": "em poucos minutos:", "accent": "#06B6D4"},
    {"template_id": "model-3", "line1": "DICAS PRÁTICAS", "line2": "MELHORE SEUS", "line3": "VÍDEOS", "accent": "#FACC15"}
  ]
}

Tipos de Card 3D permitidos em motion_cards[].kind: stat, callout, step, alert, checklist, quote, notif, cta. Varie os tipos para um vídeo dinâmico e bonito!
Ícones 3D permitidos em motion_cards[].icon: fire, rocket, money_wings, coin, chart_up, chart_down, brain, bulb, warning, check, cross, clock, stopwatch, hourglass, trophy, medal, crown, gem, sparkles, zap, star, party, camera, clapper, phone, laptop, mic, megaphone, bookmark, bell, speech, heart, thumbs_up, muscle, handshake, lock, shield, key, magnet, pin, gift, books, globe, calendar, eyes, hundred, exploding_head.
NUNCA coloque scene_pick em cap_idx=0, NUNCA coloque motion_card nem auto_broll no mesmo cap_idx de um scene_pick, e NUNCA coloque motion_card nos primeiros 3s do vídeo."""


def _build_user_prompt(captions, profile: str):
    lines = []
    for i, c in enumerate(captions):
        if c.get("cut"):
            continue
        txt = str(c.get("text") or "").replace("|", " ").replace("\n", " ").strip()
        toks = txt.split()
        indexed = " ".join(f"[{wi}]{w}" for wi, w in enumerate(toks))
        lines.append(f"cap_idx={i} ({float(c.get('s', 0)):.1f}s-{float(c.get('e', 0)):.1f}s): {indexed}")
    return f"PERFIL DE DIREÇÃO: {profile}\nTranscrição do vídeo:\n" + "\n".join(lines[:60])


def _sanitize_result(raw: DirectorResult, captions, profile: str, default_filter: str) -> DirectorResult:
    n = len(captions)
    raw.direction_profile = profile
    if raw.music_id not in VALID_MUSIC_IDS:
        raw.music_id = "lofi-clean"
    if raw.punch_in_mode not in ("off", "subtle", "viral"):
        raw.punch_in_mode = "viral" if profile == "viral" else "subtle"
    if raw.recommended_filter not in VALID_FILTERS:
        raw.recommended_filter = default_filter

    # 1. Clean scene picks
    max_scenes = 2 if profile in ("viral", "editorial") else 1
    clean_scenes = []
    scene_idxs = set()
    for sp in raw.scene_picks:
        if 0 <= sp.cap_idx < n and not captions[sp.cap_idx].get("cut") and sp.fx in VALID_SCENE_FX:
            if any(abs(sp.cap_idx - u) <= 1 for u in scene_idxs):
                continue
            sp.scope = "scene" if (sp.scope == "scene" and sp.span >= 2 and sp.cap_idx + 1 < n) else "phrase"
            sp.span = max(2, min(3, int(sp.span))) if sp.scope == "scene" else 1
            clean_scenes.append(sp)
            for k in range(sp.cap_idx, min(n, sp.cap_idx + sp.span)):
                scene_idxs.add(k)
            if len(clean_scenes) >= max_scenes:
                break
    raw.scene_picks = clean_scenes

    # 2. Clean 3D motion cards (NEVER in first 3.0s / cap_idx=0, NEVER colliding with backdrop scenes!)
    clean_cards = []
    used_card_idxs = set()
    for mc in raw.motion_cards:
        if not (0 <= mc.cap_idx < n) or captions[mc.cap_idx].get("cut"):
            continue
        if mc.cap_idx in scene_idxs or mc.cap_idx in used_card_idxs:
            continue
        cap = captions[mc.cap_idx]
        cs = float(cap.get("s", 0.0))
        ce = float(cap.get("e", cs + 2.2))
        # Strict rule from owner: NEVER place an opening hook card in the first 3 seconds!
        if cs < 2.8 and mc.kind != "cta":
            continue
        mc.kind = mc.kind if mc.kind in VALID_CARD_KINDS else "callout"
        mc.icon = mc.icon if mc.icon in VALID_ICONS else "sparkles"
        mc.title = (mc.title or "DESTAQUE").strip()[:30]
        mc.subtitle = (mc.subtitle or "").strip()[:38]
        mc.start = round(cs, 2)
        mc.end = round(max(cs + 1.8, min(ce + 0.35, cs + 2.9)), 2)
        clean_cards.append(mc)
        used_card_idxs.add(mc.cap_idx)
        if len(clean_cards) >= 4:
            break
    raw.motion_cards = clean_cards

    # 2.5. Clean word-level vector micro-FX picks (never on scene plates)
    clean_wfx = []
    used_wfx_idxs = set()
    for wf in raw.word_fx_picks:
        if not (0 <= wf.cap_idx < n) or captions[wf.cap_idx].get("cut"):
            continue
        if wf.cap_idx in scene_idxs or wf.cap_idx in used_wfx_idxs:
            continue
        if wf.fx not in VALID_WORD_FX:
            wf.fx = "underline-glow"
        toks = str(captions[wf.cap_idx].get("text") or "").replace("|", " ").replace("\n", " ").split()
        valid_wi = [int(i) for i in (wf.word_indices or []) if 0 <= int(i) < len(toks)][:2]
        if not valid_wi and toks:
            valid_wi = [max(range(len(toks)), key=lambda k: len(toks[k]))]
        if valid_wi:
            wf.word_indices = valid_wi
            clean_wfx.append(wf)
            used_wfx_idxs.add(wf.cap_idx)
        if len(clean_wfx) >= 3:
            break
    raw.word_fx_picks = clean_wfx

    # 3. Clean auto B-roll picks (skip scene plates & first 2.5s)
    clean_brolls = []
    for ab in raw.auto_brolls:
        if not (0 <= ab.cap_idx < n) or captions[ab.cap_idx].get("cut"):
            continue
        if ab.cap_idx in scene_idxs:
            continue
        cap = captions[ab.cap_idx]
        cs = float(cap.get("s", 0.0))
        ce = float(cap.get("e", cs + 2.5))
        if cs < 2.2 or not (ab.query or "").strip():
            continue
        ab.query = " ".join(ab.query.strip().split()[:5])
        ab.start = round(cs, 2)
        ab.end = round(max(cs + 2.0, min(ce + 0.3, cs + 3.2)), 2)
        clean_brolls.append(ab)
        if len(clean_brolls) >= (2 if profile == "viral" else 1):
            break
    raw.auto_brolls = clean_brolls

    # 4. Clean highlight fixes (preserve exact word counts!)
    clean_fixes = []
    for hf in raw.highlight_fixes:
        if not (0 <= hf.cap_idx < n):
            continue
        orig_toks = str(captions[hf.cap_idx].get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not orig_toks:
            continue
        if hf.corrected_text and len(hf.corrected_text.strip().split()) != len(orig_toks):
            hf.corrected_text = None
        valid_m = sorted(set(i for i in hf.main_indices if 0 <= i < len(orig_toks)))[:3]
        if valid_m or hf.corrected_text:
            hf.main_indices = valid_m
            clean_fixes.append(hf)
    raw.highlight_fixes = clean_fixes

    # 5. Ensure all 3 cover templates exist
    fallback = _heuristic_director(captions, profile=profile, default_filter=default_filter)
    by_tpl = {ci.template_id: ci for ci in raw.cover_ideas if ci.template_id in ("model-1", "model-2", "model-3")}
    for fb_c in fallback.cover_ideas:
        if fb_c.template_id not in by_tpl:
            by_tpl[fb_c.template_id] = fb_c
    raw.cover_ideas = [by_tpl["model-1"], by_tpl["model-2"], by_tpl["model-3"]]

    if not raw.motion_cards and fallback.motion_cards:
        raw.motion_cards = [c for c in fallback.motion_cards if c.cap_idx not in scene_idxs][:4]
    if not raw.word_fx_picks and fallback.word_fx_picks:
        raw.word_fx_picks = [w for w in fallback.word_fx_picks if w.cap_idx not in scene_idxs][:3]
    return raw


def _run_groq_director(captions, api_key: str, profile: str, default_filter: str) -> DirectorResult:
    from groq import Groq

    client = Groq(api_key=api_key)
    resp = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0.35,
        max_tokens=1600,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(captions, profile)},
        ],
    )
    data = json.loads(resp.choices[0].message.content or "{}")
    data["provider"] = "groq"
    return _sanitize_result(DirectorResult.model_validate(data), captions, profile, default_filter)


def _run_gemini_director(captions, api_key: str, profile: str, default_filter: str, frames_jpg: list[bytes]) -> DirectorResult:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    parts = [types.Part.from_text(text=_build_user_prompt(captions, profile))]
    for jpg_b in (frames_jpg or [])[:3]:
        parts.append(types.Part.from_bytes(data=jpg_b, mime_type="image/jpeg"))

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=parts,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_PROMPT,
            temperature=0.35,
            response_mime_type="application/json",
            response_schema=DirectorResult,
        ),
    )
    data = json.loads(resp.text or "{}")
    data["provider"] = "gemini-vision" if frames_jpg else "gemini"
    return _sanitize_result(DirectorResult.model_validate(data), captions, profile, default_filter)


def _extract_number_stat(txt: str):
    """Detect real spoken numbers, money, or percentages in PT-BR captions for 3D Stat Cards."""
    low = txt.lower()
    m_money = re.search(r"(\d+[\.,]?\d*)\s*(mil|milh[õo]es|reais|k\b|d[óo]lares)", low)
    if m_money:
        num = m_money.group(1)
        unit = m_money.group(2).upper()
        if "reais" in low and "mil" in low:
            return f"R$ {num} MIL", "EM RESULTADO", "money_wings", "#22C55E"
        if "reais" in unit:
            return f"R$ {num}", "VALOR DIRETO", "money_wings", "#22C55E"
        return f"{num} {unit}", "DESTAQUE", "chart_up", "#FACC15"
    m_pct = re.search(r"(\d+[\.,]?\d*)\s*(%|por\s*cento)", low)
    if m_pct:
        return f"{m_pct.group(1)}%", "IMPACTO REAL", "chart_up", "#38BDF8"
    m_steps = re.search(r"\b([2-9]|10)\s+(passos|dicas|erros|segredos|dias|minutos|formas)", low)
    if m_steps:
        return f"{m_steps.group(1)} {m_steps.group(2).upper()}", "NA PRÁTICA", "fire", "#FACC15"
    return None


def _heuristic_director(captions, profile: str = "viral", default_filter: str = "none") -> DirectorResult:
    """
    100% Free Forever Local Semantic + Visual Creative Director:
    extracts real spoken numbers, turning points, topics, CTA closing, 3D Fluent icons,
    Pexels B-roll search queries, camera punch-in, and focus vignette with $0 API cost!
    """
    prof = profile if profile in ("viral", "editorial", "storytelling") else "viral"
    active = [(i, c) for i, c in enumerate(captions) if not c.get("cut") and str(c.get("text") or "").strip()]
    full_text = " ".join(str(c.get("text") or "") for _, c in active).strip()
    low_full = full_text.lower()

    money_kw = ("reais", "mil", "faturar", "dinheiro", "lucro", "venda", "vender", "ganhar", "renda", "pix", "dólar")
    alert_kw = ("erro", "errado", "nunca", "cuidado", "pare", "perder", "problema", "armadilha", "proibido")
    win_kw = ("resultado", "sucesso", "conquista", "crescer", "dobrar", "pronto", "funciona", "aprovado", "vencer")
    tech_kw = ("aplicativo", "app", "ia", "inteligência", "sistema", "ferramenta", "automático", "método", "passo", "vídeo", "video", "edição")
    turn_kw = ("segredo", "verdade", "agora", "muda", "mudar", "tudo", "único", "melhor", "exatamente", "futuramente")

    # 1. Profile-aware music, camera punch-in, vignette & subtitle rhythm
    if prof == "storytelling":
        music_id = "warm-studio" if not any(k in low_full for k in alert_kw) else "night-drive"
        punch_mode = "subtle"
        focus_vig = True
        rec_anim = "blur-fade"
        rec_lines = 2
    elif prof == "editorial":
        music_id = "ambient-focus" if not any(k in low_full for k in tech_kw) else "modern-minimal"
        punch_mode = "subtle"
        focus_vig = True
        rec_anim = "blur-fade"
        rec_lines = 2
    else:  # viral
        music_id = "soft-motivation" if any(k in low_full for k in money_kw + win_kw) else "lofi-clean"
        punch_mode = "viral"
        focus_vig = True
        rec_anim = "pop"
        rec_lines = 2

    # 2. Scene backdrop picks (calibrated to profile — NEVER hijack cap_idx 0 so speaker's face hooks!)
    scored = []
    for pos_i, (idx, c) in enumerate(active):
        if pos_i == 0 and len(active) >= 3:
            continue
        txt = str(c.get("text") or "").lower()
        sc = 0.0
        fx = "contrast-flash"
        reason = "Virada principal da fala"
        if re.search(r"\d+", txt) or any(k in txt for k in money_kw):
            sc += 5.0
            fx = "obsidian-gold"
            reason = "Número ou resultado de alto valor"
        elif any(k in txt for k in alert_kw):
            sc += 4.6
            fx = "crimson-alert"
            reason = "Ponto de alerta que prende atenção"
        elif any(k in txt for k in win_kw):
            sc += 4.3
            fx = "emerald-win"
            reason = "Virada positiva / conquista"
        elif any(k in txt for k in tech_kw):
            sc += 3.9
            fx = "sapphire-tech" if prof != "editorial" else "editorial-paper"
            reason = "Destaque de método / ferramenta"
        elif any(k in txt for k in turn_kw):
            sc += 4.5
            fx = "contrast-flash" if prof != "editorial" else "editorial-paper"
            reason = "Clímax editorial"
        if 0 < pos_i < len(active) - 1:
            sc += 1.2
        sc += min(2.0, len(txt.split()) * 0.22)
        scored.append((sc, idx, fx, reason))

    scored.sort(key=lambda x: x[0], reverse=True)
    want_scenes = 2 if (prof in ("viral", "editorial") and len(active) >= 5) else (1 if scored else 0)
    picks = []
    scene_used = set()
    for sc, idx, fx, reason in scored:
        if any(abs(idx - u) <= 1 for u in scene_used):
            continue
        picks.append(ScenePick(cap_idx=idx, fx=fx, scope="phrase", span=1, reason=reason))
        scene_used.add(idx)
        if len(picks) >= want_scenes:
            break
    picks.sort(key=lambda p: p.cap_idx)

    # 3. 3D Motion Cards across 8 studio styles (NEVER in first 3s, NEVER repeating style back-to-back!)
    stop_pt = {
        "esse", "essa", "isso", "aqui", "para", "como", "mais", "muito", "sobre", "você", "voce",
        "estou", "fazer", "quero", "hoje", "então", "entao", "porque", "também", "tambem", "pode",
        "quando", "onde", "tudo", "todo", "toda", "seus", "suas", "nosso", "nossa", "pelo", "pela",
        "dizer", "video", "vídeo", "gravando", "mostrar", "teste", "agora", "gente", "assim", "fala",
        "coisa", "coisas", "nesse", "nessa", "aquele", "aquela", "ainda", "sempre", "nunca", "mesmo",
    }

    def _extract_punchy_phrase(raw_txt: str) -> str:
        toks = [re.sub(r"[^\wÀ-ÿR$%+-]", "", w) for w in raw_txt.split()]
        toks = [t for t in toks if t]
        strong = [t for t in toks if len(t) >= 4 and t.lower() not in stop_pt]
        if len(strong) >= 2:
            return " ".join(strong[:2]).upper()[:24]
        if strong:
            return strong[0].upper()[:22]
        return " ".join(toks[:3]).upper()[:24] or "PONTO CHAVE"

    step_kw = ("primeiro", "segundo", "terceiro", "passo", "dica", "regra", "método", "metodo", "estratégia", "estrategia", "forma", "jeito")
    motion_cards = []
    card_used = set()
    used_kinds = set()
    last_active_idx = active[-1][0] if active else -1
    max_mid_cards = 3 if prof == "viral" else (2 if prof == "editorial" else 1)
    step_num = 1

    # Pass A: High-signal semantic cards (stat / alert / step / checklist)
    for pos_i, (idx, c) in enumerate(active):
        if len(motion_cards) >= max_mid_cards:
            break
        cs = float(c.get("s", 0.0))
        ce = float(c.get("e", cs + 2.2))
        if cs < 2.8 or idx in scene_used or idx in card_used or idx == last_active_idx:
            continue
        if any(abs(idx - u) <= 1 for u in card_used):
            continue
        txt = str(c.get("text") or "")
        low = txt.lower()
        stat = _extract_number_stat(txt)
        if stat and "stat" not in used_kinds:
            t_m, t_s, ic, acc = stat
            motion_cards.append(MotionCardPick(
                cap_idx=idx, kind="stat", title=t_m, subtitle=t_s, icon=ic, accent=acc,
                start=round(cs, 2), end=round(max(cs + 1.8, min(ce + 0.25, cs + 2.7)), 2),
            ))
            card_used.add(idx)
            used_kinds.add("stat")
        elif any(k in low for k in alert_kw) and "alert" not in used_kinds:
            motion_cards.append(MotionCardPick(
                cap_idx=idx, kind="alert", title="ATENÇÃO AQUI", subtitle="Evite esse erro",
                icon="warning", accent="#EF4444",
                start=round(cs, 2), end=round(max(cs + 1.8, min(ce + 0.25, cs + 2.6)), 2),
            ))
            card_used.add(idx)
            used_kinds.add("alert")
        elif any(k in low for k in step_kw) and "step" not in used_kinds:
            motion_cards.append(MotionCardPick(
                cap_idx=idx, kind="step", title=_extract_punchy_phrase(txt), subtitle=f"PASSO 0{step_num}",
                icon="rocket" if prof == "viral" else "key", accent="#FACC15",
                start=round(cs, 2), end=round(max(cs + 1.8, min(ce + 0.25, cs + 2.6)), 2),
            ))
            step_num += 1
            card_used.add(idx)
            used_kinds.add("step")
        elif any(k in low for k in win_kw) and "checklist" not in used_kinds:
            motion_cards.append(MotionCardPick(
                cap_idx=idx, kind="checklist", title=_extract_punchy_phrase(txt), subtitle="Resultado comprovado",
                icon="check", accent="#10B981",
                start=round(cs, 2), end=round(max(cs + 1.8, min(ce + 0.25, cs + 2.6)), 2),
            ))
            card_used.add(idx)
            used_kinds.add("checklist")

    # Pass B: Fill remaining mid-video retention rhythm with contextual quote / notif / callout cards
    style_cycle = (
        [("notif", "bell", "#38BDF8", "Ponto importante"), ("quote", "bulb", "#6366F1", "Guarde essa ideia"), ("callout", "sparkles", "#FACC15", "Foco total")]
        if prof == "viral"
        else [("quote", "bulb", "#6366F1", "Insight principal"), ("callout", "sparkles", "#38BDF8", "Destaque editorial"), ("notif", "pin", "#22C55E", "Anote isso")]
    )
    for pos_i, (idx, c) in enumerate(active):
        if len(motion_cards) >= max_mid_cards:
            break
        cs = float(c.get("s", 0.0))
        ce = float(c.get("e", cs + 2.2))
        if cs < 3.0 or idx in scene_used or idx in card_used or idx == last_active_idx:
            continue
        if any(abs(idx - u) <= 1 for u in card_used):
            continue
        txt = str(c.get("text") or "").strip()
        if len(txt.split()) < 3:
            continue
        picked_style = next((s for s in style_cycle if s[0] not in used_kinds), style_cycle[0])
        skind, sic, sacc, ssub = picked_style
        motion_cards.append(MotionCardPick(
            cap_idx=idx, kind=skind, title=_extract_punchy_phrase(txt), subtitle=ssub,
            icon=sic, accent=sacc,
            start=round(cs, 2), end=round(max(cs + 1.8, min(ce + 0.25, cs + 2.6)), 2),
        ))
        card_used.add(idx)
        used_kinds.add(skind)

    # Closing CTA 3D card on the final caption (if video >= 5s and final caption is not a fullscreen scene)
    if active:
        last_idx, last_c = active[-1]
        ls, le = float(last_c.get("s", 0.0)), float(last_c.get("e", 0.0))
        if le >= 5.0 and last_idx not in scene_used and last_idx not in card_used:
            l_low = str(last_c.get("text") or "").lower()
            if "coment" in l_low:
                cta_t, cta_s, cta_ic = "COMENTE ABAIXO", "Quero saber sua opinião", "speech"
            elif "segu" in l_low or "perfil" in l_low:
                cta_t, cta_s, cta_ic = "SIGA O PERFIL", "Mais dicas todos os dias", "bell"
            else:
                cta_t, cta_s, cta_ic = "SALVE ESSE VÍDEO", "Para consultar depois", "bookmark"
            cta_st = round(max(ls, le - 2.6), 2)
            motion_cards.append(MotionCardPick(
                cap_idx=last_idx, kind="cta", title=cta_t, subtitle=cta_s, icon=cta_ic, accent="#22C55E",
                start=cta_st, end=round(le, 2),
            ))
            card_used.add(last_idx)

    motion_cards.sort(key=lambda m: m.start)

    # 3.5. Word-level animated vector micro-FX on power words between scenes (high editorial polish!)
    word_fx_picks = []
    wfx_pool = (
        ["underline-glow", "hand-circle", "hand-mark"] if prof == "viral"
        else ["underline", "hand-underline", "box-draw"]
    )
    want_wfx = 3 if prof == "viral" else 2
    for pos_i, (idx, c) in enumerate(active):
        if len(word_fx_picks) >= want_wfx:
            break
        if idx in scene_used or idx == last_active_idx:
            continue
        if any(abs(idx - wf.cap_idx) <= 1 for wf in word_fx_picks):
            continue
        toks = str(c.get("text") or "").replace("|", " ").replace("\n", " ").split()
        if len(toks) < 2:
            continue
        # Pick the strongest non-stopword token
        best_wi = max(
            range(len(toks)),
            key=lambda k: (len(re.sub(r"[^\wÀ-ÿ]", "", toks[k])) + (4 if re.search(r"\d", toks[k]) else 0) - (5 if toks[k].lower().strip(".,!?") in stop_pt else 0)),
        )
        fx_pick = wfx_pool[len(word_fx_picks) % len(wfx_pool)]
        word_fx_picks.append(WordFxPick(
            cap_idx=idx,
            fx=fx_pick,
            word_indices=[best_wi],
            reason=f"Ênfase visual em '{toks[best_wi]}'",
        ))

    # 4. Contextual Pexels B-roll suggestions (English queries ready whenever PEXELS_API_KEY is active)
    broll_topics = [
        (("dinheiro", "reais", "faturar", "lucro", "venda", "mil", "renda"), "business finance success smartphone"),
        (("aplicativo", "app", "celular", "editar", "vídeo", "video"), "person using smartphone editing"),
        (("computador", "trabalho", "negócio", "empresa", "sistema"), "modern laptop workspace desk"),
        (("ideia", "mente", "estratégia", "crescimento", "futuro"), "creative studio neon lights"),
    ]
    auto_brolls = []
    for idx, c in active:
        cs, ce = float(c.get("s", 0.0)), float(c.get("e", 0.0))
        if cs < 2.2 or idx in scene_used or idx in card_used:
            continue
        low = str(c.get("text") or "").lower()
        for kws, eng_q in broll_topics:
            if any(k in low for k in kws):
                auto_brolls.append(AutoBrollPick(
                    cap_idx=idx, query=eng_q, start=round(cs, 2),
                    end=round(max(cs + 2.0, min(ce + 0.3, cs + 2.8)), 2),
                    reason="Ilustração visual sincronizada",
                ))
                break
        if len(auto_brolls) >= (1 if prof != "storytelling" else 0):
            break

    # 5. Cover ideas
    words_clean = [re.sub(r"[^\wÀ-ÿ]", "", w) for w in full_text.split()]
    power = [w for w in words_clean if len(w) >= 4 and w.lower() not in stop_pt]
    top_word = (power[0] if power else "RESULTADO").upper()
    second_word = (power[1] if len(power) > 1 else "REELS").upper()

    cover_ideas = [
        CoverConcept(template_id="model-1", line1=top_word[:14], line2=f"como dominar {second_word.lower()}?", line3="", accent="#2563EB"),
        CoverConcept(template_id="model-2", line1="o segredo para", line2=f"{top_word.lower()} {second_word.lower()}", line3="na prática hoje:", accent="#06B6D4"),
        CoverConcept(template_id="model-3", line1="MÉTODO DIRETO", line2=f"DOMINE {second_word[:12]}", line3=top_word[:12], accent="#FACC15"),
    ]

    prof_lbl = {"viral": "Viral / Retenção", "editorial": "Autoridade / Editorial", "storytelling": "Storytelling"}[prof]
    return DirectorResult(
        provider="local",
        direction_profile=prof,
        summary=(
            f"Perfil {prof_lbl}: {len(picks)} cena(s) Bounce, {len(word_fx_picks)} micro-destaque(s), "
            f"{len(motion_cards)} card(s) 3D variados, Auto Punch-In ({punch_mode}), trilha e SFX!"
        ),
        music_id=music_id,
        sfx_enabled=True,
        punch_in_mode=punch_mode,
        focus_vignette=focus_vig,
        recommended_filter=default_filter,
        recommended_anim_in=rec_anim,
        recommended_lines=rec_lines,
        scene_picks=picks,
        word_fx_picks=word_fx_picks,
        motion_cards=motion_cards,
        auto_brolls=auto_brolls,
        highlight_fixes=[],
        cover_ideas=cover_ideas,
    )


def run_ai_director(captions, preferred_provider: str = "auto", direction_profile: str = "viral", video_path: str | None = None) -> dict:
    """
    Run AI Creative Director v2 with visual scene analysis & automatic fallback:
    Groq (Llama 3.3 70B) -> Gemini 2.5 Flash (Multimodal Vision + Text) -> 100% Free Local Engine.
    """
    prof = (direction_profile or "viral").strip().lower()
    if prof not in ("viral", "editorial", "storytelling"):
        prof = "viral"

    default_filter, frames_jpg = _analyze_video_lighting(video_path)
    if not captions:
        return _heuristic_director([], profile=prof, default_filter=default_filter).model_dump()

    pref = (preferred_provider or "auto").strip().lower()
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()

    # If Gemini key is present and we have video frames, prioritize Gemini Vision so it SEES the video!
    if pref == "gemini" or (pref == "auto" and gemini_key and frames_jpg):
        order = [("gemini", gemini_key), ("groq", groq_key)]
    else:
        order = [("groq", groq_key), ("gemini", gemini_key)]

    for prov, key in order:
        if not key:
            continue
        try:
            if prov == "gemini":
                return _run_gemini_director(captions, key, prof, default_filter, frames_jpg).model_dump()
            if prov == "groq":
                return _run_groq_director(captions, key, prof, default_filter).model_dump()
        except Exception as e:
            print(f"AI Director ({prov}) fallback:", e)

    return _heuristic_director(captions, profile=prof, default_filter=default_filter).model_dump()
