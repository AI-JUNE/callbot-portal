// C20 콘솔 안부 확인(admin.html 의 wbRun, wbSpec, wbRecent, wbFail) 실패 화면 — 가짜 응답으로 돌린다(발신, 웹훅 없음).
// 사용: node tests/console_wellbeing_fail_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('function wbEsc(', 'function dcEsc(');

const prelude = `
const fetch=(...a)=>F.impl(...a);
function mk(id){return {id,value:'',innerHTML:'',textContent:'',disabled:false,style:{},attrs:{},setAttribute(k,v){this.attrs[k]=v;},removeAttribute(k){delete this.attrs[k];},focus(){}};}
const els={};
const document={getElementById(id){return els[id]=els[id]||mk(id);}};
`;
const tail = `
return {wbRun,wbSpec,wbRecent,el:(id)=>document.getElementById(id)};`;

function env(impl, fastTimeout) {
  const F = { impl };
  // C20 다시 봄: 시간 제한 시험은 40초를 기다리지 않도록 30ms 로 줄인다
  return new Function('F', prelude + code + (fastTimeout ? '\nWB_TIMEOUT_MS=30;' : '') + tail)(F);
}
// 답하지 않는 서버: signal 이 끊으면 그때 실패
const hang = async (u, opt) => new Promise((_, rej) => {
  if (opt && opt.signal) opt.signal.addEventListener('abort', () => rej(new Error('AbortError')));
});
// 머리는 오고 본문을 읽다가 끊김
const bodyCut = async () => ({ status: 200, text: async () => { throw new TypeError('network error'); } });
const res = (status, j) => ({ status, text: async () => (typeof j === 'string' ? j : JSON.stringify(j)) });
const settle = () => new Promise((r) => setTimeout(r, 0));

(async () => {
  const out = {};
  const run = async (impl, fn, wait) => {
    const e = env(impl, !!wait);
    e.el('wbSenior').value = 'SR-0001';
    e.el('wbProfile').value = 'ok';
    e[fn || 'wbRun']();
    let busyBtn = null;
    if (wait) {
      await settle();
      busyBtn = e.el('wbRunBtn').disabled;                               // 기다리는 동안은 잠김
      await new Promise((r) => setTimeout(r, wait));
    }
    for (let i = 0; i < 5; i++) await settle();
    return { html: e.el('wbOut').innerHTML, btn: e.el('wbRunBtn').disabled, seniorErr: e.el('wbSeniorErr').textContent, busyBtn };
  };
  out.e400 = await run(async () => res(400, { ok: false, error: '요청 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST',
    details: [{ field: 'senior_id', reason: '<b>허용</b> 문자만' }] }));
  out.e401 = await run(async () => res(401, { ok: false, error: '인증이 필요합니다.', code: 'UNAUTHORIZED' }));
  out.e501 = await run(async () => res(501, { ok: false, error: '실회선은 꺼져 있습니다.', code: 'NOT_IMPLEMENTED' }));
  out.evil = await run(async () => res(500, { ok: false, error: '<img src=x onerror=alert(1)>', details: 'not-a-list' }));
  out.net_run = await run(async () => { throw new TypeError('Failed to fetch'); });
  out.net_spec = await run(async () => { throw new TypeError('Failed to fetch'); }, 'wbSpec');
  out.net_recent = await run(async () => { throw new TypeError('Failed to fetch'); }, 'wbRecent');
  out.not_json = await run(async () => res(504, '<html>Gateway Timeout</html>'));
  // 받은 답을 그리다가 예외(문항 칸이 이상함): 연결 끊김이라고 하지 않는다
  out.draw_spec = await run(async () => res(200, { questions: [null] }), 'wbSpec');
  out.ok_spec = await run(async () => res(200, { mode: 'sim', questions: [{ key: 'mood', text: '기분은 어떠세요?' }] }), 'wbSpec');
  out.slow_run = await run(hang, 'wbRun', 120);
  out.slow_spec = await run(hang, 'wbSpec', 120);
  out.slow_recent = await run(hang, 'wbRecent', 120);
  out.body_cut = await run(bodyCut);
  // 빠른 답은 시간 제한에 걸리지 않고 타이머도 남기지 않는다(남으면 이 프로세스가 40초 안 끝남)
  out.ok_fast = await run(async () => res(200, { mode: 'sim', questions: [] }), 'wbSpec', 60);
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
