// 확인용: 과제 표에서 C5, C8, C11 줄의 상태 칸만 보여 준다(읽기만)
const fs = require('fs');
const lines = fs.readFileSync(process.argv[2], 'utf8').split('\n');
for (const l of lines) {
  const m = /^\| (C5|C8|C11) \|/.exec(l);
  if (!m) continue;
  const cells = l.split(' | ');
  console.log(m[1], '=>', cells[3]);
}
