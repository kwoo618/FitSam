# 핏샘 (FITSAM)

> **교사는 설계하고, 학생은 보고 익히는 맞춤형 지문자 로봇손**

<p align="center">
  <img src="web/img/fitsam_icon.png" alt="핏샘 아이콘" width="140">
  &nbsp;&nbsp;
  <img src="docs/images/hand.jpg" alt="핏샘 로봇손 실물" height="180">
</p>

교탁 위 로봇손 한 대가 영어 지문자를 한 글자씩 만들면, 반 전체가 그 손을 보고 **읽어서** 휴대폰으로 답합니다.
정답률과 헷갈린 글자는 학생마다 따로 쌓입니다. 교사 PC 한 대가 수업 서버이고, 인터넷 없이 교실 와이파이만 있으면 됩니다.

만든 이유와 구성은 [프로젝트 소개](docs/프로젝트_소개.md)에 있습니다.

## 목차

1. [처음 한 번 — 설치](#1-처음-한-번--설치)
2. [수업하기](#2-수업하기)
3. [연습할 때 — 기록 따로 두기](#3-연습할-때--기록-따로-두기)
4. [문제가 생겼을 때](#4-문제가-생겼을-때)
5. [실물 로봇손 연결](#5-실물-로봇손-연결)
6. [더 보기](#6-더-보기)

---

## 1. 처음 한 번 — 설치

### 준비물

- Windows 10/11 교사 PC, Python **3.12**, VS Code
- 학생 휴대폰과 교사 PC 가 함께 붙을 와이파이 (인터넷 연결은 없어도 됩니다)

### 터미널 맞추기

명령이 안 될 때는 대부분 여기가 다릅니다.

1. VS Code 에서 [파일] → [폴더 열기] → 저장소 폴더(`D:\projects\fitsam`)를 엽니다.
2. `` Ctrl + ` `` 로 터미널을 열고 **PowerShell** 인지 봅니다. 프롬프트가 `PS D:\projects\fitsam>` 로 시작해야 합니다.
3. 앞에 `(base)` 가 붙어 있으면 `conda deactivate` 를 칩니다.

이 문서의 명령은 모두 이 폴더에서 칩니다.

### 설치

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

이미 `.venv` 폴더가 있으면 건너뜁니다. `requirements.txt` 는 다른 인코딩으로 다시 저장하지 않습니다.

### 방화벽 — 학생 휴대폰이 붙으려면

**관리자 권한 PowerShell** 에서 한 번만 칩니다.

```powershell
New-NetFirewallRule -DisplayName "FITSAM 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

와이파이의 네트워크 프로필은 "개인(Private)" 이어야 합니다.

### 설정 (`.env`) — 필요할 때만

없으면 모의 손으로, AI 없이 뜹니다. 실물 로봇손이나 AI 계획을 쓸 때만 저장소 폴더에 `.env` 를 만듭니다.

| 이름 | 뜻 | 없으면 |
|---|---|---|
| `DEVICE_MODE` | `mock`(모의 손) 또는 `serial`(실물) | `mock` |
| `SERIAL_PORT` | 실물 로봇손 포트 (예: `COM3`) | — |
| `ANTHROPIC_API_KEY` | AI 로 문제 세트 만들기 | 규칙으로 만듦 |
| `FITSAM_TEACHER_PASSWORD` | 교사 비밀번호 | `0000` |
| `FITSAM_JOIN_HOST` | QR 에 넣을 이 PC 의 IP | 자동 |
| `FITSAM_DB_PATH` | 기록 파일 | `station.db` |

`.env` 와 API 키는 커밋하지 않습니다.

---

## 2. 수업하기

### 켜기

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1
```

창에 학생 접속 주소(`http://192.168.x.x:8000/join`)가 찍히면 준비된 것입니다. 이 터미널은 수업 내내 켜 둡니다.

### 순서

1. **수업 시작** — 교사 PC 브라우저에서 **<http://127.0.0.1:8000/>** 를 열고 비밀번호(기본 `0000`)를 넣은 뒤
   **[수업 시작하기 →]**. 로그인과 함께 오늘 수업이 열리고 학생용 QR 과 주소가 나옵니다(반 이름은 적지 않습니다).
   `localhost` 나 `192.168…` 주소로 열면 교사로 들어갈 수 없습니다.
2. **TV 띄우기** — 머리 줄 [TV 화면] 을 눌러 새 창을 TV(확장 모니터, `Win + P`)로 옮기고 [전체 화면].
   교사 화면에는 정답이 보이므로 TV 에는 이 창만 띄웁니다.
3. **학생 받기** — 학생은 휴대폰으로 QR 을 찍고 학번과 이름을 넣습니다. 들어오는 대로 이름이 보입니다.
   학생 휴대폰의 답은 **글자 버튼**으로만 넣습니다(대기실에 "참여 가이드" 세 단계가 나옵니다).
   손 모양을 먼저 보여 주려면 [글자 시범].
4. **문제 세트** — [문제 세트 만들기 →] → **[랜덤 3문항]**(바로 만들어짐) 또는 직접 정해서 [계획 생성] →
   화면 아래 바의 **[승인 · 이 세트로 수업하기]**. 승인하기 전에는 로봇손이 움직이지 않습니다.
5. **수업 진행** — 자동 진행이 켜져 있으면 손이 글자를 보여 주고, 모두 내거나 15초가 지나면 정답 공개, 3초 뒤 다음 문항으로 넘어갑니다.
   학생 칸에 누가 "제출" 했고 누가 "미제출" 인지 보입니다.
   직접 하려면 [자동 진행] 스위치를 OFF 로 두고 노랑 **"지금 누를 것"** 버튼을 누릅니다.

   | 키 | 하는 일 |
   |---|---|
   | `Space` | 다음 단계 (정답 공개 → 다음 문항) |
   | `R` | 천천히 한 번 더 |
   | `Esc` | 잠깐 멈추기 |

6. **세트 끝** — [다음 세트 만들기 →] 로 한 세트 더, [결과 보기] 로 헷갈린 글자 짝 확인.
7. **끝내기** — [수업 끝내기]. 학생 휴대폰에 오늘 합계가 나옵니다. 다음 반은 [새 수업 열기].

손이 이상하게 움직이면 언제든 화면 맨 위 빨간 **[비상 정지]**.

한 학생과 1:1 로 연습할 때는 [수업 끝내기] 뒤 [메뉴] › 개별 처방 (1:1) → [학습자 모드로]. 학습자 모드는 답을 타자 · 버튼 · 끌어 놓기 중에서 고릅니다.

버튼 뜻과 화면 읽는 법은 교사 화면 **[메뉴] › 사용 가이드** 에 있습니다(인터넷 없이 열립니다).

### 끄기

서버 터미널에서 `Ctrl + C`.

### 혼자 화면만 볼 때

```powershell
.\.venv\Scripts\python.exe -m uvicorn server.routes:app --port 8000
```

이 PC 에서만 열리고 휴대폰은 붙지 않습니다.

---

## 3. 연습할 때 — 기록 따로 두기

리허설 · 연습 기록이 실제 수업 기록(`station.db`)과 섞이지 않게 다른 파일을 씁니다.

```powershell
$env:FITSAM_DB_PATH = "rehearsal.db"
powershell -ExecutionPolicy Bypass -File scripts\run_class.ps1
```

`$env:` 값은 터미널 창을 닫을 때까지 남습니다. 실제 수업 전에는 창을 닫거나 지웁니다.

```powershell
Remove-Item Env:FITSAM_DB_PATH -ErrorAction SilentlyContinue
```

휴대폰 리허설 순서는 [리허설 체크리스트](docs/리허설_체크리스트.md)에 있습니다.

---

## 4. 문제가 생겼을 때

| 증상 | 할 일 |
|---|---|
| `No module named ...` | 1장 "터미널 맞추기"를 다시 확인합니다. 명령은 `.\.venv\Scripts\python.exe` 로 시작합니다 |
| "스크립트를 실행할 수 없으므로…" | `powershell -ExecutionPolicy Bypass -File scripts\...ps1` 형태로 칩니다 |
| 학생 휴대폰이 접속하지 못함 | 같은 와이파이인지, 방화벽(1장)을 열었는지 봅니다. 학교 와이파이가 막으면 휴대용 공유기나 핫스팟 |
| QR 로 들어가면 403 | 학생 받기의 "다른 주소" 에서 같은 와이파이 주소를 고르거나 `FITSAM_JOIN_HOST` 를 정합니다 |
| [수업 시작하기 →] 가 안 됨 | 교사 PC 에서 `http://127.0.0.1:8000/` 으로 엽니다. 비밀번호가 틀리면 카드 안 "비밀번호를 모르겠어요" 를 봅니다 |
| 8000 포트가 이미 쓰임 | 켜 둔 서버가 남아 있습니다. 그 터미널에서 `Ctrl + C`, 또는 작업 관리자에서 python 을 끕니다 |
| "다른 사람이 쓰고 있다" | 끝나지 않은 수업이 있습니다. [수업 끝내기] 후 다시 |
| 실물인데 손이 안 움직임 | 서버 창에 `device adapter: mock` 이 보이면 `.env` 의 `DEVICE_MODE` 를 확인합니다 |
| 기록이 엉뚱한 파일에 쌓임 | 같은 터미널에 `FITSAM_DB_PATH` 가 남아 있습니다 (3장) |

수업 중에 생기는 일(학생이 못 들어옴, 서버를 다시 켬 등)은 교사 화면 사용 가이드 ④ 에도 있습니다.

---

## 5. 실물 로봇손 연결

로봇손을 만든 사람과 함께 합니다(처음 한 번). 순서는 **헤더 만들기 → 업로드 → 서버** 입니다.

```powershell
.\.venv\Scripts\python.exe tools\gen_calibration.py          # 1) 펌웨어 헤더 만들기
.\.venv\Scripts\python.exe tools\gen_calibration.py --check  # 2) 맞는지 확인
```

3. Arduino IDE 로 `firmware\hand_controller\hand_controller.ino` 를 **Arduino UNO R4 WiFi** 에 업로드하고, 시리얼 모니터는 닫습니다.
4. `.env` 에 `DEVICE_MODE=serial`, `SERIAL_PORT=COM3` 을 적고 2장처럼 켭니다. 서버 창에 `device adapter: serial on COM3` 가 보이면 됩니다.

펌웨어가 지금 설정과 다르면 서버가 연결을 거부합니다(안전 장치). 그때는 1~3 을 다시 합니다.
확인할 것 전체는 [리허설 체크리스트](docs/리허설_체크리스트.md) 2부에 있습니다.

---

## 6. 더 보기

| 문서 | 내용 |
|---|---|
| 교사 화면 [메뉴] › 사용 가이드 | 버튼 뜻, 단축키, 수업 중 문제 해결, 운영 안내 |
| [프로젝트 소개](docs/프로젝트_소개.md) | 왜 만들었나, 구성, 수업 흐름, 화면, 한계 |
| [Claude Desktop 연결 (MCP)](docs/MCP_연결.md) | AI 도구 연결 방법과 안전 구조 |
| [개발 안내](docs/개발_안내.md) | 완료 검사, 폴더 구조, 하면 안 되는 것 |
| [명세서](docs/핏샘_v2_명세서.md) · [DECISIONS.md](DECISIONS.md) | 화면 · 동작 · API 명세, 설계 결정 |
| [문서 안내](docs/README.md) | 모든 문서 목록, 이전 단계 기록 |

## 라이선스

MIT — [LICENSE](LICENSE). 글꼴(Noto Sans KR · Outfit)은 SIL Open Font License 1.1 이며 원문은 `web/fonts/` 에 있습니다.
