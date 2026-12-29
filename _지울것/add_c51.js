const fs = require('fs');
const p = 'D:/Desktop/GOWON/Dev/_자동개발/prompts/_전서비스과제_1224.md';
const t = fs.readFileSync(p, 'utf8').split('\n');
if (t.some(l => l.startsWith('| C51 '))) { console.log('이미 있음'); process.exit(0); }
const i = t.findIndex(l => l.startsWith('| C50 '));
if (i < 0) throw new Error('C50 줄 없음');
const commit = process.argv[2] || '(커밋 전)';
const row = '| C51 | 테스트 통화의 정밀 인식(서버 음성 인식)이 계속 실패하면 말할 때마다 「STT 오류」만 뜨고 봇이 답하지 않음(12-29 밤 작업자가 더함, 표를 다 끝낸 뒤 처음 온 고객 눈으로 찾음) | ' +
  '완료(12-29 밤): 먼저 옛 판으로 재현(502 를 5번 받으면 알림 5번, 다시 녹음 5번, 통화가 끝나지 않고 봇 답 0번). admin.html 에 `_sttFail`, `_sttPost`, `sttFails`, `sttOff`. 처음 한 번은 예전처럼 「STT 오류: 까닭」과 다시 녹음, 이어서 2번째면 브라우저 기본 인식이 있으면 「[안내] 정밀 인식이 이어서 실패해 이 통화는 브라우저 기본 인식으로 듣습니다. 까닭: …」 뒤 그 통화는 기본 인식(nextListen 도), 없으면 「[오류] 음성 인식이 이어서 실패해 통화를 마칩니다 …」로 마침. 인식 성공(빈 인식 포함)이면 셈을 0 으로, 통화 시작 때 둘 다 처음으로. JSON 아닌 답은 「답을 읽지 못했습니다(응답 n)」, 연결 끊김은 「연결하지 못했습니다」로 같은 셈에 넣음(예전에는 연결 끊김만 기본 인식으로 한 번 넘기고 브라우저 인식이 없으면 녹음으로 돌아가 되풀이). 글이 아닌 error 는 정해진 글로. 설정 없음(C43)은 그대로. 서버는 바꾸지 않음. 시험 8건(tests/test_console_stt_fail.py, 전체 3353건, verify.py 통과). 화면 폭과 실제 마이크는 못 봄 | ' + commit + ' |';
t.splice(i + 1, 0, row);
fs.writeFileSync(p, t.join('\n'));
console.log('더함', i + 2);
