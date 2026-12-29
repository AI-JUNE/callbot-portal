// C49, C50 다시 봄: 옛 판(HEAD 의 admin.html)으로 새 시험 입력을 돌려 결함을 먼저 재현한다.
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const old = execFileSync('git', ['show', 'HEAD:public/admin.html'], { encoding: 'utf8', maxBuffer: 64 << 20 });
const f = path.join(__dirname, 'admin_head.html');
fs.writeFileSync(f, old);
for (const h of ['console_chat_limit_harness.js', 'console_kb_limit_harness.js']) {
  try {
    const out = JSON.parse(execFileSync(process.execPath, [path.join(__dirname, '..', 'tests', h), f], { encoding: 'utf8' }));
    const pick = {};
    for (const k of ['emoji_edge', 'srv_old_item', 'call_full', 'none_kms', 'none_sllm']) if (k in out) pick[k] = out[k];
    if (out.big) pick.note = out.big.html;
    console.log(h, JSON.stringify(pick));
  } catch (e) { console.log(h, '실패', String(e.stderr || e.message).slice(0, 300)); }
}
fs.unlinkSync(f);
