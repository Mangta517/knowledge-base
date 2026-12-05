export {};

const box = document.querySelector<HTMLElement>('.kb-notfound[data-aliases]');
if (box) {
  const base = box.dataset.base || '';
  let aliases: Record<string, string> = {};
  try {
    aliases = JSON.parse(box.dataset.aliases || '{}');
  } catch {
    aliases = {};
  }

  let relPath = window.location.pathname;
  try {
    relPath = decodeURIComponent(relPath);
  } catch {
    // Malformed percent-encoding: keep raw pathname without crashing 404 interactions
  }
  relPath = relPath.replace(/\/{2,}/g, '/');

  const lowerPath = relPath.toLowerCase();
  const lowerBase = base.toLowerCase();
  if (lowerBase && (lowerPath === lowerBase || lowerPath.startsWith(`${lowerBase}/`))) {
    relPath = relPath.slice(base.length) || '/';
  }

  const key = relPath.toLowerCase();
  const candidate = Object.hasOwn(aliases, key) ? aliases[key] : undefined;
  if (
    typeof candidate === 'string' &&
    candidate.startsWith('/') &&
    !candidate.startsWith('//') &&
    candidate !== window.location.pathname
  ) {
    const status = box.querySelector<HTMLElement>('[data-nf-status]');
    if (status) {
      status.textContent = '检测到大小写或短路径别名，正在自动跳转至目标文档…';
    }
    window.location.replace(`${candidate}${window.location.search}${window.location.hash}`);
  }
}
