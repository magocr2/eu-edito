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
let selectedStyle = 'classic';
let selectedAlign = 'center';
let selectedFinish = 'balanced';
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
let selectedCompositions = [];
let selectedBrolls = [];
let selectedCards = [];
let activePreviewCompIdx = -1;
let activePreviewBrollIdx = -1;
let activePreviewCardIdx = -1;
let activePosTarget = null; // { kind: 'broll'|'comp'|'card', idx: number }
let brollDragMode = 'window'; // 'window' | 'crop'
let detectedFaceZone = { x: 24, y: 12, w: 52, h: 42, detected: false };
let activePreviewCaptionIdx = -1;
let fxPickedTarget = null; // { cardIdx, wordIndices: [] }
let brollPickedMoment = null; // { cardIdx, wordIndices: [], start, end, text }
let pendingCompUploadIdx = -1;
let pendingCardBrollIdx = -1;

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
  'blur-focus': 'Desfoque Cinema', 'contrast-flash': 'Clímax P&B', 'spotlight-dim': 'Holofote Escuro',
  'duotone-noir': 'Cinema P&B + Cor', 'freeze-zoom': 'Zoom Impacto', 'glitch-shift': 'Glitch RGB',
  'flash-impact': 'Flash Viral', 'obsidian-gold': 'Impacto Dourado', 'crimson-alert': 'Alerta & Urgência',
  'emerald-win': 'Virada & Conquista', 'sapphire-tech': 'Azul Profundo', 'violet-dream': 'Roxo Neon',
  'editorial-paper': 'Papel Editorial',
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

function stageRefs() {
  return {
    wrap: $('previewWrap'),
    brollLayer: $('pvBrollLayer'),
    brollImg: $('pvBrollImg'),
    brollVid: $('pvBrollVid'),
    splitStage: $('pvSplitStage'),
    cardStage: $('pvCardStage'),
  };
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

fetch('/api/hardware').then((r) => r.json()).then((hw) => {
  if (hw && hw.max_export_res) {
    maxExportRes = hw.max_export_res;
    updateResTagDisplay();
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
  return {
    color: $('gfxColor')?.value || ($('customColorToggle')?.checked ? $('accentColor').value : (PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15')),
    thickness: Number($('gfxThickness')?.value || 2.0),
    length_pct: Number($('gfxLength')?.value || 100),
    size_pct: Number($('gfxLength')?.value || 100),
    dur: Number($('gfxDur')?.value || 0.58),
    pos_offset_y: Number($('gfxPosY')?.value || 0),
    direction: $('gfxDirection')?.value || 'ltr',
    anim_out: $('gfxAnimOut')?.value || 'fade-out',
  };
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
  const isClean10 = (selectedStyle === 'clean-10');
  const lineMode = isClean10 ? 1 : selectedLines;
  $('linesGrid')?.querySelectorAll('.res-pill').forEach((b) => {
    const l = Number(b.dataset.lines || 3);
    b.disabled = isClean10 && l !== 1;
    b.classList.toggle('is-active', l === lineMode);
  });

  const isBold = !!$('boldToggle')?.checked;
  let activeCap = (activePreviewCaptionIdx >= 0 && currentCaptions[activePreviewCaptionIdx]) ? currentCaptions[activePreviewCaptionIdx] : null;
  if (!activeCap && currentCaptions.length) {
    // Sem bloco selecionado, a prévia mostrava o texto de EXEMPLO do modelo
    // em vez da legenda real (e trocar de modelo "não atualizava" a prévia).
    // Cai para o bloco do instante atual do vídeo, ou o primeiro bloco.
    const vt = Number($('previewVideo')?.currentTime || 0);
    activeCap = currentCaptions.find((c) => vt >= Number(c.orig_s ?? c.s ?? 0) && vt <= Number(c.orig_e ?? c.e ?? 0)) || currentCaptions[0];
  }
  const modelDefFx = PV.STYLE_DEFAULTS[selectedStyle]?.fx || 'none';
  const activeFx = (currentStep === 4 && draftFx) ? draftFx : modelDefFx;
  const activeCapFxs = (activeCap?.effects || []).map((ef) => ef.fx);
  if (currentStep === 4 && isDraftFxPreviewing && draftFx) activeCapFxs.push(draftFx);
  if (!activeCapFxs.length && modelDefFx !== 'none') activeCapFxs.push(modelDefFx);
  const fxGapCls = classifyFxGapClass(activeCapFxs);
  const isDynMotion = (selectedStyle === 'editorial-motion' || activeCap?.style_id === 'editorial-motion') && !!activeCap?.dyn_pos;
  const effAlign = isDynMotion ? (activeCap.dyn_pos.align || 'center') : selectedAlign;
  const fxCls = (modelDefFx !== 'none' ? ` has-fx-${modelDefFx}` : '') + fxGapCls;
  const inKindCls = $('animInSelect')?.value || PV.STYLE_DEFAULTS[selectedStyle]?.animIn || 'pop';
  const accentCol = $('customColorToggle')?.checked ? $('accentColor').value : (PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15');
  const hasColorAcc = (accentCol || '#FFFFFF').toUpperCase() !== '#FFFFFF';
  const modeCls = (lineMode === 1 ? ' is-one-line' : (lineMode === 2 ? ' is-two-line' : '')) + (isBold ? ' is-bold' : '') + (hasColorAcc ? ' has-color-accent' : '') + ` finish-${selectedFinish}` + fxCls + ` align-${effAlign} anim-${inKindCls}`;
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
  if (activeCap) {
    ov.innerHTML = PV.buildCaptionHtmlFromData(activeCap, selectedStyle, upper, lineMode, curPlayT, overrideMainIdxs);
  } else {
    ov.innerHTML = PV.EXAMPLES[selectedStyle] || PV.EXAMPLES.classic;
  }

  const gfxCfg = readGfxConfig();

  // 1) Aplica efeitos individuais salvos APENAS nas palavras-alvo deste card
  const capEffects = activeCap?.effects || [];
  let hasInjectedCustom = false;
  if (activeCap && capEffects.length) {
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
  if (currentStep === 4 && isDraftFxPreviewing && draftFx && draftFx !== 'none') {
    const fxSel = typeof getFxSelection === 'function' ? getFxSelection() : null;
    const w0 = fxSel?.wordIndices?.[0];
    const targetNode = (w0 != null ? ov.querySelector(`[data-widx="${w0}"]`) : null) || ov.querySelector('strong') || ov.querySelector('small');
    if (targetNode) {
      hasInjectedCustom = true;
      PV.injectGraphicEffect(targetNode, draftFx, gfxCfg, gfxCfg.color || accentCol);
    }
  }
  // 3) Caso contrário, aplica apenas o efeito nativo do modelo (se houver)
  if (!hasInjectedCustom && modelDefFx !== 'none') {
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
  if (frame && frame.clientWidth) {
    let availW = frame.clientWidth * 0.90;
    if (isDynMotion && !isContrastActive && activeCap?.dyn_pos) {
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

  if ($('customColorToggle')?.checked) ov.style.setProperty('--accent', $('accentColor').value);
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
    const inKind = $('animInSelect')?.value || PV.STYLE_DEFAULTS[selectedStyle]?.animIn || 'pop';
    const outKind = $('animOutSelect')?.value || 'fade-out';
    const dSec = Number($('animDur')?.value || 0.28);
    const inten = Number($('animIntensity')?.value || 1.0);
    if (bdInfo && typeof PV.animateBackdropStage === 'function') {
      const bSpec = PV.BACKDROP_FX?.[bdInfo.fx];
      PV.animateBackdropStage(ov, bSpec?.anim || 'elastic-pop', activeCap, dSec);
    } else if (previewExit) {
      const tokens = [...ov.querySelectorAll('[data-widx]')];
      const capWords = activeCap?.words || [];
      const capS = Number(activeCap?.orig_s ?? activeCap?.s ?? 0);
      tokens.forEach((node, idx) => {
        const wi = Number(node.dataset.widx ?? idx);
        const ws = capWords[wi]?.orig_s ?? capWords[wi]?.s;
        const delayMs = (ws != null) ? Math.max(0, Math.round((Number(ws) - capS) * 1000)) : idx * 170;
        node.getAnimations?.().forEach((a) => a.cancel());
        node.animate([
          { opacity: 0, transform: 'translateY(5px) scale(0.92)' },
          { opacity: 1, transform: 'none' },
        ], { duration: Math.max(120, Math.round(dSec * 550)), delay: delayMs, fill: 'both', easing: 'cubic-bezier(.16,1,.3,1)' });
      });
    } else if (!isLivePlaying) {
      [...ov.querySelectorAll('.row-wrap')].forEach((node, idx) => {
        PV.animateElementInOut(node, inKind, outKind, dSec, inten, false, idx * 35);
      });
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
bindCategoryTabs('compCatTabs', 'compAddGrid', 'ccat');

$('styleGrid')?.querySelectorAll('.style-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    $('styleGrid').querySelectorAll('.style-pill').forEach((b) => b.classList.remove('is-active'));
    btn.classList.add('is-active');
    selectedStyle = btn.dataset.style;
    const def = PV.STYLE_DEFAULTS[selectedStyle];
    if (def) { if ($('accentColor')) $('accentColor').value = def.accent; if ($('gfxColor')) $('gfxColor').value = def.accent; if ($('posY')) $('posY').value = String(def.posY); }
    syncOverlay(true); markDirtyAfterRender();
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
      $('gfxColor').value = bSpec.acc || '#FFFFFF';
      $('gfxSwatches')?.querySelectorAll('.swatch-btn').forEach((s) => s.classList.toggle('is-active', s.dataset.col?.toUpperCase() === (bSpec.acc || '').toUpperCase()));
    }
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
    $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.finish === selectedFinish));
    $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
    syncOverlay(true); markDirtyAfterRender();
    flash(`Combinação aplicada: ${best.name}`);
  }
});

[
  'customColorToggle', 'accentColor', 'textColor', 'posY', 'capScale', 'boldToggle',
  'lineSpacing', 'wordSpacing', 'letterSpacing', 'outlineVal', 'shadowVal',
  'gfxColor', 'gfxThickness', 'gfxLength', 'gfxDur', 'gfxPosY', 'gfxDirection', 'gfxAnimOut',
].forEach((id) => {
  $(id)?.addEventListener('input', () => {
    if (id === 'customColorToggle' && $('accentColor')) $('accentColor').disabled = !$('customColorToggle').checked;
    syncOverlay(id.startsWith('gfx'), false);
    if (id.startsWith('gfx') && typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
    markDirtyAfterRender();
  });
  $(id)?.addEventListener('change', () => {
    syncOverlay(id.startsWith('gfx'), false);
    if (id.startsWith('gfx') && typeof renderFxMiniPreview === 'function') renderFxMiniPreview();
    markDirtyAfterRender();
  });
});

['fontSelect', 'smallFontSelect', 'animInSelect', 'animOutSelect', 'animDur', 'animIntensity'].forEach((id) => {
  $(id)?.addEventListener('change', () => { syncOverlay(true); markDirtyAfterRender(); });
  $(id)?.addEventListener('input', () => { syncOverlay(true); markDirtyAfterRender(); });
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

/* ---------- Step 7 Compositions, Quick B-rolls & Cards ---------- */
function clearMediaPreview() {
  activePreviewCompIdx = -1; activePreviewBrollIdx = -1; activePreviewCardIdx = -1;
  const r = stageRefs(); r.wrap?.classList.remove('split-top', 'split-bottom');
  if (r.brollVid) { try { r.brollVid.pause(); } catch {} r.brollVid.hidden = true; r.brollVid.removeAttribute('src'); }
  if (r.brollImg) { r.brollImg.hidden = true; r.brollImg.removeAttribute('src'); }
  if (r.brollLayer) { r.brollLayer.hidden = true; r.brollLayer.classList.remove('is-editable', 'is-overlap-warn'); }
  const brh = r.brollLayer?.querySelector('.pv-resize-handle'); if (brh) brh.hidden = true;
  if (r.splitStage) r.splitStage.hidden = true;
  if (r.cardStage) { r.cardStage.hidden = true; r.cardStage.classList.remove('is-editable', 'is-overlap-warn'); r.cardStage.replaceChildren(); }
  if ($('pvFaceBox')) $('pvFaceBox').hidden = true;
  if ($('pvCapBox')) $('pvCapBox').hidden = true;
  if ($('pvFullscreenBg')) {
    clearBackdropClasses($('pvFullscreenBg'));
    $('pvFullscreenBg').hidden = true;
  }
  clearBackdropClasses($('liveOverlay'));
  if (typeof clearVideoVfxClasses === 'function') clearVideoVfxClasses();
  if ($('clearPreviewMediaBtn')) $('clearPreviewMediaBtn').hidden = true;
}
$('clearPreviewMediaBtn')?.addEventListener('click', () => { activePosTarget = null; if ($('brollPosStudio')) $('brollPosStudio').hidden = true; clearMediaPreview(); });

function getPosItemByTarget(tgt) {
  if (!tgt) return null;
  if (tgt.kind === 'broll' && selectedBrolls[tgt.idx]) return selectedBrolls[tgt.idx];
  if (tgt.kind === 'comp' && selectedCompositions[tgt.idx]) return selectedCompositions[tgt.idx];
  if (tgt.kind === 'card' && selectedCards[tgt.idx]) return selectedCards[tgt.idx];
  return null;
}

function getAllPlacedBoxes(excludeTgt) {
  const wrap = $('previewWrap');
  const boxes = [];
  selectedBrolls.forEach((b, i) => {
    if (excludeTgt?.kind === 'broll' && excludeTgt.idx === i) return;
    if (b.x != null && b.y != null) { const c = PV.computeBoxCss(wrap, b); boxes.push({ x: c.leftPct, y: c.topPct, w: c.widthPct, h: c.heightPct }); }
  });
  selectedCompositions.forEach((c, i) => {
    if (excludeTgt?.kind === 'comp' && excludeTgt.idx === i) return;
    if (c.type !== 'split-composition') { const css = PV.computeBoxCss(wrap, c); boxes.push({ x: css.leftPct, y: css.topPct, w: css.widthPct, h: css.heightPct }); }
  });
  selectedCards.forEach((c, i) => {
    if (excludeTgt?.kind === 'card' && excludeTgt.idx === i) return;
    if (c.x != null && c.y != null) { const css = PV.computeBoxCss(wrap, c, 1.0); boxes.push({ x: css.leftPct, y: css.topPct, w: css.widthPct, h: css.heightPct }); }
  });
  return boxes;
}

async function refreshFaceZone() {
  const vid = $('previewVideo');
  if (vid && !vid.hidden && vid.readyState >= 2) detectedFaceZone = await PV.detectVideoFaceZone(vid);
  syncGuidesAndOverlap();
}

function syncGuidesAndOverlap() {
  const fb = $('pvFaceBox'), cb = $('pvCapBox'), alertBox = $('brollOverlapAlert');
  const item = getPosItemByTarget(activePosTarget);
  const editing = !!item && !item.confirmed && currentStep === 5;
  const bl = $('pvBrollLayer'), cs = $('pvCardStage');
  bl?.classList.remove('is-overlap-warn'); cs?.classList.remove('is-overlap-warn');
  if (!item) { if (fb) fb.hidden = true; if (cb) cb.hidden = true; if (alertBox) alertBox.hidden = true; return; }
  const capY = Number($('posY')?.value || 74);
  if (fb) {
    fb.hidden = !editing;
    fb.style.left = detectedFaceZone.x.toFixed(1) + '%'; fb.style.top = detectedFaceZone.y.toFixed(1) + '%';
    fb.style.width = detectedFaceZone.w.toFixed(1) + '%'; fb.style.height = detectedFaceZone.h.toFixed(1) + '%';
  }
  if (cb) {
    cb.hidden = !editing;
    cb.style.left = '10%'; cb.style.top = Math.max(0, capY - 8) + '%'; cb.style.width = '80%'; cb.style.height = '16%';
  }
  const wrap = $('previewWrap');
  const intrinsic = activePosTarget.kind === 'card' ? 1.0 : (activePosTarget.kind === 'comp' && item.type === 'editorial-card' ? 0.52 : undefined);
  const boxCss = PV.computeBoxCss(wrap, item, intrinsic);
  const warn = PV.computeOverlapWarnings({ x: boxCss.leftPct, y: boxCss.topPct, w: boxCss.widthPct, h: boxCss.heightPct }, detectedFaceZone, capY);
  const showWarn = warn.hasOverlap && !item.ignoreOverlap;
  if (alertBox) { alertBox.hidden = !showWarn; if ($('brollOverlapText')) $('brollOverlapText').textContent = warn.message; }
  const stageEl = (activePosTarget.kind === 'broll' || (activePosTarget.kind === 'comp' && item.type === 'floating-media')) ? bl : cs;
  if (showWarn && stageEl && !stageEl.hidden) stageEl.classList.add('is-overlap-warn');
}

function updatePosStudioUI() {
  const studio = $('brollPosStudio');
  const item = getPosItemByTarget(activePosTarget);
  if (!studio || !item) { if (studio) studio.hidden = true; return; }
  studio.hidden = false;
  const kind = activePosTarget.kind;
  const label = kind === 'broll' ? `🎞️ B${activePosTarget.idx + 1} · ${item.name || 'B-roll'}` : (kind === 'card' ? `🖼️ C${activePosTarget.idx + 1} · ${item.name || 'Card'}` : `✨ Comp ${activePosTarget.idx + 1}`);
  if ($('posStudioLabel')) $('posStudioLabel').textContent = label;
  if ($('brollInternalDesc')) $('brollInternalDesc').value = item.internal_desc || '';
  const badge = $('posStatusBadge');
  if (badge) { badge.textContent = item.confirmed ? 'Confirmado ✓' : 'Rascunho'; badge.classList.toggle('is-confirmed', !!item.confirmed); }
  const isAspectItem = kind === 'broll' || (kind === 'comp' && item.type === 'floating-media');
  if ($('posAspectRow')) $('posAspectRow').style.gridTemplateColumns = isAspectItem ? '' : '1fr';
  if ($('posAspectSel')?.parentElement) $('posAspectSel').parentElement.hidden = !isAspectItem;
  if ($('posRadiusRow')) $('posRadiusRow').hidden = (kind === 'card');
  const x = Math.round(Number(item.x ?? 8)), y = Math.round(Number(item.y ?? 10));
  const sc = Math.round(Number(item.scale ?? (kind === 'card' ? 34 : 42)));
  const mg = Math.round(Number(item.margin ?? 4)), rot = Math.round(Number(item.rotation ?? 0)), rad = Math.round(Number(item.radius ?? 22));
  if ($('posAspectSel')) $('posAspectSel').value = item.aspect || '16/9';
  if ($('posScaleRange')) { $('posScaleRange').value = sc; $('posScaleVal').textContent = sc + '%'; }
  if ($('posXRange')) { $('posXRange').value = x; $('posXVal').textContent = x + '%'; }
  if ($('posYRange')) { $('posYRange').value = y; $('posYVal2').textContent = y + '%'; }
  if ($('posMarginRange')) { $('posMarginRange').value = mg; $('posMarginVal').textContent = mg + '%'; }
  if ($('posRotRange')) { $('posRotRange').value = rot; $('posRotVal').textContent = rot + '°'; }
  if ($('posRadiusRange')) { $('posRadiusRange').value = rad; $('posRadiusVal').textContent = rad + 'px'; }
  // Enquadramento Interno
  const cz = Number(item.crop_zoom ?? 1.0);
  const cx = Math.round(Number(item.crop_x ?? 50));
  const cy = Math.round(Number(item.crop_y ?? 50));
  const fit = item.fit_mode === 'contain' ? 'contain' : 'cover';
  if ($('cropZoomRange')) { $('cropZoomRange').value = cz; $('cropZoomVal').textContent = cz.toFixed(2).replace(/\.00$/, '.0') + 'x'; }
  if ($('cropFitSel')) $('cropFitSel').value = fit;
  if ($('cropXRange')) { $('cropXRange').value = cx; $('cropXVal').textContent = cx + '%'; }
  if ($('cropYRange')) { $('cropYRange').value = cy; $('cropYVal').textContent = cy + '%'; }
  if ($('brollCropBox')) $('brollCropBox').hidden = !isAspectItem;
  const isVidBroll = (kind === 'broll' && !item.isImage) || (kind === 'comp' && item.type === 'floating-media' && item.media?.[0] && !item.media[0].isImage);
  if ($('brollVideoTrimRow')) $('brollVideoTrimRow').hidden = !isVidBroll;
  if (isVidBroll) {
    if ($('brollSrcStart')) $('brollSrcStart').value = item.src_start ?? 0;
    if ($('brollSrcEnd')) $('brollSrcEnd').value = item.src_end ?? '';
  }
  $('posGrid9')?.querySelectorAll('button').forEach((btn) => {
    btn.classList.toggle('is-active', Math.abs(Number(btn.dataset.ax) - x) <= 6 && Math.abs(Number(btn.dataset.ay) - y) <= 6);
  });
}

function renderActiveTargetPreview(editable = false) {
  if (!activePosTarget) return;
  if (activePosTarget.kind === 'broll') previewBrollInStage(activePosTarget.idx, editable);
  else if (activePosTarget.kind === 'comp') previewCompositionInStage(activePosTarget.idx, editable);
  else if (activePosTarget.kind === 'card') previewCardInStage(activePosTarget.idx, editable);
}

function openPosStudio(kind, idx) {
  activePosTarget = { kind, idx };
  const item = getPosItemByTarget(activePosTarget);
  if (!item) return;
  if (kind === 'broll' && !['custom', 'top', 'bottom', 'full'].includes(item.layout)) item.layout = 'custom';
  else if (kind === 'broll' && ['top', 'bottom', 'full'].includes(item.layout)) item.layout = 'custom';
  if (kind === 'card') item.anim = 'custom';
  if (item.x == null || item.y == null) {
    const slot = PV.pickSmartSafeSlot($('previewWrap'), getAllPlacedBoxes(activePosTarget), detectedFaceZone, Number($('posY')?.value || 74), item);
    item.x = slot.x; item.y = slot.y;
  }
  item.scale = item.scale ?? (kind === 'card' ? 34 : 42);
  item.margin = item.margin ?? 4;
  item.rotation = item.rotation ?? 0;
  item.aspect = item.aspect || '16/9';
  item.radius = item.radius ?? 22;
  item.confirmed = false;
  updatePosStudioUI();
  renderActiveTargetPreview(true);
  if ($('brollList')) renderBrollList();
  if ($('cardList')) renderCardList();
  refreshFaceZone();
}

function previewCompositionInStage(idx, editable = false) {
  const c = selectedCompositions[idx]; if (!c) return;
  activePreviewCompIdx = idx; activePreviewBrollIdx = -1; activePreviewCardIdx = -1;
  PV.renderCompositionStage(c, stageRefs());
  const bl = $('pvBrollLayer'), cs = $('pvCardStage');
  const isFloat = c.type === 'floating-media';
  if (isFloat && bl && !bl.hidden) {
    bl.classList.toggle('is-editable', editable && !c.confirmed);
    const rh = bl.querySelector('.pv-resize-handle'); if (rh) rh.hidden = !(editable && !c.confirmed);
  } else if (cs && !cs.hidden) {
    cs.classList.toggle('is-editable', editable && !c.confirmed && c.type !== 'split-composition');
    if (editable && !c.confirmed && !cs.querySelector('.pv-resize-handle')) {
      const h = document.createElement('button'); h.type = 'button'; h.className = 'pv-resize-handle'; h.dataset.resize = 'card'; h.textContent = '⤡';
      cs.appendChild(h);
    }
  }
  if ($('clearPreviewMediaBtn')) $('clearPreviewMediaBtn').hidden = false;
  syncGuidesAndOverlap();
}

function createDefaultComposition(type) {
  const slot = PV.pickSmartSafeSlot($('previewWrap'), getAllPlacedBoxes(null), detectedFaceZone, Number($('posY')?.value || 74), { scale: type === 'editorial-card' ? 74 : 42, aspect: '16/9', margin: 4 });
  const base = {
    type, start: '', end: '', title: '', subtitle: '', tag: '', labels: [], media: [],
    bg_color: '#FFFFFF', accent_color: '#F472B6', text_color: '#111827',
    x: slot.x, y: slot.y, scale: 42, aspect: '16/9', radius: 22, shadow: 55, rotation: 0, margin: 4, confirmed: false, ignoreOverlap: false,
    stack_count: 3, stack_gap: 14, orientation: 'vertical', split_ratio: 50, gap: 10, highlight_pane: 'a',
    anim_in: 'scale-in', anim_out: 'fade-out', anim_dur: 0.34, anim_intensity: 1.0,
  };
  if (type === 'editorial-card') { base.title = 'Ponto principal'; base.subtitle = 'Explicação clara ao espectador.'; base.tag = 'DESTAQUE'; base.scale = 74; base.x = 50; base.y = 18; base.anim_in = 'slide-up'; }
  if (type === 'stacked-cards') { base.title = 'Etapas'; base.labels = ['Etapa 1', 'Etapa 2', 'Etapa 3', 'Etapa 4']; base.anim_in = 'stagger'; base.y = 14; }
  if (type === 'visual-storytelling') { base.title = 'Como Funciona'; base.tag = 'ANÁLISE'; base.bg_color = '#0F172A'; base.text_color = '#F8FAFC'; base.accent_color = '#38BDF8'; base.labels = ['Principal', 'Detalhe A', 'Detalhe B']; base.anim_in = 'stagger'; }
  if (type === 'split-composition') { base.anim_in = 'reveal'; base.accent_color = '#22C55E'; }
  return base;
}

$('compAddGrid')?.querySelectorAll('.style-pill').forEach((btn) => {
  btn.addEventListener('click', () => {
    if (btn.dataset.brollQuick) { $('brollFile')?.click(); return; }
    if (btn.dataset.cardQuick) { $('cardFile')?.click(); return; }
    const c = createDefaultComposition(btn.dataset.comp);
    selectedCompositions.push(c); renderCompList();
    previewCompositionInStage(selectedCompositions.length - 1); markDirtyAfterRender();
  });
});

function renderCompList() {
  const list = $('compList'); if (!list) return; list.replaceChildren();
  selectedCompositions.forEach((comp, idx) => {
    const card = document.createElement('div'); card.className = 'comp-card-item';
    const names = { 'floating-media': 'Mídia Flutuante', 'editorial-card': 'Editorial Card', 'stacked-cards': 'Imagens Empilhadas', 'visual-storytelling': 'Visual Storytelling', 'split-composition': 'Split Composition' };
    const isCardText = ['editorial-card', 'stacked-cards', 'visual-storytelling'].includes(comp.type);
    const isSplit = comp.type === 'split-composition';
    const isStack = comp.type === 'stacked-cards';
    const isFloat = comp.type === 'floating-media';
    card.innerHTML = `
      <div class="comp-card-head">
        <strong>${idx + 1}. ${names[comp.type] || comp.type}</strong>
        ${!isSplit ? `<button type="button" class="media-preview-btn" data-act="pos">📍 Posicionar</button>` : ''}
        <button type="button" class="media-preview-btn" data-act="pv">👁️ Prévia</button>
        <button type="button" class="media-del" data-act="del">✕</button>
      </div>
      <div class="row-2">
        <button type="button" class="broll-upload-btn" data-act="up">＋ Enviar mídia(s) (${comp.media.length})</button>
        <div class="media-times"><span>Início:</span><input type="number" step="0.5" min="0" class="media-time-in" data-k="start" value="${comp.start}" placeholder="Auto"><span>Fim:</span><input type="number" step="0.5" min="0" class="media-time-in" data-k="end" value="${comp.end}" placeholder="Auto"></div>
      </div>
      ${isFloat ? `<div class="row-2"><label class="field"><span>Proporção</span><select data-k="aspect"><option value="landscape" ${comp.aspect === 'landscape' ? 'selected' : ''}>Horizontal (16:9)</option><option value="square" ${comp.aspect === 'square' ? 'selected' : ''}>Quadrada (1:1)</option><option value="portrait" ${comp.aspect === 'portrait' ? 'selected' : ''}>Vertical (9:16)</option></select></label><label class="field"><span>Sombra (${comp.shadow}%)</span><input type="range" min="0" max="100" step="10" data-k="shadow" value="${comp.shadow}"></label></div>` : ''}
      ${isStack ? `<div class="row-2"><label class="field"><span>Qtd imagens (${comp.stack_count})</span><input type="range" min="2" max="4" step="1" data-k="stack_count" value="${comp.stack_count}"></label><label class="field"><span>Espaçamento (${comp.stack_gap}%)</span><input type="range" min="6" max="24" step="2" data-k="stack_gap" value="${comp.stack_gap}"></label></div>` : ''}
      ${isCardText ? `<div class="row-2"><label class="field"><span>Título</span><input type="text" data-k="title" value="${comp.title}"></label><label class="field"><span>Etiqueta</span><input type="text" data-k="tag" value="${comp.tag}"></label></div><label class="field"><span>Texto auxiliar</span><input type="text" data-k="subtitle" value="${comp.subtitle}"></label>` : ''}
      ${isSplit ? `<div class="row-2"><label class="field"><span>Divisão</span><select data-k="orientation"><option value="vertical" ${comp.orientation === 'vertical' ? 'selected' : ''}>Vertical (Topo/Base)</option><option value="horizontal" ${comp.orientation === 'horizontal' ? 'selected' : ''}>Horizontal (Esq/Dir)</option></select></label><label class="field"><span>Proporção A (${comp.split_ratio}%)</span><input type="range" min="30" max="70" step="5" data-k="split_ratio" value="${comp.split_ratio}"></label></div><div class="row-2"><label class="field"><span>Área destacada</span><select data-k="highlight_pane"><option value="a" ${comp.highlight_pane === 'a' ? 'selected' : ''}>Área A</option><option value="b" ${comp.highlight_pane === 'b' ? 'selected' : ''}>Área B</option><option value="none" ${comp.highlight_pane === 'none' ? 'selected' : ''}>Sem borda</option></select></label><label class="field"><span>Espaço (${comp.gap}px)</span><input type="range" min="0" max="24" step="2" data-k="gap" value="${comp.gap}"></label></div>`
        : `<div class="row-2"><label class="field"><span>Posição X/Y (%)</span><div class="row-2"><input type="number" min="0" max="85" data-k="x" value="${comp.x}"><input type="number" min="0" max="85" data-k="y" value="${comp.y}"></div></label><label class="field"><span>Tamanho (${comp.scale}%)</span><input type="range" min="25" max="88" step="2" data-k="scale" value="${comp.scale}"></label></div>`}
      <div class="row-2"><label class="field"><span>Cor destaque</span><input type="color" data-k="accent_color" value="${comp.accent_color}"></label><label class="field"><span>${isCardText ? 'Fundo Card' : 'Cantos (px)'}</span>${isCardText ? `<input type="color" data-k="bg_color" value="${comp.bg_color}">` : `<input type="range" min="0" max="40" step="2" data-k="radius" value="${comp.radius}">`}</label></div>
      <div class="row-2"><label class="field"><span>Entrada</span><select data-k="anim_in">${['fade-in', 'scale-in', 'slide-up', 'slide-down', 'slide-left', 'slide-right', 'pop', 'reveal', 'stagger', 'none'].map((a) => `<option value="${a}" ${comp.anim_in === a ? 'selected' : ''}>${a}</option>`).join('')}</select></label><label class="field"><span>Saída</span><select data-k="anim_out">${['fade-out', 'scale-in', 'slide-up', 'slide-down', 'slide-left', 'slide-right', 'reveal', 'none'].map((a) => `<option value="${a}" ${comp.anim_out === a ? 'selected' : ''}>${a}</option>`).join('')}</select></label></div>
    `;
    card.querySelector('[data-act="pos"]')?.addEventListener('click', () => openPosStudio('comp', idx));
    card.querySelector('[data-act="pv"]')?.addEventListener('click', () => previewCompositionInStage(idx));
    card.querySelector('[data-act="del"]')?.addEventListener('click', () => { selectedCompositions.splice(idx, 1); if (activePosTarget?.kind === 'comp' && activePosTarget.idx === idx) { activePosTarget = null; $('brollPosStudio').hidden = true; } clearMediaPreview(); renderCompList(); markDirtyAfterRender(); });
    card.querySelector('[data-act="up"]')?.addEventListener('click', () => { pendingCompUploadIdx = idx; $('compMediaInput')?.click(); });
    card.querySelectorAll('[data-k]').forEach((inp) => {
      const ev = (inp.tagName === 'SELECT' || inp.type === 'color') ? 'change' : 'input';
      inp.addEventListener(ev, () => {
        const k = inp.dataset.k;
        comp[k] = (inp.type === 'range' || inp.type === 'number') ? (inp.value === '' ? '' : Number(inp.value)) : inp.value;
        comp.confirmed = false;
        previewCompositionInStage(idx, activePosTarget?.kind === 'comp' && activePosTarget.idx === idx);
        if (activePosTarget?.kind === 'comp' && activePosTarget.idx === idx) updatePosStudioUI();
        markDirtyAfterRender();
      });
    });
    list.append(card);
  });
}

$('compMediaInput')?.addEventListener('change', async (e) => {
  const files = [...(e.target.files || [])]; if (!files.length || pendingCompUploadIdx < 0 || !selectedCompositions[pendingCompUploadIdx]) return;
  const comp = selectedCompositions[pendingCompUploadIdx];
  for (const f of files) {
    try {
      const fd = new FormData(); fd.append('broll', f, f.name);
      const data = await safeJson(await fetch('/api/upload_broll', { method: 'POST', body: fd }));
      if (data.broll_id) comp.media.push({ id: data.broll_id, name: f.name, previewUrl: URL.createObjectURL(f), isImage: (f.type || '').startsWith('image/') });
    } catch {}
  }
  e.target.value = ''; renderCompList(); previewCompositionInStage(pendingCompUploadIdx); markDirtyAfterRender();
});

function renderBrollList() {
  const list = $('brollList'); if (!list) return; list.replaceChildren();
  selectedBrolls.forEach((b, idx) => {
    const row = document.createElement('div');
    const isEditing = activePosTarget?.kind === 'broll' && activePosTarget.idx === idx && !b.confirmed;
    row.className = 'media-item' + (isEditing ? ' is-editing' : '');
    const lbl = document.createElement('span'); lbl.className = 'media-name';
    const dLabel = b.internal_desc ? `${b.internal_desc} (${b.name})` : b.name;
    lbl.textContent = `🎞️ B${idx + 1} · ${dLabel}`;
    if (b.layout === 'custom') {
      const stBadge = document.createElement('span');
      stBadge.className = 'media-pos-badge' + (b.confirmed ? '' : ' is-pending');
      stBadge.textContent = b.confirmed ? `✓ ${Math.round(b.x)}%,${Math.round(b.y)}%` : 'Ajuste';
      lbl.append(' ', stBadge);
    }
    const sel = document.createElement('select'); sel.className = 'media-sel';
    [['custom', 'Posição Manual'], ['auto', 'Automático'], ['top', 'Topo (c/ máscara)'], ['bottom', 'Baixo (c/ máscara)'], ['pip-rounded', 'Janela Canto'], ['center-frame', 'Quadro Central'], ['full', 'Tela cheia']].forEach(([v, t]) => {
      const o = document.createElement('option'); o.value = v; o.textContent = t; if (b.layout === v) o.selected = true; sel.append(o);
    });
    sel.addEventListener('change', () => {
      b.layout = sel.value;
      if (b.layout === 'custom') openPosStudio('broll', idx);
      else { b.confirmed = true; if (activePosTarget?.kind === 'broll' && activePosTarget.idx === idx && $('brollPosStudio')) $('brollPosStudio').hidden = true; previewBrollInStage(idx); renderBrollList(); renderSyncTimeline(); }
      markDirtyAfterRender();
    });
    const posBtn = document.createElement('button'); posBtn.type = 'button'; posBtn.className = 'media-preview-btn'; posBtn.textContent = '📍'; posBtn.title = 'Posicionar na tela';
    posBtn.addEventListener('click', () => openPosStudio('broll', idx));
    const pvBtn = document.createElement('button'); pvBtn.type = 'button'; pvBtn.className = 'media-preview-btn'; pvBtn.textContent = '👁️';
    pvBtn.addEventListener('click', () => previewBrollInStage(idx, false));
    const del = document.createElement('button'); del.type = 'button'; del.className = 'media-del'; del.textContent = '✕';
    del.addEventListener('click', () => {
      selectedBrolls.splice(idx, 1);
      if (activePosTarget?.kind === 'broll' && activePosTarget.idx === idx) { activePosTarget = null; if ($('brollPosStudio')) $('brollPosStudio').hidden = true; }
      clearMediaPreview(); renderBrollList(); markDirtyAfterRender();
    });
    const times = document.createElement('div'); times.className = 'media-times';
    times.innerHTML = `<span>Início:</span><input type="number" step="0.5" min="0" class="media-time-in" value="${b.start ?? ''}" placeholder="Auto"><span>Fim:</span><input type="number" step="0.5" min="0" class="media-time-in" value="${b.end ?? ''}" placeholder="Auto">`;
    const [inS, inE] = times.querySelectorAll('input');
    inS.addEventListener('input', () => { b.start = inS.value === '' ? '' : Number(inS.value); markDirtyAfterRender(); });
    inE.addEventListener('input', () => { b.end = inE.value === '' ? '' : Number(inE.value); markDirtyAfterRender(); });
    row.append(lbl, posBtn, pvBtn, sel, del, times); list.append(row);
  });
}

function previewBrollInStage(idx, editable = false) {
  const b = selectedBrolls[idx]; if (!b) return;
  activePreviewBrollIdx = idx; activePreviewCompIdx = -1; activePreviewCardIdx = -1;
  const bl = $('pvBrollLayer'); if (!bl) return;
  const cs = $('pvCardStage'); if (cs) { cs.hidden = true; cs.replaceChildren(); }
  bl.hidden = false; bl.style.cssText = '';
  $('previewWrap')?.classList.toggle('split-top', b.layout === 'top');
  $('previewWrap')?.classList.toggle('split-bottom', b.layout === 'bottom');
  if (b.layout === 'custom' || (b.x != null && b.y != null && !['top', 'bottom', 'full', 'auto'].includes(b.layout))) {
    bl.dataset.layout = 'custom-floating';
    const box = PV.computeBoxCss($('previewWrap'), b);
    bl.style.left = box.leftPct.toFixed(2) + '%';
    bl.style.top = box.topPct.toFixed(2) + '%';
    bl.style.width = box.widthPct + '%';
    bl.style.aspectRatio = box.aspectCss;
    bl.style.borderRadius = (Number(b.radius ?? 22)) + 'px';
    bl.style.transform = Math.abs(box.rotDeg) > 0.25 ? `rotate(${box.rotDeg}deg)` : '';
    bl.style.boxShadow = '0 12px 28px rgba(0,0,0,0.65)';
  } else {
    bl.dataset.layout = b.layout || 'top';
  }
  const canEdit = editable && !b.confirmed && !['top', 'bottom', 'full'].includes(b.layout);
  bl.classList.toggle('is-editable', canEdit);
  const rh = bl.querySelector('.pv-resize-handle'); if (rh) rh.hidden = !canEdit;
  if (b.isImage) {
    $('pvBrollVid').hidden = true; $('pvBrollImg').src = b.previewUrl; $('pvBrollImg').hidden = false;
    PV.applyInternalFraming($('pvBrollImg'), b);
  } else {
    $('pvBrollImg').hidden = true; $('pvBrollVid').src = b.previewUrl; $('pvBrollVid').hidden = false;
    if (b.src_start != null && !isNaN(Number(b.src_start))) { try { $('pvBrollVid').currentTime = Number(b.src_start); } catch {} }
    $('pvBrollVid').play?.().catch(() => {});
    PV.applyInternalFraming($('pvBrollVid'), b);
  }
  if ($('clearPreviewMediaBtn')) $('clearPreviewMediaBtn').hidden = false;
  syncGuidesAndOverlap();
}

function previewCardInStage(idx, editable = false) {
  const c = selectedCards[idx]; if (!c) return;
  activePreviewCardIdx = idx; activePreviewBrollIdx = -1; activePreviewCompIdx = -1;
  const bl = $('pvBrollLayer'); if (bl) bl.hidden = true;
  const cs = $('pvCardStage'); if (!cs) return;
  cs.hidden = false; cs.className = 'pv-card-stage'; cs.style.cssText = ''; cs.replaceChildren();
  const img = document.createElement('img'); img.src = c.url; img.alt = c.name || 'Card';
  cs.appendChild(img);
  if (c.x != null && c.y != null) {
    const ratio = (img.naturalWidth && img.naturalHeight) ? (img.naturalHeight / img.naturalWidth) : 1.0;
    const box = PV.computeBoxCss($('previewWrap'), c, ratio);
    cs.style.left = box.leftPct.toFixed(2) + '%';
    cs.style.top = box.topPct.toFixed(2) + '%';
    cs.style.width = box.widthPct + '%';
    cs.style.transform = Math.abs(box.rotDeg) > 0.25 ? `rotate(${box.rotDeg}deg)` : '';
  } else {
    cs.dataset.anim = c.anim || 'side-right';
  }
  const canEdit = editable && !c.confirmed;
  cs.classList.toggle('is-editable', canEdit);
  if (canEdit) {
    const h = document.createElement('button'); h.type = 'button'; h.className = 'pv-resize-handle'; h.dataset.resize = 'card'; h.textContent = '⤡';
    cs.appendChild(h);
  }
  if ($('clearPreviewMediaBtn')) $('clearPreviewMediaBtn').hidden = false;
  syncGuidesAndOverlap();
}

function renderCardList() {
  const list = $('cardList'); if (!list) return; list.replaceChildren();
  selectedCards.forEach((c, idx) => {
    const row = document.createElement('div');
    const isEditing = activePosTarget?.kind === 'card' && activePosTarget.idx === idx && !c.confirmed;
    row.className = 'media-item' + (isEditing ? ' is-editing' : '');
    const img = document.createElement('img'); img.className = 'media-thumb'; img.src = c.url; img.alt = c.name;
    const lbl = document.createElement('span'); lbl.className = 'media-name'; lbl.textContent = `C${idx + 1} · ${c.name}`;
    if (c.x != null) {
      const bdg = document.createElement('span'); bdg.className = 'media-pos-badge' + (c.confirmed ? '' : ' is-pending');
      bdg.textContent = c.confirmed ? `✓ ${Math.round(c.x)}%,${Math.round(c.y)}%` : 'Ajuste';
      lbl.append(' ', bdg);
    }
    const posBtn = document.createElement('button'); posBtn.type = 'button'; posBtn.className = 'media-preview-btn'; posBtn.textContent = '📍'; posBtn.title = 'Posicionar card';
    posBtn.addEventListener('click', () => openPosStudio('card', idx));
    const del = document.createElement('button'); del.type = 'button'; del.className = 'media-del'; del.textContent = '✕';
    del.addEventListener('click', () => {
      selectedCards.splice(idx, 1);
      if (activePosTarget?.kind === 'card' && activePosTarget.idx === idx) { activePosTarget = null; if ($('brollPosStudio')) $('brollPosStudio').hidden = true; }
      clearMediaPreview(); renderCardList(); markDirtyAfterRender();
    });
    row.append(img, lbl, posBtn, del); list.append(row);
  });
}

$('brollFile')?.addEventListener('change', async (e) => {
  for (const f of [...(e.target.files || [])]) {
    try {
      const fd = new FormData(); fd.append('broll', f, f.name);
      const data = await safeJson(await fetch('/api/upload_broll', { method: 'POST', body: fd }));
      if (data.broll_id) {
        const slot = PV.pickSmartSafeSlot($('previewWrap'), getAllPlacedBoxes(null), detectedFaceZone, Number($('posY')?.value || 74), { scale: 42, aspect: '16/9', margin: 4 });
        const linkCap = (pendingCardBrollIdx >= 0 && currentCaptions[pendingCardBrollIdx]) ? currentCaptions[pendingCardBrollIdx] : null;
        const activeSel = brollPickedMoment || ((!linkCap && typeof getActiveSelection === 'function') ? getActiveSelection() : null);
        selectedBrolls.push({
          id: data.broll_id, name: f.name, internal_desc: '', layout: 'custom',
          start: linkCap ? Number(Number(linkCap.s || 0).toFixed(1)) : (activeSel ? Number(activeSel.start.toFixed(1)) : ''),
          end: linkCap ? Number(Number(linkCap.e || (Number(linkCap.s || 0) + 3)).toFixed(1)) : (activeSel ? Number(activeSel.end.toFixed(1)) : ''),
          cardIdx: linkCap ? pendingCardBrollIdx : (brollPickedMoment ? brollPickedMoment.cardIdx : undefined),
          previewUrl: URL.createObjectURL(f), isImage: (f.type || '').startsWith('image/'),
          x: slot.x, y: slot.y, scale: 42, aspect: '16/9', rotation: 0, margin: 4, radius: 22, confirmed: false, ignoreOverlap: false,
        });
      }
    } catch {}
  }
  e.target.value = ''; renderBrollList();
  if (selectedBrolls.length) {
    if (pendingCardBrollIdx >= 0) goToStep(5);
    openPosStudio('broll', selectedBrolls.length - 1);
  }
  renderSyncTimeline();
});

$('cardFile')?.addEventListener('change', async (e) => {
  for (const f of [...(e.target.files || [])]) {
    try {
      const fd = new FormData(); fd.append('card', f, f.name); fd.append('remove_bg', '1');
      const data = await safeJson(await fetch('/api/upload_card', { method: 'POST', body: fd }));
      if (data.card_id) {
        const slot = PV.pickSmartSafeSlot($('previewWrap'), getAllPlacedBoxes(null), detectedFaceZone, Number($('posY')?.value || 74), { scale: 34, aspect: '1/1', margin: 4 });
        selectedCards.push({ id: data.card_id, name: f.name, url: data.url, anim: 'custom', start: '', end: '', x: slot.x, y: slot.y, scale: 34, rotation: 0, margin: 4, confirmed: false, ignoreOverlap: false });
      }
    } catch {}
  }
  e.target.value = ''; renderCardList();
  if (selectedCards.length) openPosStudio('card', selectedCards.length - 1);
});

/* Positioning Studio Controls + Interactive Drag/Resize */
(function initBrollPosStudio() {
  const applyChange = (fn) => {
    const item = getPosItemByTarget(activePosTarget); if (!item) return;
    fn(item);
    item.confirmed = false;
    updatePosStudioUI();
    renderActiveTargetPreview(true);
    if (activePosTarget.kind === 'comp') renderCompList();
    else if (activePosTarget.kind === 'broll') renderBrollList();
    else renderCardList();
    markDirtyAfterRender();
  };
  $('posGrid9')?.querySelectorAll('button').forEach((btn) => {
    btn.addEventListener('click', () => applyChange((it) => { it.x = Number(btn.dataset.ax); it.y = Number(btn.dataset.ay); }));
  });
  $('posAspectSel')?.addEventListener('change', () => applyChange((it) => { it.aspect = $('posAspectSel').value; }));
  $('posScaleRange')?.addEventListener('input', () => applyChange((it) => { it.scale = Number($('posScaleRange').value); }));
  $('posXRange')?.addEventListener('input', () => applyChange((it) => { it.x = Number($('posXRange').value); }));
  $('posYRange')?.addEventListener('input', () => applyChange((it) => { it.y = Number($('posYRange').value); }));
  $('posMarginRange')?.addEventListener('input', () => applyChange((it) => { it.margin = Number($('posMarginRange').value); }));
  $('posRotRange')?.addEventListener('input', () => applyChange((it) => { it.rotation = Number($('posRotRange').value); }));
  $('posRadiusRange')?.addEventListener('input', () => applyChange((it) => { it.radius = Number($('posRadiusRange').value); }));
  $('posRotResetBtn')?.addEventListener('click', () => applyChange((it) => { it.rotation = 0; }));
  $('posDetectFaceBtn')?.addEventListener('click', async () => { await refreshFaceZone(); flash(detectedFaceZone.detected ? 'Rosto detectado e protegido!' : 'Área de rosto padrão aplicada.'); });
  $('brollIgnoreWarnBtn')?.addEventListener('click', () => {
    const it = getPosItemByTarget(activePosTarget); if (!it) return;
    it.ignoreOverlap = true; syncGuidesAndOverlap();
  });
  $('posSmartSafeBtn')?.addEventListener('click', () => applyChange((it) => {
    it.ignoreOverlap = false;
    const slot = PV.pickSmartSafeSlot($('previewWrap'), getAllPlacedBoxes(activePosTarget), detectedFaceZone, Number($('posY')?.value || 74), it);
    it.x = slot.x; it.y = slot.y;
  }));
  $('cropZoomRange')?.addEventListener('input', () => applyChange((it) => { it.crop_zoom = Number($('cropZoomRange').value); }));
  $('cropFitSel')?.addEventListener('change', () => applyChange((it) => { it.fit_mode = $('cropFitSel').value; }));
  $('cropXRange')?.addEventListener('input', () => applyChange((it) => { it.crop_x = Number($('cropXRange').value); }));
  $('cropYRange')?.addEventListener('input', () => applyChange((it) => { it.crop_y = Number($('cropYRange').value); }));
  $('brollSrcStart')?.addEventListener('input', () => applyChange((it) => { it.src_start = Number($('brollSrcStart').value || 0); }));
  $('brollSrcEnd')?.addEventListener('input', () => applyChange((it) => { it.src_end = $('brollSrcEnd').value === '' ? '' : Number($('brollSrcEnd').value); }));
  document.querySelectorAll('[data-crop-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const p = btn.dataset.cropPreset;
      applyChange((it) => {
        if (p === 'cover') { it.fit_mode = 'cover'; }
        else if (p === 'contain') { it.fit_mode = 'contain'; it.crop_zoom = 1.0; it.crop_x = 50; it.crop_y = 50; }
        else if (p === 'center') { it.crop_x = 50; it.crop_y = 50; }
        else if (p === 'reset') { it.fit_mode = 'cover'; it.crop_zoom = 1.0; it.crop_x = 50; it.crop_y = 50; }
      });
    });
  });
  $('dragModeWindowBtn')?.addEventListener('click', () => {
    brollDragMode = 'window';
    $('dragModeWindowBtn').classList.add('is-active'); $('dragModeCropBtn')?.classList.remove('is-active');
  });
  $('dragModeCropBtn')?.addEventListener('click', () => {
    brollDragMode = 'crop';
    $('dragModeCropBtn').classList.add('is-active'); $('dragModeWindowBtn')?.classList.remove('is-active');
  });
  $('brollInternalDesc')?.addEventListener('input', () => {
    const it = getPosItemByTarget(activePosTarget); if (!it) return;
    it.internal_desc = $('brollInternalDesc').value;
    if (activePosTarget.kind === 'broll') renderBrollList();
    else if (activePosTarget.kind === 'card') renderCardList();
    else renderCompList();
  });
  $('cancelBrollDraftBtn')?.addEventListener('click', () => {
    if (!activePosTarget) return;
    const { kind, idx } = activePosTarget;
    const arr = kind === 'broll' ? selectedBrolls : (kind === 'card' ? selectedCards : selectedCompositions);
    const it = arr[idx];
    if (it && !it.confirmed) arr.splice(idx, 1);
    activePosTarget = null;
    if ($('brollPosStudio')) $('brollPosStudio').hidden = true;
    clearMediaPreview();
    renderBrollList(); renderCardList(); renderCompList(); renderSyncTimeline();
    flash('Rascunho descartado.');
  });
  $('confirmBrollPosBtn')?.addEventListener('click', () => {
    const it = getPosItemByTarget(activePosTarget); if (!it) return;
    it.confirmed = true;
    // Se veio de um card da Central de Transcrição, vincula ao card após confirmação
    if (pendingCardBrollIdx >= 0 && currentCaptions[pendingCardBrollIdx] && activePosTarget.kind === 'broll') {
      const cap = currentCaptions[pendingCardBrollIdx];
      it.cardIdx = pendingCardBrollIdx;
      if (it.start === '' || it.start == null) it.start = Number(cap.s || 0);
      if (it.end === '' || it.end == null) it.end = Number(cap.e || (Number(cap.s || 0) + 3.0));
      pendingCardBrollIdx = -1;
      renderCaptionEditor(currentCaptions);
    }
    updatePosStudioUI();
    renderActiveTargetPreview(false);
    renderBrollList(); renderCardList(); renderCompList();
    renderSyncTimeline();
    flash('Posição salva para este elemento!');
  });

  // Drag to move & corner handle to resize directly on previewWrap
  let dragMode = null, sx = 0, sy = 0, startX = 0, startY = 0, startSc = 42;
  const onDown = (e) => {
    const item = getPosItemByTarget(activePosTarget); if (!item || item.confirmed) return;
    const stageEl = e.target.closest('#pvBrollLayer.is-editable, #pvCardStage.is-editable');
    if (!stageEl) return;
    e.preventDefault(); e.stopPropagation();
    dragMode = e.target.closest('.pv-resize-handle') ? 'resize' : 'move';
    sx = e.clientX; sy = e.clientY;
    startX = Number(item.x ?? 8); startY = Number(item.y ?? 10); startSc = Number(item.scale ?? 42);
    item._startCX = Number(item.crop_x ?? 50); item._startCY = Number(item.crop_y ?? 50);
  };
  $('pvBrollLayer')?.addEventListener('pointerdown', onDown);
  $('pvCardStage')?.addEventListener('pointerdown', onDown);
  window.addEventListener('pointermove', (e) => {
    if (!dragMode) return;
    const wrap = $('previewWrap'), item = getPosItemByTarget(activePosTarget);
    if (!wrap || !item) return;
    const r = wrap.getBoundingClientRect();
    const dx = e.clientX - sx, dy = e.clientY - sy;
    if (dragMode === 'resize') {
      item.scale = Math.round(Math.max(18, Math.min(88, startSc + ((dx + dy * 0.5) / Math.max(120, r.width)) * 100)));
    } else if (brollDragMode === 'crop' && (activePosTarget?.kind === 'broll' || (activePosTarget?.kind === 'comp' && item.type === 'floating-media'))) {
      item.crop_x = Math.round(Math.max(0, Math.min(100, (item._startCX ?? 50) - (dx / 120) * 100)));
      item.crop_y = Math.round(Math.max(0, Math.min(100, (item._startCY ?? 50) - (dy / 120) * 100)));
    } else {
      const box = PV.computeBoxCss(wrap, item);
      const spanX = Math.max(12, 100 - box.widthPct - 2 * box.marginPct);
      const spanY = Math.max(12, 100 - box.heightPct - 2 * box.marginPct);
      item.x = Math.round(Math.max(0, Math.min(100, startX + ((dx / Math.max(120, r.width)) * 100 / spanX) * 100)));
      item.y = Math.round(Math.max(0, Math.min(100, startY + ((dy / Math.max(160, r.height)) * 100 / spanY) * 100)));
    }
    item.confirmed = false;
    updatePosStudioUI();
    renderActiveTargetPreview(true);
    markDirtyAfterRender();
  });
  const endDrag = () => { if (dragMode) { dragMode = null; renderBrollList(); renderCardList(); } };
  window.addEventListener('pointerup', endDrag); window.addEventListener('pointercancel', endDrag);
})();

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
      if (selectedLines === 2 && capIdx >= 0) {
        const cap = currentCaptions[capIdx];
        const firstRendered = $('liveOverlay')?.querySelector('[data-widx]')?.dataset?.widx;
        const bdCur = getCapBackdropFx(cap);
        const capWLen = (cap.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean).length;
        const ovrM = (bdCur && bdCur.fxIndices?.length && bdCur.fxIndices.length < capWLen) ? bdCur.fxIndices : null;
        const expectedHtml = PV.buildCaptionHtmlFromData(cap, selectedStyle, PV.STYLE_DEFAULTS[selectedStyle]?.upper ?? true, 2, t, ovrM);
        const mTmp = expectedHtml.match(/data-widx="(\d+)"/);
        if (mTmp && firstRendered != null && mTmp[1] !== firstRendered) {
          syncOverlay(true);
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
  if (currentStep >= 2 && (!activePosTarget || getPosItemByTarget(activePosTarget)?.confirmed)) {
    const matchWindow = (arr) => arr.findIndex((it) => {
      if (!it.confirmed && it.type !== 'split-composition') return false;
      const s = parseFloat(it.start); if (isNaN(s)) return false;
      const e = isNaN(parseFloat(it.end)) ? s + 3.5 : parseFloat(it.end);
      return t >= s && t <= e;
    });
    const ci = matchWindow(selectedCompositions);
    const bi = matchWindow(selectedBrolls);
    const ki = matchWindow(selectedCards);
    if (ci >= 0) { if (activePreviewCompIdx !== ci) previewCompositionInStage(ci, false); }
    else if (bi >= 0) { if (activePreviewBrollIdx !== bi) previewBrollInStage(bi, false); }
    else if (ki >= 0) { if (activePreviewCardIdx !== ki) previewCardInStage(ki, false); }
    else if (
      (selectedCompositions.some((c) => c.start !== '') && activePreviewCompIdx >= 0) ||
      (selectedBrolls.some((b) => b.start !== '') && activePreviewBrollIdx >= 0) ||
      (selectedCards.some((k) => k.start !== '') && activePreviewCardIdx >= 0)
    ) clearMediaPreview();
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
  if (ttl) ttl.textContent = `Vídeos na sequência (${selectedFiles.length})`;
  const totalMB = selectedFiles.reduce((acc, it) => acc + it.sizeMB, 0);
  if ($('uploadTitle')) {
    $('uploadTitle').textContent = selectedFiles.length === 1
      ? selectedFiles[0].name
      : `${selectedFiles.length} vídeos selecionados`;
  }
  if ($('uploadSub')) {
    $('uploadSub').textContent = `${totalMB.toFixed(1)} MB · Clique em ＋ Adicionar para incluir mais takes`;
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
        vid.play().then(() => setTimeout(() => { vid.pause(); vid.muted = false; vid.currentTime = 0.001; refreshFaceZone(); }, 110)).catch(() => { vid.muted = false; });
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
  const tooBig = valid.find((f) => (f.size || 0) > 550 * 1024 * 1024);
  if (tooBig) {
    $('errorMsg').textContent = `O arquivo "${tooBig.name}" excede o limite de 550 MB.`;
    $('errorMsg').hidden = false;
    return;
  }
  $('errorMsg').hidden = true;
  if (!append) selectedFiles = [];

  for (const f of valid) {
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
  flowStage = 'transcribe'; activePreviewCaptionIdx = -1; fxPickedTarget = null; brollPickedMoment = null; pendingCardBrollIdx = -1;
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
$('step1NextBtn')?.addEventListener('click', () => { if (selectedFiles.length) goToStep(2); });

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
  let suggestedHighlights = 0, suggestedCines = 0, suggestedBrolls = 0;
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
    let topIndices = [];
    if (n === 2 && toks.join(' ').length <= 16 && !/[.!?,;]$/.test(toks[0])) {
      topIndices = [0, 1];
    } else {
      topIndices = scored.filter((x) => x.sc >= 3.5).slice(0, 1).map((x) => x.i);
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
    }
    const prevEnd = idx > 0 ? Number(caps[idx - 1].e || 0) : 0;
    const pauseGap = idx > 0 ? Math.max(0, Number(cap.s || 0) - prevEnd) : 0;
    const isStrongMoment = (idx % 4 === 1 && toks.length >= 3);
    const suggestBroll = (pauseGap >= 0.6 || toks.length >= 7) && (idx % 3 === 2);
    cap._analysis = {
      keyIndices: topIndices,
      suggestCine: isStrongMoment,
      suggestBroll,
      pauseGap: Number(pauseGap.toFixed(1)),
    };
    if (topIndices.length) suggestedHighlights++;
    if (isStrongMoment) suggestedCines++;
    if (suggestBroll) suggestedBrolls++;

    if (autoApply) {
      cap.main_indices = [...topIndices];
      cap.main_idx = topIndices[0] ?? 0;
      delete cap.cine_indices;
    }
  });
  return { total: caps.length, suggestedHighlights, suggestedCines, suggestedBrolls };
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
      if ($('reviewCard')) $('reviewCard').hidden = false;
      flowStage = 'render';
      if ($('transcribeBtn')) { $('transcribeBtn').disabled = false; $('transcribeBtn').textContent = '🔄 Reprocessar Transcrição'; }
      if ($('generateBtn')) { $('generateBtn').textContent = '🚀 Gerar Vídeo Pronto →'; $('generateBtn').disabled = false; }
      goToStep(3);
      resumedFromServer = true;
      try { analyzeCaptionsSmart(freshCaps, true); renderCaptionEditor(freshCaps); } catch {}
      flash('Sessão recuperada: suas legendas voltaram e o vídeo está no servidor — pode gerar normalmente.');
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
    ...currentCaptions.map((c) => Number(c.e || 0)),
    ...currentTakeRanges.map((t) => Number(t.e || 0)),
    ...selectedBrolls.map((b) => Number(b.end || 0)),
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

  // Faixa 1: Blocos de Fala / Legenda
  const rCap = document.createElement('div'); rCap.className = 'stl-row';
  currentCaptions.forEach((cap, idx) => {
    if (cap.cut) return;
    const b = document.createElement('div');
    b.className = 'stl-block' + (activePreviewCaptionIdx === idx ? ' is-active' : '');
    const left = pct(cap.s), width = Math.max(3, pct(cap.e) - left);
    b.style.left = left.toFixed(2) + '%'; b.style.width = width.toFixed(2) + '%';
    b.textContent = `${idx + 1}. ${(cap.text || '').slice(0, 14)}`;
    b.title = `${fmtMMSS(cap.s)}–${fmtMMSS(cap.e)}: ${cap.text}`;
    b.addEventListener('click', () => focusCaptionCard(idx, true));
    rCap.append(b);
  });
  tracks.append(rCap);

  // Faixa 2: Efeitos Gráficos
  const fxCaps = currentCaptions.map((c, idx) => ({ c, idx })).filter(({ c }) => (c.effects && c.effects.length) || (c.graphic_fx && c.graphic_fx !== 'none'));
  if (fxCaps.length) {
    const rFx = document.createElement('div'); rFx.className = 'stl-row';
    fxCaps.forEach(({ c, idx }) => {
      const b = document.createElement('div'); b.className = 'stl-block is-fx';
      const left = pct(c.s), width = Math.max(3, pct(c.e) - left);
      b.style.left = left.toFixed(2) + '%'; b.style.width = width.toFixed(2) + '%';
      b.textContent = (c.effects && c.effects.length) ? c.effects.map((e) => e.fx).join(', ') : c.graphic_fx;
      b.addEventListener('click', () => focusCaptionCard(idx, true));
      rFx.append(b);
    });
    tracks.append(rFx);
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

function renderCaptionEditor(captions) {
  currentCaptions = (captions || []).map((c) => ({ ...c }));
  const stats = analyzeCaptionsSmart(currentCaptions, false);
  if ($('reviewAnalysisSummary')) {
    $('reviewAnalysisSummary').textContent = `${stats.total} blocos · ${stats.suggestedHighlights} destaques · ${stats.suggestedCines} sugestões de holofote`;
  }
  const list = $('captionEditorList'); list.replaceChildren();

  currentCaptions.forEach((cap, idx) => {
    const row = document.createElement('div');
    row.className = 'cap-edit-row' + (activePreviewCaptionIdx === idx ? ' is-active-card' : '') + (cap.cut ? ' is-cut' : '');

    const topBar = document.createElement('div'); topBar.className = 'cap-edit-top';
    const playBtn = document.createElement('button'); playBtn.type = 'button'; playBtn.className = 'cap-edit-play'; playBtn.textContent = '▶';
    playBtn.title = 'Reproduzir trecho';
    playBtn.addEventListener('click', () => focusCaptionCard(idx, true));

    const rewindBtn = document.createElement('button'); rewindBtn.type = 'button'; rewindBtn.className = 'mini-pill-btn'; rewindBtn.textContent = '⏮';
    rewindBtn.title = 'Voltar ao início do bloco';
    rewindBtn.addEventListener('click', () => focusCaptionCard(idx, false));

    const tm = document.createElement('span'); tm.className = 'cap-edit-time';
    tm.textContent = `${fmtMMSS(cap.s)}–${fmtMMSS(cap.e)}`;

    const inp = document.createElement('input'); inp.type = 'text'; inp.className = 'cap-edit-input'; inp.value = cap.text || '';

    const cutBtn = document.createElement('button'); cutBtn.type = 'button'; cutBtn.className = 'cap-edit-cut'; cutBtn.textContent = cap.cut ? 'Voltar' : '✂️';
    cutBtn.addEventListener('click', () => {
      currentCaptions[idx].cut = !currentCaptions[idx].cut; row.classList.toggle('is-cut', !!currentCaptions[idx].cut);
      cutBtn.textContent = currentCaptions[idx].cut ? 'Voltar' : '✂️';
      renderSyncTimeline(); markDirtyAfterRender();
    });

    topBar.append(playBtn, rewindBtn, tm, inp, cutBtn);

    const chipsBox = document.createElement('div'); chipsBox.className = 'cap-word-chips';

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

    row.append(topBar, chipsBox);
    list.append(row);
  });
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
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        const pct = Math.min(25, Math.max(5, Math.round((e.loaded / e.total) * 25)));
        $('progressText').textContent = list.length > 1
          ? `Enviando ${list.length} vídeos… (${Math.round((e.loaded / e.total) * 100)}%)`
          : `Enviando vídeo… (${Math.round((e.loaded / e.total) * 100)}%)`;
        $('progressPct').textContent = pct + '%'; $('progressFill').style.width = pct + '%';
      }
    };
    xhr.onload = () => {
      try { const d = JSON.parse(xhr.responseText || '{}'); if (xhr.status >= 200 && xhr.status < 300 && !d.error) resolve(d); else reject(new Error(d.error || 'Erro no upload.')); }
      catch { reject(new Error(`Resposta inválida (${xhr.status}).`)); }
    };
    xhr.onerror = () => reject(new Error('Falha de rede.'));
    const fd = new FormData();
    list.forEach((file, idx) => fd.append('video', file, file.name || `video_${idx + 1}.mp4`));
    xhr.send(fd);
  });
}

function buildRenderPayload() {
  return {
    job_id: currentJobId, captions: currentCaptions, style: selectedStyle,
    accent_color: $('customColorToggle')?.checked ? $('accentColor').value : '',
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
    compositions: [],
    brolls: [],
    cards: [],
    resolution: selectedResolution,
  };
}

async function pollRenderCompletion() {
  saveSessionJob();
  while (true) {
    await new Promise((r) => setTimeout(r, 1400));
    const st = await safeJson(await fetch('/api/jobs/' + currentJobId));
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
      clearBackdropClasses($('liveOverlay'));
      clearVideoVfxClasses();
      $('downloadMp4').href = st.video_url + '?dl=1'; $('downloadMp4').download = `eu-edito-${currentJobId || 'pronto'}.mp4`;
      $('downloadSrt').href = st.srt_url; $('downloadSrt').download = `eu-edito-${currentJobId || 'pronto'}.srt`;
      $('shareBtn').hidden = !(navigator.share || /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || ''));
      $('transcriptText').textContent = st.transcript || '';
      $('statsRow').innerHTML = `<div class="stat-pill"><strong>${st.stats.resolution}</strong><small>Qualidade</small></div><div class="stat-pill"><strong>${st.stats.duration}s</strong><small>Duração</small></div><div class="stat-pill"><strong>${st.stats.removed_seconds}s</strong><small>Cortados</small></div>`;
      if ($('expiryNote')) $('expiryNote').textContent = st.expires_at ? `⏳ Este vídeo fica disponível até às ${new Date(st.expires_at * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })} — baixe agora pra não perder.` : '';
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
    autoPendingPreset = chosenPreset || null;
    autoReviewPending = true;
    if (chosenPreset) {
      applyPresetObj(chosenPreset);
    } else {
      selectedStyle = 'highlight-words';
      selectedLines = 2;
      selectedFinish = 'balanced';
      if ($('accentColor')) $('accentColor').value = '#FACC15';
      if ($('customColorToggle')) $('customColorToggle').checked = true;
      if ($('posY')) $('posY').value = String(PV.STYLE_DEFAULTS['highlight-words']?.posY ?? 74);
      $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
      $('linesGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', Number(b.dataset.lines || 3) === selectedLines));
      syncOverlay(true);
    }
    $('progressText').textContent = chosenPreset
      ? `🤖 Modo Automático ("${chosenPreset.name}"): enviando vídeo…`
      : '🤖 Modo Automático: enviando vídeo…';
    $('progressPct').textContent = '5%'; $('progressFill').style.width = '5%';
    const up = await uploadWithProgress(selectedFiles.length ? selectedFiles : [selectedFile]); currentJobId = up.job_id;
    currentTakeRanges = up.take_ranges || [];
    if (up.source_url && selectedFiles.length > 1 && $('previewVideo')) {
      $('previewVideo').src = up.source_url; $('previewVideo').load();
    }
    const tr = await safeJson(await fetch('/api/transcribe', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: currentJobId, cuts: $('cutsToggle')?.checked ?? true, rhythm: selectedRhythm || 'natural' }),
    }));
    if (tr.error) throw new Error(tr.error);
    while (true) {
      await new Promise((r) => setTimeout(r, 1200));
      const st = await safeJson(await fetch('/api/jobs/' + currentJobId));
      $('progressText').textContent = st.message || 'Analisando falas…'; $('progressPct').textContent = (st.progress || 0) + '%'; $('progressFill').style.width = (st.progress || 0) + '%';
      if (st.status === 'review') {
        const freshCaps = (st.captions || []).map((c) => ({ ...c }));
        if (Array.isArray(st.keep_ranges) && st.keep_ranges.length) currentKeepRanges = st.keep_ranges;
        saveSessionJob();
        analyzeCaptionsSmart(freshCaps, true);
        if (chosenPreset) {
          applyPresetObj(chosenPreset);
        } else if ($('smartHarmonyToggle')?.checked ?? true) {
          const harm = PV.pickSmartHarmonyForCaptions(freshCaps, 'highlight-words');
          if (harm) {
            selectedStyle = harm.style;
            selectedFinish = harm.finish || 'balanced';
            if ($('smallFontSelect')) $('smallFontSelect').value = harm.small;
            if ($('fontSelect')) $('fontSelect').value = harm.main;
            const defHarm = PV.STYLE_DEFAULTS[selectedStyle];
            if (defHarm && $('posY')) $('posY').value = String(defHarm.posY ?? 74);
            const activePill = $('styleGrid')?.querySelector(`.style-pill[data-style="${selectedStyle}"]`);
            if (activePill?.dataset?.cat) {
              document.querySelectorAll('#catTabs .cat-tab').forEach((t) => t.classList.toggle('is-active', t.dataset.cat === activePill.dataset.cat));
              document.querySelectorAll('#styleGrid .style-pill').forEach((sp) => { sp.hidden = (sp.dataset.cat !== activePill.dataset.cat); });
            }
            $('styleGrid')?.querySelectorAll('.style-pill').forEach((b) => b.classList.toggle('is-active', b.dataset.style === selectedStyle));
            $('finishGrid')?.querySelectorAll('.res-pill').forEach((b) => b.classList.toggle('is-active', (b.dataset.finish || 'balanced') === selectedFinish));
          }
        }
        renderCaptionEditor(freshCaps);
        flowStage = 'render';
        videoUnlocked = true;
        $('progressBox').hidden = true;
        $('reviewCard').hidden = false;
        if ($('autoReviewBanner')) $('autoReviewBanner').hidden = false;
        if ($('autoReviewPresetLabel')) {
          $('autoReviewPresetLabel').textContent = chosenPreset
            ? `Estilo "${chosenPreset.name}" aplicado! Confira ou edite a transcrição abaixo e confirme para gerar.`
            : 'Combinação automática aplicada! Confira ou edite a transcrição abaixo e confirme para gerar.';
        }
        if ($('transcribeBtn')) { $('transcribeBtn').disabled = false; $('transcribeBtn').textContent = '🔄 Reprocessar Transcrição'; }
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
    $('progressBox').hidden = true; $('errorMsg').textContent = err?.message || 'Falha no processamento.'; $('errorMsg').hidden = false;
  }
}

$('autoModeBtn')?.addEventListener('click', () => {
  if (!selectedFile) { flash('Selecione um vídeo primeiro!'); return; }
  const presets = loadSavedPresets();
  if (presets.length === 0) {
    runOneClickPipeline(null);
  } else if (presets.length === 1) {
    flash(`🤖 Usando seu estilo "${presets[0].name}"!`);
    runOneClickPipeline(presets[0]);
  } else {
    openAutoPresetModal(presets);
  }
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
      body: JSON.stringify({ job_id: currentJobId, cuts: $('cutsToggle').checked, rhythm: selectedRhythm }),
    }));
    if (tr.error) throw new Error(tr.error);
    while (true) {
      await new Promise((r) => setTimeout(r, 1200));
      const st = await safeJson(await fetch('/api/jobs/' + currentJobId));
      $('progressText').textContent = st.message || 'Transcrevendo…'; $('progressPct').textContent = (st.progress || 0) + '%'; $('progressFill').style.width = (st.progress || 0) + '%';
      if (st.status === 'review') {
        const freshCaps = (st.captions || []).map((c) => ({ ...c }));
        if (Array.isArray(st.keep_ranges) && st.keep_ranges.length) currentKeepRanges = st.keep_ranges;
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
  const idx = activePreviewCaptionIdx >= 0 && activePreviewCaptionIdx < currentCaptions.length ? activePreviewCaptionIdx : 0;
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
  const cap = (fxSel && currentCaptions[fxSel.cardIdx]) ? currentCaptions[fxSel.cardIdx] : null;
  const upper = PV.STYLE_DEFAULTS[selectedStyle]?.upper ?? true;
  const accentCol = $('customColorToggle')?.checked ? $('accentColor').value : (PV.STYLE_DEFAULTS[selectedStyle]?.accent || '#FACC15');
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
    if (stg) stg.classList.add('is-backdrop-stage', isFlipWhite ? bSpec.flipCls : bSpec.cls);
    const chosenAcc = $('gfxColor')?.value || '';
    const effAcc = isFlipWhite ? bSpec.flipAcc : ((chosenAcc && draftFx !== 'contrast-flash') ? chosenAcc : bSpec.acc);
    mini.classList.add('is-backdrop-fx');
    if (isFlipWhite ? bSpec.flipLightBg : bSpec.lightBg) mini.classList.add('is-bfx-light');
    if (bSpec.wordLine) mini.classList.add('is-bfx-wordline');
    mini.style.setProperty('--bfx-fg', isFlipWhite ? bSpec.flipFg : bSpec.fg);
    mini.style.setProperty('--bfx-acc', effAcc);
    mini.style.setProperty('--bfx-sfont', bSpec.sFont);
    mini.style.setProperty('--bfx-mfont', bSpec.mFont);
    mini.style.setProperty('--bfx-mstyle', bSpec.mStyle || 'normal');
    mini.style.setProperty('--bfx-sshad', bSpec.sShad || '0 2px 8px rgba(0,0,0,0.45)');
    mini.style.setProperty('--bfx-mshad', isFlipWhite ? bSpec.flipGlow : bSpec.glow);
  }
  if ($('customColorToggle')?.checked) mini.style.setProperty('--accent', $('accentColor').value);
  else mini.style.removeProperty('--accent');
  mini.style.setProperty('--text-col', $('textColor')?.value || '#FFFFFF');

  const capWordsLen = (cap?.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean).length;
  const ovrMain = (bSpec && fxSel?.wordIndices?.length && fxSel.wordIndices.length < capWordsLen) ? fxSel.wordIndices : null;
  if (cap) {
    mini.innerHTML = PV.buildCaptionHtmlFromData(cap, selectedStyle, upper, selectedLines, null, ovrMain);
  } else {
    mini.innerHTML = PV.EXAMPLES[selectedStyle] || PV.EXAMPLES.classic;
  }
  if (bSpec && typeof PV.animateBackdropStage === 'function') {
    PV.animateBackdropStage(mini, bSpec.anim || 'elastic-pop', cap, Number($('animDur')?.value || 0.34));
  } else {
    const gfxCfg = readGfxConfig();
    const w0 = fxSel?.wordIndices?.[0];
    const targetNode = (w0 != null ? mini.querySelector(`[data-widx="${w0}"]`) : null) || mini.querySelector('strong') || mini.querySelector('small');
    if (targetNode && draftFx && draftFx !== 'none') {
      PV.injectGraphicEffect(targetNode, draftFx, gfxCfg, gfxCfg.color || accentCol);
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

function syncBrollMomentUI() {
  const tm = $('brollMomentTime'), txt = $('brollMomentText');
  if (!tm || !txt) return;
  if (!currentCaptions.length) {
    tm.textContent = 'Automático';
    txt.textContent = 'Transcreva o vídeo na Etapa 2 para escolher o momento exato pela fala.';
    if ($('brollTranscriptList')) $('brollTranscriptList').hidden = true;
    return;
  }
  if (brollPickedMoment) {
    tm.textContent = `${brollPickedMoment.start.toFixed(1)}s – ${brollPickedMoment.end.toFixed(1)}s`;
    txt.textContent = `Trecho selecionado (Bloco ${brollPickedMoment.cardIdx + 1}): "${brollPickedMoment.text}"`;
  } else {
    tm.textContent = 'Toque abaixo';
    txt.textContent = 'Selecione palavras ou um bloco da transcrição para definir onde o B-roll entra.';
  }
  renderTranscriptPicker('brollTranscriptList', 'broll');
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
  el.innerHTML = `🎬 Vídeos: <b>${selectedFiles.length || (selectedFile ? 1 : 0) || (resumedFromServer ? 1 : 0)}</b> · 📝 Blocos de legenda: <b>${currentCaptions.length || 'Automático'}</b> · ✨ Efeitos aplicados: <b>${fxCount}</b>`;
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
  e.preventDefault();
  if (!lastVideoUrl) return;
  if (isMobileOrStandalonePWA()) {
    // Abre modal in-app com X Voltar ANTES de acionar compartilhamento nativo, evitando tela branca presa em PWA
    openPwaSaveModal();
    await handleShareOrSaveVideo();
    return;
  }
  try {
    const { blob } = await ensureCachedVideoFile();
    triggerSafeBlobDownload(blob, `eu-edito-${currentJobId || 'pronto'}.mp4`);
  } catch {
    openPwaSaveModal();
  }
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
$('newVideoBtn')?.addEventListener('click', () => window.location.reload());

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
  selectedStyle = p.style || 'classic';
  selectedFinish = p.finish || 'balanced';
  selectedLines = Number(p.lines || 2);
  selectedAlign = p.align || 'center';
  selectedColorFilter = p.color_filter || 'none';
  if ($('customColorToggle')) $('customColorToggle').checked = !!p.custom_color;
  if ($('accentColor')) {
    if (p.accent_color) $('accentColor').value = p.accent_color;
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
      accentColor: $('gfxColor')?.value || bMap[draftFx].acc || '',
    };
  }
  if (!cap) return null;
  const saved = (cap.effects || []).find((ef) => bMap[ef.fx]);
  if (saved) {
    return {
      fx: saved.fx,
      fxIndices: saved.fx_indices || [],
      accentColor: saved.accent_color || saved.gfx_cfg?.color || bMap[saved.fx].acc || '',
    };
  }
  if (cap.graphic_fx && bMap[cap.graphic_fx]) {
    return { fx: cap.graphic_fx, fxIndices: cap.fx_indices || [], accentColor: cap.accent_color || '' };
  }
  if (selectedStyle === 'editorial-motion' || cap.style_id === 'editorial-motion') {
    if (cap.auto_contrast_cut) return { fx: 'contrast-flash', fxIndices: [], accentColor: '' };
    if (cap.auto_blur_focus) {
      // Owner (2026-12-04): blur/spotlight scene FX removed — no auto assignment.
      return null;
    }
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

function _applyBackdropDom(bg, ov, bSpec, useWhitePhase, accentOvr) {
  clearBackdropClasses(bg);
  clearBackdropClasses(ov);
  clearVideoVfxClasses();
  const phaseCls = (useWhitePhase && bSpec.flipCls) ? bSpec.flipCls : bSpec.cls;
  bg.hidden = false;
  bg.classList.add('is-backdrop-fx', phaseCls);
  if (bSpec.vidCls && $('previewVideo')) $('previewVideo').classList.add(bSpec.vidCls);
  ov.classList.add('is-backdrop-fx');
  if (bSpec.vidOverlay) ov.classList.add('is-bfx-video');
  if (useWhitePhase ? bSpec.flipLightBg : bSpec.lightBg) ov.classList.add('is-bfx-light');
  if (bSpec.wordLine) ov.classList.add('is-bfx-wordline');
  if (!bSpec.vidOverlay) ov.style.right = 'auto';
  ov.style.transformOrigin = 'center center';
  const accVal = useWhitePhase ? bSpec.flipAcc : (accentOvr || bSpec.acc);
  ov.style.setProperty('--bfx-fg', useWhitePhase ? bSpec.flipFg : bSpec.fg);
  ov.style.setProperty('--bfx-acc', accVal);
  ov.style.setProperty('--bfx-sfont', bSpec.sFont);
  ov.style.setProperty('--bfx-mfont', bSpec.mFont);
  ov.style.setProperty('--bfx-mstyle', bSpec.mStyle || 'normal');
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
  const useWhite = Boolean(bSpec.flipCls && t != null && cap && t >= getContrastSplitTime(cap));
  const accOvr = (info.fx !== 'contrast-flash' && info.accentColor) ? info.accentColor : '';
  _applyBackdropDom(bg, ov, bSpec, useWhite, accOvr);

  // When previewing Clímax P&B while paused via click/replay, animate Black -> White flip live once!
  if (triggerPausedFlip && bSpec.flipCls && !useWhite) {
    _contrastDemoTimer = setTimeout(() => {
      _contrastDemoTimer = null;
      if ($('previewVideo')?.paused !== false) {
        const curInfo = getCapBackdropFx(cap);
        if (curInfo && curInfo.fx === 'contrast-flash' && !ov.hidden) {
          _applyBackdropDom(bg, ov, bSpec, true, '');
          if (typeof PV.animateBackdropStage === 'function') {
            PV.animateBackdropStage(ov, 'elastic-pop', cap, Number($('animDur')?.value || 0.34));
          }
        }
      }
    }, 780);
  }
}
const syncContrastOverlayPhase = syncBackdropOverlayPhase;

renderPresetsUI();
syncVideoFilterClasses();
syncOverlay(false);
goToStep(1);
tryResumeSavedJob();
