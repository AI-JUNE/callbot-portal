// C52: 콘솔 음성 통화를 끊은 뒤(또는 새 통화를 건 뒤) 늦게 온 녹음, 인식 결과, 봇 답이 끊긴 통화를 이어 가지 않는지
// admin.html 의 listen, voiceTurn, recordUtterance, _sttPost 를 가짜 브라우저로 돌린다.
// 사용: node tests/console_hangup_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function slice(from, to) {
  const a = h.indexOf(from), b = h.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error('구간을 찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = slice('async function send(', 'function _koVoice') + slice('function listen(){', 'var tpKeyBuf') + slice('/* ===== VAD 실시간 정밀 인식', '/* ===== SLA 준수 모니터');

const prelude = `
const LANG='ko';let callActive=false,voiceFails=0,chatBusy=false,recog=null,finalText='',lastInterim='',barsId=0,totIn=0,totOut=0;
const els={};function $(s){return els[s]=els[s]||{remove:function(){},textContent:'',value:'',style:{}};}const BUDGET=1000;
function addC(r,t){S.chat.push(r+':'+t);}
var document={getElementById:function(){return {checked:true};}};
var window={MediaRecorder:S.MR,AudioContext:S.AC};if(S.SR)window.webkitSpeechRecognition=S.SR;
var navigator={mediaDevices:{getUserMedia:function(){return Promise.resolve({getTracks:function(){return [];}});}}};
var MediaRecorder=S.MR,FileReader=S.FR,Blob=S.Blob,performance={now:function(){return S.now;}};
function requestAnimationFrame(f){S.raf=f;return 1;}
function cancelAnimationFrame(){}
var fetch=function(u,o){S.sttPosts++;return new Promise(function(res,rej){S.fetchQ.push({res:res,rej:rej});});};
async function api(t){S.apiCalls.push(t);return new Promise(function(res,rej){S.apiQ.push({res:res,rej:rej});});}
function speak(t,cb){S.speaks.push(t);S.speakCb=cb;}
function addTr(r,t,interim){if(!interim)S.tr.push(r+':'+t);}
function setOrb(a,b){S.orb=b;}
function toast(t){S.toasts.push(t);}
function tpLog(){}function tpPathRender(){}function won(){return 0;}
function normSTT(t){return (t||'').trim();}
function animBars(){}function setBars(){}function sttUnmeasured(){}
function endCall(){S.ended++;callActive=false;}
`;
const after = `
function nextListen(){S.next++;}
return {
  send:function(t){$('#msg').value=t;return send();}, listen:listen, voiceTurn:voiceTurn, quickSay:quickSay, rec:recordUtterance, post:_sttPost,
  start:function(){callActive=true;if(typeof callSeq!=='undefined')callSeq++;},
  hang:function(){callActive=false;try{recog&&recog.stop();}catch(e){}try{if(vadRec&&vadRec.state!=='inactive')vadRec.stop();}catch(e){}},
  busy:function(){return chatBusy;}, fails:function(){return voiceFails;}, active:function(){return callActive;}
};`;

const tick = () => new Promise(r => setImmediate(r));
function make(opts) {
  const S = Object.assign({ now: 0, raf: null, sttPosts: 0, fetchQ: [], apiCalls: [], apiQ: [], speaks: [], speakCb: null,
    tr: [], chat: [], orb: null, toasts: [], ended: 0, next: 0, recs: [] }, opts);
  S.MR = function () { const me = this; me.state = 'inactive'; me.mimeType = 'audio/webm'; S.recs.push(me);
    me.start = function () { me.state = 'recording'; };
    me.stop = function () { me.state = 'inactive'; if (me.ondataavailable) me.ondataavailable({ data: { size: 3 } }); if (me.onstop) me.onstop(); }; };
  S.MR.isTypeSupported = function () { return true; };
  S.AC = function () { this.state = 'running'; this.createMediaStreamSource = function () { return { connect: function () {}, disconnect: function () {} }; };
    this.createAnalyser = function () { return { fftSize: 512, getByteTimeDomainData: function (b) { b.fill(S.loud ? 250 : 128); } }; }; };
  S.FR = function () { const me = this; me.readAsDataURL = function () { me.result = 'data:audio/webm;base64,QUJD'; Promise.resolve().then(function () { me.onloadend(); }); }; };
  S.Blob = function () {};
  S.SR = function () { const me = this; S.sr = me; me.start = function () {}; me.stop = function () { if (me.onend) me.onend(); }; };
  const f = new Function('S', prelude + code + after)(S);
  return { S, f };
}
function view(S) { return { sttPosts: S.sttPosts, apiCalls: S.apiCalls, speaks: S.speaks, tr: S.tr, ended: S.ended, next: S.next, toasts: S.toasts, orb: S.orb }; }
const OK = { status: 200, json: function () { return Promise.resolve({ text: '환불해 주세요' }); } };

async function main() {
  const out = {};
  // 1) 말하는 도중 통화 종료: 녹음이 멈추며 onstop 이 돈다 → 서버 인식(유료)으로 보내지 않아야 함
  let m = make({ loud: true });
  m.f.start(); await m.f.rec(); m.S.raf(); m.f.hang(); await tick(); await tick();
  out.rec_hangup = view(m.S);
  // 1-1) 통화 중 정상 녹음은 그대로 서버로 보냄
  m = make({ loud: true });
  m.f.start(); await m.f.rec(); m.S.raf(); m.S.loud = false; m.S.now = 1000; m.S.raf(); await tick(); await tick();
  out.rec_normal = view(m.S);
  // 2) 인식 중 통화 종료: 늦게 온 인식 결과로 봇에게 묻지 않아야 함
  m = make({});
  m.f.start(); m.f.post('QUJD', 'audio/webm'); m.f.hang(); m.S.fetchQ[0].res(OK); await tick(); await tick();
  out.stt_late = view(m.S);
  // 3) 인식 중 끊고 새 통화를 건 뒤 지난 통화의 인식 결과가 옴
  m = make({});
  m.f.start(); m.f.post('QUJD', 'audio/webm'); m.f.hang(); m.f.start(); m.S.fetchQ[0].res(OK); await tick(); await tick();
  out.stt_new_call = view(m.S);
  // 4) 봇 답을 기다리는 중 통화 종료: 답 글은 남기되 소리 내 읽지 않고 다시 듣지 않음
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.S.apiQ[0].res({ reply: '주문번호를 알려 주세요' }); await tick(); await tick();
  out.turn_hangup = view(m.S); out.turn_hangup_busy = m.f.busy();
  // 5) 봇 답을 기다리는 중 끊고 새 통화: 지난 답을 새 통화에서 읽거나 듣기를 하나 더 열지 않음
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.f.start(); m.S.apiQ[0].res({ reply: '주문번호를 알려 주세요' }); await tick(); await tick();
  out.turn_new_call = view(m.S);
  // 5-1) 같은 꼴인데 새 통화의 첫 말이 앞 답을 기다리느라 버려졌으면, 앞 답이 온 뒤 새 통화를 다시 듣게 함
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.f.start(); m.f.voiceTurn('배송 문의요'); m.S.apiQ[0].res({ reply: '주문번호를 알려 주세요' }); await tick(); await tick();
  out.turn_new_call_dropped = view(m.S);
  // 5-2) 버려진 직후 화면: 보내지 않은 말을 적고 「듣고 있어요」로 두지 않음
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.f.start(); m.S.orb = '듣고 있어요'; m.f.voiceTurn('배송 문의요');
  out.dropped_now = view(m.S);
  // 5-3) 긴 말은 40자로 줄여 적음, 통화 없이 빠른 말 단추를 두 번 누르면 알림만
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.voiceTurn('가'.repeat(50));
  out.dropped_long = view(m.S);
  m = make({});
  m.f.quickSay('배송 언제 와요'); m.f.quickSay('환불이요');
  out.dropped_no_call = view(m.S);
  // 6) 브라우저 기본 인식 중 말하다 통화 종료: 반쯤 들은 말을 봇에게 보내지 않음
  m = make({});
  m.f.start(); m.f.listen(); m.S.sr.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: '환불' }], { isFinal: false })] }); m.f.hang(); await tick();
  out.recog_hangup = view(m.S);
  // 7) 정상 통화 한 턴: 답을 읽고, 다 읽으면 다시 들음
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.S.apiQ[0].res({ reply: '주문번호를 알려 주세요' }); await tick(); await tick(); m.S.speakCb();
  out.normal = view(m.S);
  // 8) 통화를 걸지 않고 빠른 말 단추: 예전처럼 답을 읽어 줌
  m = make({});
  m.f.quickSay('배송 언제 와요'); m.S.apiQ[0].res({ reply: '내일 도착합니다' }); await tick(); await tick();
  out.quick_no_call = view(m.S);
  // 9) 앞 통화의 답이 실패로 끝나도 새 통화의 실패 횟수를 늘리거나 새 통화를 마치지 않음
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.f.start(); m.S.apiQ[0].rej(new Error('응답이 없습니다.')); await tick(); await tick();
  out.stale_fail = view(m.S); out.stale_fail_fails = m.f.fails(); out.stale_fail_active = m.f.active();
  // 9-1) 끊은 뒤 실패: 예전처럼 오류 글만 남김
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.f.hang(); m.S.orb = '통화 종료'; m.S.apiQ[0].rej(new Error('응답이 없습니다.')); await tick(); await tick();
  out.ended_fail = view(m.S);
  // 10) 끊고 새 통화를 건 뒤, 앞 통화에서 읽던 답이 끝났다고 알려 옴(소리 끝 알림이 늦게 옴) → 듣기를 하나 더 열지 않음
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.S.apiQ[0].res({ reply: '주문번호를 알려 주세요' }); await tick(); await tick();
  m.f.hang(); m.f.start(); m.S.speakCb();
  out.late_speak_end = view(m.S);
  // 11) 글 대화의 답을 기다리는 사이 음성 통화를 걸어 첫 말이 버려짐 → 글 답을 다 읽은 뒤 그 통화를 다시 들음
  m = make({});
  m.f.send('영수증 주세요'); m.f.start(); m.f.voiceTurn('배송 문의요'); const before = m.S.next;
  m.S.apiQ[0].res({ reply: '메일로 보내 드렸습니다', usage: {} }); await tick(); await tick();
  out.text_then_call = { next_before: before, next_after_reply: m.S.next, speaks: m.S.speaks.slice(), chat: m.S.chat.slice() };
  m.S.speakCb(); out.text_then_call.next_after_speak = m.S.next;
  // 11-1) 글 답이 실패해도 그 통화를 다시 들음
  m = make({});
  m.f.send('영수증 주세요'); m.f.start(); m.f.voiceTurn('배송 문의요'); m.S.apiQ[0].rej(new Error('응답이 없습니다.')); await tick(); await tick();
  out.text_fail_then_call = { next: m.S.next, chat: m.S.chat };
  // 11-2) 통화 없이 글 대화만: 다시 듣기를 열지 않음
  m = make({});
  m.f.send('영수증 주세요'); m.S.apiQ[0].res({ reply: '메일로 보내 드렸습니다', usage: {} }); await tick(); await tick(); m.S.speakCb();
  out.text_only = { next: m.S.next, speaks: m.S.speaks };
  process.stdout.write(JSON.stringify(out));
}
main().catch(function (e) { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
