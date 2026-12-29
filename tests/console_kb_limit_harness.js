// C50 콘솔 지식 검색, 답변 생성의 2만 자 한도(admin.html 의 _assistReq, _kbPack, kmsSearch, sllmGen) — 가짜 응답(모델 호출 없음).
// 사용: node tests/console_kb_limit_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('function _aHas', 'async function sllmGen') +
  cut('async function sllmGen', 'var DEMO=') + cut('async function kmsSearch', 'console.log(');

const prelude = `
const fetch=async(u,o)=>{const b=JSON.parse(o.body);F.sent.push(b);return F.impl(b);};
const els={};const document={getElementById:id=>(els[id]=els[id]||{value:'',innerHTML:'',classList:{add(){},remove(){}},offsetWidth:0})};
function esc(s){return String(s);}function skel(){return '…';}function toast(){}const LANG='ko';
const SLLM_PROMPTS={kbqa:'지식 문서만 근거로 답하라.'};let KB=[];
`;
const tail = `
return {els,kmsSearch,sllmGen,_kbPack,set KB(v){KB=v;},ASSIST_MAX};`;

function env(impl) {
  const F = { impl, sent: [] };
  const e = new Function('F', prelude + code + tail)(F);
  e.F = F;
  return e;
}
const ok = () => ({ ok: true, status: 200, json: async () => ({ ok: true, result: { answer: '답', source: '근거' } }) });
const srv = (b) => {   // api/assist.py 와 같은 한도(2만 자)
  for (const f of ['text', 'kb']) {
    if (typeof b[f] === 'string' && b[f].length > 20000) {
      return { ok: false, status: 400, json: async () => ({ ok: false, error: '요청 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST', details: [{ field: f, reason: '최대 20000자' }] }) };
    }
  }
  return ok();
};
const big = (n, len) => Array.from({ length: n }, (_, i) => ['일반 안내 ' + i, '가'.repeat(len)]);

(async () => {
  const out = {};
  let e = env(srv);
  out.max = e.ASSIST_MAX;
  // 작은 목록은 예전 그대로 전부 보낸다(고른 건수 줄 없음)
  e.KB = [['환불 기간', '7일 안에 신청'], ['배송 조회', '마이페이지']];
  e.els.kmsq = { value: '환불 기간' }; await e.kmsSearch();
  out.small = { kb: e.F.sent[0].kb, html: e.els.kmsAns.innerHTML };
  // 큰 목록(300건 × 약 100자)은 2만 자 안에서 질문 낱말이 든 지식을 먼저 고른다
  e = env(srv);
  const list = big(300, 95); list.splice(250, 0, ['환불 기간 안내', '상품을 받은 날부터 7일 안에 환불을 신청할 수 있습니다.']);
  e.KB = list;
  e.els.kmsq = { value: '환불 기간이 어떻게 되나요' }; await e.kmsSearch();
  const s = e.F.sent[0];
  out.big = { kbLen: s.kb.length, hasHit: s.kb.indexOf('환불 기간 안내') >= 0, html: e.els.kmsAns.innerHTML,
    firstLine: s.kb.split('\n')[0] };
  // 답변 생성은 시스템 글을 더해도 2만 자를 넘지 않는다
  e = env(srv); e.KB = list;
  e.els.sllmIn = { value: '환불 기간' }; e.els.sllmUC = { value: 'kbqa' }; await e.sllmGen();
  out.sllm = { kbLen: e.F.sent[0].kb.length, html: e.els.sllmOut.innerHTML };
  // 고치기 전 꼴: 서버가 2만 자 넘는 글을 400 으로 거절하면 다시 누르라고 하지 않는다
  e = env(() => ({ ok: false, status: 400, json: async () => ({ ok: false, error: '요청 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST', details: [{ field: 'text', reason: '최대 20000자' }] }) }));
  e.els.kmsq = { value: '환불' }; await e.kmsSearch();
  out.text400 = e.els.kmsAns.innerHTML;
  e = env(() => ({ ok: false, status: 400, json: async () => ({ ok: false, error: '요청 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST', details: [{ field: 'kb', reason: '최대 20000자' }] }) }));
  e.els.kmsq = { value: '환불' }; await e.kmsSearch();
  out.kb400 = e.els.kmsAns.innerHTML;
  // 다른 400(한도가 아님), 500 은 예전 그대로
  e = env(() => ({ ok: false, status: 400, json: async () => ({ ok: false, error: '요청 형식이 올바르지 않습니다.', details: [{ field: 'task', reason: '허용값' }] }) }));
  e.els.kmsq = { value: '환불' }; await e.kmsSearch();
  out.other400 = e.els.kmsAns.innerHTML;
  // _kbPack 경계: 딱 한도는 전부, 한 건이 한도보다 길면 그 건만 뺌, 빈 목록, 이상한 항목
  e = env(srv);
  out.pack = {
    exact: e._kbPack('x', [['a', 'b'.repeat(17)]], 20),
    overOne: e._kbPack('환불', [['환불', '가'.repeat(50)], ['배송', '나']], 20),
    empty: e._kbPack('x', [], 100),
    notList: e._kbPack('x', null, 100),
    weird: e._kbPack('x', [null, ['a'], [1, 2]], 100),
    zero: e._kbPack('x', [['a', 'b']], -5),
  };
  // C50 다시 봄: 지식마다 2만 자를 넘으면 보내지 않는다
  e = env(srv); e.KB = [['긴 안내', '가'.repeat(20001)], ['또 긴 안내', '나'.repeat(20001)]];
  e.els.kmsq = { value: '안내' }; await e.kmsSearch();
  out.none_kms = { calls: e.F.sent.length, html: e.els.kmsAns.innerHTML };
  e = env(srv); e.KB = [['긴 안내', '가'.repeat(20001)]];
  e.els.sllmIn = { value: '안내' }; e.els.sllmUC = { value: 'kbqa' }; await e.sllmGen();
  out.none_sllm = { calls: e.F.sent.length, html: e.els.sllmOut.innerHTML };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
