// C46 콘솔 테스트 통화(음성)의 듣기(admin.html 의 listen, _micStop, recordUtterance) — 가짜 음성 인식, 마이크로 돌린다.
// 사용: node tests/console_listen_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('/* C46: 마이크를 쓸 수 없으면', 'function quickSay') + cut('async function recordUtterance', '/* ===== SLA 준수');

const prelude = `
const LANG='ko';let callActive=true,voiceFails=1,recog=null,finalText='',lastInterim='',barsId=null;var callSeq=0,lsnSeq=0;
let vadStream=null,vadCtx=null,vadRec=null,vadRAF=null;
class FakeSR{constructor(){S.srs.push(this);}start(){S.starts++;}stop(){}}
const window={SpeechRecognition:S.SR?FakeSR:undefined,MediaRecorder:S.MR?function(){}:undefined,AudioContext:S.AC};
const navigator={mediaDevices:S.MR?{getUserMedia(){S.gum++;return S.gumImpl();}}:undefined};
function endCall(){S.ended++;callActive=false;}
function addTr(r,t,interim){if(!interim)S.tr.push(t);}
function setOrb(a,b,c,d){S.orb=[a,b,c,d];}
function toast(t){S.toasts.push(t);}
function voiceTurn(t){S.turns.push(t);}
function normSTT(t){return (t||'').trim();}
function animBars(){}function setBars(){}function _mrMime(){return '';}
function nextListen(){S.next++;if(S.MR&&S.precRT)recordUtterance();else listen();}
`;
const tail = '\nreturn {listen,recordUtterance,_micFatal,get active(){return callActive;}};';
function env(opt) {
  const S = Object.assign({ SR: true, MR: true, AC: undefined, precRT: true, srs: [], starts: 0, gum: 0, ended: 0, tr: [],
    orb: null, toasts: [], turns: [], next: 0, gumImpl: () => Promise.reject(Object.assign(new Error('x'), { name: 'NotAllowedError' })) }, opt);
  const f = new Function('S', prelude + code + tail)(S);
  return { S, f };
}
const flush = async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setTimeout(r, 0)); };
const pick = (S, f) => ({ ended: S.ended, srs: S.srs.length, starts: S.starts, gum: S.gum, tr: S.tr, orb: S.orb, toasts: S.toasts, active: f.active });
const MSG = '[오류] 마이크나 음성 인식을 쓸 수 없어 통화를 마칩니다. 브라우저에서 이 사이트의 마이크 사용을 허용하고 마이크가 연결됐는지 확인한 뒤 통화 시작을 다시 눌러 주세요.';

(async () => {
  const out = { MSG };
  // 1) 기본 인식 + 마이크 거부: 오류 뒤 끝(onend)이 와도 다시 듣지 않고 한 번 알리고 마침
  for (const err of ['not-allowed', 'audio-capture', 'service-not-allowed']) {
    const e = env();
    e.f.listen(); const r = e.S.srs[0];
    r.onerror({ error: err }); r.onend();
    out['sr_' + err] = pick(e.S, e.f);
  }
  // 2) 기본 인식 + 말 없음(no-speech): 예전처럼 다시 듣는다
  let e = env();
  e.f.listen(); e.S.srs[0].onerror({ error: 'no-speech' }); e.S.srs[0].onend();
  out.sr_no_speech = pick(e.S, e.f);
  // 3) 기본 인식 + 네트워크 오류: 예전처럼 표시만 하고 다시 듣는다
  e = env();
  e.f.listen(); e.S.srs[0].onerror({ error: 'network' }); e.S.srs[0].onend();
  out.sr_network = pick(e.S, e.f);
  // 4) 기본 인식 없음 + 정밀 실시간 꺼짐 + 녹음 가능: 예전에는 listen 과 nextListen 이 서로 끝없이 불렀다
  e = env({ SR: false, precRT: false });
  let threw = null;
  try { e.f.listen(); } catch (x) { threw = x.name; }
  await flush();
  out.no_sr_rt_off = Object.assign(pick(e.S, e.f), { threw });
  // 5) 기본 인식 없음 + 녹음도 없음
  e = env({ SR: false, MR: false });
  e.f.listen(); out.no_sr_no_mr = pick(e.S, e.f);
  // 6) 기본 인식 있음 + 녹음 인식에서 마이크 거부: 기본 인식으로 넘기지 않고 마침
  e = env();
  await e.f.recordUtterance(); await flush();
  out.vad_denied = pick(e.S, e.f);
  // 7) 기본 인식 있음 + 녹음 인식이 다른 까닭으로 실패(AudioContext 없음): 예전처럼 기본 인식으로
  e = env({ gumImpl: () => Promise.resolve({ getTracks() { return []; } }) });
  await e.f.recordUtterance(); await flush();
  out.vad_other_fail = pick(e.S, e.f);
  // 8) 기본 인식 없음 + 녹음 인식이 다른 까닭으로 실패: 되풀이하지 않고 마침
  e = env({ SR: false, gumImpl: () => Promise.resolve({ getTracks() { return []; } }) });
  await e.f.recordUtterance(); await flush();
  out.vad_other_fail_no_sr = pick(e.S, e.f);
  // 9) 이미 끊은 통화: 아무것도 하지 않음
  e = env({ SR: false, MR: false });
  e.f.listen(); e.f.listen(); out.twice = pick(e.S, e.f);
  out.fatal = ['not-allowed', 'service-not-allowed', 'audio-capture', 'NotAllowedError', 'NotFoundError', 'NotReadableError', 'SecurityError',
    'no-speech', 'aborted', 'network', 'TypeError', undefined, ''].map((n) => e.f._micFatal(n));
  // 10) C46 다시 봄: 인터넷이 끊겨 network 오류가 결과 없이 이어짐 → 세 번째 끝에서 한 번 알리고 마침
  e = env();
  e.f.listen();
  for (let i = 0; i < 3; i++) { const r = e.S.srs[e.S.srs.length - 1]; r.onerror({ error: 'network' }); r.onend(); }
  out.sr_net_run = pick(e.S, e.f);
  // 11) 오류 두 번 → 결과(말을 들음)가 오면 다시 0 부터: 오류가 띄엄띄엄이면 마치지 않음
  e = env();
  e.f.listen();
  const step = (err, said) => { const r = e.S.srs[e.S.srs.length - 1]; if (err) r.onerror({ error: err });
    if (said) { r.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: said }], { isFinal: true })] }); }
    r.onend(); if (said && e.f.active) e.f.listen(); };
  step('network'); step('network'); step(null, '주문 조회'); step('network'); step('network');
  out.sr_net_reset = Object.assign(pick(e.S, e.f), { turns: e.S.turns });
  // 12) 말 없음(no-speech), 우리가 끊음(aborted)은 몇 번이어도 세지 않음
  e = env();
  e.f.listen();
  for (let i = 0; i < 6; i++) { const r = e.S.srs[e.S.srs.length - 1]; r.onerror({ error: i % 2 ? 'aborted' : 'no-speech' }); r.onend(); }
  out.sr_quiet_run = pick(e.S, e.f);
  // 13) 이미 끊긴 통화에서 늦게 온 끝: 두 번 알리지 않음
  e = env();
  e.f.listen();
  for (let i = 0; i < 3; i++) { const r = e.S.srs[e.S.srs.length - 1]; r.onerror({ error: 'network' }); r.onend(); }
  e.S.srs[e.S.srs.length - 1].onend();
  out.sr_net_late = pick(e.S, e.f);
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
