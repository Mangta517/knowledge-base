import {
  DISALLOWED_SVG_SELECTOR,
  isSafeSvgCss,
  shouldRemoveSvgAttribute,
} from '../lib/svg-sanitize.mjs';

function decodeBase64Utf8(b64: string): string {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  return new TextDecoder('utf-8').decode(bytes);
}

function isLightTheme(): boolean {
  return document.documentElement.dataset.theme === 'light';
}

const MERMAID_FONT_FAMILY =
  "-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Helvetica Neue', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif";

let mermaidPromise: Promise<typeof import('mermaid')> | undefined;
let fontsSettledPromise: Promise<unknown> | undefined;
let initializedTheme: string | null = null;
let uidCounter = 0;

function waitForFontsBounded(): Promise<unknown> {
  if (fontsSettledPromise) return fontsSettledPromise;
  if (typeof document !== 'undefined' && document.fonts?.ready) {
    fontsSettledPromise = Promise.race([
      document.fonts.ready.catch(() => undefined),
      new Promise((resolve) => window.setTimeout(resolve, 350)),
    ]);
  } else {
    fontsSettledPromise = Promise.resolve();
  }
  return fontsSettledPromise;
}

async function getConfiguredMermaid() {
  await waitForFontsBounded();
  const mod = await (mermaidPromise ??= import('mermaid'));
  const mermaid = mod.default;
  const light = isLightTheme();
  const themeKey = light ? 'light' : 'dark';

  if (initializedTheme !== themeKey) {
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: 'strict',
      suppressErrorRendering: true,
      theme: light ? 'base' : 'dark',
      themeVariables: light
        ? {
            background: 'transparent',
            primaryColor: '#f5f5f7',
            primaryTextColor: '#1d1d1f',
            primaryBorderColor: '#0071e3',
            lineColor: '#86868b',
            secondaryColor: '#eef5fd',
            tertiaryColor: '#fbfbfd',
            noteBkgColor: '#f5f5f7',
            noteTextColor: '#424245',
            noteBorderColor: '#d2d2d7',
            actorBkg: '#ffffff',
            actorBorder: '#0071e3',
            actorTextColor: '#1d1d1f',
            signalColor: '#424245',
            fontFamily: MERMAID_FONT_FAMILY,
          }
        : {
            background: 'transparent',
            primaryColor: '#242426',
            primaryTextColor: '#f5f5f7',
            primaryBorderColor: '#2997ff',
            lineColor: '#8e8e93',
            secondaryColor: '#1c2a3a',
            tertiaryColor: '#1c1c1e',
            noteBkgColor: '#2c2c2e',
            noteTextColor: '#e5e5ea',
            noteBorderColor: '#3a3a3c',
            actorBkg: '#1c1c1e',
            actorBorder: '#2997ff',
            actorTextColor: '#f5f5f7',
            signalColor: '#d1d1d6',
            fontFamily: MERMAID_FONT_FAMILY,
          },
    });
    initializedTheme = themeKey;
  }
  return mermaid;
}

function showError(stage: HTMLElement, error: unknown, source = '') {
  const message = document.createElement('pre');
  message.className = 'kb-mermaid-error';
  message.textContent = `Mermaid 渲染失败：${String(error)}\n\n${source}`;
  stage.replaceChildren(message);
}

function sanitizeMermaidSvg(rawSvg: string): SVGSVGElement | null {
  const doc = new DOMParser().parseFromString(rawSvg, 'text/html');
  const svgEl = doc.body.querySelector('svg');
  if (!svgEl) return null;

  svgEl.querySelectorAll(DISALLOWED_SVG_SELECTOR).forEach((el) => el.remove());
  svgEl.querySelectorAll('style').forEach((styleEl) => {
    if (!isSafeSvgCss(styleEl.textContent || '')) {
      styleEl.remove();
    }
  });
  const allNodes = [svgEl, ...Array.from(svgEl.querySelectorAll('*'))];
  for (const el of allNodes) {
    for (const attr of Array.from(el.attributes)) {
      if (shouldRemoveSvgAttribute(attr.name, attr.value)) {
        el.removeAttribute(attr.name);
      }
    }
  }
  return document.importNode(svgEl, true);
}

async function renderWrapper(wrap: HTMLElement, expectedGen?: number, currentGen?: () => number) {
  const b64 = wrap.getAttribute('data-mermaid-b64') || '';
  if (!b64) return;
  const stage = wrap.querySelector<HTMLElement>('.kb-mermaid-stage') || wrap;
  const toolbar = wrap.querySelector<HTMLElement>('.kb-mermaid-toolbar');
  const source = decodeBase64Utf8(b64);
  const id = `kb-mmd-${++uidCounter}`;

  try {
    const mermaid = await getConfiguredMermaid();
    if (expectedGen !== undefined && currentGen && expectedGen !== currentGen()) {
      return;
    }
    const { svg } = await mermaid.render(id, source);
    if (expectedGen !== undefined && currentGen && expectedGen !== currentGen()) {
      return;
    }
    const safeSvg = sanitizeMermaidSvg(svg);
    if (!safeSvg) {
      throw new Error('Empty or invalid SVG output');
    }
    stage.replaceChildren(safeSvg);
    wrap.dataset.rendered = '1';
    if (toolbar) toolbar.hidden = false;
  } catch (err) {
    showError(stage, err, source);
  } finally {
    document.getElementById(`d${id}`)?.remove();
  }
}

const wrappers = Array.from(
  document.querySelectorAll<HTMLElement>('.kb-mermaid-wrap[data-mermaid-b64]'),
);

if (wrappers.length > 0) {
  const renderedSet = new Set<HTMLElement>();

  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const el = entry.target as HTMLElement;
          io.unobserve(el);
          renderedSet.add(el);
          renderWrapper(el);
        });
      },
      { rootMargin: '280px 0px' },
    );
    wrappers.forEach((w) => io.observe(w));
  } else {
    wrappers.forEach((w) => {
      renderedSet.add(w);
      renderWrapper(w);
    });
  }

  // Setup Lightbox Zoom & Pan
  const dialog = document.getElementById('kb-mermaid-dialog') as HTMLDialogElement | null;
  const canvas = dialog?.querySelector<HTMLElement>('[data-zoom-canvas]');
  const inner = dialog?.querySelector<HTMLElement>('[data-zoom-inner]');
  const resetBtn = dialog?.querySelector<HTMLButtonElement>('[data-zoom-cmd="reset"]');

  let scale = 1;
  let tx = 0;
  let ty = 0;
  let dragging = false;
  let startX = 0;
  let startY = 0;
  let activeWrap: HTMLElement | null = null;

  function applyTransform() {
    if (!inner) return;
    inner.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;
    if (resetBtn) {
      resetBtn.textContent = `${Math.round(scale * 100)}%`;
    }
  }

  function openLightbox(wrap: HTMLElement) {
    if (!dialog || !inner) return;
    const svg = wrap.querySelector<SVGSVGElement>('.kb-mermaid-stage svg');
    if (!svg) return;
    activeWrap = wrap;
    const rect = svg.getBoundingClientRect();
    const vb = svg.viewBox?.baseVal;
    const rawW = (vb && vb.width > 0 ? vb.width : rect.width) || 720;
    const rawH = (vb && vb.height > 0 ? vb.height : rect.height) || 420;
    const fitRatio = Math.min(
      (window.innerWidth * 0.84) / rawW,
      (window.innerHeight * 0.72) / rawH,
      1.5,
    );

    const clone = svg.cloneNode(true) as SVGSVGElement;
    clone.removeAttribute('style');
    clone.style.width = `${Math.max(240, Math.round(rawW * fitRatio))}px`;
    clone.style.height = `${Math.max(140, Math.round(rawH * fitRatio))}px`;
    clone.style.maxWidth = 'none';
    clone.style.maxHeight = 'none';
    inner.replaceChildren(clone);
    scale = 1;
    tx = 0;
    ty = 0;
    applyTransform();
    if (!dialog.open) {
      dialog.showModal();
    }
  }

  if (dialog && canvas && inner) {
    dialog.querySelectorAll<HTMLButtonElement>('[data-zoom-cmd]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const cmd = btn.dataset.zoomCmd;
        if (cmd === 'in') {
          scale = Math.min(4, +(scale * 1.25).toFixed(2));
          applyTransform();
        } else if (cmd === 'out') {
          scale = Math.max(0.35, +(scale / 1.25).toFixed(2));
          applyTransform();
        } else if (cmd === 'reset') {
          scale = 1;
          tx = 0;
          ty = 0;
          applyTransform();
        } else if (cmd === 'close') {
          dialog.close();
        }
      });
    });

    canvas.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.14 : 1 / 1.14;
        scale = Math.min(4, Math.max(0.35, +(scale * factor).toFixed(3)));
        applyTransform();
      },
      { passive: false },
    );

    canvas.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      dragging = true;
      startX = e.clientX - tx;
      startY = e.clientY - ty;
      canvas.setPointerCapture(e.pointerId);
      canvas.classList.add('is-dragging');
    });

    canvas.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      tx = e.clientX - startX;
      ty = e.clientY - startY;
      applyTransform();
    });

    const stopDrag = () => {
      dragging = false;
      canvas.classList.remove('is-dragging');
    };
    canvas.addEventListener('pointerup', stopDrag);
    canvas.addEventListener('pointercancel', stopDrag);

    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) {
        dialog.close();
      }
    });
  }

  // Bind toolbar buttons and SVG click-to-zoom
  wrappers.forEach((wrap) => {
    wrap.addEventListener('click', async (e) => {
      const target = e.target as HTMLElement;
      const btn = target.closest<HTMLButtonElement>('[data-mmd-action]');
      if (btn) {
        const action = btn.dataset.mmdAction;
        if (action === 'zoom') {
          openLightbox(wrap);
        } else if (action === 'copy') {
          const b64 = wrap.getAttribute('data-mermaid-b64') || '';
          const src = b64 ? decodeBase64Utf8(b64) : '';
          if (!src) return;
          const prev = btn.textContent || '复制源码';
          try {
            await navigator.clipboard.writeText(src);
            btn.textContent = '已复制 ✓';
            window.setTimeout(() => {
              btn.textContent = prev;
            }, 1600);
          } catch {
            btn.textContent = '复制失败';
          }
        }
        return;
      }
      if (target.closest('.kb-mermaid-stage svg') && wrap.dataset.rendered === '1') {
        openLightbox(wrap);
      }
    });
  });

  // Re-render visible/rendered diagrams when theme switches (guarded against rapid toggle races)
  let renderGen = 0;
  let observedTheme = isLightTheme() ? 'light' : 'dark';
  const themeObserver = new MutationObserver(async () => {
    const nextTheme = isLightTheme() ? 'light' : 'dark';
    if (nextTheme === observedTheme) return;
    observedTheme = nextTheme;
    const gen = ++renderGen;
    initializedTheme = null;
    for (const wrap of renderedSet) {
      if (gen !== renderGen) return;
      await renderWrapper(wrap, gen, () => renderGen);
    }
    if (gen === renderGen && dialog?.open && activeWrap) {
      openLightbox(activeWrap);
    }
  });
  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme'],
  });
}
