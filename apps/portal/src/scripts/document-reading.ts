import './document-tables';

// 1. Copy SHA buttons
document.querySelectorAll<HTMLButtonElement>('.kb-copy-btn[data-copy-text]').forEach((btn) => {
  if (btn.dataset.bound === '1') return;
  btn.dataset.bound = '1';
  const original = btn.textContent || '复制 SHA';
  let timer: number | undefined;
  btn.addEventListener('click', async () => {
    const value = btn.dataset.copyText || '';
    if (!value) return;
    try {
      await navigator.clipboard.writeText(value);
      btn.textContent = '已复制 ✓';
      btn.classList.add('is-copied');
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        btn.textContent = original;
        btn.classList.remove('is-copied');
      }, 1800);
    } catch {
      btn.textContent = value.slice(0, 12) + '…';
    }
  });
});

// 2. Reading Progress Bar on Doc Pages
const readingBar = document.querySelector<HTMLElement>('[data-reading-bar]');
if (readingBar) {
  const updateProgress = () => {
    const docEl = document.documentElement;
    const scrollable = docEl.scrollHeight - docEl.clientHeight;
    const ratio = scrollable > 40 ? Math.min(1, Math.max(0, window.scrollY / scrollable)) : 0;
    readingBar.style.transform = `scaleX(${ratio.toFixed(4)})`;
  };
  window.addEventListener('scroll', updateProgress, { passive: true });
  window.addEventListener('resize', updateProgress, { passive: true });
  updateProgress();
}
