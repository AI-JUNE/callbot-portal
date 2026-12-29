const fs = require('fs');
const t = fs.readFileSync('D:/Desktop/GOWON/Dev/_자동개발/prompts/_전서비스과제_1224.md', 'utf8').split('\n');
const start = t.findIndex(l => l.startsWith('## callbot-night-auto-dev'));
const end = t.findIndex((l, i) => i > start && l.startsWith('## '));
for (let i = start; i < end; i++) {
  const l = t[i];
  if (!l.startsWith('|')) { console.log(i + 1, l.slice(0, 300)); continue; }
  const cells = l.split('|').map(s => s.trim());
  console.log(i + 1, cells.slice(1, 3).map(s => s.slice(0, 60)).join(' | '), ' || ', cells.slice(-3).map(s => s.slice(0, 120)).join(' | '));
}
