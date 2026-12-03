# DESIGN_LOG

## 2026-11-19 문구 정리 (웹 개편 기준서 4절)
- 바꾼 화면: `public/index.html`, `public/lp.html`, `public/console.html` (소개 화면). 색, 레이아웃, 사진은 그대로.
- 전: 「24시간 멈추지 않는」, 「상담의 절반을 AI가」, 처리율 78%, 응답 0.9초, CSAT 4.6, 별점 후기, 「15년 경험」, 화살표와 가운뎃점.
- 후: 업무 장면 중심 문장, 측정하지 않은 수치와 후기 삭제, 목업 KPI는 「샘플」 표기, 「데모」는 「체험」으로 변경.
- 메모: `public/console.html` 파일 끝에 NUL 바이트가 있다(HEAD에도 있던 것, 이번 변경과 무관). 별도 정리 필요.

## 2026-11-25 용어 표준 적용 (문구 용어표준 4절)
- 바꾼 화면: `public/index.html`, `public/lp.html`, `public/console.html`. 색, 레이아웃, 기능 id는 그대로.
- 전: 상담원, 상담원 연결, QA 채점, 「조회해 드릴게요」. 후: 상담사, 상담사 전환, QA 평가, 「바로 조회합니다」.
- 미진행: DS 1~2단계(토큰, 골격). 토큰 원본 `gowon-ds.css`와 `시안.html`이 이 실행의 작업 폴더 밖이라 읽지 못했다. 다음 실행에서 접근 가능할 때 진행.
- 미진행: `admin.html`, `react.html`, `privacy.html`, `terms.html` 문구 대조(다음 묶음).

## 2026-11-26 문구 정리 2차 (admin 제외 묶음)
- 바꾼 화면: `public/terms.html`, `public/privacy.html`, `public/react.html`. 색, 레이아웃, 기능은 그대로.
- 전: 경고 이모지, 가운뎃점 구분, 「대시보드」, 「채팅 데모」. 후: 이모지와 가운뎃점 제거, 「운영 현황」, 「채팅 샘플」, 날짜 2026.07.15 표기.
- 미진행: `admin.html`(금지 후보 다수, 다음 실행), DS 1~2단계(토큰 원본 폴더가 작업 허용 범위 밖이라 읽지 못함). 약관과 개인정보처리방침 본문은 법무 검토 대상이라 손대지 않음.

## 2026-11-24 감리 지적 (디자인 시스템 감리, 직접 고치지 않음)
- 감리 지적: 이 정적 포털 `public/` 은 DS v1.0 토큰(`--gw-*`, #0C66E4) 도입 0건. `admin.html`, `console-theme.css`, `console-pages.css` 가 옛 기준이다. 플랫폼의 콜봇 앱(DS 2단계 2차)과 구분해서 기록할 것.
- 감리 지적: §2 금지 후보 검출은 `admin.html` 97, `index.html` 25, `lp.html` 27, `react.html` 16, `console-theme.css` 12, `console-pages.css` 7, `privacy.html`, `terms.html` 각 2.
- 감리 지적: `public/console.html` 파일 끝 NUL 바이트 아직 정리 전. → 2026-11-24 정리함(367,867B → 35,404B, 본문 변경 없음).

## 2026-11-26 문구 정리 3차 (admin.html)
- 바꾼 화면: public/admin.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 상담원, 내려받기, 데모 데이터, 이모지, 가운뎃점 구분. 후: 상담사, 다운로드, 샘플 데이터, 이모지 제거, 쉼표 구분.
- 정산 CSV 비고는 서버 표식(데모 데이터)과 일치시키려고 그대로 둠. 테스트 기대값 2건(test_escalation_store, test_settlement_lines)은 새 문구로 수정.
- 미진행: DS 1~2단계(토큰 원본 폴더가 작업 범위 밖), console-theme.css와 console-pages.css 의 금지 후보, admin.html 의 줄표와 화살표.

## 2026-11-27 문구 정리 4차 (react.html, lp.html, console.html)
- 바꾼 화면: public/react.html, lp.html, console.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 이모지 메뉴 아이콘, 대시보드, 품질성능평가, 데모 표기. 후: 이모지 제거, 운영 현황, QA 평가, 샘플 표기.
- 미진행: DS 1~2단계, admin.html 의 줄표와 화살표, console-theme.css와 console-pages.css 의 금지 후보.

## 2026-11-27 문구 정리 5차 (조사 오류, react)
- 바꾼 화면: public/admin.html, public/react.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「상담사으로 전환되었습니다」, 「상담사이」, 흐름 화살표, 가운뎃점. 후: 「상담사로 전환했습니다」, 「상담사가」, 구분 기호 정리.
- 미진행: DS 1~2단계(토큰 원본 폴더가 작업 범위 밖), admin.html 의 줄표 다수, console-theme.css와 console-pages.css 의 금지 후보.

## 2026-11-28 문구 정리 6차 (admin, react)
- 바꾼 화면: public/admin.html, public/react.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「데모, 실측 아님」, 「데모용 샘플」, 「내려받았습니다」, 「로컬·데모 환경」, 「⚙ 운영설정」, 시나리오 표의 가운뎃점, 줄표, 화살표. 후: 샘플 표기, 다운로드, 「운영 설정」, 쉼표와 「~ 시」 표기.
- 미진행: 메뉴 「콜봇 데모」 명칭(번역 사전과 안내문이 묶여 있어 별도 정리), admin.html 주석 밖 줄표 일부, console-theme.css와 console-pages.css 의 금지 후보, DS 1~2단계(토큰 원본이 작업 범위 밖).

## 2026-11-28 문구 정리 7차 (admin, manifest)
- 바꾼 화면: public/admin.html, public/manifest.json. 색, 레이아웃, 기능 id는 그대로.
- 전: 옵션 목록의 줄표, 연동 안내의 화살표, 가운뎃점 구분. 후: 쌍점과 쉼표, 문장형 순서 표기.
- 미진행: 값 없음 표시용 줄표(JS 렌더), 메뉴 「콜봇 데모」, console-theme.css와 console-pages.css 금지 후보, DS 1~2단계(토큰 원본이 작업 범위 밖).

## 2026-11-29 DS 1단계 토큰 적용 (admin 콘솔)
- 바꾼 파일: public/gowon-tokens.css(신규, gowon-ds.css 의 :root 토큰 사본), public/gowon-ds.css(신규, 원본 사본, 2단계에서 사용), public/console-theme.css(:root 값을 --gw-* 참조로 교체), public/admin.html(토큰 CSS 연결).
- 전: 임의 색(#2457C5 등)과 14px 모서리. 후: --gw-blue-600 #0C66E4, 상태색, 모서리 8px, 그림자가 gowon-ds 토큰 값. 기능 id, 경로, API는 그대로. 다크 모드 값은 기존 유지(v1.1 대상).
- 검증: pytest 2882건 통과, scripts/verify.py 통과. 1440, 1024, 390 폭 화면 확인은 브라우저 없이 실행되어 하지 못함. 그래서 「DS 1단계 완료」는 적지 않고 다음 실행에서 폭 확인 후 확정.
- 미진행: console.html, index.html, lp.html, react.html 토큰 연결, DS 2단계 골격, 메뉴 「콜봇 데모」 명칭.

## 2026-11-29 감리 지적 (디자인 시스템 감리, 직접 고치지 않음)
- 감리 지적: `public/` 은 11-24 이후 DS 토큰 도입 여전히 0건(`--gw-*` 없음). 문구 정리 7차까지 진행했으나 DS 1~2단계가 5회 연속 「토큰 원본이 작업 범위 밖」으로 미진행이다. 토큰 값은 `gowon-ds.css` 의 `:root` 블록이니 이 저장소 안에 사본을 두고 시작할 것(Chatbot, D-ARS, Voice 가 그렇게 했다).
- 감리 지적: §2 금지 후보 215건(`admin.html` 97, `console.html` 27, `lp.html` 27, `index.html` 25, `react.html` 16, `console-theme.css` 12, `console-pages.css` 7, `privacy.html`, `terms.html` 각 2). 11-24 이후 줄지 않았다.
- 감리 지적: `console.html` NUL 바이트는 11-24 에 정리된 것으로 기록됨. 메뉴 「콜봇 데모」 명칭은 표준 4절(데모 → 샘플)에 따라 정리 대상.

## 2026-11-29 DS 1단계 토큰 연결 확대 (index, console, lp)
- 바꾼 파일: public/index.html, console.html, lp.html (gowon-tokens.css 연결, :root 값을 --gw-* 참조로 교체, console와 lp 의 주황 그림자를 토큰 블루로 교체).
- 전: 옛 임의 색(#2457C5, 주황 #c2542f 계열), 모서리 16~18px. 후: --gw-blue-600 #0C66E4, 상태색, 카드 모서리 8px, 그림자 gowon-ds 값. 기능 id, 경로, API는 그대로.
- 검증: pytest 2882건, scripts/verify.py 통과. 1440, 1024, 390 폭 화면 확인은 브라우저 없이 실행되어 하지 못해 「DS 1단계 완료」는 적지 않는다.
- 미진행: react.html 토큰 연결, DS 2단계 골격, 메뉴 「콜봇 데모」 명칭, WORKORDER_STT_GOWON_1031.md 항목.

## 2026-11-29 DS 1단계 토큰 연결 (react) 및 메뉴 명칭
- 바꾼 파일: public/react.html(gowon-tokens.css 연결, :root 값을 --gw-* 참조로 교체, 주황 강조색을 토큰 블루로), public/admin.html(메뉴 「콜봇 데모」를 「콜봇 샘플」로, 번역 사전 키 동일하게).
- 검증: pytest 2882건, scripts/verify.py 통과. 1440, 1024, 390 폭 화면 확인은 브라우저 없이 실행되어 하지 못해 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격, console-theme.css와 console-pages.css 의 금지 후보.

## 2026-11-30 문구 정리 8차 (console-theme.css)
- 바꾼 파일: public/console-theme.css(대화록 임시 표시의 가운뎃점 문구).
- 전: 「고객 · 듣는 중」. 후: 「고객 음성 인식 중」. 나머지 금지 후보는 CSS 주석이라 화면에 보이지 않는다.
- 검증: pytest 2882건, scripts/verify.py 통과. 폭 확인은 브라우저 없이 실행되어 하지 못했고 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격. 11-29 화면 검사의 지적 1건은 보이스 스튜디오 줄이라 이 저장소 대상이 아니다.

## 2026-12-01 문구 정리 10차 (admin 메뉴와 칩)
- 바꾼 파일: public/admin.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「접속·녹취 로그」, 「공통코드·메뉴」, 「녹취·마스킹」. 후: 「접속 및 녹취 로그」, 「공통 코드와 메뉴」, 「녹취 마스킹」(메뉴, 화면 제목, 메뉴 배열 동일 반영).
- 검증: pytest 2882건, scripts/verify.py 통과. 폭 확인은 브라우저 없이 실행되어 하지 못했고 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격, admin.html 본문과 표의 가운뎃점, 줄표 다수. index.html, privacy.html, terms.html 의 잔여 기호는 모두 주석이라 화면에 보이지 않는다.

## 2026-12-01 문구 정리 11차 (admin 흐름 노드와 KPI 보조 문구)
- 바꾼 파일: public/admin.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「녹취·STT」, 「수집·전처리·역파일」, 「KBQA·IRQA」, 「비속어·예외」 등. 후: 쉼표로 나열(「녹취, STT」 등) 11곳.
- 검증: pytest 2882건, scripts/verify.py 통과. 폭 확인은 브라우저 없이 실행되어 하지 못했고 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격, admin.html 본문과 표의 가운뎃점 다수, 줄표. 11-29 화면 검사 지적 1건(보이스 스튜디오)은 이 저장소 대상이 아니다.

## 2026-12-02 문구 정리 12차 (admin 라벨의 가운뎃점)
- 바꾼 파일: public/admin.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「예약·접수」, 「반품·교환·환불」, 「결제·정산 문의」, 「신청·고객·상담 검색」 등 33곳. 후: 「예약 및 접수」, 「반품, 교환, 환불」, 쉼표 나열로 정리.
- 검증: pytest 2882건(전체 실행 중 시간 경계 테스트 1건이 한 번 실패했고 단독 재실행에서 통과), scripts/verify.py 통과. 폭 확인은 브라우저 없이 실행되어 하지 못했고 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격, admin.html 본문의 가운뎃점 잔여분과 줄표. 12-01 화면 검사 지적 1건(보이스 스튜디오)은 이 저장소 대상이 아니다.

## 2026-12-02 문구 정리 13차 (admin 지식 항목과 학습 단계의 가운뎃점)
- 바꾼 파일: public/admin.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「전화·온라인」, 「접수·배정」, 「형태소·엔티티 전처리」 등 8곳. 후: 「전화나 온라인」, 「접수하고 배정」, 「형태소와 엔티티 전처리」 등.
- 검증: 아래 보고 참조. 폭 확인은 브라우저 없이 실행되어 하지 못했고 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격, admin.html 가운뎃점 잔여분과 줄표. 화면 검사 지적 1건(보이스 스튜디오)은 이 저장소 대상이 아니다.

## 2026-12-02 문구 정리 14차 (admin 지표 카드와 표 항목)
- 바꾼 파일: public/admin.html. 색, 레이아웃, 기능 id는 그대로.
- 전: 「문자·알림」, 「단계별 전환·이탈」, 「반품·교환」, 「발화 속도·음량 조절」, 「측정·로그」. 후: 「문자 및 알림」, 「단계별 전환과 이탈」, 「반품, 교환」, 「발화 속도와 음량 조절」, 「측정과 로그」.
- 검증: pytest 2882건, scripts/verify.py 통과. 폭 확인은 브라우저 없이 실행되어 하지 못했고 「DS 1단계 완료」는 적지 않는다.
- 미진행: DS 2단계 골격, admin.html 가운뎃점 잔여분과 줄표. 화면 검사 지적 1건(보이스 스튜디오)은 이 저장소 대상이 아니다.

## 2026-12-03 PolyFlow 1 (음성 상담 화면 테스트 통화 패널)
- 바꾼 파일: public/admin.html. 메뉴, 기능 id, API, 계산은 그대로. 벤치마킹 문서 4-6 「AICC 포털, 콜봇 v2」 줄.
- 추가: 음성 상담 화면 대화 영역 아래에 탭 3개 패널(키패드, 실행 경로, 로그). 키패드는 숫자를 모아 통화 중에만 고객 발화로 전송, 실행 경로는 턴별 고객 입력, 의도, 결과 표, 로그는 시각별 기록. 실제 교환기 키 입력은 연동 전이라 화면에 명시했다.
- 검증: pytest 2882건, scripts/verify.py 통과. 1440, 1024, 390 폭 확인은 브라우저 없이 실행되어 하지 못했다.
- 미진행: callbot 시나리오 화면 흐름도 등 나머지 PolyFlow 항목은 다른 저장소 대상. 이 저장소는 위 줄이 전부다.
