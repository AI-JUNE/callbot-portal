// public/*.html 의 내부 링크(href, src, action)가 실제 파일을 가리키는지 본다(읽기만).
const fs = require('fs');
const path = require('path');
const pub = path.join(__dirname, '..', 'public');
const vercel = (() => { try { return JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'vercel.json'), 'utf8')); } catch (e) { return {}; } })();
const rewrites = (vercel.rewrites || []).map(r => r.source).concat((vercel.redirects || []).map(r => r.source));
const files = fs.readdirSync(pub).filter(f => f.endsWith('.html'));
for (const f of files) {
  const html = fs.readFileSync(path.join(pub, f), 'utf8');
  const re = /(?:href|src|action)\s*=\s*"([^"]+)"/g;
  let m; const bad = new Set();
  while ((m = re.exec(html))) {
    let u = m[1];
    if (/^(https?:|mailto:|tel:|#|javascript:|data:|\$\{|\{)/.test(u) || u.includes('${') || u.includes("'+")) continue;
    u = u.split('#')[0].split('?')[0];
    if (!u) continue;
    if (u.startsWith('/api/')) {
      const name = u.slice(5).split('/')[0];
      if (!fs.existsSync(path.join(__dirname, '..', 'api', name + '.py'))) bad.add(u + ' (api 없음)');
      continue;
    }
    const p = u.startsWith('/') ? path.join(pub, u) : path.join(pub, u);
    if (fs.existsSync(p) || fs.existsSync(p + '.html') || fs.existsSync(path.join(p, 'index.html'))) continue;
    if (rewrites.some(s => s === u || s.startsWith(u))) continue;
    bad.add(u);
  }
  console.log(f + ': ' + (bad.size ? [...bad].join(', ') : '문제 없음'));
}
