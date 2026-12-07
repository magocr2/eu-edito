"""
HyperFrames Studio Engine (v45) for EU EDITO
============================================
100% Apache-2.0 open-source deterministic HTML/CSS/SVG/GSAP -> MP4 scene renderer
powered by HeyGen's `hyperframes` CLI + FFmpeg 9.1 in Hybrid Studio Mode:
- Renders ONLY the short 1.3s-3.2s climax windows selected by AI Director or the user
- Locks GSAP timelines (`window.__timelines["root"]`) to exact spoken word timestamps (`rel_s`, `rel_e`)
- Bundles local studio fonts (`CreatoDisplay-ExtraBold.otf`, `DMSans.ttf`, `InstrumentSerif-Italic.ttf`)
  and local `gsap.min.js` inside each job's isolated temp workdir (zero external network fetches, 100% XSS-safe)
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
        "desc": "Contador real subindo até o valor falado + curva viva de faturamento",
        "fallback_plate": "obsidian-gold",
        "default_accent": "#22C55E",
    },
    "hf-growth-chart": {
        "id": "hf-growth-chart",
        "name": "Gráfico de Alta",
        "desc": "Barras animadas + linha de tendência subindo sincronizada à fala",
        "fallback_plate": "emerald-win",
        "default_accent": "#10B981",
    },
    "hf-search-spotlight": {
        "id": "hf-search-spotlight",
        "name": "Busca Animada",
        "desc": "Barra de pesquisa digitando a fala letra por letra com foco luminoso",
        "fallback_plate": "sapphire-tech",
        "default_accent": "#38BDF8",
    },
    "hf-checklist-steps": {
        "id": "hf-checklist-steps",
        "name": "Checklist Verificada",
        "desc": "Passos em vidro fosco marcando check animado no ritmo da voz",
        "fallback_plate": "emerald-win",
        "default_accent": "#22C55E",
    },
    "hf-alert-pulse": {
        "id": "hf-alert-pulse",
        "name": "Alerta Radar",
        "desc": "Ondas de radar + ícone vetorial desenhado para erros e avisos fortes",
        "fallback_plate": "crimson-alert",
        "default_accent": "#EF4444",
    },
    "hf-editorial-highlight": {
        "id": "hf-editorial-highlight",
        "name": "Grifo de Revista",
        "desc": "Página editorial clara com marca-texto realista riscando o destaque",
        "fallback_plate": "editorial-paper",
        "default_accent": "#FACC15",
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
    "cem": 100, "duzentos": 200, "trezentos": 300, "quinhentos": 500,
}


def _strip_acc(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def is_hyperframes_available() -> bool:
    node_exe = shutil.which("node")
    return bool(node_exe and HF_CLI_MJS.exists() and GSAP_MIN_JS.exists())


def get_hyperframes_status() -> dict:
    avail = is_hyperframes_available()
    ver = "0.10.15" if avail else None
    return {
        "available": avail,
        "version": ver,
        "scenes": list(HYPERFRAMES_SCENE_SPECS.keys()),
    }


def extract_money_or_metric(text: str) -> dict:
    """Extract spoken Brazilian currency, percentage, multiplier, or integer from a caption phrase."""
    raw = (text or "").replace("|", " ").replace("\n", " ").strip()
    low = _strip_acc(raw)
    toks = raw.split()
    clean_toks = [_strip_acc(re.sub(r"[^\w$%,.]", "", t)) for t in toks]

    has_money = any(k in low for k in ("r$", "reais", "real", "dolar", "dolares", "fatur", "lucro", "venda", "preco", "renda"))
    has_pct = "%" in raw or "por cento" in low
    has_mult = any(k in clean_toks for k in ("vezes", "x"))

    base_num = None
    num_span = (-1, -1)

    for idx, ct in enumerate(clean_toks):
        ct_num = ct.replace("r$", "").replace("%", "").strip(".,")
        if re.fullmatch(r"\d+(?:[.,]\d+)?", ct_num):
            # In PT-BR, 10.000 is 10000 while 10,5 is 10.5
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

    if base_num is not None:
        i0, i1 = num_span
        if i1 + 1 < len(clean_toks):
            nxt = re.sub(r"[^\w]", "", clean_toks[i1 + 1])
            if nxt in _PT_MULT:
                base_num *= _PT_MULT[nxt]
                i1 += 1
        # Check unit right after (reais, por mês, etc.)
        unit_end = i1
        if unit_end + 1 < len(clean_toks) and re.sub(r"[^\w$%]", "", clean_toks[unit_end + 1]) in ("reais", "real", "dolares", "dolar", "vezes"):
            if "reais" in clean_toks[unit_end + 1] or "real" in clean_toks[unit_end + 1]:
                has_money = True
            unit_end += 1

        prefix = "R$ " if has_money else ""
        suffix = "%" if (has_pct and not has_money) else ("x" if (has_mult and not has_money) else "")
        eyebrow = "META DE FATURAMENTO" if has_money else ("TAXA DE IMPACTO" if suffix == "%" else "ESCALA & RESULTADO")

        # Build clean context subtitle from remaining tokens (e.g., "POR MÊS")
        after_toks = [re.sub(r"^[,.;:]+|[,.;:]+$", "", t) for t in toks[unit_end + 1 :]]
        before_toks = [re.sub(r"^[,.;:]+|[,.;:]+$", "", t) for t in toks[:i0] if _strip_acc(t) not in ("de", "em", "a", "o")]
        sub = " ".join(x for x in (after_toks if after_toks else before_toks) if x).strip().upper()
        if not sub:
            sub = "EM RESULTADOS" if has_money else "NA PRÁTICA"
        return {
            "has_number": True,
            "amount": int(round(base_num)) if abs(base_num - round(base_num)) < 0.01 else round(base_num, 1),
            "prefix": prefix,
            "suffix": suffix,
            "eyebrow": eyebrow,
            "subtitle": sub[:32],
            "num_word_idx": i1,
        }

    return {
        "has_number": False,
        "amount": 100,
        "prefix": "",
        "suffix": "%",
        "eyebrow": "DESTAQUE PRINCIPAL",
        "subtitle": raw.upper()[:34],
        "num_word_idx": max(0, len(toks) - 1),
    }


def _split_two_lines_clean(words_list: list[dict], main_set: set[int]) -> tuple[list[dict], list[dict]]:
    """Split tokens into 1 or max 2 balanced lines (NEVER 3 lines, NEVER 1 isolated vanishing word)."""
    n = len(words_list)
    if n <= 2:
        return words_list, []
    best_k = max(1, n // 2)
    best_cost = 1e9
    lo = min(main_set) if main_set else 0
    hi = max(main_set) if main_set else 0
    for k in range(1, n):
        r1, r2 = words_list[:k], words_list[k:]
        c1 = sum(len(w["w"]) + 1 for w in r1)
        c2 = sum(len(w["w"]) + 1 for w in r2)
        cost = abs(c1 - c2)
        if len(r1) == 1 and len(r1[0]["w"]) <= 3 and 0 not in main_set:
            cost += 40
        if len(r2) == 1 and len(r2[0]["w"]) <= 3 and (n - 1) not in main_set:
            cost += 40
        if lo < k <= hi:
            cost += 25
        if cost < best_cost:
            best_cost, best_k = cost, k
    return words_list[:best_k], words_list[best_k:]


def build_scene_variables(cap: dict, fx_id: str, cs: float, ce: float, accent_hex: str = "") -> dict:
    """Build deterministic JSON payload with exact relative spoken-word timestamps for GSAP."""
    spec = HYPERFRAMES_SCENE_SPECS.get(fx_id) or HYPERFRAMES_SCENE_SPECS["hf-money-odometer"]
    dur = round(max(1.10, ce - cs), 3)
    raw_words = [w for w in (cap.get("words") or []) if isinstance(w, dict) and str(w.get("w") or "").strip()]
    raw_text = (cap.get("text") or "").replace("|", " ").replace("\n", " ").strip()
    if not raw_words:
        toks = raw_text.split() or ["DESTAQUE"]
        step = max(0.12, (dur - 0.20) / len(toks))
        raw_words = [{"w": t, "s": cs + i * step, "e": cs + (i + 1) * step} for i, t in enumerate(toks)]

    m_idxs = set(int(i) for i in (cap.get("main_indices") or []) if 0 <= int(i) < len(raw_words))
    if not m_idxs:
        if cap.get("main_idx") is not None and 0 <= int(cap["main_idx"]) < len(raw_words):
            m_idxs = {int(cap["main_idx"])}
        else:
            m_idxs = {max(range(len(raw_words)), key=lambda i: len(raw_words[i]["w"]))}

    rel_words = []
    for idx, w in enumerate(raw_words):
        rs = max(0.0, min(dur - 0.22, float(w.get("s", cs)) - cs))
        re_t = max(rs + 0.12, min(dur - 0.08, float(w.get("e", cs + dur * 0.8)) - cs))
        if idx > 0 and rs < rel_words[-1]["rel_s"] + 0.06:
            rs = min(dur - 0.18, rel_words[-1]["rel_s"] + 0.06)
        rel_words.append({
            "idx": idx,
            "w": str(w["w"]).strip(),
            "rel_s": round(rs, 3),
            "rel_e": round(re_t, 3),
            "is_main": idx in m_idxs,
        })

    line1, line2 = _split_two_lines_clean(rel_words, m_idxs)
    metric = extract_money_or_metric(raw_text)
    num_idx = min(len(rel_words) - 1, max(0, int(metric["num_word_idx"])))
    num_land_t = round(max(0.45, min(dur - 0.30, rel_words[num_idx]["rel_e"])), 3)

    chosen_acc = (accent_hex or "").strip()
    if not chosen_acc or chosen_acc.upper() in ("#FFFFFF", "#FFF") or fx_id in ("hf-alert-pulse", "hf-editorial-highlight", "hf-search-spotlight"):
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
        "eyebrow": metric["eyebrow"],
        "subtitle": metric["subtitle"],
        "num_land_t": num_land_t,
    }


def _build_composition_html(duration: float) -> str:
    """Self-contained multi-mode HyperFrames HTML composition driven by local GSAP + vars.json."""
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
    width: 1080px; height: 1920px; overflow: hidden;
    font-family: 'HFSans', system-ui, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  #root {{
    position: relative; width: 1080px; height: 1920px; overflow: hidden;
    display: flex; align-items: center; justify-content: center;
    background: #050908;
  }}
  .bg-grid {{
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(255,255,255,0.038) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255,255,255,0.038) 1px, transparent 1px);
    background-size: 72px 72px;
    mask-image: radial-gradient(circle at 50% 50%, black 28%, transparent 80%);
  }}
  .ambient-orb {{
    position: absolute; width: 860px; height: 860px; border-radius: 50%;
    left: 50%; top: 48%; transform: translate(-50%, -50%);
    filter: blur(85px); opacity: 0.28; pointer-events: none;
  }}
  .stage-card {{
    position: relative; z-index: 2; width: 900px;
    border-radius: 44px; padding: 62px 58px;
    background: linear-gradient(165deg, rgba(18,26,24,0.92), rgba(7,11,10,0.96));
    border: 2px solid rgba(255,255,255,0.12);
    box-shadow: 0 40px 95px rgba(0,0,0,0.72), inset 0 1px 0 rgba(255,255,255,0.12);
    opacity: 0; transform: translateY(42px) scale(0.93);
  }}
  .badge-pill {{
    display: inline-flex; align-items: center; gap: 12px;
    padding: 10px 22px; border-radius: 999px;
    font-size: 22px; font-weight: 800; letter-spacing: 0.13em; text-transform: uppercase;
  }}
  .badge-dot {{ width: 12px; height: 12px; border-radius: 50%; }}
  .lines-stack {{ display: flex; flex-direction: column; gap: 14px; align-items: center; text-align: center; }}
  .word-row {{ display: flex; flex-wrap: nowrap; justify-content: center; align-items: baseline; gap: 18px; }}
  .w-tok {{ display: inline-block; opacity: 0; transform: translateY(22px) scale(0.72); }}
  .w-tok.is-ctx {{ font-family: 'HFSans', sans-serif; font-size: 50px; font-weight: 600; color: #F4F4F5; }}
  .w-tok.is-hero {{ font-family: 'HFDisplay', sans-serif; font-size: 76px; font-weight: 900; text-transform: uppercase; letter-spacing: -0.02em; }}

  /* Editorial Paper Theme */
  #root.theme-paper {{
    background: radial-gradient(circle at 50% 48%, #FAF7F0 0%, #E9E1D2 100%);
  }}
  #root.theme-paper .bg-grid {{
    background-image:
      linear-gradient(rgba(24,20,16,0.055) 1px, transparent 1px),
      linear-gradient(90deg, rgba(24,20,16,0.04) 1px, transparent 1px);
  }}
  #root.theme-paper .stage-card {{
    background: rgba(255,253,248,0.92);
    border: 2px solid rgba(28,25,23,0.12);
    box-shadow: 0 32px 75px rgba(35,28,18,0.16);
  }}
  #root.theme-paper .w-tok.is-ctx {{ color: #292524; font-weight: 500; }}
  #root.theme-paper .w-tok.is-hero {{
    font-family: 'HFSerif', Georgia, serif; font-size: 98px; font-weight: 400;
    text-transform: none; color: #111827; position: relative; padding: 0 12px;
  }}
  .hl-marker-bar {{
    position: absolute; left: -6px; right: -6px; bottom: 8px; height: 42%;
    background: rgba(250, 204, 21, 0.72); border-radius: 8px; z-index: -1;
    transform-origin: left center; transform: scaleX(0) rotate(-1.2deg);
  }}
</style>
</head>
<body>
  <div id="root" data-composition-id="root" data-width="1080" data-height="1920" data-fps="30" data-duration="{duration:.2f}">
    <div class="ambient-orb" id="orb"></div>
    <div class="bg-grid"></div>
    <div class="stage-card" id="card"></div>
  </div>
  <script src="./gsap.min.js"></script>
  <script>
    const v = (window.__hyperframes && window.__hyperframes.getVariables) ? window.__hyperframes.getVariables() : {{}};
    const fx = v.fx_id || 'hf-money-odometer';
    const dur = Number(v.duration || {duration:.2f});
    const acc = v.accent || '#22C55E';
    const root = document.getElementById('root');
    const orb = document.getElementById('orb');
    const card = document.getElementById('card');
    orb.style.background = acc;

    const tl = gsap.timeline({{ paused: true }});
    const exitT = Math.max(0.45, dur - 0.16);

    function el(tag, cls, txt) {{
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (txt !== undefined && txt !== null) node.textContent = String(txt);
      return node;
    }}

    function makeBadge(label, colorHex) {{
      const b = el('div', 'badge-pill');
      b.style.background = colorHex + '22';
      b.style.border = '1.5px solid ' + colorHex + '66';
      b.style.color = colorHex;
      const d = el('span', 'badge-dot');
      d.style.background = colorHex;
      d.style.boxShadow = '0 0 16px ' + colorHex;
      b.append(d, el('span', '', label));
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
            sp.style.textShadow = '0 0 34px ' + heroColor + '55';
          }}
          if (wt.is_main && withMarker) {{
            const mk = el('span', 'hl-marker-bar');
            sp.appendChild(mk);
            tl.to(mk, {{ scaleX: 1, duration: 0.34, ease: 'power3.out' }}, Math.max(0.08, Number(wt.rel_s || 0) + 0.05));
          }}
          r.appendChild(sp);
          tl.to(sp, {{
            opacity: 1, y: 0, scale: 1,
            duration: 0.28, ease: 'back.out(1.75)'
          }}, Math.max(0.04, Number(wt.rel_s || 0)));
        }});
        stack.appendChild(r);
      }});
      parent.appendChild(stack);
    }}

    tl.to(card, {{ opacity: 1, y: 0, scale: 1, duration: 0.30, ease: 'back.out(1.45)' }}, 0.0);

    if (fx === 'hf-money-odometer' && v.has_number) {{
      card.style.borderColor = acc + '55';
      card.appendChild(makeBadge(v.eyebrow || 'META DE FATURAMENTO', acc));
      const numEl = el('div', '', (v.prefix || '') + '0' + (v.suffix || ''));
      numEl.style.cssText = 'margin-top:28px;font-family:HFDisplay,sans-serif;font-size:122px;font-weight:900;color:#FFF;letter-spacing:-0.03em;line-height:1;font-variant-numeric:tabular-nums;text-shadow:0 0 42px ' + acc + '55;';
      card.appendChild(numEl);

      const subEl = el('div', '', v.subtitle || '');
      subEl.style.cssText = 'margin-top:16px;font-size:36px;font-weight:700;color:rgba(255,255,255,0.76);letter-spacing:0.08em;text-transform:uppercase;opacity:0;transform:translateY(14px);';
      card.appendChild(subEl);

      const svgNS = 'http://www.w3.org/2000/svg';
      const cw = el('div'); cw.style.cssText = 'margin-top:38px;width:100%;height:145px;';
      const svg = document.createElementNS(svgNS, 'svg');
      svg.setAttribute('viewBox', '0 0 760 140');
      svg.style.cssText = 'width:100%;height:100%;overflow:visible;';
      svg.innerHTML = `
        <defs><linearGradient id="ag" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${{acc}}" stop-opacity="0.38"/>
          <stop offset="100%" stop-color="${{acc}}" stop-opacity="0.0"/>
        </linearGradient></defs>
        <path id="ap" d="M 0 128 C 150 122, 240 94, 370 80 C 500 66, 590 28, 748 12 L 748 140 L 0 140 Z" fill="url(#ag)" opacity="0"/>
        <path id="lp" d="M 0 128 C 150 122, 240 94, 370 80 C 500 66, 590 28, 748 12" fill="none" stroke="${{acc}}" stroke-width="7.5" stroke-linecap="round" stroke-dasharray="900" stroke-dashoffset="900"/>
        <circle id="td" cx="748" cy="12" r="11" fill="${{acc}}" opacity="0"/>
      `;
      cw.appendChild(svg);
      card.appendChild(cw);

      const st = {{ val: 0 }};
      const target = Number(v.amount || 10000);
      const rollDur = Math.max(0.55, Math.min(1.45, Number(v.num_land_t || 1.0)));
      tl.to(st, {{
        val: target, duration: rollDur, ease: 'power3.out',
        onUpdate: () => {{
          const cur = Number.isInteger(target) ? Math.round(st.val).toLocaleString('pt-BR') : st.val.toFixed(1).replace('.', ',');
          numEl.textContent = (v.prefix || '') + cur + (v.suffix || '');
        }}
      }}, 0.08);
      tl.to(subEl, {{ opacity: 1, y: 0, duration: 0.30, ease: 'power2.out' }}, Math.min(exitT - 0.25, rollDur * 0.62));
      tl.to('#lp', {{ strokeDashoffset: 0, duration: rollDur, ease: 'power2.out' }}, 0.10);
      tl.to('#ap', {{ opacity: 1, duration: 0.55 }}, 0.25);
      tl.to('#td', {{ opacity: 1, scale: 1.25, duration: 0.25, ease: 'back.out(2)' }}, Math.min(exitT - 0.2, rollDur));
    }} else if (fx === 'hf-growth-chart' || (fx === 'hf-money-odometer' && !v.has_number)) {{
      card.style.borderColor = acc + '55';
      const head = el('div'); head.style.cssText = 'display:flex;justify-content:space-between;align-items:center;margin-bottom:34px;';
      head.appendChild(makeBadge('CRESCIMENTO & ESCALA', acc));
      const upTag = el('div', '', '+ ALTA');
      upTag.style.cssText = 'font-family:HFDisplay,sans-serif;font-size:28px;font-weight:900;color:' + acc + ';';
      head.appendChild(upTag);
      card.appendChild(head);

      appendWordRows(card, v.line1, v.line2, acc, false);

      const barsWrap = el('div');
      barsWrap.style.cssText = 'margin-top:44px;height:180px;display:flex;align-items:flex-end;gap:24px;padding:0 16px;';
      [34, 48, 62, 80, 100].forEach((hPct, bi) => {{
        const bar = el('div');
        const isLast = bi === 4;
        bar.style.cssText = `flex:1;height:${{hPct}}%;border-radius:16px 16px 6px 6px;transform-origin:bottom center;transform:scaleY(0);background:${{isLast ? acc : acc + '44'}};border:1.5px solid ${{acc + '88'}};box-shadow:${{isLast ? '0 0 32px ' + acc + '66' : 'none'}};`;
        barsWrap.appendChild(bar);
        tl.to(bar, {{ scaleY: 1, duration: 0.42, ease: 'back.out(1.5)' }}, 0.10 + bi * 0.11);
      }});
      card.appendChild(barsWrap);
    }} else if (fx === 'hf-search-spotlight') {{
      card.style.borderColor = acc + '66';
      card.style.padding = '54px 52px';
      card.appendChild(makeBadge('DESTAQUE EM FOCO', acc));

      const sbox = el('div');
      sbox.style.cssText = 'margin-top:32px;display:flex;align-items:center;gap:22px;padding:32px 36px;border-radius:28px;background:rgba(255,255,255,0.06);border:2px solid ' + acc + '88;box-shadow:0 0 40px ' + acc + '26;';
      const icon = el('div');
      icon.style.cssText = 'width:46px;height:46px;flex-shrink:0;display:flex;align-items:center;justify-content:center;';
      icon.innerHTML = `<svg viewBox="0 0 24 24" width="44" height="44" fill="none" stroke="${{acc}}" stroke-width="2.6" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><line x1="16.5" y1="16.5" x2="21.5" y2="21.5"/></svg>`;
      const typed = el('div', '', '');
      typed.style.cssText = 'flex:1;font-family:HFDisplay,sans-serif;font-size:50px;font-weight:800;color:#FFF;line-height:1.18;';
      const caret = el('span', '', '|');
      caret.style.cssText = 'color:' + acc + ';font-weight:400;margin-left:4px;';
      sbox.append(icon, typed, caret);
      card.appendChild(sbox);

      const fullStr = String(v.full_text || '');
      const typeDur = Math.max(0.45, Math.min(dur - 0.45, dur * 0.68));
      const stT = {{ n: 0 }};
      tl.to(stT, {{
        n: fullStr.length, duration: typeDur, ease: 'none',
        onUpdate: () => {{ typed.textContent = fullStr.slice(0, Math.round(stT.n)); }}
      }}, 0.08);
    }} else if (fx === 'hf-checklist-steps') {{
      card.style.borderColor = acc + '55';
      card.appendChild(makeBadge('PONTO VERIFICADO', acc));
      const list = el('div');
      list.style.cssText = 'margin-top:34px;display:flex;flex-direction:column;gap:22px;';
      const rows = (v.line2 && v.line2.length) ? [v.line1, v.line2] : [v.line1];
      rows.forEach((rArr, ri) => {{
        if (!rArr || !rArr.length) return;
        const item = el('div');
        item.style.cssText = 'display:flex;align-items:center;gap:24px;padding:28px 32px;border-radius:26px;background:rgba(255,255,255,0.05);border:1.5px solid rgba(255,255,255,0.12);opacity:0;transform:translateX(-26px);';
        const chk = el('div');
        chk.style.cssText = 'width:58px;height:58px;border-radius:18px;display:flex;align-items:center;justify-content:center;background:' + acc + ';box-shadow:0 0 24px ' + acc + '66;transform:scale(0);flex-shrink:0;';
        chk.innerHTML = '<svg viewBox="0 0 24 24" width="32" height="32" fill="none" stroke="#04120a" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 12.5 9.5 18 20 6.5"/></svg>';
        const txt = el('div', '', rArr.map((x) => x.w).join(' '));
        const hasHero = rArr.some((x) => x.is_main);
        txt.style.cssText = 'flex:1;font-family:' + (hasHero ? 'HFDisplay' : 'HFSans') + ',sans-serif;font-size:' + (hasHero ? '52px' : '44px') + ';font-weight:' + (hasHero ? '900' : '600') + ';color:' + (hasHero ? '#FFF' : '#E4E4E7') + ';';
        item.append(chk, txt);
        list.appendChild(item);
        const tStart = Math.max(0.06, Number(rArr[0].rel_s || (ri * 0.35)));
        tl.to(item, {{ opacity: 1, x: 0, duration: 0.28, ease: 'power2.out' }}, tStart);
        tl.to(chk, {{ scale: 1, duration: 0.30, ease: 'back.out(2.1)' }}, tStart + 0.08);
      }});
      card.appendChild(list);
    }} else if (fx === 'hf-alert-pulse') {{
      root.style.background = 'radial-gradient(circle at 50% 48%, rgba(239,68,68,0.20) 0%, #090304 68%)';
      card.style.borderColor = 'rgba(239,68,68,0.48)';
      const top = el('div'); top.style.cssText = 'display:flex;justify-content:center;margin-bottom:30px;';
      top.appendChild(makeBadge('ATENÇÃO · PONTO CRÍTICO', '#EF4444'));
      card.appendChild(top);
      appendWordRows(card, v.line1, v.line2, '#FF5A67', false);
    }} else {{
      // hf-editorial-highlight (Warm Magazine Paper + Realistic Brush Highlighter)
      root.classList.add('theme-paper');
      orb.style.opacity = '0.0';
      const top = el('div'); top.style.cssText = 'display:flex;justify-content:center;margin-bottom:28px;';
      top.appendChild(makeBadge('NOTA EDITORIAL', '#B45309'));
      card.appendChild(top);
      appendWordRows(card, v.line1, v.line2, '#111827', true);
    }}

    // Crisp fast exit right at phrase end so scene NEVER lingers over the speaker's face!
    tl.to(card, {{ opacity: 0, y: -22, scale: 0.96, duration: 0.14, ease: 'power2.in' }}, exitT);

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
    """Fast (<2s), low-RAM startup preflight verifying Node + headless Chromium + FFmpeg 9.1 without starving live renders."""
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
        if is_hyperframes_available():
            try:
                ff_ok = bool(ffmpeg_bin) and subprocess.run(
                    [ffmpeg_bin, "-version"], capture_output=True, text=True, timeout=8
                ).returncode == 0
                if not ff_ok:
                    LAST_HF_ERROR = "ffmpeg"
                else:
                    browser_path = (
                        os.environ.get("HYPERFRAMES_BROWSER_PATH")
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
                        b_args = [browser_path, "--headless=new", "--disable-gpu", "--dump-dom", "about:blank"]
                        if platform.system() == "Linux":
                            b_args[1:1] = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]
                        br = subprocess.run(b_args, capture_output=True, text=True, timeout=15)
                        ok = br.returncode == 0
                        if not ok:
                            LAST_HF_ERROR = _classify_hf_error((br.stderr or "") + "\n" + (br.stdout or ""))
                    else:
                        # Managed or user-profile Chrome on Windows/macOS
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
        _SELFTEST_CACHE = {"ok": bool(ok), "category": cat, "secs": secs}
        print(f"[HyperFrames] selftest ok={ok} category={cat or 'none'} secs={secs}")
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
        vars_obj = build_scene_variables(cap, fx_id, cs, ce, accent_hex=accent_hex)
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

        browser_path = env.get("HYPERFRAMES_BROWSER_PATH") or env.get("PUPPETEER_EXECUTABLE_PATH") or ""
        if not browser_path:
            for cand in ("/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"):
                if Path(cand).exists():
                    browser_path = cand
                    break
        if browser_path:
            env["HYPERFRAMES_BROWSER_PATH"] = browser_path
            env["PUPPETEER_EXECUTABLE_PATH"] = browser_path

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

        cmd = [
            node_exe,
            str(HF_CLI_MJS),
            "render",
            "--low-memory-mode",
            "--no-browser-gpu",
            "--page-motion-blur", "off",
            "--frames-cache-dir", "off",
            "-q", "looks",
            "--variables-file", str(vars_path),
            "-o", str(out_mp4),
            str(work_dir),
        ]
        timeout_s = min(240, max(150, int(dur * 60)))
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
