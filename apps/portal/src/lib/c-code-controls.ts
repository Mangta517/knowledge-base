/**
 * Shared client-side expand/collapse and copy controls for CSourceCard code blocks.
 * Bundled as a standard ES module by Astro/Vite (no inline scripts; CSP compliant).
 */

function getVisibleCodeBoxes(scope: HTMLElement): HTMLDetailsElement[] {
  return Array.from(scope.querySelectorAll<HTMLDetailsElement>('[data-c-code-box]')).filter((box) => {
    const card = box.closest<HTMLElement>('[data-ev-item]');
    const panel = box.closest<HTMLElement>('[data-ev-panel]');
    return !card?.hidden && !panel?.hidden;
  });
}

export function syncBulkToggle(scope: HTMLElement): void {
  const bulkBtn = scope.querySelector<HTMLButtonElement>('[data-c-toggle-all]');
  if (!bulkBtn) {
    return;
  }
  const boxes = getVisibleCodeBoxes(scope);
  if (boxes.length === 0) {
    bulkBtn.hidden = true;
    return;
  }
  bulkBtn.hidden = false;
  const allOpen = boxes.every((box) => box.open);
  bulkBtn.setAttribute('aria-pressed', String(allOpen));
  if (allOpen) {
    bulkBtn.textContent = '收起全部代码';
  } else {
    bulkBtn.textContent = '展开全部代码';
  }
}

function handleCCodeClick(scope: HTMLElement, target: HTMLElement): void {
  const bulkBtn = target.closest<HTMLButtonElement>('[data-c-toggle-all]');
  if (bulkBtn) {
    const boxes = getVisibleCodeBoxes(scope);
    const shouldOpen = !boxes.every((box) => box.open);
    boxes.forEach((box) => {
      box.open = shouldOpen;
    });
    syncBulkToggle(scope);
    return;
  }

  const closeBtn = target.closest<HTMLButtonElement>('[data-c-close]');
  if (closeBtn) {
    const box = closeBtn.closest<HTMLDetailsElement>('[data-c-code-box]');
    if (box) {
      box.open = false;
      box.querySelector('summary')?.focus();
    }
    return;
  }

  const copyBtn = target.closest<HTMLButtonElement>('[data-c-copy]');
  if (copyBtn) {
    const box = copyBtn.closest<HTMLElement>('[data-c-code-box]');
    if (!box) {
      return;
    }
    const rawCode = Array.from(box.querySelectorAll<HTMLElement>('.kb-c-line-code'))
      .map((el) => (el.textContent || '').replace(/\u200B/g, ''))
      .join('\n');
    if (!rawCode) {
      return;
    }
    const original = copyBtn.dataset.origLabel || copyBtn.textContent || '复制 C 代码';
    copyBtn.dataset.origLabel = original;
    navigator.clipboard
      .writeText(rawCode)
      .then(() => {
        copyBtn.textContent = '已复制 ✓';
        copyBtn.classList.add('is-copied');
        window.setTimeout(() => {
          copyBtn.textContent = original;
          copyBtn.classList.remove('is-copied');
        }, 1800);
      })
      .catch(() => {
        copyBtn.textContent = '复制失败';
        window.setTimeout(() => {
          copyBtn.textContent = original;
        }, 1600);
      });
  }
}

export function bindCCodeControls(scope: HTMLElement): void {
  if (scope.dataset.cBound === '1') {
    return;
  }
  scope.dataset.cBound = '1';
  scope.querySelectorAll<HTMLElement>('[data-c-copy], [data-c-fold]').forEach((control) => {
    control.hidden = false;
  });
  scope.addEventListener('click', (event) => {
    if (event.target instanceof HTMLElement) {
      handleCCodeClick(scope, event.target);
    }
  });
  scope.addEventListener('toggle', (event) => {
    if (event.target instanceof HTMLDetailsElement && event.target.hasAttribute('data-c-code-box')) {
      syncBulkToggle(scope);
    }
  }, true);
  syncBulkToggle(scope);
}
