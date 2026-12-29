// 콘솔 테스트 통화 중 「빠른 답변」 단추(quickSay)가 듣던 것을 모두 멈추고 버리는지
// admin.html 의 send~listen~quickSay~voiceTurn 과 VAD 녹음(recordUtterance, _sttPost, nextListen)을 가짜 브라우저로 돌린다.
// 사용: node tests/console_quick_say_harness.js <admin.html 경로>  → 결과 JSON 한 줄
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
function addC(){}
var document={getElementById:function(){return {checked:S.prec,style:{}};}};
var window={MediaRecorder:S.MR,AudioContext:S.AC};if(S.SR)window.webkitSpeechRecognition=S.SR;
var navigator={mediaDevices:{getUserMedia:function(){return Promise.resolve({getTracks:function(){return [];}});}}};
var MediaRecorder=S.MR,FileReader=S.FR,Blob=S.Blob,performance={now:function(){return S.now;}};
function requestAnimationFrame(f){S.rafs.push(f);return S.rafs.length;}
function cancelAnimationFrame(){}
var fetch=function(){S.sttPosts++;return new Promise(function(res){S.fetchQ.push(res);});};
async function api(t){S.apiCalls.push(t);return new Promise(function(res,rej){S.apiQ.push({res:res,rej:rej});});}
function speak(t,cb){S.speaks.push(t);S.speakCb=cb;}
function addTr(r,t,interim){if(!interim)S.tr.push(r+':'+t);}
function setOrb(){}function toast(t){S.toasts.push(t);}
function tpLog(){}function tpPathRender(){}function won(){return 0;}
function normSTT(t){return (t||'').trim();}
function animBars(){}function setBars(){}function sttUnmeasured(){}
function endCall(){callActive=false;}
var srErrRun=0,SR_ERR_MAX=3;function _srErrStop(){S.srErrStop++;}
var speechSynthesis={cancel:function(){S.cancels++;}};function _ttsStop(){S.ttsStops++;}
`;
const after = `
return { quickSay:quickSay, voiceTurn:voiceTurn, rec:recordUtterance, listen:listen, prec:precisionSTT, start:function(){callActive=true;callSeq++;},
  hang:function(){callActive=false;} };`;

const tick = () => new Promise(r => setImmediate(r));
async function flush() { for (let i = 0; i < 6; i++) await tick(); }
function make(opts) {
  const S = Object.assign({ prec: true, now: 0, rafs: [], sttPosts: 0, fetchQ: [], apiCalls: [], apiQ: [], speaks: [], speakCb: null,
    tr: [], toasts: [], recs: [], srs: [], loud: false, srErrStop: 0, cancels: 0, ttsStops: 0 }, opts);
  S.MR = function () { const me = this; me.state = 'inactive'; me.mimeType = 'audio/webm'; S.recs.push(me);
    me.start = function () { me.state = 'recording'; };
    me.stop = function () { me.state = 'inactive'; if (me.ondataavailable) me.ondataavailable({ data: { size: 3 } }); if (me.onstop) me.onstop(); }; };
  S.MR.isTypeSupported = function () { return true; };
  S.AC = function () { this.state = 'running'; this.createMediaStreamSource = function () { return { connect() {}, disconnect() {} }; };
    this.createAnalyser = function () { return { fftSize: 512, getByteTimeDomainData: function (b) { b.fill(S.loud ? 250 : 128); } }; }; };
  S.FR = function () { const me = this; me.readAsDataURL = function () { me.result = 'data:audio/webm;base64,QUJD'; Promise.resolve().then(function () { me.onloadend(); }); }; };
  S.Blob = function () {};
  if (opts && opts.sr) S.SR = function () { const me = this; S.srs.push(me); me.running = false;
    me.start = function () { me.running = true; }; me.stop = function () { me.running = false; if (me.onend) me.onend(); }; };
  const f = new Function('S', prelude + code + after)(S);
  return { S, f };
}
function frames(S) { const fs = S.rafs; S.rafs = []; fs.forEach(function (fn) { fn(); }); }
const recording = S => S.recs.filter(r => r.state === 'recording').length;
// 손님이 한 번 말함: 소리 0.1초 뒤 조용 1.4초(녹음이 끝나 서버 인식으로 감)
async function speakOnce(S) { S.loud = true; S.now += 100; frames(S); S.loud = false; S.now += 1400; frames(S); await flush(); }
const REPLY = { reply: '확인했습니다' };

async function main() {
  const out = {};
  // 1) 실시간 정밀: 녹음 중 빠른 답변 → 녹음이 바로 멈추고, 답을 다 읽은 뒤 녹음은 하나, 한 번 말하면 서버 인식도 한 번
  let m = make({});
  m.f.start(); await m.f.rec(); frames(m.S);
  m.f.quickSay('네'); frames(m.S); const afterQuick = recording(m.S);
  m.S.apiQ[0].res(REPLY); await flush(); m.S.speakCb(); await flush();
  const afterReply = recording(m.S);
  await speakOnce(m.S);
  out.vad = { afterQuick, afterReply, sttPosts: m.S.sttPosts, apiCalls: m.S.apiCalls, speaks: m.S.speaks };
  // 2) 서버 인식을 기다리는 중 빠른 답변 → 늦게 온 인식 결과는 봇에게 보내지 않음
  m = make({});
  m.f.start(); await m.f.rec(); frames(m.S); await speakOnce(m.S);
  const posted = m.S.sttPosts;
  m.f.quickSay('상담사 연결해 주세요'); m.S.fetchQ[0]({ status: 200, json: () => Promise.resolve({ text: '환불이요' }) }); await flush();
  out.inflight = { posted, apiCalls: m.S.apiCalls, tr: m.S.tr };
  // 3) 녹음이 막 끝나 서버로 보내기 직전 빠른 답변 → 유료 인식을 보내지 않음
  m = make({});
  m.f.start(); await m.f.rec(); frames(m.S);
  m.S.loud = true; m.S.now += 100; frames(m.S); m.S.loud = false; m.S.now += 1400; frames(m.S);
  m.f.quickSay('아니요'); await flush();
  out.before_post = { sttPosts: m.S.sttPosts, apiCalls: m.S.apiCalls };
  // 4) 브라우저 기본 인식: 반쯤 들은 말이 있을 때 빠른 답변 → 그 말은 보내지 않고, 답 전에는 다시 듣지 않음
  m = make({ prec: false, sr: true });
  m.f.start(); m.f.listen(); m.S.srs[0].onresult({ resultIndex: 0, results: [Object.assign([{ transcript: '환불' }], { isFinal: false })] });
  m.f.quickSay('네'); const srBefore = m.S.srs.length;
  m.S.apiQ[0].res(REPLY); await flush(); m.S.speakCb(); await flush();
  out.sr = { apiCalls: m.S.apiCalls, srBefore, srAfter: m.S.srs.length, running: m.S.srs.filter(s => s.running).length };
  // 4-1) 기본 인식이 아무것도 못 들었을 때 빠른 답변 → 답을 기다리는 동안 듣기를 새로 열지 않음
  m = make({ prec: false, sr: true });
  m.f.start(); m.f.listen(); m.f.quickSay('네');
  out.sr_empty = { srs: m.S.srs.length, apiCalls: m.S.apiCalls };
  // 5) 통화 없이 빠른 답변: 예전처럼 답을 읽어 줌, 녹음은 열지 않음
  m = make({});
  m.f.quickSay('예약 변경하고 싶어요'); m.S.apiQ[0].res(REPLY); await flush();
  out.no_call = { apiCalls: m.S.apiCalls, speaks: m.S.speaks, recs: m.S.recs.length };
  // 6) 빠른 답변 없이 정상: 말이 없으면 녹음을 다시 열고, 한 번 말하면 서버 인식 한 번
  m = make({});
  m.f.start(); await m.f.rec(); frames(m.S); m.S.now += 4000; frames(m.S); await flush();
  const reopened = m.S.recs.length; frames(m.S);
  await speakOnce(m.S);
  out.normal = { reopened, recording: recording(m.S), sttPosts: m.S.sttPosts };
  // 7) 봇이 답을 읽는 도중 빠른 답변: 읽던 음성을 멈추고, 앞 답의 끝 알림이 와도(취소에도 끝 알림을 주는 브라우저) 듣기를 열지 않음.
  //    새 답을 다 읽은 뒤 듣기는 하나
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); m.S.apiQ[0].res(REPLY); await flush();
  const oldCb = m.S.speakCb;
  m.f.quickSay('네'); oldCb(); await flush();
  const afterOld = m.S.recs.length;
  m.S.apiQ[1].res({ reply: '접수했습니다' }); await flush(); m.S.speakCb(); await flush();
  out.barge = { cancels: m.S.cancels, ttsStops: m.S.ttsStops, afterOld, recording: recording(m.S), apiCalls: m.S.apiCalls };
  // C54) 통화 중 「정밀 녹음」 단추: 실시간 녹음을 멈추고 그 녹음 하나만 보냄
  const TXT = t => ({ status: 200, json: () => Promise.resolve(t) });
  m = make({});
  m.f.start(); await m.f.rec(); frames(m.S);
  await m.f.prec(); frames(m.S); const precOnly = recording(m.S);
  m.S.loud = true; m.S.now += 100; frames(m.S); m.S.loud = false; m.S.now += 1400; frames(m.S); await flush();
  const postsWhile = m.S.sttPosts;
  await m.f.prec(); await flush();
  m.S.fetchQ[m.S.fetchQ.length - 1](TXT({ text: '환불해 주세요' })); await flush();
  out.prec_call = { precOnly, postsWhile, sttPosts: m.S.sttPosts, apiCalls: m.S.apiCalls };
  // C54 다시 봄) 봇이 답을 만드는 동안 정밀 녹음을 누름 → 답을 읽은 뒤에도 녹음은 정밀 녹음 하나
  m = make({});
  m.f.start(); m.f.voiceTurn('환불해 주세요'); await m.f.prec();
  m.S.apiQ[0].res(REPLY); await flush(); m.S.speakCb(); await flush();
  out.prec_busy = { recording: recording(m.S), recs: m.S.recs.length };
  // C54-1) 통화 중 정밀 인식이 실패하면 그 통화를 다시 들음(예전엔 실시간 녹음이 따로 돌아 괜찮았지만, 멈춘 뒤에는 다시 열어야 함)
  m = make({});
  m.f.start(); await m.f.rec(); frames(m.S); await m.f.prec(); await m.f.prec(); await flush();
  m.S.fetchQ[0](TXT({ error: '음성 인식 서버 오류' })); await flush();
  out.prec_fail = { recording: recording(m.S), toasts: m.S.toasts, apiCalls: m.S.apiCalls };
  // C54-2) 정밀 녹음 중 통화를 끊으면 그 녹음은 서버로 보내지 않음
  m = make({});
  m.f.start(); await m.f.prec(); m.f.hang(); await m.f.prec(); await flush();
  out.prec_hang = { sttPosts: m.S.sttPosts, apiCalls: m.S.apiCalls };
  // C54-3) 통화 없이 정밀 녹음: 예전처럼 보내고 답함, 실패면 듣기를 열지 않음
  m = make({});
  await m.f.prec(); await m.f.prec(); await flush(); m.S.fetchQ[0](TXT({ text: '배송 문의요' })); await flush();
  const noCallApi = m.S.apiCalls.slice();
  m = make({});
  await m.f.prec(); await m.f.prec(); await flush(); m.S.fetchQ[0](TXT({ text: '' })); await flush();
  out.prec_no_call = { apiCalls: noCallApi, emptyRecs: m.S.recs.length, emptyToasts: m.S.toasts };
  // C55) 봇이 답을 만드는 중에 정밀 인식 결과가 두 번 옴 → 잡아 두었다가 답을 읽은 뒤 순서대로 한 줄로 한 번만 보냄
  async function heldRun(end) {
    const k = make({});
    k.f.start(); k.f.voiceTurn('환불해 주세요');
    await k.f.prec(); await k.f.prec(); await flush(); k.S.fetchQ[0](TXT({ text: '배송이요' })); await flush();
    await k.f.prec(); await k.f.prec(); await flush(); k.S.fetchQ[1](TXT({ text: 'AS도요' })); await flush();
    const mid = k.S.apiCalls.slice();
    if (end === 'hang') k.f.hang();
    if (end === 'newcall') { k.f.hang(); k.f.start(); }
    k.S.apiQ[0].res(REPLY); await flush(); if (k.S.speakCb) k.S.speakCb(); await flush();
    return { mid, apiCalls: k.S.apiCalls, tr: k.S.tr, recs: k.S.recs.length, apiQ: k.S.apiQ.length };
  }
  out.held = await heldRun('ok');
  out.held_hang = await heldRun('hang');
  out.held_newcall = await heldRun('newcall');
  process.stdout.write(JSON.stringify(out));
}
main().catch(function (e) { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
