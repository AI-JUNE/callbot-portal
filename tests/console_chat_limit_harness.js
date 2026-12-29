// C49 콘솔 테스트 통화의 길이 한도(admin.html 의 api, send, voiceTurn) — 가짜 응답으로 돌린다(모델 호출 없음).
// 사용: node tests/console_chat_limit_harness.js <admin.html 경로>  → 결과 JSON 한 줄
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
  cut('async function voiceTurn(', 'var tpKeyBuf') +
  cut('function startCall', 'function endCall');

const prelude = `
let messages=[],totIn=0,totOut=0,turns=0,completed=0,escalated=0,history=[],costSeries=[],curDemo='refund',callActive=false;
let chatBusy=false,chatGen=0,voiceFails=0;const RATE_IN=0,RATE_OUT=0,USD_KRW=0,BUDGET=1000;
const fetch=(...a)=>{F.calls++;return F.impl(...a);};
const els={};const $=s=>s==='#trInterim'?null:(els[s]=els[s]||{textContent:'',value:'',style:{},className:'',classList:{add(){},remove(){}}});
const window={SpeechRecognition:function(){}},navigator={},DEMO={refund:{open:'안녕하세요'}};function alert(){}
let srErrRun=0,tpLogs=[],t0=0,timerId=0;const setInterval=()=>0;
const said=[],orbs=[];function addC(r,t){said.push(t);}function addTr(r,t){said.push(t);}
function updateAssist(){return{intent:'x',emo:{}};}function pushFeed(){}function won(){return 0;}function logLines(){}
function speak(t,cb){}function setOrb(a,b,c){orbs.push(c);}function tpPathRender(){}function tpLog(){}
let listens=0,ended=0;function nextListen(){listens++;}function endCall(){ended++;callActive=false;}
`;
const tail = `
return {said,orbs,$,send,voiceTurn,startCall,get call(){return callActive;},get messages(){return messages;},set messages(v){messages=v;},set call(v){callActive=v;},
  get busy(){return chatBusy;},bump(){chatGen++;messages=[];},get listens(){return listens;},get ended(){return ended;},
  consts:{CHAT_MAX_MSGS,CHAT_MAX_LEN,CHAT_LONG,CHAT_BIG}};`;

function env(impl) {
  const F = { impl, calls: 0 };
  const e = new Function('F', prelude + code + tail)(F);
  e.F = F;
  return e;
}
const tick = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };
const okRes = async (u, o) => {
  const b = JSON.parse(o.body);
  return { ok: true, status: 200, json: async () => ({ messages: b.messages.concat([{ role: 'assistant', content: '답' }]),
    reply: '답', usage: { input: 1, output: 1 }, log: [], transferred: false }) };
};
const bad = (status, j) => async () => ({ ok: false, status, json: async () => j });
const last = (e) => e.said[e.said.length - 1];
const hist = (n) => Array.from({ length: n }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'm' + i }));
const INV = (field, reason) => ({ ok: false, error: '요청 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST', status: 400,
  details: [{ field, reason }] });

(async () => {
  const out = {};
  let e = env(okRes);
  out.consts = e.consts;

  // 이력이 이미 100개면 보내지 않고 새 대화를 시작하라고 한다(이력, 쓴 말 그대로)
  e = env(okRes); e.messages = hist(100);
  e.$('#msg').value = '환불이요'; await e.send(); await tick();
  out.long = { calls: e.F.calls, last: last(e), n: e.messages.length, input: e.$('#msg').value, busy: e.busy };
  // 시나리오 단추(이력 비움) 뒤에는 다시 된다
  e.bump(); await e.send(); await tick();
  out.long_reset = { calls: e.F.calls, last: last(e), n: e.messages.length };
  // 99개 + 새 말 = 100개는 보낸다(서버가 받는 경계)
  e = env(okRes); e.messages = hist(99);
  e.$('#msg').value = '환불이요'; await e.send(); await tick();
  out.edge = { calls: e.F.calls, last: last(e), n: e.messages.length };

  // 8000자 넘는 말은 보내지 않는다, 8000자는 보낸다
  e = env(okRes);
  e.$('#msg').value = '가'.repeat(8001); await e.send(); await tick();
  out.big = { calls: e.F.calls, last: last(e), n: e.messages.length, inputLen: e.$('#msg').value.length };
  e = env(okRes);
  e.$('#msg').value = '가'.repeat(8000); await e.send(); await tick();
  out.big_edge = { calls: e.F.calls, last: last(e) };

  // 서버 한도가 화면보다 작아져 400 이 와도 같은 안내(다시 보내라고 하지 않음)
  e = env(bad(400, INV('messages', '최대 100개')));
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.srv_long = { last: last(e), n: e.messages.length, input: e.$('#msg').value };
  e = env(bad(400, INV('messages[0].content', '최대 8000자')));
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.srv_big = { last: last(e) };
  // 다른 칸의 400, 이유가 한도가 아닌 400, details 없음, 400 이 아닌 상태는 예전 그대로
  out.srv_other = [];
  for (const [st, j] of [[400, INV('scenario', '허용값: refund')], [400, INV('messages[0].content', '문자열이어야 합니다')],
    [400, { ok: false, error: '요청 형식이 올바르지 않습니다.', code: 'INVALID_REQUEST' }],
    [400, { ok: false, error: '요청 형식이 올바르지 않습니다.', details: 'messages' }],
    [500, INV('messages', '최대 100개')]]) {
    e = env(bad(st, j)); e.$('#msg').value = '배송'; await e.send(); await tick();
    out.srv_other.push(last(e));
  }

  // 음성 통화: 한 번에 사실대로 알리고 통화를 마친다(되풀이해 듣지 않음)
  e = env(okRes); e.messages = hist(100); e.call = true;
  await e.voiceTurn('환불이요'); await tick();
  out.voice = { calls: e.F.calls, last: last(e), ended: e.ended, listens: e.listens, busy: e.busy, orb: e.orbs[e.orbs.length - 1] };
  // 통화 중이 아니면 마치지 않고 알리기만
  e = env(okRes); e.messages = hist(100);
  await e.voiceTurn('환불이요'); await tick();
  out.voice_idle = { last: last(e), ended: e.ended, orb: e.orbs[e.orbs.length - 1] };
  // C43 의 모델 없음 안내는 예전 그대로
  e = env(bad(503, { ok: false, error: '대화 모델이 설정되지 않았습니다.', code: 'MODEL_NOT_CONFIGURED' })); e.call = true;
  await e.voiceTurn('환불'); await tick();
  out.voice_nc = { orb: e.orbs[e.orbs.length - 1], ended: e.ended };
  // C49 다시 봄 ----------------------------------------------------------------
  // 서버(파이썬 len)처럼 코드 포인트로 센다: 이모지 8000개(JS length 16000)는 보내고, 8001개는 막는다
  e = env(okRes); e.$('#msg').value = '😀'.repeat(8000); await e.send(); await tick();
  out.emoji_edge = { calls: e.F.calls, last: last(e) };
  e = env(okRes); e.$('#msg').value = '😀'.repeat(8001); await e.send(); await tick();
  out.emoji_big = { calls: e.F.calls, last: last(e) };
  // 지난 이력 항목이 너무 길다는 400 은 말을 줄여도 같으니 새 대화를 안내한다. 방금 쓴 말(마지막)이면 줄이라고 한다
  e = env(bad(400, INV('messages[0].content', '최대 8000자'))); e.messages = hist(3);
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.srv_old_item = { last: last(e), n: e.messages.length };
  e = env(bad(400, INV('messages[3].content', '최대 8000자'))); e.messages = hist(3);
  e.$('#msg').value = '배송'; await e.send(); await tick();
  out.srv_new_item = { last: last(e) };
  // 이력이 이미 한도면 음성 통화를 걸지 않고 알린다(인사 뒤 첫 말에서 끊기지 않게)
  e = env(okRes); e.messages = hist(100); e.startCall();
  out.call_full = { call: e.call, last: last(e), orb: e.orbs[e.orbs.length - 1], n: e.messages.length };
  e = env(okRes); e.messages = hist(99); e.startCall();
  out.call_ok = { call: e.call, last: last(e) };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
