"""
AI Creative Director Engine (v40) for EU EDITO:
- Priority 1: Groq API (llama-3.3-70b-versatile) — ultra-fast (<1s), private
- Priority 2: Google Gemini 2.5 Flash (google-genai) — structured JSON schema
- Priority 3: Smart Local Editorial Heuristic — always works with 0 API keys

Given the video's transcribed captions, returns a validated DirectorResult:
- Recommended high-impact backdrop scene plates (2-3 climax moments, never overused)
- Refined highlight words (`main_indices`)
- Recommended background music mood + auto-SFX toggle
- 3 ready-to-use Cover / Reels Thumbnail title ideas tailored for Models 1, 2 & 3
- Ready-to-copy Reels/TikTok/Shorts title, caption description, CTA & hashtags
"""
import json
import os
import re
from typing import List, Optional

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


class ScenePick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card")
    fx: str = Field(description="One of: contrast-flash, obsidian-gold, crimson-alert, emerald-win, sapphire-tech, violet-dream, editorial-paper")
    scope: str = Field(default="phrase", description="phrase or scene")
    span: int = Field(default=1, description="Number of captions (1 for phrase, 2 for scene)")
    reason: str = Field(default="", description="Short PT-BR reason why this moment gets emphasis")


class HighlightRefinement(BaseModel):
    cap_idx: int
    main_indices: List[int] = Field(default_factory=list)
    corrected_text: Optional[str] = None


class CoverConcept(BaseModel):
    template_id: str = Field(description="model-1, model-2, or model-3")
    line1: str = Field(description="Short top line / eyebrow (2-4 words)")
    line2: str = Field(description="Main punchy headline (2-4 words)")
    line3: str = Field(default="", description="Hero word or closing badge (1-4 words)")
    accent: str = Field(default="#FACC15")


class PostCopyPack(BaseModel):
    hook_title: str = Field(description="Catchy short Reels/TikTok title")
    description: str = Field(description="Engaging 2-4 line PT-BR post description with CTA")
    hashtags: List[str] = Field(default_factory=list, description="5 to 7 relevant PT-BR hashtags starting with #")


class DirectorResult(BaseModel):
    provider: str = "local"
    summary: str = ""
    music_id: str = "lofi-clean"
    sfx_enabled: bool = True
    scene_picks: List[ScenePick] = Field(default_factory=list)
    highlight_fixes: List[HighlightRefinement] = Field(default_factory=list)
    cover_ideas: List[CoverConcept] = Field(default_factory=list)
    post_copy: PostCopyPack = Field(default_factory=lambda: PostCopyPack(hook_title="", description="", hashtags=[]))


_SYSTEM_PROMPT = """Você é o Diretor Criativo Sênior de Reels, TikTok e Shorts do aplicativo EU EDITO (Brasil).
Receberá as falas numeradas (cap_idx: 0..N-1) de um vídeo vertical em português.
Responda EXCLUSIVAMENTE em JSON válido seguindo exatamente esta estrutura:
{
  "summary": "1 frase curta explicando a direção criativa escolhida em PT-BR",
  "music_id": "um de: lofi-clean, ambient-focus, warm-studio, night-drive, calm-creator, modern-minimal, cinematic-drift, soft-motivation",
  "sfx_enabled": true,
  "scene_picks": [
    {"cap_idx": 2, "fx": "contrast-flash", "scope": "phrase", "span": 1, "reason": "virada principal da fala"}
  ],
  "highlight_fixes": [
    {"cap_idx": 0, "main_indices": [2], "corrected_text": null}
  ],
  "cover_ideas": [
    {"template_id": "model-1", "line1": "2 PALAVRAS", "line2": "subtítulo curto?", "line3": "", "accent": "#2563EB"},
    {"template_id": "model-2", "line1": "como criar um", "line2": "vídeo viral", "line3": "em poucos minutos:", "accent": "#06B6D4"},
    {"template_id": "model-3", "line1": "DICAS PRÁTICAS", "line2": "MELHORE SEUS", "line3": "VÍDEOS", "accent": "#FACC15"}
  ],
  "post_copy": {
    "hook_title": "Título curto e magnético",
    "description": "Legenda envolvente em PT-BR (2-4 linhas) com CTA para salvar/comentar.",
    "hashtags": ["#reels", "#conteudo", "#edicaodevideo", "#criadores", "#dicas"]
  }
}

REGRAS RIGOROSAS:
1. Escolha NO MÁXIMO 2 ou 3 momentos em scene_picks (nunca exagere, deixe pelo menos 2 falas de intervalo entre eles).
2. Valores de fx permitidos: contrast-flash (clímax/virada forte), obsidian-gold (dinheiro/valor/resultado), crimson-alert (erro/alerta/urgência), emerald-win (vitória/conquista/lucro), sapphire-tech (tecnologia/método/estratégia), violet-dream (criatividade/ideia), editorial-paper (frase de autoridade/reflexão).
3. Em highlight_fixes, só envie corrected_text se houver erro óbvio de ortografia/acentuação, mantendo EXATAMENTE a mesma quantidade de palavras da fala original! Caso contrário deixe corrected_text como null.
4. Gere exatamente 3 cover_ideas (um para model-1, um para model-2 e um para model-3), com textos bem curtos e de alto impacto sobre o assunto REAL do vídeo.
5. Nunca invente índices cap_idx fora de 0..N-1."""


def _build_user_prompt(captions):
    lines = []
    for i, c in enumerate(captions):
        if c.get("cut"):
            continue
        txt = str(c.get("text") or "").replace("|", " ").replace("\n", " ").strip()
        toks = txt.split()
        indexed = " ".join(f"[{wi}]{w}" for wi, w in enumerate(toks))
        lines.append(f"cap_idx={i} ({float(c.get('s', 0)):.1f}s-{float(c.get('e', 0)):.1f}s): {indexed}")
    return "Transcrição do vídeo:\n" + "\n".join(lines[:60])


def _sanitize_result(raw: DirectorResult, captions) -> DirectorResult:
    n = len(captions)
    if raw.music_id not in VALID_MUSIC_IDS:
        raw.music_id = "lofi-clean"

    clean_scenes = []
    used_idxs = set()
    for sp in raw.scene_picks:
        if 0 <= sp.cap_idx < n and not captions[sp.cap_idx].get("cut") and sp.fx in VALID_SCENE_FX:
            if any(abs(sp.cap_idx - u) <= 1 for u in used_idxs):
                continue
            sp.scope = "scene" if (sp.scope == "scene" and sp.span >= 2 and sp.cap_idx + 1 < n) else "phrase"
            sp.span = max(2, min(3, int(sp.span))) if sp.scope == "scene" else 1
            clean_scenes.append(sp)
            used_idxs.add(sp.cap_idx)
            if len(clean_scenes) >= 3:
                break
    raw.scene_picks = clean_scenes

    clean_fixes = []
    for hf in raw.highlight_fixes:
        if not (0 <= hf.cap_idx < n):
            continue
        orig_toks = str(captions[hf.cap_idx].get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not orig_toks:
            continue
        # Only allow corrected_text when word count matches exactly (preserves per-word audio timestamps!)
        if hf.corrected_text:
            new_toks = hf.corrected_text.strip().split()
            if len(new_toks) != len(orig_toks):
                hf.corrected_text = None
        valid_m = sorted(set(i for i in hf.main_indices if 0 <= i < len(orig_toks)))[:3]
        if valid_m or hf.corrected_text:
            hf.main_indices = valid_m
            clean_fixes.append(hf)
    raw.highlight_fixes = clean_fixes

    # Ensure all 3 cover templates exist
    by_tpl = {ci.template_id: ci for ci in raw.cover_ideas if ci.template_id in ("model-1", "model-2", "model-3")}
    fallback = _heuristic_director(captions)
    for fb_c in fallback.cover_ideas:
        if fb_c.template_id not in by_tpl:
            by_tpl[fb_c.template_id] = fb_c
    raw.cover_ideas = [by_tpl["model-1"], by_tpl["model-2"], by_tpl["model-3"]]

    if not raw.post_copy.hook_title:
        raw.post_copy = fallback.post_copy
    return raw


def _run_groq_director(captions, api_key: str) -> DirectorResult:
    from groq import Groq

    client = Groq(api_key=api_key)
    resp = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0.35,
        max_tokens=1400,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(captions)},
        ],
    )
    content = resp.choices[0].message.content or "{}"
    data = json.loads(content)
    data["provider"] = "groq"
    return _sanitize_result(DirectorResult.model_validate(data), captions)


def _run_gemini_director(captions, api_key: str) -> DirectorResult:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=_build_user_prompt(captions),
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_PROMPT,
            temperature=0.35,
            response_mime_type="application/json",
            response_schema=DirectorResult,
        ),
    )
    data = json.loads(resp.text or "{}")
    data["provider"] = "gemini"
    return _sanitize_result(DirectorResult.model_validate(data), captions)


def _heuristic_director(captions) -> DirectorResult:
    """Zero-key intelligent Portuguese editorial director so the feature ALWAYS delivers real value."""
    active = [(i, c) for i, c in enumerate(captions) if not c.get("cut") and str(c.get("text") or "").strip()]
    full_text = " ".join(str(c.get("text") or "") for _, c in active).strip()
    low_full = full_text.lower()

    money_kw = ("reais", "mil", "faturar", "dinheiro", "lucro", "venda", "vender", "ganhar", "renda", "pix", "dolar", "dólar")
    alert_kw = ("erro", "errado", "nunca", "cuidado", "pare", "perder", "problema", "armadilha", "proibido")
    win_kw = ("resultado", "sucesso", "conquista", "crescer", "dobrar", "pronto", "funciona", "aprovado", "vencer")
    tech_kw = ("aplicativo", "app", "ia", "inteligência", "sistema", "ferramenta", "automático", "método", "passo")
    turn_kw = ("segredo", "verdade", "agora", "muda", "mudar", "tudo", "único", "melhor", "exatamente")

    # Pick music mood from vocabulary
    if any(k in low_full for k in money_kw + win_kw):
        music_id = "soft-motivation"
    elif any(k in low_full for k in tech_kw):
        music_id = "modern-minimal"
    elif any(k in low_full for k in alert_kw):
        music_id = "night-drive"
    else:
        music_id = "lofi-clean"

    # Score every caption for climax scene placement
    scored = []
    for pos_i, (idx, c) in enumerate(active):
        txt = str(c.get("text") or "").lower()
        sc = 0.0
        fx = "contrast-flash"
        reason = "Momento de maior impacto da fala"
        if re.search(r"\d+", txt) or any(k in txt for k in money_kw):
            sc += 5.0
            fx = "obsidian-gold"
            reason = "Número ou resultado de alto valor"
        elif any(k in txt for k in alert_kw):
            sc += 4.5
            fx = "crimson-alert"
            reason = "Ponto de alerta que prende atenção"
        elif any(k in txt for k in win_kw):
            sc += 4.2
            fx = "emerald-win"
            reason = "Virada positiva / conquista"
        elif any(k in txt for k in tech_kw):
            sc += 3.8
            fx = "sapphire-tech"
            reason = "Destaque de método / ferramenta"
        elif any(k in txt for k in turn_kw):
            sc += 4.4
            fx = "contrast-flash"
            reason = "Virada editorial de clímax P&B"
        # Prefer mid-to-climax positions over very first 0.5s
        if 0 < pos_i < len(active) - 1:
            sc += 1.2
        sc += min(2.0, len(txt.split()) * 0.22)
        scored.append((sc, idx, fx, reason))

    scored.sort(key=lambda x: x[0], reverse=True)
    picks = []
    used = set()
    want_n = 2 if len(active) >= 4 else (1 if active else 0)
    for sc, idx, fx, reason in scored:
        if any(abs(idx - u) <= 1 for u in used):
            continue
        picks.append(ScenePick(cap_idx=idx, fx=fx, scope="phrase", span=1, reason=reason))
        used.add(idx)
        if len(picks) >= want_n:
            break
    picks.sort(key=lambda p: p.cap_idx)

    # Extract top keywords for punchy short cover titles & hashtags
    stop = {
        "esse", "essa", "isso", "aqui", "para", "como", "mais", "muito", "sobre", "você", "voce",
        "estou", "fazer", "quero", "hoje", "então", "entao", "porque", "também", "tambem", "pode",
        "quando", "onde", "tudo", "todo", "toda", "seus", "suas", "nosso", "nossa", "pelo", "pela",
        "dizer", "video", "vídeo", "gravando", "mostrar", "teste", "agora", "gente", "assim",
    }
    words_clean = [re.sub(r"[^\wÀ-ÿ]", "", w) for w in full_text.split()]
    power = [w for w in words_clean if len(w) >= 4 and w.lower() not in stop]
    top_word = (power[0] if power else "RESULTADO").upper()
    second_word = (power[1] if len(power) > 1 else "REELS").upper()
    third_word = (power[2] if len(power) > 2 else "VIRAL").upper()

    # Build a crisp short phrase from highest-scored caption if available
    climax_txt = str(captions[picks[0].cap_idx].get("text") or "") if picks else full_text
    climax_short = " ".join(climax_txt.split()[:4]).strip() or f"O segredo do {top_word.lower()}"

    cover_ideas = [
        CoverConcept(template_id="model-1", line1=top_word[:14], line2=f"como dominar {second_word.lower()}?", line3="", accent="#2563EB"),
        CoverConcept(template_id="model-2", line1="o segredo para", line2=f"{top_word.lower()} {second_word.lower()}", line3="na prática hoje:", accent="#06B6D4"),
        CoverConcept(template_id="model-3", line1="MÉTODO DIRETO", line2=f"DOMINE {second_word[:12]}", line3=top_word[:12], accent="#FACC15"),
    ]

    tags = ["#reels", "#dicas", "#criacaodeconteudo", "#video"]
    for kw in (top_word, second_word, third_word):
        slug = re.sub(r"[^a-zA-Z0-9À-ÿ]", "", kw.lower())
        if len(slug) >= 4 and f"#{slug}" not in tags:
            tags.append(f"#{slug}")
    tags = tags[:7]

    hook = climax_short[0].upper() + climax_short[1:] if climax_short else "Assista até o final!"
    desc = (
        f"{hook} 🔥\n\n"
        f"Salva esse vídeo pra consultar depois e comenta aqui o que você achou!"
    )

    return DirectorResult(
        provider="local",
        summary=f"Direção automática pronta: {len(picks)} cena(s) de impacto + trilha {music_id} + SFX sincronizados.",
        music_id=music_id,
        sfx_enabled=True,
        scene_picks=picks,
        highlight_fixes=[],
        cover_ideas=cover_ideas,
        post_copy=PostCopyPack(hook_title=hook, description=desc, hashtags=tags),
    )


def run_ai_director(captions, preferred_provider: str = "auto") -> dict:
    """
    Run AI Creative Director with automatic priority & resilient fallback:
    Groq (Llama 3.3 70B) -> Gemini 2.5 Flash -> Local Editorial Heuristic.
    """
    if not captions:
        return _heuristic_director([]).model_dump()

    pref = (preferred_provider or "auto").strip().lower()
    groq_key = (os.environ.get("GROQ_API_KEY") or "").strip()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()

    order = []
    if pref == "gemini":
        order = [("gemini", gemini_key), ("groq", groq_key)]
    elif pref == "groq":
        order = [("groq", groq_key), ("gemini", gemini_key)]
    else:
        order = [("groq", groq_key), ("gemini", gemini_key)]

    for prov, key in order:
        if not key:
            continue
        try:
            if prov == "groq":
                return _run_groq_director(captions, key).model_dump()
            if prov == "gemini":
                return _run_gemini_director(captions, key).model_dump()
        except Exception as e:
            print(f"AI Director ({prov}) fallback:", e)

    return _heuristic_director(captions).model_dump()
