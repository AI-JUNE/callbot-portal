// C18 콘솔 연동 테스트(admin.html 의 cpaasSim, cpaasStatus, cpaasCampaign) — 가짜 응답으로 돌린다(모델 호출, 발신 없음).
// 사용: node tests/console_cpaas_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('/* C18 연동 테스트', 'function cpaasCopyHook');

const prelude = `
const fetch=(...a)=>F.impl(...a);
function esc(s){return(s||'').replace(/</g,'&lt;');}
const toasts=[];function toast(t){toasts.push(t);}
const els={};
const document={getElementById(id){return els[id]=els[id]||{id,innerHTML:''};}};
function cpaasBusy(m){var o=document.getElementById('cpaasOut');if(o)o.innerHTML='<div class="summary">'+m+'</div>';}
`;
const tail = `
return {cpaasSim,cpaasStatus,cpaasCampaign,out:()=>document.getElementById('cpaasOut').innerHTML,toasts};`;

function env(impl) {
  const F = { calls: 0, urls: [] };
  F.impl = async (u, o) => { F.calls++; F.urls.push(u); return impl(u, o); };
  const e = new Function('F', prelude + code + tail)(F);
  e.F = F;
  return e;
}
const res = (status, j) => ({ ok: status >= 200 && status < 300, status, json: async () => j });
const notJson = (status) => ({ ok: status >= 200 && status < 300, status, json: async () => { throw new SyntaxError("Unexpected token '<'"); } });
const GOOD = { ok: true, billing: '0원(텔레포니 미발생)', scenario: 'handoff', transferred: true,
  turns: [{ user: '상담사 바꿔 주세요', bot: '상담사에게 연결해 드리겠습니다.', transferred: true }] };

(async () => {
  const out = {};
  const one = async (impl, fn) => { const e = env(impl); await e[fn || 'cpaasSim']('handoff'); return { html: e.out(), calls: e.F.calls, urls: e.F.urls }; };

  out.good = await one(async () => res(200, GOOD));
  out.err500 = await one(async () => res(500, { ok: false, error: '일시적인 오류가 발생했습니다.', code: 'INTERNAL_ERROR', status: 500 }));
  out.err429 = await one(async () => notJson(429));
  out.not_json_504 = await one(async () => notJson(504));
  out.not_json_200 = await one(async () => notJson(200));
  out.net = await one(async () => { throw new TypeError('Failed to fetch'); });
  out.ok_false_200 = await one(async () => res(200, { ok: false, error: '엔진 준비 실패' }));
  out.no_turns = await one(async () => res(200, { ok: true, billing: 'x', scenario: 'refund', turns: [] }));
  out.array = await one(async () => res(200, [1, 2]));
  out.empty_bot = await one(async () => res(200, { ok: true, billing: 'b', scenario: 'refund', transferred: false,
    turns: [{ user: '환불해 주세요', bot: '   ' }, { user: '네', bot: null }, { user: 7, bot: '접수했습니다' }] }));
  out.bad_fields = await one(async () => res(200, { ok: true, billing: 3, scenario: null, turns: [{ user: '안녕', bot: '네 안녕하세요' }] }));

  // 응답을 기다리는 동안 또 누름: 두 번째는 보내지 않고 알림, 끝나면 다시 된다
  let release;
  const gate = new Promise((r) => { release = r; });
  let e = env(async () => { await gate; return res(200, GOOD); });
  const first = e.cpaasSim('handoff');
  await e.cpaasSim('refund');
  await e.cpaasCampaign();
  const busy = { calls: e.F.calls, toast: e.toasts[e.toasts.length - 1] };
  release();
  await first;
  await e.cpaasSim('refund');
  out.overlap = { busy, after: e.F.calls, urls: e.F.urls };

  // 실패한 뒤에도 다시 누를 수 있다
  let n = 0;
  e = env(async () => { n++; if (n === 1) throw new TypeError('Failed to fetch'); return res(200, GOOD); });
  await e.cpaasSim('handoff');
  const failHtml = e.out();
  await e.cpaasSim('handoff');
  out.retry = { failHtml, okHtml: e.out(), calls: e.F.calls };

  // 결과를 그리다가 예외(대화 칸을 읽을 때 터짐)여도 멈춤 표시로 남지 않고 다시 된다
  e = env(async () => res(200, { ok: true, get turns() { throw new Error('boom'); } }));
  await e.cpaasSim('handoff');
  const boomHtml = e.out();
  await e.cpaasSim('handoff');
  out.boom = { html: boomHtml, calls: e.F.calls };

  // 캠페인 dry-run: 실패를 「발신 예정 0건」으로 보이지 않는다
  out.camp_good = await one(async () => res(200, { ok: true, mode: 'dry-run', would_call: 2 }), 'cpaasCampaign');
  out.camp_err = await one(async () => res(400, { ok: false, error: '번호 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST' }), 'cpaasCampaign');
  out.camp_net = await one(async () => { throw new TypeError('x'); }, 'cpaasCampaign');

  // 어댑터 상태: JSON 이면 이전처럼 그대로 보이고, JSON 아니면 한국어 까닭
  out.st_good = await one(async () => res(200, { ok: true, mode: 'sim' }), 'cpaasStatus');
  out.st_503 = await one(async () => res(503, { mode: 'sim', live: false }), 'cpaasStatus');
  out.st_not_json = await one(async () => notJson(502), 'cpaasStatus');
  out.st_net = await one(async () => { throw new TypeError('x'); }, 'cpaasStatus');
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
