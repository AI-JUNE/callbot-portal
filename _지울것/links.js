const fs = require('fs');
const path = require('path');
for (const f of ['index.html', 'privacy.html', 'terms.html', 'admin.html', 'lp.html', 'console.html']) {
  const s = fs.readFileSync(path.join('public', f), 'utf8');
  const ids = new Set([...s.matchAll(/\sid=["']([^"']+)["']/g)].map(m => m[1]));
  const hrefs = [...s.matchAll(/href=["']([^"']*)["']/g)].map(m => m[1]);
  for (const h of hrefs) {
    if (h.startsWith('#')) { if (h.length > 1 && !ids.has(h.slice(1))) console.log(f, 'missing anchor', h); }
    else if (!/^(https?:|mailto:|tel:|javascript:|data:)/.test(h)) {
      const p = h.split('#')[0].split('?')[0];
      if (!p) continue;
      const full = path.join('public', p.replace(/^\//, ''));
      if (!fs.existsSync(full) && !fs.existsSync(full + '.html')) console.log(f, 'missing file', h);
    }
  }
  const mails = [...s.matchAll(/mailto:([^"'?]+)/g)].map(m => m[1]);
  const tels = [...s.matchAll(/tel:([^"']+)/g)].map(m => m[1]);
  console.log(f, 'mailto', [...new Set(mails)].join(','), 'tel', [...new Set(tels)].join(','));
}
