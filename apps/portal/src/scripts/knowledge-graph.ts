export {};

interface NeighborItem {
  id: string;
  title: string;
  type: string;
  typeShort: string;
  href: string;
  structural: boolean;
}
interface NodePayload {
  id: string;
  x: number;
  y: number;
  title: string;
  type: string;
  typeLabel: string;
  href: string;
  description: string;
  readingMinutes: number;
  wordCount: number;
  flowSteps?: string[];
  rootCause?: string;
  locatedBy?: string;
  keywords: string;
  neighbors: NeighborItem[];
}

const root = document.querySelector<HTMLElement>('.kb-graph[data-graph-payload]');
if (root) {
  const payload: Record<string, NodePayload> = JSON.parse(root.dataset.graphPayload || '{}');
  const getNodeInfo = (id: string | null | undefined): NodePayload | undefined =>
    id && Object.hasOwn(payload, id) ? payload[id] : undefined;

  const canonicalIdByLower = new Map<string, string>();
  for (const id of Object.keys(payload)) {
    canonicalIdByLower.set(id.toLowerCase(), id);
    const shortPrefix = id.match(/^(adr-\d+|ts-\d+)-/i);
    if (shortPrefix && !canonicalIdByLower.has(shortPrefix[1].toLowerCase())) {
      canonicalIdByLower.set(shortPrefix[1].toLowerCase(), id);
    }
  }
  const resolveNodeId = (raw: string | null | undefined): string | null => {
    if (!raw) return null;
    const trimmed = raw.trim();
    if (!trimmed) return null;
    if (Object.hasOwn(payload, trimmed)) return trimmed;
    return canonicalIdByLower.get(trimmed.toLowerCase()) || null;
  };

  const filterBtns = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-graph-filter]'));
  const quickFilterBtns = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-quick-filter]'));
  const searchInput = root.querySelector<HTMLInputElement>('[data-graph-search]')!;
  const zoomBtns = Array.from(root.querySelectorAll<HTMLButtonElement>('[data-graph-zoom]'));
  const stage = root.querySelector<HTMLElement>('[data-graph-stage]')!;
  const svgEl = stage.querySelector<SVGSVGElement>('svg')!;
  const viewport = root.querySelector<SVGGElement>('[data-graph-viewport]')!;
  const nodes = Array.from(root.querySelectorAll<SVGAElement>('[data-node-id]'));
  const edges = Array.from(root.querySelectorAll<SVGPathElement>('[data-source]'));
  stage.classList.add('is-interactive');
  const compactGraph = window.matchMedia('(max-width: 42rem)');
  const centerX = svgEl.viewBox.baseVal.width / 2;
  const centerY = svgEl.viewBox.baseVal.height / 2;

  const defaultView = root.querySelector<HTMLElement>('[data-inspector-default]')!;
  const defaultSummaryEl = root.querySelector<HTMLElement>('[data-inspector-summary]')!;
  const defaultHintEl = root.querySelector<HTMLElement>('[data-inspector-hint]')!;
  const baseSummaryText = defaultSummaryEl.dataset.defaultSummary || defaultSummaryEl.textContent || '';
  const baseHintText = defaultHintEl.textContent || '';
  const detailView = root.querySelector<HTMLElement>('[data-inspector-detail]')!;
  const detailBadge = root.querySelector<HTMLElement>('[data-detail-badge]')!;
  const detailClear = root.querySelector<HTMLButtonElement>('[data-detail-clear]')!;
  const detailTitle = root.querySelector<HTMLElement>('[data-detail-title]')!;
  const detailMeta = root.querySelector<HTMLElement>('[data-detail-meta]')!;
  const detailDesc = root.querySelector<HTMLElement>('[data-detail-desc]')!;
  const detailTs = root.querySelector<HTMLElement>('[data-detail-ts]')!;
  const detailFlow = root.querySelector<HTMLElement>('[data-detail-flow]')!;
  const detailLink = root.querySelector<HTMLAnchorElement>('[data-detail-link]')!;
  const detailRelHeading = root.querySelector<HTMLElement>('[data-detail-rel-heading]')!;
  const detailRelList = root.querySelector<HTMLUListElement>('[data-detail-rel-list]')!;

  let selectedType = 'all';
  let searchQuery = '';
  let pinnedId: string | null = null;
  let hoveredId: string | null = null;
  let renderedDetailId: string | null = null;

  // SVG Pan & Zoom state
  let scale = 1;
  let tx = 0;
  let ty = 0;
  let pan: {
    pointerId: number;
    screenX: number;
    screenY: number;
    svgStart: DOMPoint;
    tx: number;
    ty: number;
    moved: boolean;
  } | null = null;
  let tweenRaf = 0;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function screenToSvg(x: number, y: number) {
    const matrix = svgEl.getScreenCTM();
    if (!matrix) {
      return undefined;
    }
    const point = svgEl.createSVGPoint();
    point.x = x;
    point.y = y;
    return point.matrixTransform(matrix.inverse());
  }

  function updateTransform() {
    viewport.setAttribute(
      'transform',
      `translate(${tx.toFixed(1)}, ${ty.toFixed(1)}) scale(${scale.toFixed(3)})`,
    );
  }

  function resetViewport() {
    cancelAnimationFrame(tweenRaf);
    scale = 1;
    tx = 0;
    ty = 0;
    updateTransform();
  }

  function fitSearchResults(ids: Set<string>) {
    const matrix = svgEl.getScreenCTM();
    if (!matrix || !ids.size) return;

    let left = Infinity;
    let right = -Infinity;
    let top = Infinity;
    let bottom = -Infinity;
    for (const node of nodes) {
      const info = getNodeInfo(node.dataset.nodeId);
      if (!info || !ids.has(info.id)) continue;
      const box = node.querySelector<SVGRectElement>('.kb-node-box')!.getBBox();
      left = Math.min(left, info.x + box.x);
      right = Math.max(right, info.x + box.x + box.width);
      top = Math.min(top, info.y + box.y);
      bottom = Math.max(bottom, info.y + box.y + box.height);
    }

    const { width, height } = svgEl.getBoundingClientRect();
    const padding = 12;
    const availableWidth = (width - 2 * padding) / matrix.a;
    const availableHeight = (height - 2 * padding) / matrix.d;
    cancelAnimationFrame(tweenRaf);
    scale = Math.min(2.8, availableWidth / (right - left), availableHeight / (bottom - top));
    tx = centerX - ((left + right) / 2) * scale;
    ty = centerY - ((top + bottom) / 2) * scale;
    updateTransform();
  }

  function zoomAround(nextScaleRaw: number, focalX = centerX, focalY = centerY) {
    cancelAnimationFrame(tweenRaf);
    const nextScale = Math.min(2.8, Math.max(0.55, +nextScaleRaw.toFixed(3)));
    const ratio = nextScale / scale;
    tx = focalX - (focalX - tx) * ratio;
    ty = focalY - (focalY - ty) * ratio;
    scale = nextScale;
    updateTransform();
  }

  function smoothCenterNode(id: string) {
    const info = getNodeInfo(id);
    if (!info) return;
    cancelAnimationFrame(tweenRaf);
    const targetScale = Math.max(scale, compactGraph.matches ? 2 : 1.12);
    const focusX = compactGraph.matches ? info.x : centerX + (info.x - centerX) * 0.65;
    const focusY = centerY + (info.y - centerY) * 0.65;
    const targetTx = centerX - focusX * targetScale;
    const targetTy = centerY - focusY * targetScale;

    if (reducedMotion) {
      scale = targetScale;
      tx = targetTx;
      ty = targetTy;
      updateTransform();
      return;
    }

    const startScale = scale;
    const startTx = tx;
    const startTy = ty;
    const startTime = performance.now();
    const duration = 300;

    const step = (now: number) => {
      const t = Math.min(1, (now - startTime) / duration);
      const ease = 1 - Math.pow(1 - t, 3);
      scale = startScale + (targetScale - startScale) * ease;
      tx = startTx + (targetTx - startTx) * ease;
      ty = startTy + (targetTy - startTy) * ease;
      updateTransform();
      if (t < 1) tweenRaf = requestAnimationFrame(step);
    };
    tweenRaf = requestAnimationFrame(step);
  }

  function renderInspector(id: string | null, matchedCount = nodes.length, isFiltering = false) {
    const info = getNodeInfo(id);
    if (!info) {
      renderedDetailId = null;
      defaultView.hidden = false;
      detailView.hidden = true;
      if (isFiltering) {
        defaultSummaryEl.textContent = `匹配 ${matchedCount} / ${nodes.length}`;
        defaultHintEl.textContent =
          matchedCount > 0 ? '点击高亮节点锁定脉络，或点“复位”全览' : '无匹配节点，请更换筛选条件';
      } else {
        defaultSummaryEl.textContent = baseSummaryText;
        defaultHintEl.textContent = baseHintText;
      }
      return;
    }
    if (renderedDetailId === info.id && !detailView.hidden) {
      return;
    }
    renderedDetailId = info.id;
    defaultView.hidden = true;
    detailView.hidden = false;
    detailBadge.className = `kb-inspector-badge kb-type-${info.type}`;
    detailBadge.textContent = info.typeLabel;
    detailTitle.textContent = info.title;

    const pillTexts = [`${info.readingMinutes}m`, `${info.neighbors.length} 关联`];
    detailMeta.replaceChildren(
      ...pillTexts.map((txt) => {
        const s = document.createElement('span');
        s.className = 'kb-detail-stat';
        s.textContent = txt;
        return s;
      }),
    );

    detailDesc.textContent = info.description;
    detailDesc.title = info.description;
    detailLink.href = info.href;
    detailRelHeading.textContent = `一跳脉络 (${info.neighbors.length})`;

    const tsEntries: Array<{ label: string; text: string; tone: 'cause' | 'locate' }> = [];
    if (info.rootCause) {
      tsEntries.push({ label: '根因', text: info.rootCause, tone: 'cause' });
    }
    if (info.locatedBy) {
      tsEntries.push({ label: '判据', text: info.locatedBy, tone: 'locate' });
    }
    if (tsEntries.length > 0) {
      detailTs.hidden = false;
      detailTs.replaceChildren(
        ...tsEntries.map((entry) => {
          const row = document.createElement('div');
          row.className = `kb-detail-ts-row is-${entry.tone}`;
          row.title = entry.text;
          const key = document.createElement('span');
          key.className = 'kb-detail-ts-key';
          key.textContent = entry.label;
          const val = document.createElement('p');
          val.className = 'kb-detail-ts-val';
          val.textContent = entry.text;
          row.append(key, val);
          return row;
        }),
      );
    } else {
      detailTs.hidden = true;
      detailTs.replaceChildren();
    }

    const steps = info.flowSteps || [];
    if (steps.length > 0) {
      detailFlow.hidden = false;
      detailFlow.className = `kb-detail-flow kb-type-${info.type}`;
      detailFlow.replaceChildren(
        ...steps.map((s, idx) => {
          const chip = document.createElement('span');
          chip.className = 'kb-detail-flow-chip';
          chip.style.setProperty('--chip-idx', String(idx));
          chip.textContent = `${idx + 1} ${s}`;
          return chip;
        }),
      );
    } else {
      detailFlow.hidden = true;
      detailFlow.replaceChildren();
    }

    detailRelList.replaceChildren(
      ...info.neighbors.map((n) => {
        const li = document.createElement('li');
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'kb-rel-focus-btn';
        btn.title = '在图谱中聚焦此节点';
        const dotSpan = document.createElement('span');
        dotSpan.className = `kb-graph-dot kb-type-${n.type}`;
        const kindSpan = document.createElement('span');
        kindSpan.className = 'kb-rel-kind';
        kindSpan.textContent = n.typeShort;
        const nameSpan = document.createElement('span');
        nameSpan.className = 'kb-rel-name';
        nameSpan.textContent = n.title;
        btn.append(dotSpan, kindSpan, nameSpan);
        btn.addEventListener('click', () => {
          pinnedId = n.id;
          syncUrlState();
          updateGraphState();
          smoothCenterNode(n.id);
        });

        const openLink = document.createElement('a');
        openLink.href = n.href;
        openLink.className = 'kb-rel-open';
        openLink.textContent = '→';
        openLink.title = `打开 ${n.title}`;
        li.append(btn, openLink);
        return li;
      }),
    );
  }

  function syncUrlState() {
    const url = new URL(window.location.href);
    if (pinnedId) url.searchParams.set('node', pinnedId);
    else url.searchParams.delete('node');
    if (selectedType !== 'all') url.searchParams.set('type', selectedType);
    else url.searchParams.delete('type');
    const q = searchQuery.trim();
    if (q) url.searchParams.set('q', q);
    else url.searchParams.delete('q');
    window.history.replaceState(null, '', url);
  }

  function syncFilterButtons() {
    filterBtns.forEach((b) =>
      b.setAttribute('aria-pressed', String(b.dataset.graphFilter === selectedType)),
    );
    quickFilterBtns.forEach((b) =>
      b.classList.toggle(
        'is-active',
        selectedType !== 'all' && b.dataset.quickFilter === selectedType,
      ),
    );
  }

  function applyTypeFilter(type: string) {
    selectedType = selectedType === type && type !== 'all' ? 'all' : type;
    pinnedId = null;
    hoveredId = null;
    syncUrlState();
    syncFilterButtons();
    updateGraphState(true);
  }

  function updateGraphState(fitSearch = false) {
    const focusId = pinnedId || hoveredId;
    const q = searchQuery.trim().toLowerCase();
    const matchedSet = new Set<string>();

    if (focusId) {
      matchedSet.add(focusId);
    } else {
      for (const node of nodes) {
        const id = node.dataset.nodeId!;
        const typeOk = selectedType === 'all' || node.dataset.nodeType === selectedType;
        const queryOk = !q || (getNodeInfo(id)?.keywords || '').includes(q);
        if (typeOk && queryOk) {
          matchedSet.add(id);
        }
      }
    }

    const filtering = Boolean(focusId) || selectedType !== 'all' || Boolean(q);
    const visible = new Set(matchedSet);

    for (const edge of edges) {
      const s = edge.dataset.source!;
      const t = edge.dataset.target!;
      const lit = focusId
        ? s === focusId || t === focusId
        : filtering && matchedSet.has(s) && matchedSet.has(t);
      edge.classList.toggle('is-lit', lit);
      if (focusId && lit) {
        visible.add(s);
        visible.add(t);
      }
      edge.classList.toggle('is-dim', filtering && !lit);
    }

    for (const node of nodes) {
      const id = node.dataset.nodeId!;
      node.classList.toggle('is-pinned', id === pinnedId);
      node.classList.toggle('is-dim', filtering && !visible.has(id));
    }

    renderInspector(focusId, matchedSet.size, selectedType !== 'all' || Boolean(q));
    if (fitSearch && compactGraph.matches && q) fitSearchResults(matchedSet);
  }

  // Hydrate ?type=, ?q=, and ?node= deep links (and reconcile browser-restored input values)
  const initParams = new URLSearchParams(window.location.search);
  const initType = initParams.get('type') || 'all';
  if (filterBtns.some((b) => b.dataset.graphFilter === initType)) {
    selectedType = initType;
  }
  const initQ = initParams.get('q');
  searchQuery = initQ !== null ? initQ : searchInput.value;
  searchInput.value = searchQuery;
  syncFilterButtons();

  const rawUrlNode = initParams.get('node');
  const resolvedUrlNode = resolveNodeId(rawUrlNode);
  if (resolvedUrlNode) {
    pinnedId = resolvedUrlNode;
    if (rawUrlNode !== resolvedUrlNode) {
      syncUrlState();
    }
    smoothCenterNode(resolvedUrlNode);
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener('click', () => applyTypeFilter(btn.dataset.graphFilter!));
  });

  quickFilterBtns.forEach((btn) => {
    btn.addEventListener('click', () => applyTypeFilter(btn.dataset.quickFilter!));
  });

  searchInput.addEventListener('input', () => {
    const hadQuery = Boolean(searchQuery.trim());
    searchQuery = searchInput.value;
    hoveredId = null;
    if (searchQuery.trim()) {
      pinnedId = null;
    } else if (hadQuery && compactGraph.matches) {
      resetViewport();
    }
    syncUrlState();
    updateGraphState(true);
  });

  detailClear.addEventListener('click', () => {
    pinnedId = null;
    syncUrlState();
    updateGraphState();
  });

  nodes.forEach((node) => {
    const id = node.dataset.nodeId!;
    node.addEventListener('mouseenter', () => {
      hoveredId = id;
      updateGraphState();
    });
    node.addEventListener('mouseleave', () => {
      hoveredId = null;
      updateGraphState();
    });
    node.addEventListener('focus', () => {
      if (compactGraph.matches && node.matches(':focus-visible')) smoothCenterNode(id);
      hoveredId = id;
      updateGraphState();
    });
    node.addEventListener('blur', () => {
      hoveredId = null;
      updateGraphState();
    });
    node.addEventListener('click', (e) => {
      if (e.metaKey || e.ctrlKey || pinnedId === id) {
        return;
      }
      e.preventDefault();
      pinnedId = id;
      syncUrlState();
      updateGraphState();
    });
  });

  // Zoom & Pan interactions
  zoomBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const action = btn.dataset.graphZoom;
      if (action === 'in') {
        zoomAround(scale * 1.2);
      } else if (action === 'out') {
        zoomAround(scale / 1.2);
      } else {
        resetViewport();
        pinnedId = null;
        hoveredId = null;
        searchQuery = '';
        searchInput.value = '';
        selectedType = 'all';
        syncFilterButtons();
        syncUrlState();
        updateGraphState();
      }
    });
  });

  stage.addEventListener(
    'wheel',
    (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      const focal = screenToSvg(e.clientX, e.clientY);
      zoomAround(scale * factor, focal?.x, focal?.y);
    },
    { passive: false },
  );

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && pinnedId && document.activeElement !== searchInput) {
      pinnedId = null;
      syncUrlState();
      updateGraphState();
    }
  });

  stage.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || pan || !(e.target instanceof Element) || e.target.closest('[data-node-id]')) {
      return;
    }
    const svgStart = screenToSvg(e.clientX, e.clientY);
    if (!svgStart) {
      return;
    }
    cancelAnimationFrame(tweenRaf);
    pan = { pointerId: e.pointerId, screenX: e.clientX, screenY: e.clientY, svgStart, tx, ty, moved: false };
    stage.setPointerCapture(e.pointerId);
    stage.classList.add('is-panning');
  });

  stage.addEventListener('pointermove', (e) => {
    if (!pan || e.pointerId !== pan.pointerId) {
      return;
    }
    const distance = Math.hypot(e.clientX - pan.screenX, e.clientY - pan.screenY);
    if (!pan.moved && distance <= 3) {
      return;
    }
    const point = screenToSvg(e.clientX, e.clientY);
    if (!point) {
      return;
    }
    pan.moved = true;
    tx = pan.tx + point.x - pan.svgStart.x;
    ty = pan.ty + point.y - pan.svgStart.y;
    updateTransform();
  });

  const stopPan = (e: PointerEvent) => {
    if (!pan || e.pointerId !== pan.pointerId) {
      return;
    }
    if (e.type === 'pointerup' && !pan.moved) {
      pinnedId = null;
      syncUrlState();
      updateGraphState();
    }
    pan = null;
    stage.classList.remove('is-panning');
  };
  stage.addEventListener('pointerup', stopPan);
  stage.addEventListener('lostpointercapture', stopPan);

  updateGraphState(Boolean(!pinnedId && searchQuery.trim()));
}
