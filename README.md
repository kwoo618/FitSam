# 핏샘 (FITSAM)

> **교사는 설계하고, 학생은 보고 익히는 맞춤형 지문자 로봇손**
> **Fi**ngerspelling **T**ailored, **S**een **A**nd **M**astered — 핏(맞춤) + 샘(선생님)

<p align="center">
  <img src="web/img/fitsam_icon.png" alt="핏샘 아이콘" width="150">
  &nbsp;&nbsp;
  <img src="docs/images/hand.jpg" alt="핏샘 로봇손 실물" height="190">
</p>

교사 한 명이 교탁 위 로봇손 한 대로 반 전체에게 영어 지문자(ASL 알파벳)를 보여 주고, 학생은 각자
휴대폰·태블릿으로 손을 **읽어** 답한다. 문제는 반 전체가 같고, 정답률과 헷갈린 글자는 학생마다 따로
쌓인다. 교사 PC 한 대가 서버이고 클라우드는 없다.

2026 DU-SEMI STAR 아이디어 부문 최우수상을 받은 CURI(`kwoo618/curi`, 커밋 `746d432`)에서 갈라진
v2이고, POLARIS SIF 2027 출품작이다. 사양은 [`docs/핏샘_v2_명세서.md`](docs/핏샘_v2_명세서.md)에 있다.

**처음이면 1장 → 2장 순서대로 따라 한다.** 프로젝트 소개는 [6장](#6-프로젝트-소개)에 있다.

## 목차

1. [실행 준비 — VS Code, 처음 한 번](#1-실행-준비--vs-code-처음-한-번)
2. [실행하기 — 상황별 명령](#2-실행하기--상황별-명령)
3. [오류가 날 때](#3-오류가-날-때)
4. [MCP — 이 프로젝트의 XAI 부분](#4-mcp--이-프로젝트의-xai-부분)
5. [실물 로봇손 연결](#5-실물-로봇손-연결)
6. [프로젝트 소개](#6-프로젝트-소개)
7. [하면 안 되는 것](#7-하면-안-되는-것)
8. [프로젝트 구조와 문서](#8-프로젝트-구조와-문서)

---

## 1. 실행 준비 — VS Code, 처음 한 번

### 1-1. 준비물

| 무엇 | 확인 방법 | 비고 |
|---|---|---|
| Windows 10/11 | — | 명령은 전부 **PowerShell** 기준 |
| Python **3.12** | `py -0p` 목록에 `3.12` 가 보인다 | 3.11 이상이면 돌지만 개발·검증은 3.12.10 으로 했다 |
| Node.js | `node --version` | `verify.ps1`(완료 검사)에만 필요. 서버 실행에는 필요 없다 |
| Git, VS Code | — | VS Code 에 Python 확장 |

### 1-2. VS Code 터미널 맞추기 — 가장 많이 틀리는 곳

README 명령이 "안 된다"·"다르다"고 나오는 원인은 대부분 **터미널 종류, 폴더, 파이썬**이 다른 것이다.
명령을 치기 전에 세 가지를 맞춘다.

1. **폴더:** VS Code 에서 [파일] → [폴더 열기] → 저장소 폴더(`D:\projects\fitsam`)를 연다.
   하위 폴더(`server`, `scripts` 등)를 열지 않는다.
2. **터미널 종류:** `` Ctrl + ` `` 로 터미널을 연다. 오른쪽 위 `+` 옆 ▾ 에서 **PowerShell** 을 고른다
   (Command Prompt · Git Bash 가 아니다). 프롬프트가 이렇게 시작해야 한다.
   ```
   PS D:\projects\fitsam>
   ```
3. **파이썬:** 프롬프트 앞에 `(base)` 가 붙어 있으면 Anaconda 가 켜진 것이다. 이 상태에서
   `python`, `pip` 을 치면 Anaconda 쪽으로 가서 "모듈이 없다"는 오류가 난다.
   ```powershell
   conda deactivate                                  # 이번 창에서만 끈다
   conda config --set auto_activate_base false       # 앞으로 자동으로 켜지지 않게 (한 번만)
   ```
   `(.venv)` 가 붙어 있는 것은 괜찮다.

**이 README 는 `python` 대신 항상 `.\.venv\Scripts\python.exe` 를 쓴다.** 어느 파이썬이 켜져 있든
저장소 가상환경의 파이썬이 불린다. 줄여 쓰고 싶으면 VS Code 에서 `Ctrl + Shift + P` →
**Python: Select Interpreter** → `.\.venv\Scripts\python.exe` 를 고른 뒤 새 터미널을 연다.

### 1-3. 설치 — 처음 한 번

**이미 `.venv` 폴더가 있으면** 확인만 한다.

```powershell
.\.venv\Scripts\python.exe --version       # Python 3.12.x 가 나오면 된다
.\.venv\Scripts\python.exe -c "import fastapi, sqlalchemy, serial; print('ok')"
```

`ok` 가 나오면 1-4 로 간다. 오류가 나면 아래 설치를 한다.

**`.venv` 가 없거나 새 PC 일 때:**

```powershell
git clone https://github.com/kwoo618/FitSam.git      # 새 PC 일 때만
cd FitSam                                            # 새 PC 일 때만
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

- `requirements.txt` 는 UTF-16 으로 저장돼 있다. pip 은 그대로 읽으니 **다른 인코딩으로 다시 저장하지 않는다.**
- `py` 가 없다고 나오면 Python 3.12 를 python.org 설치 파일로 다시 설치하면서 "py launcher" 를 켠다.

### 1-4. `.env` — 대부분은 만들지 않아도 된다

파일이 없으면 모의 손(`DEVICE_MODE=mock`), API 키 없음(규칙으로 문제 세트 생성)으로 뜬다.
실물 로봇손을 쓰거나 AI 로 문제 세트를 만들 때만 저장소 루트에 `.env` 를 만든다.

```powershell
notepad .env
```

```
DEVICE_MODE=mock
# 실물 로봇손일 때 (5장)
# DEVICE_MODE=serial
# SERIAL_PORT=COM3
# AI 로 문제 세트를 만들 때. 없으면 규칙으로 만든다
# ANTHROPIC_API_KEY=여기에-본인-키
```

**`.env` 는 커밋하지 않는다** (`.gitignore` 에 있다). 실제 키를 README · 채팅에 적지 않는다.

| 변수 | 뜻 | 기본 |
|---|---|---|
| `DEVICE_MODE` | `mock`(모의 손) / `serial`(실물) | `mock` |
| `SERIAL_PORT` | 실물 로봇손 포트(`COM3` 등). `serial` 이면 필수 | 없음 |
| `SERIAL_BAUD` | 통신 속도 | `115200` |
| `ANTHROPIC_API_KEY` | AI 문제 세트 생성 | 없음 → 규칙으로 생성 |
| `AGENT_MODEL` | AI 모델 | `claude-opus-5` |
| `STATION_URL` | MCP 서버가 부를 서버 주소 | `http://127.0.0.1:8000` |
| `FITSAM_TEACHER_PASSWORD` | 교사 로그인 비밀번호 | 기본 `0000`, 바꾸려면 이 값을 정한다 |
| `FITSAM_JOIN_HOST` | QR 에 넣을 이 PC 의 IP | 없음 → 자동 |
| `FITSAM_DB_PATH` | 기록 파일 (리허설 기록 분리용) | 저장소 루트 `station.db` |

PowerShell 에서 `$env:이름 = "값"` 으로 준 값이 `.env` 보다 우선한다. **`$env:` 값은 그 터미널 창을
닫을 때까지 남는다** — 리허설용으로 바꾼 값이 실제 수업까지 따라가지 않게 2-5 를 본다.

---

## 2. 실행하기 — 상황별 명령

모든 명령은 **저장소 루트**(`PS D:\projects\fitsam>`)에서 친다. 서버는 켜 두는 동안 그 터미널을
차지하므로, 다른 명령은 터미널을 하나 더 열어서(`+`) 친다. 서버는 `Ctrl + C` 로 끈다.

> **가장 짧은 길 — 수업 한 번 돌려 보기**
> 1. `powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1`
> 2. 교사 PC 브라우저 <http://127.0.0.1:8000/> → 비밀번호 `0000` → [교사로 들어가기]
> 3. 반 이름 → [수업 열기] → 학생은 화면의 QR 로 참여 → [문제 세트 만들기 →] → [랜덤 3문항] → 아래 바 [승인 · 이 세트로 수업하기]
> 4. 끝나면 [결과 보기] → [수업 끝내기]. 서버는 터미널에서 `Ctrl + C`
>
> 연습이면 1번 앞에 `$env:FITSAM_DB_PATH = "rehearsal.db"` 를 쳐서 실제 기록과 나눈다(2-3).

### 한눈에 보기

| 하려는 것 | 실행하는 파일 | 명령 |
|---|---|---|
| 혼자 화면 확인 (이 PC 에서만) | `server/routes` (uvicorn) | `.\.venv\Scripts\python.exe -m uvicorn server.routes:app --port 8000` |
| **수업** (학생 휴대폰 접속) | `scripts/run_class.ps1` | `powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1` |
| 리허설 · 연습 (기록 분리) | 위와 같음 + DB 지정 | `$env:FITSAM_DB_PATH = "rehearsal.db"` 다음 줄에 수업 명령 |
| 완료 검사 (테스트 전체) | `scripts/verify.ps1` | `powershell -ExecutionPolicy Bypass -File scripts\verify.ps1` |
| 테스트만 | `tests/` (pytest) | `.\.venv\Scripts\python.exe -m pytest -q` |
| MCP 도구 목록 확인 | `mcp_server/server.py` | `.\.venv\Scripts\python.exe -m mcp_server.server --list-tools` |
| 펌웨어 헤더 생성·확인 (실물) | `tools/gen_calibration.py` | 5장 |
| 제3자 판별 파일럿 (실물) | `tools/pilot.py` | `.\.venv\Scripts\python.exe tools\pilot.py` |

- `.ps1` 파일은 **`powershell -ExecutionPolicy Bypass -File ...` 형태로** 부른다. `scripts\run_class.ps1` 만
  치면 "이 시스템에서 스크립트를 실행할 수 없으므로" 오류가 날 수 있다.
- `verify.ps1` 은 **저장소 루트에서만** 돈다(안에서 폴더를 옮기지 않는다). `run_class.ps1` 은 어디서
  불러도 저장소 루트로 옮겨 간다.
- 서버 명령에 `--reload` 를 붙이지 않는다 (실물 모드에서 포트를 두 번 잡다가 죽는다).

### 2-1. 혼자 화면 확인

```powershell
.\.venv\Scripts\python.exe -m uvicorn server.routes:app --port 8000
```

브라우저에서 <http://127.0.0.1:8000/> 을 연다. **주소는 `localhost` 가 아니라 `127.0.0.1`** 로 쓴다.
이 실행은 이 PC 에서만 받으므로 휴대폰은 붙지 않는다. 그래서 교사 화면 "수업 열기" 카드에
"지금은 학생 기기가 접속할 수 없는 실행입니다" 경고가 뜬다 — 수업은 2-2 의 `run_class.ps1` 로 띄운다.

### 2-2. 수업 — 학생 휴대폰이 붙을 때

```powershell
$env:FITSAM_TEACHER_PASSWORD = "정한-비밀번호"     # 없으면 기본 0000. 시연에서는 바꾼다
powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1
```

1. 스크립트가 두 가지를 정해서 서버에 넘긴다. 손으로 정할 것은 없다.
   - `FITSAM_CLASS_RUN=1` — "수업용 실행" 표시. 이게 있으면 교사 화면 "수업 열기" 카드의 "학생 기기가 접속할 수 없는 실행" 경고가 꺼진다.
   - `FITSAM_JOIN_HOST` — QR 에 넣을 주소. **기본 게이트웨이가 있는(인터넷 · 공유기에 연결된) 어댑터의 IPv4** 를 고른다.
     그래서 보통 VirtualBox · Hyper-V 같은 가상 어댑터 대신 와이파이 · 유선 주소가 QR 에 들어간다(게이트웨이를 못 찾으면 서버가 고른다).
     미리 `$env:FITSAM_JOIN_HOST` 를 정해 두었으면 그 값을 쓴다. 다른 주소는 "학생 받기" 카드의 "다른 주소" 에 남는다.
   스크립트는 그 주소와 학생 접속 주소 목록(`http://192.168.x.x:8000/join`)을 찍어 준다.
2. 교사 PC 브라우저에서 **<http://127.0.0.1:8000/>** → [교사로 들어가기]. 교사 화면은 같은 PC 라도
   LAN 주소(192.168…)로 열면 학생으로 취급된다.
   교사 화면에는 숫자 탭이 없다. **본문이 수업 단계를 따라 바뀐다** — 수업 열기 → 학생 받기 → 세트 진행 → 세트 끝 → 수업 끝.
   머리 줄은 로고 · 반 상태(반 이름 · 학생 n명 · 지금 단계) · **[TV 화면]** · **[메뉴 ▾]** · **[비상 정지]**, 그 아래
   "수업 준비 · 수업 진행 · 결과" 는 지금 어디인지 보여 주기만 한다(눌러서 옮기지 않는다). 새로 고침하면 지금 단계로 돌아온다.
3. **수업 열기** — 반 이름 → [수업 열기]. **학생 받기** 단계로 바뀌고 QR 과 주소 하나가 나온다. 다른 주소는 "다른 주소" 를 펼쳐 고른다.
4. **TV 화면:** 머리 줄 **[TV 화면]** 을 누르면 새 창(`/tv`)이 열린다. 디스플레이는 확장(`Win + P`)으로 두고 그 창을 TV(두 번째
   모니터)로 끌어 옮긴 뒤 TV 창의 [전체 화면]. 대기 중에는 큰 QR · 주소 · 들어온 인원, 수업 중에는 "3 / 12 · 손을 보세요 /
   답하는 중 n/N 제출 / 정답 공개" 진행이 나온다. TV 는 수업 이벤트를 바로 받는다(교사 화면과 같은 때 바뀐다).
   정답 글자는 **정답 공개 단계에만** 크게 나온다(학생 휴대폰에 이미 공개된 뒤). 실물 손이 없으면(모의)
   수업 중 TV 에 모의 손 그림이 같이 나온다. 교사 화면에는 정답이 보이므로 TV 에 띄우지 않는다(띄워야 하면 [정답 가리기]).
5. 학생은 QR 을 찍고 학번·이름을 넣는다. 학생 휴대폰이 첫 주소(`/`)를 열어도 참여 화면(`/join`)으로 간다.
6. 학생 받기 카드의 **[글자 시범]**(패널 — [← 수업으로 돌아가기] 로 닫는다) · **[문제 세트 만들기 →]**.
   문제 세트 화면에서 **"빠르게 시작" [랜덤 3문항]**(AI 를 부르지 않는 판별 2 · 단어 1, 누를 때마다 다른 조합) 또는
   **"직접 정해서 만들기"** 에 연습할 것 · 판별 · 단어 수 · 손 속도를 정하고 [계획 생성] → 만든 계획 · 검증 →
   아래 고정 바 [승인 · 이 세트로 수업하기] → **세트 진행**(자동). 승인하기 전에는 로봇손이 움직이지 않는다.
   - 수업 진행 화면 오른쪽 **"진행" 카드**에 **[자동 진행] 스위치(ON/OFF)** 가 있다. ON 이면 모두 내거나 15초 → 정답 공개 →
     3초 뒤 다음 문항. OFF 면 **"지금 누를 것"** 노랑 버튼 하나만 누르면 된다(정답 공개 → 다음 문항).
   - 작은 버튼: [천천히 한 번 더] · [잠깐 멈추기] · [두 글자 비교 시범](틀린 답이 나온 정답 공개 뒤에만). 버튼 뜻은 [?] 를 펼친다.
   - 단축키는 버튼 안 글쇠 그대로: `Space` 다음 단계, `R` 천천히 한 번 더, `Esc` 잠깐 멈추기.
   - 세트 도중에 끝내려면 "진행" 카드 맨 아래 [수업 끝내기].
7. **세트 끝 → 다음 세트.** 세트의 마지막 문항이 끝나도 수업은 닫히지 않는다. 남색 카드에 이번 세트 판별 · 단어
   정답률과 제출 수, 그리고 **[글자 시범] [다음 세트 만들기] [결과 보기] [수업 끝내기]** 가 나온다. 학생은 세트 요약 → [대기실로] 에서 기다린다.
   [다음 세트 만들기] → 새 세트 승인 → 같은 학생들로 바로 시작. 세트마다 학생 기록 세션이 새로 열린다.
8. **[수업 끝내기]** 를 눌러야 수업이 닫힌다. 남색 카드에 "수업이 끝났습니다" + [결과 자세히] [새 수업 열기], 학생 휴대폰에는
   오늘 수업 전체(모든 세트) 합계가 나온다. [결과 보기] · [결과 자세히] 는 "오늘 수업" 범위로 연다.
9. **[메뉴 ▾]** — 지난 기록(전체 결과) · 개별 처방(1:1, 수업 중에는 흐림 — "수업을 끝낸 뒤에 할 수 있어요") ·
   로봇손 상태 · 기술 정보(모의 손 창, 개발자 정보 · MCP 호출 로그 — 차단된 호출은 붉은 줄) · **사용 가이드**.
   사용 가이드는 수업 흐름 세 칸 · 자주 쓰는 버튼 · 단축키 · 문제가 생겼을 때 카드 넷이고, 자세한 설명과 운영 안내는
   맨 아래 "⑤ 더 보기" 에 접혀 있다. 인터넷 없이 열린다.

**방화벽 — 처음 한 번.** 휴대폰이 접속하지 못하면 Windows 방화벽이 8000번을 막고 있는 것이다.
**관리자 권한 PowerShell**(시작 메뉴 → PowerShell 우클릭 → 관리자 권한으로 실행)에서 한 번만 친다.

```powershell
New-NetFirewallRule -DisplayName "FITSAM 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

와이파이의 네트워크 프로필이 "개인(Private)" 이어야 한다. 학교 와이파이가 기기끼리의 연결을 막으면
휴대용 공유기를 쓴다(인터넷 연결은 없어도 된다). 늘 같은 주소를 QR 에 넣으려면 띄우기 전에
`$env:FITSAM_JOIN_HOST = "192.168.0.12"` (이 PC 의 IP).

### 2-3. 리허설 · 연습 — 기록을 따로

리허설 · 연습 기록이 실제 수업 기록(`station.db`)에 섞이지 않게 다른 파일을 쓴다.
결과의 "전체 기록"은 **그 파일에 쌓인 전체 기록**이라, 섞이면 제출용 데이터가 오염된다.

```powershell
$env:FITSAM_DB_PATH = "rehearsal.db"
powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1
```

기동 로그의 `database: ...rehearsal.db` 줄로 확인한다. `rehearsal*.db` 는 커밋되지 않는다.
휴대폰 리허설 순서는 [`docs/리허설_체크리스트.md`](docs/리허설_체크리스트.md)에 체크 칸과 함께 있다.

**짧게 해 보는 순서:** [수업 열기] → 학생 역은 QR 로 들어와 아무 학번과 이름 →
[문제 세트 만들기 →] → [랜덤 3문항] → 검증 결과 확인 → 아래 바 [승인 · 이 세트로 수업하기] →
3문항이 끝나면 "세트 끝" → 같은 학생들로 한 번 더 하려면 [다음 세트 만들기] → [랜덤 3문항] 다시,
다른 반이면 [수업 끝내기] → [새 수업 열기].

### 2-4. 잘 떴는지 확인

1. 기동 로그에 이 세 줄이 있다.
   ```
   INFO server.env: no .env at D:\projects\fitsam\.env; using the environment as it is
   INFO server.device: device adapter: mock
   INFO server.routes: database: D:\projects\fitsam\station.db
   ```
   `device adapter:` 가 모의 손(`mock`)인지 실물(`serial on COM3 ...`)인지, `database:` 가 원하는 파일인지 본다.
2. <http://127.0.0.1:8000/> 첫 화면에 "수업 운영하기"(교사 로그인) 카드 하나가 보인다. 교사 PC 가 아닌 기기는 `/join` 으로 간다.
3. 다른 터미널에서 `curl.exe http://127.0.0.1:8000/api/device/status` → `"mode":"mock"` 이 들어 있다.
   (PowerShell 에서는 `curl` 이 아니라 **`curl.exe`**)
4. 모의 손일 때 손 모양은 교사 화면 [메뉴 ▾] › 로봇손 상태 · 기술 정보 → 기술 정보 → [모의 손 화면 열기] 새 창(또는 글자 시범 패널의 손 그림)에서 본다.

### 2-5. 끄기와 환경변수 정리

서버 터미널에서 `Ctrl + C`. 리허설 · 연습에 쓴 값은 지우거나 터미널을 닫는다.

```powershell
Remove-Item Env:FITSAM_DB_PATH -ErrorAction SilentlyContinue
Remove-Item Env:FITSAM_TEACHER_PASSWORD -ErrorAction SilentlyContinue
```

### 누가 무엇을 할 수 있나

- **교사**는 교사 PC 자신(127.0.0.1)에서 온 요청뿐이다. 브라우저는 첫 화면에서 교사 로그인을 해야 하고
  (교사 쿠키), 쿠키가 없거나 다른 기기에서 부르면 403 `TEACHER_ONLY` 이며 교사 화면 로그에 "차단"으로 남는다.
  로봇손 구동 · 문제 세트 승인 · 장치 · 학생 기록 · 혼동 행렬은 교사만 부른다 (DECISIONS §67 · §68).
- 교사 로그인(`POST /api/auth/teacher`)도 교사 PC 에서만 받는다. 다른 기기는 비밀번호가 맞아도
  `TEACHER_PC_ONLY`. **비밀번호는 시연용 임시 인증이다.**
- 다른 사이트에서 온 요청은 403 `FOREIGN_ORIGIN`, 이 서버가 아닌 이름으로 온 요청은 403 `FOREIGN_HOST`.
- **학생** 기기는 수업 참여 · 답 제출 · 자기 기록 보기만 한다.
- MCP 서버 · `curl.exe` 처럼 브라우저가 아닌 프로그램은 교사 PC 에서 `http://127.0.0.1:8000` 을 부르면
  쿠키 없이 교사다.

### 2-6. 완료 검사

```powershell
powershell -ExecutionPolicy Bypass -File scripts\verify.ps1
```

마지막 줄이 `OK` 면 통과다. 하는 일은 셋이다.

1. **pytest 전체** — clamp · 세션 락 · 캘리브레이션 해시 테스트는 약화시키지 않는다
2. **각도 숫자 검사** — `server/` 코드에 서보 각도로 보이는 숫자가 있으면 실패
3. **캘리브레이션 해시** — `calibration.h` 가 `poses.json` 과 맞는지. 헤더가 아직 없으면 건너뛰고 통과

Node.js 가 없으면 페이지 스크립트 검사와 QR 검사가 실패한다. AI 를 실제로 부르는 테스트는 기본으로
건너뛴다(`$env:SPELLHAND_LIVE_LLM="1"` 이면 돈다).

---

## 3. 오류가 날 때

| 증상 | 원인 | 처리 |
|---|---|---|
| `No module named 'fastapi'` (또는 uvicorn, server) | 다른 파이썬(Anaconda `(base)`, 전역 python)으로 실행했다 | 1-2 의 3번. 명령을 `.\.venv\Scripts\python.exe` 로 시작한다 |
| `No module named 'server'` | 저장소 루트가 아닌 폴더에서 실행했다 | `cd D:\projects\fitsam` 뒤 다시 |
| `.\.venv\Scripts\python.exe` 를 찾을 수 없다 | 폴더가 다르거나 `.venv` 가 없다 | 프롬프트가 `PS D:\projects\fitsam>` 인지 확인, 없으면 1-3 설치 |
| "이 시스템에서 스크립트를 실행할 수 없으므로…" | PowerShell 실행 정책 | `powershell -ExecutionPolicy Bypass -File scripts\...ps1` 형태로 부른다 |
| 명령 문법이 안 맞는다 (`$env:` 가 안 됨, `.\` 가 안 됨) | 터미널이 Command Prompt · Git Bash 다 | 1-2 의 2번. PowerShell 로 바꾼다 |
| `py` 를 찾을 수 없다 | Python launcher 없음 | Python 3.12 재설치(py launcher 켜기) |
| pip 설치 중 `Invalid requirement` · 이상한 글자 | `requirements.txt` 를 다른 인코딩으로 다시 저장했다 | `git checkout requirements.txt` 로 되돌린다 |
| 8000 포트가 이미 쓰인다 / 실물 포트를 못 연다 | 이전 서버(python)가 남아 있다 | 아래 "남은 python 정리". 아두이노 IDE 시리얼 모니터도 닫는다 |
| 브라우저에 화면 대신 다른 응답이 온다 | Docker · WSL 등이 8000 을 쥐었다. `localhost` 는 그쪽으로 갈 수 있다 | 주소를 `127.0.0.1` 로. `netstat -ano \| findstr :8000` 으로 누가 쥐었는지 |
| 휴대폰이 접속하지 못한다 | 방화벽, 다른 와이파이, 학교망 차단 | 2-2 방화벽, 같은 와이파이, 휴대용 공유기 |
| QR 로 들어가면 403 | QR 주소가 이 PC 가 아닌 이름이다 | 학생 받기 카드 "다른 주소" 에서 같은 와이파이 주소를 고르거나 `$env:FITSAM_JOIN_HOST` |
| 교사로 들어가기가 꺼져 있다 | 교사 PC 가 아닌 기기이거나, 교사 PC 에서 LAN 주소로 열었다 | 교사 PC 에서 `http://127.0.0.1:8000/` 으로 연다 |
| 교사 화면 주소를 직접 열면 첫 화면으로 돌아간다 | 교사 로그인을 안 했다 | 첫 화면에서 [교사로 들어가기] |
| verify 에서 `test_page_js` · `test_qrcode` 실패 | Node.js 가 없다 | Node.js 설치 뒤 새 터미널 |
| 서버가 해시 불일치로 뜨지 않는다 (실물) | 펌웨어가 지금 `poses.json` 과 다르다 | 5장 1~3단계 재실행. 건너뛸 수 없다 |
| 실물인데 손이 안 움직인다 | 기동 로그가 `device adapter: mock` | `.env` 의 `DEVICE_MODE` 오타, 또는 터미널의 `$env:DEVICE_MODE` 가 덮었다 |
| "다른 사람이 쓰고 있다" (`LOCK_UNAVAILABLE`) | 끝나지 않은 세션이 로봇손을 쥐고 있다 | 60초 기다리거나 [수업 끝내기], 또는 `curl.exe -X POST http://127.0.0.1:8000/api/device/reset` |
| 1:1 처방을 승인했는데 세션이 사라졌다 | 승인 뒤 60초 안에 학습자가 [시작] 을 안 눌렀다 | 학습자가 화면 앞에 있을 때 승인 |
| 수업 중 1:1 승인이 거부된다 (`CLASS_ALREADY_OPEN`) | 의도된 동작 | 수업을 끝낸 뒤 1:1 처방 |
| 기록이 엉뚱한 파일에 쌓였다 | 같은 터미널에 `$env:FITSAM_DB_PATH` 가 남았다 | 2-5. 기동 로그의 `database:` 줄 확인 |

**남은 python 정리.** `.venv` 의 python 은 실제 인터프리터를 하나 더 띄우므로 서버 하나가 두 줄로 보인다.

```powershell
Get-CimInstance Win32_Process -Filter "name='python.exe'" | Select-Object ProcessId, ParentProcessId, CommandLine
Stop-Process -Id <ProcessId>
```

`uvicorn` 과 `tools\pilot.py` 가 포트를 쥐는 프로세스다. `mcp_server.server` 는 Claude Desktop 이 띄운 것이다.

---

## 4. MCP — 이 프로젝트의 XAI 부분

### (가) 왜 있는가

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
> [기획서 6.5 의 "구현 시 달라진 점"](docs/지문자_학습_로봇손_기획서_v3.md) 표에 있다.
> MCP 로 계획을 만들거나 승인을 요청하는 도구는 없다.
>
> **승인된 계획의 세션은 계획대로만 움직인다.** 그 세션 id 로 `present_sequence` · `demo_letter`
> 를 부르면 `PLAN_SESSION_RESTRICTED`(409, JSON)로 거부된다. 계획 세션은 학습자 화면의 [시작]
> (`/planned`)으로만 나간다. 계획 세션이 아닌 세션(MCP `start_session`, 학습자 화면 직접 시작)은
> 지금처럼 자유 구동된다 ([DECISIONS §62](DECISIONS.md)).
>
> **로컬 전용 · 단일 사용자 전제.** 스테이션 REST 에는 인증이 없다. 그래서 MCP 가 아니어도
> **같은 기계에서 도는 무엇이든 요청 두 번**(`POST /api/sessions` → `POST /api/sessions/{id}/sequence`)
> 으로 손을 움직일 수 있다. 실습실 PC 한 대에서 한 사람이 쓰는 졸업작품 범위의 의도된 전제이고,
> 네트워크에 열어 두는 용도가 아니다. 서버는 `127.0.0.1` 에만 띄운다.
>
> **핏샘 v2 에서 달라진 점.** 수업용 실행(`scripts\run_class.ps1`, `--host 0.0.0.0`)은 학생 기기에 열린다. 그래서 `/api` 는 기본이
> 교사 전용이고 교사는 교사 PC(127.0.0.1)에서 온 요청뿐이다 — 2장 "누가 무엇을 할 수 있나" (DECISIONS §67 · §68). 같은 기계의
> 비브라우저 프로그램이 쿠키 없이 요청 두 번으로 손을 움직일 수 있다는 점은 그대로다.

### (나) 도구 전체 목록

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

### (다) Claude Desktop 에 붙이는 법

**0. 스테이션 서버를 먼저 띄운다** (2장). MCP 서버는 스테이션 REST 의 클라이언트일 뿐이라,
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

### (라) 실제 사용 예시

**무엇을 실제로 돌렸고 무엇이 TBD 인가** (2026-09-29, Mock)

| 부분 | 상태 |
|---|---|
| 교사 모드 계획 → 승인/거부 → 구동, 로그 | **실제 실행.** 새로 복제한 저장소(`.env` 없음)에서 REST 로 화면과 같은 호출을 보냈다. 키가 없어 계획은 **규칙 폴백**이다 |
| MCP 도구 9개의 호출·응답·로그 | **실제 실행.** Claude Desktop 과 같은 방식(stdio, 저장소 밖 작업 폴더 + `PYTHONPATH`)으로 MCP 서버를 띄우고 MCP 클라이언트로 불렀다 |
| Claude Desktop 에 친 문장과, 모델이 고른 호출 순서 | **TBD.** Claude Desktop 대화를 이 작업에서 돌리지 못했다. 필요한 것: 스테이션을 띄운 상태에서 Claude Desktop 으로 한 번 대화하고, 대화 화면과 교사 모드 로그를 캡처해 이 자리를 채운다 |
| LLM 이 만든 계획의 모습 (`source: llm`) | **실제 실행.** API 키가 있는 프로젝트 폴더의 서버(Mock, 스크래치 DB)에서 브라우저 교사 모드로 계획 1회 생성. 승인하지 않았다 |

#### ① 교사 모드 — 계획은 승인 전에 멈춘다 (HITL)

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
있어서([DECISIONS §54](DECISIONS.md)), 요청에 글자를 적지 않아도 V·W 가 들어간다. 모델도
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

#### ② MCP 도구로 직접 구동 — 막히는 것과 통과하는 것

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

### (마) 웹만 쓸 때 vs MCP 까지 쓸 때

| | 웹만 | 웹 + MCP (Claude Desktop) |
|---|---|---|
| PowerShell | 1개 — `uvicorn` | 1개 — `uvicorn` (MCP 서버는 Claude Desktop 이 띄운다) |
| 브라우저 | `station.html` 1개. 교사·학습자를 동시에 보려면 탭 2개(`?mode=teacher`) | 교사 모드 1개 — 로그 패널을 보려고 |
| 모의 손 창 | Mock 이면 1개 (실물 손이 있으면 0) | Mock 이면 1개 |
| Claude Desktop | 없음 | 1개 |
| API 키 | 없어도 됨 (규칙 폴백) | 교사 모드 계획에만 쓰인다. MCP 도구는 키를 쓰지 않는다 |

---

## 5. 실물 로봇손 연결

> **실물(`serial`)은 전기팀이 있을 때만 돌린다.** 헤더 생성과 펌웨어 업로드도 사람 승인 항목이다
> ([CLAUDE.md](CLAUDE.md)). 전체 확인 목록은 [`docs/리허설_체크리스트.md`](docs/리허설_체크리스트.md) 2부.

| | 모의 손 (`DEVICE_MODE=mock`) | 실물 (`DEVICE_MODE=serial`) |
|---|---|---|
| 손 | 없음. 시간만 실제로 흐르고 `mockhand.html` 로 그린다 | UNO R4 WiFi 에 물린 실물 |
| 펌웨어 해시 대조 | 없음 | 연결 직후 필수 |
| 필요한 것 | 없음 | `SERIAL_PORT`(예: `COM3`), 속도 115200 |

순서는 **헤더 → 업로드 → 서버**다.

```powershell
# 1) poses.json 에서 펌웨어 헤더 firmware\hand_controller\calibration.h 를 만든다
.\.venv\Scripts\python.exe tools\gen_calibration.py
# 2) 헤더가 poses.json 과 맞는지 확인 (보드와 통신하지 않는다)
.\.venv\Scripts\python.exe tools\gen_calibration.py --check
```

3. Arduino IDE 로 `firmware\hand_controller\hand_controller.ino` 를 열고, 보드 **Arduino UNO R4 WiFi**,
   포트(예: COM3)를 골라 업로드한다. **업로드 뒤 시리얼 모니터를 닫는다** — 열려 있으면 서버가 포트를 못 연다.
4. `.env` 를 `DEVICE_MODE=serial`, `SERIAL_PORT=COM3` 으로 두고 2장 명령으로 띄운다. 기동 로그가
   `device adapter: serial on COM3 @ 115200 baud` 여야 한다.

`calibration.h` 에는 손가락별 각도 표·핀·중립/안전 자세와 그 해시(`CAL_HASH`)가 들어간다. 생성물이라
손으로 고치지 않고 커밋하지 않는다. 서버는 연결 직후 펌웨어의 `CAL_HASH` 를 받아 `poses.json` 으로
계산한 값과 대조하고, **다르면 연결을 거부하고 뜨지 않는다. 건너뛰는 방법은 없다** — 손이 의도와 다른
자세를 조용히 만드는 것을 막는 장치다. 다르면 1~3단계를 다시 한다.

통신은 한 줄 명령 `P`(자세) · `N`(중립) · `Z`(비상 정지) · `H`(해시)이고 자세한 것은
[PRD 6.5·7장](docs/개발_PRD_v2.1.md)에 있다.

---

## 6. 프로젝트 소개

### 6-1. 왜 만들었나

- 지문자는 사람 이름, 지명, 전문 용어처럼 합의된 수어가 없는 단어에 쓰여 대화에서 정보가 가장 많이
  담긴 부분을 맡는다.
- 손 모양은 금방 외우지만 **남이 만든 지문자를 읽는 능력**은 가장 늦게 숙달된다. 읽기를 연습하려면
  누군가 앞에서 만들어 줘야 하고, 책·영상·3D 아바타는 각도가 고정된 화면 속 손이다.
- 교실에서는 문제가 하나 더 있다. 교사 한 명이 학생 수십 명 중 **누가 V 와 W 를, 누가 E 와 S 를
  헷갈리는지** 수업 중에 알 수 없고, 손으로 직접 보여 주면 매번 속도와 모양이 달라 같은 조건으로 잴 수 없다.

### 6-2. 구성

```
[교사 PC + 로봇손]   교탁 위, 반 전체가 보는 자리. 교사 PC 가 수업 서버
        │  같은 와이파이 (인터넷 불필요)
[학생 기기 × N]      각자 휴대폰·태블릿, QR 로 접속. 브라우저만 있으면 된다
```

<p align="center">
  <img src="docs/images/hand.jpg" alt="로봇손 실물" height="260">
  &nbsp;
  <img src="docs/images/hand_inside.jpg" alt="로봇손 내부 서보 5개" height="180">
  &nbsp;
  <img src="docs/images/hardware.jpg" alt="하드웨어 구성" height="180">
</p>
<p align="center"><sub>로봇손 실물 · 손목 안 서보 5개 · 하드웨어 구성 (하드웨어는 전기공학 팀원 제작)</sub></p>

| 부분 | 내용 |
|---|---|
| 로봇손 | 3D 프린팅 텐던(낚싯줄) 손, 서보 MG996R × 5, Arduino UNO R4 WiFi (Renesas RA4M1), 3S Li-Po + Buck |
| 서버 | Python 3.12, FastAPI(REST + WebSocket), SQLite, 시리얼 115200 baud |
| 화면 | HTML + JS (빌드 도구 없음). 글꼴·QR 모두 저장소 안 파일이라 인터넷 없이 돈다 |
| AI | Anthropic API 로 문제 세트 계획(선택). MCP 서버로 Claude Desktop 연결(4장) |
| 글자 | 11자 B D E F I L O S V W Y (손가락마다 굽힘 축 하나라 표현 가능한 글자), 혼동쌍 15개, 단어 31개 |

### 6-3. 수업 흐름 (50분)

| 시간 | 단계 | 교사 화면 | 학생 화면 |
|---|---|---|---|
| 0~5분 | 접속 | 수업 열기(반 이름) → 학생 받기: QR, 들어온 학생 | QR → 학번·이름 → 대기실 |
| 5~10분 | 도입 | [글자 시범]: 헷갈리는 짝을 번갈아 (기록 없음) | 시범 글자가 크게 |
| 10~35분 | 문제 | [문제 세트 만들기] → 승인 → 세트 진행 (자동) → 세트 끝 요약 | 손을 보세요 → 답하기 → 정답 공개 → 세트 요약 → 대기실 |
| 35~45분 | 두 번째 세트 | 세트 끝 [다음 세트 만들기] → 승인 → 같은 학생들로 바로 | 같음 (대기실에 "방금 세트 판별") |
| 45~50분 | 정리 | [수업 끝내기] → [결과 자세히](오늘 수업): 반 약점 쌍, 학생별 진단 | 수업 끝(오늘 전체 합계) → 내 기록 |

자동 진행: 로봇손이 보여 줌 → 학생 답 받기 → 모두 내거나 15초 → 정답 공개 → 3초 뒤 다음 문항.
교실 TV 는 교사 PC 의 [TV 화면] 창(QR · 진행 · 공개된 정답)을 띄운다 — 교사 화면은 정답이 보이므로 TV 에 그대로 띄우지 않는다.
교사는 [자동 진행 ON/OFF] 스위치를 OFF 로 돌려 언제든 직접 조작한다(천천히 한 번 더, 두 글자 비교 시범, 잠깐 멈추기). 단축키는 버튼 안에 적힌 Space · R · Esc.

### 6-4. 화면

<sub>아래는 모의 손 모드에서 예시 학생으로 찍은 화면이다(커밋 9616985, 디자인 v2 기준). 이름과 수치는 예시다.</sub>

**첫 화면 — 교사 로그인** (교사 PC 에서만. 학생은 QR · `/join`)

<p align="center"><img src="docs/images/first.png" alt="첫 화면" width="720"></p>

**교사 화면 (교사 PC)** — 한 흐름: 수업 열기 → 학생 받기 → 세트 진행 → 세트 끝 → 수업 끝. 글자 시범 · 문제 세트 · 결과는
그 단계에서 버튼으로 여는 패널이고 [← 수업으로 돌아가기] 로 닫는다. 머리 줄 [메뉴 ▾] 에 지난 기록 · 개별 처방 · 로봇손 상태 · 사용 가이드.

| 학생 받기 — QR, 들어온 학생 | 글자 시범 (패널) |
|---|---|
| <img src="docs/images/t_setup.png" alt="수업 준비" width="420"> | <img src="docs/images/t_demo.png" alt="글자 시범" width="420"> |
| **문제 세트 (패널) — 빠르게 시작 [랜덤 3문항], 직접 만들기, 검증, 교사 승인** | **수업 진행 — 지금 문항, "진행" 카드(자동 진행 스위치 · 지금 누를 것), 학생 응답** |
| <img src="docs/images/t_plan.png" alt="문제 세트" width="420"> | <img src="docs/images/t_live.png" alt="수업 진행" width="420"> |
| **세트 끝 — 이번 세트 정답률, 다음에 할 일** | **사용 가이드 ([메뉴 ▾])** |
| <img src="docs/images/t_setdone.png" alt="세트 끝" width="420"> | <img src="docs/images/t_guide.png" alt="사용 가이드" width="420"> |

**결과 (패널) — 혼동 행렬, 학생별 강점·약점(정답률 칩), 다음 수업 준비**

<p align="center"><img src="docs/images/t_result.png" alt="결과" width="720"></p>

**교실 TV ([TV 화면] 창)** — 대기 중에는 큰 QR · 주소 · 인원, 정답 공개 때만 정답 글자

| 대기 | 정답 공개 |
|---|---|
| <img src="docs/images/tv_lobby.png" alt="TV 대기" width="420"> | <img src="docs/images/tv_reveal.png" alt="TV 정답 공개" width="420"> |

**학생 화면 (휴대폰)**

| 대기실 | 글자 시범 | 손을 보세요 | 답하기 |
|---|---|---|---|
| <img src="docs/images/s_lobby.png" width="180"> | <img src="docs/images/s_demo.png" width="180"> | <img src="docs/images/s_watch.png" width="180"> | <img src="docs/images/s_answer.png" width="180"> |
| **정답 공개** | **수업 끝** | **내 기록** | |
| <img src="docs/images/s_reveal.png" width="180"> | <img src="docs/images/s_done.png" width="180"> | <img src="docs/images/s_me.png" width="180"> | |

- 로봇손이 움직이는 동안 학생 화면은 어두워지고 글자가 나오지 않는다. 읽기는 **실물 손으로만** 한다.
- 문항 중(손을 보세요 · 답하기)에는 정답과 헷갈리는 짝 힌트가 없다. 짝 힌트는 시범 · 정답 공개 · 내 기록에만.
- 지금 디자인(v2)은 [`docs/design/v2/`](docs/design/v2/) — 화면별 그림, 기준 HTML(`html/`), 적용 규칙은
  [`docs/design/디자인_v2_적용명세.md`](docs/design/디자인_v2_적용명세.md). 처음 시안은 [`docs/design/FITSAM_최종_화면시안.pdf`](docs/design/FITSAM_최종_화면시안.pdf) (14장).

### 6-5. 반도체(MCU) 관점 — AI 는 각도를 모르고, MCU 는 글자를 모른다

- AI 가 다루는 값은 **글자 이름과 유지 시간(0.8~3초)뿐**이다. 출력 형식에 각도 칸 자체가 없다.
- 모든 구동은 서버 안전 게이트 7단계를 지난다: 세션 락 → 글자 존재 → 커리큘럼 → flex 제한 → 각도 제한 →
  속도 제한 → 장치 대기.
- MCU(Arduino UNO R4 WiFi)가 각도를 **한 번 더** 제한하고, 20ms 주기 비차단 상태 기계로 다섯 손가락을
  동시에 도착시킨다. 펌웨어는 글자를 모르고 숫자 다섯 개만 받는다.
- 하드웨어 값은 `config/poses.json` 한 파일에만 있다. 펌웨어 헤더를 이 파일에서 만들고, 연결할 때 해시로
  대조해 다르면 연결을 거부한다.
- 비상 정지: 900ms 이동 중 405ms 지점에서 정지 명령에 3.3ms 만에 응답했다 (CURI 실측).
- 핏샘에서 더한 것: 학생 기기가 수십 대 붙어도 **로봇손 구동 권한은 교사 PC 의 교사 화면에만** 있다.

### 6-6. CURI(v1)와 달라진 점

| 항목 | CURI (DU-SEMI STAR) | 핏샘 (SIF 2027) |
|---|---|---|
| 주인공 | 학습자 한 명 | 교사와 반 전체 |
| 수업 방식 | 1:1 개인 훈련, PC 한 대를 번갈아 | 교사 1 + 로봇손 1 + 학생 N 동시 수업, 각자 기기 |
| 문제 | 학습자 한 명에 맞춘 적응형 | 반 공통 세트, 결과는 학생별 |
| 진단 | 전체 혼동 행렬 | 학생별 혼동 행렬, 강점·약점, 다음 수업 준비 |
| 권한 | 로컬 전용, 인증 없음 | 교사 PC 교사 화면만 구동, 학생 기기 요청은 차단·기록 |
| 1:1 훈련 | 주 기능 | 교사 [메뉴 ▾] › "개별 처방 (1:1)" 로 그대로 |

하드웨어, 안전 게이트, AI 계획 → 검증 10항목 → 교사 승인, MCP 서버는 CURI 것을 그대로 쓴다.

### 6-7. 한계

| 한계 | 다음 단계 |
|---|---|
| 로봇손으로 연습한 것이 사람 지문자 읽기로 이어지는지 사람 대상 검증이 아직 없다 | 제3자 판별 파일럿(`tools/pilot.py`) → 실데이터 → 대조군 |
| 손가락당 굽힘 축 하나라 11자만 표현한다 | 엄지 대향 · 벌림 · 손목 축으로 15 → 22자 |
| 사람(글자당 0.2~0.3초)보다 느리다 | 고속 서보 |
| 로봇손 1대라 수업 중 학생마다 난이도를 따로 못 바꾼다 | 수업 뒤 1:1 처방 |
| 교사 비밀번호는 임시 인증이다 | 학교 계정 인증 |
| 무응답 수는 수업 중에만 센다 (서버를 끄면 사라진다) | 기록 구조 확장 |

### 6-8. 팀

| 이름 | 전공 | 맡은 일 |
|---|---|---|
| 김연섭 | 전기공학 | 로봇손 설계·제작, 전원 회로, 자세·타이밍 실측 |
| 김동언 | 전기공학 | 하드웨어 조립, 텐던 조정, 실물 연동 테스트 |
| 최강우 | 컴퓨터소프트웨어 | 소프트웨어·AI 전체 (펌웨어, 서버, 화면, MCP, AI 계획, 안전 구조) |

---

## 7. 하면 안 되는 것

- **`config/poses.json` 값을 바꾸지 않는다.** 전기팀 측정값이다. 바꾸려면 전기팀 확인 → 헤더 재생성 → 재업로드까지 함께 간다.
- **코드에 각도·flex 숫자를 쓰지 않는다.** 하드웨어 값은 `poses.json` 에만 있다 (`verify.ps1` 이 검사).
- **`station.db` 를 직접 열어 고치거나 지우지 않는다.** 바꿀 때는 `tools/migrate_db.py` 로만.
- **`.env` 와 `tools/pilot_key_*.txt` 를 커밋하지 않는다.** API 키와 파일럿 정답지다.
- `firmware/hand_controller/calibration.h` 를 손으로 고치지 않는다. `gen_calibration.py` 로만.
- `requirements.txt` 를 다른 인코딩으로 다시 저장하지 않는다.

---

## 8. 프로젝트 구조와 문서

```
config/poses.json         11자 자세·캘리브레이션·핀·타이밍·혼동쌍 — 하드웨어 값의 유일한 출처
config/words.json         단어 목록
server/                   수업 서버 (FastAPI)
  routes/                 REST + WebSocket, 화면 파일
  classroom.py            1:N 수업 — 교사 세션 + 학생 기록, 자동 진행
  auth.py                 교사 판정 (교사 PC + 쿠키, Origin · Host 검사)
  session.py study.py     1:1 훈련 / 글자 시범, 채점 없는 구동
  safety.py               안전 게이트 ①~⑦, 세션 락
  agent.py                AI 계획, 검증 10항목, 규칙 대체
  calibration.py          flex ↔ 각도, 이중 제한, CAL_HASH
  device/                 모의 손 · 실물(시리얼, 해시 대조)
mcp_server/server.py      MCP 서버 (Claude Desktop 연결)
web/index.html            첫 화면 — 교사 로그인 (교사 PC 가 아니면 /join)
web/join.html             학생 화면 (휴대폰)
web/station.html          교사 화면 (수업 한 흐름 + 메뉴) + CURI 1:1 학습자 화면
web/mockhand.html         모의 손 (새 창)
web/vendor/qrcode.js      오프라인 QR
firmware/hand_controller/ 아두이노 펌웨어
tools/                    gen_calibration.py · pilot.py · migrate_db.py
scripts/                  run_class.ps1 (수업 실행) · verify.ps1 (완료 검사)
tests/                    pytest
docs/                     명세서, 디자인 시안, 리허설 체크리스트, 기획서, PRD
docs/design/v2/           디자인 v2 — 화면 그림, 기준 HTML(html/), 적용명세는 docs/design/
docs/images/              README 사진·화면
```

| 문서 | 내용 |
|---|---|
| [`docs/핏샘_v2_명세서.md`](docs/핏샘_v2_명세서.md) | 화면 · 동작 · 데이터 · API 명세 |
| [`docs/리허설_체크리스트.md`](docs/리허설_체크리스트.md) | 휴대폰 리허설, 실물 로봇손 확인 목록 |
| [`docs/design/디자인_v2_적용명세.md`](docs/design/디자인_v2_적용명세.md) · [`docs/design/v2/`](docs/design/v2/) | 디자인 v2 규칙(색 · 버튼 · 부품)과 화면별 그림 · 기준 HTML |
| [`docs/REVIEW_QUEUE.md`](docs/REVIEW_QUEUE.md) | 사람이 결정하거나 확인할 것 |
| [`DECISIONS.md`](DECISIONS.md) | 설계 결정 §1~ (§65~ 는 핏샘 v2). 문서와 코드가 어긋나 보이면 여기를 먼저 본다 |
| [`CLAUDE.md`](CLAUDE.md) | 개발 규칙(승인 필요 항목)과 현재 상태 |
| [`docs/지문자_학습_로봇손_기획서_v3.md`](docs/지문자_학습_로봇손_기획서_v3.md) · [`docs/개발_PRD_v2.1.md`](docs/개발_PRD_v2.1.md) | CURI 기획서 · 개발 PRD |

CURI 1:1 화면(학습자 모드 홈·글자·훈련·내 진행)의 자세한 설명은 이 README 의 이전 판(커밋 `95074f6`)에 있다.
