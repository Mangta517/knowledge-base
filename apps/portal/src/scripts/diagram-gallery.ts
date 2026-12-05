export {};

const page = document.querySelector<HTMLElement>('[data-diagrams-page]');
if (page) {
  const kindBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-dg-kind]'));
  const docTypeBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-dg-doc-type]'));
  const colBtns = Array.from(page.querySelectorAll<HTMLButtonElement>('[data-dg-cols]'));
  const gridEl = page.querySelector<HTMLElement>('[data-dg-grid]')!;
  const searchInput = page.querySelector<HTMLInputElement>('[data-dg-search]')!;
  const countEl = page.querySelector<HTMLElement>('[data-dg-count]')!;
  const resetBtn = page.querySelector<HTMLButtonElement>('[data-dg-reset]')!;
  const emptyEl = page.querySelector<HTMLElement>('[data-dg-empty]')!;
  const cards = Array.from(page.querySelectorAll<HTMLElement>('[data-dg-card]'));

  let activeKind = 'all';
  let activeDocType = 'all';
  let cols: '1' | '2' = '2';
  let query = '';

  const initParams = new URLSearchParams(window.location.search);
  const initKind = initParams.get('kind') || 'all';
  if (kindBtns.some((b) => b.dataset.dgKind === initKind)) activeKind = initKind;
  const initDoc = initParams.get('type') || 'all';
  if (docTypeBtns.some((b) => b.dataset.dgDocType === initDoc)) activeDocType = initDoc;
  if (initParams.get('cols') === '1') cols = '1';
  const initQ = initParams.get('q') || '';
  if (initQ) {
    query = initQ;
    searchInput.value = initQ;
  }

  function apply(syncUrl = true) {
    const q = query.trim().toLowerCase();
    let visible = 0;

    for (const card of cards) {
      const kindOk = activeKind === 'all' || card.dataset.kind === activeKind;
      const docOk = activeDocType === 'all' || card.dataset.docType === activeDocType;
      const queryOk = !q || (card.dataset.search || '').includes(q);
      const show = kindOk && docOk && queryOk;
      card.hidden = !show;
      if (show) visible++;
    }

    gridEl.classList.toggle('is-single-col', cols === '1');
    kindBtns.forEach((btn) => {
      const on = btn.dataset.dgKind === activeKind;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    docTypeBtns.forEach((btn) => {
      const on = btn.dataset.dgDocType === activeDocType;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    colBtns.forEach((btn) => {
      const on = btn.dataset.dgCols === cols;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    });

    const isFiltered = activeKind !== 'all' || activeDocType !== 'all' || Boolean(q);
    countEl.textContent = `显示 ${visible} / ${cards.length}`;
    resetBtn.hidden = !isFiltered;
    emptyEl.hidden = visible > 0;

    if (syncUrl) {
      const url = new URL(window.location.href);
      if (activeKind !== 'all') url.searchParams.set('kind', activeKind);
      else url.searchParams.delete('kind');
      if (activeDocType !== 'all') url.searchParams.set('type', activeDocType);
      else url.searchParams.delete('type');
      if (cols === '1') url.searchParams.set('cols', '1');
      else url.searchParams.delete('cols');
      if (q) url.searchParams.set('q', query.trim());
      else url.searchParams.delete('q');
      window.history.replaceState(null, '', url);
    }
  }

  kindBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeKind = btn.dataset.dgKind || 'all';
      apply(true);
    });
  });

  docTypeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeDocType = btn.dataset.dgDocType || 'all';
      apply(true);
    });
  });

  colBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      cols = btn.dataset.dgCols === '1' ? '1' : '2';
      apply(true);
    });
  });

  searchInput.addEventListener('input', () => {
    query = searchInput.value;
    apply(true);
  });

  resetBtn.addEventListener('click', () => {
    activeKind = 'all';
    activeDocType = 'all';
    query = '';
    searchInput.value = '';
    apply(true);
  });

  apply(false);
}
