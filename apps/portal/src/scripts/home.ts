export {};

const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function runWithTransition(mutate: () => void) {
  const docWithVt = document as Document & {
    startViewTransition?: (cb: () => void) => unknown;
  };
  if (!reducedMotion && typeof docWithVt.startViewTransition === 'function') {
    docWithVt.startViewTransition(mutate);
  } else {
    mutate();
  }
}

// 3. Interactive Project Matrix Filtering with View Transitions & Stagger Pop
const matrix = document.querySelector<HTMLElement>('[data-project-matrix]');
if (matrix) {
  const filterBar = matrix.querySelector<HTMLElement>('[data-filter-bar]')!;
  const resetBtn = matrix.querySelector<HTMLButtonElement>('[data-filter-reset]')!;
  const countEl = matrix.querySelector<HTMLElement>('[data-project-count]')!;
  const emptyEl = matrix.querySelector<HTMLElement>('[data-project-empty]')!;
  const cards = Array.from(matrix.querySelectorAll<HTMLElement>('[data-project-card]'));
  const tierBtns = Array.from(matrix.querySelectorAll<HTMLButtonElement>('[data-tier-filter]'));
  const techBtns = Array.from(matrix.querySelectorAll<HTMLButtonElement>('[data-tech-filter]'));
  const cardTechBtns = Array.from(matrix.querySelectorAll<HTMLButtonElement>('[data-card-tech]'));
  const extraToggle = matrix.querySelector<HTMLButtonElement>('[data-toggle-extra-tech]');
  const extraChips = Array.from(matrix.querySelectorAll<HTMLButtonElement>('.kb-extra-tech'));

  let activeTier = 'all';
  let activeTech = '';
  let extraExpanded = false;

  function expandExtrasIfNeeded() {
    if (!activeTech || extraExpanded) return;
    const isExtra = extraChips.some((c) => c.dataset.techFilter === activeTech);
    if (isExtra) {
      extraExpanded = true;
      extraChips.forEach((c) => (c.hidden = false));
      if (extraToggle) extraToggle.textContent = '收起';
    }
  }

  function updateDomFilter(syncUrl = true, animateCards = false) {
    expandExtrasIfNeeded();
    let visibleCount = 0;

    for (const card of cards) {
      const tier = card.dataset.tier || '';
      const techs: string[] = JSON.parse(card.dataset.techs || '[]');
      const matchTier = activeTier === 'all' || tier === activeTier;
      const matchTech = !activeTech || techs.includes(activeTech);
      const show = matchTier && matchTech;
      card.hidden = !show;
      if (show) {
        if (animateCards && !reducedMotion) {
          card.style.setProperty('--filter-idx', String(visibleCount));
          card.classList.remove('is-pop-in');
          void card.offsetWidth;
          card.classList.add('is-pop-in');
        }
        visibleCount++;
      }
    }

    tierBtns.forEach((b) => {
      const on = b.dataset.tierFilter === activeTier;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', String(on));
    });

    techBtns.forEach((b) => {
      const on = b.dataset.techFilter === activeTech;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', String(on));
    });

    cardTechBtns.forEach((b) => {
      b.classList.toggle('is-active', Boolean(activeTech) && b.dataset.cardTech === activeTech);
    });

    const isFiltered = activeTier !== 'all' || Boolean(activeTech);
    countEl.textContent = isFiltered ? `${visibleCount}/${cards.length}` : String(cards.length);
    resetBtn.hidden = !isFiltered;
    emptyEl.hidden = visibleCount > 0;

    if (syncUrl) {
      const url = new URL(window.location.href);
      if (activeTier !== 'all') url.searchParams.set('tier', activeTier);
      else url.searchParams.delete('tier');
      if (activeTech) url.searchParams.set('tech', activeTech);
      else url.searchParams.delete('tech');
      window.history.replaceState(null, '', url);
    }
  }

  function applyFilter(syncUrl = true) {
    if (syncUrl) {
      runWithTransition(() => updateDomFilter(true, true));
    } else {
      updateDomFilter(false, false);
    }
  }

  const params = new URLSearchParams(window.location.search);
  const initTier = params.get('tier');
  const initTech = params.get('tech');
  if (initTier && tierBtns.some((b) => b.dataset.tierFilter === initTier)) {
    activeTier = initTier;
  }
  if (initTech && techBtns.some((b) => b.dataset.techFilter === initTech)) {
    activeTech = initTech;
  }

  tierBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeTier = btn.dataset.tierFilter || 'all';
      applyFilter();
    });
  });

  techBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const t = btn.dataset.techFilter || '';
      activeTech = activeTech === t ? '' : t;
      applyFilter();
    });
  });

  cardTechBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const t = btn.dataset.cardTech || '';
      activeTech = activeTech === t ? '' : t;
      applyFilter();
    });
  });

  resetBtn.addEventListener('click', () => {
    activeTier = 'all';
    activeTech = '';
    applyFilter();
  });

  if (extraToggle) {
    const labelClosed = extraToggle.textContent || '更多';
    extraToggle.addEventListener('click', () => {
      extraExpanded = !extraExpanded;
      extraChips.forEach((c) => (c.hidden = !extraExpanded));
      extraToggle.textContent = extraExpanded ? '收起' : labelClosed;
    });
  }

  filterBar.hidden = false;
  applyFilter(false);
}

// 4. Cross-project Library Pill Tabs with Animated Transitions & All-Notes View
const librarySection = document.querySelector<HTMLElement>('.kb-library-section');
const tablist = document.querySelector<HTMLElement>('.kb-tabs');
let selectLibraryAll: (() => void) | null = null;
if (tablist && librarySection) {
  const tabs = Array.from(tablist.querySelectorAll<HTMLButtonElement>('button'));
  const panels = Array.from(librarySection.querySelectorAll<HTMLElement>('.kb-category'));

  function selectTab(active: number, animate = false, syncUrl = false) {
    const targetTab = tabs[active];
    if (!targetTab) return;
    const isAll = targetTab.dataset.tabAll === '1';
    const targetPanelId = targetTab.getAttribute('aria-controls') || '';

    const apply = () => {
      librarySection!.classList.toggle('is-all-view', isAll);
      tabs.forEach((tab, index) => {
        const selected = index === active;
        tab.setAttribute('aria-selected', String(selected));
        tab.tabIndex = selected ? 0 : -1;
      });
      panels.forEach((panel) => {
        panel.hidden = isAll ? false : panel.id !== targetPanelId;
      });
    };
    if (animate) runWithTransition(apply);
    else apply();
    if (syncUrl && targetTab.id) {
      const url = new URL(window.location.href);
      url.hash = targetTab.id;
      window.history.replaceState(null, '', url);
    }
  }

  tablist.setAttribute('role', 'tablist');
  tabs.forEach((tab, index) => {
    tab.setAttribute('role', 'tab');
    if (tab.dataset.tabAll !== '1') {
      const panel = document.getElementById(tab.getAttribute('aria-controls') || '');
      if (panel) {
        panel.setAttribute('role', 'tabpanel');
        panel.setAttribute('aria-labelledby', tab.id);
      }
    }
    tab.addEventListener('click', () => selectTab(index, true, true));
    tab.addEventListener('keydown', (event) => {
      const nextIndex = {
        ArrowLeft: (index - 1 + tabs.length) % tabs.length,
        ArrowRight: (index + 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      }[event.key];
      if (nextIndex === undefined) return;
      event.preventDefault();
      selectTab(nextIndex, true, true);
      tabs[nextIndex].focus();
    });
  });

  const allTabIdx = tabs.findIndex((t) => t.dataset.tabAll === '1');
  if (allTabIdx !== -1) {
    selectLibraryAll = () => selectTab(allTabIdx, true, true);
  }

  const syncFromHash = () => {
    const rawHash = window.location.hash.replace(/^#/, '');
    if (!rawHash) return false;
    if (rawHash === 'all' || rawHash === 'kb-tab-all' || rawHash === 'kb-panel-all') {
      if (allTabIdx !== -1) {
        selectTab(allTabIdx, false);
        return true;
      }
    }
    const idx = tabs.findIndex((tab) => {
      const ctrl = tab.getAttribute('aria-controls') || '';
      return tab.id === rawHash || ctrl === rawHash || `kb-panel-${rawHash}` === ctrl;
    });
    if (idx !== -1) {
      selectTab(idx, false);
      return true;
    }
    return false;
  };

  if (!syncFromHash()) {
    selectTab(0, false, false);
  }
  window.addEventListener('hashchange', () => {
    if (!window.location.hash) {
      selectTab(0, false, false);
    } else {
      syncFromHash();
    }
  });
  tablist.hidden = false;
}

// 5. Metric Card In-Page Jump Actions (reset filters / expand all 12 cross-project notes)
function flashSectionHeading(el: HTMLElement | null) {
  if (!el) return;
  el.classList.remove('is-jump-flash');
  void el.offsetWidth;
  el.classList.add('is-jump-flash');
  window.setTimeout(() => el.classList.remove('is-jump-flash'), 1200);
}

document.querySelectorAll<HTMLAnchorElement>('[data-metric-jump]').forEach((cardLink) => {
  cardLink.addEventListener('click', (e) => {
    const targetKind = cardLink.dataset.metricJump;
    if (targetKind === 'projects') {
      const resetBtn = document.querySelector<HTMLButtonElement>('[data-filter-reset]');
      if (resetBtn && !resetBtn.hidden) {
        resetBtn.click();
      }
      const heading = document.getElementById('kb-projects');
      if (heading) {
        e.preventDefault();
        heading.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
        window.history.replaceState(null, '', '#kb-projects');
        flashSectionHeading(heading);
      }
    } else if (targetKind === 'library') {
      if (selectLibraryAll) {
        selectLibraryAll();
      }
      const heading = document.getElementById('kb-library');
      if (heading) {
        e.preventDefault();
        heading.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
        if (!selectLibraryAll) {
          window.history.replaceState(null, '', '#kb-library');
        }
        flashSectionHeading(heading);
      }
    }
  });
});
