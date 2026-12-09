"""
HyperFrames Studio Engine (v47) for EU EDITO
============================================
100% Apache-2.0 open-source deterministic HTML/CSS/SVG/GSAP -> MP4 Motion Graphics renderer
powered by HeyGen's `hyperframes` CLI + FFmpeg 9.1 in Hybrid Studio Mode:
- 16 specialist-grade Motion Pro scenes choreographed with multi-layer GSAP timelines
- Driven by real spoken context & AI Director copy (zero generic filler text)
- Fast 720x1280 vector rasterization + ultrafast CRF 17 intermediate + Linux chrome-headless-shell BeginFrame
  (upscaled razor-sharp via FFmpeg 9.1 lanczos + CAS in final render)
- Graceful fallback to native ASS plates if Node/Chromium is ever unavailable.
"""
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = BASE_DIR / "fonts"
NODE_MODULES_DIR = BASE_DIR / "node_modules"
HF_CLI_MJS = NODE_MODULES_DIR / "hyperframes" / "bin" / "hyperframes.mjs"
GSAP_MIN_JS = NODE_MODULES_DIR / "gsap" / "dist" / "gsap.min.js"

LAST_HF_ERROR = ""
_SELFTEST_LOCK = threading.Lock()
_HF_RENDER_LOCK = threading.Lock()
_SELFTEST_CACHE = None

HYPERFRAMES_SCENE_SPECS = {
    "hf-money-odometer": {
        "id": "hf-money-odometer",
        "name": "Odômetro R$ / Meta",
        "desc": "Contador subindo até o valor falado + curva viva",
        "fallback_plate": "obsidian-gold",
        "default_accent": "#22C55E",
    },
    "hf-growth-chart": {
        "id": "hf-growth-chart",
        "name": "Gráfico de Alta",
        "desc": "Barras e linha de tendência subindo no ritmo da voz",
        "fallback_plate": "emerald-win",
        "default_accent": "#10B981",
    },
    "hf-kpi-ring": {
        "id": "hf-kpi-ring",
        "name": "Anel de Performance %",
        "desc": "Medidor circular de precisão animando a meta",
        "fallback_plate": "sapphire-tech",
        "default_accent": "#38BDF8",
    },
    "hf-roi-multiplier": {
        "id": "hf-roi-multiplier",
        "name": "Multiplicador de Escala",
        "desc": "Salto visual de escala antes → depois em destaque",
        "fallback_plate": "obsidian-gold",
        "default_accent": "#FACC15",
    },
    "hf-versus-split": {
        "id": "hf-versus-split",
        "name": "Antes × Depois",
        "desc": "Painel dividido comparando o comum vs o diferencial",
        "fallback_plate": "contrast-flash",
        "default_accent": "#22C55E",
    },
    "hf-myth-truth": {
        "id": "hf-myth-truth",
        "name": "Mito × Verdade",
        "desc": "Risca o erro comum e revela a verdade com impacto",
        "fallback_plate": "emerald-win",
        "default_accent": "#10B981",
    },
    "hf-timeline-steps": {
        "id": "hf-timeline-steps",
        "name": "Linha do Tempo",
        "desc": "Trilha conectada iluminando as etapas da fala",
        "fallback_plate": "sapphire-tech",
        "default_accent": "#60A5FA",
    },
    "hf-checklist-steps": {
        "id": "hf-checklist-steps",
        "name": "Checklist Verificada",
        "desc": "Lista de execução com checks vetoriais em sequência",
        "fallback_plate": "emerald-win",
        "default_accent": "#22C55E",
    },
    "hf-search-spotlight": {
        "id": "hf-search-spotlight",
        "name": "Busca em Destaque",
        "desc": "Spotlight digitando o tema falado ao vivo",
        "fallback_plate": "sapphire-tech",
        "default_accent": "#38BDF8",
    },
    "hf-chat-notification": {
        "id": "hf-chat-notification",
        "name": "Notificação Viva",
        "desc": "Banner glass flutuante exibindo mensagem-chave",
        "fallback_plate": "violet-dream",
        "default_accent": "#A78BFA",
    },
    "hf-kinetic-shutters": {
        "id": "hf-kinetic-shutters",
        "name": "Tipografia Cinética",
        "desc": "Pôster tipográfico monocromático com revelação em máscara",
        "fallback_plate": "contrast-flash",
        "default_accent": "#FFFFFF",
    },
    "hf-quote-editorial": {
        "id": "hf-quote-editorial",
        "name": "Citação de Autoridade",
        "desc": "Quadro editorial refinado com aspas e tese central",
        "fallback_plate": "contrast-flash",
        "default_accent": "#FFFFFF",
    },
    "hf-editorial-highlight": {
        "id": "hf-editorial-highlight",
        "name": "Grifo de Revista",
        "desc": "Recorte de revista com marca-texto vivo na frase",
        "fallback_plate": "editorial-paper",
        "default_accent": "#FACC15",
    },
    "hf-alert-pulse": {
        "id": "hf-alert-pulse",
        "name": "Alerta Crítico",
        "desc": "Ondas de radar e escudo vetorial para pontos críticos",
        "fallback_plate": "crimson-alert",
        "default_accent": "#EF4444",
    },
    "hf-focus-frame": {
        "id": "hf-focus-frame",
        "name": "Mira & HUD Óptico",
        "desc": "Visor de precisão travando o foco na ideia central",
        "fallback_plate": "contrast-flash",
        "default_accent": "#F5F5F7",
    },
    "hf-launchpad-cta": {
        "id": "hf-launchpad-cta",
        "name": "Botão CTA + Clique",
        "desc": "Cursor clicando no botão de ação com onda luminosa",
        "fallback_plate": "emerald-win",
        "default_accent": "#22C55E",
    },
    "hf-stat-pills": {
        "id": "hf-stat-pills",
        "name": "Pilha de Métricas",
        "desc": "3 cápsulas KPI de vidro empilhando resultados em sequência",
        "fallback_plate": "sapphire-tech",
        "default_accent": "#38BDF8",
    },
    "hf-browser-card": {
        "id": "hf-browser-card",
        "name": "Card Navegador / App",
        "desc": "Janela limpa de aplicativo/site destacando a funcionalidade falada",
        "fallback_plate": "sapphire-tech",
        "default_accent": "#60A5FA",
    },
    "hf-social-proof": {
        "id": "hf-social-proof",
        "name": "Prova Social 5★",
        "desc": "Estrelas douradas animadas com selo verificado e resultado real",
        "fallback_plate": "obsidian-gold",
        "default_accent": "#FACC15",
    },
    "hf-breaking-ticker": {
        "id": "hf-breaking-ticker",
        "name": "Destaque Editorial",
        "desc": "Faixa de manchete ao vivo com barra dinâmica de atenção",
        "fallback_plate": "crimson-alert",
        "default_accent": "#F43F5E",
    },
    "hf-price-anchor": {
        "id": "hf-price-anchor",
        "name": "Âncora de Valor",
        "desc": "Contraste visual riscando custo antigo e revelando o valor real",
        "fallback_plate": "emerald-win",
        "default_accent": "#10B981",
    },
    "hf-audio-wave": {
        "id": "hf-audio-wave",
        "name": "Voz & Frequência",
        "desc": "Barras de estúdio pulsando em sincronia com a frase falada",
        "fallback_plate": "violet-dream",
        "default_accent": "#A78BFA",
    },
}

_PT_MULT = {
    "mil": 1_000,
    "milhao": 1_000_000,
    "milhoes": 1_000_000,
    "bilhao": 1_000_000_000,
    "bilhoes": 1_000_000_000,
}

_PT_WORD_NUMS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3,
    "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
    "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15,
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50,
    "setenta": 70, "oitenta": 80, "noventa": 90,
    "cem": 100, "duzentos": 200, "trezentos": 300, "quinhentos": 500,
}


def _strip_acc(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


def _find_headless_shell_binary() -> str:
    """Prefer pinned chrome-headless-shell on Linux so HyperFrames uses fast BeginFrame capture."""
    env_hs = (os.environ.get("PRODUCER_HEADLESS_SHELL_PATH") or "").strip()
    if env_hs and Path(env_hs).exists():
        return env_hs
    for root_cand in ("/opt/hf_browser", "/tmp/hf_cache_hyperframes"):
        rp = Path(root_cand)
        if not rp.exists():
            continue
        for exe_name in ("chrome-headless-shell", "chrome-headless-shell.exe"):
            for hit in rp.rglob(exe_name):
                if hit.is_file() and os.access(str(hit), os.X_OK):
                    return str(hit)
    return ""


def is_hyperframes_available() -> bool:
    node_exe = shutil.which("node")
    return bool(node_exe and HF_CLI_MJS.exists() and GSAP_MIN_JS.exists())


def get_hyperframes_status() -> dict:
    avail = is_hyperframes_available()
    ver = "0.10.15" if avail else None
    return {
        "available": avail,
        "version": ver,
        "headless_shell": bool(_find_headless_shell_binary()),
        "scenes": list(HYPERFRAMES_SCENE_SPECS.keys()),
    }


def extract_money_or_metric(text: str) -> dict:
    """Extract spoken Brazilian currency, percentage, multiplier, or integer from a caption phrase."""
    raw = (text or "").replace("|", " ").replace("\n", " ").strip()
    low = _strip_acc(raw)
    toks = raw.split()
    clean_toks = [_strip_acc(re.sub(r"[^\w$%,.]", "", t)) for t in toks]

    has_money = any(k in low for k in ("r$", "reais", "real", "dolar", "dolares", "fatur", "lucro", "venda", "preco", "renda", "caixa"))
    has_pct = "%" in raw or "por cento" in low
    has_mult = any(k in clean_toks for k in ("vezes", "x", "dobro", "triplo"))

    base_num = None
    num_span = (-1, -1)

    for idx, ct in enumerate(clean_toks):
        ct_num = ct.replace("r$", "").replace("%", "").replace("x", "").strip(".,")
        if re.fullmatch(r"\d+(?:[.,]\d+)?", ct_num):
            if "." in ct_num and len(ct_num.split(".")[-1]) == 3:
                val = float(ct_num.replace(".", ""))
            else:
                val = float(ct_num.replace(",", "."))
            base_num = val
            num_span = (idx, idx)
            break
        if ct_num in _PT_WORD_NUMS:
            base_num = float(_PT_WORD_NUMS[ct_num])
            num_span = (idx, idx)
            break

    if base_num is None and ("dobro" in clean_toks or "triplo" in clean_toks):
        base_num = 3.0 if "triplo" in clean_toks else 2.0
        has_mult = True
        idx_m = clean_toks.index("triplo") if "triplo" in clean_toks else clean_toks.index("dobro")
        num_span = (idx_m, idx_m)

    if base_num is not None:
        i0, i1 = num_span
        if i1 + 1 < len(clean_toks):
            nxt = re.sub(r"[^\w]", "", clean_toks[i1 + 1])
            if nxt in _PT_MULT:
                base_num *= _PT_MULT[nxt]
                i1 += 1
        unit_end = i1
        if unit_end + 1 < len(clean_toks) and re.sub(r"[^\w$%]", "", clean_toks[unit_end + 1]) in ("reais", "real", "dolares", "dolar", "vezes"):
            if "reais" in clean_toks[unit_end + 1] or "real" in clean_toks[unit_end + 1]:
                has_money = True
            unit_end += 1

        prefix = "R$ " if has_money else ""
        suffix = "%" if (has_pct and not has_money) else ("x" if (has_mult and not has_money) else "")

        before_toks = [re.sub(r"^[,.;:]+|[,.;:]+$", "", t) for t in toks[:i0] if _strip_acc(t) not in ("de", "em", "a", "o", "e")]
        after_toks = [re.sub(r"^[,.;:]+|[,.;:]+$", "", t) for t in toks[unit_end + 1 :]]
        eyebrow_ctx = " ".join(x for x in before_toks if x).strip().upper()
        sub_ctx = " ".join(x for x in (after_toks if after_toks else before_toks) if x).strip().upper()
        return {
            "has_number": True,
            "amount": int(round(base_num)) if abs(base_num - round(base_num)) < 0.01 else round(base_num, 1),
            "prefix": prefix,
            "suffix": suffix,
            "eyebrow": (eyebrow_ctx[:28] if eyebrow_ctx else ("FATURAMENTO" if has_money else ("TAXA" if suffix == "%" else "ESCALA"))),
            "subtitle": (sub_ctx[:34] if sub_ctx else raw.upper()[:34]),
            "num_word_idx": i1,
        }

    return {
        "has_number": False,
        "amount": 100,
        "prefix": "",
        "suffix": "%",
        "eyebrow": "",
        "subtitle": raw.upper()[:36],
        "num_word_idx": max(0, len(toks) - 1),
    }


def _split_two_lines_clean(words_list: list[dict], main_set: set[int]) -> tuple[list[dict], list[dict]]:
    """Split tokens into 1 or max 2 balanced anti-orphan lines (NEVER 3 lines, NEVER 1 loose support word)."""
    n = len(words_list)
    if n <= 2:
        return words_list, []
    lo = min(main_set) if main_set else (n - 1)
    hi = max(main_set) if main_set else (n - 1)
    # Prefer isolating hero span when support row has >= 2 words
    if lo >= 2 and hi == n - 1:
        return words_list[:lo], words_list[lo:]
    if lo == 0 and (n - 1 - hi) >= 2:
        return words_list[: hi + 1], words_list[hi + 1 :]
    best_k = max(2 if n >= 4 else 1, n // 2)
    best_cost = 1e9
    for k in range(1, n):
        r1, r2 = words_list[:k], words_list[k:]
        c1 = sum(len(w["w"]) + 1 for w in r1)
        c2 = sum(len(w["w"]) + 1 for w in r2)
        cost = abs(c1 - c2)
        r1_hl = [i for i in range(k) if i in main_set]
        r2_hl = [i for i in range(k, n) if i in main_set]
        if len(r1) == 1 and not r1_hl:
            cost += 400
        if len(r2) == 1 and not r2_hl:
            cost += 400
        if (0 < len(r1_hl) < len(r1)) or (0 < len(r2_hl) < len(r2)):
            cost += 85
        if lo < k <= hi:
            cost += 140
        if (len(r1_hl) == len(r1) and not r2_hl) or (len(r2_hl) == len(r2) and not r1_hl):
            cost -= 18
        if cost < best_cost:
            best_cost, best_k = cost, k
    return words_list[:best_k], words_list[best_k:]


def _derive_contextual_copy(raw_text: str, rel_words: list[dict], m_idxs: set[int], metric: dict, gfx_cfg: dict | None) -> dict:
    """Derive 100% transcript-faithful labels for every Motion Pro scene — zero generic placeholders."""
    cfg = gfx_cfg or {}
    toks = [w["w"] for w in rel_words]
    n = len(toks)
    ms = sorted(m_idxs) if m_idxs else [max(0, n - 1)]
    lo, hi = ms[0], ms[-1]

    hero_words = [toks[i] for i in range(n) if i in m_idxs] or toks[lo : hi + 1]
    hero_str = " ".join(hero_words).strip()
    bef_str = " ".join(toks[:lo]).strip()
    aft_str = " ".join(toks[hi + 1 :]).strip()

    kicker = str(cfg.get("kicker") or "").strip()
    if not kicker:
        if bef_str and len(bef_str) <= 28:
            kicker = bef_str.upper()
        elif metric.get("eyebrow"):
            kicker = str(metric["eyebrow"]).upper()
        elif len(toks) >= 3:
            kicker = " ".join(toks[: min(2, n - 1)]).upper()
        else:
            kicker = hero_str.upper()

    headline = str(cfg.get("headline") or "").strip() or hero_str or raw_text
    subtext = str(cfg.get("subtext") or "").strip()
    if not subtext:
        subtext = aft_str if aft_str else (bef_str if (bef_str and bef_str.upper() != kicker.upper()) else "")

    comp_l = str(cfg.get("compare_left") or "").strip()
    comp_r = str(cfg.get("compare_right") or "").strip()
    if not comp_l or not comp_r:
        # Look for natural contrast pivot inside phrase
        pivots = {"mas", "porém", "porem", "contra", "vs", "versus", "diferente", "verdade"}
        piv_i = next((i for i, t in enumerate(toks) if 0 < i < n - 1 and _strip_acc(t.strip(".,!?")) in pivots), -1)
        if piv_i > 0:
            comp_l = comp_l or " ".join(toks[:piv_i]).strip(" ,.;:-")
            comp_r = comp_r or " ".join(toks[piv_i:]).strip(" ,.;:-")
        elif bef_str and hero_str:
            comp_l = comp_l or bef_str
            comp_r = comp_r or (hero_str + (" " + aft_str if aft_str else "")).strip()
        else:
            mid = max(1, n // 2)
            comp_l = comp_l or " ".join(toks[:mid])
            comp_r = comp_r or " ".join(toks[mid:])

    raw_steps = cfg.get("step_items")
    if isinstance(raw_steps, list) and any(str(x).strip() for x in raw_steps):
        steps = [str(x).strip() for x in raw_steps if str(x).strip()][:3]
    else:
        parts = [p.strip() for p in re.split(r"[,;]+|\be\b", raw_text) if p.strip()]
        if len(parts) >= 2:
            steps = parts[:3]
        elif bef_str and hero_str and aft_str:
            steps = [bef_str, hero_str, aft_str]
        elif bef_str and hero_str:
            steps = [bef_str, hero_str + (" " + aft_str if aft_str else "")]
        elif hero_str and aft_str:
            steps = [hero_str, aft_str]
        else:
            steps = [raw_text]

    return {
        "kicker": kicker[:32],
        "headline": headline[:48],
        "subtext": subtext[:52],
        "hero_text": hero_str[:42],
        "compare_left": comp_l[:38],
        "compare_right": comp_r[:38],
        "steps": steps[:3],
    }


def build_scene_variables(cap: dict, fx_id: str, cs: float, ce: float, accent_hex: str = "", gfx_cfg: dict | None = None) -> dict:
    """Build deterministic JSON payload with exact relative spoken-word timestamps and transcript-derived copy."""
    spec = HYPERFRAMES_SCENE_SPECS.get(fx_id) or HYPERFRAMES_SCENE_SPECS["hf-money-odometer"]
    dur = round(max(1.05, ce - cs), 3)
    raw_words = [w for w in (cap.get("words") or []) if isinstance(w, dict) and str(w.get("w") or "").strip()]
    raw_text = (cap.get("text") or "").replace("|", " ").replace("\n", " ").strip()
    if not raw_words:
        toks = raw_text.split() or ["AGORA"]
        step = max(0.11, (dur - 0.18) / len(toks))
        raw_words = [{"w": t, "s": cs + i * step, "e": cs + (i + 1) * step} for i, t in enumerate(toks)]

    m_idxs = set(int(i) for i in (cap.get("main_indices") or []) if 0 <= int(i) < len(raw_words))
    if not m_idxs:
        if cap.get("main_idx") is not None and 0 <= int(cap["main_idx"]) < len(raw_words):
            m_idxs = {int(cap["main_idx"])}
        else:
            m_idxs = {max(range(len(raw_words)), key=lambda i: len(raw_words[i]["w"]))}

    rel_words = []
    for idx, w in enumerate(raw_words):
        rs = max(0.0, min(dur - 0.20, float(w.get("s", cs)) - cs))
        re_t = max(rs + 0.11, min(dur - 0.07, float(w.get("e", cs + dur * 0.8)) - cs))
        if idx > 0 and rs < rel_words[-1]["rel_s"] + 0.055:
            rs = min(dur - 0.16, rel_words[-1]["rel_s"] + 0.055)
        rel_words.append({
            "idx": idx,
            "w": str(w["w"]).strip(),
            "rel_s": round(rs, 3),
            "rel_e": round(re_t, 3),
            "is_main": idx in m_idxs,
        })

    line1, line2 = _split_two_lines_clean(rel_words, m_idxs)
    metric = extract_money_or_metric(raw_text)
    ctx_copy = _derive_contextual_copy(raw_text, rel_words, m_idxs, metric, gfx_cfg)
    num_idx = min(len(rel_words) - 1, max(0, int(metric["num_word_idx"])))
    num_land_t = round(max(0.42, min(dur - 0.26, rel_words[num_idx]["rel_e"])), 3)

    fixed_theme_scenes = {"hf-alert-pulse", "hf-editorial-highlight", "hf-kinetic-shutters", "hf-quote-editorial"}
    chosen_acc = (accent_hex or "").strip()
    if (gfx_cfg or {}).get("color"):
        chosen_acc = str(gfx_cfg["color"]).strip()
    elif not chosen_acc or chosen_acc.upper() in ("#FFFFFF", "#FFF") or fx_id in fixed_theme_scenes:
        chosen_acc = spec["default_accent"]

    return {
        "fx_id": fx_id,
        "duration": dur,
        "accent": chosen_acc,
        "full_text": raw_text,
        "words": rel_words,
        "line1": line1,
        "line2": line2,
        "has_number": metric["has_number"],
        "amount": metric["amount"],
        "prefix": metric["prefix"],
        "suffix": metric["suffix"],
        "eyebrow": ctx_copy["kicker"] or metric["eyebrow"],
        "subtitle": ctx_copy["subtext"] or metric["subtitle"],
        "kicker": ctx_copy["kicker"],
        "headline": ctx_copy["headline"],
        "subtext": ctx_copy["subtext"],
        "hero_text": ctx_copy["hero_text"],
        "compare_left": ctx_copy["compare_left"],
        "compare_right": ctx_copy["compare_right"],
        "steps": ctx_copy["steps"],
        "num_land_t": num_land_t,
    }


def _build_composition_html(duration: float) -> str:
    """Self-contained 16-scene specialist HyperFrames HTML composition (720x1280 vector-scaled 1080x1920 stage)."""
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<style>
  @font-face {{
    font-family: 'HFDisplay';
    src: url('./CreatoDisplay-ExtraBold.otf') format('opentype');
    font-weight: 800 900;
  }}
  @font-face {{
    font-family: 'HFSans';
    src: url('./DMSans.ttf') format('truetype');
    font-weight: 400 700;
  }}
  @font-face {{
    font-family: 'HFSerif';
    src: url('./InstrumentSerif-Italic.ttf') format('truetype');
    font-style: italic;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 720px; height: 1280px; overflow: hidden;
    font-family: 'HFSans', system-ui, sans-serif;
    -webkit-font-smoothing: antialiased;
    background: #050608;
  }}
  #root {{
    position: relative; width: 720px; height: 1280px; overflow: hidden;
    background: #050608;
  }}
  #stage {{
    position: absolute; left: 0; top: 0;
    width: 1080px; height: 1920px;
    transform: scale(0.6666667); transform-origin: 0 0;
    display: flex; align-items: center; justify-content: center;
    overflow: hidden;
    background: linear-gradient(180deg, #09090C 0%, #050507 100%);
  }}
  .bg-grid {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(255,255,255,0.026) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255,255,255,0.026) 1px, transparent 1px);
    background-size: 90px 90px;
    mask-image: radial-gradient(circle at 50% 48%, black 18%, transparent 78%);
  }}
  .ambient-orb {{
    position: absolute; width: 780px; height: 420px; border-radius: 50%;
    left: 50%; top: 34%; transform: translate(-50%, -50%);
    filter: blur(130px); opacity: 0.08; pointer-events: none;
  }}
  .stage-card {{
    position: relative; z-index: 2; width: 936px;
    border-radius: 18px; padding: 62px 58px; overflow: hidden;
    background: linear-gradient(180deg, rgba(16,17,22,0.96), rgba(9,10,13,0.98));
    border: 1px solid rgba(255,255,255,0.11);
    box-shadow: 0 40px 100px rgba(0,0,0,0.82), inset 0 1px 0 rgba(255,255,255,0.14);
    opacity: 0; transform: translateY(28px) scale(0.95);
  }}
  .stage-card::before {{
    content: ''; position: absolute; top: 0; left: 58px; right: 58px; height: 1px;
    background: linear-gradient(90deg, rgba(255,255,255,0.28), rgba(255,255,255,0.04));
    pointer-events: none;
  }}
  .glass-sheen {{
    position: absolute; top: -40%; bottom: -40%; width: 180px; left: -320px;
    background: linear-gradient(90deg, transparent, rgba(255,255,255,0.06), transparent);
    transform: rotate(18deg); pointer-events: none;
  }}
  .kicker-row {{
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
    margin-bottom: 30px; padding-bottom: 18px;
    border-bottom: 1px solid rgba(255,255,255,0.08);
  }}
  .badge-pill {{
    display: inline-flex; align-items: center; gap: 12px;
    padding: 4px 0 4px 16px !important; border-radius: 0 !important;
    background: transparent !important; border: none !important;
    border-left: 3px solid currentColor !important;
    font-size: 20px; font-weight: 700; letter-spacing: 0.16em; text-transform: uppercase;
  }}
  .badge-dot {{ display: none; }}
  .lines-stack {{ display: flex; flex-direction: column; gap: 16px; align-items: center; text-align: center; }}
  .word-row {{ display: flex; flex-wrap: wrap; justify-content: center; align-items: baseline; gap: 18px; }}
  .w-tok {{ display: inline-block; opacity: 0; transform: translateY(22px) scale(0.84); }}
  .w-tok.is-ctx {{ font-family: 'HFSans', sans-serif; font-size: 48px; font-weight: 400; color: #D4D4D8; letter-spacing: -0.01em; }}
  .w-tok.is-hero {{ font-family: 'HFDisplay', sans-serif; font-size: 76px; font-weight: 900; text-transform: uppercase; letter-spacing: -0.03em; }}

  /* Paper Editorial Theme */
  #stage.theme-paper {{
    background: radial-gradient(circle at 50% 46%, #FAF7F0 0%, #E7DFCF 100%);
  }}
  #stage.theme-paper .bg-grid {{
    background-image:
      linear-gradient(rgba(24,20,16,0.05) 1px, transparent 1px),
      linear-gradient(90deg, rgba(24,20,16,0.038) 1px, transparent 1px);
  }}
  #stage.theme-paper .stage-card {{
    background: rgba(255,253,249,0.94);
    border: 2px solid rgba(28,25,23,0.12);
    box-shadow: 0 34px 80px rgba(35,28,18,0.16);
  }}
  #stage.theme-paper .w-tok.is-ctx {{ color: #292524; font-weight: 500; }}
  #stage.theme-paper .w-tok.is-hero {{
    font-family: 'HFSerif', Georgia, serif; font-size: 100px; font-weight: 400;
    text-transform: none; color: #111827; position: relative; padding: 0 12px;
  }}
  .hl-marker-bar {{
    position: absolute; left: -6px; right: -6px; bottom: 8px; height: 44%;
    background: rgba(250, 204, 21, 0.74); border-radius: 8px; z-index: -1;
    transform-origin: left center; transform: scaleX(0) rotate(-1.1deg);
  }}
</style>
</head>
<body>
  <div id="root" data-composition-id="root" data-width="720" data-height="1280" data-fps="30" data-duration="{duration:.2f}">
    <div id="stage">
      <div class="ambient-orb" id="orb"></div>
      <div class="bg-grid"></div>
      <div class="stage-card" id="card"><div class="glass-sheen" id="sheen"></div></div>
    </div>
  </div>
  <script src="./gsap.min.js"></script>
  <script>
    const v = (window.__hyperframes && window.__hyperframes.getVariables) ? window.__hyperframes.getVariables() : {{}};
    const fx = v.fx_id || 'hf-money-odometer';
    const dur = Number(v.duration || {duration:.2f});
    const acc = v.accent || '#22C55E';
    const stage = document.getElementById('stage');
    const orb = document.getElementById('orb');
    const card = document.getElementById('card');
    const sheen = document.getElementById('sheen');
    orb.style.background = acc;

    const tl = gsap.timeline({{ paused: true }});
    const exitT = Math.max(0.45, dur - 0.15);

    function el(tag, cls, txt) {{
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (txt !== undefined && txt !== null) node.textContent = String(txt);
      return node;
    }}

    function makeBadge(label, colorHex) {{
      const cleanLbl = String(label || v.kicker || v.hero_text || '').trim();
      const b = el('div', 'badge-pill');
      b.style.background = colorHex + '1F';
      b.style.border = '1.5px solid ' + colorHex + '5C';
      b.style.color = colorHex;
      const d = el('span', 'badge-dot');
      d.style.background = colorHex;
      d.style.boxShadow = '0 0 16px ' + colorHex;
      b.append(d, el('span', '', cleanLbl));
      return b;
    }}

    function appendWordRows(parent, l1, l2, heroColor, withMarker) {{
      const stack = el('div', 'lines-stack');
      [l1 || [], l2 || []].forEach((rowArr) => {{
        if (!rowArr.length) return;
        const r = el('div', 'word-row');
        rowArr.forEach((wt) => {{
          const sp = el('span', 'w-tok ' + (wt.is_main ? 'is-hero' : 'is-ctx'), wt.w);
          if (wt.is_main && !withMarker) {{
            sp.style.color = heroColor;
            sp.style.textShadow = '0 0 36px ' + heroColor + '50';
          }}
          if (wt.is_main && withMarker) {{
            const mk = el('span', 'hl-marker-bar');
            sp.appendChild(mk);
            tl.to(mk, {{ scaleX: 1, duration: 0.34, ease: 'power3.out' }}, Math.max(0.08, Number(wt.rel_s || 0) + 0.04));
          }}
          r.appendChild(sp);
          tl.to(sp, {{
            opacity: 1, y: 0, scale: 1,
            duration: 0.28, ease: 'back.out(1.7)'
          }}, Math.max(0.04, Number(wt.rel_s || 0)));
        }});
        stack.appendChild(r);
      }});
      parent.appendChild(stack);
    }}

    // Crisp studio glass entrance + specular sheen sweep
    tl.to(card, {{ opacity: 1, y: 0, scale: 1, duration: 0.30, ease: 'expo.out' }}, 0.0);
    tl.to(sheen, {{ x: 1480, duration: 0.85, ease: 'power2.inOut' }}, 0.10);

    if (fx === 'hf-money-odometer') {{
      card.style.borderColor = acc + '55';
      if (v.kicker) card.appendChild(makeBadge(v.kicker, acc));
      if (v.has_number) {{
        const numEl = el('div', '', (v.prefix || '') + '0' + (v.suffix || ''));
        numEl.style.cssText = 'margin-top:24px;font-family:HFDisplay,sans-serif;font-size:122px;font-weight:900;color:#FFF;letter-spacing:-0.035em;line-height:1;font-variant-numeric:tabular-nums;text-shadow:0 0 44px ' + acc + '55;';
        card.appendChild(numEl);
        if (v.subtitle) {{
          const subEl = el('div', '', v.subtitle);
          subEl.style.cssText = 'margin-top:16px;font-size:34px;font-weight:700;color:rgba(255,255,255,0.78);letter-spacing:0.06em;text-transform:uppercase;opacity:0;transform:translateY(12px);';
          card.appendChild(subEl);
          tl.to(subEl, {{ opacity: 1, y: 0, duration: 0.28, ease: 'power2.out' }}, 0.24);
        }}
        const target = Number(v.amount || 10000);
        const rollDur = Math.max(0.50, Math.min(1.40, Number(v.num_land_t || 0.95)));
        const st = {{ val: 0 }};
        tl.to(st, {{
          val: target, duration: rollDur, ease: 'power3.out',
          onUpdate: () => {{
            const cur = Number.isInteger(target) ? Math.round(st.val).toLocaleString('pt-BR') : st.val.toFixed(1).replace('.', ',');
            numEl.textContent = (v.prefix || '') + cur + (v.suffix || '');
          }}
        }}, 0.06);
      }} else {{
        appendWordRows(card, v.line1, v.line2, acc, false);
      }}
      const cw = el('div'); cw.style.cssText = 'margin-top:36px;width:100%;height:145px;';
      cw.innerHTML = `<svg viewBox="0 0 780 140" style="width:100%;height:100%;overflow:visible">
        <defs><linearGradient id="ag" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${{acc}}" stop-opacity="0.38"/><stop offset="100%" stop-color="${{acc}}" stop-opacity="0"/>
        </linearGradient></defs>
        <path id="ap" d="M 0 128 C 150 122, 240 94, 380 78 C 520 62, 610 26, 766 12 L 766 140 L 0 140 Z" fill="url(#ag)" opacity="0"/>
        <path id="lp" d="M 0 128 C 150 122, 240 94, 380 78 C 520 62, 610 26, 766 12" fill="none" stroke="${{acc}}" stroke-width="7.5" stroke-linecap="round" stroke-dasharray="920" stroke-dashoffset="920"/>
        <circle id="td" cx="766" cy="12" r="11" fill="#FFF" stroke="${{acc}}" stroke-width="5" opacity="0"/>
      </svg>`;
      card.appendChild(cw);
      const cDur = Math.max(0.55, Math.min(1.25, dur * 0.65));
      tl.to('#lp', {{ strokeDashoffset: 0, duration: cDur, ease: 'power2.out' }}, 0.08);
      tl.to('#ap', {{ opacity: 1, duration: 0.50 }}, 0.22);
      tl.to('#td', {{ opacity: 1, scale: 1.25, duration: 0.25, ease: 'back.out(2)' }}, Math.min(exitT - 0.18, cDur));

    }} else if (fx === 'hf-growth-chart') {{
      card.style.borderColor = acc + '55';
      const head = el('div', 'kicker-row');
      head.appendChild(makeBadge(v.kicker || v.hero_text, acc));
      const tag = el('div', '', v.has_number ? ((v.prefix || '+') + v.amount + (v.suffix || '')) : '▲ ALTA');
      tag.style.cssText = 'font-family:HFDisplay,sans-serif;font-size:32px;font-weight:900;color:' + acc + ';';
      head.appendChild(tag);
      card.appendChild(head);
      appendWordRows(card, v.line1, v.line2, acc, false);
      const barsWrap = el('div');
      barsWrap.style.cssText = 'margin-top:44px;height:190px;display:flex;align-items:flex-end;gap:22px;padding:0 12px;';
      [28, 42, 58, 76, 100].forEach((hPct, bi) => {{
        const bar = el('div');
        const isLast = bi === 4;
        bar.style.cssText = `flex:1;height:${{hPct}}%;border-radius:16px 16px 6px 6px;transform-origin:bottom center;transform:scaleY(0);background:${{isLast ? acc : acc + '38'}};border:1.5px solid ${{acc + '88'}};box-shadow:${{isLast ? '0 0 34px ' + acc + '66' : 'none'}};`;
        barsWrap.appendChild(bar);
        tl.to(bar, {{ scaleY: 1, duration: 0.40, ease: 'back.out(1.5)' }}, 0.08 + bi * 0.09);
      }});
      card.appendChild(barsWrap);

    }} else if (fx === 'hf-kpi-ring') {{
      card.style.borderColor = acc + '55';
      card.style.textAlign = 'center';
      if (v.kicker) {{
        const kw = el('div'); kw.style.cssText = 'display:flex;justify-content:center;margin-bottom:26px;';
        kw.appendChild(makeBadge(v.kicker, acc));
        card.appendChild(kw);
      }}
      const pctTarget = v.has_number ? Math.min(100, Math.max(8, Number(v.amount))) : 96;
      const dispTarget = v.has_number ? Number(v.amount) : 100;
      const ringBox = el('div');
      ringBox.style.cssText = 'position:relative;width:310px;height:310px;margin:0 auto 30px;display:flex;align-items:center;justify-content:center;';
      const circ = 2 * Math.PI * 128;
      ringBox.innerHTML = `<svg viewBox="0 0 300 300" style="position:absolute;inset:0;transform:rotate(-90deg)">
        <circle cx="150" cy="150" r="128" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="20"/>
        <circle id="kpiArc" cx="150" cy="150" r="128" fill="none" stroke="${{acc}}" stroke-width="20" stroke-linecap="round" stroke-dasharray="${{circ.toFixed(1)}}" stroke-dashoffset="${{circ.toFixed(1)}}"/>
      </svg>`;
      const centerNum = el('div', '', '0%');
      centerNum.style.cssText = 'font-family:HFDisplay,sans-serif;font-size:74px;font-weight:900;color:#FFF;letter-spacing:-0.03em;';
      ringBox.appendChild(centerNum);
      card.appendChild(ringBox);
      appendWordRows(card, v.line1, v.line2, acc, false);
      const rDur = Math.max(0.55, Math.min(1.25, dur * 0.65));
      const stK = {{ val: 0 }};
      tl.to('#kpiArc', {{ strokeDashoffset: circ * (1 - pctTarget / 100), duration: rDur, ease: 'power3.out' }}, 0.08);
      tl.to(stK, {{
        val: dispTarget, duration: rDur, ease: 'power3.out',
        onUpdate: () => {{ centerNum.textContent = (v.prefix || '') + Math.round(stK.val).toLocaleString('pt-BR') + (v.suffix || '%'); }}
      }}, 0.08);

    }} else if (fx === 'hf-roi-multiplier') {{
      card.style.borderColor = acc + '55';
      if (v.kicker) card.appendChild(makeBadge(v.kicker, acc));
      const row = el('div');
      row.style.cssText = 'margin:28px 0 34px;display:flex;align-items:center;justify-content:space-between;gap:22px;';
      const b1 = el('div');
      b1.style.cssText = 'flex:1;padding:28px 24px;border-radius:28px;background:rgba(255,255,255,0.04);border:1.5px solid rgba(255,255,255,0.10);text-align:center;opacity:0;transform:translateX(-24px);';
      b1.innerHTML = `<div style="font-size:20px;color:#A1A1AA;font-weight:700;letter-spacing:0.1em;text-transform:uppercase">BASE</div><div style="margin-top:8px;font-family:HFDisplay,sans-serif;font-size:56px;color:#D4D4D8;font-weight:800">1x</div>`;
      const arr = el('div');
      arr.style.cssText = 'font-family:HFDisplay,sans-serif;font-size:54px;color:' + acc + ';opacity:0;transform:scale(0.5);';
      arr.textContent = '→';
      const multTxt = v.has_number ? ((v.prefix || '') + Number(v.amount).toLocaleString('pt-BR') + (v.suffix || 'x')) : (v.hero_text || '10x');
      const b2 = el('div');
      b2.style.cssText = `flex:1.25;padding:30px 26px;border-radius:28px;background:${{acc}}1F;border:2px solid ${{acc}}88;box-shadow:0 0 42px ${{acc}}33;text-align:center;opacity:0;transform:translateX(24px) scale(0.92);`;
      b2.innerHTML = `<div style="font-size:20px;color:${{acc}};font-weight:800;letter-spacing:0.1em;text-transform:uppercase">ESCALA</div><div style="margin-top:8px;font-family:HFDisplay,sans-serif;font-size:64px;color:#FFF;font-weight:900">${{multTxt}}</div>`;
      row.append(b1, arr, b2);
      card.appendChild(row);
      appendWordRows(card, v.line1, v.line2, acc, false);
      tl.to(b1, {{ opacity: 1, x: 0, duration: 0.28, ease: 'power2.out' }}, 0.08);
      tl.to(arr, {{ opacity: 1, scale: 1, duration: 0.26, ease: 'back.out(2)' }}, 0.20);
      tl.to(b2, {{ opacity: 1, x: 0, scale: 1, duration: 0.34, ease: 'back.out(1.7)' }}, 0.28);

    }} else if (fx === 'hf-versus-split') {{
      card.style.padding = '52px 48px';
      const grid = el('div');
      grid.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:24px;align-items:stretch;';
      const leftP = el('div');
      leftP.style.cssText = 'padding:36px 30px;border-radius:30px;background:rgba(244,63,94,0.08);border:1.5px solid rgba(244,63,94,0.34);display:flex;flex-direction:column;justify-content:space-between;gap:20px;opacity:0;transform:translateX(-28px);';
      leftP.append(makeBadge('COMUM', '#FB7185'), el('div', '', v.compare_left));
      leftP.lastChild.style.cssText = 'font-family:HFSans,sans-serif;font-size:42px;font-weight:600;color:#E4E4E7;line-height:1.22;';
      const rightP = el('div');
      rightP.style.cssText = `padding:36px 30px;border-radius:30px;background:${{acc}}1A;border:2px solid ${{acc}}88;box-shadow:0 0 42px ${{acc}}2E;display:flex;flex-direction:column;justify-content:space-between;gap:20px;opacity:0;transform:translateX(28px);`;
      rightP.append(makeBadge('DIFERENCIAL', acc), el('div', '', v.compare_right));
      rightP.lastChild.style.cssText = 'font-family:HFDisplay,sans-serif;font-size:46px;font-weight:900;color:#FFF;line-height:1.18;';
      grid.append(leftP, rightP);
      card.appendChild(grid);
      tl.to(leftP, {{ opacity: 1, x: 0, duration: 0.30, ease: 'power3.out' }}, 0.08);
      tl.to(rightP, {{ opacity: 1, x: 0, duration: 0.34, ease: 'back.out(1.5)' }}, 0.22);

    }} else if (fx === 'hf-myth-truth') {{
      const mythBox = el('div');
      mythBox.style.cssText = 'position:relative;padding:30px 34px;border-radius:28px;background:rgba(239,68,68,0.09);border:1.5px solid rgba(239,68,68,0.36);margin-bottom:24px;opacity:0;transform:translateY(-16px);';
      const mTxt = el('div', '', v.compare_left);
      mTxt.style.cssText = 'margin-top:14px;font-size:42px;font-weight:600;color:#D4D4D8;position:relative;display:inline-block;';
      const slash = el('span');
      slash.style.cssText = 'position:absolute;left:-2%;right:-2%;top:55%;height:5px;background:#EF4444;border-radius:99px;transform-origin:left center;transform:scaleX(0);';
      mTxt.appendChild(slash);
      mythBox.append(makeBadge('ERRADO', '#EF4444'), el('div'));
      mythBox.lastChild.appendChild(mTxt);

      const truthBox = el('div');
      truthBox.style.cssText = `padding:34px 36px;border-radius:30px;background:${{acc}}1C;border:2px solid ${{acc}}88;box-shadow:0 0 42px ${{acc}}2E;opacity:0;transform:translateY(22px) scale(0.95);`;
      const tTxt = el('div', '', v.compare_right);
      tTxt.style.cssText = 'margin-top:16px;font-family:HFDisplay,sans-serif;font-size:52px;font-weight:900;color:#FFF;line-height:1.15;';
      truthBox.append(makeBadge('NA PRÁTICA', acc), tTxt);
      card.append(mythBox, truthBox);
      tl.to(mythBox, {{ opacity: 1, y: 0, duration: 0.26, ease: 'power2.out' }}, 0.06);
      tl.to(slash, {{ scaleX: 1, duration: 0.28, ease: 'power3.out' }}, 0.26);
      tl.to(truthBox, {{ opacity: 1, y: 0, scale: 1, duration: 0.34, ease: 'back.out(1.6)' }}, 0.36);

    }} else if (fx === 'hf-timeline-steps') {{
      card.style.borderColor = acc + '55';
      if (v.kicker) card.appendChild(makeBadge(v.kicker, acc));
      const wrap = el('div');
      wrap.style.cssText = 'position:relative;margin-top:34px;display:flex;flex-direction:column;gap:24px;padding-left:20px;';
      const rail = el('div');
      rail.style.cssText = `position:absolute;left:47px;top:24px;bottom:24px;width:4px;background:${{acc}};transform-origin:top center;transform:scaleY(0);border-radius:99px;box-shadow:0 0 18px ${{acc}};`;
      wrap.appendChild(rail);
      const stepsArr = (v.steps && v.steps.length) ? v.steps : [v.full_text];
      stepsArr.forEach((stTxt, si) => {{
        const row = el('div');
        row.style.cssText = 'position:relative;z-index:2;display:flex;align-items:center;gap:26px;opacity:0;transform:translateX(-20px);';
        const dot = el('div', '', '0' + (si + 1));
        const isLast = si === stepsArr.length - 1;
        dot.style.cssText = `width:58px;height:58px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-family:HFDisplay,sans-serif;font-size:24px;font-weight:900;background:${{isLast ? acc : '#141821'}};color:${{isLast ? '#05080F' : acc}};border:2.5px solid ${{acc}};flex-shrink:0;box-shadow:${{isLast ? '0 0 26px ' + acc + '88' : 'none'}};`;
        const lbl = el('div', '', stTxt);
        lbl.style.cssText = `flex:1;padding:22px 28px;border-radius:24px;background:rgba(255,255,255,0.05);border:1.5px solid rgba(255,255,255,0.11);font-family:${{isLast ? 'HFDisplay' : 'HFSans'}},sans-serif;font-size:${{isLast ? '46px' : '40px'}};font-weight:${{isLast ? '900' : '600'}};color:#FFF;`;
        row.append(dot, lbl);
        wrap.appendChild(row);
        tl.to(row, {{ opacity: 1, x: 0, duration: 0.28, ease: 'power2.out' }}, 0.10 + si * 0.18);
      }});
      card.appendChild(wrap);
      tl.to(rail, {{ scaleY: 1, duration: Math.min(0.85, dur * 0.55), ease: 'power2.out' }}, 0.12);

    }} else if (fx === 'hf-checklist-steps') {{
      card.style.borderColor = acc + '55';
      if (v.kicker) card.appendChild(makeBadge(v.kicker, acc));
      const list = el('div');
      list.style.cssText = 'margin-top:32px;display:flex;flex-direction:column;gap:20px;';
      const rows = (v.line2 && v.line2.length) ? [v.line1, v.line2] : [v.line1];
      rows.forEach((rArr, ri) => {{
        if (!rArr || !rArr.length) return;
        const item = el('div');
        item.style.cssText = 'display:flex;align-items:center;gap:24px;padding:26px 30px;border-radius:26px;background:rgba(255,255,255,0.05);border:1.5px solid rgba(255,255,255,0.12);opacity:0;transform:translateX(-24px);';
        const chk = el('div');
        chk.style.cssText = 'width:56px;height:56px;border-radius:18px;display:flex;align-items:center;justify-content:center;background:' + acc + ';box-shadow:0 0 24px ' + acc + '66;transform:scale(0);flex-shrink:0;';
        chk.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="#04120a" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 12.5 9.5 18 20 6.5"/></svg>';
        const hasHero = rArr.some((x) => x.is_main);
        const txt = el('div', '', rArr.map((x) => x.w).join(' '));
        txt.style.cssText = 'flex:1;font-family:' + (hasHero ? 'HFDisplay' : 'HFSans') + ',sans-serif;font-size:' + (hasHero ? '50px' : '43px') + ';font-weight:' + (hasHero ? '900' : '600') + ';color:#FFF;';
        item.append(chk, txt);
        list.appendChild(item);
        const tStart = Math.max(0.06, Number(rArr[0].rel_s || (ri * 0.28)));
        tl.to(item, {{ opacity: 1, x: 0, duration: 0.26, ease: 'power2.out' }}, tStart);
        tl.to(chk, {{ scale: 1, duration: 0.28, ease: 'back.out(2.1)' }}, tStart + 0.07);
      }});
      card.appendChild(list);

    }} else if (fx === 'hf-search-spotlight') {{
      card.style.borderColor = acc + '66';
      card.style.padding = '54px 52px';
      if (v.kicker) card.appendChild(makeBadge(v.kicker, acc));
      const sbox = el('div');
      sbox.style.cssText = 'margin-top:26px;display:flex;align-items:center;gap:22px;padding:30px 34px;border-radius:28px;background:rgba(255,255,255,0.06);border:2px solid ' + acc + '88;box-shadow:0 0 42px ' + acc + '26;';
      const icon = el('div');
      icon.style.cssText = 'width:46px;height:46px;flex-shrink:0;display:flex;align-items:center;justify-content:center;';
      icon.innerHTML = `<svg viewBox="0 0 24 24" width="42" height="42" fill="none" stroke="${{acc}}" stroke-width="2.6" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><line x1="16.5" y1="16.5" x2="21.5" y2="21.5"/></svg>`;
      const typed = el('div', '', '');
      typed.style.cssText = 'flex:1;font-family:HFDisplay,sans-serif;font-size:48px;font-weight:800;color:#FFF;line-height:1.18;';
      const caret = el('span', '', '|');
      caret.style.cssText = 'color:' + acc + ';font-weight:400;margin-left:4px;';
      sbox.append(icon, typed, caret);
      card.appendChild(sbox);
      if (v.hero_text) {{
        const resChip = el('div');
        resChip.style.cssText = `margin-top:22px;padding:22px 28px;border-radius:22px;background:${{acc}}17;border:1.5px solid ${{acc}}55;display:flex;align-items:center;justify-content:space-between;opacity:0;transform:translateY(14px);`;
        resChip.innerHTML = `<span style="font-size:34px;font-weight:800;color:#FFF;font-family:HFDisplay,sans-serif">${{v.hero_text.toUpperCase()}}</span><span style="font-size:24px;color:${{acc}};font-weight:800">↗</span>`;
        card.appendChild(resChip);
        tl.to(resChip, {{ opacity: 1, y: 0, duration: 0.28, ease: 'power2.out' }}, Math.min(exitT - 0.25, dur * 0.45));
      }}
      const fullStr = String(v.full_text || '');
      const typeDur = Math.max(0.42, Math.min(dur - 0.42, dur * 0.62));
      const stT = {{ n: 0 }};
      tl.to(stT, {{
        n: fullStr.length, duration: typeDur, ease: 'none',
        onUpdate: () => {{ typed.textContent = fullStr.slice(0, Math.round(stT.n)); }}
      }}, 0.06);

    }} else if (fx === 'hf-chat-notification') {{
      card.style.borderColor = acc + '55';
      card.style.borderRadius = '42px';
      const hdr = el('div');
      hdr.style.cssText = 'display:flex;align-items:center;justify-content:space-between;margin-bottom:24px;';
      const leftH = el('div');
      leftH.style.cssText = 'display:flex;align-items:center;gap:16px;';
      const av = el('div');
      av.style.cssText = `width:54px;height:54px;border-radius:18px;background:linear-gradient(135deg,${{acc}},#4F46E5);display:flex;align-items:center;justify-content:center;box-shadow:0 0 24px ${{acc}}66;`;
      av.innerHTML = '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="#FFF" stroke-width="2.4" stroke-linecap="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';
      const meta = el('div');
      meta.innerHTML = `<div style="font-size:22px;font-weight:800;color:#FFF;letter-spacing:0.06em;text-transform:uppercase">${{v.kicker || 'AGORA'}}</div>`;
      leftH.append(av, meta);
      const nowT = el('div', '', 'agora');
      nowT.style.cssText = 'font-size:22px;color:#A1A1AA;font-weight:600;';
      hdr.append(leftH, nowT);
      card.appendChild(hdr);
      const bubble = el('div');
      bubble.style.cssText = 'padding:30px 34px;border-radius:28px;background:rgba(255,255,255,0.06);border:1.5px solid rgba(255,255,255,0.12);';
      appendWordRows(bubble, v.line1, v.line2, acc, false);
      card.appendChild(bubble);

    }} else if (fx === 'hf-kinetic-shutters') {{
      stage.style.background = '#050507';
      orb.style.opacity = '0.10';
      card.style.background = 'transparent';
      card.style.border = 'none';
      card.style.boxShadow = 'none';
      card.style.width = '960px';
      sheen.style.display = 'none';
      const wrap = el('div');
      wrap.style.cssText = 'display:flex;flex-direction:column;align-items:center;gap:22px;text-align:center;';
      if (v.kicker && v.kicker.toUpperCase() !== (v.hero_text || '').toUpperCase()) {{
        const kMask = el('div'); kMask.style.overflow = 'hidden';
        const kIn = el('div', '', v.kicker);
        kIn.style.cssText = 'font-family:HFSans,sans-serif;font-size:44px;font-weight:500;color:#A1A1AA;letter-spacing:0.04em;transform:translateY(110%);';
        kMask.appendChild(kIn);
        wrap.appendChild(kMask);
        tl.to(kIn, {{ y: '0%', duration: 0.30, ease: 'expo.out' }}, 0.05);
      }}
      const hMask = el('div');
      hMask.style.cssText = 'padding:22px 46px;border-radius:26px;background:#FFFFFF;color:#050507;transform:scale(0.84);opacity:0;box-shadow:0 28px 80px rgba(255,255,255,0.22);';
      const hTxt = el('div', '', (v.hero_text || v.headline || v.full_text).toUpperCase());
      hTxt.style.cssText = 'font-family:HFDisplay,sans-serif;font-size:86px;font-weight:900;letter-spacing:-0.035em;line-height:1.05;';
      hMask.appendChild(hTxt);
      wrap.appendChild(hMask);
      tl.to(hMask, {{ opacity: 1, scale: 1, duration: 0.34, ease: 'back.out(1.7)' }}, 0.14);
      if (v.subtext) {{
        const sMask = el('div'); sMask.style.overflow = 'hidden';
        const sIn = el('div', '', v.subtext);
        sIn.style.cssText = 'font-family:HFSans,sans-serif;font-size:46px;font-weight:600;color:#F4F4F5;transform:translateY(110%);';
        sMask.appendChild(sIn);
        wrap.appendChild(sMask);
        tl.to(sIn, {{ y: '0%', duration: 0.30, ease: 'expo.out' }}, 0.26);
      }}
      card.appendChild(wrap);

    }} else if (fx === 'hf-quote-editorial') {{
      stage.style.background = 'radial-gradient(circle at 50% 40%, #151519 0%, #050507 76%)';
      orb.style.opacity = '0.08';
      card.style.borderColor = 'rgba(255,255,255,0.18)';
      const qMark = el('div', '', '“');
      qMark.style.cssText = 'font-family:HFSerif,Georgia,serif;font-size:150px;line-height:0.65;color:rgba(255,255,255,0.36);margin-bottom:10px;';
      const rule = el('div');
      rule.style.cssText = 'width:100%;height:1.5px;background:linear-gradient(90deg,#FFF,transparent);margin-bottom:32px;transform-origin:left center;transform:scaleX(0);';
      card.append(qMark, rule);
      appendWordRows(card, v.line1, v.line2, '#FFFFFF', false);
      card.querySelectorAll('.w-tok.is-hero').forEach((n) => {{
        n.style.fontFamily = 'HFSerif, Georgia, serif';
        n.style.fontSize = '98px';
        n.style.textTransform = 'none';
        n.style.fontWeight = '400';
      }});
      tl.to(rule, {{ scaleX: 1, duration: 0.45, ease: 'power3.out' }}, 0.08);

    }} else if (fx === 'hf-editorial-highlight') {{
      stage.classList.add('theme-paper');
      orb.style.opacity = '0.0';
      sheen.style.display = 'none';
      if (v.kicker) {{
        const top = el('div'); top.style.cssText = 'display:flex;justify-content:center;margin-bottom:26px;';
        top.appendChild(makeBadge(v.kicker, '#B45309'));
        card.appendChild(top);
      }}
      appendWordRows(card, v.line1, v.line2, '#111827', true);

    }} else if (fx === 'hf-alert-pulse') {{
      stage.style.background = 'radial-gradient(circle at 50% 46%, rgba(239,68,68,0.22) 0%, #080304 70%)';
      card.style.borderColor = 'rgba(239,68,68,0.50)';
      const top = el('div'); top.style.cssText = 'display:flex;align-items:center;justify-content:center;gap:18px;margin-bottom:30px;';
      const sh = el('div');
      sh.style.cssText = 'width:58px;height:58px;border-radius:18px;background:rgba(239,68,68,0.18);border:2px solid #EF4444;display:flex;align-items:center;justify-content:center;box-shadow:0 0 30px rgba(239,68,68,0.45);';
      sh.innerHTML = '<svg viewBox="0 0 24 24" width="32" height="32" fill="none" stroke="#EF4444" stroke-width="2.6" stroke-linecap="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>';
      top.append(sh, makeBadge(v.kicker || 'PONTO CRÍTICO', '#EF4444'));
      card.appendChild(top);
      appendWordRows(card, v.line1, v.line2, '#FF5A67', false);

    }} else if (fx === 'hf-focus-frame') {{
      card.style.background = 'rgba(12,14,18,0.88)';
      card.style.border = '1.5px solid rgba(255,255,255,0.10)';
      card.style.padding = '76px 64px';
      [['top:22px;left:22px;border-top:4px solid ' + acc + ';border-left:4px solid ' + acc, -18, -18],
       ['top:22px;right:22px;border-top:4px solid ' + acc + ';border-right:4px solid ' + acc, 18, -18],
       ['bottom:22px;left:22px;border-bottom:4px solid ' + acc + ';border-left:4px solid ' + acc, -18, 18],
       ['bottom:22px;right:22px;border-bottom:4px solid ' + acc + ';border-right:4px solid ' + acc, 18, 18]].forEach(([posCss, dx, dy]) => {{
        const c = el('div');
        c.style.cssText = `position:absolute;width:44px;height:44px;${{posCss}};opacity:0;transform:translate(${{dx}}px,${{dy}}px);`;
        card.appendChild(c);
        tl.to(c, {{ opacity: 1, x: 0, y: 0, duration: 0.28, ease: 'back.out(2)' }}, 0.10);
      }});
      const hud = el('div');
      hud.style.cssText = 'display:flex;justify-content:center;margin-bottom:28px;';
      hud.appendChild(makeBadge(v.kicker || v.hero_text, acc));
      card.appendChild(hud);
      appendWordRows(card, v.line1, v.line2, acc, false);

    }} else if (fx === 'hf-stat-pills') {{
      card.style.borderColor = acc + '44';
      const top = el('div'); top.style.cssText = 'display:flex;justify-content:center;margin-bottom:26px;';
      top.appendChild(makeBadge(v.kicker || 'RESULTADOS', acc));
      card.appendChild(top);
      const list = el('div'); list.style.cssText = 'display:flex;flex-direction:column;gap:20px;';
      const items = (Array.isArray(v.step_items) && v.step_items.length) ? v.step_items.slice(0, 3) : [v.hero_text || v.headline, v.subtext || v.full_text].filter(Boolean);
      items.forEach((txt, i) => {{
        const pill = el('div');
        pill.style.cssText = `display:flex;align-items:center;justify-content:space-between;padding:24px 32px;border-radius:24px;background:${{i === items.length - 1 ? acc + '26' : 'rgba(255,255,255,0.06)'}};border:2px solid ${{i === items.length - 1 ? acc : 'rgba(255,255,255,0.14)'}};opacity:0;transform:translateX(-34px);`;
        const lbl = el('div', '', txt);
        lbl.style.cssText = 'font-family:HFSans,sans-serif;font-size:40px;font-weight:700;color:#FFF;';
        const tag = el('div', '', `0${{i + 1}}`);
        tag.style.cssText = `font-family:HFDisplay,sans-serif;font-size:32px;font-weight:900;color:${{acc}};`;
        pill.append(lbl, tag);
        list.appendChild(pill);
        tl.to(pill, {{ opacity: 1, x: 0, duration: 0.34, ease: 'power3.out' }}, 0.10 + i * 0.16);
      }});
      card.appendChild(list);

    }} else if (fx === 'hf-browser-card') {{
      card.style.padding = '0';
      card.style.borderColor = acc + '48';
      const bar = el('div');
      bar.style.cssText = 'display:flex;align-items:center;gap:14px;padding:24px 32px;background:rgba(255,255,255,0.05);border-bottom:1.5px solid rgba(255,255,255,0.10);';
      ['#EF4444', '#FACC15', '#22C55E'].forEach((cDot) => {{
        const d = el('span'); d.style.cssText = `width:16px;height:16px;border-radius:50%;background:${{cDot}};opacity:0.85;`;
        bar.appendChild(d);
      }});
      const urlPill = el('div', '', (v.kicker || v.hero_text || 'app.studio').toLowerCase().replace(/\\s+/g, ''));
      urlPill.style.cssText = 'margin-left:14px;flex:1;padding:10px 22px;border-radius:999px;background:rgba(0,0,0,0.42);border:1px solid rgba(255,255,255,0.12);font-family:HFSans,sans-serif;font-size:26px;color:#A1A1AA;';
      bar.appendChild(urlPill);
      const body = el('div');
      body.style.cssText = 'padding:52px 54px;';
      card.append(bar, body);
      appendWordRows(body, v.line1, v.line2, acc, false);

    }} else if (fx === 'hf-social-proof') {{
      card.style.borderColor = 'rgba(250,204,21,0.45)';
      card.style.textAlign = 'center';
      const stars = el('div');
      stars.style.cssText = 'display:flex;justify-content:center;gap:14px;margin-bottom:26px;';
      for (let s = 0; s < 5; s++) {{
        const st = el('span', '', '★');
        st.style.cssText = 'font-size:58px;color:#FACC15;opacity:0;transform:scale(0.4);text-shadow:0 0 24px rgba(250,204,21,0.55);';
        stars.appendChild(st);
        tl.to(st, {{ opacity: 1, scale: 1, duration: 0.24, ease: 'back.out(2.2)' }}, 0.06 + s * 0.06);
      }}
      card.appendChild(stars);
      appendWordRows(card, v.line1, v.line2, '#FACC15', false);

    }} else if (fx === 'hf-breaking-ticker') {{
      card.style.borderColor = acc + '60';
      const bar = el('div');
      bar.style.cssText = `display:inline-flex;align-items:center;gap:14px;padding:12px 26px;border-radius:14px;background:${{acc}};color:#FFFFFF;font-family:HFDisplay,sans-serif;font-size:28px;font-weight:900;letter-spacing:0.10em;margin-bottom:28px;transform:scaleX(0.3);opacity:0;transform-origin:left center;`;
      bar.textContent = (v.kicker || 'ATUALIZAÇÃO').toUpperCase();
      card.appendChild(bar);
      tl.to(bar, {{ scaleX: 1, opacity: 1, duration: 0.30, ease: 'power3.out' }}, 0.06);
      appendWordRows(card, v.line1, v.line2, '#FFFFFF', false);

    }} else if (fx === 'hf-price-anchor') {{
      card.style.borderColor = acc + '55';
      const top = el('div'); top.style.cssText = 'display:flex;justify-content:center;margin-bottom:24px;';
      top.appendChild(makeBadge(v.kicker || 'VALOR REAL', acc));
      card.appendChild(top);
      const oldBox = el('div');
      oldBox.style.cssText = 'position:relative;display:inline-block;margin:0 auto 22px;font-family:HFSans,sans-serif;font-size:44px;color:#A1A1AA;';
      oldBox.textContent = v.compare_left || 'JEITO ANTIGO';
      const slash = el('div');
      slash.style.cssText = 'position:absolute;left:-6%;right:-6%;top:54%;height:6px;background:#EF4444;border-radius:99px;transform-origin:left center;transform:scaleX(0);';
      oldBox.appendChild(slash);
      const newBox = el('div', '', (v.headline || v.hero_text || v.full_text).toUpperCase());
      newBox.style.cssText = `padding:24px 36px;border-radius:26px;background:${{acc}}22;border:2.5px solid ${{acc}};font-family:HFDisplay,sans-serif;font-size:66px;font-weight:900;color:#FFFFFF;text-align:center;opacity:0;transform:scale(0.84);`;
      const sub = el('div', '', v.full_text || '');
      sub.style.cssText = 'margin-top:20px;font-family:HFSans,sans-serif;font-size:32px;color:#D4D4D8;text-align:center;';
      card.style.textAlign = 'center';
      card.append(oldBox, newBox, sub);
      tl.to(slash, {{ scaleX: 1, duration: 0.32, ease: 'power2.out' }}, 0.14);
      tl.to(newBox, {{ opacity: 1, scale: 1, duration: 0.36, ease: 'back.out(1.6)' }}, 0.28);

    }} else if (fx === 'hf-audio-wave') {{
      card.style.borderColor = acc + '52';
      const eq = el('div');
      eq.style.cssText = 'display:flex;align-items:center;justify-content:center;gap:12px;height:86px;margin-bottom:28px;';
      [28, 64, 42, 82, 54, 74, 36, 68, 46, 30].forEach((hPx, i) => {{
        const b = el('div');
        b.style.cssText = `width:12px;height:${{hPx}}px;border-radius:99px;background:${{acc}};transform:scaleY(0.25);box-shadow:0 0 18px ${{acc}}88;`;
        eq.appendChild(b);
        tl.to(b, {{ scaleY: 1, duration: 0.24, yoyo: true, repeat: 3, ease: 'sine.inOut' }}, 0.04 + (i % 4) * 0.07);
      }});
      card.appendChild(eq);
      appendWordRows(card, v.line1, v.line2, acc, false);

    }} else {{
      // hf-launchpad-cta (Interactive Action Pill + Animated Cursor Click & Shockwave)
      card.style.borderColor = acc + '55';
      card.style.textAlign = 'center';
      appendWordRows(card, v.line1, v.line2, '#FFFFFF', false);
      const btnWrap = el('div');
      btnWrap.style.cssText = 'position:relative;margin-top:40px;display:inline-flex;align-items:center;justify-content:center;';
      const ripple = el('div');
      ripple.style.cssText = `position:absolute;inset:-6px;border-radius:999px;border:3px solid ${{acc}};opacity:0;transform:scale(0.85);`;
      const btn = el('div', '', (v.hero_text || v.headline || 'AGORA').toUpperCase());
      btn.style.cssText = `padding:26px 56px;border-radius:999px;background:${{acc}};color:#04110A;font-family:HFDisplay,sans-serif;font-size:44px;font-weight:900;letter-spacing:0.02em;box-shadow:0 18px 50px ${{acc}}66;`;
      const cur = el('div');
      cur.style.cssText = 'position:absolute;right:-28px;bottom:-36px;width:54px;height:54px;transform:translate(70px,60px);opacity:0;';
      cur.innerHTML = '<svg viewBox="0 0 24 24" width="54" height="54" fill="#FFF" stroke="#09090B" stroke-width="1.6"><path d="M4 3l16 7.5-7.2 2.1L9.5 20 4 3z"/></svg>';
      btnWrap.append(ripple, btn, cur);
      card.appendChild(btnWrap);
      const clickT = Math.min(exitT - 0.32, 0.42);
      tl.to(cur, {{ opacity: 1, x: 0, y: 0, duration: 0.28, ease: 'power3.out' }}, 0.14);
      tl.to(btn, {{ scale: 0.93, duration: 0.08, yoyo: true, repeat: 1, ease: 'power2.inOut' }}, clickT);
      tl.to(ripple, {{ opacity: 0.85, scale: 1.05, duration: 0.08 }}, clickT);
      tl.to(ripple, {{ opacity: 0, scale: 1.32, duration: 0.36, ease: 'power2.out' }}, clickT + 0.08);
    }}

    // Crisp fast exit right at phrase end so scene NEVER lingers over the speaker's face!
    tl.to(card, {{ opacity: 0, y: -20, scale: 0.95, duration: 0.14, ease: 'power2.in' }}, exitT);

    window.__timelines = window.__timelines || {{}};
    window.__timelines['root'] = tl;
  </script>
</body>
</html>
"""


def _classify_hf_error(err_text: str, timed_out: bool = False) -> str:
    if timed_out:
        return "timeout"
    txt = err_text or ""
    if re.search(r"chrom|browser|sandbox|libnss|lib.*\.so", txt, re.I):
        return "browser_launch"
    if re.search(r"ffmpeg|ffprobe|avcodec|x264|yuv420p", txt, re.I):
        return "ffmpeg"
    return "other"


def get_selftest_status():
    return dict(_SELFTEST_CACHE) if isinstance(_SELFTEST_CACHE, dict) else None


def run_hyperframes_selftest(ffmpeg_bin: str = "") -> dict:
    """Fast (<2s), low-RAM startup preflight verifying Node + headless browser + FFmpeg 9.1 without starving live renders."""
    global _SELFTEST_CACHE, LAST_HF_ERROR
    with _SELFTEST_LOCK:
        if isinstance(_SELFTEST_CACHE, dict):
            return dict(_SELFTEST_CACHE)

        t0 = time.monotonic()
        if not ffmpeg_bin:
            ffmpeg_bin = shutil.which("ffmpeg") or ""
            if not ffmpeg_bin:
                try:
                    from processor import find_ffmpeg
                    ffmpeg_bin, _ = find_ffmpeg()
                except Exception:
                    ffmpeg_bin = ""

        ok = False
        hs_bin = _find_headless_shell_binary()
        if is_hyperframes_available():
            try:
                ff_ok = bool(ffmpeg_bin) and subprocess.run(
                    [ffmpeg_bin, "-version"], capture_output=True, text=True, timeout=8
                ).returncode == 0
                if not ff_ok:
                    LAST_HF_ERROR = "ffmpeg"
                else:
                    browser_path = (
                        hs_bin
                        or os.environ.get("HYPERFRAMES_BROWSER_PATH")
                        or os.environ.get("PUPPETEER_EXECUTABLE_PATH")
                        or ""
                    )
                    if not browser_path:
                        for cand in (
                            "/usr/bin/chromium",
                            "/usr/bin/chromium-browser",
                            "/usr/bin/google-chrome",
                            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                        ):
                            if Path(cand).exists():
                                browser_path = cand
                                break
                    if browser_path and Path(browser_path).exists():
                        is_hs = Path(browser_path).name.lower().startswith("chrome-headless-shell")
                        b_args = [browser_path, "--disable-gpu", "--dump-dom", "about:blank"]
                        if not is_hs:
                            b_args.insert(1, "--headless=new")
                        if platform.system() == "Linux":
                            b_args[1:1] = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]
                        br = subprocess.run(b_args, capture_output=True, text=True, timeout=15)
                        ok = br.returncode == 0
                        if not ok:
                            LAST_HF_ERROR = _classify_hf_error((br.stderr or "") + "\n" + (br.stdout or ""))
                    else:
                        ok = platform.system() != "Linux"
                        if not ok:
                            LAST_HF_ERROR = "browser_launch"
            except subprocess.TimeoutExpired:
                LAST_HF_ERROR = "timeout"
                ok = False
            except Exception as exc:
                LAST_HF_ERROR = _classify_hf_error(str(exc))
                ok = False
        else:
            LAST_HF_ERROR = "other"

        if ok:
            LAST_HF_ERROR = ""
        secs = round(time.monotonic() - t0, 2)
        cat = "" if ok else (LAST_HF_ERROR or "other")
        _SELFTEST_CACHE = {"ok": bool(ok), "category": cat, "secs": secs, "headless_shell": bool(hs_bin)}
        print(f"[HyperFrames] selftest ok={ok} headless_shell={bool(hs_bin)} category={cat or 'none'} secs={secs}")
        return dict(_SELFTEST_CACHE)


def render_hyperframes_scene_clip(
    cap: dict,
    fx_id: str,
    cs: float,
    ce: float,
    out_mp4: Path,
    work_parent: Path,
    ffmpeg_bin: str,
    accent_hex: str = "",
    gfx_cfg: dict | None = None,
) -> bool:
    """Render a deterministic 30fps MP4 scene clip using HeyGen HyperFrames CLI + FFmpeg 9.1."""
    global LAST_HF_ERROR
    if not is_hyperframes_available():
        LAST_HF_ERROR = "other"
        return False
    node_exe = shutil.which("node")
    if not node_exe:
        LAST_HF_ERROR = "other"
        return False

    work_dir = Path(work_parent) / f"_hf_{uuid.uuid4().hex[:8]}"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        vars_obj = build_scene_variables(cap, fx_id, cs, ce, accent_hex=accent_hex, gfx_cfg=gfx_cfg)
        dur = float(vars_obj["duration"])

        # Stage local GSAP + local Studio Fonts inside isolated work_dir (zero external I/O)
        shutil.copy2(GSAP_MIN_JS, work_dir / "gsap.min.js")
        for fname in ("CreatoDisplay-ExtraBold.otf", "DMSans.ttf", "InstrumentSerif-Italic.ttf"):
            fsrc = FONTS_DIR / fname
            if fsrc.exists():
                shutil.copy2(fsrc, work_dir / fname)

        (work_dir / "index.html").write_text(_build_composition_html(dur), encoding="utf-8")
        vars_path = work_dir / "vars.json"
        vars_path.write_text(json.dumps(vars_obj, ensure_ascii=False), encoding="utf-8")

        env = os.environ.copy()
        if ffmpeg_bin and Path(ffmpeg_bin).exists():
            ff_dir = str(Path(ffmpeg_bin).resolve().parent)
            env["PATH"] = ff_dir + os.pathsep + env.get("PATH", "")

        # Prefer pinned chrome-headless-shell when available (unlocks BeginFrame fast deterministic capture on Linux!)
        hs_bin = _find_headless_shell_binary()
        browser_path = hs_bin or env.get("HYPERFRAMES_BROWSER_PATH") or env.get("PUPPETEER_EXECUTABLE_PATH") or ""
        if not browser_path:
            for cand in ("/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"):
                if Path(cand).exists():
                    browser_path = cand
                    break
        if browser_path:
            env["HYPERFRAMES_BROWSER_PATH"] = browser_path
            env["PUPPETEER_EXECUTABLE_PATH"] = browser_path
            if hs_bin:
                env["PRODUCER_HEADLESS_SHELL_PATH"] = hs_bin

        if platform.system() == "Linux":
            env["HYPERFRAMES_CHROME_SANDBOX"] = "0"
        env["CONTAINER"] = "true"
        env["HYPERFRAMES_RENDER_LOCK"] = "off"
        env["PRODUCER_LOW_MEMORY_MODE"] = "true"

        default_cache = (
            "/tmp/hf_cache_hyperframes"
            if os.name == "posix"
            else str(Path(tempfile.gettempdir()) / "hf_cache_hyperframes")
        )
        cache_dir = env.get("HYPERFRAMES_CACHE_DIR") or default_cache
        os.makedirs(cache_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(cache_dir, 0o700)
        except Exception:
            pass
        env["HYPERFRAMES_CACHE_DIR"] = cache_dir

        home_val = env.get("HOME") or ""
        if not home_val or not os.access(home_val, os.W_OK):
            home_dir = "/tmp/hf_home" if os.name == "posix" else str(Path(tempfile.gettempdir()) / "hf_home")
            os.makedirs(home_dir, mode=0o700, exist_ok=True)
            try:
                os.chmod(home_dir, 0o700)
            except Exception:
                pass
            env["HOME"] = home_dir

        # -q draft --crf 17 uses libx264 -preset ultrafast -crf 17 (visually lossless intermediate at ~8x faster encode!)
        cmd = [
            node_exe,
            str(HF_CLI_MJS),
            "render",
            "--low-memory-mode",
            "--no-browser-gpu",
            "--page-motion-blur", "off",
            "--frames-cache-dir", "off",
            "-q", "draft",
            "--crf", "17",
            "--variables-file", str(vars_path),
            "-o", str(out_mp4),
            str(work_dir),
        ]
        timeout_s = min(180, max(120, int(dur * 45)))
        with _HF_RENDER_LOCK:
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_s)
        ok = res.returncode == 0 and Path(out_mp4).exists() and Path(out_mp4).stat().st_size > 1024
        if ok:
            LAST_HF_ERROR = ""
            return True
        raw_log = ((res.stderr or "") + "\n" + (res.stdout or "")).strip()
        tail = raw_log[-1200:]
        LAST_HF_ERROR = _classify_hf_error(raw_log)
        print(f"[HyperFrames] render failed rc={res.returncode} fx={fx_id}: {tail}")
        return False
    except subprocess.TimeoutExpired:
        LAST_HF_ERROR = "timeout"
        print(f"[HyperFrames] render failed rc=timeout fx={fx_id}: exceeded timeout")
        return False
    except Exception as exc:
        LAST_HF_ERROR = _classify_hf_error(str(exc))
        print(f"[HyperFrames] Scene '{fx_id}' fallback to ASS plate: {exc}")
        return False
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
