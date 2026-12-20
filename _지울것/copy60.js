const fs = require('fs');
const f = 'public/admin.html';
let s = fs.readFileSync(f, 'utf8');
const pairs = [
  ['<div class="l">의도분석 정확도</div>', '<div class="l">인텐트 분석 정확도</div>'],
  ['<div class="l">의도 재분류</div>', '<div class="l">인텐트 재분류</div>'],
  ['<span>바지인(끼어들기) 즉시 의도분석</span>', '<span>바지인(끼어들기) 즉시 인텐트 분석</span>'],
  ['<span>생성형 AI(sLLM 의도분류 + RAG)</span>', '<span>생성형 AI(sLLM 인텐트 분류 + RAG)</span>'],
  ['STT, TTS 자연스러움, 의도분석 정확도,', 'STT, TTS 자연스러움, 인텐트 분석 정확도,'],
  ['부적절 답변 거부, 생성 정확도, 의도 재분류)', '부적절 답변 거부, 생성 정확도, 인텐트 재분류)'],
  ['최근 대화의 감정, 키워드, 의도를 실시간 분석합니다', '최근 대화의 감정, 키워드, 인텐트를 실시간 분석합니다'],
  ['<tr><td>의도 분석</td>', '<tr><td>인텐트 분석</td>'],
  ['F1, 의도 정확도 ≥90%', 'F1, 인텐트 정확도 ≥90%'],
  ['<b>의도 1,240, 질의 38,510</b>', '<b>인텐트 1,240, 질의 38,510</b>'],
  ['학습데이터(의도, 질의, 답변, 시나리오)', '학습데이터(인텐트, 질의, 답변, 시나리오)'],
  ['<b>의도 재분류</b></div><div class="arrow">', '<b>인텐트 재분류</b></div><div class="arrow">'],
  ["'<span class=\"tag intent\">의도: '", "'<span class=\"tag intent\">인텐트: '"],
  ["add('의도',it.name", "add('인텐트',it.name"],
  ["prompt('의도명 입력','신규 의도')", "prompt('인텐트명 입력','신규 인텐트')"],
  ["toast('의도 추가: '+n)", "toast('인텐트 추가: '+n)"],
  ["['nlu','NLU 의도']", "['nlu','NLU 인텐트']"],
  ["[['의도','학습발화','정확도']]", "[['인텐트','학습발화','정확도']]"],
  ["['의도 분석',0.88,", "['인텐트 분석',0.88,"],
  ['<th>단계/의도</th>', '<th>단계/인텐트</th>'],
  ['의도 학습과 배치 테스트를 할 수 없습니다', '인텐트 학습과 배치 테스트를 할 수 없습니다'],
  ["'의도재분류'", "'인텐트 재분류'"],
];
let n = 0;
for (const [a, b] of pairs) {
  const c = s.split(a).length - 1;
  if (c === 0) { console.log('MISS', a); continue; }
  s = s.split(a).join(b);
  n += c;
}
fs.writeFileSync(f, s, 'utf8');
console.log('replaced', n);
