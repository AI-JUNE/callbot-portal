const fs = require('fs');
const t = fs.readFileSync('D:/Desktop/GOWON/Dev/_자동개발/prompts/_전서비스과제_1224.md', 'utf8').split('\n');
const want = process.argv.slice(2).map(Number);
for (const n of want) console.log(n, t[n - 1], '\n');
