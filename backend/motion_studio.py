"""
Dynamic Motion Graphics, 3D Cards, Auto Punch-In & Pexels B-Roll Studio (v42) for EU EDITO:
- 36 MIT-licensed Microsoft Fluent 3D PNG icons (assets/icons3d/)
- Studio-grade frosted glassmorphism Motion Cards rendered via resvg-py (stat / callout / cta)
- Fast CPU-friendly Auto Punch-In camera motion centered on speaker's face (zero zoompan lag!)
- Subtle cinematic Focus Vignette windows
- Optional 100% free Pexels HD vertical B-roll fetcher (20k req/mo commercial license)
"""
import io
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT_DIR / "fonts"
ICONS3D_DIR = ROOT_DIR / "assets" / "icons3d"

AVAILABLE_ICONS = [
    "fire", "rocket", "money_wings", "coin", "chart_up", "chart_down",
    "brain", "bulb", "warning", "check", "cross", "clock", "stopwatch", "hourglass",
    "trophy", "medal", "crown", "gem", "sparkles", "zap", "star", "party",
    "camera", "clapper", "phone", "laptop", "mic", "megaphone", "bookmark",
    "bell", "speech", "heart", "thumbs_up", "muscle", "handshake",
    "lock", "shield", "key", "magnet", "pin", "gift", "books", "globe",
    "calendar", "eyes", "hundred", "exploding_head",
]

CARD_STYLES = [
    {"id": "stat", "name": "Métrica 3D", "desc": "Número grande em destaque", "default_accent": "#22C55E", "default_icon": "money_wings"},
    {"id": "callout", "name": "Glass Destaque", "desc": "Card escuro com barra lateral", "default_accent": "#38BDF8", "default_icon": "sparkles"},
    {"id": "step", "name": "Passo Numerado", "desc": "Tag superior + título forte", "default_accent": "#FACC15", "default_icon": "rocket"},
    {"id": "alert", "name": "Alerta / Erro", "desc": "Card urgente vermelho/âmbar", "default_accent": "#EF4444", "default_icon": "warning"},
    {"id": "checklist", "name": "Checklist Prova", "desc": "Verificado esmeralda", "default_accent": "#10B981", "default_icon": "check"},
    {"id": "quote", "name": "Editorial Claro", "desc": "Cartão claro estilo Apple", "default_accent": "#6366F1", "default_icon": "bulb"},
    {"id": "notif", "name": "Notificação Push", "desc": "Estilo alerta iOS no topo", "default_accent": "#38BDF8", "default_icon": "bell"},
    {"id": "cta", "name": "CTA Final", "desc": "Cápsula de conversão", "default_accent": "#22C55E", "default_icon": "bookmark"},
]

VALID_CARD_KINDS = {s["id"] for s in CARD_STYLES}


def resolve_icon3d_path(icon_id: str) -> Path | None:
    slug = (icon_id or "").strip().lower()
    if slug not in AVAILABLE_ICONS:
        slug = "sparkles"
    p = ICONS3D_DIR / f"{slug}.png"
    if p.exists() and p.stat().st_size > 500:
        return p
    # Fallback to any available icon
    for alt in ("sparkles", "fire", "rocket"):
        ap = ICONS3D_DIR / f"{alt}.png"
        if ap.exists():
            return ap
    return None


def get_motion_catalog():
    """Return UI-ready list of 3D icons, card styles & motion capabilities."""
    icons = [slug for slug in AVAILABLE_ICONS if (ICONS3D_DIR / f"{slug}.png").exists()]
    return {
        "icons3d": [{"id": s, "url": f"/assets/icons3d/{s}.png"} for s in icons],
        "card_styles": CARD_STYLES,
        "pexels_ready": bool((os.environ.get("PEXELS_API_KEY") or "").strip()),
    }


def render_motion_card_png(
    out_path: str,
    kind: str = "callout",
    title: str = "",
    subtitle: str = "",
    icon_id: str = "sparkles",
    accent_hex: str = "#FACC15",
    video_width: int = 1080,
) -> tuple[int, int]:
    """
    Render a razor-sharp studio Motion Card RGBA PNG with an embedded Microsoft Fluent 3D PNG icon
    using resvg-py + Pillow compositing. Supports 8 visual styles:
    stat, callout, cta, step, alert, checklist, quote, notif.
    Returns (card_width, card_height) scaled proportionally to `video_width`.
    """
    import resvg_py

    kind_norm = (kind or "callout").strip().lower()
    if kind_norm not in VALID_CARD_KINDS:
        kind_norm = "callout"

    acc = (accent_hex or "#FACC15").strip()
    if not acc.startswith("#") or len(acc) != 7:
        acc = "#FACC15"

    scale = max(0.45, min(2.0, float(video_width or 1080) / 1080.0))
    t_main = (title or "DESTAQUE").strip()[:30]
    t_sub = (subtitle or "").strip()[:40]

    # Design on crisp 1080-base virtual canvas, then rasterize at target scale
    if kind_norm == "stat":
        cw_base = min(860, max(480, int(max(len(t_main) * 34, len(t_sub) * 19) + 225)))
        ch_base = 178
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 88, pad + ch_base // 2
        txt_x = pad + 174
        title_fs = min(64, max(38, int((cw_base - 210) / max(1, len(t_main) * 0.62))))
        sub_fs = min(28, max(20, int((cw_base - 210) / max(1, len(t_sub) * 0.56)))) if t_sub else 24
        title_y = pad + (92 if t_sub else 110)
        sub_y = pad + 136
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgS" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B1118" stop-opacity="0.93"/>
      <stop offset="100%" stop-color="#05080D" stop-opacity="0.96"/>
    </linearGradient>
    <radialGradient id="glS" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{acc}" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="{acc}" stop-opacity="0.0"/>
    </radialGradient>
    <filter id="shS" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.58"/>
    </filter>
  </defs>
  <g filter="url(#shS)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="34" fill="url(#bgS)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="34" fill="none" stroke="{acc}" stroke-width="3" stroke-opacity="0.78"/>
  </g>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="62" fill="url(#glS)"/>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="48" fill="#FFFFFF" fill-opacity="0.07" stroke="{acc}" stroke-width="2" stroke-opacity="0.5"/>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" letter-spacing="-1" fill="{acc}">{xml_escape(t_main.upper())}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" letter-spacing="1.2" fill="#F1F5F9" opacity="0.92">{xml_escape(t_sub.upper())}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 88

    elif kind_norm == "step":
        eyebrow = (t_sub or "PASSO CHAVE").upper()[:24]
        cw_base = min(860, max(500, int(max(len(t_main) * 28, len(eyebrow) * 19 + 40) + 220)))
        ch_base = 172
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 86, pad + ch_base // 2
        txt_x = pad + 168
        badge_w = min(cw_base - 200, max(150, int(len(eyebrow) * 16 + 44)))
        title_fs = min(44, max(28, int((cw_base - 200) / max(1, len(t_main) * 0.59))))
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgSt" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0E131D" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#151C2B" stop-opacity="0.96"/>
    </linearGradient>
    <filter id="shSt" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.58"/>
    </filter>
  </defs>
  <g filter="url(#shSt)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="30" fill="url(#bgSt)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="30" fill="none" stroke="{acc}" stroke-width="2.5" stroke-opacity="0.65"/>
  </g>
  <rect x="{pad + 30}" y="{pad + 30}" width="112" height="112" rx="24" fill="{acc}" fill-opacity="0.16" stroke="{acc}" stroke-width="2" stroke-opacity="0.45"/>
  <rect x="{txt_x}" y="{pad + 30}" width="{badge_w}" height="38" rx="19" fill="{acc}"/>
  <text x="{txt_x + badge_w // 2}" y="{pad + 56}" text-anchor="middle" font-family="Poppins" font-weight="800" font-size="20" letter-spacing="1.2" fill="#090D14">{xml_escape(eyebrow)}</text>
  <text x="{txt_x}" y="{pad + 126}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#FFFFFF">{xml_escape(t_main)}</text>
</svg>"""
        icon_size_base = 82

    elif kind_norm == "alert":
        a_col = acc if acc.upper() in ("#EF4444", "#F97316", "#F59E0B", "#E11D48") else "#EF4444"
        cw_base = min(860, max(500, int(max(len(t_main) * 29, len(t_sub) * 19) + 220)))
        ch_base = 160
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 84, pad + ch_base // 2
        txt_x = pad + 160
        title_fs = min(44, max(28, int((cw_base - 196) / max(1, len(t_main) * 0.60))))
        sub_fs = min(25, max(19, int((cw_base - 196) / max(1, len(t_sub) * 0.55)))) if t_sub else 22
        title_y = pad + (78 if t_sub else 96)
        sub_y = pad + 120
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgAl" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#22090D" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#130608" stop-opacity="0.97"/>
    </linearGradient>
    <radialGradient id="glAl" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{a_col}" stop-opacity="0.48"/>
      <stop offset="100%" stop-color="{a_col}" stop-opacity="0.0"/>
    </radialGradient>
    <filter id="shAl" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.62"/>
    </filter>
  </defs>
  <g filter="url(#shAl)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="28" fill="url(#bgAl)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="28" fill="none" stroke="{a_col}" stroke-width="3.2" stroke-opacity="0.88"/>
    <rect x="{pad + 34}" y="{pad}" width="{cw_base - 68}" height="7" rx="3.5" fill="{a_col}"/>
  </g>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="56" fill="url(#glAl)"/>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="45" fill="{a_col}" fill-opacity="0.22"/>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#FFFFFF">{xml_escape(t_main.upper())}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" fill="#FCA5A5">{xml_escape(t_sub)}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 80

    elif kind_norm == "checklist":
        c_col = acc if acc.upper() in ("#22C55E", "#10B981", "#14B8A6", "#34D399") else "#10B981"
        cw_base = min(860, max(500, int(max(len(t_main) * 28, len(t_sub) * 19) + 220)))
        ch_base = 160
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 84, pad + ch_base // 2
        txt_x = pad + 160
        title_fs = min(42, max(28, int((cw_base - 196) / max(1, len(t_main) * 0.59))))
        sub_fs = min(25, max(19, int((cw_base - 196) / max(1, len(t_sub) * 0.54)))) if t_sub else 22
        title_y = pad + (78 if t_sub else 96)
        sub_y = pad + 120
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgCk" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#061D14" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#0A281C" stop-opacity="0.96"/>
    </linearGradient>
    <filter id="shCk" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.58"/>
    </filter>
  </defs>
  <g filter="url(#shCk)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="30" fill="url(#bgCk)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="30" fill="none" stroke="{c_col}" stroke-width="3" stroke-opacity="0.82"/>
  </g>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="46" fill="{c_col}" fill-opacity="0.22" stroke="{c_col}" stroke-width="2" stroke-opacity="0.55"/>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#ECFDF5">{xml_escape(t_main)}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" fill="#6EE7B7">{xml_escape(t_sub)}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 80

    elif kind_norm == "quote":
        # Light editorial Apple-style frosted ivory card for crisp contrast on dark videos!
        cw_base = min(860, max(500, int(max(len(t_main) * 28, len(t_sub) * 19) + 220)))
        ch_base = 160
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 88, pad + ch_base // 2
        txt_x = pad + 164
        title_fs = min(42, max(28, int((cw_base - 200) / max(1, len(t_main) * 0.59))))
        sub_fs = min(25, max(19, int((cw_base - 200) / max(1, len(t_sub) * 0.55)))) if t_sub else 22
        title_y = pad + (78 if t_sub else 96)
        sub_y = pad + 120
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgQt" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.96"/>
      <stop offset="100%" stop-color="#F1F5F9" stop-opacity="0.96"/>
    </linearGradient>
    <filter id="shQt" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="12" stdDeviation="14" flood-color="#000000" flood-opacity="0.45"/>
    </filter>
  </defs>
  <g filter="url(#shQt)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="30" fill="url(#bgQt)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="30" fill="none" stroke="{acc}" stroke-width="2.5" stroke-opacity="0.45"/>
    <rect x="{pad + 14}" y="{pad + 26}" width="10" height="{ch_base - 52}" rx="5" fill="{acc}"/>
  </g>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="45" fill="{acc}" fill-opacity="0.14"/>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#0F172A">{xml_escape(t_main)}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" fill="#475569">{xml_escape(t_sub)}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 80

    elif kind_norm == "notif":
        # Sleek iOS-style floating glass push notification banner
        cw_base = min(900, max(580, int(max(len(t_main) * 28, len(t_sub) * 19) + 295)))
        ch_base = 166
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 82, pad + ch_base // 2
        txt_x = pad + 158
        title_fs = min(38, max(26, int((cw_base - 245) / max(1, len(t_main) * 0.58))))
        sub_fs = min(26, max(20, int((cw_base - 200) / max(1, len(t_sub) * 0.54)))) if t_sub else 22
        title_y = pad + (74 if t_sub else 96)
        sub_y = pad + 118
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgNf" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#1E293B" stop-opacity="0.93"/>
      <stop offset="100%" stop-color="#0F172A" stop-opacity="0.95"/>
    </linearGradient>
    <filter id="shNf" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="12" stdDeviation="14" flood-color="#000000" flood-opacity="0.56"/>
    </filter>
  </defs>
  <g filter="url(#shNf)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="36" fill="url(#bgNf)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="36" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-opacity="0.28"/>
  </g>
  <rect x="{pad + 30}" y="{pad + 31}" width="104" height="104" rx="26" fill="{acc}" fill-opacity="0.22" stroke="#FFFFFF" stroke-width="1.5" stroke-opacity="0.25"/>
  <text x="{pad + cw_base - 34}" y="{pad + 54}" text-anchor="end" font-family="Poppins" font-weight="800" font-size="20" fill="#94A3B8">agora</text>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#FFFFFF">{xml_escape(t_main)}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" fill="#CBD5E1">{xml_escape(t_sub)}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 78

    elif kind_norm == "cta":
        cw_base = min(860, max(500, int(max(len(t_main) * 26, len(t_sub) * 19) + 215)))
        ch_base = 152
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 80, pad + ch_base // 2
        txt_x = pad + 154
        title_fs = min(40, max(28, int((cw_base - 190) / max(1, len(t_main) * 0.58))))
        sub_fs = min(25, max(19, int((cw_base - 190) / max(1, len(t_sub) * 0.54)))) if t_sub else 22
        title_y = pad + (74 if t_sub else 90)
        sub_y = pad + 114
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgC" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#07120C" stop-opacity="0.94"/>
      <stop offset="100%" stop-color="#0D1F15" stop-opacity="0.95"/>
    </linearGradient>
    <filter id="shC" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.58"/>
    </filter>
  </defs>
  <g filter="url(#shC)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="{ch_base//2}" fill="url(#bgC)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="{ch_base//2}" fill="none" stroke="{acc}" stroke-width="3.5" stroke-opacity="0.90"/>
  </g>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="45" fill="{acc}" fill-opacity="0.20"/>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#FFFFFF">{xml_escape(t_main)}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" fill="{acc}">{xml_escape(t_sub)}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 76

    else:  # "callout"
        cw_base = min(860, max(480, int(max(len(t_main) * 28, len(t_sub) * 19) + 215)))
        ch_base = 156
        pad = 24
        W, H = cw_base + pad * 2, ch_base + pad * 2
        icon_cx, icon_cy = pad + 84, pad + ch_base // 2
        txt_x = pad + 158
        title_fs = min(44, max(28, int((cw_base - 190) / max(1, len(t_main) * 0.60))))
        sub_fs = min(26, max(19, int((cw_base - 190) / max(1, len(t_sub) * 0.55)))) if t_sub else 22
        title_y = pad + (76 if t_sub else 94)
        sub_y = pad + 116
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bgE" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0D1117" stop-opacity="0.93"/>
      <stop offset="100%" stop-color="#141923" stop-opacity="0.95"/>
    </linearGradient>
    <filter id="shE" x="-15%" y="-15%" width="130%" height="140%">
      <feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000000" flood-opacity="0.56"/>
    </filter>
  </defs>
  <g filter="url(#shE)">
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="28" fill="url(#bgE)"/>
    <rect x="{pad}" y="{pad}" width="{cw_base}" height="{ch_base}" rx="28" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-opacity="0.22"/>
    <rect x="{pad}" y="{pad + 26}" width="10" height="{ch_base - 52}" rx="5" fill="{acc}"/>
  </g>
  <circle cx="{icon_cx}" cy="{icon_cy}" r="45" fill="#FFFFFF" fill-opacity="0.09"/>
  <text x="{txt_x}" y="{title_y}" font-family="Montserrat" font-weight="800" font-size="{title_fs}" fill="#FFFFFF">{xml_escape(t_main)}</text>
  {f'<text x="{txt_x}" y="{sub_y}" font-family="Poppins" font-weight="800" font-size="{sub_fs}" fill="#CBD5E1">{xml_escape(t_sub)}</text>' if t_sub else ''}
</svg>"""
        icon_size_base = 80

    out_w = max(120, int(round(W * scale)))
    out_h = max(48, int(round(H * scale)))
    png_bytes = resvg_py.svg_to_bytes(
        svg_string=svg,
        width=out_w,
        height=out_h,
        font_dirs=[str(FONTS_DIR)],
    )
    card_img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")

    # Composite crisp Microsoft Fluent 3D PNG icon right into the glowing icon badge!
    icon_p = resolve_icon3d_path(icon_id)
    if icon_p:
        try:
            ic_sz = max(28, int(round(icon_size_base * scale)))
            ic_im = Image.open(icon_p).convert("RGBA")
            ic_im.thumbnail((ic_sz, ic_sz), Image.Resampling.LANCZOS)
            ix = int(round(icon_cx * scale - ic_im.width / 2))
            iy = int(round(icon_cy * scale - ic_im.height / 2))
            card_img.alpha_composite(ic_im, (ix, iy))
        except Exception:
            pass

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    card_img.save(str(out_path), format="PNG", optimize=True)
    return card_img.size


def compute_punch_in_windows(cut_seams: list[float], total_dur: float, mode: str = "subtle", backdrop_windows=None) -> list[tuple[float, float]]:
    """
    Build alternating Auto Punch-In camera windows (1.00x <-> 1.075x) aligned with
    decupagem cut seams (or clean 3.8s-4.6s editorial beats when few cuts exist).
    Skips overlapping fullscreen backdrop plate intervals cleanly.
    """
    if mode in ("off", "none", "") or total_dur < 3.2:
        return []

    # Build cut-aligned segments
    pts = [0.0]
    for tc in sorted(set(round(float(x), 2) for x in (cut_seams or []))):
        if 1.6 < tc < total_dur - 1.2 and (tc - pts[-1]) >= 2.2:
            pts.append(tc)
    if len(pts) < 3:
        # Few cuts -> create gentle editorial camera beats every ~4.0s
        step = 3.8 if mode == "viral" else 4.6
        pts = [0.0]
        cur = step
        while cur < total_dur - 1.5:
            pts.append(round(cur, 2))
            cur += step
    pts.append(round(total_dur, 2))

    # Alternate zoomed-in segments (every 2nd beat: 1, 3, 5...)
    wins = []
    for i in range(1, len(pts) - 1, 2):
        ws, we = pts[i], pts[i + 1]
        if we - ws < 1.2:
            continue
        # Don't zoom on top of fullscreen opaque backdrop scenes
        if backdrop_windows:
            overlap_bd = any(not (we <= float(b[0]) or ws >= float(b[1])) for b in backdrop_windows)
            if overlap_bd:
                continue
        wins.append((round(ws, 3), round(we, 3)))
    return wins[:12]


def fetch_pexels_broll(query: str, out_mp4: str, max_bytes: int = 14 * 1024 * 1024) -> str | None:
    """
    Fetch a commercial-safe HD vertical B-roll clip from Pexels API (free 20k req/mo).
    Returns path string if successful, or None cleanly if PEXELS_API_KEY is unset or unavailable.
    """
    api_key = (os.environ.get("PEXELS_API_KEY") or "").strip()
    if not api_key or not (query or "").strip():
        return None
    try:
        q = urllib.parse.quote(query.strip()[:60])
        url = f"https://api.pexels.com/v1/videos/search?query={q}&orientation=portrait&per_page=4&size=medium"
        req = urllib.request.Request(url, headers={"Authorization": api_key, "User-Agent": "eu-edito/1.0"})
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read())
        vids = data.get("videos") or []
        if not vids:
            return None
        chosen_link = None
        for v in vids:
            files = v.get("video_files") or []
            # Prefer crisp 720p/1080p MP4 (lightweight & fast to download)
            mp4s = [f for f in files if (f.get("file_type") == "video/mp4") and f.get("link") and int(f.get("width") or 0) <= 1080]
            mp4s.sort(key=lambda f: abs(int(f.get("width") or 720) - 720))
            if mp4s:
                chosen_link = mp4s[0]["link"]
                break
        if not chosen_link:
            return None

        Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
        dreq = urllib.request.Request(chosen_link, headers={"User-Agent": "eu-edito/1.0"})
        total = 0
        with urllib.request.urlopen(dreq, timeout=25) as dr, open(out_mp4, "wb") as f:
            while True:
                chunk = dr.read(131072)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return None
                f.write(chunk)
        return str(out_mp4) if Path(out_mp4).exists() and Path(out_mp4).stat().st_size > 25_000 else None
    except Exception as e:
        print("Pexels B-roll fetch skipped:", e)
        return None
