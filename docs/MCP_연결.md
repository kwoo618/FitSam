# Claude Desktop 연결 (MCP) — 핏샘의 XAI 부분

> README 에서 옮겨 온 문서입니다. 수업만 할 때는 필요 없습니다.

## (가) 왜 있는가

- **LLM 은 글자 이름까지만 다룬다.** 각도·flex·전이 시간은 MCP 도구 스키마에도, 계획 출력
  스키마에도 **파라미터 자체가 없다.** 프롬프트로 금지한 것이 아니라 보낼 자리가 없다.
  회귀 테스트로 고정했다 (`tests/test_mcp.py::test_no_tool_takes_a_flex_or_angle_or_transition_parameter`,
  `tests/test_agent.py::test_the_output_schema_has_no_flex_or_angle_or_transition_field`).
- **도구는 3계층이다:** 조회(부작용 없음) / 세션(되돌릴 수 있음) / 구동(손이 움직임).
- **HITL:** 교사 모드에서 LLM 이 계획을 내도 **사람이 [승인] 하기 전에는 세션도 락도 없고
  손은 움직이지 않는다.** 승인된 계획의 글자열만 그대로 나간다.

**왜 이렇게 했는가.** 로봇손은 물리 장치다. 모델이 서보 각도를 직접 만들 수 있으면 잘못된
값 하나가 손가락을 허용 범위 밖으로 끌어 텐던과 서보를 망가뜨리고, 무엇이 왜 그렇게
움직였는지 나중에 설명할 수 없다. 그래서 모델에게는 "어떤 글자를, 어떤 순서로, 얼마나
오래" 까지만 주고, 글자 → flex → 각도 변환은 `config/poses.json` 과 서버가 한다. 모든 구동은
같은 안전 게이트(세션 락 → 글자 존재 → 커리큘럼 → flex clamp → 각도 clamp → rate limit →
장치 idle)를 지나고, 각도는 **서버와 펌웨어에서 이중으로** 잘린다. 무엇이 요청되고 무엇이
막혔는지는 교사 모드 로그에 그대로 남는다.

> ⚠️ **HITL 이 걸리는 경로를 정확히 적는다.** 승인 단계는 **교사 모드의 계획 경로**
> (`POST /api/agent/plan` → [승인])에 있다. **MCP 도구 9개에는 스테이션 쪽 승인 단계가 없다.**
> `start_session` 은 부르는 즉시 세션을 열고 락을 잡으며, `present_sequence` 는 LLM 이 준
> 글자열을 바로 구동한다(`/sequence` = "MCP·에이전트의 자유 구동", `server/routes/api.py`).
> MCP 경로를 막는 것은 승인이 아니라 **스키마(각도·flex 파라미터 없음)와 요청마다 도는 검사**다
> — 순서대로 `LOCK_NOT_HELD` → `PLAN_SESSION_RESTRICTED` → 세션 상태(`SESSION_STATE`·`DEVICE_BUSY`)
> → 안전 게이트 ①~⑦(`LOCK_NOT_HELD` · `UNSUPPORTED_LETTERS` · `CURRICULUM_VIOLATION` · flex·각도
> 이중 clamp · `RATE_LIMIT` · `SESSION_QUOTA` · `DEVICE_BUSY`). 조건은
> [기획서 6.5 의 "구현 시 달라진 점"](지문자_학습_로봇손_기획서_v3.md) 표에 있다.
> MCP 로 계획을 만들거나 승인을 요청하는 도구는 없다.
>
> **승인된 계획의 세션은 계획대로만 움직인다.** 그 세션 id 로 `present_sequence` · `demo_letter`
> 를 부르면 `PLAN_SESSION_RESTRICTED`(409, JSON)로 거부된다. 계획 세션은 학습자 화면의 [시작]
> (`/planned`)으로만 나간다. 계획 세션이 아닌 세션(MCP `start_session`, 학습자 화면 직접 시작)은
> 지금처럼 자유 구동된다 ([DECISIONS §62](../DECISIONS.md)).
>
> **로컬 전용 · 단일 사용자 전제.** 스테이션 REST 에는 인증이 없다. 그래서 MCP 가 아니어도
> **같은 기계에서 도는 무엇이든 요청 두 번**(`POST /api/sessions` → `POST /api/sessions/{id}/sequence`)
> 으로 손을 움직일 수 있다. 실습실 PC 한 대에서 한 사람이 쓰는 졸업작품 범위의 의도된 전제이고,
> 네트워크에 열어 두는 용도가 아니다. 서버는 `127.0.0.1` 에만 띄운다.
>
> **핏샘 v2 에서 달라진 점.** 수업용 실행(`scripts\run_class.ps1`, `--host 0.0.0.0`)은 학생 기기에 열린다. 그래서 `/api` 는 기본이
> 교사 전용이고 교사는 교사 PC(127.0.0.1)에서 온 요청뿐이다 — [개발 안내](개발_안내.md) "누가 무엇을 할 수 있나" (DECISIONS §67 · §68). 같은 기계의
> 비브라우저 프로그램이 쿠키 없이 요청 두 번으로 손을 움직일 수 있다는 점은 그대로다.

## (나) 도구 전체 목록

`mcp_server/server.py` 에 등록된 도구는 **9개**다 (`--list-tools` 와 MCP 클라이언트
`list_tools` 로 확인). 모든 도구는 실패를 예외가 아니라 `{"ok": false, "reason", "detail", "next_step"}`
로 돌려준다.

| 도구 | 계층 | 하는 일 | 받는 것 | 돌려주는 것 | 사람 승인 |
|---|---|---|---|---|---|
| `get_capabilities` | 조회 | 이 손의 능력 선언. **가장 먼저 부른다** | `learner_name?` | 글자 11자, 트랙, 혼동쌍(힌트 포함), 깊이쌍 해금 여부, 난이도 축, 전이 시간, 단어 수 | 없음 |
| `get_station_status` | 조회 | 스테이션 상태 | — | `state`(idle/busy), `locked_by`(세션 id 또는 null), `device_mode` | 없음 |
| `get_learner_stats` | 조회 | 학습자 성적, **트랙별로만** | `learner_name` | 트랙별 정확도·혼동·순서 오류율·유지 시간별 정확도·최근 문항. 없는 이름은 0 으로 | 없음 |
| `get_item_bank` | 조회 | 제약을 만족하는 문항 후보. 최근 출제·잠긴 깊이쌍 제외 | `track`, `length`, `count`, `letters?`, `exclude_recent?`, `learner_name?` | `candidates`, `excluded_recent`, `depth_pairs_unlocked`. 0개도 정상 | 없음 |
| `start_session` | 세션 | 세션을 열고 **로봇손 락을 잡는다** | `learner_name`, `plan?`(`discrimination_items`, `word_items`) | `session_id`, `total_items`, `state` | 없음 (즉시 락) |
| `submit_answer` | 세션 | 직전 구동 문항을 채점. 오답 1회째엔 정답을 주지 않는다 | `session_id`, `answer` | `result`(correct/wrong/order/…), `retry`, `finished`, `expected` | 없음 |
| `end_session` | 세션 | 세션 종료, 락 해제, 안전 자세 | `session_id` | 트랙별 요약, 트랙별 혼동 | 없음 |
| `present_sequence` | 구동 | 글자열을 손으로 표현 (채점 대상). 손이 끝날 때까지 기다린다 | `session_id`, `letters`, `track`, `boundary`(explicit/direct), `hold_ms?` | `index/total`, 실제로 쓰인 `hold_ms`(범위 밖이면 잘린 값), `transition_ms` | 없음 — 안전 게이트. 승인된 계획 세션에서는 거부 (`PLAN_SESSION_RESTRICTED`) |
| `demo_letter` | 구동 | 글자 **하나** 시범. 채점·기록 없음 | `session_id`, `letter`, `hold_ms?` | `letter`, `hold_ms`, `transition_ms` | 없음 — 안전 게이트. 승인된 계획 세션에서는 거부 (`PLAN_SESSION_RESTRICTED`) |

**어느 도구에도 각도·flex·전이 시간 파라미터가 없다.** `hold_ms`(글자당 유지 시간)가 LLM 이
줄 수 있는 유일한 시간 값이고, 설정 범위(800~3000ms)로 잘린다.

## (다) Claude Desktop 에 붙이는 법

**0. 스테이션 서버를 먼저 띄운다** ([README 2장](../README.md#2-수업하기)). MCP 서버는 스테이션 REST 의 클라이언트일 뿐이라,
서버가 없으면 모든 도구가 `station_unreachable` 을 돌려준다. MCP 서버는 Claude Desktop 이
직접 띄우므로 따로 터미널을 열 필요가 없다.

**1. 도구 목록이 나오는지 먼저 본다** (저장소 루트에서):

```powershell
.\.venv\Scripts\python.exe -m mcp_server.server --list-tools
```

9줄(`get_capabilities(learner_name)` … `demo_letter(session_id, letter, hold_ms)`)이 나와야 한다.

**2. 설정 파일을 연다.** 위치는 `%APPDATA%\Claude\claude_desktop_config.json` 이다.
Claude Desktop 의 설정 → 개발자 → 구성 편집으로 열거나, **PowerShell 에서** 이렇게 연다:

```powershell
notepad "$env:APPDATA\Claude\claude_desktop_config.json"
```

> ⚠️ 위 `notepad ...` 줄은 **PowerShell 에 치는 명령이다. 설정 파일 안에 붙여 넣지 않는다.**
> 파일 안에 이런 줄이 섞이면 JSON 이 깨져 Claude Desktop 이 서버를 하나도 읽지 못한다.
> 실제로 이렇게 깨진 적이 있다. 파일에는 아래 JSON 만 들어간다.

**3. `mcpServers` 에 `spellhand` 를 넣는다.** `<프로젝트 경로>` 두 곳을 저장소의
**절대 경로**로 바꾼다. JSON 안에서는 `\` 를 `\\` 로 두 번 쓴다 (예: `D:\\projects\\FitSam`).

```json
{
  "mcpServers": {
    "spellhand": {
      "command": "<프로젝트 경로>\\.venv\\Scripts\\python.exe",
      "args": ["-m", "mcp_server.server"],
      "env": {
        "PYTHONPATH": "<프로젝트 경로>",
        "STATION_URL": "http://127.0.0.1:8000"
      }
    }
  }
}
```

파일에 이미 다른 키(`preferences` 등)나 다른 서버가 있으면 **파일 전체를 덮어쓰지 말고**
`mcpServers` 안에 `"spellhand": {...}` 한 덩어리만 더한다. 쉼표를 빠뜨리지 않는다.

- **`PYTHONPATH` 가 필요한 이유.** Claude Desktop 은 이 프로세스를 저장소가 아니라 자기 작업
  폴더에서 띄운다. `-m mcp_server.server` 는 현재 폴더 기준으로 패키지를 찾으므로 저장소 루트를
  알려 주지 않으면 `ModuleNotFoundError: No module named 'mcp_server'` 로 바로 죽는다
  (저장소 밖에서 실행해 확인했다).
- **경로는 절대 경로로.** `.venv\...` 같은 상대 경로는 Claude Desktop 의 작업 폴더 기준으로
  풀려서 찾지 못한다. `command` 는 전역 `python` 이 아니라 `.venv` 의 것이어야 한다.

**4. Claude Desktop 을 완전히 종료하고 다시 연다.** 창만 닫으면 트레이에 남아 설정을 다시 읽지
않는다 — 트레이 아이콘에서 종료한다.

**5. 확인.** 설정 → 개발자에서 `spellhand` 가 실행 중인지, 대화 입력창의 도구(커넥터) 메뉴에
`spellhand` 가 켜져 있고 도구 9개가 보이는지 본다. 교사 모드를 열어 두고 Claude 에게
"spellhand 의 get_capabilities 를 불러 줘" 라고 하면 로그 패널에 `get_capabilities` 줄이 생긴다.

**연결이 안 될 때 볼 곳**
- `%APPDATA%\Claude\logs\mcp.log` 와 `mcp-server-spellhand.log` (있으면) — 서버가 죽은 이유가 여기 있다
- `ModuleNotFoundError` → `PYTHONPATH` 누락. `No such file` → `command` 경로 오타
- 도구가 하나도 안 보이는데 로그에 에러가 없다 → 설정 JSON 이 깨졌다 (2단계 경고)
- 도구는 보이는데 전부 `station_unreachable` → 스테이션 서버(uvicorn)가 안 떠 있거나 포트가 다르다

## (라) 실제 사용 예시

**무엇을 실제로 돌렸고 무엇이 TBD 인가** (2026-09-29, Mock)

| 부분 | 상태 |
|---|---|
| 교사 모드 계획 → 승인/거부 → 구동, 로그 | **실제 실행.** 새로 복제한 저장소(`.env` 없음)에서 REST 로 화면과 같은 호출을 보냈다. 키가 없어 계획은 **규칙 폴백**이다 |
| MCP 도구 9개의 호출·응답·로그 | **실제 실행.** Claude Desktop 과 같은 방식(stdio, 저장소 밖 작업 폴더 + `PYTHONPATH`)으로 MCP 서버를 띄우고 MCP 클라이언트로 불렀다 |
| Claude Desktop 에 친 문장과, 모델이 고른 호출 순서 | **TBD.** Claude Desktop 대화를 이 작업에서 돌리지 못했다. 필요한 것: 스테이션을 띄운 상태에서 Claude Desktop 으로 한 번 대화하고, 대화 화면과 교사 모드 로그를 캡처해 이 자리를 채운다 |
| LLM 이 만든 계획의 모습 (`source: llm`) | **실제 실행.** API 키가 있는 프로젝트 폴더의 서버(Mock, 스크래치 DB)에서 브라우저 교사 모드로 계획 1회 생성. 승인하지 않았다 |

### ① 교사 모드 — 계획은 승인 전에 멈춘다 (HITL)

교사가 요청란에 이렇게 적고 [계획 생성] (학습자 "민지", 판별 3 · 단어 1):

> V와 W가 계속 헷갈린다고 한다. 그 둘을 집중적으로 보고 단어로 마무리해 줘.

돌아온 계획 (응답에서 발췌). **글자 이름·트랙·유지 시간·경계뿐이다.**

```json
{ "plan_id": 2, "status": "pending", "source": "rule", "session_id": null,
  "target_pairs": [["V","W"], ["W","B"]],
  "items": [
    { "track": "discrimination", "letters": "WVF", "hold_ms": 3000, "boundary": "explicit" },
    { "track": "discrimination", "letters": "WBW", "hold_ms": 3000, "boundary": "explicit" },
    { "track": "discrimination", "letters": "SVW", "hold_ms": 3000, "boundary": "explicit" },
    { "track": "word",           "letters": "WEB", "hold_ms": 3000, "boundary": "explicit" } ],
  "estimated_seconds": 78, "findings": [] }
```

**여기서 멈춘다.** `session_id` 가 `null` 이고, 이때 장치 상태는 `"lock_holder": null` —
아무도 손을 잡지 않았다. 교사 모드 로그:

```
계획 2 준비됨 — 승인 대기 (실행 안 됨)
규칙 폴백 · 문항 4개 · 예상 78초
```

**LLM 으로 만들었을 때** (기록 없는 새 학습자 "지유", 판별 3 · 단어 1, 모델 호출 1회, 2026-09-29).
교사 모드 화면에 나온 그대로다:

```
계획 1 · LLM · 시도 1회 · 예상 95초
```

| # | 트랙 | 글자 | 유지 | 경계 |
|---|---|---|---|---|
| 1 | 판별 | VWB | 글자당 3.0초 | 또박또박 |
| 2 | 판별 | BWV | 글자당 3.0초 | 또박또박 |
| 3 | 판별 | LDS | 글자당 3.0초 | 또박또박 |
| 4 | 단어 | OWL | 글자당 3.0초 | 또박또박 |

근거(모델이 쓴 `rationale`, 발췌): "지유는 아직 답한 문항이 없어 측정된 약점 데이터가 없다.
따라서 이번 세션은 기준선(baseline) 측정용으로 짠다. … 대상 쌍은 측정된 약점이 아니라 설정
파일의 기본 순서에 있는 V/W, W/B를 우선 사용하고, 판별 축을 넓히기 위해 엄지축(D/L)과
검지축(D/S)도 한 문항에 넣는다." 기록이 없는 학습자는 설정 순서의 기본 쌍으로 계획하도록 되어
있어서([DECISIONS §54](../DECISIONS.md)), 요청에 글자를 적지 않아도 V·W 가 들어간다. 모델도
**글자 이름·트랙·유지 시간·경계만** 냈다. 검증 결과는 "확인할 것 없음"이고, 접힌 내부 정보에
경고 1건(예상 시간 95초 vs 스테이션 계산 78초)이 있었다. 로그:

```
계획 1 준비됨 — 승인 대기 (실행 안 됨)
LLM · 문항 4개 · 예상 95초
```

*뽑은 요청:* 요청 칸에 **"이번 세션 계획을 짜 줘."** (글자를 지정하지 않은 중립 문구. 요청 칸은
비워 둘 수 없다 — 화면과 서버가 둘 다 거부한다.)

교사가 **[승인 — 세션 시작]** 을 누르면 그제야 세션 2 가 생기고 `"lock_holder": 2`,
`"state": "awaiting_item"` 이 된다. 로그:

```
계획 2 승인됨 — 세션 2 시작
사람이 승인했다. 이제부터 손이 움직인다.
```

학습자 화면의 훈련 탭에 [시작] 이 나타나고, 누르면 **승인된 글자열 `WVF` 그대로** 손이
표현한다(`/api/sessions/2/planned` → `"index": 1, "total": 4, "remaining_items": 3`). 학습자가
틀리게 답하면 `"result": "wrong", "retry": true, "expected": null` — 정답은 알려 주지 않고
같은 문항을 다시 보여 준다.

**거부했을 때.** 계획 1 을 [거부] 하면 로그에 이것만 남고 세션은 생기지 않는다:

```
계획 1 거부됨
세션은 만들어지지 않았다.
```

거부한 계획을 다시 승인하려 해도 막힌다 — `409 {"code": "PLAN_STATE", "detail": "plan 1 is
already rejected; a decided plan cannot be decided again"}`.

### ② MCP 도구로 직접 구동 — 막히는 것과 통과하는 것

아래는 MCP 클라이언트로 실제로 부른 순서와 응답이다 (발췌). Claude Desktop 에서 모델이 이
순서를 그대로 고른다는 뜻은 아니다 — 그 부분은 위 표의 TBD 다.

```
get_capabilities(learner_name="민지")
  → ok, letters [B D E F I L O S V W Y], confusion_pairs[{pair:[V,W], hint:"약지를 확인하세요. V는 굽힘, W는 폄"}, …]

present_sequence(session_id=1, letters="VWB", …)        ← 세션 없이 구동 시도
  → {"ok": false, "reason": "lock_not_held",
     "detail": "session 1 does not hold the device lock (holder=None); no motion is allowed without it",
     "next_step": "call start_session() first"}

start_session(learner_name="민지", plan={discrimination_items: 2, word_items: 0})
  → {"ok": true, "session_id": 1, "total_items": 2, "state": "awaiting_item"}

present_sequence(session_id=1, letters="CAT", …)        ← 이 손이 못 만드는 글자
  → {"ok": false, "reason": "unsupported_letters", "unsupported": ["A","C","T"],
     "supported": ["B","D","E","F","I","L","O","S","V","W","Y"],
     "next_step": "call get_item_bank() with supported letters only"}

present_sequence(session_id=1, letters="VWB", track="discrimination", boundary="explicit", hold_ms=5000)
  → {"ok": true, "index": 1, "total": 2, "hold_ms": 3000, "transition_ms": 900, "status": "presented"}
     ← 5000ms 를 요청했지만 상한 3000ms 로 잘린 값이 돌아온다

submit_answer(session_id=1, answer="VWB")  → {"result": "correct", "expected": "VWB"}
present_sequence(… letters="WVB" …)        → {"index": 2, "total": 2}
submit_answer(session_id=1, answer="VWB")  → {"result": "order", "retry": true, "expected": null}
demo_letter(session_id=1, letter="W")      → {"status": "demonstrated", "letter": "W", "hold_ms": 3000}
get_station_status()                       → {"state": "idle", "locked_by": 1, "device_mode": "mock"}
end_session(session_id=1)
  → by_track.discrimination: answered 2, correct 1, order_errors 1, accuracy 0.5 / word: answered 0
```

같은 호출이 교사 모드 로그에는 이렇게 남는다 (최신이 위지만 여기서는 시간순):

```
get_capabilities            능력 선언 조회
get_capabilities →          글자 11자, 단어 31개
present_sequence            세션 1 에 3글자 표현
차단: lock_not_held          present_sequence
                            session 1 does not hold the device lock (holder=None); …
start_session →             세션 1, 2문항
차단: unsupported_letters    present_sequence
                            letters ['A', 'C', 'T'] are not in poses; this hand can express [...]
present_sequence →          문항 1/2 표현 완료
submit_answer →             correct
submit_answer →             order
demo_letter →               W 시범 완료
end_session →               세션 1 요약
```

## (마) 웹만 쓸 때 vs MCP 까지 쓸 때

| | 웹만 | 웹 + MCP (Claude Desktop) |
|---|---|---|
| PowerShell | 1개 — `uvicorn` | 1개 — `uvicorn` (MCP 서버는 Claude Desktop 이 띄운다) |
| 브라우저 | `station.html` 1개. 교사·학습자를 동시에 보려면 탭 2개(`?mode=teacher`) | 교사 모드 1개 — 로그 패널을 보려고 |
| 모의 손 창 | Mock 이면 1개 (실물 손이 있으면 0) | Mock 이면 1개 |
| Claude Desktop | 없음 | 1개 |
| API 키 | 없어도 됨 (규칙 폴백) | 교사 모드 계획에만 쓰인다. MCP 도구는 키를 쓰지 않는다 |
