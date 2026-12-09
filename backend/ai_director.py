"""
AI Creative Director Engine (v47) for EU EDITO
==============================================
Video-Adaptive, Context-Aware Direction Engine:
- Reads the full transcript + timing cadence (WPM, sentence energy, topic domain, narrative structure)
  and sampled video lighting frames to tailor direction uniquely to EACH video (never a fixed cookie-cutter pattern).
- Semantic Highlight Intelligence:
  Decides per-caption whether emphasis requires 1 focal word, 2-4 compound words ("meu aplicativo",
  "faria diferente", "mais de R$ 10.000", "passo a passo"), or the entire short impact phrase,
  while preventing 1-word loose orphan support lines.
- Specialist Motion Pro & Scene Direction:
  Selects from all 16 Motion Pro (HyperFrames) scenes + P&B Black / P&B White / emotional scenes,
  populating transcript-faithful contextual copy (kicker, headline, subtext, compare_left, compare_right, step_items)
  with ZERO generic filler text.
- Providers: Gemini 2.5 Flash (Multimodal Vision + Text) -> Groq (Llama 3.3 70B) -> 100% Free Local Semantic Engine.
"""
import hashlib
import os
import re
import unicodedata
from pathlib import Path
from typing import List, Optional

import cv2
from pydantic import BaseModel, Field

VALID_SCENE_FX = {
    "contrast-flash",
    "contrast-white",
    "obsidian-gold",
    "crimson-alert",
    "emerald-win",
    "sapphire-tech",
    "violet-dream",
    "editorial-paper",
    "hf-money-odometer",
    "hf-growth-chart",
    "hf-kpi-ring",
    "hf-roi-multiplier",
    "hf-versus-split",
    "hf-myth-truth",
    "hf-timeline-steps",
    "hf-checklist-steps",
    "hf-search-spotlight",
    "hf-chat-notification",
    "hf-kinetic-shutters",
    "hf-quote-editorial",
    "hf-editorial-highlight",
    "hf-alert-pulse",
    "hf-focus-frame",
    "hf-launchpad-cta",
    "hf-stat-pills",
    "hf-browser-card",
    "hf-social-proof",
    "hf-breaking-ticker",
    "hf-price-anchor",
    "hf-audio-wave",
}

VALID_WORD_FX = {
    "underline",
    "underline-glow",
    "underline-double",
    "underline-wave",
    "top-bar-line",
    "pill",
    "strike",
    "circle",
    "circle-open",
    "circle-ring",
    "hand-circle",
    "hand-underline",
    "hand-mark",
    "box-draw",
    "brackets",
    "cam-frame",
    "glow-neon",
    "arrow-curved",
    "arrow-straight",
}

VALID_FILTERS = {"none", "clean", "cinema", "warm"}
VALID_STYLES = {
    "frosted-glass", "titanium-pro", "classic", "clean-9", "clean-11", "clean-15",
    "editorial-noir", "big-word", "editorial-serif", "layered-type", "pink-highlight",
    "editorial-motion", "clean-dynamic", "clean-12", "studio-pill-mono", "highlight-words",
    "anton-impact", "oswald-clean", "instrument-chic", "playfair-lux",
}


class ScenePick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card (never 0 when >=3 cards)")
    fx: str = Field(description="Scene or Motion Pro effect id")
    scope: str = Field(default="phrase", description="phrase or scene")
    span: int = Field(default=1, description="1 for phrase, 2 for scene")
    kicker: str = Field(default="", description="Short 1-3 word contextual tag from the actual video speech (NEVER generic 'DESTAQUE EM FOCO')")
    headline: str = Field(default="", description="Core spoken message/value for the motion graphic")
    subtext: str = Field(default="", description="Supporting spoken context")
    compare_left: str = Field(default="", description="Left/before/myth side from speech when using versus or myth-truth")
    compare_right: str = Field(default="", description="Right/after/truth side from speech when using versus or myth-truth")
    step_items: List[str] = Field(default_factory=list, description="2-3 short spoken items for timeline or checklist")
    pb_theme: str = Field(default="", description="'black' or 'white' preference for P&B scenes")
    reason: str = Field(default="", description="Short PT-BR reason tied to the transcript")


class WordFxPick(BaseModel):
    cap_idx: int = Field(description="0-based index of the caption card (not in scene_picks)")
    fx: str = Field(default="underline-glow", description="Vector word effect id")
    word_indices: List[int] = Field(default_factory=list, description="1 to 4 connected or key word indices in that caption")
    reason: str = Field(default="", description="Short PT-BR reason")


class HighlightRefinement(BaseModel):
    cap_idx: int
    main_indices: List[int] = Field(default_factory=list, description="1 word, 2-4 compound words, or all indices for full-phrase emphasis")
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
    video_theme: str = "dynamic"
    summary: str = ""
    recommended_style: str = ""
    recommended_finish: str = ""
    recommended_accent: str = ""
    recommended_filter: str = "none"
    recommended_anim_in: str = "pop"
    scene_picks: List[ScenePick] = Field(default_factory=list)
    word_fx_picks: List[WordFxPick] = Field(default_factory=list)
    highlight_fixes: List[HighlightRefinement] = Field(default_factory=list)
    cover_ideas: List[CoverConcept] = Field(default_factory=list)


def _norm(s: str) -> str:
    s_nfd = unicodedata.normalize("NFD", (s or "").lower())
    return re.sub(r"[^\w$%]", "", "".join(ch for ch in s_nfd if unicodedata.category(ch) != "Mn"))


_BARE_CONNECTORS = {
    "a", "o", "as", "os", "e", "ou", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "que", "se", "por", "para", "pra",
    "com", "um", "uma", "ao", "aos", "num", "numa",
}

_MODIFIER_PREFIXES = {
    "meu", "minha", "meus", "minhas", "seu", "sua", "seus", "suas", "nosso", "nossa",
    "esse", "essa", "este", "esta", "novo", "nova", "grande", "melhor", "pior", "maior",
    "menor", "unico", "unica", "primeiro", "primeira", "segundo", "segunda", "ultimo", "ultima",
    "muito", "mais", "menos", "nao", "nunca", "jamais", "sem", "zero", "todo", "toda", "todos", "todas",
    "cada", "qualquer", "proprio", "propria", "alta", "alto", " puro", "pura",
}

_COMPOUND_TAILS = {
    "diferente", "melhor", "agora", "hoje", "rapido", "facil", "certo", "errado",
    "junto", "juntos", "sozinho", "demais", "completo", "completa", "artificial", "digital",
    "sociais", "online", "gratis", "inteiro", "inteira", "valioso", "valiosa", "pratico", "pratica",
    "automatico", "automatica", "profissional", "real", "reais", "mil", "milhao", "milhoes", "cento",
}

_WEAK_SOLO = _BARE_CONNECTORS | {
    "eu", "tu", "ele", "ela", "nos", "eles", "elas", "voce", "voces",
    "esse", "essa", "esses", "essas", "este", "esta", "estes", "estas", "aquele", "aquela",
    "foi", "era", "sao", "vai", "vou", "tem", "ter", "ser", "estou",
    "fazer", "dizer", "falar", "coisa", "coisas", "algo",
    "aqui", "ali", "entao", "isso", "isto", "aquilo", "como", "quando", "onde", "porque",
}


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


def _compute_semantic_highlight_indices(toks: list[str], existing_main: list[int] | None = None) -> list[int]:
    """Choose 1 focal word, 2-4 semantic compound words, or the full short impact phrase — zero 1-word loose orphans."""
    n = len(toks)
    if n == 0:
        return []
    if n == 1:
        return [0]

    norms = [_norm(t) for t in toks]
    raw_str = " ".join(toks).strip()

    # Short 2-3 word standalone punchline / exclamation -> highlight the entire phrase!
    if n == 2:
        if norms[0] in _BARE_CONNECTORS and norms[1] not in _BARE_CONNECTORS:
            return [1]
        return [0, 1]

    if n == 3 and (raw_str.endswith(("!", "?")) or all(x not in _BARE_CONNECTORS for x in norms)):
        if sum(1 for x in norms if x not in _WEAK_SOLO) >= 2 and len(raw_str) <= 22:
            return [0, 1, 2]

    # Numeric / money / percentage / multiplier compound span
    num_hits = [
        i for i, x in enumerate(norms)
        if any(ch.isdigit() for ch in x) or x in {"mil", "milhao", "milhoes", "reais", "real", "r$", "%", "cento", "dobro", "triplo", "vezes"}
    ]
    if num_hits:
        lo, hi = min(num_hits), max(num_hits)
        if lo > 0 and norms[lo - 1] in {"mais", "menos", "quase", "ate", "apenas", "so", "zero"}:
            lo -= 1
        elif lo > 1 and norms[lo - 1] == "de" and norms[lo - 2] in {"mais", "menos", "cerca", "acima"}:
            lo -= 2
        if hi + 1 < n and norms[hi + 1] in {"reais", "real", "vezes", "dias", "meses", "anos", "horas", "clientes", "vendas"}:
            hi += 1
        span = list(range(lo, hi + 1))
        # Anti-orphan check on remaining support sides
        if lo == 1 and (n - 1 - hi) >= 2:
            lo = 0
        elif (n - 1 - hi) == 1 and lo >= 2:
            hi = n - 1
        elif lo == 1 and (n - 1 - hi) == 0 and len(span) >= 3:
            lo = 2 if norms[1] not in _BARE_CONNECTORS else 0
            while lo < hi and norms[lo] in _BARE_CONNECTORS:
                lo += 1
        return list(range(lo, hi + 1))

    # Score candidate single words and 2-3 word semantic compounds
    def _tok_sc(idx: int) -> float:
        w = norms[idx]
        if not w or w in _BARE_CONNECTORS:
            return -8.0
        sc = min(10.0, len(w) * 0.9)
        if w in _WEAK_SOLO:
            sc -= 5.0
        if idx == n - 1:
            sc += 2.2
        elif idx == 0 and n >= 3:
            sc += 1.0
        return sc

    best_span = [n - 1]
    best_score = -1e9

    for lo in range(n):
        for hi in range(lo, min(n, lo + 3)):
            ln = hi - lo + 1
            n_bef = lo
            n_aft = n - 1 - hi
            # Strictly forbid 1-word loose support orphans!
            if n_bef == 1 or n_aft == 1:
                continue
            # Also avoid splitting into both before>=2 and after>=2 unless the middle word/compound is genuinely strong
            both_sides_pen = -1.1 if (n_bef >= 2 and n_aft >= 2) else 0.0
            if norms[lo] in _BARE_CONNECTORS or norms[hi] in _BARE_CONNECTORS:
                if not (ln == 3 and norms[lo + 1] == "de" and norms[lo] not in _BARE_CONNECTORS and norms[hi] not in _BARE_CONNECTORS):
                    continue

            if ln == 1:
                sc = _tok_sc(lo) + both_sides_pen
            elif ln == 2:
                w0, w1 = norms[lo], norms[hi]
                pair_bonus = 0.0
                if w0 in _MODIFIER_PREFIXES and w1 not in _WEAK_SOLO:
                    pair_bonus = 4.6  # e.g., "meu aplicativo", "esse segredo", "nao funciona"
                elif w0 not in _WEAK_SOLO and w1 in _COMPOUND_TAILS:
                    pair_bonus = 4.8  # e.g., "faria diferente", "inteligencia artificial", "redes sociais"
                elif w0 not in _WEAK_SOLO and w1 not in _WEAK_SOLO:
                    pair_bonus = 1.8
                else:
                    continue
                sc = (_tok_sc(lo) + _tok_sc(hi)) * 0.62 + pair_bonus + both_sides_pen
            else:  # ln == 3
                w0, wm, w2 = norms[lo], norms[lo + 1], norms[hi]
                if wm in {"de", "do", "da", "a", "por", "em", "sem"} and w0 not in _WEAK_SOLO and w2 not in _WEAK_SOLO:
                    sc = (_tok_sc(lo) + _tok_sc(hi)) * 0.60 + 5.2 + both_sides_pen  # e.g. "passo a passo", "falta de foco"
                elif w0 in {"nao", "nunca", "pare", "como"} and w2 not in _WEAK_SOLO:
                    sc = (_tok_sc(lo + 1) + _tok_sc(hi)) * 0.58 + 4.0 + both_sides_pen
                elif n == 3:
                    sc = sum(_tok_sc(k) for k in range(3)) * 0.45
                else:
                    continue

            if existing_main and set(range(lo, hi + 1)) == set(existing_main):
                sc += 0.6
            if sc > best_score:
                best_score = sc
                best_span = list(range(lo, hi + 1))

    return best_span


def _profile_video_semantics(active_caps: list[tuple[int, dict]], profile: str) -> dict:
    """Inspect full transcript content, cadence (WPM), and structure so direction adapts to THIS video."""
    full_txt = " ".join(str(c.get("text") or "") for _, c in active_caps)
    low = "".join(ch for ch in unicodedata.normalize("NFD", full_txt.lower()) if unicodedata.category(ch) != "Mn")
    words_all = low.split()
    total_words = max(1, len(words_all))
    t0 = float(active_caps[0][1].get("s", 0.0)) if active_caps else 0.0
    t1 = float(active_caps[-1][1].get("e", t0 + 1.0)) if active_caps else 1.0
    dur = max(1.0, t1 - t0)
    wpm = (total_words / dur) * 60.0

    # Content domain signals
    s_money = sum(1 for k in ("r$", "reais", "mil", "milhao", "fatur", "lucro", "venda", "renda", "dinheiro", "preco", "caixa", "roi") if k in low) + len(re.findall(r"\b\d+\b", low))
    s_tech = sum(1 for k in ("aplicativo", "app", "ia", "inteligencia", "sistema", "ferramenta", "software", "plataforma", "teste", "gravando", "tela", "clique", "automat") if k in low)
    s_compare = sum(1 for k in ("diferente", "maioria", "comum", "verdade", "mito", "mentira", "antes", "depois", "errado", "certo", "compar") if k in low)
    s_steps = sum(1 for k in ("passo", "primeiro", "segundo", "terceiro", "etapa", "metodo", "como", "regra", "checklist", "lista") if k in low)
    s_alert = sum(1 for k in ("erro", "cuidado", "pare", "nunca", "jamais", "perigo", "problema", "atencao", "segredo") if k in low)

    scores = {
        "finance": s_money * 1.35,
        "tech_product": s_tech * 1.30,
        "comparison": s_compare * 1.25,
        "tutorial_steps": s_steps * 1.25,
        "urgent_hook": s_alert * 1.25,
    }
    top_theme, top_val = max(scores.items(), key=lambda kv: kv[1])
    if top_val < 1.2:
        top_theme = "narrative" if profile == "storytelling" else ("authority" if profile == "editorial" else "dynamic")

    # Deterministic per-video variation seed from transcript hash so different videos get genuinely distinct aesthetics
    digest = int(hashlib.md5(low.encode("utf-8")).hexdigest()[:6], 16)

    if profile == "editorial":
        styles_by_theme = {
            "finance": [("titanium-pro", "balanced", "#FFFFFF", "scale-in"), ("layered-type", "balanced", "#FFD66C", "blur-fade")],
            "tech_product": [("frosted-glass", "glass", "#FFFFFF", "blur-fade"), ("clean-dynamic", "balanced", "#FFFFFF", "slide-up")],
            "comparison": [("studio-pill-mono", "balanced", "#FFFFFF", "scale-in"), ("editorial-noir", "balanced", "#FFFFFF", "blur-fade")],
            "tutorial_steps": [("clean-15", "glass", "#FFFFFF", "slide-up"), ("titanium-pro", "balanced", "#FFFFFF", "scale-in")],
            "urgent_hook": [("classic", "balanced", "#FFFFFF", "scale-in"), ("studio-pill-mono", "balanced", "#FFFFFF", "pop")],
            "authority": [("editorial-noir", "balanced", "#FFFFFF", "blur-fade"), ("clean-11", "glass", "#FFFFFF", "blur-fade")],
            "narrative": [("instrument-chic", "balanced", "#FFFFFF", "blur-fade"), ("playfair-lux", "balanced", "#FDE047", "scale-in")],
            "dynamic": [("frosted-glass", "glass", "#FFFFFF", "blur-fade"), ("titanium-pro", "balanced", "#FFFFFF", "scale-in")],
        }
    elif profile == "storytelling":
        styles_by_theme = {
            "finance": [("clean-11", "balanced", "#FFD66C", "blur-fade"), ("editorial-noir", "balanced", "#FFFFFF", "fade-in")],
            "tech_product": [("frosted-glass", "glass", "#FFFFFF", "blur-fade"), ("clean-9", "balanced", "#FFFFFF", "fade-in")],
            "comparison": [("editorial-noir", "balanced", "#FFFFFF", "blur-fade"), ("clean", "balanced", "#FFFFFF", "slide-up")],
            "tutorial_steps": [("clean-15", "balanced", "#FFFFFF", "slide-up"), ("frosted-glass", "glass", "#FFFFFF", "blur-fade")],
            "urgent_hook": [("editorial-motion", "balanced", "#FFFFFF", "blur-fade"), ("classic", "balanced", "#FFFFFF", "slide-up")],
            "authority": [("editorial-noir", "balanced", "#FFFFFF", "blur-fade"), ("instrument-chic", "balanced", "#FFFFFF", "slide-up")],
            "narrative": [("editorial-noir", "balanced", "#FFFFFF", "blur-fade"), ("clean-11", "balanced", "#FFFFFF", "fade-in")],
            "dynamic": [("frosted-glass", "glass", "#FFFFFF", "blur-fade"), ("editorial-noir", "balanced", "#FFFFFF", "blur-fade")],
        }
    else:  # viral
        fast_anim = "pop" if wpm >= 145 else ("bounce" if wpm >= 120 else "scale-in")
        styles_by_theme = {
            "finance": [("highlight-words", "balanced", "#22C55E", fast_anim), ("titanium-pro", "glass", "#FACC15", fast_anim)],
            "tech_product": [("frosted-glass", "glass", "#FFFFFF", "slide-up"), ("titanium-pro", "balanced", "#38BDF8", fast_anim)],
            "comparison": [("studio-pill-mono", "balanced", "#FFFFFF", fast_anim), ("classic", "balanced", "#FACC15", fast_anim)],
            "tutorial_steps": [("clean-dynamic", "glass", "#FFFFFF", "slide-up"), ("titanium-pro", "balanced", "#22C55E", fast_anim)],
            "urgent_hook": [("anton-impact", "balanced", "#FACC15", "pop"), ("studio-pill-mono", "balanced", "#FFFFFF", "pop")],
            "authority": [("titanium-pro", "glass", "#FFFFFF", "scale-in"), ("frosted-glass", "glass", "#FFFFFF", "blur-fade")],
            "narrative": [("frosted-glass", "glass", "#FFFFFF", "slide-up"), ("editorial-motion", "balanced", "#FFFFFF", "blur-fade")],
            "dynamic": [("frosted-glass", "glass", "#FFFFFF", fast_anim), ("studio-pill-mono", "balanced", "#FFFFFF", fast_anim)],
        }

    opts = styles_by_theme.get(top_theme, styles_by_theme["dynamic"])
    rec_style, rec_finish, rec_accent, rec_anim = opts[digest % len(opts)]
    return {
        "theme": top_theme,
        "wpm": round(wpm, 1),
        "digest": digest,
        "recommended_style": rec_style,
        "recommended_finish": rec_finish,
        "recommended_accent": rec_accent,
        "recommended_anim_in": rec_anim,
    }


def _match_specialist_scene_for_caption(cap: dict, prev_txt: str, next_txt: str, theme_info: dict, profile: str) -> tuple[float, str, dict, str]:
    """Score a caption and pick the most semantically accurate scene + real transcript-derived copy."""
    raw = str(cap.get("text") or "").replace("|", " ").replace("\n", " ").strip()
    toks = raw.split()
    low = "".join(ch for ch in unicodedata.normalize("NFD", raw.lower()) if unicodedata.category(ch) != "Mn")
    norms = [_norm(t) for t in toks]
    m_idxs = _compute_semantic_highlight_indices(toks, cap.get("main_indices"))
    hero_txt = " ".join(toks[i] for i in m_idxs if 0 <= i < len(toks)).strip() or raw
    lo_i = min(m_idxs) if m_idxs else 0
    hi_i = max(m_idxs) if m_idxs else max(0, len(toks) - 1)
    bef_txt = " ".join(toks[:lo_i]).strip(" ,.;:-")
    aft_txt = " ".join(toks[hi_i + 1 :]).strip(" ,.;:-")

    meta = {
        "kicker": (bef_txt.upper()[:28] if (bef_txt and len(bef_txt) <= 26) else hero_txt.upper()[:26]),
        "headline": hero_txt[:46],
        "subtext": (aft_txt[:48] if aft_txt else (bef_txt[:48] if bef_txt else "")),
        "compare_left": "",
        "compare_right": "",
        "step_items": [],
        "pb_theme": "",
    }

    has_digit = bool(re.search(r"\d", low)) or any(x in norms for x in ("dez", "vinte", "trinta", "cinquenta", "cem", "mil", "milhao", "milhoes", "dobro", "triplo"))
    has_pct = ("%" in raw) or ("por cento" in low) or ("taxa" in low)
    has_mult = any(x in norms for x in ("dobro", "triplo", "vezes", "10x", "5x", "3x", "2x", "escala", "escalar", "multiplicar"))
    has_money = any(k in low for k in ("r$", "reais", "real", "fatur", "lucro", "renda", "venda", "dinheiro", "preco", "caixa"))
    has_cta = any(k in low for k in ("clique", "clica", "comente", "comenta", "baixe", "acesse", "link", "comece", "testar", "teste agora", "inscreva"))
    has_chat = any(k in low for k in ("dizer", "disse", "falou", "mensagem", "cliente", "comentou", "pergunt", "mandou", "aviso", "resposta"))
    has_myth = any(k in low for k in ("mito", "mentira", "acham", "errado", "engan", "nao funciona", "pare de"))
    has_vs = any(k in low for k in ("diferente", "maioria", "enquanto", "antes", "depois", "comum", "contra", "compar"))
    has_steps = any(k in low for k in ("primeiro", "segundo", "terceiro", "passo", "etapa", "fase", "sequencia", "caminho"))
    has_check = any(k in low for k in ("funciona", "pronto", "validado", "certo", "regra", "simples", "pratica", "garant"))
    has_tech = any(k in low for k in ("aplicativo", "app", "sistema", "ferramenta", "ia", "inteligencia", "busca", "pesquis", "algoritmo", "tela", "video"))
    has_alert = any(k in low for k in ("erro", "perigo", "cuidado", "jamais", "nunca", "problema", "atencao", "urgente", "grave"))
    has_quote = any(k in low for k in ("segredo", "verdade", "principio", "regra de ouro", "licao", "historia", "visao"))

    if has_pct and has_digit:
        return 6.2, "hf-kpi-ring", meta, f"Medidor circular para '{hero_txt}'"
    if has_money or (has_digit and not has_mult and not has_steps):
        return 6.4, "hf-money-odometer", meta, f"Odômetro animado sincronizado a '{hero_txt}'"
    if has_mult:
        return 5.9, "hf-roi-multiplier", meta, f"Multiplicador visual destacando '{hero_txt}'"
    if has_myth:
        meta["compare_left"] = (bef_txt or prev_txt or "O erro comum")[:36]
        meta["compare_right"] = (hero_txt + (" " + aft_txt if aft_txt else ""))[:36]
        return 5.8, "hf-myth-truth", meta, f"Mito × Verdade sobre '{hero_txt}'"
    if has_vs:
        meta["compare_left"] = (bef_txt or prev_txt or "Abordagem comum")[:36]
        meta["compare_right"] = (hero_txt + (" " + aft_txt if aft_txt else ""))[:36]
        return 5.7, "hf-versus-split", meta, f"Comparativo direto destacando '{hero_txt}'"
    if has_alert:
        return 5.6, "hf-alert-pulse", meta, f"Alerta crítico em '{hero_txt}'"
    if has_cta:
        meta["headline"] = hero_txt[:32]
        return 5.5, "hf-launchpad-cta", meta, f"Chamada de ação interativa para '{hero_txt}'"
    if has_steps:
        items = [p.strip() for p in re.split(r"[,;]+|\be\b", raw) if p.strip()]
        if len(items) < 2 and next_txt:
            items = [raw[:32], next_txt[:32]]
        meta["step_items"] = items[:3]
        fx_st = "hf-stat-pills" if (theme_info["digest"] % 3 == 0) else "hf-timeline-steps"
        return 5.4, fx_st, meta, f"Etapas/Métricas estruturadas em '{hero_txt}'"
    if any(k in low for k in ("cliente", "clientes", "avaliacao", "depoimento", "prova", "aprovado", "estrelas", "elogio")):
        return 5.5, "hf-social-proof", meta, f"Prova social 5★ para '{hero_txt}'"
    if any(k in low for k in ("preco", "oferta", "desconto", "barato", "caro", "custa", "investimento", "gratuito", "gratis")):
        return 5.4, "hf-price-anchor", meta, f"Âncora de valor para '{hero_txt}'"
    if any(k in low for k in ("novidade", "atualizacao", "urgente", "acabou", "lancamento", "mudou", "aviso")):
        return 5.3, "hf-breaking-ticker", meta, f"Destaque editorial de novidade em '{hero_txt}'"
    if has_tech:
        if any(k in low for k in ("site", "pagina", "plataforma", "aplicativo", "app", "navegador", "sistema", "link")):
            fx_t = "hf-browser-card" if (theme_info["digest"] % 2 == 1) else "hf-search-spotlight"
        else:
            fx_t = "hf-focus-frame"
        return 5.3, fx_t, meta, f"Cena de produto/interface para '{hero_txt}'"
    if any(k in low for k in ("falar", "dizer", "ouvir", "voz", "podcast", "audio", "escuta", "presta")):
        return 5.0, "hf-audio-wave", meta, f"Frequência de estúdio para '{hero_txt}'"
    if has_chat:
        return 5.1, "hf-chat-notification", meta, f"Notificação viva destacando '{hero_txt}'"
    if has_check:
        return 5.0, "hf-checklist-steps", meta, f"Checklist verificada em '{hero_txt}'"
    if any(k in low for k in ("crescer", "crescimento", "evolucao", "resultado", "subir", "alta", "melhor")):
        return 5.2, "hf-growth-chart", meta, f"Gráfico de alta para '{hero_txt}'"
    if has_quote:
        fx_q = "hf-quote-editorial" if profile in ("editorial", "storytelling") else "hf-editorial-highlight"
        return 4.9, fx_q, meta, f"Destaque editorial em '{hero_txt}'"

    # Narrative climax fallback: vary cleanly between Kinetic Shutters, P&B Black, and P&B White based on video profile
    if profile == "editorial":
        meta["pb_theme"] = "white"
        return 4.2, "contrast-white", meta, f"Cena P&B Branca limpa em '{hero_txt}'"
    if theme_info["digest"] % 3 == 0:
        return 4.4, "hf-kinetic-shutters", meta, f"Tipografia cinética para '{hero_txt}'"
    pb_fx = "contrast-white" if (theme_info["digest"] % 2 == 1) else "contrast-flash"
    meta["pb_theme"] = "white" if pb_fx == "contrast-white" else "black"
    return 4.3, pb_fx, meta, f"Cena P&B em '{hero_txt}'"


_SYSTEM_PROMPT = """Você é o Diretor Criativo Sênior de Reels, TikTok e Shorts do estúdio EU EDITO (Brasil).
Sua missão NÃO é aplicar uma fórmula repetida: você deve LER E ENTENDER a transcrição real deste vídeo específico, o ritmo da fala, o tema e o sentido de cada frase para dirigir:
1. ESTILO E MOOD DO VÍDEO (recommended_style, recommended_finish, recommended_accent, recommended_anim_in):
   - Escolha o modelo que combina com o conteúdo deste vídeo entre: frosted-glass, titanium-pro, classic, clean-9, clean-11, clean-15, editorial-noir, big-word, editorial-serif, layered-type, studio-pill-mono, highlight-words, clean-dynamic, anton-impact, oswald-clean, instrument-chic, playfair-lux.
   - recommended_finish: 'glass' (vidro fosco translúcido), 'balanced' (sombra suave natural), 'crisp' (placa nítida), ou 'neon'.
2. DESTAQUE INTELIGENTE DE PALAVRAS EM TODAS AS FRASES (highlight_fixes):
   - Analise CADA frase (cap_idx) e escolha `main_indices`:
     * Se uma palavra sozinha perde força sem a parceira, destaque as 2 a 4 palavras compostas juntas! Ex.: "meu aplicativo", "faria diferente", "mais de R$ 10.000", "inteligência artificial", "passo a passo", "não funciona".
     * Se a frase for curta (2 a 3 palavras) e inteira de impacto ("Isso muda tudo!", "Presta atenção nisso"), destaque TODAS as palavras da frase!
     * Se apenas 1 palavra for o núcleo forte e o resto tiver 2+ palavras de apoio, destaque só essa 1 palavra.
     * REGRA DE OURO DE LINHAS: NUNCA deixe 1 única palavra solta não-destacada antes ou depois do destaque (ex.: em frase de 3 palavras, nunca destaque só a palavra do meio deixando 1 palavra solta antes e 1 depois).
3. CENAS & MOTION PRO CONTEXTUAIS (scene_picks):
   - NUNCA coloque cena em cap_idx=0 quando houver 3+ falas, e NUNCA cole duas cenas seguidas.
   - Escolha entre as 16 cenas Motion Pro ('hf-*') e cenas P&B ('contrast-flash' = fundo todo preto, 'contrast-white' = fundo todo branco) conforme o que está sendo dito NAQUELA FRASE:
     * hf-money-odometer (valores/R$/metas), hf-kpi-ring (%/taxas), hf-roi-multiplier (multiplicação/escala 2x/10x), hf-growth-chart (crescimento/resultados),
     * hf-versus-split (comparação comum vs diferencial), hf-myth-truth (mito/erro riscado vs verdade),
     * hf-timeline-steps (etapas 01->02->03), hf-checklist-steps (checklist validada),
     * hf-search-spotlight (busca/app/ferramenta), hf-focus-frame (mira/foco técnico),
     * hf-chat-notification (mensagem/fala/cliente), hf-launchpad-cta (chamada de ação/clique),
     * hf-kinetic-shutters (pôster tipográfico de impacto), hf-quote-editorial (citação de autoridade), hf-editorial-highlight (grifo de revista), hf-alert-pulse (alerta/erro crítico),
     * contrast-flash (Cena P&B toda preta), contrast-white (Cena P&B toda branca).
   - PROIBIDO texto genérico como "DESTAQUE EM FOCO"! Preencha `kicker`, `headline`, `subtext` (e `compare_left`/`compare_right` ou `step_items` quando aplicável) com palavras REAIS extraídas do contexto da fala!
4. EFEITOS GRÁFICOS NAS PALAVRAS ENTRE CENAS (word_fx_picks):
   - Varie os traços de acordo com a intenção da palavra (underline-glow, hand-circle, pill, strike, box-draw, cam-frame, hand-mark, underline-wave, brackets, arrow-curved) sem repetir sempre o mesmo.

Responda EXCLUSIVAMENTE em JSON válido seguindo o schema DirectorResult."""


def _build_user_prompt(captions, profile: str, theme_info: dict) -> str:
    lines = []
    for i, c in enumerate(captions):
        if c.get("cut"):
            continue
        txt = str(c.get("text") or "").replace("|", " ").replace("\n", " ").strip()
        toks = txt.split()
        indexed = " ".join(f"[{wi}]{w}" for wi, w in enumerate(toks))
        lines.append(f"cap_idx={i} ({float(c.get('s', 0)):.1f}s-{float(c.get('e', 0)):.1f}s): {indexed}")
    return (
        f"PERFIL DE DIREÇÃO: {profile} | TEMA DETECTADO: {theme_info['theme']} | RITMO: {theme_info['wpm']} palavras/min\n\n"
        f"TRANSCRIÇÃO COMPLETA DO VÍDEO:\n" + "\n".join(lines)
    )


def _sanitize_kicker(k: str, fallback: str) -> str:
    bad = {"destaque em foco", "destaque", "em foco", "motion pro", "cena", "efeito", "texto"}
    clean = (k or "").strip()
    if not clean or clean.lower() in bad:
        return fallback[:30]
    return clean[:30]


def _validate_and_clean(raw: DirectorResult, captions, provider_name: str, profile: str, default_filter: str) -> DirectorResult:
    n = len(captions)
    fallback = _heuristic_director(captions, profile=profile, default_filter=default_filter)

    raw.provider = provider_name
    raw.direction_profile = profile
    raw.video_theme = raw.video_theme or fallback.video_theme
    if raw.recommended_filter not in VALID_FILTERS:
        raw.recommended_filter = default_filter
    if raw.recommended_style not in VALID_STYLES:
        raw.recommended_style = fallback.recommended_style
    if raw.recommended_finish not in ("glass", "balanced", "crisp", "neon"):
        raw.recommended_finish = fallback.recommended_finish
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", (raw.recommended_accent or "").strip()):
        raw.recommended_accent = fallback.recommended_accent
    if raw.recommended_anim_in not in ("pop", "bounce", "blur-fade", "slide-up", "scale-in", "fade-in"):
        raw.recommended_anim_in = fallback.recommended_anim_in

    # Build semantic anti-orphan highlights for EVERY caption, honoring valid LLM picks when orphan-free
    fb_hl_map = {hf.cap_idx: hf.main_indices for hf in fallback.highlight_fixes}
    llm_hl_map = {}
    corr_map = {}
    for hf in raw.highlight_fixes:
        if not (0 <= hf.cap_idx < n) or captions[hf.cap_idx].get("cut"):
            continue
        orig_toks = str(captions[hf.cap_idx].get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not orig_toks:
            continue
        if hf.corrected_text and len(hf.corrected_text.strip().split()) == len(orig_toks):
            corr_map[hf.cap_idx] = hf.corrected_text.strip()
        valid_m = sorted(set(int(i) for i in (hf.main_indices or []) if 0 <= int(i) < len(orig_toks)))
        if valid_m:
            # Verify LLM highlight leaves zero 1-word loose support lines
            lo_m, hi_m = valid_m[0], valid_m[-1]
            is_contig = (hi_m - lo_m + 1 == len(valid_m))
            n_t = len(orig_toks)
            if is_contig and lo_m != 1 and (n_t - 1 - hi_m) != 1:
                llm_hl_map[hf.cap_idx] = valid_m

    merged_fixes = []
    for idx_c, cap in enumerate(captions):
        if cap.get("cut"):
            continue
        toks_c = str(cap.get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not toks_c:
            continue
        chosen_m = llm_hl_map.get(idx_c) or fb_hl_map.get(idx_c) or _compute_semantic_highlight_indices(toks_c)
        merged_fixes.append(HighlightRefinement(
            cap_idx=idx_c,
            main_indices=chosen_m,
            corrected_text=corr_map.get(idx_c),
        ))
    raw.highlight_fixes = merged_fixes
    hl_lookup = {hf.cap_idx: hf.main_indices for hf in merged_fixes}

    active_cnt = sum(1 for c in captions if not c.get("cut") and (c.get("text") or "").strip())
    # Editorial restrained density: keep the video dynamic & memorable without overcrowding effects
    if active_cnt <= 5:
        max_scenes = 1
    elif active_cnt <= 9:
        max_scenes = 2 if profile == "viral" else 1
    elif active_cnt <= 15:
        max_scenes = 3 if profile == "viral" else 2
    else:
        max_scenes = 3 if profile in ("viral", "editorial") else 2
    scene_min_gap = 2 if active_cnt >= 7 else 1
    fb_scene_by_idx = {sp.cap_idx: sp for sp in fallback.scene_picks}
    clean_picks = []
    used_idxs = set()
    for p in raw.scene_picks:
        if not (0 <= p.cap_idx < n) or captions[p.cap_idx].get("cut"):
            continue
        if p.cap_idx == 0 and active_cnt >= 3:
            continue
        if p.fx not in VALID_SCENE_FX:
            p.fx = fb_scene_by_idx.get(p.cap_idx, ScenePick(cap_idx=p.cap_idx, fx="contrast-flash")).fx
        if any(abs(p.cap_idx - u) <= scene_min_gap for u in used_idxs):
            continue
        toks = str(captions[p.cap_idx].get("text") or "").replace("|", " ").replace("\n", " ").split()
        m_i = hl_lookup.get(p.cap_idx) or [0]
        hero_s = " ".join(toks[i] for i in m_i if 0 <= i < len(toks)).strip() or " ".join(toks)
        p.kicker = _sanitize_kicker(p.kicker, hero_s.upper())
        p.headline = (p.headline or hero_s)[:48]
        p.subtext = (p.subtext or "")[:52]
        if p.fx == "contrast-white":
            p.pb_theme = "white"
        elif p.fx == "contrast-flash":
            p.pb_theme = "white" if p.pb_theme == "white" else "black"
            if p.pb_theme == "white":
                p.fx = "contrast-white"
        p.scope = "scene" if p.scope == "scene" else "phrase"
        p.span = 2 if (p.scope == "scene" and p.cap_idx + 1 < n) else 1
        clean_picks.append(p)
        used_idxs.add(p.cap_idx)
        if p.span == 2:
            used_idxs.add(p.cap_idx + 1)
        if len(clean_picks) >= max_scenes:
            break

    if not clean_picks and fallback.scene_picks:
        clean_picks = fallback.scene_picks[:max_scenes]
        used_idxs = {p.cap_idx for p in clean_picks}
    raw.scene_picks = clean_picks
    scene_idxs = set(used_idxs)

    clean_wfx = []
    used_wfx = set()
    if active_cnt <= 6:
        max_wfx = 1
    elif active_cnt <= 12:
        max_wfx = 2
    else:
        max_wfx = 3 if profile == "viral" else 2
    for wf in raw.word_fx_picks:
        if not (0 <= wf.cap_idx < n) or captions[wf.cap_idx].get("cut"):
            continue
        if wf.cap_idx in scene_idxs or wf.cap_idx in used_wfx:
            continue
        if active_cnt >= 6 and any(abs(wf.cap_idx - u) <= 1 for u in used_wfx):
            continue
        if wf.fx not in VALID_WORD_FX:
            wf.fx = "underline-glow"
        toks = str(captions[wf.cap_idx].get("text") or "").replace("|", " ").replace("\n", " ").split()
        valid_wi = [int(i) for i in (wf.word_indices or []) if 0 <= int(i) < len(toks)][:4]
        if not valid_wi and toks:
            valid_wi = hl_lookup.get(wf.cap_idx) or [len(toks) - 1]
        if valid_wi:
            wf.word_indices = valid_wi
            clean_wfx.append(wf)
            used_wfx.add(wf.cap_idx)
        if len(clean_wfx) >= max_wfx:
            break
    if not clean_wfx and fallback.word_fx_picks:
        clean_wfx = [w for w in fallback.word_fx_picks if w.cap_idx not in scene_idxs][:max_wfx]
    raw.word_fx_picks = clean_wfx

    by_tpl = {ci.template_id: ci for ci in raw.cover_ideas if ci.template_id in ("model-1", "model-2", "model-3")}
    for fb_c in fallback.cover_ideas:
        if fb_c.template_id not in by_tpl:
            by_tpl[fb_c.template_id] = fb_c
    raw.cover_ideas = [by_tpl["model-1"], by_tpl["model-2"], by_tpl["model-3"]]
    return raw


def _run_groq_director(captions, api_key: str, profile: str, default_filter: str, theme_info: dict) -> DirectorResult:
    from groq import Groq

    client = Groq(api_key=api_key)
    resp = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0.38,
        max_tokens=1900,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(captions, profile, theme_info)},
        ],
    )
    txt = resp.choices[0].message.content or "{}"
    parsed = DirectorResult.model_validate_json(txt)
    return _validate_and_clean(parsed, captions, "groq", profile, default_filter)


def _run_gemini_director(captions, api_key: str, profile: str, default_filter: str, frames_jpg: list[bytes], theme_info: dict) -> DirectorResult:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    contents = []
    for jb in frames_jpg[:3]:
        contents.append(types.Part.from_bytes(data=jb, mime_type="image/jpeg"))
    contents.append(_build_user_prompt(captions, profile, theme_info))

    resp = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_PROMPT,
            temperature=0.38,
            response_mime_type="application/json",
            response_schema=DirectorResult,
        ),
    )
    parsed = DirectorResult.model_validate_json(resp.text or "{}")
    return _validate_and_clean(parsed, captions, "gemini", profile, default_filter)


def _heuristic_director(captions, profile: str = "viral", default_filter: str = "none") -> DirectorResult:
    """100% free local video-adaptive semantic & visual effects director."""
    prof = profile if profile in ("viral", "editorial", "storytelling") else "viral"
    active = [(i, c) for i, c in enumerate(captions) if not c.get("cut") and (c.get("text") or "").strip()]
    if not active:
        return DirectorResult(provider="local", direction_profile=prof, recommended_filter=default_filter)

    theme_info = _profile_video_semantics(active, prof)
    full_text = " ".join(str(c.get("text") or "") for _, c in active)

    # 1) Semantic compound / full-phrase highlight refinement for EVERY caption in the video
    highlight_fixes: List[HighlightRefinement] = []
    hl_by_idx = {}
    for idx, c in active:
        toks = str(c.get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not toks:
            continue
        m_span = _compute_semantic_highlight_indices(toks, c.get("main_indices"))
        hl_by_idx[idx] = m_span
        highlight_fixes.append(HighlightRefinement(cap_idx=idx, main_indices=m_span))

    # 2) Specialist Motion Pro & Scene selection adapted to each phrase's actual meaning (diverse, never repetitive)
    scored = []
    for pos_i, (idx, c) in enumerate(active):
        if pos_i == 0 and len(active) >= 3:
            continue
        prev_txt = str(active[pos_i - 1][1].get("text") or "") if pos_i > 0 else ""
        next_txt = str(active[pos_i + 1][1].get("text") or "") if pos_i + 1 < len(active) else ""
        sc, fx, meta, reason = _match_specialist_scene_for_caption(c, prev_txt, next_txt, theme_info, prof)
        if 0 < pos_i < len(active) - 1:
            sc += 0.5
        sc += min(1.4, len(str(c.get("text") or "").split()) * 0.18)
        scored.append((sc, idx, fx, meta, reason))

    scored.sort(key=lambda x: x[0], reverse=True)
    if len(active) <= 5:
        want_scenes = 1 if scored else 0
    elif len(active) <= 9:
        want_scenes = 2 if prof == "viral" else 1
    elif len(active) <= 15:
        want_scenes = 3 if prof == "viral" else 2
    else:
        want_scenes = 3 if prof in ("viral", "editorial") else 2
    scene_gap_h = 2 if len(active) >= 7 else 1
    picks: List[ScenePick] = []
    scene_used = set()
    fx_used = set()
    for sc, idx, fx, meta, reason in scored:
        if any(abs(idx - u) <= scene_gap_h for u in scene_used):
            continue
        chosen_fx = fx
        # Avoid repeating the exact same Motion scene twice in the same short video
        if chosen_fx in fx_used:
            alt_pool = {
                "hf-search-spotlight": "hf-focus-frame",
                "hf-focus-frame": "hf-kinetic-shutters",
                "hf-money-odometer": "hf-growth-chart",
                "hf-growth-chart": "hf-roi-multiplier",
                "hf-checklist-steps": "hf-timeline-steps",
                "contrast-flash": "hf-kinetic-shutters",
                "contrast-white": "hf-quote-editorial",
            }
            chosen_fx = alt_pool.get(chosen_fx, chosen_fx)
        picks.append(ScenePick(
            cap_idx=idx,
            fx=chosen_fx,
            scope="phrase",
            span=1,
            kicker=meta["kicker"],
            headline=meta["headline"],
            subtext=meta["subtext"],
            compare_left=meta["compare_left"],
            compare_right=meta["compare_right"],
            step_items=meta["step_items"],
            pb_theme=meta["pb_theme"],
            reason=reason,
        ))
        scene_used.add(idx)
        fx_used.add(chosen_fx)
        if len(picks) >= want_scenes:
            break
    picks.sort(key=lambda p: p.cap_idx)

    # 3) Context-matched vector word FX on key phrases between scenes (restrained, breathable pacing)
    if len(active) <= 6:
        want_wfx = 1
    elif len(active) <= 12:
        want_wfx = 2
    else:
        want_wfx = 3 if prof == "viral" else 2
    word_fx_picks: List[WordFxPick] = []
    used_wfx_kinds = []
    for pos_i, (idx, c) in enumerate(active):
        if len(word_fx_picks) >= want_wfx:
            break
        if idx in scene_used:
            continue
        if len(active) >= 6 and any(abs(idx - wf.cap_idx) <= 1 for wf in word_fx_picks):
            continue
        toks = str(c.get("text") or "").replace("|", " ").replace("\n", " ").split()
        if not toks:
            continue
        m_span = hl_by_idx.get(idx) or _compute_semantic_highlight_indices(toks)
        span_txt = " ".join(toks[i] for i in m_span if 0 <= i < len(toks))
        low_span = _norm(span_txt)

        if any(k in low_span for k in ("erro", "errado", "nao", "nunca", "mito", "antigo")):
            cand_fx = "strike"
        elif any(k in low_span for k in ("foco", "olha", "veja", "sistema", "app", "aplicativo", "tela")):
            cand_fx = "cam-frame" if "cam-frame" not in used_wfx_kinds else "box-draw"
        elif len(m_span) == 1 and len(span_txt) <= 9 and prof == "viral":
            cand_fx = "hand-circle" if "hand-circle" not in used_wfx_kinds else "pill"
        elif prof == "editorial":
            cand_fx = "underline" if "underline" not in used_wfx_kinds else "brackets"
        elif prof == "storytelling":
            cand_fx = "hand-underline" if "hand-underline" not in used_wfx_kinds else "underline-wave"
        else:
            pool = ["underline-glow", "hand-mark", "pill", "underline-wave", "brackets"]
            cand_fx = next((p for p in pool if p not in used_wfx_kinds), pool[(theme_info["digest"] + pos_i) % len(pool)])

        used_wfx_kinds.append(cand_fx)
        word_fx_picks.append(WordFxPick(
            cap_idx=idx,
            fx=cand_fx,
            word_indices=m_span,
            reason=f"Ênfase contextual em '{span_txt}'",
        ))

    words_clean = [re.sub(r"[^\wÀ-ÿ]", "", w) for w in full_text.split()]
    power = [w for w in words_clean if len(w) >= 4 and _norm(w) not in _WEAK_SOLO]
    top_word = (power[0] if power else "RESULTADO").upper()
    second_word = (power[1] if len(power) > 1 else "AGORA").upper()

    cover_ideas = [
        CoverConcept(template_id="model-1", line1=top_word[:14], line2=f"como dominar {second_word.lower()}?", line3="", accent="#2563EB"),
        CoverConcept(template_id="model-2", line1="o segredo para", line2=f"{top_word.lower()} {second_word.lower()}", line3="na prática hoje:", accent="#06B6D4"),
        CoverConcept(template_id="model-3", line1="MÉTODO DIRETO", line2=f"DOMINE {second_word[:12]}", line3=top_word[:12], accent="#FACC15"),
    ]

    theme_pt = {
        "finance": "Métricas & Faturamento",
        "tech_product": "Produto & Tecnologia",
        "comparison": "Comparativo & Virada",
        "tutorial_steps": "Método & Passo a Passo",
        "urgent_hook": "Alerta & Retenção",
        "authority": "Autoridade Editorial",
        "narrative": "Narrativa Fluida",
        "dynamic": "Dinâmico Sob Medida",
    }.get(theme_info["theme"], "Dinâmico Sob Medida")

    return DirectorResult(
        provider="local",
        direction_profile=prof,
        video_theme=theme_info["theme"],
        summary=f"Direção adaptada ao tema ({theme_pt} · {int(theme_info['wpm'])} ppm): destaques compostos ajustados + {len(picks)} cena(s) Motion/P&B + {len(word_fx_picks)} efeito(s) nas palavras!",
        recommended_style=theme_info["recommended_style"],
        recommended_finish=theme_info["recommended_finish"],
        recommended_accent=theme_info["recommended_accent"],
        recommended_filter=default_filter,
        recommended_anim_in=theme_info["recommended_anim_in"],
        scene_picks=picks,
        word_fx_picks=word_fx_picks,
        highlight_fixes=highlight_fixes,
        cover_ideas=cover_ideas,
    )


def run_ai_director(captions, preferred_provider: str = "auto", direction_profile: str = "viral", video_path: str | None = None) -> dict:
    """Run AI Creative Director with automatic fallback: Gemini Vision -> Groq Llama 3.3 -> Free Local Semantic Engine."""
    prof = (direction_profile or "viral").strip().lower()
    if prof not in ("viral", "editorial", "storytelling"):
        prof = "viral"

    default_filter, frames_jpg = _analyze_video_lighting(video_path)
    active = [(i, c) for i, c in enumerate(captions or []) if not c.get("cut") and (c.get("text") or "").strip()]
    if not active:
        return _heuristic_director([], profile=prof, default_filter=default_filter).model_dump()

    theme_info = _profile_video_semantics(active, prof)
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
                return _run_gemini_director(captions, key, prof, default_filter, frames_jpg, theme_info).model_dump()
            if prov == "groq":
                return _run_groq_director(captions, key, prof, default_filter, theme_info).model_dump()
        except Exception as e:
            print(f"AI Director ({prov}) fallback:", e)

    return _heuristic_director(captions, profile=prof, default_filter=default_filter).model_dump()
