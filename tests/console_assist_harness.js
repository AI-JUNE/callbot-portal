// C14 콘솔 AI 분석(admin.html 의 nluSim, sllmGen, reportSummary, assistCall, renderAssist, kmsSearch) — 가짜 응답으로 돌린다(모델 호출 없음).
// 사용: node tests/console_assist_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('async function nluSim(', 'async function sllmGen(') +
  cut('async function sllmGen(', '\n\n') +
  cut('async function reportSummary(', '/* ===== 여정') +
  cut('function convoText(', "console.log('%cCallBot");

const prelude = `
const fetch=(...a)=>F.impl(...a);
let history=[];const LANG='ko',KB=[['환불','7일 안']],SLLM_PROMPTS={kbqa:''};
const DAYS=[];for(let i=0;i<7;i++)DAYS.push({inTot:100,outTot:50,inRes:[60,10,5,5,8,6,6]});
function _sumArr(){return [3,0,2,0,1];}function _selDays(){return [];}
function esc(s){return(s||'').replace(/</g,'&lt;');}function skel(){return '<skel>';}
const toasts=[];function toast(t){toasts.push(t);}
const els={};const document={getElementById(id){return els[id]=els[id]||{id,value:'',innerHTML:'',offsetWidth:0,classList:{add(){},remove(){}}};}};
`;
const tail = `
return {nluSim,sllmGen,reportSummary,assistCall,kmsSearch,el:(id)=>document.getElementById(id),toasts,days:DAYS,setHistory(v){history=v;}};`;

function env(impl) {
  const F = { impl, calls: 0, bodies: [] };
  const wrapped = async (u, o) => { F.calls++; F.bodies.push(JSON.parse(o.body)); return F.impl(u, o); };
  const e = new Function('F', prelude + code + tail)({ get impl() { return wrapped; } });
  e.F = F;
  return e;
}
const ok = (result) => async () => ({ ok: true, status: 200, json: async () => ({ task: 'x', result }) });
const CASES = {
  s500: async () => ({ ok: false, status: 500, json: async () => ({ error: '일시적인 오류입니다.', code: 'INTERNAL_ERROR', status: 500 }) }),
  s429: async () => ({ ok: false, status: 429, json: async () => { throw new Error('x'); } }),
  not_json: async () => ({ ok: false, status: 502, json: async () => { throw new SyntaxError("Unexpected token '<'"); } }),
  not_json_200: async () => ({ ok: true, status: 200, json: async () => { throw new SyntaxError("Unexpected token '<'"); } }),
  network: async () => { throw new TypeError('Failed to fetch'); },
  raw: ok({ raw: '{"summary":"잘린' }),
  raw_empty: ok({ raw: '' }),
  empty: ok({}),
  err_obj: async () => ({ ok: false, status: 400, json: async () => ({ error: { message: '요청 형식이 올바르지 않습니다.' } }) }),
  // C43: 대화 모델 키 없음(서버 503) — 다시 눌러도 같으니 「다시 눌러 주세요」를 붙이지 않는다
  not_configured: async () => ({ ok: false, status: 503, json: async () => ({ ok: false, error: '대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다. 운영 관리자에게 대화 모델 설정을 요청해 주세요.', code: 'MODEL_NOT_CONFIGURED', status: 503 }) }),
};

(async () => {
  const out = {};
  // 실패 경로: 함수마다 같은 묶음
  const runs = {
    nlu: async (e) => { e.el('nluIn').value = '환불해 주세요'; await e.nluSim(); return { html: e.el('nluOut').innerHTML, input: e.el('nluIn').value }; },
    sllm: async (e) => { e.el('sllmIn').value = '환불 기간'; await e.sllmGen(); return { html: e.el('sllmOut').innerHTML, input: e.el('sllmIn').value }; },
    kms: async (e) => { e.el('kmsq').value = '환불 기간'; await e.kmsSearch(); return { html: e.el('kmsAns').innerHTML, input: e.el('kmsq').value }; },
    report: async (e) => { e.el('repSum'); await e.reportSummary(); return { html: e.el('repSum').innerHTML }; },
    qa: async (e) => { e.el('qaSrc').value = '고객: 환불\n상담사: 네'; await e.assistCall('qa', 'qaPaste', 'qaSrc'); return { html: e.el('qaPaste').innerHTML, input: e.el('qaSrc').value }; },
    ta: async (e) => { e.el('taSrc').value = '고객: 환불\n상담사: 네'; await e.assistCall('ta', 'taPaste', 'taSrc'); return { html: e.el('taPaste').innerHTML }; },
    summary: async (e) => { e.setHistory([{ u: '환불', b: '네' }]); await e.assistCall('summary'); return { html: e.el('assistResult').innerHTML }; },
  };
  for (const [fn, run] of Object.entries(runs)) {
    out[fn] = {};
    for (const [k, impl] of Object.entries(CASES)) {
      const e = env(impl);
      out[fn][k] = await run(e);
    }
  }
  // 정상과 0점
  let e = env(ok({ score: 0, items: [{ name: '친절도', score: 0 }], comment: '' }));
  e.el('qaSrc').value = '고객: 환불';
  await e.assistCall('qa', 'qaPaste', 'qaSrc');
  out.qa_zero = e.el('qaPaste').innerHTML;
  e = env(ok({ emotion: '불만', intent: '환불 요청', keywords: ['환불'], compliance: '준수' }));
  e.el('taSrc').value = '고객: 환불';
  await e.assistCall('ta', 'taPaste', 'taSrc');
  out.ta_ok = e.el('taPaste').innerHTML;
  e = env(ok({ intent: '환불 요청', keywords: [] }));
  e.el('taSrc').value = '고객: 환불';
  await e.assistCall('ta', 'taPaste', 'taSrc');
  out.ta_no_emotion = e.el('taPaste').innerHTML;
  e = env(ok({ summary: '처리율 안정', points: ['전환 8건'], action: '지식 점검' }));
  await e.reportSummary();
  out.report_ok = e.el('repSum').innerHTML;
  e = env(ok({ answer: 7, source: '환불' }));
  e.el('kmsq').value = '환불 기간';
  await e.kmsSearch();
  out.kms_num = e.el('kmsAns').innerHTML;
  // 원문이 비면 요청하지 않는다
  e = env(ok({ summary: 'x' }));
  await e.assistCall('summary');
  await e.assistCall('qa', 'qaPaste', 'qaSrc');
  await e.kmsSearch();
  out.no_text = { calls: e.F.calls, summary: e.el('assistResult').innerHTML, qa: e.el('qaPaste').innerHTML, kms: e.el('kmsAns').innerHTML };
  // 붙여 넣은 원문이 그대로 요청에 간다
  e = env(ok({ score: 80, items: [] }));
  e.el('qaSrc').value = '고객: 배송';
  await e.assistCall('qa', 'qaPaste', 'qaSrc');
  out.qa_body = e.F.bodies[0];
  // 다시 봄(12-29): 공백만 있는 답은 빈 답
  out.blank = {};
  e = env(ok({ answer: '   ', source: '' }));
  e.el('kmsq').value = '환불 기간';
  await e.kmsSearch();
  out.blank.kms = e.el('kmsAns').innerHTML;
  e = env(ok({ summary: ' \n', points: ['  '] }));
  e.setHistory([{ u: '환불', b: '네' }]);
  await e.assistCall('summary');
  out.blank.summary = e.el('assistResult').innerHTML;
  e = env(ok({ summary: '  ', points: ['전환 8건'] }));
  await e.reportSummary();
  out.blank.report = e.el('repSum').innerHTML;
  e = env(ok({ intent: '', emotion: ' ', keywords: [''] }));
  e.el('nluIn').value = '환불해 주세요';
  await e.nluSim();
  out.blank.nlu = e.el('nluOut').innerHTML;
  // 오늘 인입 0건이면 처리율을 NaN 으로 쓰지 않는다, 지표가 없으면 요청하지 않는다
  e = env(CASES.s500);
  e.days.forEach((d) => { d.inTot = 0; d.inRes = [0, 0, 0, 0, 0, 0, 0]; });
  await e.reportSummary();
  out.zero_days = e.el('repSum').innerHTML;
  e = env(ok({ summary: 'x' }));
  e.days.length = 0;
  await e.reportSummary();
  out.no_days = { html: e.el('repSum').innerHTML, calls: e.F.calls };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
