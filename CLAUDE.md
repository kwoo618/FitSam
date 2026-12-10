# spellhand

<!-- 사용법: 먼저 `/init` 실행 → 생성된 초안의 "스택" 부분만 남기고, 아래 섹션을 붙인다. -->

## 스택

Python 3.12 (.venv) / FastAPI (REST+WS) / SQLite+SQLAlchemy 2.x / pyserial(115200) /
mcp Python SDK(stdio) / Anthropic API / vanilla JS / Arduino C++ (Servo.h) / pytest

python / pytest / pip 는 항상 `.venv\Scripts\` 아래 것을 직접 호출한다.
전역 python은 3.10.11이며 의존성이 없다.

## 완료 판정

작업 후 반드시 실행:

- `powershell -ExecutionPolicy Bypass -File scripts\verify.ps1`

실패하면 스스로 고치고 재실행한다. **2회 실패 시 멈추고 보고한다.**
추측으로 통과시키지 않는다. 테스트를 고쳐서 통과시키지 않는다.

## 승인 필요 (실행 전 물어볼 것)

- DB 마이그레이션, `station.db` 조작·삭제
- `config/poses.json` · `config/words.json` 의 **값** 변경 (스키마 변경도 포함)
- `tools/gen_calibration.py` 실행 및 펌웨어 업로드
- `DEVICE_MODE=serial` 실기 구동 (전기팀 입회 없이 금지)
- `git push`, 외부 발송, Anthropic API 대량 호출

> 여기 적는 것으로 끝내지 말고 `.claude/settings.json`의 `ask`/`deny`로 실제로 막는다.

## 불변 규칙

R1. 하드웨어 종속 값은 `config/poses.json`에만 존재한다. 코드에 각도·flex 리터럴을 쓰지 않는다.
R2. `DeviceAdapter`는 Pose 객체(flex 5개)를 받는다. 글자 이름을 넘기지 않는다. 펌웨어는 글자를 모른다.
R3. 중립 자세와 안전 자세는 별개다. 서로 대체하지 않는다.
R4. clamp · 세션 락 · 캘리브레이션 해시가 최소 방어선이다. 이 셋의 테스트를 약화시키지 않는다.
R5. 추측으로 빈칸을 채우지 않는다. TBD는 TBD로 남긴다. 규칙을 바꾸면 `DECISIONS.md`에 이유를 남긴다.

## 건드리지 말 것

- `firmware/hand_controller/calibration.h` — 생성 산출물. 수기 편집 금지, `tools/gen_calibration.py`로만
- `config/poses.json`의 수치 — 전기팀 확정값
- `station.db` — 직접 조작 금지. 마이그레이션 스크립트로만
- `tests/` 중 clamp·락·해시 3종 — 구현을 통과시키려고 테스트를 완화하지 않는다

## 이 코드베이스의 관습

- 새 스타일을 도입하지 말고 주변 파일의 방식을 따른다
- 트랙(`discrimination` / `word`) 통계는 어떤 경로로도 섞이지 않는다
- 실패는 구조화된 형태로 반환한다. 에러 문자열을 즉흥 생성하지 않는다
- 요청한 것만 한다. 지나가다 본 코드를 리팩터링하지 않는다

## 기준 문서

`docs/` 아래에 있다. 작업 전 관련 절을 직접 읽는다.

- `docs/개발_PRD_v2.1.md` — 구현 사양. 절 번호로 참조한다. **이쪽이 기준이다**
- `docs/개발_PRD_v2.md` — 구본. 이력용으로만 남겨 둔다
- `docs/지문자_학습_로봇손_기획서_v3.md` — 왜 이렇게 만드는지. 설계 의도
- `docs/하드웨어_측정_요청서.md` — 전기팀 회신값의 출처

**문서보다 코드가 우선인 경우가 있다.** 문서 작성 후 대화에서 바뀐 결정이 있고,
그 근거는 `DECISIONS.md`에 있다. 문서와 코드가 어긋나면 임의로 문서 쪽에 맞추지 말고
`DECISIONS.md`를 확인한 뒤, 그래도 불분명하면 멈추고 물어본다.

알려진 불일치:
- **PRD 보드 표기.** PRD 8행과 18장 표는 `Arduino Uno`로 적혀 있으나 실제
  업로드·구동은 **UNO R4 WiFi(COM3)** 다. 코드가 맞다 — 핀은 `poses.json`에서
  오고 펌웨어는 보드 모델을 모른다
- **`station.html` heartbeat 주석.** 학습자 스크립트 끝의 heartbeat 주석은 "15초 주기"라고 적혀 있으나
  실제 `setInterval`은 10초다. **코드가 맞다** — PRD 10장의 15초는 만료(60초)
  전에 넘겨야 하는 *상한*이고, 10초는 여유를 둔 것이다. 고칠 것은 주석이다
- **PRD 14장 화면 주소.** PRD 는 `/practice.html` · `/teacher.html` 두 페이지로 적고
  있으나 지금은 `station.html` 한 화면의 두 모드다 (DECISIONS §52). 예전 주소는
  리다이렉트로 살아 있다
- **핏샘 v2 명세서 4.0 · 교사 탭 ①~⑤ · ③ 오른쪽 AI 호출 기록.** 명세서와 시안(`TeacherSetup` · `TeacherPlan`)은 숫자 탭과
  학습자 카드를 그린다. 지금은 단계 한 흐름 + [메뉴 ▾], 첫 화면은 교사 로그인만, MCP 로그는 메뉴 › 기술 정보 (DECISIONS §104). 코드가 맞다
- v2.1이 구본 v2의 불일치 3건(`servo_range_deg` 누락, Python 버전,
  마이그레이션 전제)은 모두 해소했다. 새로 어긋나는 것을 발견하면 여기 적는다
- **2026-09-29 전수 대조에서 찾은 불일치**는 `docs/현재_상태.md` 의 "문서 불일치" 절에 있다.
  대부분 PRD·기획서(제출 원문)가 DECISIONS 이후 변경을 따라가지 못한 것이다. 고치지 않고 모아 두었다.
  그중 PRD 8장 "마이그레이션 경로는 없다" 는 §63(`tools/migrate_db.py`)로 다시 어긋났다

## 현재 상태

- 목표: 신규 개발. 기준 문서는 기획서 v3 + PRD v2.1.
  **1차 완료 기준(Mock에서 판별 8 + 단어 4 세션 완주 + 트랙별 요약)은 달성했다.**

- 완료 (721테스트 통과 + 1 건너뜀 — 실제 API 호출 테스트는 `SPELLHAND_LIVE_LLM=1` 일 때만):
  - `config` — poses.json schema v2(핀 포함) + words.json 필터
  - `calibration` — flex ↔ 각도, 이중 clamp, CAL_HASH
  - `device` — Pose/DeviceAdapter(동기), MockDevice, SerialDevice, 팩토리
  - `db` `judge` `stats` `items` `safety` `session` — 세션 루프와 안전 게이트
  - `routes` — REST + WS, `station.html`, `mockhand.html`
  - `firmware/hand_controller` — P/H/Z/N 프로토콜. **UNO R4 WiFi(COM3)에 업로드·구동 확인**
  - `tools/gen_calibration.py` — calibration.h 생성 + `--check`
  - `mcp_server/server.py` — 3층 도구 9개, 구조화된 실패, `/ws/mcp-log`.
    스테이션의 REST 클라이언트다 (DECISIONS §46)
  - `server/agent.py` — 계획 생성 + 검증 10항목 + HITL + 규칙 폴백.
    **LLM은 계획 생성까지만이고 문항 내 적응은 규칙이다** (DECISIONS §47)
  - `web/station.html` — 학습자/교사 두 모드 한 화면 (DECISIONS §52). 학습자 모드는
    훈련 + "내 진행"(난이도·깊이쌍 해금 진척도·세션별 정확도, 혼동 데이터 없음).
    교사 모드는 진단 뷰 (PRD 14.2). MCP 로그 패널, 계획 생성·검증
    결과, HITL 승인·거부, 트랙별 통계. 승인 거부는 코드를 그대로 보이고
    다음 동작을 한 줄 덧붙인다. 락이 물린 경우에만 손 놓기를 내놓는다
    (DECISIONS §45 · §48)
  - 공부 모드 + 답 입력 방법 (DECISIONS §56). 학습자 모드 탭이 홈 / 글자(공부) / 훈련 / 내 진행.
    공부는 별도 컨트롤러(`server/study.py`, `sessions.source=study`)로 락·게이트는
    같고 기록 코드가 없다. 글자 버튼은 `GET /api/letters`(poses.json). 훈련 답 입력은
    타자·버튼·끌어 놓기 중 하나를 세션 시작 때 고르고 `sessions.plan_json` 에 남는다.
    **혼동쌍 힌트는 공부 모드에도 없다** (§56 — §52 의 깊이쌍 비공개와 부딪힘)
  - 안내 화면 + 화면 정리 (DECISIONS §57). 학습자 모드 첫 화면은 안내(`home`).
    학습자 화면에는 영어·코드·ms 가 없다(`tests/test_page.py`). 교사 검증 결과는
    한국어 문장 + 코드·원문 둘째 줄. 접는 것은 `estimated_seconds` 와 모델 사용량뿐.
    훈련 화면은 `data-phase`(손을 보세요 / 확인 중 / 답할 차례 / 결과 / 멈춤)로
    대비가 바뀐다 — 색·애니메이션 없음
  - 공부는 이름을 받지 않는다 (DECISIONS §63). 공부 행은 `sessions.learner_id` 가 NULL.
    예전 DB 는 `tools/migrate_db.py --apply` 전까지 공부만 `SCHEMA_OUTDATED` 로 막힌다.
    교사 모드 MCP 로그 패널에 접힌 설명 (§64)

- 진행 중: 없음 (CURI). 핏샘 v2 는 아래 "핏샘 v2 작업 › v2 현재 상태"

- 막힌 것: 없음

- 미해결:
  - **제3자 판별 파일럿 미실시.** 11자 세트가 지각적으로 검증되지 않았다 (3주차)
  - **①축이 ②·③축을 세션 안에서 밀어낸다** (DECISIONS §39 첫 항목). 감쇠
    계수·단 전환 조건 조정은 4주차 실측 오답률로 판단한다
  - **E 약지 — 경유(approach)로 임시 우회, 실기 확인 전** (DECISIONS §55).
    펴진 상태에서 오면 약지가 덜 접힌다(텐던 히스테리시스). E 는 S 를 거쳐
    간다. 경유 시간 260/200ms 는 **추정값이고 실기 확인 전까지 미확정**이다.
    전기팀 입회 실기 확인이 남았다. E 수치 자체는 바꾸지 않았다. 하드웨어가
    고쳐지면 `approach` 를 지운다. 경유 여부는 `items` 에 없고 `letters` + 당시
    `poses.json` 으로 복원한다
  - **mockhand 주먹 자세에서 손가락이 겹쳐 그려진다.** 미수정. 발표 폴백 화면이라
    고쳐야 한다. 시각화만의 문제이고 flex 값·실기 동작과는 무관하다
  - **승인과 참여 사이 60초 창 (DECISIONS §50.5) — 고치지 않기로 결정했다.**
    미수정이 아니다. 승인 뒤 60초 안에 참여하지 않으면 락이 만료되어 승인된
    세션이 사라지는데, 이것은 락 만료가 설계대로 동작한 것이다. "학습자가 화면
    앞에 있을 때 승인한다" 는 운영 절차로 처리한다. **락 만료·heartbeat 로 이 창을
    메우려 하지 않는다** (R4). 다시 볼 조건은 4주차 실측에서 이것으로 날아간
    세션이 나올 때다
  - **DB (§63).** 2026-09-29 `station.db` 를 새 스키마로 새로 만들었다(`--check` 통과).
    이전 파일은 `station_old_20260929.db` 로 남아 있다(개발 중 테스트 기록, `.gitignore`).
    옛 DB 를 다시 쓰려면 `tools/migrate_db.py --apply --db <파일>` — 승인 필요
  - 위 "알려진 불일치" 3건(PRD 보드 표기, heartbeat 주석, PRD 14장 화면 주소)
  - 내 진행 화면의 "판별 문항 N개" 는 재생을 두 번 센 **답한 횟수**다. 요약은
    "답한 횟수" 로 고쳤고 내 진행은 §52 문구라 두었다 (DECISIONS §57)

- 다음: 제3자 판별 파일럿(위 미해결 첫 항목) → 실데이터 수집(10명 × 2세션,
  최소 6명, **공부를 마친 뒤 승인, 승인 후 바로 참여** — DECISIONS §50.5 · §56) → 시연 리허설 6구간
  전체. **셋 다 사람을 모아야 하는 일이고, 코드에서 막혀 있는 것은 없다.**

## 핏샘 v2 작업 (2026-12 ~)

이 저장소는 CURI(746d432)에서 갈라진 **핏샘(FITSAM)** 이다.
부제: 교사는 설계하고, 학생은 보고 익히는 맞춤형 지문자 로봇손.
수업 방식: 교사 PC 1대 + 교탁 로봇손 1대 + 학생 각자 기기(1:N). 교사 PC가 서버다. 클라우드 없음.

### 기준 문서 (v2)

- `docs/핏샘_v2_명세서.md` — v2 구현 사양. **v2 작업은 이쪽이 기준이다**
- `docs/design/*.dc.html` — 화면 시안. 색·배치·문구의 기준. 시안 안의 숫자·이름은 예시다
- 시안과 기존 규칙(DECISIONS)이 부딪히면 **기존 규칙을 지키고** `docs/REVIEW_QUEUE.md`에 적는다

### 질문과 기록

사용자가 자리에 없을 수 있다. 판단이 필요한 일이 생기면:

1. `docs/REVIEW_QUEUE.md`에 기본값이 있으면 그대로 진행하고, 그렇게 했다고 기록한다
2. 기본값이 없고 되돌리기 쉬운 선택이면 진행하고 REVIEW_QUEUE에 한 줄 남긴다
   (무엇을 · 왜 · 다른 선택지 · 바꾸려면 어느 파일)
3. 되돌리기 어렵거나 위 "승인 필요" 목록에 걸리는 일은 하지 않는다. 멈추고 사용자에게 묻고,
   REVIEW_QUEUE에 "보류"로 남긴다
4. 권한 확인 창이나 안전 검사에 막히면 다른 방법으로 우회하지 않는다. 멈추고 무엇이 막혔는지 보고한다

### 단계와 커밋

- 단계: 0 이름 변경 → 1 디자인(화면만) → 2 1:N 서버 → 3 정리
- 단계마다 `scripts\verify.ps1` 통과 + **fitsam-reviewer 서브에이전트 검토**를 거친 뒤 커밋한다
- 리뷰어가 "막음"을 낸 항목은 고치고 다시 검토받는다. 같은 항목에서 2회 막히면 REVIEW_QUEUE에 적고 넘어간다
- 커밋 메시지는 `[v2-단계N] 무엇을` 형식. `git push`는 하지 않는다 (사용자가 마지막에 직접)

### 실기 테스트

사용자에게 지금 로봇손이 없다. 모든 확인은 `DEVICE_MODE=mock` + `mockhand.html`로 한다.
실기에서만 확인 가능한 것은 REVIEW_QUEUE의 "실기 확인 목록"에 쌓는다.

### v2에서 바꾸지 않는 것

펌웨어 전체, `config/poses.json`, `server/calibration.py`, `server/safety.py`, `server/judge.py`,
`server/device/`, `mcp_server/`. 안전 게이트·clamp·락·해시 테스트는 그대로 통과해야 한다.

### v2 불변 규칙 (R1~R5 에 더한다, DECISIONS §65~§68)

R6. `/api` 는 기본이 교사 전용이다. 학생이 부를 경로는 `server/auth.py` 의 `STUDENT_ROUTES` 에만 넣는다.
    교사 = 교사 PC(루프백)에서 온 요청만. 브라우저(`Origin`/`Sec-Fetch-Site` 있음)는 교사 쿠키까지, 비브라우저(MCP)만
    쿠키 없이. 다른 사이트 Origin · 낯선 Host 는 학생 경로 · WS 까지 거부 (§68). 교사 로그인은 루프백에서만 받는다.
    (비브라우저 루프백 신뢰는 임시다 — REVIEW_QUEUE ★2, 정식 인증 때 다시 본다.)
R7. 정답 · 짝 힌트는 공개 전에 학생 쪽(REST `/me`, WS 학생 채널)으로 나가지 않는다. 짝 힌트는 시범 ·
    정답 공개 · 내 기록에만 (§65). `tests/test_join_page.py` · `test_classroom.py` 가 고정한다.
R8. 수업의 글자 구동은 `session.drive_item()` · `drive_demo()` 로만, 기준 자세(중립 · 편 손)는
    `gate.authorize_reference()` 를 지난 뒤에만. 정지(`stop`)와 안전 자세(`safe`) 외에 게이트를 건너뛰는 장치 호출을 두지 않는다.
R9. 학생 기록은 기존 `items` · `confusions` 에 "학번 이름" 학습자의 기록 세션으로. 스키마를 바꾸지 않는다.
    무응답은 오답이 아니다(기록하지 않는다).
R10. 외부 라이브러리 · 글꼴을 내려받지 않는다. 교실은 오프라인일 수 있다 (QR 은 `web/vendor/qrcode.js` 자작).

### v2 현재 상태 (2026-12-10)

- **단계 0~3 과 후속(커밋 표기 A · B · C · E · F · G · I · J · Q · P1 · P2 · R1~R6)이 모두 끝났다.** D · H · K 는 확인 보고만이라 커밋이 없다. verify 통과 (843 + 1 건너뜀). 코드에서 막힌 것은 없다.
  **남은 것은 실기 확인과 자료(사람이 하는 일)다.**
- 1:N 수업: `server/classroom.py`, `server/auth.py`, `web/join.html`, `web/index.html`. 교사 화면은 숫자 탭 없이 수업 단계 한 흐름 + [메뉴 ▾] (§104 — 지난 기록 · 개별 처방 · 기술 정보 · 운영 안내). `/` 는 교사 PC 가 아니면 `/join`.
  수업용 실행은 `scripts/run_class.ps1` (`--host 0.0.0.0`, 저장소 루트로 옮겨 감). 방화벽은 사용자가 직접 허용.
- 후속에서 바뀐 규칙 (DECISIONS):
  §68 교사 판정 좁히기(브라우저는 쿠키 필수, Origin · Host 검사) · §69 접속 주소 고르기(`FITSAM_JOIN_HOST`, 기본 경로 우선) ·
  §70 응답 시간 = 손이 멈춘 때부터, 유지 시간 포함 · §71 DB 는 저장소 기준 절대 경로 + `FITSAM_DB_PATH`(리허설 · 부스 분리) ·
  §72 학생 시범 손가락 설명 표(`join.html`) · §73 교사 화면 시안 배치 + 수업 중 1:1 승인 서버 거부 ·
  §74 탭 아이콘(`<link rel="icon">` 한 줄만 허용) · §75 부스 체험 3문항(규칙 계획, `"planner": "rule"`, 승인 대기까지만).
- 검사: verify 에 **Node.js 필요** (`tests/test_page_js.py` 페이지 JS 구문, `tests/test_qrcode.py`). `/ws/class` 학생 이벤트
  허용 목록은 실제 소켓으로 검사(`tests/test_classroom.py`).
- 사람이 할 일: `docs/리허설_체크리스트.md`(휴대폰 2대 모의 손 리허설 → 실물 손 뒤 목록), `docs/REVIEW_QUEUE.md` 맨 위
  (결정 · 직접 확인할 것), 방화벽, `git push`.
- 남은 것(기능, 지시 대기): 반 전체 대상 계획(`agent.py`, 명세서 8장 2차), 다음 세트 요청 문장 자동 작성(⑤ 버튼 자리만),
  정식 인증(비브라우저 루프백 신뢰, REVIEW_QUEUE ★2), 다른 1:1 세션이 락을 쥔 상태의 승인 거부 때 남는 학습자 행(§73.4).

