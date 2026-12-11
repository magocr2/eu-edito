/**
 * Eu Edito — Synchronized Live Visual Library Preview, Vector SVG Effects & Cinematic Highlight Engine
 * Matches backend/library_catalog.py, backend/compositor.py & backend/processor.py 1-to-1.
 */
(function (global) {
  const EXAMPLES = {
    'frosted-glass': '<small>design limpo em</small><strong>vidro puro</strong>',
    'titanium-pro': '<small>cada detalhe</small><strong>extraordinário</strong>',
    'apple-glass': '<small>design limpo em</small><strong>vidro puro</strong>',
    'apple-keynote': '<small>cada detalhe</small><strong>extraordinário</strong>',
    'classic': '<small>só que eu</small><strong>FARIA DIFERENTE</strong>',
    'clean-9': '<small>leitura limpa e</small><strong>fluida</strong>',
    'clean-10': '<small>se eu fosse</small><strong>começar</strong>',
    'clean-11': '<small>elegância e</small><strong>sofisticação</strong>',
    'clean-15': '<small>uma forma de</small><strong>imaginar</strong>',
    'clean-lavish': '<small>toda essa</small><strong>CAMPANHA</strong>',
    'clean': '<small>nova composição</small><strong>seguidores</strong>',
    'editorial-noir': '<small>narrativa de</small><strong>cinema puro</strong>',
    'big-word': '<small>o segredo que muda</small><strong>TUDO</strong><small>na edição</small>',
    'editorial-serif': '<small>deixar cada vídeo</small><strong>PERFEITO</strong><small>acima do rosto</small>',
    'layered-type': '<small>quase todos</small><strong>COMPARAM</strong><small>apenas o preço</small>',
    'pink-highlight': '<small>mas a</small><strong>verdade</strong><small>não é essa</small>',
    'editorial-motion': '<small>primeiro se torne</small><strong>mais valioso.</strong>',
    'clean-dynamic': '<small>explicação clara e</small><strong>direta</strong><small>na tela</small>',
    'clean-12': '<small>mais ritmo</small><strong>EM MOVIMENTO</strong>',
    'clean-13': '<small>eles deslizam</small><strong>POR CURIOSIDADE</strong>',
    'studio-pill-mono': '<small>novo padrão</small><strong>STUDIO PRO</strong>',
    'highlight-words': '<small>só que eu</small><strong>FARIA DIFERENTE</strong><small>agora mesmo</small>',
    'model-07': '<small>disputar toda</small><strong>ATENÇÃO</strong>',
    'clean-14': '<small>quando você</small><strong>comemorou</strong>',
    'thin-cursive': '<small>detalhes em</small><strong>harmonia</strong>',
    'thin-vibes': '<small>um toque</small><strong>especial</strong>',
    'thin-alex': '<small>escreva sua</small><strong>história</strong>',
    'paris-editorial': '<small>um momento</small><strong>único</strong>',
    'script-pop': '<small>resultado bem</small><strong>incrível</strong>',
    'caveat-casual': '<small>anota agora</small><strong>esse segredo</strong>',
    'instrument-chic': '<small>uma estética</small><strong>refinada</strong>',
    'playfair-lux': '<small>o poder da</small><strong>decisão</strong>',
    'anton-impact': '<small>isolar todo</small><strong>IMPACTO</strong>',
    'oswald-clean': '<small>foco total no</small><strong>RESULTADO</strong>',
  };

  function ensureNonWhiteAccent(hex, fallback = '#FACC15') {
    const fb = /^#[0-9A-Fa-f]{6}$/.test(String(fallback || '').trim()) ? String(fallback).trim().toUpperCase() : '#FACC15';
    let raw = String(hex || '').trim().replace(/^#/, '');
    if (raw.length === 3) raw = raw.split('').map((c) => c + c).join('');
    if (!/^[0-9A-Fa-f]{6}$/.test(raw)) return fb;
    const r = parseInt(raw.slice(0, 2), 16), g = parseInt(raw.slice(2, 4), 16), b = parseInt(raw.slice(4, 6), 16);
    if (Math.min(r, g, b) >= 198 && (Math.max(r, g, b) - Math.min(r, g, b)) <= 36) return fb;
    return '#' + raw.toUpperCase();
  }

  const STYLE_DEFAULTS = {
    'frosted-glass': { fx: 'none', animIn: 'blur-fade', accent: '#FACC15', textCol: '#FFFFFF', finish: 'glass', posY: 74, upper: false },
    'titanium-pro': { fx: 'none', animIn: 'scale-in', accent: '#38BDF8', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'apple-glass': { fx: 'none', animIn: 'blur-fade', accent: '#FACC15', textCol: '#FFFFFF', finish: 'glass', posY: 74, upper: false },
    'apple-keynote': { fx: 'none', animIn: 'scale-in', accent: '#38BDF8', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'classic': { fx: 'none', animIn: 'slide-up', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: true },
    'clean-9': { fx: 'none', animIn: 'fade-in', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'clean-10': { fx: 'none', animIn: 'slide-up', accent: '#38BDF8', textCol: '#F5F5F7', finish: 'balanced', posY: 76, upper: false, defaultLines: 1 },
    'clean-11': { fx: 'none', animIn: 'blur-fade', accent: '#34D399', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'clean-15': { fx: 'none', animIn: 'slide-up', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'clean-lavish': { fx: 'none', animIn: 'slide-left', accent: '#FFD66C', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: true },
    'clean': { fx: 'none', animIn: 'slide-left', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'editorial-noir': { fx: 'none', animIn: 'blur-fade', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 72, upper: false },
    'big-word': { fx: 'none', animIn: 'scale-in', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 32, upper: true },
    'editorial-serif': { fx: 'underline', animIn: 'reveal', accent: '#FFD66C', textCol: '#F5F5F7', finish: 'balanced', posY: 24, upper: true },
    'layered-type': { fx: 'none', animIn: 'stagger', accent: '#FFD66C', textCol: '#F5F5F7', finish: 'balanced', posY: 54, upper: true },
    'pink-highlight': { fx: 'pill', animIn: 'slide-right', accent: '#F472B6', textCol: '#F5F5F7', finish: 'balanced', posY: 72, upper: false },
    'editorial-motion': { fx: 'none', animIn: 'blur-fade', accent: '#FACC15', textCol: '#FFFFFF', finish: 'balanced', posY: 56, upper: false, faceTrack: true, autoContrastCut: true, autoBlurFocus: true },
    'clean-dynamic': { fx: 'none', animIn: 'fade-in', accent: '#38BDF8', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'clean-12': { fx: 'none', animIn: 'pop', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: true },
    'clean-13': { fx: 'none', animIn: 'slide-left', accent: '#34D399', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: true },
    'studio-pill-mono': { fx: 'pill', animIn: 'pop', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: true },
    'highlight-words': { fx: 'none', animIn: 'pop', accent: '#FACC15', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: true },
    'model-07': { fx: 'none', animIn: 'pop', accent: '#FFD66C', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: true },
    'clean-14': { fx: 'none', animIn: 'pop', accent: '#FFDFC4', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'thin-cursive': { fx: 'none', animIn: 'fade-in', accent: '#FDE68A', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'thin-vibes': { fx: 'none', animIn: 'fade-in', accent: '#FDE68A', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'thin-alex': { fx: 'none', animIn: 'slide-up', accent: '#A7F3D0', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'paris-editorial': { fx: 'none', animIn: 'fade-in', accent: '#F9A8D4', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'script-pop': { fx: 'none', animIn: 'pop', accent: '#4ADE80', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'caveat-casual': { fx: 'none', animIn: 'pop', accent: '#FACC15', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'instrument-chic': { fx: 'none', animIn: 'slide-up', accent: '#FACC15', textCol: '#F5F5F7', finish: 'balanced', posY: 74, upper: false },
    'playfair-lux': { fx: 'none', animIn: 'scale-in', accent: '#FDE047', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: false },
    'anton-impact': { fx: 'none', animIn: 'pop', accent: '#FACC15', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: true },
    'oswald-clean': { fx: 'none', animIn: 'slide-up', accent: '#38BDF8', textCol: '#FFFFFF', finish: 'balanced', posY: 74, upper: true },
  };

  const BACKDROP_FX = {
    'blur-focus': { cls: 'is-bfx-blur-focus', vidOverlay: true, fg: '#FFFFFF', acc: '#FACC15', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 18px rgba(250,204,21,0.52), 0 2px 10px rgba(0,0,0,0.65)', sShad: '0 2px 8px rgba(0,0,0,0.65)', lightBg: false, wordLine: false, anim: 'blur-pop' },
    'spotlight-dim': { cls: 'is-bfx-spotlight-dim', vidOverlay: true, fg: '#F8FAFC', acc: '#FACC15', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 18px rgba(250,204,21,0.55), 0 2px 10px rgba(0,0,0,0.75)', sShad: '0 2px 8px rgba(0,0,0,0.70)', lightBg: false, wordLine: false, anim: 'blur-pop' },
    'duotone-noir': { cls: 'is-bfx-duotone-noir', vidOverlay: true, vidCls: 'vfx-noir', fg: '#F4F4F5', acc: '#FACC15', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 18px rgba(250,204,21,0.62), 0 2px 10px rgba(0,0,0,0.75)', sShad: '0 2px 8px rgba(0,0,0,0.75)', lightBg: false, wordLine: true, anim: 'elastic-pop' },
    'freeze-zoom': { cls: 'is-bfx-freeze-zoom', vidOverlay: true, vidCls: 'vfx-zoom', fg: '#FFFFFF', acc: '#38BDF8', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 18px rgba(56,189,248,0.60), 0 2px 10px rgba(0,0,0,0.75)', sShad: '0 2px 8px rgba(0,0,0,0.70)', lightBg: false, wordLine: false, anim: 'impact-punch' },
    'glitch-shift': { cls: 'is-bfx-glitch-shift', vidOverlay: true, vidCls: 'vfx-glitch', fg: '#FFFFFF', acc: '#22D3EE', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '-2px 0 rgba(255,40,90,0.75), 2px 0 rgba(34,211,238,0.85), 0 2px 10px rgba(0,0,0,0.8)', sShad: '0 2px 8px rgba(0,0,0,0.78)', lightBg: false, wordLine: false, anim: 'impact-punch' },
    'flash-impact': { cls: 'is-bfx-flash-impact', vidOverlay: true, vidCls: 'vfx-flash', fg: '#FFFFFF', acc: '#FACC15', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 22px rgba(250,204,21,0.65), 0 2px 10px rgba(0,0,0,0.8)', sShad: '0 2px 8px rgba(0,0,0,0.72)', lightBg: false, wordLine: false, anim: 'impact-punch' },
    // Pure Black OR Pure White P&B Scenes (zero mid-phrase cuts — user chooses preference!)
    'contrast-flash': { cls: 'is-bfx-contrast-black', fg: '#D4D4D8', acc: '#FACC15', sFont: "'SwitzerExtraLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 18px rgba(250,204,21,0.48)', sShad: 'none', lightBg: false, wordLine: false, anim: 'elastic-pop' },
    'contrast-white': { cls: 'is-bfx-contrast-white', fg: '#3F3F46', acc: '#09090B', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: 'none', sShad: 'none', lightBg: true, wordLine: false, anim: 'elastic-pop' },
    'obsidian-gold': { cls: 'is-bfx-obsidian-gold', fg: '#F5F3EE', acc: '#FACC15', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 20px rgba(250,204,21,0.60)', sShad: 'none', lightBg: false, wordLine: true, anim: 'elastic-pop' },
    'crimson-alert': { cls: 'is-bfx-crimson-alert', fg: '#FFFFFF', acc: '#FF4D5A', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 20px rgba(255,77,90,0.62)', sShad: 'none', lightBg: false, wordLine: true, anim: 'impact-punch' },
    'emerald-win': { cls: 'is-bfx-emerald-win', fg: '#F3FAF6', acc: '#34D399', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 20px rgba(52,211,153,0.55)', sShad: 'none', lightBg: false, wordLine: true, anim: 'elastic-pop' },
    'sapphire-tech': { cls: 'is-bfx-sapphire-tech', fg: '#F0F7FF', acc: '#38BDF8', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 20px rgba(56,189,248,0.60)', sShad: 'none', lightBg: false, wordLine: true, anim: 'elastic-pop' },
    'violet-dream': { cls: 'is-bfx-violet-dream', fg: '#FAF5FF', acc: '#E879F9', sFont: "'SwitzerLight', sans-serif", mFont: "'SwitzerBold', sans-serif", mStyle: 'normal', glow: '0 0 20px rgba(232,121,249,0.60)', sShad: 'none', lightBg: false, wordLine: true, anim: 'elastic-pop' },
    'editorial-paper': { cls: 'is-bfx-editorial-paper', fg: '#1C1917', acc: '#DC2626', sFont: "'SwitzerLight', sans-serif", mFont: "'AppleGaramondBold', Georgia, serif", mStyle: 'italic', glow: 'none', sShad: 'none', lightBg: true, wordLine: true, anim: 'blur-pop' },
    // 16 Specialist Motion Pro Scenes
    'hf-money-odometer': { hf: true, cls: 'is-bfx-emerald-win', fg: '#F4F4F5', acc: '#22C55E', lightBg: false, anim: 'elastic-pop' },
    'hf-growth-chart': { hf: true, cls: 'is-bfx-emerald-win', fg: '#F4F4F5', acc: '#10B981', lightBg: false, anim: 'elastic-pop' },
    'hf-kpi-ring': { hf: true, cls: 'is-bfx-sapphire-tech', fg: '#F4F4F5', acc: '#38BDF8', lightBg: false, anim: 'elastic-pop' },
    'hf-roi-multiplier': { hf: true, cls: 'is-bfx-obsidian-gold', fg: '#F5F3EE', acc: '#FACC15', lightBg: false, anim: 'elastic-pop' },
    'hf-versus-split': { hf: true, cls: 'is-bfx-contrast-black', fg: '#F4F4F5', acc: '#22C55E', lightBg: false, anim: 'elastic-pop' },
    'hf-myth-truth': { hf: true, cls: 'is-bfx-emerald-win', fg: '#F4F4F5', acc: '#10B981', lightBg: false, anim: 'elastic-pop' },
    'hf-timeline-steps': { hf: true, cls: 'is-bfx-sapphire-tech', fg: '#F0F7FF', acc: '#60A5FA', lightBg: false, anim: 'elastic-pop' },
    'hf-checklist-steps': { hf: true, cls: 'is-bfx-emerald-win', fg: '#F4F4F5', acc: '#22C55E', lightBg: false, anim: 'elastic-pop' },
    'hf-search-spotlight': { hf: true, cls: 'is-bfx-sapphire-tech', fg: '#F0F7FF', acc: '#38BDF8', lightBg: false, anim: 'elastic-pop' },
    'hf-chat-notification': { hf: true, cls: 'is-bfx-violet-dream', fg: '#F8FAFC', acc: '#A78BFA', lightBg: false, anim: 'elastic-pop' },
    'hf-kinetic-shutters': { hf: true, cls: 'is-bfx-contrast-black', fg: '#E5E5EA', acc: '#FFFFFF', lightBg: false, anim: 'elastic-pop' },
    'hf-quote-editorial': { hf: true, cls: 'is-bfx-contrast-black', fg: '#E5E5EA', acc: '#FFFFFF', lightBg: false, anim: 'blur-pop' },
    'hf-editorial-highlight': { hf: true, cls: 'is-bfx-editorial-paper', fg: '#1C1917', acc: '#B45309', lightBg: true, anim: 'blur-pop' },
    'hf-alert-pulse': { hf: true, cls: 'is-bfx-crimson-alert', fg: '#FFF1F2', acc: '#EF4444', lightBg: false, anim: 'impact-punch' },
    'hf-focus-frame': { hf: true, cls: 'is-bfx-contrast-black', fg: '#E5E5EA', acc: '#F5F5F7', lightBg: false, anim: 'elastic-pop' },
    'hf-launchpad-cta': { hf: true, cls: 'is-bfx-emerald-win', fg: '#F4F4F5', acc: '#22C55E', lightBg: false, anim: 'elastic-pop' },
    'hf-stat-pills': { hf: true, cls: 'is-bfx-sapphire-tech', fg: '#F4F4F5', acc: '#38BDF8', lightBg: false, anim: 'elastic-pop' },
    'hf-browser-card': { hf: true, cls: 'is-bfx-sapphire-tech', fg: '#F4F4F5', acc: '#60A5FA', lightBg: false, anim: 'elastic-pop' },
    'hf-social-proof': { hf: true, cls: 'is-bfx-obsidian-gold', fg: '#FFFBEB', acc: '#FACC15', lightBg: false, anim: 'elastic-pop' },
    'hf-breaking-ticker': { hf: true, cls: 'is-bfx-crimson-alert', fg: '#FFFFFF', acc: '#F43F5E', lightBg: false, anim: 'impact-punch' },
    'hf-price-anchor': { hf: true, cls: 'is-bfx-emerald-win', fg: '#F4F4F5', acc: '#10B981', lightBg: false, anim: 'elastic-pop' },
    'hf-audio-wave': { hf: true, cls: 'is-bfx-violet-dream', fg: '#F5F3FF', acc: '#A78BFA', lightBg: false, anim: 'elastic-pop' },
  };

  const FONT_CSS_MAP = {
    'bebas': ["'BebasNeue', sans-serif", 'normal', '400'],
    'coolvetica': ["'Coolvetica', sans-serif", 'normal', '400'],
    'lucette': ["'Lucette', Georgia, serif", 'normal', '400'],
    'creato-bold-italic': ["'CreatoBoldItalic', 'CreatoDisplay', sans-serif", 'italic', '700'],
    'creato-extrabold-italic': ["'CreatoExtraBoldItalic', 'CreatoDisplay', sans-serif", 'italic', '800'],
    'creato-extrabold': ["'CreatoExtraBold', 'CreatoDisplay', sans-serif", 'normal', '800'],
    'apple-garamond': ["'AppleGaramond', Georgia, serif", 'italic', '400'],
    'apple-garamond-bold': ["'AppleGaramondBold', 'AppleGaramond', Georgia, serif", 'italic', '700'],
    'apple-garamond-light': ["'AppleGaramondLight', 'AppleGaramond', Georgia, serif", 'italic', '300'],
    'lavish': ["'Lavish', Georgia, serif", 'normal', '400'],
    'geist': ["'Geist', sans-serif", 'normal', '700'],
    'dm-sans': ["'DMSans', sans-serif", 'normal', '800'],
    'creato-regular': ["'CreatoDisplay', sans-serif", 'normal', '400'],
    'creato-light': ["'CreatoLight', 'CreatoDisplay', sans-serif", 'normal', '300'],
    'creato-medium': ["'CreatoMedium', 'CreatoDisplay', sans-serif", 'normal', '500'],
    'montserrat-thin': ["'MontserratThin', sans-serif", 'normal', '200'],
    'montserrat-light': ["'MontserratLight', sans-serif", 'normal', '300'],
    'montserrat-light-italic': ["'MontserratLightItalic', sans-serif", 'italic', '300'],
    'montserrat-extrabold': ["'MontserratExtraBold', sans-serif", 'normal', '800'],
    'switzer-extralight': ["'SwitzerExtraLight', sans-serif", 'normal', '200'],
    'switzer-light': ["'SwitzerLight', sans-serif", 'normal', '300'],
    'switzer-light-italic': ["'SwitzerLightItalic', sans-serif", 'italic', '300'],
    'switzer-bold': ["'SwitzerBold', sans-serif", 'normal', '700'],
    'switzer-bold-italic': ["'SwitzerBoldItalic', sans-serif", 'italic', '700'],
    'switzer-extrabold': ["'SwitzerExtraBold', sans-serif", 'normal', '800'],
    'poppins-light': ["'PoppinsLight', sans-serif", 'normal', '300'],
    'poppins-extrabold': ["'PoppinsExtraBold', sans-serif", 'normal', '800'],
    'outfit-extralight': ["'OutfitExtraLight', sans-serif", 'normal', '200'],
    'outfit-extrabold': ["'OutfitExtraBold', sans-serif", 'normal', '800'],
    'jakarta-light': ["'JakartaLight', sans-serif", 'normal', '300'],
    'jakarta-extrabold': ["'JakartaExtraBold', sans-serif", 'normal', '800'],
    'cormorant-light-italic': ["'CormorantLightItalic', Georgia, serif", 'italic', '300'],
    'cormorant-semibold-italic': ["'CormorantSemiBoldItalic', Georgia, serif", 'italic', '600'],
    'playfair-italic': ["'PlayfairItalic', Georgia, serif", 'italic', '400'],
    'playfair-bold-italic': ["'PlayfairBoldItalic', Georgia, serif", 'italic', '700'],
    'instrument-regular': ["'InstrumentSerif', Georgia, serif", 'normal', '400'],
    'instrument-serif': ["'InstrumentSerifItalic', Georgia, serif", 'italic', '400'],
    'great-vibes': ["'GreatVibes', cursive", 'normal', '400'],
    'alex-brush': ["'AlexBrush', cursive", 'normal', '400'],
    'allura': ["'Allura', cursive", 'normal', '400'],
    'parisienne': ["'Parisienne', cursive", 'normal', '400'],
    'dancing-script': ["'DancingScript', cursive", 'normal', '700'],
    'caveat': ["'CaveatBold', cursive", 'normal', '700'],
    'anton': ["'Anton', sans-serif", 'normal', '400'],
    'oswald': ["'OswaldBold', sans-serif", 'normal', '700'],
  };

  const HARMONY_PAIRS = [
    { name: 'Vidro Fosco Pro (Switzer)', style: 'frosted-glass', small: 'switzer-light', main: 'switzer-bold', finish: 'glass', tag: 'frosted_glass' },
    { name: 'Titânio & Branco (Switzer ExtraBold)', style: 'titanium-pro', small: 'jakarta-light', main: 'switzer-extrabold', finish: 'balanced', tag: 'auto' },
    { name: 'Cinema Noir & Instrument Serif', style: 'editorial-noir', small: 'switzer-extralight', main: 'instrument-serif', finish: 'balanced', tag: 'short_or_long' },
    { name: 'Cápsula Branca P&B', style: 'studio-pill-mono', small: 'switzer-light', main: 'switzer-extrabold', finish: 'balanced', tag: 'viral' },
    { name: 'Montserrat Fina + Playfair Luxo', style: 'playfair-lux', small: 'montserrat-light', main: 'playfair-bold-italic', finish: 'balanced', tag: 'balanced' },
    { name: 'Outfit Ultrafina + Caligrafia Leve', style: 'thin-vibes', small: 'outfit-extralight', main: 'great-vibes', finish: 'crisp3d', tag: 'short_hl' },
    { name: 'Jakarta Light + Oswald Urbano', style: 'oswald-clean', small: 'jakarta-light', main: 'oswald', finish: 'balanced', tag: 'punch' },
  ];

  function pickSmartHarmonyForCaptions(captions, preferredStyle = '') {
    const caps = captions || [];
    let maxHlLen = 0, avgWords = 4;
    if (caps.length) {
      let totW = 0;
      caps.forEach((c) => {
        const toks = (c.text || '').replace(/[|\n]+/g, ' ').trim().split(/\s+/).filter(Boolean);
        totW += toks.length;
        const mi = Number(c.main_idx ?? 0);
        if (toks[mi] && toks[mi].length > maxHlLen) maxHlLen = toks[mi].length;
      });
      avgWords = totW / caps.length;
    }
    if (preferredStyle && ['thin-vibes', 'thin-cursive', 'thin-alex', 'paris-editorial'].includes(preferredStyle) && maxHlLen >= 10) {
      return HARMONY_PAIRS[2]; // Troca caligrafia muito ornada em palavra longa por serif editorial altamente legível
    }
    if (avgWords <= 3.6 && maxHlLen <= 8) return HARMONY_PAIRS[0];
    if (maxHlLen >= 10) return HARMONY_PAIRS[2];
    return HARMONY_PAIRS[1];
  }

  function keyFramesForAnim(kind, dir, intensity) {
    const k = (kind || 'fade-in').toLowerCase();
    const s = Math.max(0.35, Math.min(1.6, Number(intensity) || 1.0));
    const px = Math.round(24 * s);
    if (k === 'none') return [{ opacity: 1 }, { opacity: 1 }];
    if (dir === 'out') {
      if (k === 'scale-in') return [{ opacity: 1, transform: 'scale(1)' }, { opacity: 0.45, transform: 'scale(0.94)', offset: 0.45 }, { opacity: 0, transform: `scale(${Math.max(0.68, 1 - 0.16 * s).toFixed(2)})` }];
      if (k === 'slide-up') return [{ opacity: 1, transform: 'translateY(0) scale(1)' }, { opacity: 0, transform: `translateY(-${px}px) scale(0.95)` }];
      if (k === 'slide-down') return [{ opacity: 1, transform: 'translateY(0) scale(1)' }, { opacity: 0, transform: `translateY(${px}px) scale(0.95)` }];
      if (k === 'slide-left') return [{ opacity: 1, transform: 'translateX(0)' }, { opacity: 0, transform: `translateX(-${px}px)` }];
      if (k === 'slide-right') return [{ opacity: 1, transform: 'translateX(0)' }, { opacity: 0, transform: `translateX(${px}px)` }];
      if (k === 'reveal') return [{ clipPath: 'inset(0 0% 0 0)', opacity: 1 }, { clipPath: 'inset(0 0 0 100%)', opacity: 0 }];
      return [{ opacity: 1, transform: 'scale(1)' }, { opacity: 0, transform: 'scale(0.96)' }];
    }
    if (k === 'scale-in') return [
      { opacity: 0, transform: `scale(${Math.max(0.62, 1 - 0.24 * s).toFixed(2)}) translateY(5px)` },
      { opacity: 1, transform: `scale(${(1 + 0.03 * s).toFixed(2)}) translateY(0)`, offset: 0.68 },
      { opacity: 1, transform: 'scale(1) translateY(0)' },
    ];
    if (k === 'slide-up') return [
      { opacity: 0, transform: `translateY(${px}px) scale(0.94)` },
      { opacity: 1, transform: 'translateY(-2px) scale(1.01)', offset: 0.72 },
      { opacity: 1, transform: 'translateY(0) scale(1)' },
    ];
    if (k === 'slide-down') return [
      { opacity: 0, transform: `translateY(-${px}px) scale(0.94)` },
      { opacity: 1, transform: 'translateY(2px) scale(1.01)', offset: 0.72 },
      { opacity: 1, transform: 'translateY(0) scale(1)' },
    ];
    if (k === 'slide-left') return [
      { opacity: 0, transform: `translateX(${Math.round(px * 1.25)}px)` },
      { opacity: 1, transform: 'translateX(-2px)', offset: 0.74 },
      { opacity: 1, transform: 'translateX(0)' },
    ];
    if (k === 'slide-right') return [
      { opacity: 0, transform: `translateX(-${Math.round(px * 1.25)}px)` },
      { opacity: 1, transform: 'translateX(2px)', offset: 0.74 },
      { opacity: 1, transform: 'translateX(0)' },
    ];
    if (k === 'pop') return [
      { opacity: 0, transform: `scale(${Math.max(0.58, 1 - 0.26 * s).toFixed(2)})` },
      { opacity: 1, transform: `scale(${(1 + 0.07 * s).toFixed(2)})`, offset: 0.58 },
      { opacity: 1, transform: 'scale(0.985)', offset: 0.82 },
      { opacity: 1, transform: 'scale(1)' },
    ];
    if (k === 'bounce') return [
      { opacity: 0, transform: `scale(${Math.max(0.68, 1 - 0.20 * s).toFixed(2)}) translateY(${Math.round(9 * s)}px)` },
      { opacity: 1, transform: `scale(${(1 + 0.06 * s).toFixed(2)}) translateY(-2px)`, offset: 0.54 },
      { opacity: 1, transform: 'scale(0.985) translateY(0px)', offset: 0.80 },
      { opacity: 1, transform: 'scale(1) translateY(0px)' },
    ];
    if (k === 'reveal') return [{ clipPath: 'inset(0 100% 0 0)', opacity: 0.25, transform: 'translateX(-6px)' }, { clipPath: 'inset(0 0% 0 0)', opacity: 1, transform: 'translateX(0)' }];
    if (k === 'blur-fade') return [{ opacity: 0, filter: 'blur(4px)', transform: 'scale(0.96)' }, { opacity: 1, filter: 'blur(0)', transform: 'scale(1)' }];
    if (k === 'draw') return [{ opacity: 0.15, filter: 'blur(3px)', transform: 'scale(0.96)' }, { opacity: 1, filter: 'blur(0)', transform: 'scale(1)' }];
    if (k === 'stagger') return [
      { opacity: 0, transform: `translateY(${Math.round(px * 0.55)}px) scale(0.92)` },
      { opacity: 1, transform: 'translateY(-1px) scale(1.015)', offset: 0.7 },
      { opacity: 1, transform: 'translateY(0) scale(1)' },
    ];
    return [{ opacity: 0, transform: 'scale(0.97)' }, { opacity: 1, transform: 'scale(1)' }];
  }

  function animateElementInOut(el, animIn, animOut, durSec, intensity, previewExit = false, delayMs = 0) {
    if (!el || typeof el.animate !== 'function') return;
    el.getAnimations?.().forEach((a) => a.cancel());
    if (!previewExit && (animIn === 'none' || !animIn)) return;
    const dMs = Math.max(160, Math.min(680, Math.round((Number(durSec) || 0.34) * 1000)));
    const frames = keyFramesForAnim(animIn, 'in', intensity);
    // Keep opacity visible (>= 0.85) unless user explicitly clicked "Ver Animação" so highlights never look faded/washed out
    if (!previewExit && frames[0] && frames[0].opacity !== undefined) frames[0].opacity = Math.max(0.85, frames[0].opacity);
    const a1 = el.animate(frames, {
      duration: dMs, delay: previewExit ? delayMs : 0, fill: 'both', easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
    });
    if (previewExit && animOut && animOut !== 'none') {
      a1.onfinish = () => {
        setTimeout(() => {
          el.animate(keyFramesForAnim(animOut, 'out', intensity), {
            duration: Math.max(180, Math.round(dMs * 0.85)), fill: 'forwards', easing: 'cubic-bezier(0.4, 0, 1, 1)',
          }).onfinish = () => {
            setTimeout(() => animateElementInOut(el, animIn, animOut, durSec, intensity, false, 0), 180);
          };
        }, 550);
      };
    }
  }

  function triggerCinematicDim(dimEl, spotNodes, cineCfg, durMs = 1100) {
    if (!dimEl) return;
    dimEl.getAnimations?.().forEach((a) => a.cancel());
    const intensity = Math.max(0.15, Math.min(0.80, (Number(cineCfg?.intensity) || 45) / 100));
    const trMs = Math.max(120, Math.min(600, Math.round((Number(cineCfg?.trans_dur) || 0.26) * 1000)));
    const total = Math.max(trMs * 2 + 250, durMs + (Number(cineCfg?.hold_pad) || 0.12) * 1000);
    const inOff = Math.min(0.35, trMs / total);
    const outOff = Math.max(inOff + 0.1, 1 - inOff);
    dimEl.hidden = false;
    dimEl.animate([
      { opacity: 0 },
      { opacity: intensity, offset: inOff },
      { opacity: intensity, offset: outOff },
      { opacity: 0 },
    ], { duration: total, fill: 'forwards', easing: 'ease-in-out' });

    spotNodes.forEach((node) => {
      if (!node) return;
      node.classList.add('is-cine-spot');
      const sc = Math.max(1.0, Math.min(1.45, (Number(cineCfg?.scale) || 116) / 100));
      if (cineCfg?.color) node.style.color = cineCfg.color;
      if (cineCfg?.glow) node.style.textShadow = `0 0 18px ${cineCfg.color || '#ffffff'}, 0 0 30px ${cineCfg.color || '#ffffff'}`;
      node.animate([
        { transform: 'scale(1)' },
        { transform: `scale(${sc.toFixed(2)})`, offset: inOff },
        { transform: `scale(${sc.toFixed(2)})`, offset: outOff },
        { transform: 'scale(1)' },
      ], { duration: total, fill: 'forwards', easing: 'cubic-bezier(.16,1,.3,1)' });
    });
  }

  function animateBackdropStage(rootOv, animKind = 'elastic-pop', cap = null, dSec = 0.34) {
    if (!rootOv) return;
    const durScale = Math.max(0.65, Math.min(1.6, Number(dSec || 0.34) / 0.32));
    const tokens = [...rootOv.querySelectorAll('[data-widx]')];
    const capWords = cap?.words || [];
    const capS = Number(cap?.orig_s ?? cap?.s ?? 0);
    tokens.forEach((node, idx) => {
      node.getAnimations?.().forEach((a) => a.cancel());
      const wi = Number(node.dataset.widx ?? idx);
      const ws = capWords[wi]?.orig_s ?? capWords[wi]?.s;
      const delayMs = (ws != null && capWords.length)
        ? Math.min(900, Math.max(0, Math.round((Number(ws) - capS) * 720)))
        : idx * 95;
      const isHero = node.tagName === 'STRONG';
      if (isHero) {
        let frames;
        if (animKind === 'impact-punch') {
          frames = [
            { opacity: 0, transform: 'scale(1.26)', filter: 'blur(3px)' },
            { opacity: 1, transform: 'scale(0.96)', filter: 'blur(0px)', offset: 0.58 },
            { opacity: 1, transform: 'scale(1)', filter: 'blur(0px)' },
          ];
        } else if (animKind === 'blur-pop') {
          frames = [
            { opacity: 0, transform: 'translateY(6px) scale(0.86)', filter: 'blur(6px)' },
            { opacity: 1, transform: 'translateY(-1px) scale(1.05)', filter: 'blur(0px)', offset: 0.65 },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        } else {
          frames = [
            { opacity: 0, transform: 'translateY(8px) scale(0.76)', filter: 'blur(3px)' },
            { opacity: 1, transform: 'translateY(-2px) scale(1.11)', filter: 'blur(0px)', offset: 0.58 },
            { opacity: 1, transform: 'scale(0.97)', filter: 'blur(0px)', offset: 0.80 },
            { opacity: 1, transform: 'none', filter: 'blur(0px)' },
          ];
        }
        node.animate(frames, {
          duration: Math.round(420 * durScale),
          delay: delayMs,
          fill: 'both',
          easing: 'cubic-bezier(.16,1,.3,1)',
        });
      } else {
        node.animate([
          { opacity: 0, transform: 'translateY(5px) scale(0.94)', filter: 'blur(4px)' },
          { opacity: 1, transform: 'none', filter: 'blur(0px)' },
        ], {
          duration: Math.round(280 * durScale),
          delay: delayMs,
          fill: 'both',
          easing: 'cubic-bezier(.22,1,.36,1)',
        });
      }
    });
  }

  function injectGraphicEffect(mainNode, fxKind, gfxCfg, fallbackAccent) {
    if (!mainNode || !fxKind || fxKind === 'none' || BACKDROP_FX[fxKind]) return;
    const cfg = gfxCfg || {};
    const col = cfg.color || fallbackAccent || '#FACC15';
    const thick = Math.max(1.0, Math.min(6, Number(cfg.thickness) || 2.0));
    const lenPct = Math.max(55, Math.min(140, Number(cfg.length_pct || cfg.size_pct || 100)));
    const durMs = Math.max(220, Math.min(1200, Math.round((Number(cfg.dur) || 0.58) * 1000)));
    const dy = Math.round((Number(cfg.pos_offset_y) || 0) * 0.45);
    const svgNS = 'http://www.w3.org/2000/svg';
    const mkPath = (d, sw, extraDur = 0) => {
      const p = document.createElementNS(svgNS, 'path');
      p.setAttribute('d', d);
      p.setAttribute('pathLength', '100');
      p.style.stroke = col;
      p.style.strokeWidth = String(sw);
      p.style.animationDuration = (durMs + extraDur) + 'ms';
      return p;
    };

    if (fxKind === 'pill' || fxKind === 'bar' || fxKind === 'hand-mark') {
      const hex = String(col || '#FFFFFF').trim().replace('#', '');
      let lum = 1.0;
      if (hex.length === 6) {
        const r = parseInt(hex.slice(0, 2), 16) / 255;
        const g = parseInt(hex.slice(2, 4), 16) / 255;
        const b = parseInt(hex.slice(4, 6), 16) / 255;
        if (Number.isFinite(r) && Number.isFinite(g) && Number.isFinite(b)) {
          lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
        }
      }
      if (lum > 0.68) {
        mainNode.classList.add('is-light-pill');
        mainNode.style.setProperty('color', '#0A0A0C', 'important');
        mainNode.style.setProperty('text-shadow', 'none', 'important');
      } else {
        mainNode.classList.remove('is-light-pill');
        mainNode.style.setProperty('color', '#FFFFFF', 'important');
        mainNode.style.setProperty('text-shadow', '0 1px 4px rgba(0,0,0,0.45)', 'important');
      }
      const bg = document.createElement('span');
      bg.className = 'hl-bar-bg' + (fxKind === 'hand-mark' ? ' is-hand' : '');
      bg.style.background = col;
      bg.style.animationDuration = durMs + 'ms';
      if (dy) bg.style.transform = `translateY(${dy}px)`;
      mainNode.appendChild(bg);
      return;
    }

    if (fxKind === 'underline' || fxKind === 'underline-double' || fxKind === 'underline-glow' || fxKind === 'top-bar-line' || fxKind === 'hand-underline' || fxKind === 'underline-wave') {
      if (fxKind === 'hand-underline' || fxKind === 'underline-wave') {
        const svg = document.createElementNS(svgNS, 'svg');
        svg.setAttribute('class', 'hl-svg-underline');
        svg.setAttribute('viewBox', '0 0 120 14');
        svg.setAttribute('preserveAspectRatio', 'none');
        svg.style.width = lenPct + '%';
        svg.style.left = ((100 - lenPct) / 2) + '%';
        svg.style.bottom = (-6 - dy) + 'px';
        const d = fxKind === 'underline-wave'
          ? 'M 2 7 Q 17 1, 32 7 T 62 7 T 92 7 T 118 7'
          : 'M 2 9 C 35 2, 70 12, 118 5';
        svg.appendChild(mkPath(d, Math.max(1.5, thick * 0.62)));
        mainNode.appendChild(svg);
        return;
      }
      const lineH = Math.max(1.5, Math.min(3.8, Number((thick * 0.55).toFixed(1))));
      const mkLine = (extraBottom) => {
        const ln = document.createElement('span');
        ln.className = 'hl-underline-line' + (fxKind === 'underline-glow' ? ' is-neon-ul' : '');
        ln.style.height = (fxKind === 'underline-glow' ? Math.max(2.4, lineH) : lineH) + 'px';
        ln.style.width = lenPct + '%';
        ln.style.left = ((100 - lenPct) / 2) + '%';
        if (fxKind === 'top-bar-line') ln.style.top = (-4 + dy) + 'px', ln.style.bottom = 'auto';
        else ln.style.bottom = (extraBottom - dy) + 'px';
        ln.style.background = col;
        if (fxKind === 'underline-glow') ln.style.boxShadow = `0 0 10px ${col}, 0 0 4px ${col}`;
        ln.style.transformOrigin = (cfg.direction === 'rtl' ? 'right center' : 'left center');
        ln.style.animationDuration = durMs + 'ms';
        mainNode.appendChild(ln);
      };
      mkLine(-5);
      if (fxKind === 'underline-double') mkLine(-9);
      return;
    }

    if (fxKind === 'strike' || fxKind === 'strike-diag' || fxKind === 'cross-x' || fxKind === 'slash-double') {
      const lineH = Math.max(1.6, Math.min(4.0, Number((thick * 0.68).toFixed(1))));
      const rawTxt = (mainNode.textContent || '').trim();
      const cs = typeof window.getComputedStyle === 'function' ? window.getComputedStyle(mainNode) : null;
      const isUpperNode = (cs && cs.textTransform === 'uppercase') || (Boolean(rawTxt) && rawTxt === rawTxt.toUpperCase() && rawTxt !== rawTxt.toLowerCase());
      const opticalTopPct = isUpperNode ? 52 : 57;
      const addStrike = (clsExtra, topOff = 0, delay = 0) => {
        const ln = document.createElement('span');
        ln.className = 'hl-strike-line' + clsExtra;
        ln.style.top = opticalTopPct + '%';
        ln.style.height = lineH + 'px';
        ln.style.width = lenPct + '%';
        ln.style.left = ((100 - lenPct) / 2) + '%';
        ln.style.marginTop = (dy + topOff) + 'px';
        ln.style.background = col;
        ln.style.animationDuration = durMs + 'ms';
        if (delay) ln.style.animationDelay = delay + 'ms';
        mainNode.appendChild(ln);
      };
      if (fxKind === 'cross-x') {
        addStrike(' is-cross-a', 0, 0);
        addStrike(' is-cross-b', 0, Math.round(durMs * 0.25));
      } else if (fxKind === 'slash-double') {
        addStrike(' is-diagonal', -3, 0);
        addStrike(' is-diagonal', 3, Math.round(durMs * 0.2));
      } else {
        addStrike(fxKind === 'strike-diag' ? ' is-diagonal' : '', 0, 0);
      }
      return;
    }

      if (fxKind === 'circle' || fxKind === 'circle-open' || fxKind === 'circle-ring' || fxKind === 'hand-circle' || fxKind === 'box-draw' || fxKind === 'brackets' || fxKind === 'cam-frame' || fxKind === 'glow-neon') {
      const svg = document.createElementNS(svgNS, 'svg');
      svg.setAttribute('class', 'hl-svg-circle' + (fxKind === 'glow-neon' ? ' is-neon' : ''));
      svg.style.transform = `translateY(${dy}px) scale(${(Math.min(118, lenPct) / 100).toFixed(2)})`;
      svg.setAttribute('viewBox', '0 0 140 56');
      svg.setAttribute('preserveAspectRatio', 'none');
      const sw = Math.max(1.5, thick * 0.65);
      if (fxKind === 'circle-open') {
        svg.appendChild(mkPath('M 22 48 C 3 40, 3 10, 70 4 C 126 3, 137 22, 128 42 C 118 52, 86 52, 62 50', sw));
      } else if (fxKind === 'hand-circle') {
        svg.appendChild(mkPath('M 30 5 C 86 1, 136 8, 135 28 C 134 46, 92 52, 54 50 C 12 49, 2 41, 4 27 C 6 12, 38 3, 80 8', sw));
      } else if (fxKind === 'box-draw' || fxKind === 'glow-neon') {
        const r = document.createElementNS(svgNS, 'rect');
        r.setAttribute('x', '4'); r.setAttribute('y', '4'); r.setAttribute('width', '132'); r.setAttribute('height', '48');
        r.setAttribute('rx', '10'); r.setAttribute('pathLength', '100');
        r.style.stroke = col; r.style.strokeWidth = String(sw);
        if (fxKind === 'glow-neon') r.style.filter = `drop-shadow(0 0 4px ${col})`;
        r.style.animationDuration = durMs + 'ms';
        svg.appendChild(r);
      } else if (fxKind === 'brackets') {
        svg.appendChild(mkPath('M 20 4 L 4 4 L 4 52 L 20 52', sw));
        svg.appendChild(mkPath('M 120 4 L 136 4 L 136 52 L 120 52', sw, 60));
      } else if (fxKind === 'cam-frame') {
        svg.appendChild(mkPath('M 3 18 L 3 3 L 22 3', sw));
        svg.appendChild(mkPath('M 118 3 L 137 3 L 137 18', sw, 30));
        svg.appendChild(mkPath('M 137 38 L 137 53 L 118 53', sw, 60));
        svg.appendChild(mkPath('M 22 53 L 3 53 L 3 38', sw, 90));
      } else {
        // Super-oval curves wide outside all 4 corners so letters inside are never clipped
        svg.appendChild(mkPath('M 70 3 C 122 3, 136 11, 136 28 C 136 45, 122 53, 70 53 C 18 53, 4 45, 4 28 C 4 11, 18 3, 70 3 Z', sw));
        if (fxKind === 'circle-ring') {
          const p2 = mkPath('M 70 1 C 126 1, 139 10, 139 28 C 139 46, 126 55, 70 55 C 14 55, 1 46, 1 28 C 1 10, 14 1, 70 1 Z', Math.max(1.2, sw * 0.65), 140);
          p2.style.opacity = '0.52';
          svg.appendChild(p2);
        }
      }
      mainNode.appendChild(svg);
      return;
    }

    if (fxKind.startsWith('arrow')) {
      const dir = cfg.direction || 'left';
      const svg = document.createElementNS(svgNS, 'svg');
      svg.setAttribute('class', `hl-svg-arrow dir-${dir}`);
      svg.setAttribute('viewBox', '0 0 60 40');
      svg.style.marginTop = dy + 'px';
      const baseTf = dir === 'right' ? 'scaleX(-1) '
        : dir === 'up' ? 'translateX(-50%) rotate(90deg) '
        : dir === 'down' ? 'translateX(-50%) rotate(-90deg) ' : '';
      svg.style.transform = baseTf + `scale(${(lenPct / 100).toFixed(2)})`;
      let d = 'M 3 4 C 12 30, 32 30, 54 29 L 44 22 M 54 29 L 44 36';
      if (fxKind === 'arrow-straight') d = 'M 3 20 L 54 20 L 43 12 M 54 20 L 43 28';
      else if (fxKind === 'arrow-angled') d = 'M 3 4 L 28 28 L 54 28 L 43 20 M 54 28 L 43 36';
      svg.appendChild(mkPath(d, Math.max(1.8, thick * 0.72)));
      mainNode.appendChild(svg);
    }
  }

  const CONNECTORS_PT = new Set([
    'a', 'o', 'e', 'de', 'da', 'do', 'em', 'um', 'uma', 'uns', 'umas',
    'no', 'na', 'nos', 'nas', 'os', 'as', 'ao', 'aos', 'ou', 'se', 'que',
    'por', 'com', 'sem', 'pra', 'pro', 'para', 'dos', 'das', 'num', 'numa',
    'é', 'à', 'às', 'já', 'só', 'eu', 'tu', 'ele', 'ela', 'nós', 'me', 'te',
  ]);

  function isOrphanTokList(toks, hasHl) {
    if (hasHl) return false;
    return toks.length === 1;
  }

  function splitTwoBalancedToks(toks, mLo, mHi) {
    const n = toks.length;
    if (n <= 1) return [toks, []];
    let bestK = Math.max(1, Math.min(n - 1, mHi < n - 1 ? mHi + 1 : mLo));
    let bestCost = 1e9;
    for (let k = 1; k < n; k++) {
      const r1 = toks.slice(0, k), r2 = toks.slice(k);
      const len1 = r1.reduce((s, w) => s + w.length + 1, 0);
      const len2 = r2.reduce((s, w) => s + w.length + 1, 0);
      let cost = Math.abs(len1 - len2);
      const r1Hl = (mLo < k && mHi >= 0);
      const r2Hl = (mHi >= k);
      const isShortConn = (arr) => arr.length === 1 && (arr[0].replace(/[^\p{L}\p{N}]/gu, '').length <= 3 || CONNECTORS_PT.has(arr[0].toLowerCase().replace(/[^\p{L}\p{N}]/gu, '')));
      if (isOrphanTokList(r1, r1Hl)) cost += (isShortConn(r1) ? 900 : 500);
      if (isOrphanTokList(r2, r2Hl)) cost += (isShortConn(r2) ? 900 : 500);
      if (mLo < k && k <= mHi) cost += 300;
      if (k === mLo || k === mHi + 1) cost -= 20;
      if (cost < bestCost) { bestCost = cost; bestK = k; }
    }
    return [toks.slice(0, bestK), toks.slice(bestK)];
  }

  const BARE_CONN_2W = new Set([
    'e', 'ou', 'de', 'do', 'da', 'dos', 'das', 'em', 'no', 'na', 'nos', 'nas',
    'que', 'se', 'por', 'pra', 'para', 'com', 'um', 'uma', 'o', 'a', 'os', 'as', 'ao', 'aos',
  ]);
  const NUM_UNITS_PT = new Set([
    'mil', 'milhão', 'milhao', 'milhões', 'milhoes', 'bilhão', 'bilhao',
    'reais', 'real', 'dólares', 'dolares', 'euros', '%', 'por', 'cento',
    'vezes', 'x', 'r$', 'dias', 'meses', 'anos', 'horas', 'dobro', 'triplo',
  ]);

  function cleanPtTok(w) {
    return String(w || '').toLowerCase().replace(/[^\p{L}\p{N}$%]/gu, '');
  }

  function expandNumericSpanJs(toks, mSet) {
    const n = toks.length;
    if (!mSet.size || n < 2) return new Set(mSet);
    const idxs = [...mSet].filter((i) => i >= 0 && i < n).sort((a, b) => a - b);
    if (!idxs.length) return new Set([n - 1]);
    let lo = idxs[0], hi = idxs[idxs.length - 1];
    const isNum = (t) => /\d/.test(t) || NUM_UNITS_PT.has(cleanPtTok(t));
    let hasNum = false;
    for (let i = lo; i <= hi; i++) if (isNum(toks[i])) hasNum = true;
    if (!hasNum) return new Set(idxs);
    while (lo > 0) {
      if (isNum(toks[lo - 1])) lo--;
      else if (cleanPtTok(toks[lo - 1]) === 'de' && lo > 1 && isNum(toks[lo - 2])) lo -= 2;
      else break;
    }
    while (hi < n - 1) {
      if (isNum(toks[hi + 1])) hi++;
      else if (cleanPtTok(toks[hi + 1]) === 'de' && hi + 2 < n && isNum(toks[hi + 2])) hi += 2;
      else break;
    }
    const out = new Set();
    for (let i = lo; i <= hi; i++) out.add(i);
    return out;
  }

  function normalizeAntiOrphanSpanJs(toks, rawMSet, reqLines) {
    const n = toks.length;
    if (!n) return { lo: 0, hi: 0, mSet: new Set(), inlineSingle: true };
    let mExp = expandNumericSpanJs(toks, rawMSet);
    let valid = [...mExp].filter((i) => i >= 0 && i < n).sort((a, b) => a - b);
    if (!valid.length) valid = [n - 1];
    mExp = new Set(valid);
    if (reqLines === 1 || n === 1) return { lo: valid[0], hi: valid[valid.length - 1], mSet: mExp, inlineSingle: true };
    if (valid.length >= n) return { lo: 0, hi: n - 1, mSet: new Set(toks.map((_, i) => i)), inlineSingle: false };

    let lo = valid[0], hi = valid[valid.length - 1];
    if (hi - lo !== valid.length - 1) {
      // Pick strongest contiguous run
      const runs = [];
      valid.forEach((idx) => {
        if (runs.length && idx === runs[runs.length - 1][runs[runs.length - 1].length - 1] + 1) runs[runs.length - 1].push(idx);
        else runs.push([idx]);
      });
      runs.sort((a, b) => b.reduce((s, k) => s + cleanPtTok(toks[k]).length + 2, 0) - a.reduce((s, k) => s + cleanPtTok(toks[k]).length + 2, 0));
      lo = runs[0][0]; hi = runs[0][runs[0].length - 1];
    }

    if (n === 2) {
      const otherI = (lo === hi) ? (1 - lo) : -1;
      if (otherI >= 0 && BARE_CONN_2W.has(cleanPtTok(toks[otherI]))) {
        return { lo, hi, mSet: new Set([lo]), inlineSingle: true };
      }
      return { lo: 0, hi: 1, mSet: new Set([0, 1]), inlineSingle: false };
    }

    if (n === 3 && lo === 1 && hi === 1) {
      const c0 = cleanPtTok(toks[0]), c2 = cleanPtTok(toks[2]);
      if (!CONNECTORS_PT.has(c2) && c2.length >= c0.length - 1) { lo = 2; hi = 2; }
      else if (!CONNECTORS_PT.has(c0)) { lo = 0; hi = 0; }
      else { lo = 0; hi = 2; }
      const s3 = new Set(); for (let i = lo; i <= hi; i++) s3.add(i);
      return { lo, hi, mSet: s3, inlineSingle: false };
    }

    const nBef = lo, nAft = n - 1 - hi;
    if (nBef === 1 && nAft === 0) {
      if ((hi - lo + 1) >= 3 && !CONNECTORS_PT.has(cleanPtTok(toks[1]))) lo = 2;
      else lo = 0;
    } else if (nAft === 1 && nBef === 0) {
      if ((hi - lo + 1) >= 3 && !CONNECTORS_PT.has(cleanPtTok(toks[n - 2]))) hi = n - 3;
      else hi = n - 1;
    } else {
      if (nBef === 1) lo = 0;
      if ((n - 1 - hi) === 1) hi = n - 1;
    }
    const normSet = new Set();
    for (let i = lo; i <= hi; i++) normSet.add(i);
    return { lo, hi, mSet: normSet, inlineSingle: false };
  }

  function buildCaptionHtmlFromData(cap, fallbackStyle, defaultUpper, lineMode = 3, curTimeSec = null, overrideMainIndices = null, forceBalancedTwo = false) {
    if (!cap || !cap.text) return EXAMPLES[fallbackStyle] || EXAMPLES['frosted-glass'] || EXAMPLES.classic;
    const raw = cap.text.trim();
    const hasOvr = Array.isArray(overrideMainIndices) && overrideMainIndices.length > 0;
    const baseMSet = new Set(hasOvr ? overrideMainIndices : (Array.isArray(cap.main_indices) && cap.main_indices.length ? cap.main_indices : [Number(cap.main_idx ?? 0)]));

    const renderIsolatedSeg = (segToks, segMSet, absOffset, reqLines) => {
      if (!segToks.length) return '';
      const norm = normalizeAntiOrphanSpanJs(segToks, segMSet, reqLines);
      const activeM = norm.mSet;
      const renderTok = (w, localI) => {
        const absI = absOffset + localI;
        const esc = w.replace(/</g, '&lt;').replace(/>/g, '&gt;');
        return activeM.has(localI)
          ? `<strong data-widx="${absI}">${defaultUpper ? esc.toUpperCase() : esc}</strong>`
          : `<small data-widx="${absI}">${esc}</small>`;
      };
      const renderRow = (rowToks, rowLocalStart) => {
        if (!rowToks.length) return '';
        const hasHl = rowToks.some((_, i) => activeM.has(rowLocalStart + i));
        const hasSmall = rowToks.some((_, i) => !activeM.has(rowLocalStart + i));
        const mixCls = (hasHl && hasSmall) ? ' is-mixed-row' : '';
        return `<div class="row-wrap${mixCls}">${rowToks.map((w, i) => renderTok(w, rowLocalStart + i)).join(' ')}</div>`;
      };
      if (reqLines === 1 || norm.inlineSingle) return renderRow(segToks, 0);

      const mLo = norm.lo, mHi = norm.hi;
      const before = segToks.slice(0, mLo), mainW = segToks.slice(mLo, mHi + 1), after = segToks.slice(mHi + 1);
      if (!before.length && !after.length) {
        if (mainW.length >= 4) {
          const kHalf = Math.floor(mainW.length / 2);
          return renderRow(mainW.slice(0, kHalf), 0) + renderRow(mainW.slice(kHalf), kHalf);
        }
        return renderRow(mainW, 0);
      }
      if (before.length && after.length) {
        // Both before.length >= 2 and after.length >= 2 guaranteed by normalizeAntiOrphanSpanJs!
        if (reqLines === 2) {
          const capS = Number(cap.orig_s ?? cap.s ?? 0), capE = Number(cap.orig_e ?? cap.e ?? capS + 1.8);
          if (!forceBalancedTwo && (capE - capS) >= 1.18) {
            const wordsArr = Array.isArray(cap.words) ? cap.words : [];
            const tokSplit = wordsArr[absOffset + mHi];
            const tSplit = Number(tokSplit?.orig_e ?? tokSplit?.e ?? (capS + capE) * 0.5);
            if (curTimeSec != null && curTimeSec > tSplit) {
              const partBM = new Set();
              let bestJ = after.length - 1, bestSc = -1;
              after.forEach((tk, j) => {
                const sc = cleanPtTok(tk).length + ((j === 0 || j === after.length - 1) ? 3 : 0);
                if (sc > bestSc) { bestSc = sc; bestJ = j; }
              });
              partBM.add(bestJ);
              return renderIsolatedSeg(after, partBM, absOffset + mHi + 1, 2);
            }
            return renderRow(before, 0) + renderRow(mainW, mLo);
          }
          // Sub-1.18s or backdrop card: keep highlight row 100% pure (never mix plain words onto highlight row!)
          if (after.length <= before.length) {
            for (let i = mLo; i < segToks.length; i++) activeM.add(i);
            return renderRow(segToks.slice(0, mLo), 0) + renderRow(segToks.slice(mLo), mLo);
          }
          for (let i = 0; i <= mHi; i++) activeM.add(i);
          return renderRow(segToks.slice(0, mHi + 1), 0) + renderRow(segToks.slice(mHi + 1), mHi + 1);
        }
        return renderRow(before, 0) + renderRow(mainW, mLo) + renderRow(after, mHi + 1);
      }
      if (before.length) {
        const befChars = before.join(' ').length;
        if (reqLines >= 3 && before.length >= 4 && befChars >= 20) {
          let bestK = Math.max(2, Math.floor(before.length / 2)), bestPen = 1e9;
          for (let k = 2; k <= before.length - 2; k++) {
            const cL = before.slice(0, k).join(' ').length;
            const cR = before.slice(k).join(' ').length;
            const pen = Math.abs(cL - cR) + (CONNECTORS_PT.has(cleanPtTok(before[k - 1])) ? 8 : 0);
            if (pen < bestPen) { bestPen = pen; bestK = k; }
          }
          return renderRow(before.slice(0, bestK), 0) + renderRow(before.slice(bestK), bestK) + renderRow(mainW, mLo);
        }
        return renderRow(before, 0) + renderRow(mainW, mLo);
      }
      const aftChars = after.join(' ').length;
      if (reqLines >= 3 && after.length >= 4 && aftChars >= 20) {
        let bestK = Math.max(2, Math.floor(after.length / 2)), bestPen = 1e9;
        for (let k = 2; k <= after.length - 2; k++) {
          const cL = after.slice(0, k).join(' ').length;
          const cR = after.slice(k).join(' ').length;
          const pen = Math.abs(cL - cR) + (CONNECTORS_PT.has(cleanPtTok(after[k - 1])) ? 8 : 0);
          if (pen < bestPen) { bestPen = pen; bestK = k; }
        }
        return renderRow(mainW, mLo) + renderRow(after.slice(0, bestK), mHi + 1) + renderRow(after.slice(bestK), mHi + 1 + bestK);
      }
      return renderRow(mainW, mLo) + renderRow(after, mHi + 1);
    };

    if (raw.includes('|') || raw.includes('\n')) {
      let parts = raw.split(/[|\n]+/).map((p) => p.trim().split(/\s+/).filter(Boolean)).filter((p) => p.length);
      const maxParts = forceBalancedTwo ? Math.min(2, Math.max(1, Number(lineMode || 2))) : 3;
      if (parts.length > maxParts) {
        if (maxParts === 1) parts = [parts.flat()];
        else if (maxParts === 2) parts = [parts[0], parts.slice(1).flat()];
        else parts = [parts[0], parts[1], parts.slice(2).flat()];
      }
      let cursor = 0;
      return parts.map((p) => {
        const localM = new Set([...baseMSet].filter((i) => i >= cursor && i < cursor + p.length).map((i) => i - cursor));
        const hasHl = localM.size > 0;
        const hasSmall = localM.size < p.length;
        const mixCls = (hasHl && hasSmall) ? ' is-mixed-row' : '';
        const inner = p.map((w, i) => {
          const absI = cursor + i;
          const esc = w.replace(/</g, '&lt;').replace(/>/g, '&gt;');
          return localM.has(i)
            ? `<strong data-widx="${absI}">${defaultUpper ? esc.toUpperCase() : esc}</strong>`
            : `<small data-widx="${absI}">${esc}</small>`;
        }).join(' ');
        cursor += p.length;
        return `<div class="row-wrap${mixCls}">${inner}</div>`;
      }).join('');
    }

    const toks = raw.split(/\s+/).filter(Boolean);
    if (!toks.length) return EXAMPLES[fallbackStyle] || EXAMPLES['frosted-glass'] || EXAMPLES.classic;
    const req = Math.max(1, Math.min(3, Number(lineMode || 3)));
    return renderIsolatedSeg(toks, baseMSet, 0, req);
  }

  function renderCompositionStage(comp, refs) {
    const { wrap, brollLayer, brollImg, brollVid, splitStage, cardStage } = refs;
    if (!comp || !wrap) return;
    if (brollLayer) brollLayer.hidden = true;
    if (splitStage) splitStage.hidden = true;
    if (cardStage) { cardStage.hidden = true; cardStage.replaceChildren(); }
    wrap.classList.remove('split-top', 'split-bottom');

    const type = (comp.type || 'floating-media').toLowerCase();
    const media = comp.media || [];
    const dur = Number(comp.anim_dur) || 0.34;
    const inten = Number(comp.anim_intensity) || 1.0;

    if (type === 'split-composition' && splitStage) {
      splitStage.hidden = false;
      splitStage.dataset.orient = comp.orientation || 'vertical';
      const ratio = Math.max(30, Math.min(70, Number(comp.split_ratio) || 50));
      splitStage.style.setProperty('--split-a', ratio + '%');
      splitStage.style.setProperty('--split-gap', (Number(comp.gap) ?? 10) + 'px');
      splitStage.style.setProperty('--split-radius', (Number(comp.radius) ?? 18) + 'px');
      splitStage.style.setProperty('--split-accent', comp.accent_color || '#22C55E');
      splitStage.dataset.highlight = comp.highlight_pane || 'a';
      [0, 1].forEach((pi) => {
        const pane = splitStage.querySelector(pi === 0 ? '.pv-split-a' : '.pv-split-b');
        if (!pane) return;
        pane.replaceChildren();
        const m = media[pi];
        if (m && m.previewUrl) {
          const el = document.createElement(m.isImage ? 'img' : 'video');
          el.src = m.previewUrl;
          if (!m.isImage) { el.muted = true; el.loop = true; el.autoplay = true; el.playsInline = true; el.play?.().catch(() => {}); }
          pane.appendChild(el);
        } else pane.innerHTML = `<span class="pv-split-ph">${pi === 0 ? 'Área A' : 'Área B'}</span>`;
      });
      animateElementInOut(splitStage, comp.anim_in || 'reveal', comp.anim_out || 'fade-out', dur, inten);
      return;
    }

    if (type === 'floating-media' && brollLayer) {
      const m0 = media[0];
      if (!m0 || !m0.previewUrl) return;
      const box = computeBoxCss(wrap, comp);
      brollLayer.dataset.layout = 'custom-floating';
      brollLayer.style.cssText = '';
      brollLayer.style.left = box.leftPct.toFixed(2) + '%';
      brollLayer.style.top = box.topPct.toFixed(2) + '%';
      brollLayer.style.width = box.widthPct + '%';
      brollLayer.style.aspectRatio = box.aspectCss;
      brollLayer.style.borderRadius = (Number(comp.radius) ?? 22) + 'px';
      brollLayer.style.transform = Math.abs(box.rotDeg) > 0.25 ? `rotate(${box.rotDeg}deg)` : '';
      const sh = (Number(comp.shadow) ?? 60) / 100;
      brollLayer.style.boxShadow = `0 12px 28px rgba(0,0,0,${(0.75 * sh).toFixed(2)})`;
      brollLayer.hidden = false;
      if (m0.isImage) { brollVid.hidden = true; brollVid.pause?.(); brollImg.src = m0.previewUrl; brollImg.hidden = false; applyInternalFraming(brollImg, comp); }
      else { brollImg.hidden = true; brollVid.src = m0.previewUrl; brollVid.hidden = false; brollVid.currentTime = Number(comp.src_start || 0); brollVid.play?.().catch(() => {}); applyInternalFraming(brollVid, comp); }
      animateElementInOut(brollLayer, comp.anim_in || 'scale-in', comp.anim_out || 'fade-out', dur, inten);
      return;
    }

    if (cardStage) {
      cardStage.hidden = false;
      cardStage.className = `pv-card-stage comp-${type}`;
      cardStage.style.cssText = '';
      const box = computeBoxCss(wrap, comp, type === 'editorial-card' ? 0.52 : 0.72);
      cardStage.style.left = (type === 'editorial-card' ? box.leftPct : (Number(comp.x) ?? 8)).toFixed(2) + '%';
      cardStage.style.top = (type === 'editorial-card' ? box.topPct : (Number(comp.y) ?? 15)).toFixed(2) + '%';
      cardStage.style.width = (type === 'editorial-card' ? Math.min(88, Number(comp.scale) || 74) : 84) + '%';
      const rotC = Math.max(-30, Math.min(30, Number(comp.rotation) || 0));
      if (type === 'editorial-card' && Math.abs(rotC) > 0.25) cardStage.style.transform = `rotate(${rotC}deg)`;

      const maxCnt = type === 'stacked-cards' ? Math.max(2, Math.min(4, Number(comp.stack_count) || media.length || 3)) : 3;
      const items = (type === 'editorial-card') ? [media[0] || {}] : (media.length ? media.slice(0, maxCnt) : [{}, {}]);
      const labels = Array.isArray(comp.labels) ? comp.labels : [];
      items.forEach((mItem, idx) => {
        const boxEl = document.createElement('div');
        boxEl.className = 'pv-ed-card' + (type === 'stacked-cards' ? ` stack-${idx}` : (type === 'visual-storytelling' ? ` story-${idx}` : ''));
        if (type === 'stacked-cards' && idx > 0) {
          const gapV = Math.max(4, Math.min(24, Number(comp.stack_gap) || 14));
          boxEl.style.marginLeft = Math.min(40, idx * (gapV * 0.9)) + '%';
          boxEl.style.marginTop = (-16 + Math.round(gapV * 0.4)) + 'px';
        }
        boxEl.style.background = comp.bg_color || '#FFFFFF';
        boxEl.style.color = comp.text_color || '#111827';
        boxEl.style.borderRadius = (Number(comp.radius) ?? 20) + 'px';
        const sh = (Number(comp.shadow) ?? 55) / 100;
        boxEl.style.boxShadow = `0 12px 28px rgba(0,0,0,${(0.58 * sh).toFixed(2)})`;
        if (idx === 0 && comp.tag) {
          const tg = document.createElement('span'); tg.className = 'pv-ed-tag'; tg.style.background = comp.accent_color || '#F472B6'; tg.textContent = comp.tag; boxEl.appendChild(tg);
        } else if (idx > 0 && labels[idx]) {
          const tg = document.createElement('span'); tg.className = 'pv-ed-tag'; tg.style.background = comp.accent_color || '#38BDF8'; tg.textContent = labels[idx]; boxEl.appendChild(tg);
        }
        if (idx === 0 && comp.title) { const h = document.createElement('strong'); h.className = 'pv-ed-title'; h.textContent = comp.title; boxEl.appendChild(h); }
        if (mItem && mItem.previewUrl) {
          const im = document.createElement('img'); im.src = mItem.previewUrl; im.className = 'pv-ed-media';
          im.style.borderRadius = Math.max(8, Math.round((Number(comp.radius) ?? 20) * 0.6)) + 'px';
          boxEl.appendChild(im);
        }
        if (idx === 0 && comp.subtitle) { const p = document.createElement('small'); p.className = 'pv-ed-sub'; p.textContent = comp.subtitle; boxEl.appendChild(p); }
        cardStage.appendChild(boxEl);
        const delayMs = (comp.anim_in === 'stagger' || type !== 'editorial-card') ? idx * 140 : 0;
        animateElementInOut(boxEl, comp.anim_in || 'slide-up', comp.anim_out || 'fade-out', dur, inten, false, delayMs);
      });
    }
  }

  function aspectHRatio(aspect, natHRatio) {
    const a = String(aspect || '16/9').toLowerCase();
    if (a === 'original' && Number.isFinite(natHRatio) && natHRatio > 0) return natHRatio;
    if (a === '4/3') return 0.75;
    if (a === '1/1' || a === 'square') return 1.0;
    if (a === '4/5') return 1.25;
    if (a === '9/16' || a === 'vertical') return 16 / 9;
    if (a === 'portrait') return 1.45;
    return 9 / 16;
  }

  function aspectRatioCSS(aspect, natAspectCss) {
    const a = String(aspect || '16/9').toLowerCase();
    if (a === 'original' && natAspectCss) return natAspectCss;
    if (a === '4/3') return '4 / 3';
    if (a === '1/1' || a === 'square') return '1 / 1';
    if (a === '4/5') return '4 / 5';
    if (a === '9/16' || a === 'vertical') return '9 / 16';
    if (a === 'portrait') return '2 / 3';
    return '16 / 9';
  }

  function applyInternalFraming(mediaEl, item) {
    if (!mediaEl || !item) return;
    const fit = item.fit_mode === 'contain' ? 'contain' : 'cover';
    const cz = Math.max(1.0, Math.min(3.0, Number(item.crop_zoom) || 1.0));
    const cx = Math.max(0, Math.min(100, Number(item.crop_x ?? 50)));
    const cy = Math.max(0, Math.min(100, Number(item.crop_y ?? 50)));
    mediaEl.style.objectFit = fit;
    mediaEl.style.objectPosition = `${cx}% ${cy}%`;
    mediaEl.style.transformOrigin = `${cx}% ${cy}%`;
    mediaEl.style.transform = cz > 1.01 ? `scale(${cz.toFixed(3)})` : '';
  }

  function computeBoxCss(wrapEl, item, intrinsicHRatio) {
    const wrapW = Math.max(120, wrapEl?.clientWidth || 208);
    const wrapH = Math.max(160, wrapEl?.clientHeight || 370);
    const wPct = Math.max(16, Math.min(92, Number(item?.scale ?? 42)));
    const hRatio = Number.isFinite(intrinsicHRatio) && intrinsicHRatio > 0 ? intrinsicHRatio : aspectHRatio(item?.aspect, item?.natHRatio);
    const hPct = Math.min(90, wPct * hRatio * (wrapW / wrapH));
    const marginPct = Math.max(0, Math.min(18, Number(item?.margin ?? 4)));
    const xPct = Math.max(0, Math.min(100, Number(item?.x ?? 8)));
    const yPct = Math.max(0, Math.min(100, Number(item?.y ?? 10)));
    const rotDeg = Math.max(-30, Math.min(30, Number(item?.rotation ?? 0)));
    const leftPct = marginPct + Math.max(0, 100 - wPct - 2 * marginPct) * (xPct / 100);
    const topPct = marginPct + Math.max(0, 100 - hPct - 2 * marginPct) * (yPct / 100);
    return { leftPct, topPct, widthPct: wPct, heightPct: hPct, marginPct, aspectCss: aspectRatioCSS(item?.aspect, item?.natAspectCss), rotDeg };
  }

  async function detectVideoFaceZone(videoEl) {
    const fallback = { x: 24, y: 12, w: 52, h: 42, detected: false };
    if (!videoEl || videoEl.hidden || videoEl.readyState < 2 || !videoEl.videoWidth) return fallback;
    try {
      if (typeof window.FaceDetector === 'function') {
        const det = new window.FaceDetector({ fastMode: true, maxDetectedFaces: 2 });
        const faces = await det.detect(videoEl);
        if (faces && faces.length) {
          const b = faces[0].boundingBox;
          const vw = videoEl.videoWidth, vh = videoEl.videoHeight;
          const padX = b.width * 0.28, padY = b.height * 0.28;
          return {
            x: Math.max(0, ((b.x - padX) / vw) * 100),
            y: Math.max(0, ((b.y - padY) / vh) * 100),
            w: Math.min(92, ((b.width + padX * 2) / vw) * 100),
            h: Math.min(72, ((b.height + padY * 2) / vh) * 100),
            detected: true,
          };
        }
      }
      const cv = document.createElement('canvas');
      cv.width = 64; cv.height = 64;
      const ctx = cv.getContext('2d', { willReadFrequently: true });
      if (!ctx) return fallback;
      ctx.drawImage(videoEl, 0, 0, 64, 64);
      const data = ctx.getImageData(0, 0, 64, 64).data;
      let minX = 64, maxX = 0, minY = 64, maxY = 0, hits = 0;
      for (let py = 4; py < 44; py++) {
        for (let px = 12; px < 52; px++) {
          const i = (py * 64 + px) * 4;
          const r = data[i], g = data[i + 1], b = data[i + 2];
          const isSkin = r > 75 && g > 45 && b > 25 && r > g && r > b && (r - Math.min(g, b)) > 16 && (r - g) > 8;
          if (isSkin) {
            hits++;
            if (px < minX) minX = px;
            if (px > maxX) maxX = px;
            if (py < minY) minY = py;
            if (py > maxY) maxY = py;
          }
        }
      }
      if (hits >= 18) {
        const fx = Math.max(4, (minX / 64) * 100 - 8);
        const fy = Math.max(4, (minY / 64) * 100 - 8);
        const fw = Math.min(82, ((maxX - minX + 1) / 64) * 100 + 16);
        const fh = Math.min(62, ((maxY - minY + 1) / 64) * 100 + 16);
        return { x: fx, y: fy, w: Math.max(28, fw), h: Math.max(24, fh), detected: true };
      }
    } catch {}
    return fallback;
  }

  function boxesOverlap(a, b) {
    return a.x < (b.x + b.w) && (a.x + a.w) > b.x && a.y < (b.y + b.h) && (a.y + a.h) > b.y;
  }

  function computeOverlapWarnings(itemBox, faceBox, capPosY) {
    const capBand = { x: 10, y: Math.max(0, Number(capPosY || 74) - 9), w: 80, h: 18 };
    const faceHit = !!(faceBox && boxesOverlap(itemBox, faceBox));
    const capHit = boxesOverlap(itemBox, capBand);
    const parts = [];
    if (faceHit) parts.push('cobrindo o rosto');
    if (capHit) parts.push('sobrepondo a legenda');
    return {
      faceOverlap: faceHit,
      capOverlap: capHit,
      hasOverlap: faceHit || capHit,
      message: parts.length ? `⚠️ Atenção: este elemento está ${parts.join(' e ')}.` : '',
    };
  }

  function pickSmartSafeSlot(wrapEl, existingBoxes, faceBox, capPosY, itemCfg) {
    const candidates = [
      [100, 0], [0, 0], [100, 46], [0, 46], [100, 100], [0, 100], [50, 0], [50, 100],
    ];
    let best = { x: 100, y: 0, score: 9999 };
    for (const [cx, cy] of candidates) {
      const css = computeBoxCss(wrapEl, { ...itemCfg, x: cx, y: cy });
      const b = { x: css.leftPct, y: css.topPct, w: css.widthPct, h: css.heightPct };
      const w = computeOverlapWarnings(b, faceBox, capPosY);
      let score = (w.faceOverlap ? 100 : 0) + (w.capOverlap ? 60 : 0);
      for (const ex of (existingBoxes || [])) {
        if (boxesOverlap(b, ex)) score += 35;
      }
      if (score === 0) return { x: cx, y: cy };
      if (score < best.score) best = { x: cx, y: cy, score };
    }
    return { x: best.x, y: best.y };
  }

  function renderHyperFramesPreview(rootEl, cap, fxId, accentCol = '#22C55E', gfxCfg = null) {
    if (!rootEl) return;
    rootEl.replaceChildren();
    rootEl.classList.add('is-hf-preview');

    const rawTxt = (cap?.text || 'faturar mais de 10 mil reais').replace(/[|\n]+/g, ' ').trim();
    const toks = rawTxt.split(/\s+/).filter(Boolean);
    const mArr = (Array.isArray(cap?.main_indices) && cap.main_indices.length)
      ? cap.main_indices.filter((i) => i >= 0 && i < toks.length)
      : [Math.max(0, toks.length - 1)];
    const lo = Math.min(...mArr), hi = Math.max(...mArr);
    const heroStr = mArr.map((i) => toks[i]).filter(Boolean).join(' ') || toks.slice(lo, hi + 1).join(' ') || rawTxt;
    const befStr = toks.slice(0, lo).join(' ').trim();
    const aftStr = toks.slice(hi + 1).join(' ').trim();

    const savedEf = (cap?.effects || []).find((ef) => ef.fx === fxId);
    const cfg = { ...(savedEf?.gfx_cfg || {}), ...(gfxCfg || {}) };
    const kicker = (cfg.kicker || (befStr && befStr.length <= 24 ? befStr : heroStr)).toUpperCase().slice(0, 28);
    const subtext = (cfg.subtext || aftStr || befStr || '').slice(0, 38);
    const compLeft = (cfg.compare_left || befStr || toks.slice(0, Math.max(1, Math.floor(toks.length / 2))).join(' ')).slice(0, 32);
    const compRight = (cfg.compare_right || (heroStr + (aftStr ? ' ' + aftStr : ''))).slice(0, 34);

    const defaultAccMap = {
      'hf-money-odometer': '#22C55E', 'hf-growth-chart': '#10B981', 'hf-kpi-ring': '#38BDF8',
      'hf-roi-multiplier': '#FACC15', 'hf-versus-split': '#22C55E', 'hf-myth-truth': '#10B981',
      'hf-timeline-steps': '#60A5FA', 'hf-checklist-steps': '#22C55E', 'hf-search-spotlight': '#38BDF8',
      'hf-chat-notification': '#A78BFA', 'hf-kinetic-shutters': '#FFFFFF', 'hf-quote-editorial': '#FFFFFF',
      'hf-editorial-highlight': '#B45309', 'hf-alert-pulse': '#EF4444', 'hf-focus-frame': '#F5F5F7',
      'hf-launchpad-cta': '#22C55E',
    };
    const fixedScenes = new Set(['hf-alert-pulse', 'hf-editorial-highlight', 'hf-kinetic-shutters', 'hf-quote-editorial']);
    const userCol = (cfg.color || accentCol || '').trim();
    const acc = (!userCol || userCol.toUpperCase() === '#FFFFFF' || fixedScenes.has(fxId))
      ? (defaultAccMap[fxId] || '#22C55E')
      : userCol;

    const mk = (tag, cls, txt) => {
      const n = document.createElement(tag);
      if (cls) n.className = cls;
      if (txt != null) n.textContent = txt;
      return n;
    };

    const card = mk('div', 'hf-pv-card' + (fxId === 'hf-editorial-highlight' ? ' is-paper' : '') + (fxId === 'hf-kinetic-shutters' ? ' is-shutters' : ''));
    card.style.setProperty('--hf-acc', acc);

    const makeKicker = (lbl, colOvr) => {
      const b = mk('div', 'hf-pv-badge');
      if (colOvr) b.style.setProperty('--hf-acc', colOvr);
      const d = mk('span', 'hf-pv-dot');
      b.append(d, mk('span', '', lbl));
      return b;
    };

    const mNum = rawTxt.match(/(\d+(?:[.,]\d+)?)\s*(mil|milh[õo]es|milh[ãa]o)?/i);
    let targetNum = 10000, hasNum = false;
    if (mNum) {
      hasNum = true;
      targetNum = parseFloat(mNum[1].replace(/\./g, '').replace(',', '.')) || 100;
      const mult = (mNum[2] || '').toLowerCase();
      if (mult === 'mil') targetNum *= 1000;
      else if (mult.startsWith('milh')) targetNum *= 1000000;
    }
    const isMoney = /r\$|reais|real|fatur|lucro|venda|renda/i.test(rawTxt);
    const isPct = /%|por cento|taxa/i.test(rawTxt);

    if (fxId === 'hf-money-odometer') {
      card.appendChild(makeKicker(kicker));
      const numVal = hasNum ? targetNum : 10000;
      const pref = (isMoney || !hasNum) ? 'R$ ' : '';
      const suf = (isPct && !isMoney) ? '%' : '';
      const valEl = mk('div', 'hf-pv-num', pref + Math.round(numVal).toLocaleString('pt-BR') + suf);
      const subEl = mk('div', 'hf-pv-sub', (subtext || rawTxt).toUpperCase());
      const svgWrap = mk('div', 'hf-pv-curve');
      svgWrap.innerHTML = `<svg viewBox="0 0 260 48" preserveAspectRatio="none"><defs><linearGradient id="hfg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${acc}" stop-opacity="0.38"/><stop offset="100%" stop-color="${acc}" stop-opacity="0"/></linearGradient></defs><path d="M0 44 C55 41,85 30,130 25 C175 20,210 9,254 4 L254 48 L0 48 Z" fill="url(#hfg)"/><path class="hf-pv-stroke" d="M0 44 C55 41,85 30,130 25 C175 20,210 9,254 4" fill="none" stroke="${acc}" stroke-width="2.8" stroke-linecap="round"/><circle cx="254" cy="4" r="3.6" fill="#fff" stroke="${acc}" stroke-width="2"/></svg>`;
      card.append(valEl, subEl, svgWrap);
      const t0 = performance.now();
      const roll = (now) => {
        if (!valEl.isConnected) return;
        const p = Math.min(1, (now - t0) / 620);
        const eased = 1 - Math.pow(1 - p, 3);
        valEl.textContent = pref + Math.round(numVal * eased).toLocaleString('pt-BR') + suf;
        if (p < 1) requestAnimationFrame(roll);
      };
      requestAnimationFrame(roll);

    } else if (fxId === 'hf-growth-chart') {
      const topR = mk('div', 'hf-pv-headrow');
      topR.append(makeKicker(kicker), mk('span', 'hf-pv-delta', hasNum ? ('+' + Math.round(targetNum).toLocaleString('pt-BR') + (isPct ? '%' : '')) : '▲ ALTA'));
      const ttl = mk('div', 'hf-pv-title', rawTxt);
      const bars = mk('div', 'hf-pv-bars');
      [30, 44, 60, 78, 100].forEach((h, bi) => {
        const b = mk('span', 'hf-pv-bar' + (bi === 4 ? ' is-peak' : ''));
        b.style.height = h + '%';
        b.style.animationDelay = (bi * 65) + 'ms';
        bars.appendChild(b);
      });
      card.append(topR, ttl, bars);

    } else if (fxId === 'hf-kpi-ring') {
      const pct = hasNum ? Math.min(100, Math.max(12, Math.round(targetNum))) : 96;
      const row = mk('div', 'hf-pv-ring-row');
      const ring = mk('div', 'hf-pv-ring');
      const c = (2 * Math.PI * 34).toFixed(1);
      const off = (2 * Math.PI * 34 * (1 - pct / 100)).toFixed(1);
      ring.innerHTML = `<svg viewBox="0 0 84 84"><circle cx="42" cy="42" r="34" fill="none" stroke="rgba(255,255,255,0.1)" stroke-width="7"/><circle class="hf-pv-arc" cx="42" cy="42" r="34" fill="none" stroke="${acc}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${c}" style="--arc-from:${c};--arc-to:${off}"/></svg><span>${pct}%</span>`;
      const col = mk('div', 'hf-pv-ring-meta');
      col.append(makeKicker(kicker), mk('div', 'hf-pv-title', heroStr), mk('div', 'hf-pv-sub', subtext));
      row.append(ring, col);
      card.appendChild(row);

    } else if (fxId === 'hf-roi-multiplier') {
      card.appendChild(makeKicker(kicker));
      const mult = hasNum ? (Math.round(targetNum) + 'x') : (heroStr.length <= 10 ? heroStr.toUpperCase() : '10x');
      const boxes = mk('div', 'hf-pv-mult');
      boxes.innerHTML = `<div class="hf-pv-m1"><span>BASE</span><div>1x</div></div><div class="hf-pv-marr">→</div><div class="hf-pv-m2"><span>ESCALA</span><div>${mult.replace(/</g, '&lt;')}</div></div>`;
      card.append(boxes, mk('div', 'hf-pv-sub', rawTxt));

    } else if (fxId === 'hf-versus-split') {
      const grid = mk('div', 'hf-pv-vs');
      const p1 = mk('div', 'hf-pv-vs-left');
      p1.append(makeKicker('COMUM', '#FB7185'), mk('div', 'hf-pv-vs-txt', compLeft));
      const p2 = mk('div', 'hf-pv-vs-right');
      p2.append(makeKicker('DIFERENCIAL', acc), mk('div', 'hf-pv-vs-hero', compRight));
      grid.append(p1, p2);
      card.appendChild(grid);

    } else if (fxId === 'hf-myth-truth') {
      const mBox = mk('div', 'hf-pv-myth');
      const mLine = mk('div', 'hf-pv-myth-txt', compLeft);
      mLine.appendChild(mk('span', 'hf-pv-myth-slash'));
      mBox.append(makeKicker('ERRADO', '#EF4444'), mLine);
      const tBox = mk('div', 'hf-pv-truth');
      tBox.append(makeKicker('NA PRÁTICA', acc), mk('div', 'hf-pv-title', compRight));
      card.append(mBox, tBox);

    } else if (fxId === 'hf-timeline-steps') {
      card.appendChild(makeKicker(kicker));
      const steps = Array.isArray(cfg.step_items) && cfg.step_items.length
        ? cfg.step_items.slice(0, 3)
        : (toks.length >= 4 ? [toks.slice(0, Math.ceil(toks.length / 2)).join(' '), toks.slice(Math.ceil(toks.length / 2)).join(' ')] : [rawTxt]);
      const tlBox = mk('div', 'hf-pv-tl');
      steps.forEach((s, si) => {
        const r = mk('div', 'hf-pv-tl-row' + (si === steps.length - 1 ? ' is-last' : ''));
        r.append(mk('span', 'hf-pv-tl-dot', '0' + (si + 1)), mk('span', 'hf-pv-tl-lbl', s));
        tlBox.appendChild(r);
      });
      card.appendChild(tlBox);

    } else if (fxId === 'hf-checklist-steps') {
      card.appendChild(makeKicker(kicker));
      const mid = Math.max(1, Math.ceil(toks.length / 2));
      const parts = toks.length > 2 ? [toks.slice(0, mid).join(' '), toks.slice(mid).join(' ')] : [rawTxt];
      parts.forEach((p, pi) => {
        const r = mk('div', 'hf-pv-check');
        r.style.animationDelay = (pi * 90) + 'ms';
        r.append(mk('span', 'hf-pv-chk-ic', '✓'), mk('span', 'hf-pv-chk-tx', p));
        card.appendChild(r);
      });

    } else if (fxId === 'hf-search-spotlight') {
      card.appendChild(makeKicker(kicker));
      const sb = mk('div', 'hf-pv-search');
      sb.append(mk('span', 'hf-pv-s-ic', '⌕'), mk('span', 'hf-pv-s-tx', rawTxt), mk('span', 'hf-pv-caret', '|'));
      const chip = mk('div', 'hf-pv-s-res');
      chip.append(mk('span', '', heroStr.toUpperCase()), mk('span', '', '↗'));
      card.append(sb, chip);

    } else if (fxId === 'hf-chat-notification') {
      const hdr = mk('div', 'hf-pv-chat-hd');
      hdr.append(mk('span', 'hf-pv-chat-av', '💬'), mk('span', 'hf-pv-chat-who', kicker), mk('span', 'hf-pv-chat-now', 'agora'));
      const bub = mk('div', 'hf-pv-chat-bub', rawTxt);
      card.append(hdr, bub);

    } else if (fxId === 'hf-kinetic-shutters') {
      if (befStr) card.appendChild(mk('div', 'hf-pv-sh-top', befStr.toUpperCase()));
      card.appendChild(mk('div', 'hf-pv-sh-pill', heroStr.toUpperCase()));
      if (aftStr) card.appendChild(mk('div', 'hf-pv-sh-bot', aftStr));

    } else if (fxId === 'hf-quote-editorial') {
      card.append(mk('div', 'hf-pv-qmark', '“'), mk('div', 'hf-pv-qrule'), mk('div', 'hf-pv-qtext', rawTxt));

    } else if (fxId === 'hf-editorial-highlight') {
      card.append(makeKicker(kicker, '#B45309'), mk('div', 'hf-pv-paper-txt', rawTxt));

    } else if (fxId === 'hf-alert-pulse') {
      const hd = mk('div', 'hf-pv-alert-hd');
      hd.append(mk('span', 'hf-pv-alert-ic', '⚠'), makeKicker(kicker, '#EF4444'));
      card.append(hd, mk('div', 'hf-pv-title', rawTxt));

    } else if (fxId === 'hf-focus-frame') {
      ['tl', 'tr', 'bl', 'br'].forEach((c) => card.appendChild(mk('span', 'hf-pv-corner is-' + c)));
      card.append(makeKicker(kicker), mk('div', 'hf-pv-title', heroStr.toUpperCase()), mk('div', 'hf-pv-sub', subtext));

    } else if (fxId === 'hf-stat-pills') {
      card.appendChild(makeKicker(kicker));
      const items = (Array.isArray(cfg.step_items) && cfg.step_items.length) ? cfg.step_items.slice(0, 3) : [heroStr, subtext || rawTxt].filter(Boolean);
      items.forEach((it, idx) => {
        const r = mk('div', 'hf-pv-check');
        r.append(mk('span', 'hf-pv-chk-ic', '0' + (idx + 1)), mk('span', 'hf-pv-chk-tx', it));
        card.appendChild(r);
      });

    } else if (fxId === 'hf-browser-card') {
      const topBar = mk('div', 'hf-pv-headrow');
      topBar.append(mk('span', 'hf-pv-sub', '● ● ●'), makeKicker(kicker));
      card.append(topBar, mk('div', 'hf-pv-title', rawTxt));

    } else if (fxId === 'hf-social-proof') {
      card.append(mk('div', 'hf-pv-delta', '★ ★ ★ ★ ★'), mk('div', 'hf-pv-title', rawTxt), mk('div', 'hf-pv-sub', kicker));

    } else if (fxId === 'hf-breaking-ticker') {
      card.append(makeKicker(kicker, '#F43F5E'), mk('div', 'hf-pv-title', rawTxt));

    } else if (fxId === 'hf-price-anchor') {
      const mBox = mk('div', 'hf-pv-myth');
      const mLine = mk('div', 'hf-pv-myth-txt', compLeft);
      mLine.appendChild(mk('span', 'hf-pv-myth-slash'));
      mBox.append(mLine);
      const tBox = mk('div', 'hf-pv-truth');
      tBox.append(makeKicker(kicker, acc), mk('div', 'hf-pv-title', heroStr.toUpperCase()));
      card.append(mBox, tBox);

    } else if (fxId === 'hf-audio-wave') {
      const bars = mk('div', 'hf-pv-bars');
      bars.style.height = '34px';
      [35, 78, 52, 95, 62, 85, 44].forEach((h, bi) => {
        const b = mk('span', 'hf-pv-bar' + (bi === 3 ? ' is-peak' : ''));
        b.style.height = h + '%';
        b.style.animationDelay = (bi * 55) + 'ms';
        bars.appendChild(b);
      });
      card.append(bars, mk('div', 'hf-pv-title', rawTxt));

    } else {
      // hf-launchpad-cta
      card.append(mk('div', 'hf-pv-sub', befStr || kicker));
      const ctaWrap = mk('div', 'hf-pv-cta-wrap');
      ctaWrap.append(mk('span', 'hf-pv-cta-btn', heroStr.toUpperCase()), mk('span', 'hf-pv-cta-cur', '↖'));
      card.appendChild(ctaWrap);
    }

    rootEl.appendChild(card);
    card.animate([
      { opacity: 0, transform: 'translateY(12px) scale(0.92)', filter: 'blur(4px)' },
      { opacity: 1, transform: 'none', filter: 'blur(0px)' },
    ], { duration: 320, fill: 'both', easing: 'cubic-bezier(.16,1,.3,1)' });
  }

  global.EuEditoPreview = {
    EXAMPLES, STYLE_DEFAULTS, BACKDROP_FX, FONT_CSS_MAP, HARMONY_PAIRS, pickSmartHarmonyForCaptions, ensureNonWhiteAccent,
    animateElementInOut, animateBackdropStage, triggerCinematicDim, injectGraphicEffect,
    buildCaptionHtmlFromData, renderHyperFramesPreview, renderCompositionStage, applyInternalFraming,
    computeBoxCss, aspectRatioCSS, detectVideoFaceZone, computeOverlapWarnings, pickSmartSafeSlot,
  };
})(window);
