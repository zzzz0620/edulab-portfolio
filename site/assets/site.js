(() => {
  const p = window.PORTFOLIO_PROFILE || {};
  document.querySelectorAll('[data-owner]').forEach(el => { if (p.name) el.textContent = p.name; });
  const safeHttps = value => { try { const u = new URL(value); return u.protocol === 'https:' ? u.href : ''; } catch { return ''; } };
  const repo = safeHttps(p.repository);
  if (repo) document.querySelectorAll('.source-link').forEach(el => {
    el.href = repo.replace(/\/$/, '') + '/tree/main/' + el.dataset.source;
    el.textContent = '查看源码 ↗';
  });
  const github = document.getElementById('github-link');
  if (github && safeHttps(p.github)) { github.hidden = false; github.href = safeHttps(p.github); }
  for (const key of ['name','education','direction','availability','universityContribution','k12Contribution']) {
    document.querySelectorAll(`[data-profile="${key}"]`).forEach(el => { if (p[key]) el.textContent = p[key]; });
  }
  if (p.email && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(p.email)) {
    document.querySelectorAll('[data-email]').forEach(el => { el.hidden = false; el.textContent = p.email; el.href = 'mailto:' + p.email; });
  }
  document.querySelector('[data-print]')?.addEventListener('click', () => window.print());
})();
