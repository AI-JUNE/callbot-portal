const fs = require('fs');
const t = fs.readFileSync('D:/Desktop/GOWON/Dev/_자동개발/prompts/_전서비스과제_1224.md', 'utf8').split('\n');
for (let i = 39; i < 93; i++) {
  const c = t[i].split('|');
  if (c.length < 6) continue;
  console.log((i + 1) + ' ' + c[1].trim() + ' :: ' + c[2].trim().slice(0, 60) + ' :: ' + c[4].trim().slice(0, 90) + ' :: ' + c[5].trim());
}
