"""
AI Creative Director Engine (v44) for EU EDITO:
Focused 100% on visual & typographic EFFECTS:
- 3 Direction Profiles: 'viral' (Retenção), 'editorial' (Autoridade), 'storytelling' (Narrativa)
- Orchestrates:
  * Climax Scene / Backdrop Effects (Clímax P&B, Impacto Dourado, Alerta, Conquista, Papel Editorial, etc.)
  * Animated Vector Word Micro-Effects (Sublinhado Neon, Círculo à Mão, Marca-Texto, Faixa, Moldura, etc.)
  * Smart Word Highlight Refinements + Safe Camera Filter recommendation (from OpenCV lighting analysis)
  * 3 Cover Pro concepts (for Cover Studio)
- Providers: Groq (Llama 3.3 70B) -> Gemini 2.5 Flash (Multimodal Vision + Text) -> 100% Free Local Engine
"""
import os
import re
from pathlib import Path
from typing import List, Optional

import cv2
from pydantic import BaseModel, Field

VALID_SCENE_FX = {
    "contrast-flash",
    "obsidian-gold",
    "crimson-alert",
    "emerald-win",
    "sapphire-tech",
    "violet-dream",
    "editorial-paper",
    "hf-money-odometer",
    "hf-growth-chart",
    "hf-search-spotlight",
    "hf-checklist-steps",
    "hf-alert-pulse",
    "hf-editorial-highlight",
}

VALID_WORD_FX = {
    "underline",
    "underline-glow",
    "underline-double",
    "underline-wave",
    "top-bar-line",
    "pill",
    "circle",
    "circle-open",
    "hand-circle",
    "hand-underline",
    "hand-mark",
    "box-draw",
    "brackets",
    "glow-neon",
    "arrow-curved",
}

VALID_FILTERS = {"none", "clean", "cinema", "warm"}


class ScenePick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card (never 0 when >=3 cards)")
    fx: str = Field(description="Backdrop / scene effect id")
    scope: str = Field(default="phrase", description="phrase or scene")
    span: int = Field(default=1, description="1 for phrase, 2 for scene")
    reason: str = Field(default="", description="Short PT-BR reason")


class WordFxPick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card (not in scene_picks)")
    fx: str = Field(default="underline-glow", description="Vector word effect id")
    word_indices: List[int] = Field(default_factory=list, description="1-2 word indices in that caption")
    reason: str = Field(default="", description="Short PT-BR reason")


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
    recommended_filter: str = "none"
    recommended_anim_in: str = "pop"
    scene_picks: List[ScenePick] = Field(default_factory=list)
    word_fx_picks: List[WordFxPick] = Field(default_factory=list)
    highlight_fixes: List[HighlightRefinement] = Field(default_factory=list)
    cover_ideas: List[CoverConcept] = Field(default_factory=list)


def _analyze_video_lighting(video_path: str | None) -> tuple[str, list[bytes]]:
    """Analyze 3 sampled video frames locally via OpenCV for lighting filter & optional Gemini vision."""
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
            b_m, _, r_m = small[:, :, 0].mean(), small[:, :, 1].mean(), small[:, :, 2].mean()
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
        rec_filter = "clean"
    elif avg_warm < -6:
        rec_filter = "warm"
    elif avg_lum > 105:
        rec_filter = "cinema"
    else:
        rec_filter = "none"
    return rec_filter, frames_jpg


_SYSTEM_PROMPT = """Você é o Diretor de Efeitos Visuais de Reels, TikTok e Shorts do aplicativo EU EDITO (Brasil).
Receberá as falas numeradas (cap_idx: 0..N-1) e o PERFIL DE DIREÇÃO escolhido:
- 'viral': Dinâmico e focado em retenção (2 cenas fortes nos clímax + 3 a 4 efeitos gráficos animados nas palavras-chave entre cenas, anim='pop').
- 'editorial': Elegante e autoridade (1 a 2 cenas editoriais sofisticadas + 2 a 3 traços limpos em palavras-chave, anim='blur-fade').
- 'storytelling': Narrativo e fluido (1 cena no clímax principal + 2 destaques sutis à mão nas palavras-chave, anim='blur-fade').

REGRAS OBRIGATÓRIAS:
1. NUNCA coloque scene_picks na primeira fala (cap_idx=0) quando houver 3+ falas, para manter a abertura limpa no rosto.
2. NUNCA coloque word_fx_picks no mesmo cap_idx de um scene_pick, nem cole duas cenas seguidas.
3. Efeitos de cena permitidos em scene_picks[].fx (prefira combinar 1 cena Motion Pro 'hf-*' no momento mais forte de número/método/resultado + 1 cena clássica na virada):
   - Motion Pro (HyperFrames): hf-money-odometer (números/dinheiro/R$/metas), hf-growth-chart (crescimento/escala/resultados), hf-search-spotlight (perguntas/busca/aplicativo/segredo), hf-checklist-steps (passos/regras/prova), hf-alert-pulse (erros/avisos fortes), hf-editorial-highlight (grifo de revista em insight de autoridade).
   - Cenas clássicas: contrast-flash, obsidian-gold, crimson-alert, emerald-win, sapphire-tech, violet-dream, editorial-paper.
4. Efeitos de palavra permitidos em word_fx_picks[].fx: underline, underline-glow, underline-double, underline-wave, top-bar-line, pill, circle, circle-open, hand-circle, hand-underline, hand-mark, box-draw, brackets, glow-neon, arrow-curved.

Responda EXCLUSIVAMENTE em JSON válido:
{
  "summary": "1 frase curta explicando os efeitos aplicados em PT-BR",
  "recommended_filter": "none | clean | cinema | warm",
  "recommended_anim_in": "pop | bounce | blur-fade | slide-up",
  "scene_picks": [{"cap_idx": 3, "fx": "contrast-flash", "scope": "phrase", "span": 1, "reason": "virada principal"}],
  "word_fx_picks": [{"cap_idx": 1, "fx": "underline-glow", "word_indices": [2], "reason": "destaque na palavra-chave"}],
  "highlight_fixes": [{"cap_idx": 0, "main_indices": [2], "corrected_text": null}],
  "cover_ideas": [
    {"template_id": "model-1", "line1": "2 PALAVRAS", "line2": "subtítulo curto?", "line3": "", "accent": "#2563EB"},
    {"template_id": "model-2", "line1": "como criar um", "line2": "vídeo viral", "line3": "na prática hoje:", "accent": "#06B6D4"},
    {"template_id": "model-3", "line1": "DICAS PRÁTICAS", "line2": "MELHORE SEUS", "line3": "VÍDEOS", "accent": "#FACC15"}
  ]
}"""


def _build_user_prompt(captions, profile: str) -> str:
    lines = []
    for i, c in enumerate(captions):
        if c.get("cut"):
            continue
        txt = str(c.get("text") or "").replace("|", " ").replace("\n", " ").strip()
        toks = txt.split()
        indexed = " ".join(f"[{wi}]{w}" for wi, w in enumerate(toks))
        lines.append(f"cap_idx={i} ({float(c.get('s', 0)):.1f}s-{float(c.get('e', 0)):.1f}s): {indexed}")
    return f"PERFIL DE DIREÇÃO: {profile}\n\nTRANSCRIÇÃO:\n" + "\n".join(lines)


def _validate_and_clean(raw: DirectorResult, captions, provider_name: str, profile: str, default_filter: str) -> DirectorResult:
    n = len(captions)
    raw.provider = provider_name
    raw.direction_profile = profile
    if raw.recommended_filter not in VALID_FILTERS:
        raw.recommended_filter = default_filter
    if raw.recommended_anim_in not in ("pop", "bounce", "blur-fade", "slide-up", "scale-in", "fade-in"):
        raw.recommended_anim_in = "pop" if profile == "viral" else "blur-fade"

    max_scenes = 3 if (profile == "viral" and n >= 9) else (2 if (profile in ("viral", "editorial") and n >= 5) else 1)
    clean_picks = []
    used_idxs = set()
    for p in raw.scene_picks:
        if not (0 <= p.cap_idx < n) or captions[p.cap_idx].get("cut"):
            continue
        if p.cap_idx == 0 and n >= 3:
            continue
        if p.fx not in VALID_SCENE_FX:
            p.fx = "contrast-flash"
        if any(abs(p.cap_idx - u) <= 1 for u in used_idxs):
            continue
        p.scope = "scene" if p.scope == "scene" else "phrase"
        p.span = 2 if (p.scope == "scene" and p.cap_idx + 1 < n) else 1
        clean_picks.append(p)
        used_idxs.add(p.cap_idx)
        if p.span == 2:
            used_idxs.add(p.cap_idx + 1)
        if len(clean_picks) >= max_scenes:
            break
    raw.scene_picks = clean_picks
    scene_idxs = set(used_idxs)

    clean_wfx = []
    used_wfx = set()
    max_wfx = 4 if profile == "viral" else (3 if profile == "editorial" else 2)
    for wf in raw.word_fx_picks:
        if not (0 <= wf.cap_idx < n) or captions[wf.cap_idx].get("cut"):
            continue
        if wf.cap_idx in scene_idxs or wf.cap_idx in used_wfx:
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
            used_wfx.add(wf.cap_idx)
        if len(clean_wfx) >= max_wfx:
            break
    raw.word_fx_picks = clean_wfx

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

    fallback = _heuristic_director(captions, profile=profile, default_filter=default_filter)
    by_tpl = {ci.template_id: ci for ci in raw.cover_ideas if ci.template_id in ("model-1", "model-2", "model-3")}
    for fb_c in fallback.cover_ideas:
        if fb_c.template_id not in by_tpl:
            by_tpl[fb_c.template_id] = fb_c
    raw.cover_ideas = [by_tpl["model-1"], by_tpl["model-2"], by_tpl["model-3"]]

    if not raw.scene_picks and fallback.scene_picks:
        raw.scene_picks = fallback.scene_picks
        scene_idxs = {p.cap_idx for p in raw.scene_picks}
    if not raw.word_fx_picks and fallback.word_fx_picks:
        raw.word_fx_picks = [w for w in fallback.word_fx_picks if w.cap_idx not in scene_idxs][:max_wfx]
    return raw


def _run_groq_director(captions, api_key: str, profile: str, default_filter: str) -> DirectorResult:
    from groq import Groq

    client = Groq(api_key=api_key)
    resp = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0.32,
        max_tokens=1400,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(captions, profile)},
        ],
    )
    txt = resp.choices[0].message.content or "{}"
    parsed = DirectorResult.model_validate_json(txt)
    return _validate_and_clean(parsed, captions, "groq", profile, default_filter)


def _run_gemini_director(captions, api_key: str, profile: str, default_filter: str, frames_jpg: list[bytes]) -> DirectorResult:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    contents = []
    for jb in frames_jpg[:3]:
        contents.append(types.Part.from_bytes(data=jb, mime_type="image/jpeg"))
    contents.append(_build_user_prompt(captions, profile))

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_PROMPT,
            temperature=0.32,
            response_mime_type="application/json",
            response_schema=DirectorResult,
        ),
    )
    parsed = DirectorResult.model_validate_json(resp.text or "{}")
    return _validate_and_clean(parsed, captions, "gemini", profile, default_filter)


def _heuristic_director(captions, profile: str = "viral", default_filter: str = "none") -> DirectorResult:
    """100% free local semantic + visual effects director."""
    prof = profile if profile in ("viral", "editorial", "storytelling") else "viral"
    active = [(i, c) for i, c in enumerate(captions) if not c.get("cut") and (c.get("text") or "").strip()]
    full_text = " ".join(str(c.get("text") or "") for _, c in active)

    money_kw = ("mil", "milhão", "reais", "r$", "dinheiro", "lucro", "fatur", "venda", "preço", "valor", "caro", "barato", "renda")
    alert_kw = ("erro", "errado", "nunca", "jamais", "pare", "cuidado", "perigo", "problema", "segredo", "atenção", "mentira", "pior")
    win_kw = ("certo", "melhor", "sucesso", "resultado", "conquista", "ganhar", "funciona", "perfeito", "incrível", "rápido", "fácil")
    tech_kw = ("ia", "inteligência", "sistema", "aplicativo", "app", "algoritmo", "estratégia", "método", "passo", "técnica", "teste")
    turn_kw = ("mas", "porém", "verdade", "diferente", "futuro", "futuramente", "virada", "ninguém", "agora")

    rec_anim = "pop" if prof == "viral" else "blur-fade"

    scored = []
    for pos_i, (idx, c) in enumerate(active):
        if pos_i == 0 and len(active) >= 3:
            continue
        txt = str(c.get("text") or "").lower()
        sc = 0.0
        fx = "contrast-flash"
        reason = "Virada de retenção"
        if re.search(r"\d+", txt) or any(k in txt for k in money_kw):
            sc += 5.4
            fx = "hf-money-odometer" if (re.search(r"\d+", txt) or any(m in txt for m in ("mil", "reais", "r$", "%"))) else "hf-growth-chart"
            reason = "Odômetro animado de faturamento / número"
        elif any(k in txt for k in alert_kw):
            sc += 4.8
            fx = "hf-alert-pulse"
            reason = "Alerta visual de ponto crítico"
        elif any(k in txt for k in win_kw):
            sc += 4.5
            fx = "hf-growth-chart" if any(g in txt for g in ("resultado", "melhor", "sucesso", "conquista")) else "hf-checklist-steps"
            reason = "Gráfico / checklist de resultado"
        elif any(k in txt for k in tech_kw):
            sc += 4.1
            fx = "hf-checklist-steps" if any(s in txt for s in ("passo", "método", "técnica")) else "hf-search-spotlight"
            reason = "Cena interativa de método / busca"
        elif any(k in txt for k in turn_kw):
            sc += 4.6
            fx = "contrast-flash" if prof == "viral" else "hf-editorial-highlight"
            reason = "Virada principal da narrativa"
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

    stop_pt = {
        "esse", "essa", "isso", "aqui", "para", "como", "mais", "muito", "sobre", "você", "voce",
        "estou", "fazer", "quero", "hoje", "então", "entao", "porque", "também", "tambem", "pode",
        "quando", "onde", "tudo", "todo", "toda", "seus", "suas", "nosso", "nossa", "pelo", "pela",
        "dizer", "gravando", "mostrar", "agora", "gente", "assim", "fala", "apenas", "vai", "vou",
    }

    wfx_pool = (
        ["underline-glow", "hand-circle", "hand-mark", "pill"]
        if prof == "viral"
        else (["underline", "box-draw", "hand-underline"] if prof == "editorial" else ["hand-underline", "underline-wave"])
    )
    want_wfx = 4 if (prof == "viral" and len(active) >= 6) else (3 if prof == "viral" else 2)
    word_fx_picks = []
    for pos_i, (idx, c) in enumerate(active):
        if len(word_fx_picks) >= want_wfx:
            break
        if idx in scene_used:
            continue
        if len(active) >= 7 and any(abs(idx - wf.cap_idx) <= 1 for wf in word_fx_picks):
            continue
        toks = str(c.get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not toks:
            continue
        m_idxs = [int(i) for i in (c.get("main_indices") or []) if 0 <= int(i) < len(toks)]
        if m_idxs:
            best_wi = m_idxs[0]
        else:
            best_wi = max(
                range(len(toks)),
                key=lambda k: (len(re.sub(r"[^\wÀ-ÿ]", "", toks[k])) + (4 if re.search(r"\d", toks[k]) else 0) - (5 if toks[k].lower().strip(".,!?") in stop_pt else 0)),
            )
        fx_pick = wfx_pool[len(word_fx_picks) % len(wfx_pool)]
        word_fx_picks.append(WordFxPick(
            cap_idx=idx,
            fx=fx_pick,
            word_indices=[best_wi],
            reason=f"Destaque em '{toks[best_wi]}'",
        ))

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
        summary=f"Perfil {prof_lbl}: {len(picks)} efeito(s) de cena + {len(word_fx_picks)} efeito(s) animados nas palavras-chave!",
        recommended_filter=default_filter,
        recommended_anim_in=rec_anim,
        scene_picks=picks,
        word_fx_picks=word_fx_picks,
        highlight_fixes=[],
        cover_ideas=cover_ideas,
    )


def run_ai_director(captions, preferred_provider: str = "auto", direction_profile: str = "viral", video_path: str | None = None) -> dict:
    """Run AI Effects Director with automatic fallback: Gemini Vision -> Groq Llama 3.3 -> Free Local Engine."""
    prof = (direction_profile or "viral").strip().lower()
    if prof not in ("viral", "editorial", "storytelling"):
        prof = "viral"

    default_filter, frames_jpg = _analyze_video_lighting(video_path)
    if not captions:
        return _heuristic_director([], profile=prof, default_filter=default_filter).model_dump()

    pref = (preferred_provider or "auto").strip().lower()
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()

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
