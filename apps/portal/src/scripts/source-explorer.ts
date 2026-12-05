import { bindCCodeControls, syncBulkToggle } from '../lib/c-code-controls';

const page = document.querySelector<HTMLElement>('[data-evidence-page]');
if (page) {
  const scopeEl: HTMLElement = page;
  bindCCodeControls(scopeEl);
  const modeBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-ev-mode]'));
  const extBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-ev-ext]'));
  const repoBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-ev-repo-btn]'));
  const catBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-ev-cat]'));
  const driverToggleBtn = page.querySelector<HTMLButtonElement>('[data-ev-driver-toggle]');
  const typeBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-ev-type]'));
  const searchInput = page.querySelector<HTMLInputElement>('[data-ev-search]')!;
  const countEl = page.querySelector<HTMLElement>('[data-ev-count]')!;
  const resetBtn = page.querySelector<HTMLButtonElement>('[data-ev-reset]')!;
  const emptyEl = page.querySelector<HTMLElement>('[data-ev-empty]')!;
  const walkthroughPanel = page.querySelector<HTMLElement>('[data-ev-panel="walkthrough"]')!;
  const filesPanel = page.querySelector<HTMLElement>('[data-ev-panel="files"]')!;
  const walkthroughItems = Array.from(
    page.querySelectorAll<HTMLElement>('[data-ev-item="walkthrough"]'),
  );
  const fileItems = Array.from(page.querySelectorAll<HTMLElement>('[data-ev-item="files"]'));

  let activeMode: 'walkthrough' | 'files' = 'walkthrough';
  let activeExt: 'all' | 'source' | 'header' = 'all';
  let activeRepo = '';
  let activeCat = 'all';
  let activeType = 'all';
  let query = '';

  // Hydrate initial filters from URL query
  const initParams = new URLSearchParams(window.location.search);
  if (initParams.get('mode') === 'files') activeMode = 'files';
  const initExt = initParams.get('ext') || 'all';
  if (initExt === 'source' || initExt === 'header') activeExt = initExt;
  const initRepo = (initParams.get('repo') || '').toLowerCase();
  if (initRepo && repoBtns.some((b) => b.dataset.evRepoBtn === initRepo)) {
    activeRepo = initRepo;
  }
  const initCat = initParams.get('cat') || 'all';
  if (catBtns.some((b) => b.dataset.evCat === initCat)) {
    activeCat = initCat;
  }
  const initType = initParams.get('type') || 'all';
  if (typeBtns.some((b) => b.dataset.evType === initType)) {
    activeType = initType;
  }
  const facets = page.querySelector<HTMLDetailsElement>('[data-source-facets]');
  if (facets && window.matchMedia('(max-width: 63.99rem)').matches) {
    facets.open = activeCat !== 'all' || activeType !== 'all';
  }
  const initQ = initParams.get('q') || '';
  if (initQ) {
    query = initQ;
    searchInput.value = initQ;
  }

  function applyFilters(syncUrl = true) {
    const q = query.trim().replace(/\s+/g, ' ').toLowerCase();
    const isFiles = activeMode === 'files';
    walkthroughPanel.hidden = isFiles;
    filesPanel.hidden = !isFiles;

    const list = isFiles ? fileItems : walkthroughItems;
    let visible = 0;

    for (const el of list) {
      const repoOk = !activeRepo || el.dataset.repo === activeRepo;
      const extOk = activeExt === 'all' || el.dataset.ext === activeExt;
      const itemCats = isFiles
        ? (el.dataset.categories || '').split(',').filter(Boolean)
        : el.dataset.category
          ? [el.dataset.category]
          : [];
      const catOk = activeCat === 'all' || itemCats.includes(activeCat);
      const itemTypes = (el.dataset.types || '').split(',').filter(Boolean);
      const typeOk = activeType === 'all' || itemTypes.includes(activeType);
      const queryOk = !q || (el.dataset.search || '').includes(q);
      const show = repoOk && extOk && catOk && typeOk && queryOk;
      el.hidden = !show;
      if (show) visible++;
    }

    modeBtns.forEach((btn) => {
      const on = btn.dataset.evMode === activeMode;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    extBtns.forEach((btn) => {
      const on = btn.dataset.evExt === activeExt;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    repoBtns.forEach((btn) => {
      const on = Boolean(activeRepo) && btn.dataset.evRepoBtn === activeRepo;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    catBtns.forEach((btn) => {
      const on = btn.dataset.evCat === activeCat;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    if (driverToggleBtn) {
      const on = activeCat === '外设驱动';
      driverToggleBtn.classList.toggle('is-active', on);
      driverToggleBtn.setAttribute('aria-pressed', String(on));
    }
    typeBtns.forEach((btn) => {
      const on = btn.dataset.evType === activeType;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });

    const isFiltered =
      Boolean(activeRepo) ||
      activeExt !== 'all' ||
      activeCat !== 'all' ||
      activeType !== 'all' ||
      Boolean(q);
    countEl.textContent = `显示 ${visible} / ${list.length}`;
    resetBtn.hidden = !isFiltered;
    emptyEl.hidden = visible > 0;
    syncBulkToggle(scopeEl);

    if (syncUrl) {
      const url = new URL(window.location.href);
      if (activeMode === 'files') url.searchParams.set('mode', 'files');
      else url.searchParams.delete('mode');
      if (activeExt !== 'all') url.searchParams.set('ext', activeExt);
      else url.searchParams.delete('ext');
      if (activeRepo) url.searchParams.set('repo', activeRepo);
      else url.searchParams.delete('repo');
      if (activeCat !== 'all') url.searchParams.set('cat', activeCat);
      else url.searchParams.delete('cat');
      if (activeType !== 'all') url.searchParams.set('type', activeType);
      else url.searchParams.delete('type');
      if (q) url.searchParams.set('q', query.trim());
      else url.searchParams.delete('q');
      window.history.replaceState(null, '', url);
    }
  }

  modeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeMode = btn.dataset.evMode === 'files' ? 'files' : 'walkthrough';
      applyFilters(true);
    });
  });

  extBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.evExt;
      activeExt = val === 'source' || val === 'header' ? val : 'all';
      applyFilters(true);
    });
  });

  repoBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.evRepoBtn || '';
      activeRepo = activeRepo === next ? '' : next;
      applyFilters(true);
    });
  });

  catBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeCat = btn.dataset.evCat || 'all';
      applyFilters(true);
    });
  });

  if (driverToggleBtn) {
    driverToggleBtn.addEventListener('click', () => {
      activeCat = activeCat === '外设驱动' ? 'all' : '外设驱动';
      applyFilters(true);
    });
  }

  typeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeType = btn.dataset.evType || 'all';
      applyFilters(true);
    });
  });

  searchInput.addEventListener('input', () => {
    query = searchInput.value;
    applyFilters(true);
  });

  resetBtn.addEventListener('click', () => {
    activeRepo = '';
    activeExt = 'all';
    activeCat = 'all';
    activeType = 'all';
    query = '';
    searchInput.value = '';
    applyFilters(true);
  });

  // File-to-walkthrough jump handler
  page.addEventListener('click', (event) => {
    const target = event.target as HTMLElement | null;
    if (!target) return;

    const jumpBtn = target.closest<HTMLButtonElement>('[data-ev-jump-anchor]');
    if (jumpBtn) {
      const anchorId = jumpBtn.dataset.evJumpAnchor || '';
      if (!anchorId) return;
      activeMode = 'walkthrough';
      applyFilters(true);
      const card = page.querySelector<HTMLElement>(`#anchor-${CSS.escape(anchorId)}`);
      if (card) {
        if (card.hidden) {
          activeRepo = '';
          activeExt = 'all';
          activeCat = 'all';
          activeType = 'all';
          query = '';
          searchInput.value = '';
          applyFilters(true);
        }
        const codeBox = card.querySelector<HTMLDetailsElement>('[data-c-code-box]');
        if (codeBox) {
          codeBox.open = true;
        }
        card.scrollIntoView({ behavior: 'smooth', block: 'center' });
        card.classList.add('is-jump-flash');
        window.setTimeout(() => card.classList.remove('is-jump-flash'), 1600);
      }
    }
  });

  applyFilters(false);
}
