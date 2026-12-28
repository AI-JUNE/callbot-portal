// 확인용: admin.html 에서 tableCsv 함수 본문을 보여 준다(읽기만)
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
const a = h.indexOf('function tableCsv');
console.log(h.slice(a, a + 1500));
const b = h.indexOf('tableCsv(', a + 20);
let i = 0, p = 0;
while ((p = h.indexOf('tableCsv(', p + 1)) >= 0 && i < 20) { i++; console.log('USE', p, h.slice(Math.max(0, p - 80), p + 60).replace(/\n/g, ' ')); }
