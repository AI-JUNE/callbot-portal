// C45 콘솔 테스트 통화의 speak/_brSpeak(admin.html) — 가짜 Audio, speechSynthesis 로 돌린다(서버 호출 없음).
// 사용: node tests/console_speak_harness.js <admin.html 경로>  → 결과 JSON 한 줄
'use strict';
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
function cut(from, to) {
  const a = h.indexOf(from);
  const b = h.indexOf(to, a + from.length);
  if (a < 0 || b < 0) throw new Error('찾지 못함: ' + from);
  return h.slice(a, b) + '\n';
}
const code = cut('function _brSpeak', 'let recog=null');

const prelude = `
const chk={checked:S.checked};function $(s){return s==='#speak'?chk:null;}
function _koVoice(){return null;}
class Audio{constructor(src){this.src=src;S.audios.push(this);}play(){S.plays++;if(S.playThrows)throw new Error('x');return S.play(this);}pause(){S.paused++;}}
class SpeechSynthesisUtterance{constructor(t){this.text=t;}}
const speechSynthesis={cancel(){S.cancels++;const c=S.speaking;S.speaking=null;if(c&&c.onerror)c.onerror({error:'interrupted'});},
  speak(u){S.spoken.push(u.text);S.speaking=u;S.onSpeak(u);}};
`;
function env(opt) {
  const S = Object.assign({ checked: true, audios: [], plays: 0, cancels: 0, spoken: [], speaking: null, cbs: 0, paused: 0,
    play: () => Promise.resolve(), onSpeak: () => {} }, opt);
  const f = new Function('S', prelude + code + '\nreturn {speak,_brSpeak,_ttsStop};')(S);
  S.cb = () => { S.cbs++; };
  return { S, f };
}
const flush = () => new Promise((r) => setTimeout(r, 0));
const pick = (S) => ({ cbs: S.cbs, spoken: S.spoken.length, plays: S.plays, audios: S.audios.length });

(async () => {
  const out = {};
  // 1) 서버 음성 정상: 끝나면 cb 한 번
  let e = env();
  e.f.speak('안녕하세요', e.S.cb); await flush(); e.S.audios[0].onended(); e.S.audios[0].onended();
  out.ok = pick(e.S);
  out.ok.src = e.S.audios[0].src;
  // 2) 서버 음성 실패: onerror 와 play 거절이 둘 다 옴 → 브라우저 음성 한 번, 끝나면 cb 한 번
  e = env({ play: (a) => { setTimeout(() => a.onerror && a.onerror(), 0); return Promise.reject(new Error('NotSupported')); } });
  e.f.speak('안녕하세요', e.S.cb); await flush(); await flush();
  out.both_fail = { ...pick(e.S), cancels: e.S.cancels, before_end: e.S.cbs };
  e.S.speaking.onend(); out.both_fail.cbs = e.S.cbs;
  // 3) 브라우저 음성도 오류(합성 실패) → 다음 듣기로 가도록 cb 한 번
  e = env({ play: () => Promise.reject(new Error('NotAllowed')), onSpeak: (u) => setTimeout(() => u.onerror({ error: 'synthesis-failed' }), 0) });
  e.f.speak('안녕하세요', e.S.cb); await flush(); await flush(); await flush();
  out.both_tts_fail = pick(e.S);
  // 4) 우리가 끊음(cancel → interrupted)은 예전처럼 cb 를 부르지 않는다
  e = env({ play: () => Promise.reject(new Error('x')) });
  e.f.speak('안녕하세요', e.S.cb); await flush(); await flush();
  const u = e.S.speaking; u.onerror({ error: 'interrupted' }); u.onerror({ error: 'canceled' });
  out.interrupted = pick(e.S);
  // 5) 소리 끔, 빈 글 → 바로 cb 한 번, 서버 음성 안 부름
  e = env({ checked: false }); e.f.speak('안녕', e.S.cb); out.muted = pick(e.S);
  e = env(); e.f.speak('', e.S.cb); out.empty = pick(e.S);
  // 6) play 가 바로 예외를 던져도 브라우저 음성 한 번
  e = env({ playThrows: true }); e.f.speak('안녕', e.S.cb); await flush();
  out.play_throws = pick(e.S);
  // 7) 서버 음성 끝난 뒤 늦게 온 오류는 무시(두 번 말하지 않음)
  e = env(); e.f.speak('안녕', e.S.cb); await flush(); e.S.audios[0].onended(); e.S.audios[0].onerror();
  out.late_error = pick(e.S);
  // 8) cb 없이 불러도 예외 없음
  e = env({ play: () => Promise.reject(new Error('x')), onSpeak: (x) => x.onerror({ error: 'synthesis-failed' }) });
  e.f.speak('안녕'); await flush(); out.no_cb = pick(e.S);
  // 9) C45 다시 봄: 통화 종료(_ttsStop)는 틀고 있는 서버 음성을 멈추고, 그 뒤 끝·오류가 와도 cb·대체 음성 없음
  e = env(); e.f.speak('안녕하세요', e.S.cb); await flush();
  const a9 = e.S.audios[0]; e.f._ttsStop(); e.f._ttsStop();
  out.stopped = { ...pick(e.S), paused: e.S.paused, onended: a9.onended, onerror: a9.onerror };
  // 10) 멈출 것이 없을 때(소리 끔, 처음)도 예외 없음
  e = env({ checked: false }); e.f._ttsStop(); e.f.speak('안녕', e.S.cb); e.f._ttsStop();
  out.stop_nothing = { ...pick(e.S), paused: e.S.paused };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => { process.stderr.write(String(err && err.stack || err)); process.exit(1); });
