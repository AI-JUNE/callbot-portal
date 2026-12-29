// public/*.html 이 부르는 /api/... 주소가 api/*.py 나 vercel.json 경로로 있는지 본다(읽기만).
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..');
const pub = path.join(root, 'public');
const vercel = (() => { try { return JSON.parse(fs.readFileSync(path.join(root, 'vercel.json'), 'utf8')); } catch (e) { return {}; } })();
const srcs = (vercel.rewrites || []).concat(vercel.routes || []).map(r => (r.source || r.src || ''));
const apiFiles = new Set(fs.readdirSync(path.join(root, 'api')).filter(f => f.endsWith('.py')).map(f => f.slice(0, -3)));
console.log('api 파일 수', apiFiles.size, '경로 규칙 수', srcs.length);
for (const f of fs.readdirSync(pub).filter(f => f.endsWith('.html'))) {
  const html = fs.readFileSync(path.join(pub, f), 'utf8');
  const re = /['"`](\/api\/[A-Za-z0-9_\-\/]+)/g;
  let m; const seen = new Map();
  while ((m = re.exec(html))) {
    const u = m[1].replace(/\/$/, '');
    const name = u.slice(5).split('/')[0];
    const ok = apiFiles.has(name) || srcs.some(s => s === u || s.startsWith(u + '/') || s.startsWith(u + '(') || (s.includes(':') && u.startsWith(s.split(':')[0])));
    if (!ok) seen.set(u, (seen.get(u) || 0) + 1);
  }
  console.log(f + ': ' + (seen.size ? [...seen].map(([k, v]) => k + 'x' + v).join(', ') : '문제 없음'));
}
