// 옛 판(HEAD 의 admin.html)으로 새 시험 틀을 돌린다.
'use strict';
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const root = path.join(__dirname, '..');
const old = execFileSync('git', ['show', 'HEAD:public/admin.html'], { cwd: root, maxBuffer: 64 << 20 });
const p = path.join(__dirname, 'admin_old.html');
fs.writeFileSync(p, old);
// 옛 판에는 lsnSeq 가 없다
const r = execFileSync(process.execPath, [path.join(root, 'tests', 'console_quick_say_harness.js'), p], { encoding: 'utf8' });
console.log(r);
