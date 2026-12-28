// 페이지 안 링크(#id)가 실제로 있는 id 로 가는지 본다. 읽기만 한다.
const fs = require('fs');
for (const f of ['public/index.html', 'public/admin.html', 'public/console.html']) {
  const h = fs.readFileSync(f, 'utf8');
  const ids = new Set([...h.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
  const hrefs = [...h.matchAll(/href="#([^"]+)"/g)].map((m) => m[1]);
  const miss = [...new Set(hrefs.filter((x) => !ids.has(x)))];
  console.log(f, 'links', hrefs.length, 'missing', JSON.stringify(miss));
}
