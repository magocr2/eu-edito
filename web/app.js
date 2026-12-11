if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

const $ = (id) => document.getElementById(id);
const PV = window.EuEditoPreview;
let _flashTimer = null;
function flash(msg) {
  const hint = $('pvStageHint');
  if (hint) {
    const prev = hint.dataset.base || hint.textContent;
    if (!hint.dataset.base) hint.dataset.base = prev;
    hint.textContent = msg;
    clearTimeout(_flashTimer);
    _flashTimer = setTimeout(() => { hint.textContent = hint.dataset.base || 'Arraste a legenda ou use A-/A+'; }, 2200);
  }
}

let selectedFile = null;
let selectedFiles = []; // [{ file, name, sizeMB, duration, thumbUrl }]
let currentTakeRanges = [];
let currentKeepRanges = [];
let appendVideoMode = false;
const LEGACY_STYLE_MAP = { 'apple-glass': 'frosted-glass', 'apple-keynote': 'titanium-pro' };
function normStyleId(sid) {
  const s = (sid || 'frosted-glass').trim();
  return LEGACY_STYLE_MAP[s] || s;
}
let selectedStyle = 'frosted-glass';
let selectedAlign = 'center';
let selectedFinish = 'glass';
let selectedFx = 'auto';
let draftFx = 'underline';
let isDraftFxPreviewing = false;
let selectedLines = 3;
let selectedRhythm = 'natural';
let selectedResolution = '1080p';
let selectedColorFilter = 'none';
let activePresetId = '';
let autoPendingPreset = null;
let autoReviewPending = false;
let activePreviewCaptionIdx = -1;
let fxPickedTarget = null; // { cardIdx, wordIndices: [] }

let deferredPrompt = null;
let lastVideoUrl = '';
let cachedVideoBlob = null;
let cachedShareFile = null;
let currentJobId = '';
let currentCaptions = [];
let flowStage = 'transcribe';
let maxExportRes = '4k';
let currentStep = 1;
let videoUnlocked = false;
let selectedAiProfile = 'viral';

const _WRAP_FX_SET = new Set(['circle', 'circle-open', 'circle-ring', 'hand-circle', 'box-draw', 'brackets', 'cam-frame', 'glow-neon']);
const _LINE_FX_SET = new Set(['underline', 'underline-double', 'underline-wave', 'underline-glow', 'top-bar-line', 'hand-underline', 'pill', 'bar', 'hand-mark', 'strike-diag', 'arrow-curved', 'arrow-straight', 'arrow-angled', 'arrow']);
const FX_LABELS = {
  'underline': 'Sublinhado Fino', 'underline-glow': 'Sublinhado Neon', 'underline-double': 'Duplo Fino',
  'underline-wave': 'Onda Animada', 'top-bar-line': 'Linha Superior', 'pill': 'Faixa Colorida',
  'strike': 'Riscado Fino', 'strike-diag': 'Risco Diagonal',
  'circle': 'Círculo Animado', 'circle-open': 'Círculo Aberto', 'circle-ring': 'Anel Duplo',
  'cam-frame': 'Mira Foco', 'box-draw': 'Moldura', 'brackets': 'Colchetes',
  'hand-circle': 'Círculo à Mão', 'hand-underline': 'Caneta Fina', 'hand-mark': 'Marca-Texto', 'glow-neon': 'Moldura Neon',
  'arrow-curved': 'Seta Curva', 'arrow-straight': 'Seta Reta', 'arrow-angled': 'Seta Angular',
  'blur-focus': 'Desfoque Cinema', 'contrast-flash': 'Cena P&B Preta', 'contrast-white': 'Cena P&B Branca', 'spotlight-dim': 'Holofote Escuro',
  'duotone-noir': 'Cinema P&B + Cor', 'freeze-zoom': 'Zoom Impacto', 'glitch-shift': 'Glitch RGB',
  'flash-impact': 'Flash Viral', 'obsidian-gold': 'Impacto Dourado', 'crimson-alert': 'Alerta & Urgência',
  'emerald-win': 'Virada & Conquista', 'sapphire-tech': 'Azul Profundo', 'violet-dream': 'Roxo Neon',
  'editorial-paper': 'Papel Editorial',
  'hf-money-odometer': 'Odômetro R$ (Motion Pro)',
  'hf-growth-chart': 'Gráfico de Alta (Motion Pro)',
  'hf-kpi-ring': 'Anel Performance % (Motion Pro)',
  'hf-roi-multiplier': 'Multiplicador Escala (Motion Pro)',
  'hf-versus-split': 'Antes × Depois (Motion Pro)',
  'hf-myth-truth': 'Mito × Verdade (Motion Pro)',
  'hf-timeline-steps': 'Linha do Tempo (Motion Pro)',
  'hf-checklist-steps': 'Checklist Verificada (Motion Pro)',
  'hf-search-spotlight': 'Busca em Destaque (Motion Pro)',
  'hf-chat-notification': 'Notificação Viva (Motion Pro)',
  'hf-kinetic-shutters': 'Tipografia Cinética (Motion Pro)',
  'hf-quote-editorial': 'Citação Autoridade (Motion Pro)',
  'hf-editorial-highlight': 'Grifo de Revista (Motion Pro)',
  'hf-alert-pulse': 'Alerta Crítico (Motion Pro)',
  'hf-focus-frame': 'Mira & HUD Óptico (Motion Pro)',
  'hf-launchpad-cta': 'Botão CTA + Clique (Motion Pro)',
  'hf-stat-pills': 'Pilha de Métricas (Motion Pro)',
  'hf-browser-card': 'Card Navegador / App (Motion Pro)',
  'hf-social-proof': 'Prova Social 5★ (Motion Pro)',
  'hf-breaking-ticker': 'Destaque Editorial (Motion Pro)',
  'hf-price-anchor': 'Âncora de Valor (Motion Pro)',
  'hf-audio-wave': 'Voz & Frequência (Motion Pro)',
};
let _activePreviewBlobUrl = '';
function setPreviewVideoSrcSafe(srcUrl, isBlob = false) {
  const vid = $('previewVideo');
  if (!vid) return;
  if (_activePreviewBlobUrl && _activePreviewBlobUrl !== srcUrl) {
    try { URL.revokeObjectURL(_activePreviewBlobUrl); } catch {}
    _activePreviewBlobUrl = '';
  }
  if (isBlob) _activePreviewBlobUrl = srcUrl;
  vid.src = srcUrl;
}
function classifyFxGapClass(fxList) {
  const list = (fxList || []).filter((x) => x && x !== 'none');
  if (list.some((x) => _WRAP_FX_SET.has(x))) return ' has-wrap-fx';
  if (list.some((x) => _LINE_FX_SET.has(x))) return ' has-line-fx';
  return '';
}

function ensureNonWhiteAccent(hex, fallback = '#FACC15') {
  if (PV && typeof PV.ensureNonWhiteAccent === 'function') return PV.ensureNonWhiteAccent(hex, fallback);
  const fb = /^#[0-9A-Fa-f]{6}$/.test(String(fallback || '').trim()) ? String(fallback).trim().toUpperCase() : '#FACC15';
  let raw = String(hex || '').trim().replace(/^#/, '');
  if (raw.length === 3) raw = raw.split('').map((c) => c + c).join('');
  if (!/^[0-9A-Fa-f]{6}$/.test(raw)) return fb;
  const r = parseInt(raw.slice(0, 2), 16), g = parseInt(raw.slice(2, 4), 16), b = parseInt(raw.slice(4, 6), 16);
  if (Math.min(r, g, b) >= 198 && (Math.max(r, g, b) - Math.min(r, g, b)) <= 36) return fb;
  return '#' + raw.toUpperCase();
}

function getModelAccentHex() {
  const raw = $('customColorToggle')?.checked
    ? ($('accentColor')?.value || '#FACC15')
    : (PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15');
  return ensureNonWhiteAccent(raw, '#FACC15');
}

function pickAutoAccentForCaptions(caps) {
  const txt = (caps || []).filter((c) => !c.cut).map((c) => c.text || '').join(' ')
    .toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  if (/\b(reais|mil|dinheiro|faturar|lucro|venda|vendas|renda|caixa|preco|dinheiro)\b|r\$/.test(txt)) return '#34D399';
  if (/\b(aplicativo|app|sistema|ferramenta|ia|inteligencia|software|plataforma|site|codigo)\b/.test(txt)) return '#38BDF8';
  return '#FACC15';
}

let isAutoOnlyFlow = false;
function setAutoOnlyUi(active) {
  isAutoOnlyFlow = !!active;
  const step2 = document.querySelector('.wizard-step[data-step="2"]');
  if (step2) {
    const gbox = step2.querySelector('.guide-box');
    const snav = step2.querySelector('.step-nav');
    if (gbox) gbox.hidden = isAutoOnlyFlow;
    if (snav) snav.hidden = isAutoOnlyFlow;
  }
  if ($('cancelAutoReviewBtn')) $('cancelAutoReviewBtn').hidden = isAutoOnlyFlow;
  document.querySelectorAll('#wizardStepper .ws-pill').forEach((pill) => {
    const ps = Number(pill.dataset.step);
    if (ps === 3 || ps === 4) pill.hidden = isAutoOnlyFlow;
  });
}

function syncGfxWordLineField(fxId, savedWordLine = null) {
  const field = $('gfxWordLineField'), toggle = $('gfxWordLineToggle');
  const bSpec = PV.BACKDROP_FX?.[fxId];
  if (field) field.hidden = !bSpec || !!bSpec.hf;
  if (toggle && bSpec && !bSpec.hf) {
    toggle.checked = (typeof savedWordLine === 'boolean') ? savedWordLine : !!(bSpec.lightBg || bSpec.wordLine);
  }
  const pbRow = $('pbThemeRow');
  if (pbRow) {
    const isPb = (fxId === 'contrast-flash' || fxId === 'contrast-white');
    pbRow.hidden = !isPb;
    if (isPb) {
      const activeTheme = (fxId === 'contrast-white') ? 'white' : 'black';
      pbRow.querySelectorAll('[data-pbtheme]').forEach((b) => b.classList.toggle('is-active', b.dataset.pbtheme === activeTheme));
    }
  }
}

function syncStep2Nav() {
  const hasTx = currentCaptions.length > 0;
  const btn = $('step2ActionBtn');
  if (btn) {
    btn.textContent = hasTx ? 'Escolher Legenda →' : '🎙️ Transcrever Vídeo Agora';
  }
  document.querySelectorAll('#wizardStepper .ws-pill').forEach((pill) => {
    const ps = Number(pill.dataset.step);
    pill.disabled = (ps > 1 && !videoUnlocked) || (ps >= 3 && !hasTx);
  });
}

function goToStep(step) {
  const s = Math.max(1, Math.min(5, Number(step) || 1));
  if (s > 1 && !videoUnlocked) return;
  if (s >= 3 && !currentCaptions.length) {
    flash('Transcreva o vídeo primeiro para conferir o texto!');
    if (currentStep !== 2) goToStep(2);
    return;
  }
  currentStep = s;
  // Prévia persistente em todas as seções de edição (Etapas 2 a 5) ou quando há resultado
  const hasResult = $('resultBox') && !$('resultBox').hidden;
  if ($('previewCard')) $('previewCard').hidden = ((s === 1 && !hasResult) || !videoUnlocked);

  document.querySelectorAll('.wizard-step').forEach((sec) => { sec.hidden = Number(sec.dataset.step) !== s; });
  document.querySelectorAll('#wizardStepper .ws-pill').forEach((pill) => {
    const ps = Number(pill.dataset.step);
    pill.disabled = (ps > 1 && !videoUnlocked) || (ps >= 3 && !currentCaptions.length);
    pill.classList.toggle('is-active', ps === s);
    pill.classList.toggle('is-done', videoUnlocked && ps < s);
  });
  syncStep2Nav();

  setStickyVisible(hasResult ? false : s === 5);
  if ($('pvStageHint')) $('pvStageHint').textContent = 'Arraste a legenda ou use A-/A+';
  const stepLabels = [
    'Envie seus vídeos',
    'Decupagem e transcrição',
    'Modelo e estilo das legendas',
    'Efeitos animados nas palavras',
    'Revisão final e exportação',
  ];
  const xpPct = Math.round((s / 5) * 100);
  if ($('wxpLabel')) $('wxpLabel').textContent = `Pergunta ${s} de 5 · ${stepLabels[s - 1] || ''}`;
  if ($('wxpPct')) $('wxpPct').textContent = xpPct + '%';
  if ($('wxpFill')) $('wxpFill').style.width = xpPct + '%';
  if (s !== 4) { isDraftFxPreviewing = false; if (typeof closeFxWordEditor === 'function') closeFxWordEditor(); }
  if (s === 3 && typeof renderStep3HighlightPicker === 'function') renderStep3HighlightPicker();
  if (s === 4 && typeof syncSelectionUI === 'function') syncSelectionUI();
  if (s === 5 && typeof updateProjectSummary === 'function') updateProjectSummary();
  syncOverlay(false);
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

document.querySelectorAll('#wizardStepper .ws-pill').forEach((p) => p.addEventListener('click', () => goToStep(Number(p.dataset.step))));
document.querySelectorAll('[data-next]').forEach((b) => b.addEventListener('click', () => goToStep(Number(b.dataset.next))));
document.querySelectorAll('[data-prev]').forEach((b) => b.addEventListener('click', () => goToStep(Number(b.dataset.prev))));
$('step2ActionBtn')?.addEventListener('click', () => {
  if (currentCaptions.length > 0) goToStep(3);
  else runTranscribeOnly();
});

function markDirtyAfterRender() {
  if (flowStage === 'render' && $('resultBox') && !$('resultBox').hidden) {
    $('generateBtn').textContent = '🎨 Gerar novamente com estes ajustes →';
    setStickyVisible(true);
  }
}

function setStickyVisible(vis) { if ($('stickyCta')) $('stickyCta').hidden = !vis; }

function setResolutionChoice(resVal) {
  selectedResolution = resVal || '1080p';
  $('resGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.res === selectedResolution));
  updateResTagDisplay();
}

function updateResTagDisplay() {
  const label = selectedResolution === '4k' ? '4K Ultra HD' : selectedResolution === '1080p' ? '1080p Full HD' : selectedResolution === '720p' ? '720p HD' : 'Original';
  if ($('resTag')) $('resTag').textContent = label;
}

/* --- Dark / Light Frosted Glass Theme Switcher --- */
function applyAppTheme(theme) {
  const mode = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = mode;
  const meta = $('metaThemeColor');
  if (meta) meta.setAttribute('content', mode === 'light' ? '#f5f5f7' : '#000000');
  const btn = $('themeToggleBtn');
  if (btn) btn.textContent = mode === 'light' ? '◑ Escuro' : '◐ Claro';
  try { localStorage.setItem('eu_edito_theme', mode); } catch {}
}
(() => {
  let saved = 'dark';
  try { saved = localStorage.getItem('eu_edito_theme') || 'dark'; } catch {}
  applyAppTheme(saved);
})();
$('themeToggleBtn')?.addEventListener('click', () => {
  const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
  applyAppTheme(next);
});

fetch('/api/hardware').then((r) => r.json()).then((hw) => {
  if (hw && hw.max_export_res) {
    maxExportRes = hw.max_export_res;
    updateResTagDisplay();
  }
  const ep = $('engineStatusPill');
  if (ep && hw) {
    const ff = hw.ffmpeg_major ? `FFmpeg ${hw.ffmpeg_major}` : 'FFmpeg Pro';
    const mp = hw.hyperframes_ready ? ' · Motion Pro' : '';
    ep.innerHTML = `<span class="engine-dot"></span>${ff}${mp}`;
  }
}).catch(() => {});

window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); deferredPrompt = e; $('installBtn').hidden = false; });
$('installBtn')?.addEventListener('click', async () => {
  if (!deferredPrompt) return;
  deferredPrompt.prompt(); await deferredPrompt.userChoice; deferredPrompt = null; $('installBtn').hidden = true;
});

function resolveActiveFx() {
  return selectedFx === 'auto' ? (PV.STYLE_DEFAULTS[selectedStyle]?.fx || 'none') : selectedFx;
}

function readGfxConfig() {
  const cfg = {
    color: $('gfxColor')?.value || getModelAccentHex(),
    thickness: Number($('gfxThickness')?.value || 2.0),
    length_pct: Number($('gfxLength')?.value || 100),
    size_pct: Number($('gfxLength')?.value || 100),
    dur: Number($('gfxDur')?.value || 0.58),
    pos_offset_y: Number($('gfxPosY')?.value || 0),
    direction: $('gfxDirection')?.value || 'ltr',
    anim_out: $('gfxAnimOut')?.value || 'fade-out',
  };
  if (PV.BACKDROP_FX?.[draftFx] && $('gfxWordLineToggle')) {
    cfg.word_line = !!$('gfxWordLineToggle').checked;
  }
  return cfg;
}

function readCineConfig() {
  return {
    mode: $('cineModeSelect')?.value || 'off',
    intensity: Number($('cineIntensity')?.value || 45),
    trans_dur: Number($('cineTransDur')?.value || 0.26),
    hold_pad: Number($('cineHoldPad')?.value || 0.12),
    scale: Number($('cineScale')?.value || 116),
    color: $('cineColor')?.value || '#FFFFFF',
    bold: !!$('cineBoldToggle')?.checked,
    glow: !!$('cineGlowToggle')?.checked,
  };
}

function syncOverlay(animate = false, previewExit = false, demoCine = false) {
  const ov = $('liveOverlay');
  if (!ov) return;
  selectedStyle = normStyleId(selectedStyle);
  const lineMode = selectedLines;
  $('linesGrid')?.querySelectorAll('.res-pill').forEach((b) => {
    const l = Number(b.dataset.lines || 3);
    b.disabled = false;
    b.classList.toggle('is-active', l === lineMode);
  });

  const isBold = !!$('boldToggle')?.checked;
  let activeCap = (activePreviewCaptionIdx >= 0 && currentCaptions[activePreviewCaptionIdx]) ? currentCaptions[activePreviewCaptionIdx] : null;
  if ((!activeCap || (activeCap.cut && currentStep !== 2)) && currentCaptions.length) {
    // Sem bloco selecionado (ou se apontar para fala cortada fora da Etapa 2),
    // cai para o bloco ativo no instante atual do vídeo, ou a primeira fala não cortada.
    const vt = Number($('previewVideo')?.currentTime || 0);
    activeCap = currentCaptions.find((c) => !c.cut && vt >= Number(c.orig_s ?? c.s ?? 0) && vt <= Number(c.orig_e ?? c.e ?? 0))
      || currentCaptions.find((c) => !c.cut)
      || currentCaptions[0];
  }
  const modelDefFx = PV.STYLE_DEFAULTS[selectedStyle]?.fx || 'none';
  const activeFx = (currentStep === 4 && draftFx) ? draftFx : modelDefFx;
  const isDynMotion = (selectedStyle === 'editorial-motion' || activeCap?.style_id === 'editorial-motion') && !!activeCap?.dyn_pos;
  const effAlign = isDynMotion ? (activeCap.dyn_pos.align || 'center') : selectedAlign;
  // Effects must NEVER alter the user's caption spacing, shadows, or typography classes
  const fxCls = (modelDefFx !== 'none' ? ` has-fx-${modelDefFx}` : '');
  const inKindCls = $('animInSelect')?.value || PV.STYLE_DEFAULTS[selectedStyle]?.animIn || 'pop';
  const accentCol = ensureNonWhiteAccent(
    $('customColorToggle')?.checked ? $('accentColor').value : (PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15'),
    '#FACC15'
  );
  const hasColorAcc = true;
  const modeCls = (lineMode === 1 ? ' is-one-line' : (lineMode === 2 ? ' is-two-line' : '')) + (isBold ? ' is-bold' : '') + (hasColorAcc ? ' has-color-accent' : '') + ` finish-${selectedFinish}` + fxCls + ` align-${effAlign} anim-${inKindCls}` + (activeCap?.cut ? ' is-cut-preview' : '');
  ov.className = 'live-overlay style-' + selectedStyle + modeCls;

  // Controle automático de brilho por luminância (evita brilho exagerado em amarelo/ciano/branco)
  (() => {
    const hex = (accentCol || '#FFFFFF').replace('#', '');
    if (hex.length === 6) {
      const r = parseInt(hex.slice(0, 2), 16) / 255, g = parseInt(hex.slice(2, 4), 16) / 255, b = parseInt(hex.slice(4, 6), 16) / 255;
      const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      const alpha = selectedFinish === 'neon' ? (lum > 0.62 ? 0.58 : 0.78) : (lum > 0.62 ? 0.36 : 0.56);
      const rad = selectedFinish === 'neon' ? '15px' : (lum > 0.62 ? '8px' : '11px');
      ov.style.setProperty('--hl-glow-r', rad);
      ov.style.setProperty('--hl-glow-c', `rgba(${Math.round(r * 255)},${Math.round(g * 255)},${Math.round(b * 255)},${alpha})`);
    }
  })();

  const upper = PV.STYLE_DEFAULTS[selectedStyle]?.upper ?? true;
  const pvVid = $('previewVideo');
  const curPlayT = (pvVid && !pvVid.paused) ? Number(pvVid.currentTime || 0) : null;
  const bdInfo = getCapBackdropFx(activeCap);
  const activeCapWordsCnt = (activeCap?.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean).length;
  const overrideMainIdxs = (bdInfo && Array.isArray(bdInfo.fxIndices) && bdInfo.fxIndices.length > 0 && bdInfo.fxIndices.length < activeCapWordsCnt)
    ? bdInfo.fxIndices
    : null;
  const effLineMode = bdInfo ? Math.min(2, lineMode) : lineMode;
  const bdSpecCur = bdInfo ? PV.BACKDROP_FX?.[bdInfo.fx] : null;
  const isHfCur = Boolean(bdSpecCur?.hf && typeof PV.renderHyperFramesPreview === 'function');
  const gfxCfg = readGfxConfig();
  ov.classList.remove('is-hf-preview');
  ov.style.removeProperty('--hf-fit');
  if (isHfCur) {
    const mergedHfCfg = { ...gfxCfg, ...(bdInfo?.gfxCfg || {}) };
    PV.renderHyperFramesPreview(ov, activeCap, bdInfo.fx, bdInfo?.accentColor || accentCol, mergedHfCfg);
    const frameHf = $('previewWrap');
    if (frameHf && frameHf.clientWidth) {
      const hfFit = Math.max(0.40, Math.min(1.0, (frameHf.clientWidth * 0.90) / 300));
      ov.style.setProperty('--hf-fit', hfFit.toFixed(3));
    }
  } else if (activeCap) {
    ov.innerHTML = PV.buildCaptionHtmlFromData(activeCap, selectedStyle, upper, effLineMode, curPlayT, overrideMainIdxs, Boolean(bdInfo));
  } else {
    ov.innerHTML = PV.EXAMPLES[selectedStyle] || PV.EXAMPLES['frosted-glass'] || PV.EXAMPLES.classic;
  }

  // 1) Aplica efeitos individuais salvos APENAS nas palavras-alvo deste card (exceto quando for cena Motion Pro)
  const capEffects = activeCap?.effects || [];
  let hasInjectedCustom = false;
  if (!isHfCur && activeCap && capEffects.length) {
    capEffects.forEach((ef) => {
      const idxs = ef.fx_indices || [];
      if (!idxs.length) return;
      const targetEl = ov.querySelector(`[data-widx="${idxs[0]}"]`);
      if (targetEl) {
        hasInjectedCustom = true;
        PV.injectGraphicEffect(targetEl, ef.fx, ef.gfx_cfg || gfxCfg, ef.accent_color || accentCol);
      }
    });
  }
  // 2) Prévia temporária na Etapa 4 só quando o usuário clicou em um card de efeito ou em "Ver animação"
  if (!isHfCur && currentStep === 4 && isDraftFxPreviewing && draftFx && draftFx !== 'none') {
    const fxSel = typeof getFxSelection === 'function' ? getFxSelection() : null;
    const w0 = fxSel?.wordIndices?.[0];
    const targetNode = (w0 != null ? ov.querySelector(`[data-widx="${w0}"]`) : null) || ov.querySelector('strong') || ov.querySelector('small');
    if (targetNode) {
      hasInjectedCustom = true;
      PV.injectGraphicEffect(targetNode, draftFx, gfxCfg, gfxCfg.color || accentCol);
    }
  }
  // 3) Caso contrário, aplica apenas o efeito nativo do modelo (se houver)
  if (!isHfCur && !hasInjectedCustom && modelDefFx !== 'none') {
    ov.querySelectorAll('strong').forEach((mn, i) => {
      if (i === 0) PV.injectGraphicEffect(mn, modelDefFx, gfxCfg, accentCol);
    });
  }

  ov.style.left = '';
  ov.style.right = '';
  ov.style.transformOrigin = '';
  if (isDynMotion && !bdInfo && activeCap?.dyn_pos) {
    const dp = activeCap.dyn_pos;
    ov.style.top = (dp.y ?? 62) + '%';
    if (dp.align === 'right') {
      ov.style.left = 'auto';
      ov.style.right = Math.max(4, 100 - Number(dp.x ?? 40)).toFixed(1) + '%';
      ov.style.transformOrigin = 'right center';
    } else if (dp.align === 'left') {
      ov.style.right = 'auto';
      ov.style.left = Math.min(82, Number(dp.x ?? 55)).toFixed(1) + '%';
      ov.style.transformOrigin = 'left center';
    } else {
      ov.style.right = 'auto';
      ov.style.left = (dp.x ?? 50) + '%';
      ov.style.transformOrigin = 'center center';
    }
  } else {
    ov.style.top = ($('posY')?.value || 74) + '%';
  }
  const isLivePlaying = ($('previewVideo') && !$('previewVideo').paused);
  syncBackdropOverlayPhase(activeCap, curPlayT, animate && !isLivePlaying);
  if (typeof syncLayersPreview === 'function') syncLayersPreview(curPlayT, activeCap);
  const sc = Number($('capScale')?.value || 100);
  const wSp = Number($('wordSpacing')?.value || 1.0);
  const lSp = Number($('lineSpacing')?.value || 1.0);
  ov.style.setProperty('--cap-scale', (sc / 100).toFixed(2));
  ov.style.setProperty('--text-col', $('textColor')?.value || '#FFFFFF');
  ov.style.setProperty('--cap-ls', ($('letterSpacing')?.value || 0) + 'px');
  ov.style.setProperty('--cap-ws', Math.round((wSp - 1.0) * 8) + 'px');
  ov.style.setProperty('--cap-ws-gap', ((wSp - 1.0) * 5.2).toFixed(1) + 'px');
  const lGap = lSp < 1.0 ? Math.max(-8, Math.round((lSp - 1.0) * 12)) : Math.round((lSp - 1.0) * 14);
  ov.style.setProperty('--cap-line-gap', lGap + 'px');
  ov.style.setProperty('--cap-lh', Math.max(0.76, Math.min(1.22, 0.98 + (lSp - 1.0) * 0.32)).toFixed(2));
  ov.style.setProperty('--cap-shad', ($('shadowVal')?.value || 2) + 'px');
  ov.style.removeProperty('--cap-fit');

  const frame = $('previewWrap');
  if (!isHfCur && frame && frame.clientWidth) {
    let availW = frame.clientWidth * 0.90;
    if (isDynMotion && !bdInfo && activeCap?.dyn_pos) {
      const dp = activeCap.dyn_pos;
      if (dp.align === 'left') availW = Math.max(frame.clientWidth * 0.28, frame.clientWidth * (0.94 - Number(dp.x ?? 55) / 100));
      else if (dp.align === 'right') availW = Math.max(frame.clientWidth * 0.28, frame.clientWidth * (Number(dp.x ?? 40) / 100 - 0.06));
    }
    const natW = ov.scrollWidth;
    if (natW > availW && natW > 0) ov.style.setProperty('--cap-fit', Math.max(0.36, availW / natW).toFixed(3));
  }

  const fc = $('fontSelect')?.value || '';
  if (fc && PV.FONT_CSS_MAP[fc]) {
    const [ff, fst] = PV.FONT_CSS_MAP[fc];
    ov.classList.add('has-custom-font'); ov.style.setProperty('--main-font', ff); ov.style.setProperty('--main-style', fst);
  } else ov.classList.remove('has-custom-font');

  const sfc = $('smallFontSelect')?.value || '';
  if (sfc && PV.FONT_CSS_MAP[sfc]) {
    const [sff, sfst, swt] = PV.FONT_CSS_MAP[sfc];
    ov.classList.add('has-custom-small-font'); ov.style.setProperty('--small-font', sff);
    ov.style.setProperty('--small-style', sfst); ov.style.setProperty('--small-weight', isBold ? '800' : swt);
  } else ov.classList.remove('has-custom-small-font');

  if ($('customColorToggle')?.checked) ov.style.setProperty('--accent', ensureNonWhiteAccent($('accentColor').value, '#FACC15'));
  else ov.style.removeProperty('--accent');

  // Update displayed values cleanly
  const vals = [
    ['posYVal', ($('posY')?.value || 74) + '%'], ['capScaleVal', sc + '%'],
    ['lineSpVal', lSp.toFixed(2).replace(/0$/, '') + 'x'], ['wordSpVal', wSp.toFixed(2).replace(/0$/, '') + 'x'],
    ['letterSpVal', $('letterSpacing')?.value || '0'], ['gfxThickVal', $('gfxThickness')?.value || '2.0'],
    ['gfxLenVal', ($('gfxLength')?.value || '100') + '%'], ['gfxDurVal', ($('gfxDur')?.value || '0.58') + 's'],
    ['gfxPosYVal', ($('gfxPosY')?.value || '0') + 'px'], ['animDurVal', ($('animDur')?.value || '0.34') + 's'],
    ['animIntVal', ($('animIntensity')?.value || '1.0') + 'x'], ['cineIntVal', ($('cineIntensity')?.value || '45') + '%'],
    ['cineTransVal', ($('cineTransDur')?.value || '0.26') + 's'], ['cineHoldVal', ($('cineHoldPad')?.value || '0.12') + 's'],
    ['cineScaleVal', ($('cineScale')?.value || '116') + '%'],
  ];
  vals.forEach(([id, txt]) => { if ($(id)) $(id).textContent = txt; });

  if ($('gfxDirField')) $('gfxDirField').hidden = !(activeFx || '').startsWith('arrow-');

  if (isLivePlaying && !previewExit) syncPlaybackWords();

  if (animate) {
    let baseInKind = $('animInSelect')?.value || PV.STYLE_DEFAULTS[selectedStyle]?.animIn || 'kinetic-snap';
    if (baseInKind === 'auto-simple') {
      const wCnt = (activeCap?.words || (activeCap?.text || '').split(/\s+/)).length;
      const capDur = Math.max(0.4, Number(activeCap?.e || 1.6) - Number(activeCap?.s || 0));
      const wps = wCnt / capDur;
      baseInKind = wps >= 3.1 ? 'slide-up' : (wps >= 2.2 ? 'blur-fade' : 'fade-in');
    }
    const isBlend = !!$('blendAnimCheckbox')?.checked;
    const isSimpleTier = ['fade-in', 'blur-fade', 'slide-up', 'slide-down', 'slide-left', 'slide-right', 'none'].includes(baseInKind);
    const capParity = Math.max(0, activePreviewCaptionIdx);
    const blendSupportPool = isSimpleTier ? ['blur-fade', 'slide-up', 'fade-in', 'slide-left'] : ['curtain-rise', 'blur-fade', 'slide-up', 'type-wipe'];
    const blendHeroPool = isSimpleTier ? ['slide-up', 'blur-fade', 'fade-in', 'slide-down'] : ['kinetic-snap', 'elastic-spring', 'whip-blur', 'focus-pull'];
    const blendExitPool = isSimpleTier ? ['fade-out', 'slide-up', 'fade-out', 'slide-down'] : ['curtain-close', 'whip-out', 'focus-out', 'snap-down'];
    const outKind = isBlend
      ? blendExitPool[capParity % blendExitPool.length]
      : ($('animOutSelect')?.value || 'fade-out');
    const dSec = Number($('animDur')?.value || 0.30);
    const inten = Number($('animIntensity')?.value || 1.0);
    const px = Math.round(14 * inten);

    const buildInKeyframes = (kind) => {
      switch (kind) {
        case 'none':
          return [{ opacity: 1, transform: 'none' }, { opacity: 1, transform: 'none' }];
        case 'fade-in':
          return [{ opacity: 0 }, { opacity: 1 }];
        case 'blur-fade':
          return [
            { opacity: 0, transform: 'translateY(5px) scale(0.96)', filter: 'blur(3.2px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'kinetic-snap':
          return [
            { opacity: 0, transform: `translateY(${Math.round(13 * inten)}px) scale(0.86)`, letterSpacing: '0.09em', filter: 'blur(2.2px)' },
            { opacity: 1, transform: 'translateY(-1px) scale(1.05)', letterSpacing: '0em', filter: 'blur(0px)', offset: 0.50 },
            { opacity: 1, transform: 'none', letterSpacing: 'normal', filter: 'blur(0px)' },
          ];
        case 'elastic-spring':
          return [
            { opacity: 0, transform: `translateY(${Math.round(11 * inten)}px) scale(0.78) rotate(-2.4deg)` },
            { opacity: 1, transform: 'translateY(-2px) scale(1.10) rotate(0.6deg)', offset: 0.44 },
            { opacity: 1, transform: 'translateY(1px) scale(0.965) rotate(0deg)', offset: 0.72 },
            { opacity: 1, transform: 'none' },
          ];
        case 'whip-blur':
          return [
            { opacity: 0, transform: `translateX(${Math.round(30 * inten)}px) scaleX(1.16) scaleY(0.92)`, filter: 'blur(4.5px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'curtain-rise':
          return [
            { opacity: 0.15, clipPath: 'inset(100% 0 0 0)', transform: `translateY(${Math.round(16 * inten)}px)` },
            { opacity: 1, clipPath: 'inset(0 0 0 0)', transform: 'none' },
          ];
        case 'focus-pull':
          return [
            { opacity: 0, transform: 'scale(1.10)', filter: 'blur(5.5px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'type-wipe':
          return [
            { opacity: 0.15, clipPath: 'inset(0 100% 0 0)', letterSpacing: '0.06em' },
            { opacity: 1, clipPath: 'inset(0 0 0 0)', letterSpacing: 'normal' },
          ];
        case 'scale-in':
          return [
            { opacity: 0, transform: 'scale(0.80)' },
            { opacity: 1, transform: 'scale(1.02)', offset: 0.70 },
            { opacity: 1, transform: 'none' },
          ];
        case 'pop':
          return [
            { opacity: 0, transform: 'translateY(6px) scale(0.84)' },
            { opacity: 1, transform: 'translateY(-1px) scale(1.07)', offset: 0.56 },
            { opacity: 1, transform: 'none' },
          ];
        case 'bounce':
          return [
            { opacity: 0, transform: 'translateY(9px) scale(0.82)' },
            { opacity: 1, transform: 'translateY(-2px) scale(1.09)', offset: 0.46 },
            { opacity: 1, transform: 'translateY(1px) scale(0.965)', offset: 0.74 },
            { opacity: 1, transform: 'none' },
          ];
        case 'slide-up':
          return [
            { opacity: 0, transform: `translateY(${px}px) scale(0.96)`, filter: 'blur(1px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'slide-down':
          return [
            { opacity: 0, transform: `translateY(-${px}px) scale(0.96)`, filter: 'blur(1px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'slide-left':
          return [
            { opacity: 0, transform: `translateX(${Math.round(px * 1.35)}px)`, filter: 'blur(1px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'slide-right':
          return [
            { opacity: 0, transform: `translateX(-${Math.round(px * 1.35)}px)`, filter: 'blur(1px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        case 'reveal':
          return [
            { opacity: 0.2, clipPath: 'inset(100% 0 0 0)', transform: 'translateY(6px)' },
            { opacity: 1, clipPath: 'inset(0 0 0 0)', transform: 'none' },
          ];
        case 'draw':
          return [
            { opacity: 0.2, clipPath: 'inset(0 100% 0 0)' },
            { opacity: 1, clipPath: 'inset(0 0 0 0)' },
          ];
        case 'stagger':
          return [
            { opacity: 0, transform: 'translateY(10px) scale(0.91)', filter: 'blur(1px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        default:
          return [
            { opacity: 0, transform: 'translateY(5px) scale(0.94)', filter: 'blur(1.1px)' },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
      }
    };

    const buildOutKeyframes = (kind) => {
      switch (kind) {
        case 'none':
          return [{ opacity: 1 }, { opacity: 1 }];
        case 'whip-out':
          return [{ opacity: 1, transform: 'none', filter: 'blur(0px)' }, { opacity: 0, transform: 'translateX(-26px) scaleX(1.14) scaleY(0.90)', filter: 'blur(4px)' }];
        case 'curtain-close':
          return [{ opacity: 1, clipPath: 'inset(0 0 0 0)' }, { opacity: 0, clipPath: 'inset(100% 0 0 0)' }];
        case 'focus-out':
          return [{ opacity: 1, transform: 'none', filter: 'blur(0px)' }, { opacity: 0, transform: 'scale(1.08)', filter: 'blur(5px)' }];
        case 'snap-down':
          return [{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(12px) scale(0.92)', filter: 'blur(1.2px)' }];
        case 'scale-in':
          return [{ opacity: 1, transform: 'none', filter: 'blur(0px)' }, { opacity: 0, transform: 'scale(0.84)', filter: 'blur(1.4px)' }];
        case 'slide-up':
          return [{ opacity: 1, clipPath: 'inset(0 0 0 0)' }, { opacity: 0, clipPath: 'inset(0 0 100% 0)' }];
        case 'slide-down':
          return [{ opacity: 1, clipPath: 'inset(0 0 0 0)' }, { opacity: 0, clipPath: 'inset(100% 0 0 0)' }];
        case 'slide-left':
          return [{ opacity: 1, clipPath: 'inset(0 0 0 0)' }, { opacity: 0, clipPath: 'inset(0 100% 0 0)' }];
        case 'slide-right':
          return [{ opacity: 1, clipPath: 'inset(0 0 0 0)' }, { opacity: 0, clipPath: 'inset(0 0 0 100%)' }];
        case 'reveal':
          return [{ opacity: 1, clipPath: 'inset(0 0 0 0)' }, { opacity: 0, clipPath: 'inset(50% 0 50% 0)' }];
        default:
          return [{ opacity: 1, filter: 'blur(0px)' }, { opacity: 0, filter: 'blur(1.4px)' }];
      }
    };

    if (!isLivePlaying) {
      const tokens = [...ov.querySelectorAll('[data-widx]')].sort((a, b) => Number(a.dataset.widx || 0) - Number(b.dataset.widx || 0));
      if (tokens.length) {
        const stepDelay = (baseInKind === 'stagger') ? 120 : (bdInfo ? 110 : 90);
        const durInMs = baseInKind === 'none' ? 1 : Math.max(210, Math.round(dSec * 820));
        tokens.forEach((node, idx) => {
          node.getAnimations?.().forEach((a) => a.cancel());
          const isHeroTok = node.tagName === 'STRONG' || !!node.closest('strong');
          const tokKind = bdInfo
            ? 'bounce'
            : (isBlend ? (isHeroTok ? blendHeroPool[capParity % blendHeroPool.length] : blendSupportPool[capParity % blendSupportPool.length]) : baseInKind);
          const aIn = node.animate(buildInKeyframes(tokKind), {
            duration: tokKind === 'none' ? 1 : durInMs,
            delay: idx * stepDelay,
            fill: 'both',
            easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
          });
          if (previewExit && outKind !== 'none') {
            const totalInEnd = tokens.length * stepDelay + durInMs + 420;
            aIn.onfinish = () => {
              setTimeout(() => {
                if (isLivePlaying) return;
                node.animate(buildOutKeyframes(outKind), {
                  duration: Math.max(180, Math.round(dSec * 620)),
                  fill: 'forwards',
                  easing: 'cubic-bezier(0.4, 0, 1, 1)',
                });
              }, Math.max(240, totalInEnd - (idx * stepDelay + durInMs)));
            };
          }
        });
      } else {
        [...ov.querySelectorAll('.row-wrap')].forEach((node, idx) => {
          PV.animateElementInOut(node, baseInKind, outKind, dSec, inten, previewExit, idx * 35);
        });
      }
    }
  }
  syncPlaybackWords();
  if (currentStep === 3 && typeof renderStep3HighlightPicker === 'function') renderStep3HighlightPicker();
}

function renderStep3HighlightPicker() {
  const box = $('step3HighlightBox'), chips = $('step3HighlightChips'), lbl = $('s3CapLabel');
  if (!box || !chips) return;
  if (!currentCaptions.length) { box.hidden = true; return; }
  box.hidden = false;
  const idx = (activePreviewCaptionIdx >= 0 && activePreviewCaptionIdx < currentCaptions.length) ? activePreviewCaptionIdx : 0;
  const cap = currentCaptions[idx];
  if (lbl) lbl.textContent = `Fala ${idx + 1} de ${currentCaptions.length}`;
  chips.replaceChildren();
  const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
  const mSet = new Set(Array.isArray(cap.main_indices) && cap.main_indices.length ? cap.main_indices : [Number(cap.main_idx ?? 0)]);
  toks.forEach((tok, wIdx) => {
    const b = document.createElement('button'); b.type = 'button';
    b.className = 'cap-word-chip' + (mSet.has(wIdx) ? ' is-main' : '');
    b.textContent = tok;
    b.addEventListener('click', () => {
      const curSet = new Set(cap.main_indices || [cap.main_idx ?? 0]);
      if (curSet.has(wIdx) && curSet.size > 1) curSet.delete(wIdx); else curSet.add(wIdx);
      cap.main_indices = [...curSet].sort((a, b2) => a - b2);
      cap.main_idx = cap.main_indices[0];
      cap._mainWords = cap.main_indices.map((i2) => String(toks[i2] || '').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')).filter(Boolean);
      activePreviewCaptionIdx = idx;
      renderStep3HighlightPicker();
      renderCaptionEditor(currentCaptions);
      syncOverlay(true);
      markDirtyAfterRender();
    });
    chips.append(b);
  });
}
$('s3PrevCapBtn')?.addEventListener('click', () => {
  if (!currentCaptions.length) return;
  const next = Math.max(0, (activePreviewCaptionIdx >= 0 ? activePreviewCaptionIdx : 0) - 1);
  focusCaptionCard(next, false);
});
$('s3NextCapBtn')?.addEventListener('click', () => {
  if (!currentCaptions.length) return;
  const next = Math.min(currentCaptions.length - 1, (activePreviewCaptionIdx >= 0 ? activePreviewCaptionIdx : 0) + 1);
  focusCaptionCard(next, false);
});

function syncPlaybackWords() {
  const vid = $('previewVideo');
  const ov = $('liveOverlay');
  if (!ov) return;
  const tokens = [...ov.querySelectorAll('[data-widx]')];
  if (!tokens.length) return;
  const activeCap = (activePreviewCaptionIdx >= 0 && currentCaptions[activePreviewCaptionIdx]) ? currentCaptions[activePreviewCaptionIdx] : null;
  if (!vid || vid.paused || !activeCap || !Array.isArray(activeCap.words) || !activeCap.words.length) {
    tokens.forEach((n) => n.classList.remove('is-word-pending', 'is-word-shown'));
    return;
  }
  const t = vid.currentTime || 0;
  tokens.forEach((n) => {
    const wi = Number(n.dataset.widx);
    const w = activeCap.words[wi];
    const ws = w ? Number(w.orig_s ?? w.s ?? activeCap.orig_s ?? activeCap.s ?? 0) : Number(activeCap.orig_s ?? activeCap.s ?? 0);
    if (t + 0.01 < ws) {
      n.classList.add('is-word-pending');
      n.classList.remove('is-word-shown');
    } else {
      n.classList.remove('is-word-pending');
      n.classList.add('is-word-shown');
    }
  });
}

/* ---------- Tabs Filtering (3 Caption Categories, 4 Graphic Categories, 4 Composition Categories) ---------- */
function bindCategoryTabs(tabsId, gridId, attrName) {
  $(tabsId)?.querySelectorAll('.cat-tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      $(tabsId).querySelectorAll('.cat-tab').forEach((t) => t.classList.remove('is-active'));
      tab.classList.add('is-active');
      const target = tab.dataset[attrName];
      $(gridId)?.querySelectorAll('.style-pill').forEach((p) => { p.hidden = (p.dataset[attrName] !== target); });
    });
  });
}
bindCategoryTabs('catTabs', 'styleGrid', 'cat');
bindCategoryTabs('gfxCatTabs', 'highlightFxGrid', 'gcat');

function syncS3SwatchesUI(colHex) {
  const norm = String(colHex || '').trim().toUpperCase();
  $('s3Swatches')?.querySelectorAll('.s3-swatch').forEach((s) => {
    s.classList.toggle('is-active', (s.dataset.col || '').toUpperCase() === norm);
  });
}

$('styleGrid')?.querySelectorAll('.style-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('styleGrid').querySelectorAll('.style-pill').forEach((b) => b.classList.remove('is-active'));
    btn.classList.add('is-active');
    selectedStyle = normStyleId(btn.dataset.style);
    if ($('fontSelect')) $('fontSelect').value = '';
    if ($('smallFontSelect')) $('smallFontSelect').value = '';
    const def = PV.STYLE_DEFAULTS[selectedStyle];
    if (def) {
      if (def.defaultLines) {
        selectedLines = Number(def.defaultLines);
        $('linesGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', Number(b.dataset.lines || 3) === selectedLines));
      }
      if ($('accentColor')) $('accentColor').value = def.accent;
      syncS3SwatchesUI(def.accent);
      if ($('textColor') && def.textCol) $('textColor').value = def.textCol;
      if (def.finish) {
        selectedFinish = def.finish;
        $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.finish === selectedFinish));
      }
      if ($('gfxColor')) $('gfxColor').value = def.accent;
      $('gfxSwatches')?.querySelectorAll('.swatch-btn').forEach((s) => s.classList.toggle('is-active', s.dataset.col?.toUpperCase() === (def.accent || '').toUpperCase()));
      if ($('posY')) $('posY').value = String(def.posY);
    }
    syncOverlay(true); markDirtyAfterRender();
  });
});

$('s3Swatches')?.querySelectorAll('.s3-swatch').forEach((sw) => {
  sw.addEventListener('click', () => {
    const col = sw.dataset.col || '#FFFFFF';
    if ($('customColorToggle')) $('customColorToggle').checked = true;
    if ($('accentColor')) { $('accentColor').disabled = false; $('accentColor').value = col; }
    syncS3SwatchesUI(col);
    syncOverlay(true);
    markDirtyAfterRender();
  });
});

$('alignGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('alignGrid').querySelectorAll('.res-pill').forEach((b) => b.classList.remove('is-active'));
    btn.classList.add('is-active'); selectedAlign = btn.dataset.align || 'center';
    syncOverlay(false); markDirtyAfterRender();
  });
});

$('highlightFxGrid')?.querySelectorAll('.style-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('highlightFxGrid').querySelectorAll('.style-pill').forEach((b) => b.classList.remove('is-active'));
    btn.classList.add('is-active');
    draftFx = btn.dataset.fx || 'underline';
    const bSpec = PV.BACKDROP_FX?.[draftFx];
    if (bSpec && $('gfxColor')) {
      const mAcc = getModelAccentHex();
      const targetAcc = bSpec.lightBg ? (bSpec.acc || '#111111') : mAcc;
      $('gfxColor').value = targetAcc;
      $('gfxSwatches')?.querySelectorAll('.swatch-btn').forEach((s) => s.classList.toggle('is-active', s.dataset.col?.toUpperCase() === targetAcc.toUpperCase()));
    }
    syncGfxWordLineField(draftFx);
    isDraftFxPreviewing = true;
    syncOverlay(true);
    if (typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
  });
});

$('gfxSwatches')?.querySelectorAll('.swatch-btn').forEach((sw) => {
  sw.addEventListener('click', () => {
    $('gfxSwatches').querySelectorAll('.swatch-btn').forEach((b) => b.classList.remove('is-active'));
    sw.classList.add('is-active');
    if ($('gfxColor')) { $('gfxColor').value = sw.dataset.col; }
    isDraftFxPreviewing = true;
    syncOverlay(true);
    if (typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
  });
});

$('linesGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('linesGrid').querySelectorAll('.res-pill').forEach((b) => b.classList.remove('is-active'));
    btn.classList.add('is-active'); selectedLines = Number(btn.dataset.lines || 3);
    syncOverlay(true); markDirtyAfterRender();
  });
});

$('finishGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('finishGrid').querySelectorAll('.res-pill').forEach((b) => b.classList.remove('is-active'));
    btn.classList.add('is-active'); selectedFinish = btn.dataset.finish || 'balanced';
    syncOverlay(false); markDirtyAfterRender();
  });
});

$('pickHarmonyPairBtn')?.addEventListener('click', () => {
  const best = PV.pickSmartHarmonyForCaptions(currentCaptions, selectedStyle);
  if (best) {
    selectedStyle = best.style;
    if ($('smallFontSelect')) $('smallFontSelect').value = best.small;
    if ($('fontSelect')) $('fontSelect').value = best.main;
    selectedFinish = best.finish || 'balanced';
    const defB = PV.STYLE_DEFAULTS[selectedStyle];
    if (defB) {
      const safeHarmAcc = ensureNonWhiteAccent(defB.accent, '#FACC15');
      if ($('accentColor')) $('accentColor').value = safeHarmAcc;
      syncS3SwatchesUI(safeHarmAcc);
      if ($('textColor') && defB.textCol) $('textColor').value = defB.textCol;
    }
    const activePill = $('styleGrid')?.querySelector(`.style-pill[data-style="${selectedStyle}"]`);
    if (activePill?.dataset?.cat) {
      document.querySelectorAll('#catTabs .cat-tab').forEach((t) => t.classList.toggle('is-active', t.dataset.cat === activePill.dataset.cat));
      document.querySelectorAll('#styleGrid .style-pill').forEach((sp) => { sp.hidden = (sp.dataset.cat !== activePill.dataset.cat); });
    }
    $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.finish === selectedFinish));
    $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
    syncOverlay(true); markDirtyAfterRender();
    flash(`Combinação aplicada: ${best.name}`);
  }
});

[
  'customColorToggle', 'accentColor', 'textColor', 'posY', 'capScale', 'boldToggle',
  'lineSpacing', 'wordSpacing', 'letterSpacing', 'outlineVal', 'shadowVal',
  'gfxColor', 'gfxThickness', 'gfxLength', 'gfxDur', 'gfxPosY', 'gfxDirection', 'gfxAnimOut', 'gfxWordLineToggle',
].forEach((id) => {
  $(id)?.addEventListener('input', () => {
    if (id === 'customColorToggle' && $('accentColor')) $('accentColor').disabled = !$('customColorToggle').checked;
    if (id === 'accentColor' && $('accentColor')) {
      const safeC = ensureNonWhiteAccent($('accentColor').value, '#FACC15');
      if (safeC !== String($('accentColor').value || '').toUpperCase()) {
        $('accentColor').value = safeC;
        flash('Destaque nunca fica branco — cor ajustada para alto contraste!');
      }
      syncS3SwatchesUI(safeC);
    }
    syncOverlay(id.startsWith('gfx'), false);
    if (id.startsWith('gfx') && typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
    markDirtyAfterRender();
  });
  $(id)?.addEventListener('change', () => {
    if (id === 'accentColor' && $('accentColor')) {
      const safeC = ensureNonWhiteAccent($('accentColor').value, '#FACC15');
      if (safeC !== String($('accentColor').value || '').toUpperCase()) {
        $('accentColor').value = safeC;
        flash('Destaque nunca fica branco — cor ajustada para alto contraste!');
      }
      syncS3SwatchesUI(safeC);
    }
    syncOverlay(id.startsWith('gfx'), false);
    if (id.startsWith('gfx') && typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
    markDirtyAfterRender();
  });
});

$('animTierGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    const tier = btn.dataset.animtier || 'dynamic';
    $('animTierGrid').querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b === btn));
    if ($('animInSelect')) {
      $('animInSelect').value = (tier === 'simple') ? 'auto-simple' : 'kinetic-snap';
    }
    if ($('animOutSelect')) {
      $('animOutSelect').value = (tier === 'simple') ? 'fade-out' : 'whip-out';
    }
    syncOverlay(true, true);
    markDirtyAfterRender();
  });
});

['fontSelect', 'smallFontSelect', 'animInSelect', 'animOutSelect', 'animDur', 'animIntensity', 'blendAnimCheckbox'].forEach((id) => {
  $(id)?.addEventListener('change', () => {
    if (id === 'animInSelect') {
      const v = $('animInSelect')?.value || '';
      const isS = ['auto-simple', 'fade-in', 'blur-fade', 'slide-up', 'slide-down', 'slide-left', 'slide-right', 'none'].includes(v);
      $('animTierGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.animtier === (isS ? 'simple' : 'dynamic')));
    }
    syncOverlay(true, id === 'animOutSelect');
    markDirtyAfterRender();
  });
  $(id)?.addEventListener('input', () => { syncOverlay(true, id === 'animOutSelect'); markDirtyAfterRender(); });
});

$('gfxReplayBtn')?.addEventListener('click', () => {
  isDraftFxPreviewing = true;
  syncOverlay(true, false);
  if (typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
});
$('animReplayBtn')?.addEventListener('click', () => syncOverlay(true, true));
$('cineReplayBtn')?.addEventListener('click', () => syncOverlay(false, false, true));

// Touch drag (vertical position) + pinch / A-/A+ scale
(() => {
  const ov = $('liveOverlay'), frame = $('previewWrap'); if (!ov || !frame) return;
  const badge = $('pvLiveBadge'); let timer = null;
  const flash = (t) => { if (!badge) return; badge.textContent = t; clearTimeout(timer); timer = setTimeout(() => { badge.textContent = '↕ Pinça'; }, 1300); };
  const setSc = (p) => { const c = Math.round(Math.max(65, Math.min(135, p))); if ($('capScale')) $('capScale').value = String(c); syncOverlay(false); markDirtyAfterRender(); flash(`${c}% · ${$('posY').value}%`); };
  $('pvSizeDown')?.addEventListener('click', (e) => { e.stopPropagation(); setSc(Number($('capScale')?.value || 100) - 5); });
  $('pvSizeUp')?.addEventListener('click', (e) => { e.stopPropagation(); setSc(Number($('capScale')?.value || 100) + 5); });
  const ptrs = new Map(); let sy = 0, oy = 74, pdist = 0, osc = 100;
  const d2 = (a, b) => Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
  ov.addEventListener('pointerdown', (e) => {
    ptrs.set(e.pointerId, e); try { ov.setPointerCapture(e.pointerId); } catch {}
    if (ptrs.size === 1) { sy = e.clientY; oy = Number($('posY')?.value || 74); }
    else if (ptrs.size === 2) { const [a, b] = [...ptrs.values()]; pdist = Math.max(10, d2(a, b)); osc = Number($('capScale')?.value || 100); }
    e.preventDefault();
  });
  window.addEventListener('pointermove', (e) => {
    if (!ptrs.has(e.pointerId)) return; ptrs.set(e.pointerId, e);
    if (ptrs.size >= 2) { const [a, b] = [...ptrs.values()]; if (pdist > 0) setSc(osc * (d2(a, b) / pdist)); return; }
    const r = frame.getBoundingClientRect(); if (!r.height) return;
    const ny = Math.round(Math.max(14, Math.min(86, oy + ((e.clientY - sy) / r.height) * 100)));
    if ($('posY')) $('posY').value = String(ny); syncOverlay(false); markDirtyAfterRender(); flash(`${$('capScale')?.value || 100}% · ${ny}%`);
  });
  const end = (e) => ptrs.delete(e.pointerId);
  window.addEventListener('pointerup', end); window.addEventListener('pointercancel', end);
})();

/* ---------- Limpeza de Palco / Fundo de Cena ---------- */
function clearMediaPreview() {
  if ($('pvFullscreenBg')) {
    clearBackdropClasses($('pvFullscreenBg'));
    $('pvFullscreenBg').hidden = true;
  }
  clearBackdropClasses($('liveOverlay'));
  if (typeof clearVideoVfxClasses === 'function') clearVideoVfxClasses();
}

$('cutsToggle')?.addEventListener('change', () => { $('rhythmBox').hidden = !$('cutsToggle').checked; });
$('rhythmGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => { $('rhythmGrid').querySelectorAll('.res-pill').forEach((b) => b.classList.remove('is-active')); btn.classList.add('is-active'); selectedRhythm = btn.dataset.rhythm; });
});
$('resGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => setResolutionChoice(btn.dataset.res));
});

/* ---------- Safe Zones, Timeline Playback & Review Editor ---------- */
const SAFE_MODES = [
  { id: 'off', label: '📱 Área segura', bottom: '' },
  { id: 'reels', label: '📱 Reels', bottom: 'Botões / Legenda Reels' },
  { id: 'tiktok', label: '🎵 TikTok', bottom: 'Descrição / Som TikTok' },
  { id: 'shorts', label: '▶ Shorts', bottom: 'Título / Canal Shorts' },
];
let safeModeIdx = 0;
$('safeZoneBtn')?.addEventListener('click', () => {
  safeModeIdx = (safeModeIdx + 1) % SAFE_MODES.length;
  const m = SAFE_MODES[safeModeIdx], sz = $('safeZones'), on = m.id !== 'off';
  sz.hidden = !on; if (on) { sz.dataset.platform = m.id; sz.querySelector('.sz-bottom').textContent = m.bottom; }
  $('safeZoneBtn').textContent = m.label; $('safeZoneBtn').classList.toggle('is-on', on);
});

$('pvBack2Btn')?.addEventListener('click', () => { const v = $('previewVideo'); if (v) v.currentTime = Math.max(0, (v.currentTime || 0) - 2); });
$('pvFwd2Btn')?.addEventListener('click', () => { const v = $('previewVideo'); if (v) v.currentTime = Math.min(v.duration || 999, (v.currentTime || 0) + 2); });
$('pvPlayPauseBtn')?.addEventListener('click', () => {
  const v = $('previewVideo'); if (!v) return;
  if (v.paused) { v.muted = false; v.play().catch(() => {}); }
  else v.pause();
});
let _pvRafId = 0;
function _pvTickLoop() {
  const vid = $('previewVideo');
  if (!vid || vid.paused || vid.ended) {
    _pvRafId = 0;
    syncPlaybackWords();
    syncBackdropOverlayPhase(activePreviewCaptionIdx >= 0 ? currentCaptions[activePreviewCaptionIdx] : null, null);
    return;
  }
  const t = vid.currentTime || 0;
  if ($('resultBox').hidden && currentCaptions.length) {
    const capIdx = currentCaptions.findIndex((c) => t >= Number(c.orig_s ?? c.s ?? 0) && t <= Number(c.orig_e ?? c.e ?? 999));
    if (capIdx >= 0 && activePreviewCaptionIdx !== capIdx) {
      activePreviewCaptionIdx = capIdx; syncOverlay(true); renderSyncTimeline();
    } else {
      if (capIdx >= 0) {
        const cap = currentCaptions[capIdx];
        const bdCur = getCapBackdropFx(cap);
        if (!bdCur && selectedLines === 2) {
          const firstRendered = $('liveOverlay')?.querySelector('[data-widx]')?.dataset?.widx;
          const expectedHtml = PV.buildCaptionHtmlFromData(cap, selectedStyle, PV.STYLE_DEFAULTS[selectedStyle]?.upper ?? true, 2, t, null, false);
          const mTmp = expectedHtml.match(/data-widx="(\d+)"/);
          if (mTmp && firstRendered != null && mTmp[1] !== firstRendered) {
            syncOverlay(true);
          }
        }
      }
      syncPlaybackWords();
      syncBackdropOverlayPhase(capIdx >= 0 ? currentCaptions[capIdx] : null, t);
    }
  }
  _pvRafId = requestAnimationFrame(_pvTickLoop);
}
$('previewVideo')?.addEventListener('play', () => {
  if ($('pvPlayPauseBtn')) $('pvPlayPauseBtn').textContent = '⏸ Pausar';
  if (!_pvRafId) _pvRafId = requestAnimationFrame(_pvTickLoop);
});
$('previewVideo')?.addEventListener('pause', () => {
  if ($('pvPlayPauseBtn')) $('pvPlayPauseBtn').textContent = '▶ Reproduzir';
  syncPlaybackWords();
  syncBackdropOverlayPhase(activePreviewCaptionIdx >= 0 ? currentCaptions[activePreviewCaptionIdx] : null, null);
});
$('previewVideo')?.addEventListener('seeked', () => {
  syncPlaybackWords();
  syncBackdropOverlayPhase(activePreviewCaptionIdx >= 0 ? currentCaptions[activePreviewCaptionIdx] : null, $('previewVideo')?.currentTime);
});

$('previewVideo')?.addEventListener('timeupdate', () => {
  const vid = $('previewVideo'); if (!vid) return;
  const t = vid.currentTime || 0;
  const dur = Number(vid.duration || 0);
  if ($('pvTimeReadout')) $('pvTimeReadout').textContent = `${fmtMMSS(editedTimeFromOrig(t))} / ${fmtMMSS(editedDuration() || dur)}`;
  if (!$('resultBox').hidden) return;
  if ($('stlPlayheadVal')) $('stlPlayheadVal').textContent = editedTimeFromOrig(t).toFixed(1) + 's';
  if (currentCaptions.length) {
    const capIdx = currentCaptions.findIndex((c) => t >= Number(c.orig_s ?? c.s ?? 0) && t <= Number(c.orig_e ?? c.e ?? 999));
    if (capIdx >= 0 && activePreviewCaptionIdx !== capIdx) {
      activePreviewCaptionIdx = capIdx; syncOverlay(true); renderSyncTimeline();
    } else {
      syncPlaybackWords();
    }
  }
});

function probeLocalVideoMeta(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const v = document.createElement('video');
    v.preload = 'metadata';
    v.muted = true;
    v.playsInline = true;
    v.src = url;
    const done = (dur = 0, thumbUrl = '') => {
      try { URL.revokeObjectURL(url); } catch {}
      resolve({ duration: dur, thumbUrl });
    };
    const timer = setTimeout(() => done(0, ''), 3500);
    v.onloadedmetadata = () => {
      const dur = Number(v.duration || 0);
      try {
        v.currentTime = Math.min(0.25, dur > 0 ? dur * 0.1 : 0);
      } catch {
        clearTimeout(timer); done(dur, '');
      }
    };
    v.onseeked = () => {
      clearTimeout(timer);
      try {
        const c = document.createElement('canvas');
        c.width = 96; c.height = 128;
        const ctx = c.getContext('2d');
        if (ctx && v.videoWidth && v.videoHeight) {
          ctx.drawImage(v, 0, 0, c.width, c.height);
          done(Number(v.duration || 0), c.toDataURL('image/jpeg', 0.65));
          return;
        }
      } catch {}
      done(Number(v.duration || 0), '');
    };
    v.onerror = () => { clearTimeout(timer); done(0, ''); };
  });
}

function renderVideoQueue() {
  const box = $('videoQueueBox'), list = $('videoQueueList'), ttl = $('videoQueueTitle');
  if (!box || !list) return;
  if (!selectedFiles.length) {
    box.hidden = true;
    list.replaceChildren();
    videoUnlocked = false;
    selectedFile = null;
    if ($('generateBtn')) $('generateBtn').disabled = true;
    if ($('uploadTitle')) $('uploadTitle').textContent = 'Escolher um ou mais vídeos (takes)';
    if ($('uploadSub')) $('uploadSub').textContent = 'Toque ou arraste seus vídeos (MP4, MOV, WebM)';
    document.querySelectorAll('#wizardStepper .ws-pill').forEach((pill) => {
      const ps = Number(pill.dataset.step);
      pill.disabled = ps > 1;
    });
    return;
  }
  box.hidden = false;
  const totalMB = selectedFiles.reduce((acc, it) => acc + it.sizeMB, 0);
  const totalDur = selectedFiles.reduce((acc, it) => acc + (Number(it.duration) || 0), 0);
  if (ttl) {
    const durTag = totalDur > 0 ? ` · ${fmtMMSS(totalDur)}` : '';
    ttl.textContent = `Vídeos na sequência (${selectedFiles.length}/20)${durTag} · ${totalMB.toFixed(1)} MB`;
  }
  if ($('uploadTitle')) {
    $('uploadTitle').textContent = selectedFiles.length === 1
      ? selectedFiles[0].name
      : `${selectedFiles.length} takes selecionados`;
  }
  if ($('uploadSub')) {
    $('uploadSub').textContent = `${totalMB.toFixed(1)} MB / 850 MB · Use ↑ ↓ para ordenar ou ＋ Mais vídeo (até 20 takes)`;
  }
  list.replaceChildren();
  selectedFiles.forEach((item, idx) => {
    const row = document.createElement('div');
    row.className = 'vq-item';
    const ord = document.createElement('span'); ord.className = 'vq-order'; ord.textContent = String(idx + 1);
    const thumb = item.thumbUrl ? document.createElement('img') : document.createElement('div');
    thumb.className = 'vq-thumb';
    if (item.thumbUrl) { thumb.src = item.thumbUrl; thumb.alt = item.name; }
    else { thumb.style.display = 'grid'; thumb.style.placeItems = 'center'; thumb.textContent = '🎬'; }
    const meta = document.createElement('div'); meta.className = 'vq-meta';
    const nm = document.createElement('strong'); nm.textContent = item.name;
    const sub = document.createElement('small');
    sub.textContent = `${item.duration > 0 ? fmtMMSS(item.duration) + ' · ' : ''}${item.sizeMB.toFixed(1)} MB`;
    meta.append(nm, sub);
    const acts = document.createElement('div'); acts.className = 'vq-actions';
    const upBtn = document.createElement('button'); upBtn.type = 'button'; upBtn.className = 'vq-btn'; upBtn.textContent = '↑'; upBtn.title = 'Mover para cima';
    upBtn.disabled = (idx === 0);
    upBtn.addEventListener('click', () => {
      if (idx === 0) return;
      [selectedFiles[idx - 1], selectedFiles[idx]] = [selectedFiles[idx], selectedFiles[idx - 1]];
      syncPrimaryFilePreview(); renderVideoQueue();
    });
    const dnBtn = document.createElement('button'); dnBtn.type = 'button'; dnBtn.className = 'vq-btn'; dnBtn.textContent = '↓'; dnBtn.title = 'Mover para baixo';
    dnBtn.disabled = (idx === selectedFiles.length - 1);
    dnBtn.addEventListener('click', () => {
      if (idx >= selectedFiles.length - 1) return;
      [selectedFiles[idx], selectedFiles[idx + 1]] = [selectedFiles[idx + 1], selectedFiles[idx]];
      syncPrimaryFilePreview(); renderVideoQueue();
    });
    const delBtn = document.createElement('button'); delBtn.type = 'button'; delBtn.className = 'vq-btn is-del'; delBtn.textContent = '✕'; delBtn.title = 'Remover vídeo';
    delBtn.addEventListener('click', () => {
      selectedFiles.splice(idx, 1);
      syncPrimaryFilePreview(); renderVideoQueue();
    });
    acts.append(upBtn, dnBtn, delBtn);
    row.append(ord, thumb, meta, acts);
    list.append(row);
  });
}

function syncPrimaryFilePreview() {
  selectedFile = selectedFiles[0]?.file || null;
  if (!selectedFile) return;
  try {
    const vid = $('previewVideo');
    const objUrl = URL.createObjectURL(selectedFile);
    setPreviewVideoSrcSafe(objUrl, true);
    vid.muted = true; vid.hidden = false; $('emptyStage').hidden = true;
    vid.addEventListener('loadedmetadata', () => {
      try {
        if ($('uploadSub') && vid.videoWidth && vid.videoHeight) {
          $('uploadSub').textContent = `Vídeo ${vid.videoWidth}×${vid.videoHeight} · ${fmtMMSS(vid.duration || 0)} — toque para trocar`;
        }
        vid.currentTime = 0.001;
        vid.play().then(() => setTimeout(() => { vid.pause(); vid.muted = false; vid.currentTime = 0.001; }, 110)).catch(() => { vid.muted = false; });
      } catch {}
    }, { once: true });
    vid.load();
  } catch {}
}

async function handleVideoFilesSelected(fileList, append = false) {
  const arr = [...(fileList || [])];
  if (!arr.length) return;
  const isVideoFile = (f) => (f.type || '').startsWith('video/') || /\.(mp4|mov|webm|m4v|mkv|avi)$/i.test(f.name || '');
  const valid = arr.filter(isVideoFile);
  if (!valid.length) {
    $('errorMsg').textContent = 'Formato inválido: selecione apenas arquivos de vídeo (MP4, MOV, WebM).';
    $('errorMsg').hidden = false;
    return;
  }
  const MAX_TAKES = 20;
  const MAX_TOTAL_BYTES = 850 * 1024 * 1024;
  const existingBytes = append ? selectedFiles.reduce((acc, it) => acc + (it.file?.size || 0), 0) : 0;
  const incomingBytes = valid.reduce((acc, f) => acc + (f.size || 0), 0);
  if ((existingBytes + incomingBytes) > MAX_TOTAL_BYTES) {
    $('errorMsg').textContent = `O total selecionado (${((existingBytes + incomingBytes) / (1024 * 1024)).toFixed(0)} MB) excede o limite de 850 MB por projeto.`;
    $('errorMsg').hidden = false;
    return;
  }
  const slotsLeft = append ? Math.max(0, MAX_TAKES - selectedFiles.length) : MAX_TAKES;
  if (slotsLeft <= 0) {
    $('errorMsg').textContent = `Limite de ${MAX_TAKES} takes por projeto atingido. Remova um vídeo antes de adicionar outro.`;
    $('errorMsg').hidden = false;
    return;
  }
  const toAdd = valid.slice(0, slotsLeft);
  if (valid.length > slotsLeft) {
    flash(`Máximo de ${MAX_TAKES} takes por projeto — adicionados os primeiros ${slotsLeft}.`);
  }
  $('errorMsg').hidden = true;
  if (!append) selectedFiles = [];

  for (const f of toAdd) {
    const meta = await probeLocalVideoMeta(f);
    selectedFiles.push({
      file: f,
      name: f.name || `video_${selectedFiles.length + 1}.mp4`,
      sizeMB: (f.size || 0) / (1024 * 1024),
      duration: meta.duration,
      thumbUrl: meta.thumbUrl,
    });
  }

  videoUnlocked = true; currentJobId = ''; clearSessionJob(); resumedFromServer = false; cachedVideoBlob = null; currentCaptions = []; currentTakeRanges = []; currentKeepRanges = [];
  if ($('aiDirectorResultBox')) $('aiDirectorResultBox').hidden = true;
  flowStage = 'transcribe'; activePreviewCaptionIdx = -1; fxPickedTarget = null;
  clearMediaPreview();
  $('reviewCard').hidden = true;
  if ($('goExportBtn')) $('goExportBtn').disabled = true;
  if ($('syncTimelineBox')) $('syncTimelineBox').hidden = true;
  $('generateBtn').textContent = '🚀 Gerar Vídeo Pronto →';
  $('liveOverlay').hidden = false; $('resultBox').hidden = true; $('generateBtn').disabled = false;

  syncPrimaryFilePreview();
  renderVideoQueue();
  document.querySelectorAll('#wizardStepper .ws-pill').forEach((pill) => {
    const ps = Number(pill.dataset.step);
    pill.disabled = ps > 1 && !videoUnlocked;
  });
  // Permanece na Etapa 1 exibindo o(s) vídeo(s) + atalhos Modo Automático e Modo Rápido
}

$('videoFile')?.addEventListener('change', (e) => {
  const files = e.target.files;
  const app = appendVideoMode;
  appendVideoMode = false;
  handleVideoFilesSelected(files, app);
  e.target.value = '';
});
$('addMoreVideosBtn')?.addEventListener('click', () => { appendVideoMode = true; $('videoFile')?.click(); });
$('clearVideosBtn')?.addEventListener('click', () => { selectedFiles = []; currentTakeRanges = []; renderVideoQueue(); });
$('step1NextBtn')?.addEventListener('click', () => { if (selectedFiles.length) { setAutoOnlyUi(false); goToStep(2); } });

(() => {
  const box = $('uploadBox');
  if (!box) return;
  ['dragenter', 'dragover'].forEach((ev) => box.addEventListener(ev, (e) => { e.preventDefault(); box.classList.add('is-dragover'); }));
  ['dragleave', 'drop'].forEach((ev) => box.addEventListener(ev, (e) => { e.preventDefault(); box.classList.remove('is-dragover'); }));
  box.addEventListener('drop', (e) => {
    const files = [...(e.dataTransfer?.files || [])];
    if (files.length) handleVideoFilesSelected(files, selectedFiles.length > 0);
  });
})();

function guessDefaultMainIdx(tokens) {
  const n = tokens.length;
  let best = 0, bestSc = -1e9;
  tokens.forEach((t, i) => {
    const clean = t.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
    const c = clean.length;
    let sc = _STOPWORDS_PT.has(clean) ? c - 12 : c;
    if (n >= 4 && (i === 1 || i === n - 2)) sc -= 3;
    if (sc > bestSc) { bestSc = sc; best = i; }
  });
  return best;
}

const _STOPWORDS_PT = new Set(['a', 'o', 'e', 'de', 'da', 'do', 'em', 'um', 'uma', 'uns', 'umas', 'para', 'pra', 'com', 'que', 'se', 'no', 'na', 'nos', 'nas', 'os', 'as', 'ao', 'aos', 'por', 'mais', 'como', 'mas', 'foi', 'ele', 'ela', 'eles', 'elas', 'seu', 'sua', 'seus', 'suas', 'meu', 'minha', 'meus', 'minhas', 'nosso', 'nossa', 'esse', 'essa', 'isso', 'este', 'esta', 'isto', 'aquele', 'aquela', 'então', 'entao', 'ou', 'ser', 'quando', 'muito', 'há', 'já', 'está', 'eu', 'você', 'só', 'aqui', 'ali', 'lá', 'vai', 'vou', 'tem']);

function analyzeCaptionsSmart(captions, autoApply = false) {
  const caps = (captions || []);
  let activeTotal = 0, cutTotal = 0, suggestedHighlights = 0, suggestedCines = 0, suggestedBrolls = 0;
  caps.forEach((cap, idx) => {
    const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
    const n = toks.length;
    const scored = toks.map((t, i) => {
      const clean = t.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
      const len = clean.length;
      let sc = (_STOPWORDS_PT.has(clean) || len <= 2) ? 0 : len + (/^\d+$/.test(clean) ? 6 : 0);
      if (sc > 0 && n >= 4 && (i === 1 || i === n - 2)) sc -= 3.5;
      return { i, sc };
    }).sort((a, b) => b.sc - a.sc);
    let topIndices = scored.filter((x) => x.sc >= 3.5).slice(0, 1).map((x) => x.i);
    if (!topIndices.length && toks.length) topIndices.push(guessDefaultMainIdx(toks));
    if (topIndices.length === 1 && topIndices[0] > 0) {
      const prevClean = toks[topIndices[0] - 1].toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]/g, '');
      const curClean = toks[topIndices[0]].toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]/g, '');
      if ((prevClean === 'por' && ['mes', 'dia', 'ano', 'hora', 'semana', 'aqui'].includes(curClean))
        || (prevClean === 'de' && ['verdade', 'graca', 'gracas', 'fato'].includes(curClean))
        || (prevClean === 'sem' && ['duvida', 'parar'].includes(curClean))
        || (prevClean === 'todo' && ['dia', 'mundo'].includes(curClean))) {
        topIndices = [topIndices[0] - 1, topIndices[0]];
      }
    }
    const prevEnd = idx > 0 ? Number(caps[idx - 1].e || 0) : 0;
    const pauseGap = idx > 0 ? Math.max(0, Number(cap.s || 0) - prevEnd) : 0;
    const isStrongMoment = (!cap.cut && idx % 4 === 1 && toks.length >= 3);
    const suggestBroll = (!cap.cut && (pauseGap >= 0.6 || toks.length >= 7) && (idx % 3 === 2));
    cap._analysis = {
      keyIndices: topIndices,
      suggestCine: isStrongMoment,
      suggestBroll,
      pauseGap: Number(pauseGap.toFixed(1)),
    };
    if (cap.cut) {
      cutTotal++;
    } else {
      activeTotal++;
      if (topIndices.length) suggestedHighlights++;
      if (isStrongMoment) suggestedCines++;
      if (suggestBroll) suggestedBrolls++;
    }

    if (autoApply) {
      cap.main_indices = [...topIndices];
      cap.main_idx = topIndices[0] ?? 0;
      delete cap.cine_indices;
    }
  });
  return { total: activeTotal, cutTotal, allTotal: caps.length, suggestedHighlights, suggestedCines, suggestedBrolls };
}

// O vídeo da prévia é o ORIGINAL (com os trechos cortados), mas o relógio
// deve mostrar o tempo do vídeo FINAL (editado) — como o render entrega.
function editedTimeFromOrig(t) {
  const ranges = (typeof currentKeepRanges !== 'undefined' && currentKeepRanges.length) ? currentKeepRanges : null;
  if (!ranges) return t;
  let acc = 0;
  for (const r of ranges) {
    const s = Number(r.s || 0), e = Number(r.e || 0);
    if (t < s) return acc;
    if (t <= e) return acc + (t - s);
    acc += (e - s);
  }
  return acc;
}
function editedDuration() {
  const ranges = (typeof currentKeepRanges !== 'undefined' && currentKeepRanges.length) ? currentKeepRanges : null;
  if (!ranges) return Number($('previewVideo')?.duration || 0);
  return ranges.reduce((a, r) => a + Math.max(0, Number(r.e || 0) - Number(r.s || 0)), 0);
}

// Sessão recuperável: se a página recarregar no meio do trabalho, o job
// (que vive ~4h no servidor) é reanexado em vez de perdido.
var resumedFromServer = false;
function saveSessionJob() {
  try { if (currentJobId) localStorage.setItem('euEditoJob', JSON.stringify({ id: currentJobId, ts: Date.now() })); } catch {}
}
function clearSessionJob() {
  try { localStorage.removeItem('euEditoJob'); } catch {}
}
async function tryResumeSavedJob() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem('euEditoJob') || 'null'); } catch {}
  if (!saved || !saved.id || (Date.now() - Number(saved.ts || 0)) > 4 * 3600 * 1000) return;
  try {
    const st = await safeJson(await fetch('/api/jobs/' + saved.id));
    if (!st || st.error || !st.status) { clearSessionJob(); return; }
    // Se o usuario ja comecou um trabalho novo nesta pagina (escolheu outro
    // video ou ja tem outro job ativo), a sessao antiga nao pode sobrescrever
    // o editor — era isso que fazia um texto antigo "piscar" na tela.
    if ((typeof selectedFiles !== 'undefined' && selectedFiles && selectedFiles.length) || (typeof selectedFile !== 'undefined' && selectedFile)) return;
    if (currentJobId && currentJobId !== saved.id) return;
    currentJobId = saved.id;
    videoUnlocked = true;
    if (Array.isArray(st.captions) && st.captions.length) currentCaptions = st.captions.map((c) => ({ ...c }));
    if (Array.isArray(st.keep_ranges) && st.keep_ranges.length) currentKeepRanges = st.keep_ranges;
    if (st.status === 'done' && st.video_url) {
      lastVideoUrl = st.video_url; cachedVideoBlob = null; cachedShareFile = null;
      if ($('previewCard')) $('previewCard').hidden = false;
      setPreviewVideoSrcSafe(st.video_url, false);
      if ($('previewVideo')) { $('previewVideo').muted = false; $('previewVideo').hidden = false; }
      if ($('emptyStage')) $('emptyStage').hidden = true;
      if ($('liveOverlay')) $('liveOverlay').hidden = true;
      $('downloadMp4').href = st.video_url + '?dl=1'; $('downloadMp4').download = `eu-edito-${currentJobId || 'pronto'}.mp4`;
      if (st.srt_url) { $('downloadSrt').href = st.srt_url; $('downloadSrt').download = `eu-edito-${currentJobId || 'pronto'}.srt`; }
      if (isMobileOrStandalonePWA()) { ensureCachedVideoFile().catch(() => {}); }
      if ($('shareBtn')) $('shareBtn').hidden = !(navigator.share || /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || ''));
      if ($('transcriptText')) $('transcriptText').textContent = st.transcript || '';
      if ($('statsRow') && st.stats) $('statsRow').innerHTML = `<div class="stat-pill"><strong>${st.stats.resolution}</strong><small>Qualidade</small></div><div class="stat-pill"><strong>${st.stats.duration}s</strong><small>Duração</small></div><div class="stat-pill"><strong>${st.stats.removed_seconds}s</strong><small>Cortados</small></div>`;
      if ($('expiryNote')) $('expiryNote').textContent = st.expires_at ? `⏳ Este vídeo fica disponível até às ${new Date(st.expires_at * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })} — baixe agora pra não perder.` : '';
      if ($('resultBox')) $('resultBox').hidden = false;
      flowStage = 'render';
      resumedFromServer = true;
      goToStep(5);
    } else if (st.status === 'review' && Array.isArray(st.captions) && st.captions.length) {
      const freshCaps = st.captions.map((c) => ({ ...c }));
      currentCaptions = freshCaps;
      if ($('previewCard')) $('previewCard').hidden = false;
      setPreviewVideoSrcSafe('/api/jobs/' + saved.id + '/source', true);
      if ($('previewVideo')) { $('previewVideo').muted = true; $('previewVideo').hidden = false; }
      if ($('emptyStage')) $('emptyStage').hidden = true;
      if ($('liveOverlay')) $('liveOverlay').hidden = false;
      if ($('reviewCard')) $('reviewCard').hidden = false;
      flowStage = 'render';
      if ($('transcribeBtn')) { $('transcribeBtn').disabled = false; $('transcribeBtn').textContent = '🔄 Reprocessar Transcrição'; }
      if ($('generateBtn')) { $('generateBtn').textContent = '🚀 Gerar Vídeo Pronto →'; $('generateBtn').disabled = false; }
      goToStep(3);
      resumedFromServer = true;
      try { analyzeCaptionsSmart(freshCaps, true); renderCaptionEditor(freshCaps); renderSyncTimeline(); syncOverlay(false); } catch {}
      flash('Sessão recuperada: seu vídeo e legendas voltaram — pode continuar editando!');
    }
  } catch {}
}

function fmtMMSS(sec) {
  const s = Math.max(0, Number(sec || 0));
  const m = Math.floor(s / 60);
  const r = Math.floor(s % 60);
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function renderSyncTimeline() {
  const box = $('syncTimelineBox'), tracks = $('syncTimelineTracks');
  if (!box || !tracks) return;
  if (!currentCaptions.length) { box.hidden = true; return; }
  box.hidden = false;
  tracks.replaceChildren();
  const maxEnd = Math.max(
    1,
    ...currentCaptions.map((c) => Number(c.orig_e ?? c.e ?? 0)),
    ...currentTakeRanges.map((t) => Number(t.e || 0)),
    Number($('previewVideo')?.duration || 0)
  );
  const pct = (v) => Math.max(0, Math.min(100, (Number(v || 0) / maxEnd) * 100));

  // Faixa 0: Vídeos / Takes (quando múltiplos vídeos)
  if (currentTakeRanges.length > 1) {
    const rTk = document.createElement('div'); rTk.className = 'stl-row';
    currentTakeRanges.forEach((tk, idx) => {
      const b = document.createElement('div'); b.className = 'stl-block is-take';
      const left = pct(tk.s), width = Math.max(4, pct(tk.e) - left);
      b.style.left = left.toFixed(2) + '%'; b.style.width = width.toFixed(2) + '%';
      b.textContent = `🎬 Take ${idx + 1}`;
      b.title = `${tk.filename} (${fmtMMSS(tk.s)}–${fmtMMSS(tk.e)})`;
      b.addEventListener('click', () => {
        const vid = $('previewVideo');
        if (vid) vid.currentTime = Number(tk.s || 0);
      });
      rTk.append(b);
    });
    tracks.append(rTk);
  }

  // Faixa 1: Blocos de Fala / Legenda (incluindo blocos cortados riscados em vermelho)
  const rCap = document.createElement('div'); rCap.className = 'stl-row';
  currentCaptions.forEach((cap, idx) => {
    const b = document.createElement('div');
    b.className = 'stl-block' + (cap.cut ? ' is-cut' : (activePreviewCaptionIdx === idx ? ' is-active' : ''));
    const cS = Number(cap.orig_s ?? cap.s ?? 0);
    const cE = Number(cap.orig_e ?? cap.e ?? (cS + 0.5));
    const left = pct(cS), width = Math.max(3, pct(cE) - left);
    b.style.left = left.toFixed(2) + '%'; b.style.width = width.toFixed(2) + '%';
    b.textContent = `${cap.cut ? '✂ ' : ''}${idx + 1}. ${(cap.text || '').slice(0, 14)}`;
    b.title = `${cap.cut ? '[CORTADO — clique para ouvir ou restaurar] ' : ''}${fmtMMSS(cS)}–${fmtMMSS(cE)}: ${cap.text}`;
    b.addEventListener('click', () => focusCaptionCard(idx, true));
    rCap.append(b);
  });
  tracks.append(rCap);

  // Faixa 2: Efeitos Gráficos e Fundos de Cena
  const fxCaps = currentCaptions.map((c, idx) => ({ c, idx })).filter(({ c }) => !c.cut && ((c.effects && c.effects.length) || (c.graphic_fx && c.graphic_fx !== 'none')));
  if (fxCaps.length) {
    const rFx = document.createElement('div'); rFx.className = 'stl-row';
    const bMap = PV.BACKDROP_FX || {};
    fxCaps.forEach(({ c, idx }) => {
      const fxList = (c.effects && c.effects.length) ? c.effects : [{ fx: c.graphic_fx, span: 1 }];
      const hasBackdrop = fxList.some((ef) => bMap[ef.fx]);
      const maxSpan = Math.max(1, ...fxList.map((ef) => (ef.scope === 'scene' ? Number(ef.span || 2) : 1)));
      const endCap = currentCaptions[Math.min(currentCaptions.length - 1, idx + maxSpan - 1)] || c;
      const b = document.createElement('div');
      b.className = 'stl-block ' + (hasBackdrop ? 'is-scene' : 'is-fx');
      const fS = Number(c.orig_s ?? c.s ?? 0);
      const fE = Number(endCap.orig_e ?? endCap.e ?? c.orig_e ?? c.e ?? (fS + 0.5));
      const left = pct(fS), width = Math.max(3, pct(fE) - left);
      b.style.left = left.toFixed(2) + '%'; b.style.width = width.toFixed(2) + '%';
      const labels = fxList.map((ef) => FX_LABELS[ef.fx] || ef.fx).join(', ');
      b.textContent = (hasBackdrop ? '🎬 ' : '✨ ') + labels;
      b.title = `${labels}${maxSpan > 1 ? ` (${maxSpan} frases)` : ''}`;
      b.addEventListener('click', () => focusCaptionCard(idx, true));
      rFx.append(b);
    });
    tracks.append(rFx);
  }

  // Faixa 3: Camadas & B-roll
  if (Array.isArray(currentLayers) && currentLayers.length) {
    const rLy = document.createElement('div'); rLy.className = 'stl-row';
    currentLayers.forEach((ly) => {
      const b = document.createElement('div');
      b.className = 'stl-block is-layer';
      const ls = Number(ly.orig_start ?? ly.start ?? 0);
      const le = Number(ly.orig_end ?? ly.end ?? (ls + 3));
      const left = pct(ls), width = Math.max(4, pct(le) - left);
      b.style.left = left.toFixed(2) + '%'; b.style.width = width.toFixed(2) + '%';
      b.textContent = `🖼️ ${ly.label}`;
      b.title = `${ly.label} (${fmtMMSS(ls)}–${fmtMMSS(le)})`;
      b.addEventListener('click', () => {
        if (ly.startCapIdx != null && currentCaptions[ly.startCapIdx]) focusCaptionCard(ly.startCapIdx, true);
      });
      rLy.append(b);
    });
    tracks.append(rLy);
  }
}

function focusCaptionCard(idx, play = false) {
  if (idx < 0 || idx >= currentCaptions.length) return;
  activePreviewCaptionIdx = idx;
  const cap = currentCaptions[idx];
  syncOverlay(play);
  renderSyncTimeline();
  document.querySelectorAll('#captionEditorList .cap-edit-row').forEach((el, i) => el.classList.toggle('is-active-card', i === idx));
  const targetRow = document.querySelectorAll('#captionEditorList .cap-edit-row')[idx];
  targetRow?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  const vid = $('previewVideo');
  if (vid) {
    vid.muted = false;
    vid.currentTime = Math.max(0, Number(cap.orig_s ?? cap.s ?? 0));
    if (play) vid.play().catch(() => {});
  }
}

$('prevCardBtn')?.addEventListener('click', () => focusCaptionCard(Math.max(0, activePreviewCaptionIdx <= 0 ? 0 : activePreviewCaptionIdx - 1), false));
$('nextCardBtn')?.addEventListener('click', () => focusCaptionCard(Math.min(currentCaptions.length - 1, activePreviewCaptionIdx + 1), false));
  $('applyAutoSuggestionsBtn')?.addEventListener('click', () => {
  analyzeCaptionsSmart(currentCaptions, true);
  renderCaptionEditor(currentCaptions);
  syncOverlay(true);
  markDirtyAfterRender();
});

let lastRetakesRemoved = 0;

function updateReviewSummaryText() {
  if (!$('reviewAnalysisSummary')) return;
  const activeCount = currentCaptions.filter((c) => !c.cut).length;
  const cutCount = currentCaptions.filter((c) => !!c.cut).length;
  const fxCount = currentCaptions.reduce((acc, c) => acc + (!c.cut && Array.isArray(c.effects) ? c.effects.length : 0), 0);
  const parts = [`${activeCount} fala${activeCount !== 1 ? 's' : ''} ativa${activeCount !== 1 ? 's' : ''}`];
  if (cutCount > 0) {
    parts.push(`✂️ ${cutCount} cortada${cutCount !== 1 ? 's' : ''} (riscada${cutCount !== 1 ? 's' : ''} — toque em ↩ Restaurar para recolocar)`);
  } else if (lastRetakesRemoved > 0) {
    parts.push(`🎯 ${lastRetakesRemoved} erro${lastRetakesRemoved > 1 ? 's' : ''} repetido${lastRetakesRemoved > 1 ? 's' : ''} cortado${lastRetakesRemoved > 1 ? 's' : ''}`);
  }
  if (fxCount > 0) parts.push(`🎬 ${fxCount} efeito${fxCount > 1 ? 's' : ''} IA`);
  $('reviewAnalysisSummary').textContent = parts.join(' · ');
}

function renderCaptionEditor(captions) {
  currentCaptions = (captions || []).map((c) => ({ ...c }));
  analyzeCaptionsSmart(currentCaptions, false);
  if (activePreviewCaptionIdx < 0 || !currentCaptions[activePreviewCaptionIdx] || currentCaptions[activePreviewCaptionIdx].cut) {
    const firstActive = currentCaptions.findIndex((c) => !c.cut);
    if (firstActive >= 0) activePreviewCaptionIdx = firstActive;
  }
  updateReviewSummaryText();
  const list = $('captionEditorList'); list.replaceChildren();

  currentCaptions.forEach((cap, idx) => {
    const row = document.createElement('div');
    row.className = 'cap-edit-row' + (activePreviewCaptionIdx === idx ? ' is-active-card' : '') + (cap.cut ? ' is-cut' : '') + (cap.auto_cut ? ' is-auto-cut' : '');

    const cutBadge = document.createElement('div');
    cutBadge.className = 'cap-cut-badge';
    cutBadge.hidden = !cap.cut;
    cutBadge.textContent = cap.auto_cut
      ? '✂️ Cortado automaticamente na decupagem · toque em ▶ para ouvir ou em ↩ Restaurar para recolocar'
      : '✂️ Fala cortada · toque em ↩ Restaurar para recolocar no vídeo';

    const topBar = document.createElement('div'); topBar.className = 'cap-edit-top';
    const playBtn = document.createElement('button'); playBtn.type = 'button'; playBtn.className = 'cap-edit-play'; playBtn.textContent = '▶';
    playBtn.title = 'Ouvir este trecho no vídeo original';
    playBtn.addEventListener('click', () => focusCaptionCard(idx, true));

    const rewindBtn = document.createElement('button'); rewindBtn.type = 'button'; rewindBtn.className = 'mini-pill-btn'; rewindBtn.textContent = '⏮';
    rewindBtn.title = 'Voltar ao início do bloco';
    rewindBtn.addEventListener('click', () => focusCaptionCard(idx, false));

    const tm = document.createElement('span'); tm.className = 'cap-edit-time';
    const dispS = Number(cap.orig_s ?? cap.s ?? 0);
    const dispE = Number(cap.orig_e ?? cap.e ?? dispS);
    tm.textContent = `${fmtMMSS(dispS)}–${fmtMMSS(dispE)}`;

    const inp = document.createElement('input'); inp.type = 'text'; inp.className = 'cap-edit-input'; inp.value = cap.text || '';

    const cutBtn = document.createElement('button'); cutBtn.type = 'button';
    cutBtn.className = 'cap-edit-cut' + (cap.cut ? ' is-restore' : '');
    cutBtn.textContent = cap.cut ? '↩ Restaurar' : '✂️ Cortar';
    cutBtn.title = cap.cut ? 'Recolocar esta fala no vídeo' : 'Cortar esta fala do vídeo';
    cutBtn.addEventListener('click', () => {
      const nowCut = !currentCaptions[idx].cut;
      currentCaptions[idx].cut = nowCut;
      row.classList.toggle('is-cut', nowCut);
      cutBadge.hidden = !nowCut;
      cutBadge.textContent = currentCaptions[idx].auto_cut
        ? '✂️ Cortado automaticamente na decupagem · toque em ▶ para ouvir ou em ↩ Restaurar para recolocar'
        : '✂️ Fala cortada · toque em ↩ Restaurar para recolocar no vídeo';
      cutBtn.classList.toggle('is-restore', nowCut);
      cutBtn.textContent = nowCut ? '↩ Restaurar' : '✂️ Cortar';
      cutBtn.title = nowCut ? 'Recolocar esta fala no vídeo' : 'Cortar esta fala do vídeo';
      chipsBox.hidden = nowCut;
      updateReviewSummaryText();
      renderSyncTimeline();
      syncOverlay(false);
      markDirtyAfterRender();
      flash(nowCut ? '✂️ Fala cortada! Toque em ↩ Restaurar se quiser voltar.' : '↩ Fala recolocada no vídeo!');
    });

    topBar.append(playBtn, rewindBtn, tm, inp, cutBtn);

    const chipsBox = document.createElement('div'); chipsBox.className = 'cap-word-chips';
    chipsBox.hidden = !!cap.cut;

    function renderChipsAndSummary() {
      const toks = (inp.value || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
      chipsBox.replaceChildren();
      if (!toks.length) return;
      if (!Array.isArray(currentCaptions[idx].main_indices) || !currentCaptions[idx].main_indices.length) {
        const keySug = currentCaptions[idx]._analysis?.keyIndices;
        const defList = (Array.isArray(keySug) && keySug.length)
          ? keySug.filter((k) => k >= 0 && k < toks.length)
          : [currentCaptions[idx].main_idx ?? guessDefaultMainIdx(toks)];
        const safeList = defList.length ? defList : [guessDefaultMainIdx(toks)];
        currentCaptions[idx].main_indices = [...safeList];
        currentCaptions[idx].main_idx = safeList[0];
      }
      const mSet = new Set(currentCaptions[idx].main_indices);

      toks.forEach((tok, wIdx) => {
        const chip = document.createElement('button'); chip.type = 'button';
        chip.className = 'cap-word-chip' + (mSet.has(wIdx) ? ' is-main' : '');
        chip.textContent = tok;
        chip.addEventListener('click', () => {
          const curSet = new Set(currentCaptions[idx].main_indices || []);
          if (curSet.has(wIdx) && curSet.size > 1) curSet.delete(wIdx); else curSet.add(wIdx);
          currentCaptions[idx].main_indices = [...curSet].sort((a, b) => a - b);
          currentCaptions[idx].main_idx = currentCaptions[idx].main_indices[0];
          currentCaptions[idx]._mainWords = currentCaptions[idx].main_indices.map((i2) => String(toks[i2] || '').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')).filter(Boolean);
          activePreviewCaptionIdx = idx; renderChipsAndSummary(); syncOverlay(true); if (typeof syncSelectionUI === 'function') syncSelectionUI(); markDirtyAfterRender();
        });
        chipsBox.append(chip);
      });
    }
    renderChipsAndSummary();

    inp.addEventListener('focus', () => focusCaptionCard(idx, false));
    inp.addEventListener('input', () => {
      // O destaque acompanha a PALAVRA, nao a posicao: ao editar o texto, os
      // indices sao remapeados para as mesmas palavras no texto novo. A
      // palavra de destaque fica guardada (cap._mainWords) para sobreviver
      // aos estados intermediarios da digitacao (ex.: apagar tudo e
      // redigitar a fala — o destaque nao se perde no meio do caminho).
      const capEd = currentCaptions[idx];
      const normW = (w) => String(w || '').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
      const toksOf = (t) => String(t || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
      const oldToks = toksOf(capEd.text);
      const oldSet = new Set(Array.isArray(capEd.main_indices) && capEd.main_indices.length ? capEd.main_indices : [Number(capEd.main_idx ?? 0)]);
      // A memoria (_mainWords) manda durante a edicao: os indices atuais
      // podem apontar pra outra palavra no texto intermediario (ex.: o
      // indice antigo cai em "mil" enquanto "reais" ainda nao foi digitado)
      // e nao podem trocar a identidade do destaque no meio da digitacao.
      let wanted = [];
      if (Array.isArray(capEd._mainWords) && capEd._mainWords.length) wanted = capEd._mainWords;
      else wanted = oldToks.filter((_, i2) => oldSet.has(i2)).map(normW).filter(Boolean);
      capEd.text = inp.value;
      const newToks = toksOf(inp.value);
      const usedJ = new Set(); const mapped = [];
      wanted.forEach((w) => {
        const j = newToks.findIndex((t, ti) => !usedJ.has(ti) && normW(t) === w);
        if (j >= 0) { usedJ.add(j); mapped.push(j); }
      });
      if (mapped.length) {
        capEd.main_indices = mapped.sort((a, b) => a - b); capEd.main_idx = capEd.main_indices[0];
        capEd._mainWords = mapped.map((j) => normW(newToks[j]));
      } else if (wanted.length) {
        capEd._mainWords = wanted;
      } else if (newToks.length) {
        const g = guessDefaultMainIdx(newToks); capEd.main_indices = [g]; capEd.main_idx = g;
        capEd._mainWords = [normW(newToks[g])];
      }
      activePreviewCaptionIdx = idx; renderChipsAndSummary(); syncOverlay(false); renderSyncTimeline(); markDirtyAfterRender();
    });
    inp.addEventListener('change', () => {
      // Ao sair do campo, reconciliacao final: se a palavra guardada existe
      // no texto final, os indices sao remapeados para ela; se sumiu de vez,
      // um novo destaque automatico e escolhido para esta fala.
      const capEd = currentCaptions[idx];
      const normW = (w) => String(w || '').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
      const toks = String(capEd.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
      if (!toks.length) return;
      const mem = Array.isArray(capEd._mainWords) ? capEd._mainWords.filter(Boolean) : [];
      if (mem.length) {
        const usedJ = new Set(); const mapped = [];
        mem.forEach((w) => {
          const j = toks.findIndex((t, ti) => !usedJ.has(ti) && normW(t) === w);
          if (j >= 0) { usedJ.add(j); mapped.push(j); }
        });
        if (mapped.length) {
          const sorted = mapped.sort((a, b) => a - b);
          const changed = JSON.stringify(sorted) !== JSON.stringify([...(capEd.main_indices || [])].sort((a, b) => a - b));
          capEd.main_indices = sorted; capEd.main_idx = sorted[0];
          if (changed) { renderChipsAndSummary(); syncOverlay(false); markDirtyAfterRender(); }
          return;
        }
      }
      const valid = (capEd.main_indices || []).some((i2) => i2 >= 0 && i2 < toks.length);
      if (!valid) {
        const g = guessDefaultMainIdx(toks); capEd.main_indices = [g]; capEd.main_idx = g;
        capEd._mainWords = [normW(toks[g])];
        renderChipsAndSummary(); syncOverlay(false); markDirtyAfterRender();
      }
    });

    row.append(cutBadge, topBar, chipsBox);
    list.append(row);
  });
  if (typeof populateLayerCapSelect === 'function') populateLayerCapSelect();
  renderSyncTimeline();
}

async function safeJson(res) {
  const txt = await res.text();
  try { return JSON.parse(txt); } catch { throw new Error(`Servidor ocupado (HTTP ${res.status}).`); }
}

function uploadWithProgress(filesOrFile) {
  const list = Array.isArray(filesOrFile) ? filesOrFile.map((x) => x.file || x) : [filesOrFile];
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest(); xhr.open('POST', '/api/upload', true);
    xhr.timeout = 600000; // 10 min para vídeos grandes (até 850 MB / 20 takes)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && e.total > 0) {
        const rawPct = Math.round((e.loaded / e.total) * 100);
        const pct = Math.min(25, Math.max(5, Math.round((e.loaded / e.total) * 25)));
        const loadedMB = (e.loaded / (1024 * 1024)).toFixed(1);
        const totalMB = (e.total / (1024 * 1024)).toFixed(1);
        $('progressText').textContent = list.length > 1
          ? `Enviando ${list.length} takes… ${rawPct}% (${loadedMB} / ${totalMB} MB)`
          : `Enviando vídeo… ${rawPct}% (${loadedMB} / ${totalMB} MB)`;
        $('progressPct').textContent = pct + '%'; $('progressFill').style.width = pct + '%';
      }
    };
    xhr.onload = () => {
      try { const d = JSON.parse(xhr.responseText || '{}'); if (xhr.status >= 200 && xhr.status < 300 && !d.error) resolve(d); else reject(new Error(d.error || 'Erro no upload.')); }
      catch { reject(new Error(`Resposta inválida (${xhr.status}).`)); }
    };
    xhr.onerror = () => reject(new Error('Falha de rede durante o envio. Verifique sua conexão e tente novamente.'));
    xhr.ontimeout = () => reject(new Error('O envio demorou mais de 10 minutos. Tente uma conexão mais estável ou reduza o tamanho do arquivo.'));
    const fd = new FormData();
    list.forEach((file, idx) => fd.append('video', file, file.name || `video_${idx + 1}.mp4`));
    xhr.send(fd);
  });
}

function buildRenderPayload() {
  const { compositions, brolls } = (typeof buildCompositionsAndBrollsForRender === 'function')
    ? buildCompositionsAndBrollsForRender()
    : { compositions: [], brolls: [] };
  return {
    job_id: currentJobId, captions: currentCaptions, style: selectedStyle,
    accent_color: ensureNonWhiteAccent(
      $('customColorToggle')?.checked ? $('accentColor').value : (PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15'),
      '#FACC15'
    ),
    text_color: $('textColor')?.value || '#FFFFFF',
    pos_y: Number($('posY').value), alignment: selectedAlign,
    caption_scale: Number($('capScale')?.value || 100),
    letter_spacing: Number($('letterSpacing')?.value || 0),
    word_spacing: Number($('wordSpacing')?.value || 1.0),
    line_spacing: Number($('lineSpacing')?.value || 1.0),
    outline_val: Number($('outlineVal')?.value || 0.8),
    shadow_val: Number($('shadowVal')?.value || 2.0),
    anim_in: $('animInSelect')?.value || '',
    anim_out: $('animOutSelect')?.value || 'fade-out',
    anim_blend: $('blendAnimCheckbox')?.checked || false,
    anim_dur: Number($('animDur')?.value || 0.28),
    anim_intensity: Number($('animIntensity')?.value || 1.0),
    caption_bold: !!$('boldToggle')?.checked,
    highlight_fx: 'auto', gfx_cfg: readGfxConfig(),
    cine_mode: 'off', cine_intensity: 0, cine_trans_dur: 0.26,
    cine_hold_pad: 0.12, cine_scale: 100, cine_color: '#FFFFFF', cine_bold: false, cine_glow: false,
    main_font: $('fontSelect')?.value || '', small_font: $('smallFontSelect')?.value || '',
    highlight_finish: selectedFinish,
    smart_harmony: $('smartHarmonyToggle') ? !!$('smartHarmonyToggle').checked : true,
    caption_lines: selectedLines, zoom: false, studio_audio: $('studioAudioToggle').checked,
    color_grade: !!$('colorGradeToggle')?.checked,
    color_filter: selectedColorFilter || 'none',
    compositions,
    brolls,
    cards: [],
    resolution: selectedResolution,
  };
}

async function pollRenderCompletion() {
  saveSessionJob();
  let transientErrs = 0;
  while (true) {
    await new Promise((r) => setTimeout(r, 1500));
    let st;
    try {
      st = await safeJson(await fetch('/api/jobs/' + currentJobId));
      transientErrs = 0;
    } catch (netErr) {
      transientErrs += 1;
      if (transientErrs <= 8) {
        $('progressText').textContent = `Reconectando ao servidor (${transientErrs}/8)…`;
        await new Promise((r) => setTimeout(r, 2000));
        continue;
      }
      throw netErr;
    }
    if (st.error) {
      if (/job não encontrado/i.test(st.error)) throw new Error('O servidor reiniciou durante o processamento e a sessão se perdeu. Envie o vídeo novamente.');
      throw new Error(st.error);
    }
    $('progressText').textContent = st.message || 'Renderizando…'; $('progressPct').textContent = (st.progress || 0) + '%'; $('progressFill').style.width = (st.progress || 0) + '%';
    if (st.status === 'done') {
      clearMediaPreview(); lastVideoUrl = st.video_url; cachedVideoBlob = null; cachedShareFile = null;
      if ($('previewCard')) $('previewCard').hidden = false;
      setPreviewVideoSrcSafe(st.video_url, false);
      $('previewVideo').muted = false; $('previewVideo').hidden = false;
      $('emptyStage').hidden = true; $('liveOverlay').hidden = true;
      if ($('pvFullscreenBg')) { clearBackdropClasses($('pvFullscreenBg')); $('pvFullscreenBg').hidden = true; }
      if ($('pvLayersStage')) { $('pvLayersStage').replaceChildren(); $('pvLayersStage').hidden = true; }
      clearBackdropClasses($('liveOverlay'));
      clearVideoVfxClasses();
      $('downloadMp4').href = st.video_url + '?dl=1'; $('downloadMp4').download = `eu-edito-${currentJobId || 'pronto'}.mp4`;
      $('downloadSrt').href = st.srt_url; $('downloadSrt').download = `eu-edito-${currentJobId || 'pronto'}.srt`;
      if (isMobileOrStandalonePWA()) { ensureCachedVideoFile().catch(() => {}); }
      $('shareBtn').hidden = !(navigator.share || /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || ''));
      $('transcriptText').textContent = st.transcript || '';
      $('statsRow').innerHTML = `<div class="stat-pill"><strong>${st.stats.resolution}</strong><small>Qualidade</small></div><div class="stat-pill"><strong>${st.stats.duration}s</strong><small>Duração</small></div><div class="stat-pill"><strong>${st.stats.removed_seconds}s</strong><small>Cortados</small></div>`;
      if ($('expiryNote')) $('expiryNote').textContent = st.expires_at ? `⏳ Este vídeo fica disponível até às ${new Date(st.expires_at * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })} — baixe agora pra não perder.` : '';
      if (isAutoOnlyFlow) {
        const s2 = document.querySelector('.wizard-step[data-step="2"]');
        if (s2) s2.hidden = true;
      }
      $('progressBox').hidden = true; $('resultBox').hidden = false; $('resultBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
      $('generateBtn').disabled = false; setStickyVisible(false); break;
    }
    if (st.status === 'error') throw new Error(st.message || 'Erro ao renderizar.');
  }
}

async function runOneClickPipeline(chosenPreset = null) {
  if (!selectedFile) { flash('Selecione um vídeo primeiro!'); return; }
  $('errorMsg').hidden = true; $('resultBox').hidden = true; $('reviewCard').hidden = true;
  if ($('autoReviewBanner')) $('autoReviewBanner').hidden = true;
  $('progressBox').hidden = false; $('progressBox').scrollIntoView({ behavior: 'smooth', block: 'center' });
  try {
    autoPendingPreset = null;
    autoReviewPending = true;
    setAutoOnlyUi(true);
    selectedStyle = 'frosted-glass';
    selectedLines = 2;
    selectedFinish = 'glass';
    if ($('accentColor')) $('accentColor').value = '#FACC15';
    syncS3SwatchesUI('#FACC15');
    if ($('textColor')) $('textColor').value = '#FFFFFF';
    if ($('customColorToggle')) $('customColorToggle').checked = true;
    if ($('posY')) $('posY').value = String(PV.STYLE_DEFAULTS['frosted-glass']?.posY ?? 74);
    if ($('animInSelect')) $('animInSelect').value = 'kinetic-snap';
    if ($('animOutSelect')) $('animOutSelect').value = 'whip-out';
    if ($('blendAnimCheckbox')) $('blendAnimCheckbox').checked = true;
    $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
    $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.finish === selectedFinish));
    $('linesGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', Number(b.dataset.lines || 3) === selectedLines));
    syncOverlay(true);

    $('progressText').textContent = '🤖 Modo Automático: enviando vídeo…';
    $('progressPct').textContent = '5%'; $('progressFill').style.width = '5%';
    const up = await uploadWithProgress(selectedFiles.length ? selectedFiles : [selectedFile]); currentJobId = up.job_id;
    currentTakeRanges = up.take_ranges || [];
    if (up.source_url && selectedFiles.length > 1 && $('previewVideo')) {
      $('previewVideo').src = up.source_url; $('previewVideo').load();
    }
    const tr = await safeJson(await fetch('/api/transcribe', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        job_id: currentJobId,
        cuts: true,
        remove_retakes: true,
        rhythm: 'natural',
      }),
    }));
    if (tr.error) throw new Error(tr.error);
    let trNetErrs = 0;
    while (true) {
      await new Promise((r) => setTimeout(r, 1200));
      let st;
      try {
        st = await safeJson(await fetch('/api/jobs/' + currentJobId));
        trNetErrs = 0;
      } catch (netErr) {
        trNetErrs += 1;
        if (trNetErrs <= 6) {
          $('progressText').textContent = `Reconectando à transcrição (${trNetErrs}/6)…`;
          await new Promise((r) => setTimeout(r, 1800));
          continue;
        }
        throw netErr;
      }
      $('progressText').textContent = st.message || 'Analisando falas…'; $('progressPct').textContent = (st.progress || 0) + '%'; $('progressFill').style.width = (st.progress || 0) + '%';
      if (st.status === 'review') {
        const freshCaps = (st.captions || []).map((c) => ({ ...c }));
        if (Array.isArray(st.keep_ranges) && st.keep_ranges.length) currentKeepRanges = st.keep_ranges;
        lastRetakesRemoved = Number(st.retakes_removed || 0);
        saveSessionJob();
        analyzeCaptionsSmart(freshCaps, true);
        const harm = PV.pickSmartHarmonyForCaptions(freshCaps, 'frosted-glass');
        const autoAccent = ensureNonWhiteAccent(pickAutoAccentForCaptions(freshCaps), '#FACC15');
        if (harm) {
          selectedStyle = harm.style;
          selectedFinish = harm.finish || 'balanced';
          if ($('smallFontSelect')) $('smallFontSelect').value = harm.small;
          if ($('fontSelect')) $('fontSelect').value = harm.main;
          const defHarm = PV.STYLE_DEFAULTS[selectedStyle];
          if (defHarm) {
            if ($('posY')) $('posY').value = String(defHarm.posY ?? 74);
            if ($('textColor')) $('textColor').value = defHarm.textCol || '#FFFFFF';
          }
          const activePill = $('styleGrid')?.querySelector(`.style-pill[data-style="${selectedStyle}"]`);
          if (activePill?.dataset?.cat) {
            document.querySelectorAll('#catTabs .cat-tab').forEach((t) => t.classList.toggle('is-active', t.dataset.cat === activePill.dataset.cat));
            document.querySelectorAll('#styleGrid .style-pill').forEach((sp) => { sp.hidden = (sp.dataset.cat !== activePill.dataset.cat); });
          }
          $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
          $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', (b.dataset.finish || 'balanced') === selectedFinish));
        }
        if ($('customColorToggle')) $('customColorToggle').checked = true;
        if ($('accentColor')) $('accentColor').value = autoAccent;
        syncS3SwatchesUI(autoAccent);

        renderCaptionEditor(freshCaps);
        flowStage = 'render';
        videoUnlocked = true;
        $('progressBox').hidden = true;
        $('reviewCard').hidden = false;
        setAutoOnlyUi(true);
        if ($('autoReviewBanner')) $('autoReviewBanner').hidden = false;
        if ($('autoReviewPresetLabel')) {
          const parts = ['Legenda dinâmica com destaque colorido'];
          if (lastRetakesRemoved > 0) parts.push(`${lastRetakesRemoved} erro${lastRetakesRemoved > 1 ? 's' : ''} cortado${lastRetakesRemoved > 1 ? 's' : ''}`);
          $('autoReviewPresetLabel').textContent = `✨ Tudo pronto (${parts.join(' · ')}). Só confira a decupagem e palavras abaixo e clique em Gerar!`;
        }
        if ($('generateBtn')) { $('generateBtn').textContent = '🚀 Gerar Vídeo Pronto →'; $('generateBtn').disabled = false; }
        syncStep2Nav();
        syncSelectionUI();
        renderAppliedEffectsList();
        goToStep(2);
        syncOverlay(false);
        return;
      }
      if (st.status === 'error') throw new Error(st.message || 'Erro na transcrição.');
    }
  } catch (err) {
    autoReviewPending = false;
    setAutoOnlyUi(false);
    $('progressBox').hidden = true; $('errorMsg').textContent = err?.message || 'Falha no processamento.'; $('errorMsg').hidden = false;
  }
}

$('autoModeBtn')?.addEventListener('click', () => {
  if (!selectedFile) { flash('Selecione um vídeo primeiro!'); return; }
  // Modo Automático: zero escolhas — vai direto para decupagem, legenda, cor e Motion Pro automáticos!
  runOneClickPipeline(null);
});

async function runTranscribeOnly() {
  if (!selectedFile) return false;
  autoPendingPreset = null; autoReviewPending = false;
  if ($('autoReviewBanner')) $('autoReviewBanner').hidden = true;
  $('errorMsg').hidden = true; $('resultBox').hidden = true;
  if ($('transcribeBtn')) $('transcribeBtn').disabled = true;
  $('progressBox').hidden = false; $('progressBox').scrollIntoView({ behavior: 'smooth', block: 'center' });
  try {
    $('progressText').textContent = 'Enviando vídeo(s)…'; $('progressPct').textContent = '5%'; $('progressFill').style.width = '5%';
    const up = await uploadWithProgress(selectedFiles.length ? selectedFiles : [selectedFile]);
    currentJobId = up.job_id;
    currentTakeRanges = up.take_ranges || [];
    if (up.source_url && selectedFiles.length > 1 && $('previewVideo')) {
      $('previewVideo').src = up.source_url; $('previewVideo').load();
    }
    const tr = await safeJson(await fetch('/api/transcribe', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        job_id: currentJobId,
        cuts: $('cutsToggle').checked,
        remove_retakes: $('retakesToggle')?.checked ?? true,
        rhythm: selectedRhythm,
      }),
    }));
    if (tr.error) throw new Error(tr.error);
    let trNetErrs = 0;
    while (true) {
      await new Promise((r) => setTimeout(r, 1200));
      let st;
      try {
        st = await safeJson(await fetch('/api/jobs/' + currentJobId));
        trNetErrs = 0;
      } catch (netErr) {
        trNetErrs += 1;
        if (trNetErrs <= 6) {
          $('progressText').textContent = `Reconectando à transcrição (${trNetErrs}/6)…`;
          await new Promise((r) => setTimeout(r, 1800));
          continue;
        }
        throw netErr;
      }
      $('progressText').textContent = st.message || 'Transcrevendo…'; $('progressPct').textContent = (st.progress || 0) + '%'; $('progressFill').style.width = (st.progress || 0) + '%';
      if (st.status === 'review') {
        const freshCaps = (st.captions || []).map((c) => ({ ...c }));
        if (Array.isArray(st.keep_ranges) && st.keep_ranges.length) currentKeepRanges = st.keep_ranges;
        lastRetakesRemoved = Number(st.retakes_removed || 0);
        saveSessionJob();
        analyzeCaptionsSmart(freshCaps, true);
        renderCaptionEditor(freshCaps);
        $('progressBox').hidden = true;
        $('reviewCard').hidden = false;
        flowStage = 'render';
        if ($('transcribeBtn')) { $('transcribeBtn').disabled = false; $('transcribeBtn').textContent = '🔄 Reprocessar Transcrição'; }
        if ($('generateBtn')) { $('generateBtn').textContent = '🚀 Gerar Vídeo Pronto →'; $('generateBtn').disabled = false; }
        syncStep2Nav();
        syncSelectionUI();
        renderAppliedEffectsList();
        return true;
      }
      if (st.status === 'error') throw new Error(st.message || 'Erro na transcrição.');
    }
  } catch (err) {
    $('progressBox').hidden = true;
    $('errorMsg').textContent = err?.message || 'Falha na transcrição.';
    $('errorMsg').hidden = false;
    if ($('transcribeBtn')) $('transcribeBtn').disabled = false;
    return false;
  }
}

$('transcribeBtn')?.addEventListener('click', runTranscribeOnly);

function getActiveSelection() {
  if (!currentCaptions.length) return null;
  let idx = (activePreviewCaptionIdx >= 0 && activePreviewCaptionIdx < currentCaptions.length && !currentCaptions[activePreviewCaptionIdx].cut)
    ? activePreviewCaptionIdx
    : currentCaptions.findIndex((c) => !c.cut);
  if (idx < 0) idx = 0;
  const cap = currentCaptions[idx];
  const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
  const words = cap.words || [];
  const indices = (cap.main_indices && cap.main_indices.length) ? [...cap.main_indices].sort((a, b) => a - b) : [0];
  const i0 = Math.max(0, Math.min(toks.length - 1, indices[0]));
  const i1 = Math.max(i0, Math.min(toks.length - 1, indices[indices.length - 1]));
  const start = words[i0]?.s != null ? Number(words[i0].s) : Number(cap.s || 0);
  const end = words[i1]?.e != null ? Number(words[i1].e) : Number(cap.e || start + 0.5);
  const text = indices.map((i) => toks[i]).filter(Boolean).join(' ') || cap.text || '';
  return { cardIdx: idx, wordIndices: indices, start, end, text };
}

function getFxSelection() {
  if (!currentCaptions.length) return null;
  if (fxPickedTarget && currentCaptions[fxPickedTarget.cardIdx] && fxPickedTarget.wordIndices.length) {
    const cap = currentCaptions[fxPickedTarget.cardIdx];
    const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
    const words = cap.words || [];
    const idxs = [...fxPickedTarget.wordIndices].sort((a, b) => a - b);
    const i0 = Math.max(0, Math.min(toks.length - 1, idxs[0]));
    const i1 = Math.max(i0, Math.min(toks.length - 1, idxs[idxs.length - 1]));
    const start = words[i0]?.s != null ? Number(words[i0].s) : Number(cap.s || 0);
    const end = words[i1]?.e != null ? Number(words[i1].e) : Number(cap.e || start + 0.5);
    const text = idxs.map((i) => toks[i]).filter(Boolean).join(' ') || cap.text || '';
    return { cardIdx: fxPickedTarget.cardIdx, wordIndices: idxs, start, end, text };
  }
  return getActiveSelection();
}

let _fxMiniLoopTimer = null;
let _fxMiniStepCount = 0;
function stopFxMiniLoop() {
  if (_fxMiniLoopTimer) { clearInterval(_fxMiniLoopTimer); _fxMiniLoopTimer = null; }
  _fxMiniStepCount = 0;
}
function renderFxMiniPreview() {
  const mini = $('fxMiniOverlay');
  if (!mini || $('fxViewEditor')?.hidden) return;
  const fxSel = getFxSelection();
  const scopeVal = $('fxScopeSelect')?.value || 'word';
  let cap = (fxSel && currentCaptions[fxSel.cardIdx]) ? currentCaptions[fxSel.cardIdx] : null;
  let sceneStepNote = '';
  if (scopeVal === 'scene' && fxSel && currentCaptions.length) {
    const span = Math.max(2, parseInt($('fxSpanSelect')?.value || '2', 10) || 2);
    const sceneCaps = [];
    for (let k = fxSel.cardIdx; k < currentCaptions.length && sceneCaps.length < span; k++) {
      if (!currentCaptions[k].cut) sceneCaps.push(currentCaptions[k]);
    }
    if (sceneCaps.length > 1) {
      const pick = _fxMiniStepCount % sceneCaps.length;
      cap = sceneCaps[pick];
      sceneStepNote = ` · Cena ${pick + 1}/${sceneCaps.length}`;
    }
  }
  if ($('fxEditorWordBadge') && fxSel) {
    $('fxEditorWordBadge').textContent = `${fxSel.start.toFixed(1)}s – ${fxSel.end.toFixed(1)}s · Fala ${fxSel.cardIdx + 1}${sceneStepNote}`;
  }
  const upper = PV.STYLE_DEFAULTS[selectedStyle]?.upper ?? true;
  const accentCol = getModelAccentHex();
  const hasColorAcc = (accentCol || '#FFFFFF').toUpperCase() !== '#FFFFFF';
  const miniFxGap = classifyFxGapClass([draftFx]);
  const bSpec = PV.BACKDROP_FX?.[draftFx];
  const stg = mini.parentElement;

  mini.className = 'live-overlay style-' + selectedStyle + (hasColorAcc ? ' has-color-accent' : '') + ` finish-${selectedFinish}` + miniFxGap + ' fx-mini-overlay';
  clearBackdropClasses(stg);
  clearBackdropClasses(mini);
  if (stg) stg.style.background = '';

  if (bSpec) {
    const isFlipWhite = (bSpec.flipCls && (_fxMiniStepCount % 2 === 1));
    const isLight = isFlipWhite ? bSpec.flipLightBg : bSpec.lightBg;
    if (stg) stg.classList.add('is-backdrop-stage', isFlipWhite ? bSpec.flipCls : bSpec.cls);
    const effAcc = isLight ? (isFlipWhite ? bSpec.flipAcc : bSpec.acc) : accentCol;
    const showWordLine = $('gfxWordLineToggle') ? !!$('gfxWordLineToggle').checked : !!(isLight || bSpec.wordLine);
    mini.classList.add('is-backdrop-fx');
    if (isLight) mini.classList.add('is-bfx-light');
    if (showWordLine) mini.classList.add('is-bfx-wordline');
    mini.style.setProperty('--bfx-fg', isFlipWhite ? bSpec.flipFg : bSpec.fg);
    mini.style.setProperty('--bfx-acc', effAcc);
    mini.style.setProperty('--bfx-sshad', bSpec.sShad || '0 2px 8px rgba(0,0,0,0.45)');
    mini.style.setProperty('--bfx-mshad', isFlipWhite ? (bSpec.flipGlow || 'none') : bSpec.glow);
  }
  const fc = $('fontSelect')?.value || '';
  if (fc && PV.FONT_CSS_MAP[fc]) {
    const [ff, fst] = PV.FONT_CSS_MAP[fc];
    mini.classList.add('has-custom-font'); mini.style.setProperty('--main-font', ff); mini.style.setProperty('--main-style', fst);
  }
  const sfc = $('smallFontSelect')?.value || '';
  if (sfc && PV.FONT_CSS_MAP[sfc]) {
    const [sff, sfst, swt] = PV.FONT_CSS_MAP[sfc];
    mini.classList.add('has-custom-small-font'); mini.style.setProperty('--small-font', sff); mini.style.setProperty('--small-style', sfst); mini.style.setProperty('--small-weight', $('boldToggle')?.checked ? '800' : swt);
  }
  if ($('customColorToggle')?.checked) mini.style.setProperty('--accent', $('accentColor').value);
  else mini.style.removeProperty('--accent');
  mini.style.setProperty('--text-col', $('textColor')?.value || '#FFFFFF');

  const capWordsLen = (cap?.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean).length;
  const isSameCap = (cap === currentCaptions[fxSel?.cardIdx]);
  const ovrMain = (bSpec && isSameCap && scopeVal === 'word' && fxSel?.wordIndices?.length && fxSel.wordIndices.length < capWordsLen) ? fxSel.wordIndices : null;
  const isMiniHf = Boolean(bSpec?.hf && typeof PV.renderHyperFramesPreview === 'function');
  mini.classList.remove('is-hf-preview');
  if (isMiniHf) {
    PV.renderHyperFramesPreview(mini, cap, draftFx, accentCol, readGfxConfig());
  } else if (cap) {
    mini.innerHTML = PV.buildCaptionHtmlFromData(cap, selectedStyle, upper, selectedLines, null, ovrMain);
  } else {
    mini.innerHTML = PV.EXAMPLES[selectedStyle] || PV.EXAMPLES['frosted-glass'] || PV.EXAMPLES.classic;
  }
  if (bSpec && !isMiniHf && typeof PV.animateBackdropStage === 'function') {
    PV.animateBackdropStage(mini, bSpec.anim || 'elastic-pop', cap, Number($('animDur')?.value || 0.34));
  } else if (!isMiniHf) {
    const gfxCfg = readGfxConfig();
    const w0 = fxSel?.wordIndices?.[0];
    const targetNode = (w0 != null ? mini.querySelector(`[data-widx="${w0}"]`) : null) || mini.querySelector('strong') || mini.querySelector('small');
    if (targetNode && draftFx && draftFx !== 'none') {
      PV.injectGraphicEffect(targetNode, draftFx, gfxCfg, gfxCfg.color || accentCol);
    }
    mini.style.removeProperty('--mini-fit');
    if (stg && stg.clientWidth) {
      const availM = stg.clientWidth * 0.86;
      const natM = mini.scrollWidth;
      const fitM = natM > availM ? Math.max(0.55, availM / natM) : Math.min(1.16, availM / Math.max(natM, 1));
      mini.style.setProperty('--mini-fit', fitM.toFixed(3));
    }
  }
}
function startFxMiniLoop() {
  stopFxMiniLoop();
  renderFxMiniPreview();
  const durMs = Math.max(240, Math.round(Number($('gfxDur')?.value || 0.58) * 1000));
  _fxMiniLoopTimer = setInterval(() => {
    if ($('fxViewEditor')?.hidden || currentStep !== 4) { stopFxMiniLoop(); return; }
    _fxMiniStepCount += 1;
    renderFxMiniPreview();
  }, durMs + 1150);
}
function openFxWordEditor(cIdx, wIdx) {
  fxPickedTarget = { cardIdx: cIdx, wordIndices: [wIdx] };
  isDraftFxPreviewing = true;
  const existingEf = (currentCaptions[cIdx]?.effects || []).find((ef) => (ef.fx_indices || []).includes(wIdx));
  if (existingEf?.fx) {
    draftFx = existingEf.fx;
    const fxBtn = $('highlightFxGrid')?.querySelector(`.style-pill[data-fx="${draftFx}"]`);
    if (fxBtn) {
      $('highlightFxGrid').querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b === fxBtn));
      const gcat = fxBtn.dataset.gcat;
      if (gcat) {
        $('gfxCatTabs')?.querySelectorAll('.cat-tab').forEach((t) => t.classList.toggle('is-active', t.dataset.gcat === gcat));
        $('highlightFxGrid').querySelectorAll('.style-pill').forEach((p) => { p.hidden = (p.dataset.gcat !== gcat); });
      }
    }
    const col = existingEf.accent_color || existingEf.gfx_cfg?.color;
    if (col && $('gfxColor')) {
      $('gfxColor').value = col;
      $('gfxSwatches')?.querySelectorAll('.swatch-btn').forEach((s) => s.classList.toggle('is-active', s.dataset.col?.toUpperCase() === col.toUpperCase()));
    }
  }
  syncGfxWordLineField(draftFx, existingEf?.gfx_cfg?.word_line);
  if ($('fxViewTranscript')) $('fxViewTranscript').hidden = true;
  if ($('fxViewEditor')) $('fxViewEditor').hidden = false;
  focusCaptionCard(cIdx, false);
  syncSelectionUI();
  renderFxEditorWords();
  startFxMiniLoop();
  $('fxViewEditor')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}
// Word chips inside the FX editor: the user taps to choose EXACTLY which
// words of the caption receive the effect (tap again to remove; at least
// one word always stays selected).
function renderFxEditorWords() {
  const box = $('fxEditorWords');
  if (!box) return;
  box.replaceChildren();
  if (!fxPickedTarget || !currentCaptions[fxPickedTarget.cardIdx]) return;
  const cap = currentCaptions[fxPickedTarget.cardIdx];
  const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
  const picked = new Set(fxPickedTarget.wordIndices);
  toks.forEach((tok, wIdx) => {
    const btn = document.createElement('button'); btn.type = 'button';
    btn.className = 'tx-word-btn' + (picked.has(wIdx) ? ' is-picked' : '');
    btn.textContent = tok;
    btn.addEventListener('click', () => {
      const arr = [...fxPickedTarget.wordIndices];
      const k = arr.indexOf(wIdx);
      if (k >= 0) { if (arr.length > 1) arr.splice(k, 1); } else { arr.push(wIdx); }
      fxPickedTarget = { cardIdx: fxPickedTarget.cardIdx, wordIndices: arr.sort((a, b) => a - b) };
      syncSelectionUI();
      renderFxEditorWords();
      renderFxMiniPreview();
      syncOverlay(false);
    });
    box.append(btn);
  });
}
function closeFxWordEditor() {
  stopFxMiniLoop();
  isDraftFxPreviewing = false;
  if ($('fxViewEditor')) $('fxViewEditor').hidden = true;
  if ($('fxViewTranscript')) $('fxViewTranscript').hidden = false;
}
$('fxBackToTxBtn')?.addEventListener('click', () => { closeFxWordEditor(); syncOverlay(false); });

function renderTranscriptPicker(containerId, mode) {
  const box = $(containerId); if (!box) return;
  if (!currentCaptions.length) { box.hidden = true; box.replaceChildren(); return; }
  box.hidden = false;
  box.replaceChildren();
  const targetObj = fxPickedTarget;
  currentCaptions.forEach((cap, cIdx) => {
    if (cap.cut) return;
    const card = document.createElement('div');
    const isCardPicked = targetObj ? targetObj.cardIdx === cIdx : (activePreviewCaptionIdx === cIdx);
    card.className = 'script-line' + (isCardPicked ? ' is-active' : '');
    const head = document.createElement('div'); head.className = 'script-line-meta';
    head.innerHTML = `<span><b>Fala ${cIdx + 1}</b> · ${Number(cap.s || 0).toFixed(1)}s–${Number(cap.e || 0).toFixed(1)}s</span>`;
    const play = document.createElement('button'); play.type = 'button'; play.className = 'mini-pill-btn'; play.textContent = '▶ Ouvir';
    play.addEventListener('click', () => focusCaptionCard(cIdx, true));
    head.append(play);
    const wRow = document.createElement('div'); wRow.className = 'script-line-words';
    const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
    const hlSet = new Set(cap.main_indices || []);
    const hasFxSet = new Set((cap.effects || []).flatMap((ef) => ef.fx_indices || []));
    const pickedSet = new Set((targetObj && targetObj.cardIdx === cIdx) ? targetObj.wordIndices : []);
    toks.forEach((tok, wIdx) => {
      const btn = document.createElement('button'); btn.type = 'button';
      btn.className = 'tx-word-btn' + (hlSet.has(wIdx) ? ' is-hl' : '') + (hasFxSet.has(wIdx) ? ' is-has-fx' : '') + (pickedSet.has(wIdx) ? ' is-picked' : '');
      btn.textContent = tok;
      btn.addEventListener('click', () => openFxWordEditor(cIdx, wIdx));
      wRow.append(btn);
    });
    card.append(head, wRow);
    box.append(card);
  });
}

function syncSelectionUI() {
  const sel = getActiveSelection();
  const banner = $('selectionBanner'), bText = $('selectionBannerText');
  if (banner && bText) {
    if (sel) {
      banner.hidden = false;
      bText.textContent = `Bloco ${sel.cardIdx + 1} (${sel.start.toFixed(1)}s – ${sel.end.toFixed(1)}s): "${sel.text}"`;
    } else banner.hidden = true;
  }
  const fxTxt = $('fxSelectionText'), fxTm = $('fxSelectionTime');
  if (!fxTxt || !fxTm) return;
  const fxSel = getFxSelection();
  if (!fxSel) {
    fxTm.textContent = 'Sem transcrição';
    fxTxt.textContent = 'Transcreva o vídeo na Etapa 2';
    if ($('fxTranscriptList')) $('fxTranscriptList').hidden = true;
    return;
  }
  fxTm.textContent = `Toque na palavra (${currentCaptions.length} falas)`;
  if ($('fxEditorWordBadge')) $('fxEditorWordBadge').textContent = `${fxSel.start.toFixed(1)}s – ${fxSel.end.toFixed(1)}s · Fala ${fxSel.cardIdx + 1}`;
  fxTxt.textContent = `Palavra: "${fxSel.text}"`;
  const targetCap = currentCaptions[fxSel.cardIdx];
  const selWordHasFx = !!(targetCap?.effects || []).some((ef) => (ef.fx_indices || []).some((wi) => fxSel.wordIndices.includes(wi)));
  if ($('removeCardFxBtn')) $('removeCardFxBtn').disabled = !selWordHasFx;
  renderTranscriptPicker('fxTranscriptList', 'fx');
  renderFxEditorWords();
}

function renderAppliedEffectsList() {
  const list = $('appliedEffectsList'), cnt = $('appliedEffectsCount');
  if (!list) return;
  list.replaceChildren();
  const items = [];
  currentCaptions.forEach((cap, cIdx) => {
    const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
    (cap.effects || []).forEach((ef, eIdx) => {
      const expr = (ef.fx_indices || []).map((i) => toks[i]).filter(Boolean).join(' ') || cap.text;
      items.push({ kind: 'fx', cIdx, eIdx, ef, expr, s: ef.start ?? cap.s, e: ef.end ?? cap.e });
    });
    if (cap.graphic_fx && cap.graphic_fx !== 'none' && !(cap.effects || []).length) {
      const idxs = cap.fx_indices?.length ? cap.fx_indices : (cap.main_indices || [0]);
      const expr = idxs.map((i) => toks[i]).filter(Boolean).join(' ') || cap.text;
      items.push({ kind: 'legacy', cIdx, eIdx: -1, ef: { fx: cap.graphic_fx, accent_color: cap.accent_color || cap.gfx_cfg?.color || '#FACC15' }, expr, s: cap.s, e: cap.e });
    }
  });
  if (cnt) cnt.textContent = String(items.length);
  if ($('clearAllFxBtn')) $('clearAllFxBtn').hidden = (items.length === 0);
  if (!items.length) {
    const emp = document.createElement('small'); emp.className = 'broll-hint';
    emp.textContent = 'Nenhum efeito colocado ainda.';
    list.append(emp);
    return;
  }
  items.forEach((it) => {
    const row = document.createElement('div'); row.className = 'fx-list-item';
    const dot = document.createElement('span'); dot.className = 'fx-color-dot';
    dot.style.background = it.ef.accent_color || it.ef.gfx_cfg?.color || '#FACC15';
    const meta = document.createElement('div'); meta.className = 'fx-list-meta';
    const st = document.createElement('strong'); st.textContent = `${FX_LABELS[it.ef.fx] || it.ef.fx} · "${it.expr}"`;
    const scopeTxt = it.ef.scope === 'phrase' ? ' · frase toda' : (it.ef.scope === 'scene' ? ` · cena (${it.ef.span || 2} frases)` : '');
    const sm = document.createElement('small'); sm.textContent = `Fala ${it.cIdx + 1}${scopeTxt} · ${Number(it.s || 0).toFixed(1)}s–${Number(it.e || 0).toFixed(1)}s`;
    meta.append(st, sm);
    const delBtn = document.createElement('button'); delBtn.type = 'button'; delBtn.className = 'fx-del-btn'; delBtn.textContent = '🗑️ Tirar';
    delBtn.addEventListener('click', () => {
      const cap = currentCaptions[it.cIdx]; if (!cap) return;
      if (it.kind === 'legacy') { delete cap.graphic_fx; delete cap.fx_indices; }
      else if (Array.isArray(cap.effects)) cap.effects.splice(it.eIdx, 1);
      isDraftFxPreviewing = false;
      renderAppliedEffectsList(); renderCaptionEditor(currentCaptions); syncSelectionUI(); renderSyncTimeline(); syncOverlay(false); markDirtyAfterRender();
      flash('Efeito removido!');
    });
    row.append(dot, meta, delBtn);
    list.append(row);
  });
}

$('fxScopeSelect')?.addEventListener('change', () => {
  if ($('fxSpanField')) $('fxSpanField').hidden = ($('fxScopeSelect')?.value !== 'scene');
  _fxMiniStepCount = 0;
  renderFxMiniPreview();
});
$('fxSpanSelect')?.addEventListener('change', () => {
  _fxMiniStepCount = 0;
  renderFxMiniPreview();
});

$('applyCardFxBtn')?.addEventListener('click', () => {
  const sel = getFxSelection();
  if (!sel || !currentCaptions[sel.cardIdx]) { flash('Transcreva o vídeo na Etapa 2 primeiro.'); return; }
  const fx = draftFx;
  if (!fx || fx === 'none') { flash('Escolha um efeito gráfico na lista acima.'); return; }
  const cap = currentCaptions[sel.cardIdx];
  const cfg = readGfxConfig();
  // Alcance do efeito: palavra(s) / frase toda / cena (várias frases).
  const scope = $('fxScopeSelect')?.value || 'word';
  let fxIndices = [...sel.wordIndices];
  let fxEnd = sel.end;
  let span = 1;
  if (scope === 'phrase' || scope === 'scene') {
    const toks = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
    fxIndices = toks.map((_, i) => i);
    fxEnd = Number(cap.e || sel.end);
    if (scope === 'scene') {
      span = Math.max(2, parseInt($('fxSpanSelect')?.value || '2', 10) || 2);
      const lastCap = currentCaptions[Math.min(currentCaptions.length - 1, sel.cardIdx + span - 1)];
      if (lastCap) fxEnd = Number(lastCap.e || fxEnd);
    }
  }
  cap.effects = cap.effects || [];
  cap.effects.push({
    id: 'fx_' + Date.now(),
    fx,
    fx_indices: fxIndices,
    scope,
    span,
    gfx_cfg: { ...cfg },
    accent_color: cfg.color,
    start: Number(sel.start.toFixed(2)),
    end: Number(fxEnd.toFixed(2)),
  });
  closeFxWordEditor();
  renderAppliedEffectsList();
  syncSelectionUI();
  renderSyncTimeline();
  syncOverlay(false);
  markDirtyAfterRender();
  flash(`Efeito "${FX_LABELS[fx] || fx}" salvo em "${sel.text}"!`);
});

$('removeCardFxBtn')?.addEventListener('click', () => {
  const sel = getFxSelection();
  if (!sel || !currentCaptions[sel.cardIdx]) return;
  const cap = currentCaptions[sel.cardIdx];
  const selSet = new Set(sel.wordIndices);
  cap.effects = (cap.effects || []).filter((ef) => !(ef.fx_indices || []).some((wi) => selSet.has(wi)));
  closeFxWordEditor();
  renderAppliedEffectsList();
  syncSelectionUI();
  renderSyncTimeline();
  syncOverlay(false);
  markDirtyAfterRender();
  flash(`Efeito removido de "${sel.text}"!`);
});

$('clearAllFxBtn')?.addEventListener('click', () => {
  currentCaptions.forEach((c) => { delete c.effects; delete c.graphic_fx; delete c.fx_indices; });
  closeFxWordEditor();
  renderAppliedEffectsList();
  syncSelectionUI();
  renderSyncTimeline();
  syncOverlay(false);
  markDirtyAfterRender();
  flash('Todos os efeitos removidos!');
});

function updateProjectSummary() {
  const el = $('projectSummaryText'); if (!el) return;
  const fxCount = currentCaptions.reduce((acc, c) => acc + (c.effects?.length || (c.graphic_fx && c.graphic_fx !== 'none' ? 1 : 0)), 0);
  el.innerHTML = `🎬 Vídeos: <b>${selectedFiles.length || (selectedFile ? 1 : 0) || (resumedFromServer ? 1 : 0)}</b> · 📝 Blocos: <b>${currentCaptions.length || 'Auto'}</b> · ✨ Efeitos aplicados: <b>${fxCount}</b>`;
}

async function executeRenderFromCurrentState() {
  if (!selectedFile && !resumedFromServer) return;
  if ($('generateBtn')) $('generateBtn').disabled = true;
  $('errorMsg').hidden = true; $('resultBox').hidden = true;
  if (flowStage === 'transcribe') {
    const ok = await runTranscribeOnly();
    if (!ok) {
      if ($('generateBtn')) $('generateBtn').disabled = false;
      return;
    }
  }
  $('progressBox').hidden = false; $('progressBox').scrollIntoView({ behavior: 'smooth', block: 'center' });
  try {
    let ren = await safeJson(await fetch('/api/render', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildRenderPayload()),
    }));
    if (ren.error && /job não encontrado/i.test(ren.error)) {
      // O servidor perdeu o job (reiniciou/atualizou no meio do trabalho).
      if (selectedFile) {
        // Recupera sozinho: reenvia o vídeo preservando as legendas editadas.
        flash('O servidor reiniciou e perdeu a sessão — reenviando seu vídeo automaticamente, sem perder suas edições…');
        const savedCaps = currentCaptions.map((c) => ({ ...c }));
        const savedRanges = currentKeepRanges;
        const ok = await runTranscribeOnly();
        if (!ok) throw new Error('Não consegui recuperar a sessão. Envie o vídeo novamente.');
        currentCaptions = savedCaps;
        if (savedRanges && savedRanges.length) currentKeepRanges = savedRanges;
        ren = await safeJson(await fetch('/api/render', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(buildRenderPayload()),
        }));
      } else {
        clearSessionJob();
        throw new Error('Sua sessão expirou no servidor. Envie o vídeo novamente pra continuar.');
      }
    }
    if (ren.error) throw new Error(ren.error);
    await pollRenderCompletion();
  } catch (err) {
    $('progressBox').hidden = true; $('errorMsg').textContent = err?.message || 'Falha no processamento.'; $('errorMsg').hidden = false;
  } finally {
    if ($('generateBtn')) $('generateBtn').disabled = false;
  }
}

$('generateBtn').addEventListener('click', executeRenderFromCurrentState);

function isMobileOrStandalonePWA() {
  return window.matchMedia?.('(display-mode: standalone)')?.matches
    || window.navigator.standalone === true
    || /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || '');
}
function triggerSafeBlobDownload(blob, filename) {
  const bUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = bUrl;
  a.download = filename;
  a.style.display = 'none';
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { try { URL.revokeObjectURL(bUrl); a.remove(); } catch {} }, 12000);
}
async function ensureCachedVideoFile() {
  if (!cachedVideoBlob) {
    const res = await fetch(lastVideoUrl + '?dl=1');
    if (!res.ok) throw new Error('Falha ao baixar vídeo.');
    cachedVideoBlob = await res.blob();
    cachedShareFile = new File([cachedVideoBlob], `eu-edito-${currentJobId || 'pronto'}.mp4`, { type: 'video/mp4' });
  }
  return { blob: cachedVideoBlob, file: cachedShareFile };
}
function openPwaSaveModal() {
  const m = $('pwaSaveModal'), p = $('saveModalPlayer');
  if (!m) return;
  if (p && lastVideoUrl) { p.src = lastVideoUrl; }
  m.hidden = false;
}
function closePwaSaveModal() {
  const m = $('pwaSaveModal'), p = $('saveModalPlayer');
  if (p) { try { p.pause(); p.removeAttribute('src'); p.load(); } catch {} }
  if (m) m.hidden = true;
}
$('closeSaveModalBtn')?.addEventListener('click', closePwaSaveModal);
$('modalBackBtn2')?.addEventListener('click', closePwaSaveModal);
$('pwaSaveModal')?.addEventListener('click', (e) => { if (e.target === $('pwaSaveModal')) closePwaSaveModal(); });

async function handleShareOrSaveVideo() {
  if (!lastVideoUrl) return;
  const origTxt = $('downloadMp4')?.textContent;
  try {
    if ($('downloadMp4')) $('downloadMp4').textContent = '⏳ Preparando vídeo…';
    const { blob, file } = await ensureCachedVideoFile();
    if (navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file], title: 'Eu Edito' });
    } else {
      triggerSafeBlobDownload(blob, `eu-edito-${currentJobId || 'pronto'}.mp4`);
    }
  } catch (err) {
    if (err?.name !== 'AbortError') openPwaSaveModal();
  } finally {
    if ($('downloadMp4') && origTxt) $('downloadMp4').textContent = origTxt;
  }
}

$('downloadMp4')?.addEventListener('click', async (e) => {
  if (!lastVideoUrl) { e.preventDefault(); return; }
  if (isMobileOrStandalonePWA()) {
    e.preventDefault();
    // Abre modal in-app com X Voltar ANTES de acionar compartilhamento nativo, evitando tela branca presa em PWA
    openPwaSaveModal();
    await handleShareOrSaveVideo();
    return;
  }
  // Desktop: deixa o navegador iniciar o download HTTP nativo (?dl=1 com Content-Disposition: attachment) instantaneamente em 0ms!
});
$('shareBtn')?.addEventListener('click', async () => {
  openPwaSaveModal();
  await handleShareOrSaveVideo();
});
$('modalShareBtn')?.addEventListener('click', handleShareOrSaveVideo);
$('modalBlobDlBtn')?.addEventListener('click', async () => {
  if (!lastVideoUrl) return;
  try {
    const { blob } = await ensureCachedVideoFile();
    triggerSafeBlobDownload(blob, `eu-edito-${currentJobId || 'pronto'}.mp4`);
  } catch { flash('Erro ao preparar download.'); }
});
$('downloadSrt')?.addEventListener('click', async (e) => {
  const href = $('downloadSrt')?.getAttribute('href');
  if (!href || href === '#') return;
  e.preventDefault();
  try {
    const r = await fetch(href);
    const b = await r.blob();
    triggerSafeBlobDownload(b, `eu-edito-${currentJobId || 'pronto'}.srt`);
  } catch { window.open(href, '_blank', 'noopener'); }
});
function buildSocialPostCopy(rawTranscript) {
  const clean = String(rawTranscript || '').replace(/\s+/g, ' ').trim();
  if (!clean) return 'Confira esse conteúdo! Salve para não perder e compartilhe com quem precisa ver isso.\n\n#reels #conteudo #dicas #criadordeconteudo #video';
  const sentences = clean.split(/(?<=[.!?])\s+/).filter(Boolean);
  const hook = (sentences[0] || clean.slice(0, 110)).trim();
  const body = sentences.slice(1, 3).join(' ').trim();
  const normWords = clean.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9\s]/g, ' ').split(/\s+/).filter((w) => w.length >= 4 && !_STOPWORDS_PT.has(w));
  const freq = new Map();
  normWords.forEach((w) => freq.set(w, (freq.get(w) || 0) + 1));
  const topTags = [...freq.entries()].sort((a, b) => b[1] - a[1] || b[0].length - a[0].length).slice(0, 4).map(([w]) => '#' + w);
  const baseTags = ['#reels', '#dicas', '#conteudo'];
  const allTags = [...new Set([...topTags, ...baseTags])].slice(0, 5).join(' ');
  return `${hook}\n\n${body ? body + '\n\n' : ''}Salva esse vídeo pra consultar depois e comenta o que achou!\n\n${allTags}`;
}

$('copySocialPostBtn')?.addEventListener('click', async () => {
  const txt = buildSocialPostCopy($('transcriptText')?.textContent || currentCaptions.filter((c) => !c.cut).map((c) => c.text).join(' '));
  try {
    await navigator.clipboard.writeText(txt);
    flash('📋 Legenda + hashtags prontas copiadas! Só colar no Reels/TikTok.');
  } catch {
    const ta = document.createElement('textarea');
    ta.value = txt; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); flash('📋 Legenda + hashtags copiadas!'); } catch { flash('Não foi possível copiar automaticamente.'); }
    ta.remove();
  }
});

$('newVideoBtn')?.addEventListener('click', () => {
  try { clearSessionJob(); } catch {}
  try { sessionStorage.clear(); } catch {}
  currentJobId = '';
  lastVideoUrl = '';
  cachedVideoBlob = null;
  cachedShareFile = null;
  window.location.reload();
});

// ---- v36: Camera Filters, Saved Style Presets & Auto Preset Picker ----
const PRESET_STORAGE_KEY = 'eu_edito_presets_v1';

function syncVideoFilterClasses() {
  const pv = $('previewVideo');
  if (pv) {
    pv.classList.remove('cf-clean', 'cf-cinema', 'cf-warm', 'color-grade-on');
    if (selectedColorFilter && selectedColorFilter !== 'none') pv.classList.add(`cf-${selectedColorFilter}`);
    if ($('colorGradeToggle')?.checked) pv.classList.add('color-grade-on');
  }
  $('filterGrid')?.querySelectorAll('.filter-chip').forEach((b) => {
    b.classList.toggle('is-active', (b.dataset.filter || 'none') === (selectedColorFilter || 'none'));
  });
}

$('filterGrid')?.querySelectorAll('.filter-chip').forEach((btn) => {
  btn.addEventListener('click', () => {
    selectedColorFilter = btn.dataset.filter || 'none';
    syncVideoFilterClasses();
    markDirtyAfterRender();
  });
});
$('colorGradeToggle')?.addEventListener('change', syncVideoFilterClasses);

function loadSavedPresets() {
  try {
    const raw = JSON.parse(localStorage.getItem(PRESET_STORAGE_KEY) || '[]');
    return Array.isArray(raw) ? raw.filter((p) => p && typeof p.id === 'string' && typeof p.name === 'string') : [];
  } catch { return []; }
}
function savePresetsList(list) {
  try { localStorage.setItem(PRESET_STORAGE_KEY, JSON.stringify(list)); } catch {}
}

function collectCurrentPreset(name) {
  return {
    id: 'p_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6),
    name: String(name || '').trim().slice(0, 32),
    style: selectedStyle,
    finish: selectedFinish,
    lines: selectedLines,
    align: selectedAlign,
    custom_color: !!$('customColorToggle')?.checked,
    accent_color: $('accentColor')?.value || '#FACC15',
    text_color: $('textColor')?.value || '#FFFFFF',
    font: $('fontSelect')?.value || '',
    small_font: $('smallFontSelect')?.value || '',
    pos_y: Number($('posY')?.value || 74),
    cap_scale: Number($('capScale')?.value || 100),
    bold: !!$('boldToggle')?.checked,
    smart_harmony: $('smartHarmonyToggle') ? !!$('smartHarmonyToggle').checked : true,
    studio_audio: !!$('studioAudioToggle')?.checked,
    anim_in: $('animInSelect')?.value || '',
    anim_out: $('animOutSelect')?.value || 'fade-out',
    anim_blend: $('blendAnimCheckbox')?.checked || false,
    anim_dur: Number($('animDur')?.value || 0.34),
    anim_intensity: Number($('animIntensity')?.value || 1.0),
    line_spacing: Number($('lineSpacing')?.value || 1.0),
    word_spacing: Number($('wordSpacing')?.value || 1.0),
    letter_spacing: Number($('letterSpacing')?.value || 0),
    outline_val: Number($('outlineVal')?.value || 0.8),
    shadow_val: Number($('shadowVal')?.value || 2.0),
    color_filter: selectedColorFilter || 'none',
    color_grade: !!$('colorGradeToggle')?.checked,
    resolution: selectedResolution || '1080p',
  };
}

function applyPresetObj(p) {
  if (!p) return;
  activePresetId = p.id || '';
  selectedStyle = normStyleId(p.style || 'frosted-glass');
  selectedFinish = p.finish || 'balanced';
  selectedLines = Number(p.lines || 2);
  selectedAlign = p.align || 'center';
  selectedColorFilter = p.color_filter || 'none';
  if ($('customColorToggle')) $('customColorToggle').checked = !!p.custom_color;
  if ($('accentColor')) {
    const safePresetAcc = ensureNonWhiteAccent(p.accent_color || PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15', '#FACC15');
    $('accentColor').value = safePresetAcc;
    $('accentColor').disabled = !$('customColorToggle')?.checked;
  }
  if ($('textColor') && p.text_color) $('textColor').value = p.text_color;
  if ($('fontSelect')) $('fontSelect').value = p.font || '';
  if ($('smallFontSelect')) $('smallFontSelect').value = p.small_font || '';
  if ($('posY') && p.pos_y != null) $('posY').value = String(p.pos_y);
  if ($('capScale') && p.cap_scale != null) $('capScale').value = String(p.cap_scale);
  if ($('boldToggle') && p.bold != null) $('boldToggle').checked = !!p.bold;
  if ($('smartHarmonyToggle') && p.smart_harmony != null) $('smartHarmonyToggle').checked = !!p.smart_harmony;
  if ($('studioAudioToggle') && p.studio_audio != null) $('studioAudioToggle').checked = !!p.studio_audio;
  if ($('animInSelect')) $('animInSelect').value = p.anim_in || '';
  if ($('animOutSelect')) $('animOutSelect').value = p.anim_out || 'fade-out';
  if ($('blendAnimCheckbox')) $('blendAnimCheckbox').checked = !!p.anim_blend;
  if ($('animDur') && p.anim_dur != null) $('animDur').value = String(p.anim_dur);
  if ($('animIntensity') && p.anim_intensity != null) $('animIntensity').value = String(p.anim_intensity);
  if ($('lineSpacing') && p.line_spacing != null) $('lineSpacing').value = String(p.line_spacing);
  if ($('wordSpacing') && p.word_spacing != null) $('wordSpacing').value = String(p.word_spacing);
  if ($('letterSpacing') && p.letter_spacing != null) $('letterSpacing').value = String(p.letter_spacing);
  if ($('outlineVal') && p.outline_val != null) $('outlineVal').value = String(p.outline_val);
  if ($('shadowVal') && p.shadow_val != null) $('shadowVal').value = String(p.shadow_val);
  if ($('colorGradeToggle')) $('colorGradeToggle').checked = !!p.color_grade;
  if (p.resolution) setResolutionChoice(p.resolution);
  $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
  $('linesGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', Number(b.dataset.lines || 3) === selectedLines));
  $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', (b.dataset.finish || 'balanced') === selectedFinish));
  $('alignGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', (b.dataset.align || 'center') === selectedAlign));
  const activeStyleBtn = document.querySelector(`#styleGrid .style-pill[data-style="${selectedStyle}"]`);
  const targetCat = activeStyleBtn?.dataset?.cat;
  if (targetCat) {
    document.querySelectorAll('#catTabs .cat-tab').forEach((t) => t.classList.toggle('is-active', t.dataset.cat === targetCat));
    document.querySelectorAll('#styleGrid .style-pill').forEach((sp) => { sp.hidden = (sp.dataset.cat !== targetCat); });
  }
  syncVideoFilterClasses();
  syncOverlay(true);
  renderPresetsUI();
  markDirtyAfterRender();
}

function renderPresetsUI() {
  const wrap = $('presetsList');
  if (!wrap) return;
  const list = loadSavedPresets();
  wrap.replaceChildren();
  if (!list.length) {
    const empty = document.createElement('span');
    empty.className = 'preset-empty';
    empty.textContent = 'Nenhum estilo salvo ainda. Monte abaixo e salve em 1 toque!';
    wrap.appendChild(empty);
    return;
  }
  list.forEach((p) => {
    const chip = document.createElement('div');
    chip.className = 'preset-chip-wrap' + (activePresetId === p.id ? ' is-active' : '');
    const appBtn = document.createElement('button');
    appBtn.type = 'button';
    appBtn.className = 'preset-apply-btn';
    appBtn.textContent = '⭐ ' + p.name;
    appBtn.addEventListener('click', () => {
      applyPresetObj(p);
      flash(`Estilo "${p.name}" aplicado!`);
    });
    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'preset-del-btn';
    delBtn.title = 'Excluir estilo';
    delBtn.textContent = '✕';
    delBtn.addEventListener('click', () => {
      const next = loadSavedPresets().filter((x) => x.id !== p.id);
      if (activePresetId === p.id) activePresetId = '';
      savePresetsList(next);
      renderPresetsUI();
      flash(`Estilo "${p.name}" removido.`);
    });
    chip.append(appBtn, delBtn);
    wrap.appendChild(chip);
  });
}

function togglePresetSaveForm(show) {
  if ($('presetSaveForm')) $('presetSaveForm').hidden = !show;
  if ($('openPresetSaveBtn')) $('openPresetSaveBtn').hidden = !!show;
  if (show && $('presetNameInput')) {
    $('presetNameInput').focus();
  }
}

function handleSavePresetClick() {
  const inp = $('presetNameInput');
  const existing = loadSavedPresets();
  const rawName = (inp?.value || '').trim();
  const finalName = rawName || `Meu Estilo ${existing.length + 1}`;
  const preset = collectCurrentPreset(finalName);
  const next = [preset, ...existing].slice(0, 15);
  activePresetId = preset.id;
  savePresetsList(next);
  if (inp) inp.value = '';
  togglePresetSaveForm(false);
  renderPresetsUI();
  flash(`Estilo "${finalName}" salvo!`);
}

$('openPresetSaveBtn')?.addEventListener('click', () => togglePresetSaveForm(true));
$('cancelPresetSaveBtn')?.addEventListener('click', () => {
  if ($('presetNameInput')) $('presetNameInput').value = '';
  togglePresetSaveForm(false);
});
$('savePresetBtn')?.addEventListener('click', handleSavePresetClick);
$('presetNameInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); handleSavePresetClick(); } });

function openAutoPresetModal(presets) {
  const m = $('autoPresetModal'), listEl = $('autoPresetList');
  if (!m || !listEl) return;
  listEl.replaceChildren();
  (presets || []).forEach((p) => {
    const opt = document.createElement('button');
    opt.type = 'button';
    opt.className = 'auto-preset-option';
    const title = document.createElement('strong');
    title.textContent = '⭐ ' + p.name;
    const sub = document.createElement('small');
    const filterName = p.color_filter && p.color_filter !== 'none' ? ` · filtro ${p.color_filter}` : '';
    sub.textContent = `Modelo: ${p.style} · ${p.lines || 2} linhas · ${p.resolution || '1080p'}${filterName}`;
    opt.append(title, sub);
    opt.addEventListener('click', () => {
      closeAutoPresetModal();
      runOneClickPipeline(p);
    });
    listEl.appendChild(opt);
  });
  m.hidden = false;
}
function closeAutoPresetModal() { if ($('autoPresetModal')) $('autoPresetModal').hidden = true; }
$('closeAutoPresetModalBtn')?.addEventListener('click', closeAutoPresetModal);
$('autoPresetModal')?.addEventListener('click', (e) => { if (e.target === $('autoPresetModal')) closeAutoPresetModal(); });
$('autoUseDefaultBtn')?.addEventListener('click', () => { closeAutoPresetModal(); runOneClickPipeline(null); });

$('autoConfirmRenderBtn')?.addEventListener('click', async () => {
  if (autoPendingPreset) applyPresetObj(autoPendingPreset);
  if ($('autoReviewBanner')) $('autoReviewBanner').hidden = true;
  autoReviewPending = false;
  await executeRenderFromCurrentState();
});
$('cancelAutoReviewBtn')?.addEventListener('click', () => {
  if ($('autoReviewBanner')) $('autoReviewBanner').hidden = true;
  autoReviewPending = false;
  autoPendingPreset = null;
  goToStep(3);
});

let _contrastDemoTimer = null;
const _BFX_ALL_CLASSES = [
  'is-backdrop-fx', 'is-backdrop-stage', 'is-bfx-light', 'is-bfx-wordline', 'is-bfx-video', 'is-contrast-black', 'is-contrast-white',
  'is-bfx-blur-focus', 'is-bfx-spotlight-dim', 'is-bfx-duotone-noir', 'is-bfx-freeze-zoom', 'is-bfx-glitch-shift', 'is-bfx-flash-impact',
  'is-bfx-contrast-black', 'is-bfx-contrast-white', 'is-bfx-obsidian-gold', 'is-bfx-crimson-alert', 'is-bfx-emerald-win',
  'is-bfx-sapphire-tech', 'is-bfx-violet-dream', 'is-bfx-editorial-paper',
];
const _VFX_VIDEO_CLASSES = ['vfx-noir', 'vfx-zoom', 'vfx-glitch', 'vfx-flash'];

function clearVideoVfxClasses() {
  const vid = $('previewVideo');
  if (vid) vid.classList.remove(..._VFX_VIDEO_CLASSES);
}

function clearBackdropClasses(el) {
  if (!el) return;
  el.classList.remove(..._BFX_ALL_CLASSES);
  ['--bfx-fg', '--bfx-acc', '--bfx-sfont', '--bfx-mfont', '--bfx-mstyle', '--bfx-sshad', '--bfx-mshad'].forEach((p) => {
    el.style.removeProperty(p);
  });
}

function getCapBackdropFx(cap) {
  const bMap = PV.BACKDROP_FX || {};
  if (currentStep === 4 && isDraftFxPreviewing && bMap[draftFx]) {
    const fxSel = typeof getFxSelection === 'function' ? getFxSelection() : null;
    return {
      fx: draftFx,
      fxIndices: fxSel?.wordIndices || [],
      wordLine: $('gfxWordLineToggle') ? !!$('gfxWordLineToggle').checked : undefined,
    };
  }
  if (!cap) return null;
  const saved = (cap.effects || []).find((ef) => bMap[ef.fx]);
  if (saved) {
    return {
      fx: saved.fx,
      fxIndices: saved.fx_indices || [],
      wordLine: (typeof saved.gfx_cfg?.word_line === 'boolean') ? saved.gfx_cfg.word_line : undefined,
      gfxCfg: saved.gfx_cfg || null,
      accentColor: saved.accent_color || '',
    };
  }
  const curIdx = currentCaptions.indexOf(cap);
  if (curIdx > 0) {
    for (let k = Math.max(0, curIdx - 6); k < curIdx; k++) {
      const prev = currentCaptions[k];
      if (!prev || prev.cut) continue;
      const scEf = (prev.effects || []).find((ef) => bMap[ef.fx] && ef.scope === 'scene' && Number(ef.span || 1) > (curIdx - k));
      if (scEf) {
        return {
          fx: scEf.fx,
          fxIndices: [],
          wordLine: (typeof scEf.gfx_cfg?.word_line === 'boolean') ? scEf.gfx_cfg.word_line : undefined,
        };
      }
    }
  }
  if (cap.graphic_fx && bMap[cap.graphic_fx]) {
    return { fx: cap.graphic_fx, fxIndices: cap.fx_indices || [], wordLine: (typeof cap.gfx_cfg?.word_line === 'boolean') ? cap.gfx_cfg.word_line : undefined };
  }
  if (selectedStyle === 'editorial-motion' || cap.style_id === 'editorial-motion') {
    if (cap.auto_contrast_cut) return { fx: 'contrast-flash', fxIndices: [] };
    if (cap.auto_blur_focus) {
      return null;
    }
  }
  // Auto-Backdrop Rule: whenever 3 or more words are highlighted together, automatically use an editorial backdrop stage
  const mIdxs = Array.isArray(cap.main_indices) ? [...new Set(cap.main_indices)] : [];
  if (mIdxs.length >= 3) {
    const autoPool = ['contrast-flash', 'blur-focus', 'contrast-white'];
    const autoFx = autoPool[Math.max(0, curIdx) % autoPool.length];
    return {
      fx: autoFx,
      fxIndices: mIdxs,
      wordLine: true,
      _auto3hl: true,
    };
  }
  return null;
}

function getContrastSplitTime(cap) {
  if (!cap) return 999999;
  const words = Array.isArray(cap.words) ? cap.words : [];
  if (words.length >= 2) {
    const midIdx = Math.max(1, Math.floor(words.length / 2));
    return Number(words[midIdx]?.orig_s ?? words[midIdx]?.s ?? 0);
  }
  const s = Number(cap.orig_s ?? cap.s ?? 0);
  const e = Number(cap.orig_e ?? cap.e ?? s + 1.0);
  return s + (e - s) * 0.5;
}

function _applyBackdropDom(bg, ov, bSpec, useWhitePhase, wordLineOvr) {
  clearBackdropClasses(bg);
  clearBackdropClasses(ov);
  clearVideoVfxClasses();
  const phaseCls = (useWhitePhase && bSpec.flipCls) ? bSpec.flipCls : bSpec.cls;
  const isLight = useWhitePhase ? bSpec.flipLightBg : bSpec.lightBg;
  bg.hidden = false;
  bg.classList.add('is-backdrop-fx', phaseCls);
  if (bSpec.vidCls && $('previewVideo')) $('previewVideo').classList.add(bSpec.vidCls);
  ov.classList.add('is-backdrop-fx');
  if (bSpec.vidOverlay) ov.classList.add('is-bfx-video');
  if (isLight) ov.classList.add('is-bfx-light');
  const showWordLine = (typeof wordLineOvr === 'boolean') ? wordLineOvr : !!(isLight || bSpec.wordLine);
  if (showWordLine) ov.classList.add('is-bfx-wordline');
  if (!bSpec.vidOverlay) ov.style.right = 'auto';
  ov.style.transformOrigin = 'center center';
  const accVal = isLight ? (useWhitePhase ? bSpec.flipAcc : bSpec.acc) : getModelAccentHex();
  ov.style.setProperty('--bfx-fg', useWhitePhase ? bSpec.flipFg : bSpec.fg);
  ov.style.setProperty('--bfx-acc', accVal);
  ov.style.setProperty('--bfx-sshad', bSpec.sShad || '0 2px 8px rgba(0,0,0,0.45)');
  ov.style.setProperty('--bfx-mshad', useWhitePhase ? (bSpec.flipGlow || 'none') : bSpec.glow);
}

function syncBackdropOverlayPhase(cap, curTimeSec = null, triggerPausedFlip = false) {
  if (_contrastDemoTimer) { clearTimeout(_contrastDemoTimer); _contrastDemoTimer = null; }
  const ov = $('liveOverlay');
  const bg = $('pvFullscreenBg');
  const isResVisible = $('resultBox') && !$('resultBox').hidden;
  const info = getCapBackdropFx(cap);
  const bSpec = info ? PV.BACKDROP_FX?.[info.fx] : null;
  if (!ov || !bg || ov.hidden || isResVisible || !bSpec) {
    if (bg) { clearBackdropClasses(bg); bg.hidden = true; }
    clearBackdropClasses(ov);
    clearVideoVfxClasses();
    return;
  }
  const vid = $('previewVideo');
  const t = (curTimeSec != null && Number.isFinite(Number(curTimeSec)))
    ? Number(curTimeSec)
    : ((vid && !vid.paused) ? Number(vid.currentTime || 0) : null);
  // Tight exit right after last spoken word so preview backdrop never lingers over the speaker's face!
  if (t != null && cap && Array.isArray(cap.words) && cap.words.length) {
    const lastW = cap.words[cap.words.length - 1];
    const lastWe = Number(lastW.orig_e ?? lastW.e ?? cap.orig_e ?? cap.e ?? 999);
    if (t > lastWe + 0.06) {
      if (bg) { clearBackdropClasses(bg); bg.hidden = true; }
      clearBackdropClasses(ov);
      clearVideoVfxClasses();
      return;
    }
  }
  const useWhite = Boolean(bSpec.flipCls && t != null && cap && t >= getContrastSplitTime(cap));
  _applyBackdropDom(bg, ov, bSpec, useWhite, info.wordLine);

  if (triggerPausedFlip && bSpec.flipCls && cap && (!vid || vid.paused)) {
    _contrastDemoTimer = setTimeout(() => {
      if ($('previewVideo')?.paused === false || !getCapBackdropFx(cap) || ov.hidden) return;
      _applyBackdropDom(bg, ov, bSpec, true, info.wordLine);
    }, 420);
  }
}
const syncContrastOverlayPhase = syncBackdropOverlayPhase;

/* ---------- Camadas & B-roll Manuais (6 Modelos Profissionais com Transição Suave) ---------- */
let aiCoverIdeasMap = {};
let currentLayers = [];
let draftLayerMedia = [];
let selectedLayerModel = 'floating-media';

const LAYER_MODEL_META = {
  'floating-media': { label: 'B-roll Flutuante', needsPos: true, needsSplit: false, needsText: false, maxMedia: 1 },
  'split-composition': { label: 'Tela Dividida', needsPos: false, needsSplit: true, needsText: false, maxMedia: 1 },
  'editorial-card': { label: 'Card Editorial', needsPos: true, needsSplit: false, needsText: true, maxMedia: 1 },
  'stacked-cards': { label: 'Cards Empilhados', needsPos: true, needsSplit: false, needsText: false, maxMedia: 4 },
  'visual-storytelling': { label: 'Storytelling Visual', needsPos: true, needsSplit: false, needsText: true, maxMedia: 2 },
  'broll-full': { label: 'B-roll Tela Cheia', needsPos: false, needsSplit: false, needsText: false, maxMedia: 1 },
};

const LAYER_POS_MAP = {
  'top-center': { x: 50, y: 18 },
  'top-right': { x: 74, y: 18 },
  'top-left': { x: 26, y: 18 },
  'center': { x: 50, y: 42 },
};

$('s4MainModeTabs')?.querySelectorAll('.substep-tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    const mode = tab.dataset.s4mode || 'fx';
    $('s4MainModeTabs').querySelectorAll('.substep-tab').forEach((t) => t.classList.toggle('is-active', t === tab));
    if ($('s4FxPane')) $('s4FxPane').hidden = (mode !== 'fx');
    if ($('s4LayersPane')) $('s4LayersPane').hidden = (mode !== 'layers');
    if (mode === 'layers') {
      populateLayerCapSelect();
      renderAppliedLayersList();
    }
  });
});

function syncLayerFormByModel() {
  const meta = LAYER_MODEL_META[selectedLayerModel] || LAYER_MODEL_META['floating-media'];
  if ($('layerPosRow')) $('layerPosRow').hidden = !meta.needsPos;
  if ($('layerSplitRow')) $('layerSplitRow').hidden = !meta.needsSplit;
  if ($('layerTextFields')) $('layerTextFields').hidden = !meta.needsText;
}

$('layerModelGrid')?.querySelectorAll('.style-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('layerModelGrid').querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b === btn));
    selectedLayerModel = btn.dataset.lmodel || 'floating-media';
    syncLayerFormByModel();
  });
});
syncLayerFormByModel();

$('layerScaleRange')?.addEventListener('input', () => {
  if ($('layerScaleVal')) $('layerScaleVal').textContent = ($('layerScaleRange').value || '54') + '%';
});
$('layerSplitRatio')?.addEventListener('input', () => {
  if ($('layerSplitRatioVal')) $('layerSplitRatioVal').textContent = ($('layerSplitRatio').value || '50') + '%';
});

function renderDraftLayerMediaChips() {
  const box = $('layerUploadedChips');
  if (!box) return;
  box.replaceChildren();
  if (!draftLayerMedia.length) { box.hidden = true; return; }
  box.hidden = false;
  draftLayerMedia.forEach((m, i) => {
    const chip = document.createElement('span');
    chip.className = 'layer-media-chip';
    const icon = m.kind === 'video' ? '🎬' : '🖼️';
    chip.innerHTML = `<span>${icon} ${(m.name || 'Mídia').slice(0, 22)}</span>`;
    const del = document.createElement('button');
    del.type = 'button'; del.textContent = '✕';
    del.addEventListener('click', () => { draftLayerMedia.splice(i, 1); renderDraftLayerMediaChips(); });
    chip.append(del);
    box.append(chip);
  });
}

$('layerUploadBtn')?.addEventListener('click', () => $('layerMediaInput')?.click());
$('layerMediaInput')?.addEventListener('change', async (e) => {
  const files = [...(e.target.files || [])].slice(0, 4);
  if (!files.length) return;
  const btn = $('layerUploadBtn');
  const orig = btn.textContent;
  btn.disabled = true;
  try {
    for (let i = 0; i < files.length; i++) {
      btn.textContent = `⏳ Enviando mídia (${i + 1}/${files.length})…`;
      const fd = new FormData();
      fd.append('file', files[i]);
      const res = await safeJson(await fetch('/api/upload_layer', { method: 'POST', body: fd }));
      if (!res.ok) throw new Error(res.error || 'Falha ao enviar mídia.');
      draftLayerMedia.push({
        id: res.id,
        name: res.name || files[i].name,
        kind: res.kind || 'image',
        url: res.url,
        localUrl: URL.createObjectURL(files[i]),
      });
      if (draftLayerMedia.length >= 4) break;
    }
    renderDraftLayerMediaChips();
    flash(`✓ ${files.length} mídia(s) pronta(s) para a camada!`);
  } catch (err) {
    flash(err.message || 'Erro ao enviar mídia da camada.');
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
    e.target.value = '';
  }
});

function populateLayerCapSelect() {
  const sel = $('layerStartCapSelect');
  if (!sel) return;
  const prev = sel.value;
  sel.replaceChildren();
  const activePairs = currentCaptions.map((c, idx) => ({ c, idx })).filter(({ c }) => !c.cut);
  if (!activePairs.length) {
    const opt = document.createElement('option');
    opt.value = '0'; opt.textContent = 'Transcreva o vídeo na Etapa 2 primeiro';
    sel.append(opt);
    return;
  }
  activePairs.forEach(({ c, idx }, ord) => {
    const opt = document.createElement('option');
    opt.value = String(idx);
    const tLabel = fmtMMSS(Number(c.orig_s ?? c.s ?? 0));
    opt.textContent = `Fala ${ord + 1} (${tLabel}) — ${(c.text || '').slice(0, 34)}`;
    sel.append(opt);
  });
  if (prev && [...sel.options].some((o) => o.value === prev)) sel.value = prev;
  else if (activePreviewCaptionIdx >= 0 && [...sel.options].some((o) => o.value === String(activePreviewCaptionIdx))) sel.value = String(activePreviewCaptionIdx);
}

function renderAppliedLayersList() {
  const list = $('appliedLayersList');
  const cntEl = $('appliedLayersCount');
  const tabCnt = $('layersTabCount');
  const clrBtn = $('clearAllLayersBtn');
  if (cntEl) cntEl.textContent = String(currentLayers.length);
  if (tabCnt) tabCnt.textContent = String(currentLayers.length);
  if (clrBtn) clrBtn.hidden = currentLayers.length === 0;
  if (!list) return;
  list.replaceChildren();
  if (!currentLayers.length) {
    const empty = document.createElement('small');
    empty.style.cssText = 'color:var(--muted);font-size:12px;display:block;padding:6px 2px';
    empty.textContent = 'Nenhuma camada ou B-roll adicionado ainda. Envie uma foto/vídeo acima e toque em Adicionar.';
    list.append(empty);
    return;
  }
  currentLayers.forEach((ly, idx) => {
    const row = document.createElement('div');
    row.className = 'applied-fx-row';
    const info = document.createElement('div');
    info.className = 'applied-fx-info';
    const title = document.createElement('strong');
    title.textContent = `🖼️ ${ly.label} (${ly.media.length} mídia${ly.media.length > 1 ? 's' : ''})`;
    const sub = document.createElement('small');
    sub.textContent = `${fmtMMSS(ly.orig_start ?? ly.start)}–${fmtMMSS(ly.orig_end ?? ly.end)} · ${ly.title || (ly.media[0]?.name || '')}`;
    info.append(title, sub);
    const acts = document.createElement('div');
    acts.style.cssText = 'display:flex;gap:6px;align-items:center';
    const pvBtn = document.createElement('button');
    pvBtn.type = 'button'; pvBtn.className = 'mini-pill-btn'; pvBtn.textContent = '👁️ Ver';
    pvBtn.addEventListener('click', () => {
      if (ly.startCapIdx != null && currentCaptions[ly.startCapIdx]) focusCaptionCard(ly.startCapIdx, false);
      syncLayersPreview(Number(ly.orig_start ?? ly.start), currentCaptions[ly.startCapIdx] || null, ly);
    });
    const delBtn = document.createElement('button');
    delBtn.type = 'button'; delBtn.className = 'fx-del-btn'; delBtn.textContent = '✕';
    delBtn.addEventListener('click', () => {
      currentLayers.splice(idx, 1);
      renderAppliedLayersList();
      renderSyncTimeline();
      syncLayersPreview();
      updateProjectSummary();
      markDirtyAfterRender();
    });
    acts.append(pvBtn, delBtn);
    row.append(info, acts);
    list.append(row);
  });
}

$('clearAllLayersBtn')?.addEventListener('click', () => {
  currentLayers = [];
  renderAppliedLayersList();
  renderSyncTimeline();
  syncLayersPreview();
  updateProjectSummary();
  markDirtyAfterRender();
  flash('Todas as camadas foram removidas.');
});

$('addLayerBtn')?.addEventListener('click', () => {
  if (!currentCaptions.length) { flash('Transcreva o vídeo na Etapa 2 primeiro.'); return; }
  if (!draftLayerMedia.length) { flash('Envie pelo menos 1 foto ou vídeo B-roll primeiro!'); return; }
  const meta = LAYER_MODEL_META[selectedLayerModel] || LAYER_MODEL_META['floating-media'];
  const startCapIdx = Math.max(0, parseInt($('layerStartCapSelect')?.value || '0', 10) || 0);
  const span = Math.max(1, parseInt($('layerSpanSelect')?.value || '2', 10) || 2);
  const activeIndices = currentCaptions.map((c, i) => (!c.cut ? i : -1)).filter((i) => i >= 0);
  const posInActive = Math.max(0, activeIndices.indexOf(startCapIdx));
  const endCapIdx = activeIndices[Math.min(activeIndices.length - 1, posInActive + span - 1)] ?? startCapIdx;
  const startCap = currentCaptions[startCapIdx] || currentCaptions[0];
  const endCap = currentCaptions[endCapIdx] || startCap;

  const sEd = Number(startCap?.s ?? 0);
  const eEd = Math.max(sEd + 1.8, Number(endCap?.e ?? (sEd + 3.2)));
  const sOrig = Number(startCap?.orig_s ?? sEd);
  const eOrig = Math.max(sOrig + 1.8, Number(endCap?.orig_e ?? eEd));
  const posCfg = LAYER_POS_MAP[$('layerPosSelect')?.value || 'top-center'] || LAYER_POS_MAP['top-center'];

  const layerObj = {
    id: 'ly_' + Date.now(),
    model: selectedLayerModel,
    label: meta.label,
    media: draftLayerMedia.slice(0, meta.maxMedia).map((m) => ({ ...m })),
    startCapIdx,
    span,
    start: Number(sEd.toFixed(2)),
    end: Number(eEd.toFixed(2)),
    orig_start: Number(sOrig.toFixed(2)),
    orig_end: Number(eOrig.toFixed(2)),
    anim_in: $('layerAnimInSelect')?.value || 'slide-up',
    anim_out: $('layerAnimOutSelect')?.value || 'fade-out',
    x: posCfg.x,
    y: posCfg.y,
    scale: Number($('layerScaleRange')?.value || 54),
    orient: $('layerSplitOrient')?.value || 'vertical',
    ratio: Number($('layerSplitRatio')?.value || 50),
    tag: ($('layerTagInput')?.value || '').trim(),
    title: ($('layerTitleInput')?.value || '').trim(),
    subtitle: ($('layerSubInput')?.value || '').trim(),
    accent_color: getModelAccentHex(),
  };
  currentLayers.push(layerObj);
  draftLayerMedia = [];
  renderDraftLayerMediaChips();
  renderAppliedLayersList();
  renderSyncTimeline();
  focusCaptionCard(startCapIdx, false);
  syncLayersPreview(sOrig, startCap, layerObj);
  updateProjectSummary();
  markDirtyAfterRender();
  flash(`✓ ${meta.label} adicionado na linha do tempo!`);
});

function syncLayersPreview(curTimeSec = null, activeCap = null, forcedLayer = null) {
  const stage = $('pvLayersStage');
  if (!stage) return;
  const isResVisible = $('resultBox') && !$('resultBox').hidden;
  if (isResVisible || !currentLayers.length) {
    stage.replaceChildren();
    stage.hidden = true;
    return;
  }
  const vid = $('previewVideo');
  const t = (curTimeSec != null && Number.isFinite(Number(curTimeSec)))
    ? Number(curTimeSec)
    : Number(vid?.currentTime ?? activeCap?.orig_s ?? activeCap?.s ?? 0);
  const ly = forcedLayer || currentLayers.find((item) => {
    const ls = Number(item.orig_start ?? item.start ?? 0);
    const le = Number(item.orig_end ?? item.end ?? (ls + 3));
    return t >= ls - 0.08 && t <= le + 0.08;
  });
  if (!ly || !ly.media?.length) {
    stage.replaceChildren();
    stage.hidden = true;
    return;
  }
  stage.hidden = false;
  stage.replaceChildren();
  const m0 = ly.media[0];
  const srcUrl = m0.localUrl || m0.url;
  const makeMediaEl = (m) => {
    if (m.kind === 'video') {
      const v = document.createElement('video');
      v.src = m.localUrl || m.url; v.muted = true; v.autoplay = true; v.loop = true; v.playsInline = true;
      return v;
    }
    const img = document.createElement('img');
    img.src = m.localUrl || m.url; img.alt = ly.label;
    return img;
  };
  if (ly.model === 'broll-full') {
    const wrap = document.createElement('div');
    wrap.className = 'pvl-full';
    wrap.append(makeMediaEl(m0));
    stage.append(wrap);
  } else if (ly.model === 'split-composition') {
    const wrap = document.createElement('div');
    wrap.className = 'pvl-split ' + (ly.orient === 'horizontal' ? 'is-horiz' : 'is-vert');
    wrap.style.setProperty('--pvl-ratio', (ly.ratio || 50) + '%');
    const pane = document.createElement('div');
    pane.className = 'pvl-split-media';
    pane.append(makeMediaEl(m0));
    wrap.append(pane);
    stage.append(wrap);
  } else if (ly.model === 'editorial-card' || ly.model === 'visual-storytelling') {
    const card = document.createElement('div');
    card.className = 'pvl-card';
    card.style.left = (ly.x || 50) + '%';
    card.style.top = (ly.y || 18) + '%';
    card.style.width = Math.min(82, Math.max(42, ly.scale || 56)) + '%';
    if (ly.tag) {
      const tg = document.createElement('span');
      tg.className = 'pvl-card-tag';
      tg.style.background = ly.accent_color || '#FACC15';
      tg.textContent = ly.tag;
      card.append(tg);
    }
    const mediaBox = document.createElement('div');
    mediaBox.className = 'pvl-card-media';
    mediaBox.append(makeMediaEl(m0));
    card.append(mediaBox);
    if (ly.title) {
      const tt = document.createElement('strong');
      tt.textContent = ly.title;
      card.append(tt);
    }
    if (ly.subtitle) {
      const sb = document.createElement('small');
      sb.textContent = ly.subtitle;
      card.append(sb);
    }
    stage.append(card);
  } else {
    const box = document.createElement('div');
    box.className = 'pvl-float' + (ly.model === 'stacked-cards' ? ' is-stacked' : '');
    box.style.left = (ly.x || 50) + '%';
    box.style.top = (ly.y || 18) + '%';
    box.style.width = Math.min(84, Math.max(34, ly.scale || 54)) + '%';
    box.append(makeMediaEl(m0));
    if (ly.model === 'stacked-cards' && ly.media.length > 1) {
      const badge = document.createElement('span');
      badge.className = 'pvl-stack-count';
      badge.textContent = `❐ ${ly.media.length} fotos`;
      box.append(badge);
    }
    stage.append(box);
  }
}

function buildCompositionsAndBrollsForRender() {
  const compositions = [];
  const brolls = [];
  (currentLayers || []).forEach((ly) => {
    if (!ly.media || !ly.media.length) return;
    // Re-sync layer start/end against the latest edited caption times!
    const sc = currentCaptions[ly.startCapIdx];
    const startT = (sc && !sc.cut) ? Number(sc.s ?? ly.start ?? 0) : Number(ly.start ?? 0);
    const durT = Math.max(1.8, Number((ly.end ?? (startT + 3.2)) - (ly.start ?? startT)));
    const endT = Number((startT + durT).toFixed(2));
    if (ly.model === 'broll-full') {
      brolls.push({
        id: ly.media[0].id,
        layout: 'full',
        start: Number(startT.toFixed(2)),
        end: endT,
        anim_in: ly.anim_in || 'fade-in',
        anim_out: ly.anim_out || 'fade-out',
      });
    } else {
      compositions.push({
        type: ly.model,
        start: Number(startT.toFixed(2)),
        end: endT,
        media: ly.media.map((m) => ({ id: m.id })),
        anim_in: ly.anim_in || 'slide-up',
        anim_out: ly.anim_out || 'fade-out',
        anim_dur: 0.38,
        x: ly.x ?? 50,
        y: ly.y ?? 18,
        scale: ly.scale ?? 54,
        radius: 24,
        orient: ly.orient || 'vertical',
        ratio: ly.ratio ?? 50,
        tag: ly.tag || '',
        title: ly.title || '',
        subtitle: ly.subtitle || '',
        accent_color: ensureNonWhiteAccent(ly.accent_color || getModelAccentHex(), '#FACC15'),
      });
    }
  });
  return { compositions, brolls };
}

/* --- Estúdio de Capa / Thumbnail Pro (3 Modelos + MediaPipe + Recorte ONNX + resvg-py) --- */
let selectedCoverTemplate = 'model-3';
let selectedCoverFrameTime = null;
let uploadedCoverPhotoId = '';

const COVER_TPL_META = {
  'model-1': { l1: 'Título gigante', l2: 'Texto na pílula', l3: 'Opcional', accent: '#2563EB', p1: 'VOCÊ SABIA', p2: 'desse segredo?', p3: '' },
  'model-2': { l1: 'Faixa superior', l2: 'Destaque adesivo', l3: 'Faixa branca inferior', accent: '#06B6D4', p1: 'importância de ter um', p2: 'vídeo profissional', p3: 'no seu perfil hoje:' },
  'model-3': { l1: 'Linha topo (eyebrow)', l2: 'Título branco', l3: 'Palavra gigante', accent: '#FACC15', p1: 'DICAS DE EDIÇÃO', p2: 'MELHORE SEUS', p3: 'VÍDEOS' },
};

function applyCoverIdeaForTemplate(tplId, forceFill = false) {
  const meta = COVER_TPL_META[tplId] || COVER_TPL_META['model-3'];
  if ($('coverL1Label')) $('coverL1Label').textContent = meta.l1;
  if ($('coverL2Label')) $('coverL2Label').textContent = meta.l2;
  if ($('coverL3Label')) $('coverL3Label').textContent = meta.l3;
  if ($('coverLine1')) $('coverLine1').placeholder = meta.p1;
  if ($('coverLine2')) $('coverLine2').placeholder = meta.p2;
  if ($('coverLine3')) $('coverLine3').placeholder = meta.p3;

  const idea = aiCoverIdeasMap[tplId];
  if (idea) {
    if ($('coverLine1') && (forceFill || !$('coverLine1').value)) $('coverLine1').value = idea.line1 || '';
    if ($('coverLine2') && (forceFill || !$('coverLine2').value)) $('coverLine2').value = idea.line2 || '';
    if ($('coverLine3') && (forceFill || !$('coverLine3').value)) $('coverLine3').value = idea.line3 || '';
    if ($('coverAccent') && idea.accent) $('coverAccent').value = idea.accent;
  } else if ($('coverAccent')) {
    $('coverAccent').value = meta.accent;
  }
}

$('coverTemplateGrid')?.querySelectorAll('.res-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('coverTemplateGrid').querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b === btn));
    selectedCoverTemplate = btn.dataset.tpl || 'model-3';
    applyCoverIdeaForTemplate(selectedCoverTemplate, !!aiCoverIdeasMap[selectedCoverTemplate]);
  });
});

$('coverDarken')?.addEventListener('input', () => {
  if ($('coverDarkenVal')) $('coverDarkenVal').textContent = ($('coverDarken').value || '42') + '%';
});

$('suggestFramesBtn')?.addEventListener('click', async () => {
  if (!currentJobId) { flash('Envie e transcreva um vídeo primeiro (ou use "Usar minha foto").'); return; }
  const btn = $('suggestFramesBtn');
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = '🔍 Analisando expressões…';
  try {
    const res = await safeJson(await fetch('/api/cover/suggest_frames', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: currentJobId, count: 4 }),
    }));
    if (!res.ok) throw new Error(res.error || 'Erro ao analisar frames');
    const grid = $('coverFramesGrid');
    if (grid) {
      grid.replaceChildren();
      grid.hidden = false;
      (res.frames || []).forEach((fr, idx) => {
        const card = document.createElement('button');
        card.type = 'button';
        card.className = 'cover-frame-btn' + (idx === 0 ? ' is-active' : '');
        card.innerHTML = `<img src="${fr.thumb_data_url}" alt="Frame ${idx + 1}"><small>${fr.t}s · ${(fr.label || '').split('·')[0].trim()}</small>`;
        card.addEventListener('click', () => {
          grid.querySelectorAll('.cover-frame-btn').forEach((b) => b.classList.toggle('is-active', b === card));
          selectedCoverFrameTime = fr.t;
          uploadedCoverPhotoId = '';
          if ($('coverSourceBadge')) $('coverSourceBadge').textContent = `✓ Frame ${fr.t}s selecionado (${fr.label})`;
        });
        grid.append(card);
      });
      if (res.frames && res.frames.length) {
        selectedCoverFrameTime = res.frames[0].t;
        uploadedCoverPhotoId = '';
        if ($('coverSourceBadge')) $('coverSourceBadge').textContent = `✓ Melhor frame automático: ${res.frames[0].t}s (${res.frames[0].label})`;
      }
    }
  } catch (err) {
    flash(err.message || 'Erro ao sugerir frames.');
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
});

$('coverPhotoBtn')?.addEventListener('click', () => $('coverPhotoInput')?.click());
$('coverPhotoInput')?.addEventListener('change', async (e) => {
  const f = (e.target.files || [])[0];
  if (!f) return;
  const fd = new FormData();
  fd.append('photo', f, f.name);
  try {
    if ($('coverSourceBadge')) $('coverSourceBadge').textContent = '⏳ Enviando foto…';
    const res = await safeJson(await fetch('/api/cover/upload_photo', { method: 'POST', body: fd }));
    if (!res.ok) throw new Error(res.error || 'Erro ao enviar foto');
    uploadedCoverPhotoId = res.photo_id;
    selectedCoverFrameTime = null;
    $('coverFramesGrid')?.querySelectorAll('.cover-frame-btn').forEach((b) => b.classList.remove('is-active'));
    if ($('coverSourceBadge')) $('coverSourceBadge').textContent = `✓ Foto carregada: ${res.filename} (recorte + ajuste automático no rosto)`;
  } catch (err) {
    flash(err.message || 'Erro ao carregar foto.');
  } finally {
    e.target.value = '';
  }
});

$('generateCoverBtn')?.addEventListener('click', async () => {
  if (!uploadedCoverPhotoId && !currentJobId) {
    flash('Envie uma foto ou um vídeo primeiro para gerar a capa.');
    return;
  }
  const btn = $('generateCoverBtn');
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = '🎨 Renderizando capa em 1080×1920…';
  try {
    const res = await safeJson(await fetch('/api/cover/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        job_id: currentJobId,
        photo_id: uploadedCoverPhotoId,
        frame_time: selectedCoverFrameTime,
        template_id: selectedCoverTemplate,
        line1: $('coverLine1')?.value || '',
        line2: $('coverLine2')?.value || '',
        line3: $('coverLine3')?.value || '',
        handle_text: $('coverHandle')?.value || '',
        accent_hex: $('coverAccent')?.value || '',
        bg_darken: Number($('coverDarken')?.value || 42) / 100,
      }),
    }));
    if (!res.ok) throw new Error(res.error || 'Falha ao gerar capa');
    if ($('coverPreviewImg')) $('coverPreviewImg').src = res.cover_url + '?t=' + Date.now();
    if ($('downloadCoverBtn')) {
      $('downloadCoverBtn').href = res.download_url;
      $('downloadCoverBtn').download = `capa-eu-edito-${selectedCoverTemplate}.jpg`;
    }
    if ($('coverResultBox')) $('coverResultBox').hidden = false;
    flash('Capa Pro 1080×1920 gerada com sucesso!');
  } catch (err) {
    flash(err.message || 'Erro ao gerar capa.');
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
});

/* --- v41: Segurança, Privacidade & Exclusão LGPD --- */
function openPrivacyModal() {
  if ($('privacyModal')) $('privacyModal').hidden = false;
}
function closePrivacyModal() {
  if ($('privacyModal')) $('privacyModal').hidden = true;
}
$('openPrivacyModalBtn')?.addEventListener('click', openPrivacyModal);
$('footerPrivacyBtn')?.addEventListener('click', openPrivacyModal);
$('footerTermsBtn')?.addEventListener('click', openPrivacyModal);
$('closePrivacyModalBtn')?.addEventListener('click', closePrivacyModal);
$('closePrivacyModalBtn2')?.addEventListener('click', closePrivacyModal);
$('privacyModal')?.addEventListener('click', (e) => { if (e.target === $('privacyModal')) closePrivacyModal(); });

async function purgeAllMyServerData() {
  if (!confirm('Deseja apagar permanentemente todos os seus vídeos, legendas, fotos e capas desta sessão no servidor agora?')) return;
  try {
    const res = await safeJson(await fetch('/api/privacy/purge_session', { method: 'POST' }));
    if (!res.ok) throw new Error(res.error || 'Falha ao apagar arquivos.');
    clearSessionJob();
    currentJobId = '';
    uploadedCoverPhotoId = '';
    selectedCoverFrameTime = null;
    selectedFiles = [];
    selectedFile = null;
    currentCaptions = [];
    currentTakeRanges = [];
    currentKeepRanges = [];
    if ($('aiDirectorResultBox')) $('aiDirectorResultBox').hidden = true;
    videoUnlocked = false;
    resumedFromServer = false;
    flowStage = 'transcribe';
    if ($('resultBox')) $('resultBox').hidden = true;
    if ($('coverResultBox')) $('coverResultBox').hidden = true;
    if ($('coverFramesGrid')) { $('coverFramesGrid').hidden = true; $('coverFramesGrid').replaceChildren(); }
    if ($('previewVideo')) { $('previewVideo').pause?.(); $('previewVideo').removeAttribute('src'); $('previewVideo').hidden = true; }
    if ($('emptyStage')) $('emptyStage').hidden = false;
    if ($('videoQueueBox')) $('videoQueueBox').hidden = true;
    if ($('uploadTitle')) $('uploadTitle').textContent = 'Toque aqui para escolher seu(s) vídeo(s)';
    if ($('uploadSub')) $('uploadSub').textContent = '🔒 Todos os seus arquivos foram apagados definitivamente do servidor.';
    if ($('modeChooserBox')) $('modeChooserBox').hidden = true;
    closePrivacyModal();
    goToStep(1);
    flash('🔒 Todos os seus arquivos foram apagados permanentemente do servidor!');
  } catch (err) {
    flash(err.message || 'Erro ao apagar dados do servidor.');
  }
}
$('purgeNowBtn')?.addEventListener('click', purgeAllMyServerData);
$('footerPurgeBtn')?.addEventListener('click', purgeAllMyServerData);
$('modalPurgeBtn')?.addEventListener('click', purgeAllMyServerData);

/* --- Desktop Studio Keyboard Transport Shortcuts (Space = Play/Pause, Arrows = -2s/+2s) --- */
document.addEventListener('keydown', (e) => {
  const tag = (e.target?.tagName || '').toUpperCase();
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return;
  const vid = $('previewVideo');
  if (!vid || vid.hidden || !vid.src) return;
  if (e.code === 'Space') {
    e.preventDefault();
    if (vid.paused) vid.play?.().catch(() => {});
    else vid.pause?.();
  } else if (e.code === 'ArrowLeft') {
    e.preventDefault();
    vid.currentTime = Math.max(0, (vid.currentTime || 0) - 2);
  } else if (e.code === 'ArrowRight') {
    e.preventDefault();
    vid.currentTime = Math.min(vid.duration || 9999, (vid.currentTime || 0) + 2);
  }
});

/* --- Subetapas da Etapa 3 (Legenda) e Etapa 4 (Efeitos & Preferência P&B) --- */
const S3_SUBSTEPS = [
  { id: 'models', nextLbl: 'Próximo ajuste: Cores & Altura →' },
  { id: 'colors', nextLbl: 'Próximo ajuste: Fontes & Espaços →' },
  { id: 'fonts', nextLbl: 'Próximo ajuste: Animação →' },
  { id: 'anim', nextLbl: 'Ir para Etapa 4: Efeitos & Motion →' },
];
let activeS3Sub = 'models';
function setStep3Substep(subId) {
  const idx = S3_SUBSTEPS.findIndex((s) => s.id === subId);
  const chosen = idx >= 0 ? S3_SUBSTEPS[idx] : S3_SUBSTEPS[0];
  const cIdx = idx >= 0 ? idx : 0;
  activeS3Sub = chosen.id;
  document.querySelectorAll('#s3SubstepTabs .substep-tab').forEach((t) => {
    t.classList.toggle('is-active', t.dataset.s3sub === activeS3Sub);
  });
  document.querySelectorAll('[data-s3pane]').forEach((p) => {
    p.hidden = p.dataset.s3pane !== activeS3Sub;
  });
  if ($('s3PrevSubBtn')) $('s3PrevSubBtn').hidden = (cIdx === 0);
  if ($('s3NextSubBtn')) $('s3NextSubBtn').textContent = chosen.nextLbl;
}
document.querySelectorAll('#s3SubstepTabs .substep-tab').forEach((tab) => {
  tab.addEventListener('click', () => setStep3Substep(tab.dataset.s3sub));
});
$('s3PrevSubBtn')?.addEventListener('click', () => {
  const i = S3_SUBSTEPS.findIndex((s) => s.id === activeS3Sub);
  if (i > 0) setStep3Substep(S3_SUBSTEPS[i - 1].id);
});
$('s3NextSubBtn')?.addEventListener('click', () => {
  const i = S3_SUBSTEPS.findIndex((s) => s.id === activeS3Sub);
  if (i >= 0 && i < S3_SUBSTEPS.length - 1) setStep3Substep(S3_SUBSTEPS[i + 1].id);
  else goToStep(4);
});

function setStep4Substep(subId) {
  const target = subId === 'props' ? 'props' : 'pick';
  document.querySelectorAll('#s4SubstepTabs .substep-tab').forEach((t) => {
    t.classList.toggle('is-active', t.dataset.s4sub === target);
  });
  document.querySelectorAll('[data-s4pane]').forEach((p) => {
    p.hidden = p.dataset.s4pane !== target;
  });
}
document.querySelectorAll('#s4SubstepTabs .substep-tab').forEach((tab) => {
  tab.addEventListener('click', () => setStep4Substep(tab.dataset.s4sub));
});

$('pbThemeRow')?.querySelectorAll('[data-pbtheme]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const theme = btn.dataset.pbtheme === 'white' ? 'white' : 'black';
    draftFx = theme === 'white' ? 'contrast-white' : 'contrast-flash';
    $('highlightFxGrid')?.querySelectorAll('.style-pill').forEach((p) => {
      p.classList.toggle('is-active', p.dataset.fx === draftFx);
    });
    syncGfxWordLineField(draftFx);
    isDraftFxPreviewing = true;
    syncOverlay(true);
    if (typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
  });
});

setStep3Substep('models');
setStep4Substep('pick');
applyCoverIdeaForTemplate(selectedCoverTemplate, false);
renderPresetsUI();
syncVideoFilterClasses();
syncOverlay(false);
goToStep(1);
tryResumeSavedJob();
