// C13 콘솔 테스트 통화(admin.html 의 api, send, voiceTurn) — 가짜 응답으로 돌린다(모델 호출 없음).
// 사용: node tests/console_chat_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('function chatErrText', 'function pushFeed') +
  cut('async function send(', 'function _koVoice') +
  cut('async function voiceTurn(', 'var tpKeyBuf');

const prelude = `
let messages=[],totIn=0,totOut=0,turns=0,completed=0,escalated=0,history=[],costSeries=[],curDemo='refund',callActive=false;
let chatBusy=false,chatGen=0,voiceFails=0;const RATE_IN=0,RATE_OUT=0,USD_KRW=0,BUDGET=1000;
const fetch=(...a)=>F.impl(...a);
const els={};const $=s=>s==='#trInterim'?null:(els[s]=els[s]||{textContent:'',value:'',style:{},className:''});
const said=[];function addC(r,t){said.push(t);}function addTr(r,t){said.push(t);}
function updateAssist(){return{intent:'x',emo:{}};}function pushFeed(){}function won(){return 0;}function logLines(){}
function speak(t,cb){}function setOrb(){}function tpPathRender(){}function tpLog(){}
let listens=0,ended=0;function nextListen(){listens++;}function endCall(){ended++;callActive=false;}
`;
const tail = `
return {said,$,send,voiceTurn,get messages(){return messages;},set call(v){callActive=v;},get busy(){return chatBusy;},
  bump(){chatGen++;messages=[];},get listens(){return listens;},get ended(){return ended;},get tot(){return totIn+totOut;}};`;

function env(impl, fast) {
  const F = { impl };
  // C29: 시간 제한 시험은 90초를 기다리지 않도록 30ms 로 줄인다
  const e = new Function('F', prelude + code + (fast ? '\nCHAT_TIMEOUT_MS=30;' : '') + tail)(F);
  e.F = F;
  return e;
}
const tick = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };
const okRes = (j) => async (u, o) => ({ ok: true, status: 200, json: async () => j(JSON.parse(o.body)) });
const reply = (b) => ({ messages: b.messages.concat([{ role: 'assistant', content: '답' }]), reply: '답',
  usage: { input: 3, output: 2 }, log: [], transferred: false });
const bad = (status, j) => async () => ({ ok: false, status, json: async () => j });
const last = (e) => e.said[e.said.length - 1];

(async () => {
  const out = {};
  // 정상
  let sent = null;
  let e = env(async (u, o) => { sent = JSON.parse(o.body); return okRes(reply)(u, o); });
  e.$('#msg').value = '환불하고 싶어요';
  await e.send(); await tick();
  out.ok = { n: e.messages.length, last: last(e), input: e.$('#msg').value, req: sent.messages.length, busy: e.busy };

  // 서버 오류 뒤 다시 보내면 손님 말이 한 번만 간다
  e = env(bad(500, { error: '일시적인 오류입니다.', code: 'INTERNAL_ERROR' }));
  e.$('#msg').value = '환불하고 싶어요';
  await e.send(); await tick();
  out.fail = { n: e.messages.length, last: last(e), input: e.$('#msg').value, busy: e.busy };
  e.F.impl = async (u, o) => { sent = JSON.parse(o.body); return okRes(reply)(u, o); };
  await e.send(); await tick();
  out.retry = { req: sent.messages.map(m => m.content), n: e.messages.length };

  // JSON 이 아닌 답(앞단 502 등), 연결 끊김, 200 인데 error, 사용량 칸 없음
  e = env(async () => ({ ok: false, status: 502, json: async () => { throw new Error('<html>'); } }));
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.not_json = { last: last(e), n: e.messages.length };
  e = env(async () => { throw new TypeError('Failed to fetch'); });
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.network = { last: last(e), n: e.messages.length };
  e = env(async () => ({ ok: true, status: 200, json: async () => ({ error: '요청 형식이 올바르지 않습니다.' }) }));
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.ok_with_error = { last: last(e), n: e.messages.length };
  e = env(okRes((b) => ({ messages: b.messages.concat([{ role: 'assistant', content: '답' }]), reply: '답' })));
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.no_usage = { last: last(e), n: e.messages.length, tot: e.tot };
  // 빈 답(공백, 칸 없음)은 실패로 보고 이력을 바꾸지 않는다
  out.empty_reply = [];
  for (const rep of ['   ', undefined, 7]) {
    e = env(okRes((b) => ({ messages: b.messages.concat([{ role: 'assistant', content: '' }]), reply: rep })));
    e.$('#msg').value = '배송'; await e.send(); await tick();
    out.empty_reply.push({ last: last(e), n: e.messages.length, input: e.$('#msg').value });
  }

  // 응답을 기다리는 동안 두 번 보내기
  let calls = 0, release;
  e = env((u, o) => { calls++; return new Promise(r => { release = () => r(okRes(reply)(u, o)); }); });
  e.$('#msg').value = '첫 말'; const p = e.send(); await tick();
  e.$('#msg').value = '둘째 말'; await e.send(); await tick();
  release(); await p; await tick();
  out.double = { calls, input: e.$('#msg').value, n: e.messages.length, busy: e.busy };

  // 기다리는 사이 시나리오를 바꾸면 지난 답을 버린다
  e = env((u, o) => new Promise(r => { release = () => r(okRes(reply)(u, o)); }));
  e.$('#msg').value = '첫 말'; const p2 = e.send(); await tick();
  e.bump(); release(); await p2; await tick();
  out.stale = { n: e.messages.length, said: e.said.length, busy: e.busy };

  // 음성: 한 번 실패는 계속 듣고, 이어서 실패하면 통화를 마친다
  e = env(bad(500, { error: '일시적인 오류입니다.' }));
  e.call = true;
  await e.voiceTurn('환불'); await tick();
  out.voice1 = { last: last(e), listens: e.listens, ended: e.ended, busy: e.busy };
  await e.voiceTurn('환불'); await tick();
  out.voice2 = { last: last(e), listens: e.listens, ended: e.ended };
  // 사이에 성공하면 횟수가 처음부터
  e = env(bad(500, { error: '일시적인 오류입니다.' }));
  e.call = true;
  await e.voiceTurn('환불'); await tick();
  e.F.impl = okRes(reply); await e.voiceTurn('환불'); await tick();
  e.F.impl = bad(500, { error: '일시적인 오류입니다.' }); await e.voiceTurn('환불'); await tick();
  out.voice_reset = { ended: e.ended, n: e.messages.length };

  // C29: 답하지 않는 서버 — 시간 제한 뒤 멈추고 이력은 그대로, 다시 보내면 손님 말이 한 번만 간다
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const hang = (u, o) => new Promise((_, rej) => { o.signal.addEventListener('abort', () => rej(new Error('AbortError'))); });
  e = env(hang, true);
  e.$('#msg').value = '환불하고 싶어요'; const p3 = e.send(); await tick();
  const busyWhile = e.busy;
  await wait(80); await p3; await tick();
  out.slow = { last: last(e), n: e.messages.length, input: e.$('#msg').value, busy: e.busy, busyWhile };
  e.F.impl = async (u, o) => { sent = JSON.parse(o.body); return okRes(reply)(u, o); };
  await e.send(); await tick();
  out.slow_retry = { req: sent.messages.map(m => m.content), n: e.messages.length };
  // 머리는 왔는데 본문이 오지 않음
  e = env(async (u, o) => ({ ok: true, status: 200, json: () => new Promise((_, rej) => { o.signal.addEventListener('abort', () => rej(new Error('AbortError'))); }) }), true);
  e.$('#msg').value = '배송'; const p4 = e.send(); await wait(80); await p4; await tick();
  out.slow_body = { last: last(e), n: e.messages.length, busy: e.busy };
  // 음성 통화도 같은 안내 뒤 계속 듣는다
  e = env(hang, true);
  e.call = true;
  const p5 = e.voiceTurn('환불'); await wait(80); await p5; await tick();
  out.slow_voice = { last: last(e), listens: e.listens, ended: e.ended, busy: e.busy };
  // C43: 대화 모델 키 없음(503 MODEL_NOT_CONFIGURED) — 다시 보내라고 하지 않고, 음성은 첫 번에 통화를 마친다
  const NC = { ok: false, error: '대화 모델이 설정되지 않아 지금은 봇 답을 만들 수 없습니다. 운영 관리자에게 대화 모델 설정을 요청해 주세요.', code: 'MODEL_NOT_CONFIGURED', status: 503 };
  e = env(bad(503, NC));
  e.$('#msg').value = '환불하고 싶어요'; await e.send(); await tick();
  out.not_configured = { last: last(e), n: e.messages.length, input: e.$('#msg').value, busy: e.busy };
  e = env(bad(503, NC));
  e.call = true;
  await e.voiceTurn('환불'); await tick();
  out.not_configured_voice = { last: last(e), listens: e.listens, ended: e.ended, busy: e.busy };
  // 같은 503 이라도 코드가 다르면(앞단 점검 등) 예전처럼 다시 보내라고 한다
  e = env(bad(503, { ok: false, error: '서비스를 일시적으로 사용할 수 없습니다.', code: 'SERVICE_UNAVAILABLE' }));
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.s503_other = { last: last(e) };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
