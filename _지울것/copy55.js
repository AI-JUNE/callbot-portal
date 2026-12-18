const fs = require('fs');
const p = 'public/admin.html';
let s = fs.readFileSync(p, 'utf8');
const counts = {};
for (const sym of ['⚡ ', '➕ ', '⬆ ', '⏳ ', '⏹ ']) {
  const n = s.split(sym).length - 1;
  counts[sym] = n;
  s = s.split(sym).join('');
}
const a = "<span class=\"tag neu\">녹음 '+(e.recording_live?'ON, 녹음 고지 필요':'OFF, 녹음 언급 금지')";
const b = "<span class=\"tag neu\">녹취 '+(e.recording_live?'ON, 녹취 고지 필요':'OFF, 녹취 언급 금지')";
counts['녹취'] = s.split(a).length - 1;
s = s.split(a).join(b);
fs.writeFileSync(p, s, 'utf8');
console.log(JSON.stringify(counts));
