"""핏샘 v2 학생 화면(`join.html`)과 첫 화면(`index.html`)의 규칙.

명세서 4장 "학생 화면 정보 노출 규칙" · 9장 6번, DECISIONS §65 · §66.

- 문항이 진행 중인 화면(손을 보세요 · 답하기)에는 정답도 짝 힌트도 없다.
  짝 힌트는 시범 · 정답 공개 · 내 기록에만 있다 (§65 — §52 · §56 을 v2 에서 바꿈).
- 학생 화면에 영어 코드 · ms 단위 · 서버 원문이 없다.
- 글꼴은 이 서버가 내고 외부 주소를 부르지 않는다. 그라데이션 · 그림자 · 흐림이 없다.
"""

import re

from tests.test_routes import client, station  # noqa: F401


# 허용하는 `<link>` 는 이것 하나 — 이 서버가 내는 탭 아이콘 (DECISIONS §74)
LOCAL_ICON_LINK = '<link rel="icon" type="image/png" href="/img/fitsam_icon.png">'


def _page(client, path):
    return client.get(path).text.replace("\r\n", "\n")


def _screen(body, name):
    """`<main id="screenX" data-screen="x">` 하나의 마크업."""
    start = re.search(rf'<main id="\w+" data-screen="{name}"', body).start()
    return body[start:body.index("</main>", start)]


def _visible(markup):
    markup = re.sub(r"<!--.*?-->", "", markup, flags=re.S)
    return re.sub(r"<[^>]+>", " ", markup)


def _style(body):
    return re.sub(r"/\*.*?\*/", "", body[body.index("<style>"):body.index("</style>")], flags=re.S)


def _script(body):
    return body[body.index("<script>"):body.index("</script>")]


# --------------------------------------------------------------------------- #
# 문항 중 — 정답 · 짝 힌트 없음
# --------------------------------------------------------------------------- #

def test_the_screens_during_an_item_carry_no_answer_and_no_pair_hint(client):
    body = _page(client, "/join.html")
    for name in ("watch", "answer"):
        markup = _screen(body, name)
        text = _visible(markup)
        for forbidden in ("짝", "헷갈", "pair", "Pair"):
            assert forbidden not in markup, (name, forbidden)
        # "정답이 공개되기 전까지 고칠 수 있어요" 안내만 된다 — 정답 자체를 적는 자리가 없다.
        assert text.replace("정답이 공개되기", "").count("정답") == 0, name
        # 큰 글자 자리가 없다 — 글자를 적을 곳이 없다.
        assert "demoLetter" not in markup and "compare" not in markup, name
    watch = _visible(_screen(body, "watch"))
    assert not re.search(r"[A-Za-z]", watch), watch


def test_pair_hints_live_only_on_demo_reveal_and_me(client):
    body = _page(client, "/join.html")
    assert "헷갈리기 쉬운 짝" in _screen(body, "demo")
    assert "헷갈리기 쉬운 짝" in _screen(body, "reveal")
    assert "조금 더 볼 글자" in _screen(body, "me")


def test_the_hand_moving_screen_is_dark(client):
    body = _page(client, "/join.html")
    style = _style(body)
    assert "--night: #172F60;" in style
    assert 'body[data-screen="watch"]' in style and "var(--night)" in style


# --------------------------------------------------------------------------- #
# 개발자용 정보 없음
# --------------------------------------------------------------------------- #

def test_the_student_markup_shows_no_codes_or_milliseconds(client):
    body = _page(client, "/join.html")
    markup = body[body.index("<body"):body.index("<script>")]
    text = _visible(markup)
    # 브랜드 표기 FITSAM 과 "교사 PC" 만 영문 예외다 (REVIEW_QUEUE 단계 0 · 1).
    words = set(re.findall(r"[A-Za-z_]+", text)) - {"FITSAM", "PC"}
    assert not words, words
    assert not re.search(r"\d\s*ms\b", body)


def test_the_student_script_never_prints_server_text(client):
    script = _script(_page(client, "/join.html"))
    for line in script.splitlines():
        if "textContent" in line or "innerHTML" in line:
            assert "detail" not in line and ".message" not in line, line
    assert "innerHTML" not in script


# --------------------------------------------------------------------------- #
# 글꼴 · 외부 주소 · 장식
# --------------------------------------------------------------------------- #

def test_the_new_pages_use_local_fonts_and_no_external_address(client):
    for path in ("/join.html", "/index.html"):
        body = _page(client, path)
        # `<link>` 는 이 서버의 탭 아이콘 한 줄만 (§74). 외부 스타일시트 · 글꼴 링크는 여전히 없다.
        assert body.count(LOCAL_ICON_LINK) == 1, path
        assert "http://" not in body and "https://" not in body and "<script src=" not in body
        assert "<link" not in body.replace(LOCAL_ICON_LINK, ""), path
        fonts = re.findall(r'url\("(fonts/[^"]+\.woff2)"\)', body)
        assert fonts, path
        for font in fonts:
            assert client.get(f"/{font}").status_code == 200, font
        assert 'src="img/fitsam_icon.png"' in body
        style = _style(body)
        for effect in ("gradient", "box-shadow", "text-shadow", "blur", "filter:"):
            assert effect not in style, (path, effect)


def test_the_first_screen_is_the_teacher_login_and_students_go_to_join(client):
    """첫 화면 (§104 AA1 — 예전 "두 카드" 검사를 옮김). 교사 PC 에서는 교사 로그인 카드만 남고, 학습자 카드(학번 · 이름)는 없다 —
    학생은 QR · /join, 1:1 학습자는 교사 메뉴 › 개별 처방에서만. 교사 PC 가 아닌 기기가 첫 화면을 열면 /join 으로 보낸다."""
    body = _page(client, "/index.html")
    text = _visible(body)
    for said in ("수업 운영하기", "교사 비밀번호",
                 "교사는 설계하고, 학생은 보고 익히는 맞춤형 지문자 로봇손", "사용 가이드"):
        assert said in text, said
    assert 'id="teacherPassword"' in body
    assert 'id="studentNo"' not in body and "수업에 참여하기" not in text
    assert 'location.replace("/join");' in body[body.index("if (!me.teacher_pc) {"):]


# --------------------------------------------------------------------------- #
# 화면 결함 (후속 P1) — 대기 글자색, 인사, 손가락 설명, 짝 세로, 읽는 속도
# --------------------------------------------------------------------------- #

def test_the_waiting_word_is_white_on_the_blue_card(client):
    style = _style(_page(client, "/join.html"))
    rule = re.search(r"\.wait \.big \{([^}]*)\}", style).group(1)
    assert "color: #fff" in rule
    # 뒤쪽 `.big` 의 파랑보다 구체적인 선택자여야 덮이지 않는다
    assert style.index(".wait .big") < style.index("\n  .big {")


def test_the_lobby_greets_the_student_by_name(client):
    script = _script(_page(client, "/join.html"))
    assert "`${view.name}님, 반가워요!`" in script


def test_every_letter_has_a_finger_line_for_the_demo(client, station):
    script = _script(_page(client, "/join.html"))
    table = script[script.index("const FINGER_TEXT = {"):]
    table = table[:table.index("};")]
    letters = set(re.findall(r"^\s+([A-Z]): \"[^\"]+\",$", table, flags=re.M))
    assert letters == set(station.config.poses), letters ^ set(station.config.poses)
    assert "FINGER_TEXT[demo.letter]" in script
    # 가리고 맞혀 보기에서는 손가락 설명도 답이다 — 가린 쪽이 먼저 걸러져야 한다
    hidden = script.index("demo.hidden\n      ?")
    assert hidden < script.index("FINGER_TEXT[demo.letter]")
    assert re.search(r"demo\.hidden\s*\?\s*\"무슨 글자일까요\? 손을 보고 맞혀 봐요\"\s*:\s*FINGER_TEXT\[demo\.letter\]", script)


def test_pair_hints_are_listed_one_pair_per_line_and_two_lines_at_most(client):
    body = _page(client, "/join.html")
    for name, list_id in (("demo", "demoPairRow"), ("reveal", "revealPairRow")):
        assert f'class="pairList" id="{list_id}"' in _screen(body, name)
    style = _style(body)
    assert re.search(r"\.pairList \{[^}]*flex-direction: column", style)
    assert re.search(r"\.pairRow \.vs \{[^}]*-webkit-line-clamp: 2", style)


def test_the_reading_speed_shows_discrimination_large_and_word_small(client):
    body = _page(client, "/join.html")
    me = _screen(body, "me")
    assert 'id="meSpeed"' in me and 'class="statSub" id="meSpeedWord"' in me
    script = _script(body)
    assert "secondsOf(overall.discrimination)" in script
    assert "단어 ${wordSpeed}" in script


def test_my_record_lists_say_so_when_empty(client):
    """잘 읽는 글자 · 조금 더 볼 글자가 비면 제목만 남지 않고 한 줄이 나온다 (후속 R2)."""
    page = _page(client, "/join.html")
    assert 'if (!view.letters.strong.length) strong.append(make("span", "empty", "아직 없어요' in page
    assert 'if (!view.letters.weak.length) weak.append(make("span", "empty", "아직 없어요' in page


def test_every_page_has_the_local_favicon(client):
    """네 화면 모두 탭 아이콘은 이 서버의 `img/fitsam_icon.png` — 외부 주소가 아니다 (후속 R3, R10)."""
    for path in ("/index.html", "/join.html", "/station.html", "/mockhand.html", "/tv.html"):
        head = _page(client, path).split("</head>")[0]
        assert head.count(LOCAL_ICON_LINK) == 1, path
        # 아이콘 줄 말고는 `<link>` 도 외부 주소도 없다 — mockhand 는 다른 테스트가 이것을 보지 않는다
        body = _page(client, path)
        assert "<link" not in body.replace(LOCAL_ICON_LINK, ""), path
        # 외부에서 받아 오는 속성이 없다 (SVG 이름공간 문자열 · 주소 다듬기 정규식은 받아 오는 것이 아니라 제외)
        assert not re.search(r'(?:src|href)="(?:https?:)?//', body), path
    icon = client.get("/img/fitsam_icon.png")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/png"


def test_the_tv_page_has_no_answer_slot_and_reuses_the_mock_hand(client):
    """교실 TV (§77) — 정답은 정답 공개 단계에만(§89), 모의 장치면 모의 손 화면을 그대로 넣는다. 교사 화면에는 [TV 화면 열기] · [정답 가리기]."""
    tv = _page(client, "/tv.html")
    assert "letters" not in tv
    # 정답 칸은 공개 단계에만 채운다 — 다른 단계에서 쓰는 곳이 없다
    assert tv.count("payload.expected") == 2
    assert 'const answer = phase === "reveal" && payload.expected ? payload.expected : "";' in tv
    assert 'el("handFrame").src = "/mockhand.html?embed=1";' in tv
    assert 'fetch("/api/class/tv"' in tv
    assert client.get("/tv", follow_redirects=False).headers["location"] == "/tv.html"
    station = _page(client, "/station.html")
    assert "TV에는 [TV 화면] 창을 띄우세요. 디스플레이는 확장(Win + P). 이 화면에는 정답이 보입니다." in station  # §104 AA5
    assert 'id="liveHideBtn"' in station and 'room.hideAnswer ? "● ● ●" : live.item.letters' in station


def test_a_set_end_shows_the_summary_then_the_lobby_and_the_teacher_gets_next_steps(client):
    """세트 끝(§78) — 학생은 요약 → [대기실로], 교사 ④ 는 [다음 세트 만들기] [결과 보기] [수업 끝내기]."""
    join = _page(client, "/join.html")
    assert 'return state.chosenScreen === "lobby" ? "lobby" : "done";' in join
    assert 'data-go="lobby" id="doneLobbyBtn"' in join
    station = _page(client, "/station.html")
    for button in ('id="setNextBtn"', 'id="setResultBtn"', 'id="setEndBtn"'):
        assert button in station
    assert '["lobby", "set_done"].includes(live.phase)' in station


def test_the_watch_screen_shows_the_letter_number_and_the_teacher_picks_a_speed(client):
    """'손을 보세요' 에 "글자 2 / 3" (번호만), ③ 에 속도 선택 — 보통 1.6초가 기본 (§79)."""
    join = _page(client, "/join.html")
    assert 'id="watchLetter"' in join and "`글자 ${view.letter} / ${view.letter_total}`" in join
    station = _page(client, "/station.html")
    # 세그먼트(.seg3) 라 라디오 뒤 띄어쓰기가 없다 (§110)
    for markup in ('value="3000">느리게 3.0초', 'value="1600" checked>보통 1.6초', 'value="1000">빠르게 1.0초'):
        assert markup in station
    assert "hold_ms: Number(speed ? speed.value : CLASS_HOLD_DEFAULT_MS)" in station


def test_the_result_tab_starts_on_today_and_switches_to_all_records(client):
    """⑤ 결과 기본은 오늘 수업, [전체 기록] 으로 전환 (§81)."""
    station = _page(client, "/station.html")
    assert 'id="scopeToday" aria-pressed="true"' in station and 'id="scopeAll" aria-pressed="false"' in station
    assert 'scope: "today",' in station
    assert "? `/api/class/today?track=${teacher.track}${scope}`" in station


def test_the_teacher_screen_speaks_plainly_and_folds_developer_details(client):
    """교사 화면 말 다듬기 (§82). 개발 용어는 쉬운 말로, 세션 번호 · MCP 로그는 "개발자 정보" 접기 안에."""
    station = _page(client, "/station.html")
    teacher = station[station.index('<div id="teacherMode"'):station.index("<script")]
    visible = re.sub(r"<!--.*?-->", "", teacher, flags=re.S)
    mcp = visible[visible.index('<details class="card devInfo" id="devLog">'):]
    outside = visible[:visible.index('<details class="card devInfo" id="devLog">')]
    for word in ("폴백", "트랙", "또박또박", "깊이쌍", "깊이 쌍", "session_id", "LLM"):
        assert word not in outside, word
    # 이름은 §105 AB5 (접기는 그대로). 꺾쇠는 CSS(.chev) — ▸ 는 화면 글꼴에 없던 기호라 Windows 에서 다른 글꼴로 바뀌었다 (AJ)
    assert '<h2><span class="chev" aria-hidden="true"></span>AI 호출 기록 · MCP</h2>' in mcp
    assert 'if (source === "rule") return "규칙으로 만듦";' in station
    assert 'const TEACHER_BOUNDARY_LABEL = { explicit: "쉼 있음", direct: "쉼 없음" };' in station
    assert '"다음 단계 글자 쌍"' in station
    # 계획 · 세션 번호는 접힌 개발자 정보 안
    verdict = station[station.index("function renderVerdict("):]
    verdict = verdict[:verdict.index("\n}\n")]
    assert 'add(dev, "summary", null, "개발자 정보");' in verdict
    assert all("add(dev, \"code\"" in line for line in verdict.splitlines() if "session_id" in line)


def test_the_demo_view_draws_the_mock_hand_and_alternates_pairs(client):
    """② 글자 시범 — 모의 장치면 모의 손 그림, [V/W] [E/S] [D/L] 번갈아 보여주기 (§82)."""
    station = _page(client, "/station.html")
    assert 'id="demoHandFrame"' in station and 'el("demoHandFrame").src = "/mockhand.html?embed=1";' in station
    assert 'const DEMO_PAIRS = [["V", "W"], ["E", "S"], ["D", "L"]];' in station
    assert "if (await demoLetter(pair[turn % 2])) turn += 1;" in station


def test_the_lobby_says_first_class_for_a_first_timer(client):
    join = _page(client, "/join.html")
    assert 'view.first_time ? "첫 수업이에요" : "—"' in join


def test_the_tv_waits_with_a_big_qr_and_one_address_line_and_fits_one_screen(client):
    """TV 대기(수업 전 · 세트 사이) — QR 은 화면 높이의 절반 넘게, 주소는 줄바꿈 없이, 모의 손은 숨김. 스크롤 없음 (§84)."""
    tv = _page(client, "/tv.html")
    assert "html, body { margin: 0; height: 100%; overflow: hidden; }" in tv
    assert re.search(r"\.join canvas \{[^}]*width: min\(60vh, 46vw\)", tv)
    assert re.search(r"\.join \.address \{[^}]*white-space: nowrap", tv)
    assert 'const lobby = !open || phase === "lobby" || phase === "set_done";' in tv
    assert 'const hand = payload.device_mode === "mock" && !lobby;' in tv
    assert "clamp(" in tv


def test_the_navy_card_turns_into_the_set_or_class_summary(client):
    """④ 남색 카드 — 세트 끝에는 이번 세트 요약 + [다음 세트 만들기] [결과 보기] [수업 끝내기], 수업 끝에는
    "수업이 끝났습니다" + [결과 보기] [새 수업 열기]. 마지막 정답 글자는 남기지 않는다 (§85)."""
    station = _page(client, "/station.html")
    navy = station[station.index('<div class="card navy" aria-labelledby="liveItemTitle">'):]
    navy = navy[:navy.index('<div class="card" id="liveControlCard" aria-labelledby="liveControlTitle">')]
    for button in ('id="setNextBtn"', 'id="setResultBtn"', 'id="setEndBtn"', 'id="newClassBtn"'):
        assert button in navy
    render = station[station.index("function renderSetDone("):]
    render = render[:render.index("\n}\n")]
    assert 'el("liveNow").hidden = done;' in render
    assert '"수업이 끝났습니다"' in render
    end = station[station.index("async function endClass("):]
    end = end[:end.index("\n}\n")]
    # 끝낸 수업의 마지막 상태로 수업 끝 카드를 그린다 — 떼어 낼 때 넘긴다 (§85, 자리는 §105 AB7)
    assert 'detachClass(ended && ended.phase === "finished" ? ended : null);' in end
    assert "room.live = last || null;" in _station_fn(station, "detachClass")



def test_the_lobby_between_sets_shows_the_set_just_finished(client):
    """같은 수업의 다음 세트를 기다리는 대기실은 "지난 수업 판별" 대신 "방금 세트 판별" (§87)."""
    join = _page(client, "/join.html")
    lobby = join[join.index("function renderLobby("):]
    lobby = lobby[:lobby.index("\n}\n")]
    assert '"방금 세트 판별"' in lobby and '"지난 수업 판별"' in lobby
    assert 'view.phase === "set_done" && view.summary && view.summary.by_track.discrimination.answered > 0' in lobby


def test_setup_hides_the_join_address_when_no_class_is_open(client):
    """수업이 닫힌 뒤 ① 접속 주소에 교사 PC 주소(127.0.0.1)가 남지 않는다 — 수업이 없으면 숨긴다 (§88)."""
    station = _page(client, "/station.html")
    qr = station[station.index("function renderQr("):]
    qr = qr[:qr.index("\n}\n")]
    assert 'el("joinAddress").hidden = !url;' in qr
    # 처음 열 때도 교사 PC 주소로 채우지 않는다
    assert "${location.host}/join" not in station
    assert '<p class="address" id="joinAddress" hidden></p>' in station


def test_the_live_controls_follow_the_order_of_an_item(client):
    """④ 직접 조작 (§90) — 답 받는 중에는 [다음] 이 꺼지고 [보여주기] 는 "다시 보여주기", 직접 조작은 자동을 멈췄다고 알린다,
    수업이 없으면 [정답 가리기] 를 끄고 실시간 응답을 비운다."""
    station = _page(client, "/station.html")
    render = station[station.index("function renderLive("):]
    render = render[:render.index("\n}\n")]
    assert 'el("liveNext").disabled = !open || !["reveal", "ready", "paused"].includes(phase);' in render
    # §101 에서 [다시 보여주기] 를 없앴다 — 답 받는 중에는 [천천히 한 번 더] 만, [보여주기] 는 숨는다 (대상을 옮김, 지우지 않음)
    assert '"다시 보여주기"' not in render and 'el("liveAgainNote").hidden' in render
    assert 'el("livePresent").hidden = !presentable;' in render
    assert 'el("liveHideBtn").disabled = !open;' in render
    assert "if (!open) live = null;" in render
    action = station[station.index("async function classAction("):]
    action = action[:action.index("\n}\n")]
    assert 'if (result && result.auto_stopped) el("liveAutoNote").hidden = false;' in action


def test_ending_the_class_and_starting_an_empty_class_ask_first(client):
    """되돌리기 어려운 누름 앞의 확인 창 (§91) — [수업 끝내기](① · ④ 둘 다 endClass)는 세트 진행 중이면 그렇게 묻고,
    들어온 학생이 0명이면 [승인 · 이 세트로 수업하기] 가 묻는다. 취소하면 서버를 부르지 않는다. 브라우저 기본 confirm 은 쓰지 않는다."""
    station = _page(client, "/station.html")
    assert "confirm(" not in station and '<dialog id="askDialog"' in station
    end = station[station.index("async function endClass("):]
    end = end[:end.index("\n}\n")]
    assert '"진행 중인 세트를 멈추고 수업을 끝낼까요?"' in end
    assert end.index("await ask(") < end.index("/end`")
    assert "if (!sure || room.id !== id) return;" in end
    # 창은 탭 화면 밖 — 숨겨진 화면(①·③ 에서 본 ④) 안에 있으면 열려도 보이지 않는다. 모달이 아니다(비상 정지가 눌려야 한다)
    dialog_at = station.index('<dialog id="askDialog"')
    assert station.index('<div id="teacherMode" hidden>') < dialog_at < station.index('id="teacherSetupView"')
    assert "showModal" not in station
    start = station[station.index("async function startClassWithPlan("):]
    start = start[:start.index("\n}\n")]
    assert '"아직 들어온 학생이 없습니다. 그래도 시작할까요?"' in start
    assert start.index("await ask(") < start.index("/start`")
    assert 'el("classEndBtn").addEventListener("click", endClass);' in station
    assert 'el("setEndBtn").addEventListener("click", endClass);' in station


def test_an_open_class_keeps_the_teacher_on_the_class_screens(client):
    """수업이 열려 있으면 (§92) — 머리 줄 [학습자 모드로] 는 숨고 1:1 탭 버튼으로만, 새로 고침하면 세트 중 · 세트 끝은 ④ 로,
    ① 반 이름 칸은 없다(v4 §111 — 수업 이름은 고정 칩), 세트 진행 중 꺼진 [승인 · 이 세트로 수업하기] 옆에 까닭."""
    station = _page(client, "/station.html")
    assert 'body[data-mode="teacher"].classOpen #modeBtn { display: none; }' in station
    assert 'id="rxLearnerBtn"' in station
    render = station[station.index("function renderClass()"):]
    render = render[:render.index("\n}\n")]
    assert 'document.body.classList.toggle("classOpen", open);' in render
    # v4 (§111) — 반 이름 칸을 없앴다. 새로 고침해도 칸에 채울 반 이름이 없고, 수업 이름은 머리 줄 고정 칩
    assert "className" not in render and 'id="className"' not in station
    assert '<span class="classChip">지문자 읽기 수업</span>' in station
    refresh = station[station.index("async function refreshClass("):]
    refresh = refresh[:refresh.index("\n}\n")]
    assert 'if ([...SET_RUNNING, "set_done"].includes(room.live.phase)) showView("live");' in refresh
    assert "room.routeOnLoad = true;" in station[station.index("async function loadClass("):station.index("async function openClass(")]
    # 처음 붙을 때 한 번만 — 다른 곳에서 다시 켜지 않는다. 실패해도 내린다
    assert station.count("room.routeOnLoad = true") == 1
    assert "room.routeOnLoad = false;  // 첫 읽기가 실패했으면" in refresh
    # 까닭은 세트 진행 중에만 — 대기 · 세트 끝에는 버튼이 켜진다
    assert 'el("classApproveNote").hidden = !(open && live && SET_RUNNING.includes(live.phase)' in station
    assert '<span class="note" id="classApproveNote" hidden>세트가 끝나면 승인할 수 있어요</span>' in station
    assert station.index("const SET_RUNNING") < station.index("function renderClassControls(")


def test_a_demo_between_sets_returns_students_to_the_lobby(client):
    """세트 사이 시범을 본 학생은 시범이 끝나면 요약이 아니라 대기실로, 교사는 [시범 끝] · ② 를 떠나면 시범을 끝낸다 (§93)."""
    join = _page(client, "/join.html")
    assert 'if (screen === "demo" && view.phase === "set_done") state.chosenScreen = "lobby";' in join
    station = _page(client, "/station.html")
    assert 'id="demoEndBtn"' in station and 'el("demoEndBtn").addEventListener("click", endDemo);' in station
    assert 'if (ui.mode === "teacher" && ui.view.teacher === "demo" && view !== "demo") endDemo();' in station


def test_the_estop_note_clears_when_the_hand_moves_again_and_a_moved_device_is_told(client):
    """비상 정지 뒤 "멈췄습니다" 는 손이 다시 움직이면(문항 · 글자 시범) 지운다. 다른 기기로 옮긴 학생의 앞 기기는 까닭을 듣는다 (§94)."""
    station = _page(client, "/station.html")
    render = station[station.index("function renderLive("):]
    render = render[:render.index("\n}\n")]
    assert 'if (phase === "moving" && el("estopNote").textContent === "멈췄습니다") el("estopNote").textContent = "";' in render
    demo = station[station.index("async function demoLetter("):]
    demo = demo[:demo.index("\n}\n")]
    assert 'el("estopNote").textContent = ""' in demo
    assert '"기기 바꿈"' in station
    join = _page(client, "/join.html")
    assert 'STUDENT_MOVED: "다른 기기에서 참여 중이에요.' in join
    assert 'failure.code === "STUDENT_MOVED"' in join


def test_leftovers_after_a_set_or_class_are_cleared(client):
    """지난 불편 (§95) — 수업이 없으면 TV 의 QR 그림도 지운다, 세트 사이 대기실에는 "오늘은 몇 %?" 가 없다,
    ③ 으로 다시 오면 이 수업에서 마지막으로 쓴 문항 수 · 속도."""
    tv = _page(client, "/tv.html")
    assert 'el("qr").hidden = !url;' in tv
    join = _page(client, "/join.html")
    assert 'el("lobbyAsk").hidden = view.phase === "set_done";' in join
    station = _page(client, "/station.html")
    prepare = station[station.index("function prepareClassPlan("):]
    prepare = prepare[:prepare.index("\n}\n")]
    # v4 (§111) — 반 이름은 받지 않아(모두 "수업") 이름으로는 가르지 않는다. 수업 번호가 같아야 쓴다
    assert "saved.classId === room.id" in prepare and "className" not in prepare
    start = station[station.index("async function startClassWithPlan("):]
    start = start[:start.index("\n}\n")]
    assert "saveLastSet({" in start and 'item.track === "discrimination"' in start
    # 새로 고침해도 남는다 — 탭 저장소
    assert 'sessionStorage.setItem(LAST_SET_KEY' in station



def test_the_class_end_summary_counts_a_cut_set(client):
    """수업 끝 요약은 도중에 끝낸 세트도 세고 그렇다고 적는다 (§96)."""
    station = _page(client, "/station.html")
    assert "const sets = (live.sets_done || 0) + (live.cut_set ? 1 : 0);" in station
    assert '"(마지막 세트는 중간에 끝냄)"' in station


def test_the_lobby_head_count_follows_every_student_event(client):
    """대기실 "함께하는 친구 N명" — 학생 화면은 학생 채널 이벤트(참여 인원 포함)마다 다시 읽어 인원을 그린다 (Y2)."""
    join = _page(client, "/join.html")
    assert "socket.onmessage = () => refresh();" in join
    assert 'el("lobbyCount").textContent = `함께하는 친구 ${Math.max(0, view.students - 1)}명`;' in join


def test_the_confirm_shades_the_page_and_a_tab_change_cancels_it(client):
    """확인 창 (§99) — 열린 동안 배경을 어둡게 깔아 다른 곳은 누를 수 없고 [비상 정지] 만 살린다. 잘못된 순서 — 창이 열린 채 탭을
    바꾸면 취소로 닫는다(다른 화면을 가리지 않게)."""
    station = _page(client, "/station.html")
    assert '<div id="askShade" hidden></div>' in station
    assert "#askShade { position: fixed; inset: 0; z-index: 40;" in station
    assert "body.asking .tabs .navItem, body.asking .modeSwitch { pointer-events: none;" in station
    ask = station[station.index("function ask(text, okLabel) {"):]
    ask = ask[:ask.index("\n}\n")]
    assert 'el("askShade").hidden = false;' in ask and 'el("askShade").hidden = true;' in ask
    assert "showModal" not in station  # 브라우저 모달은 [비상 정지] 까지 막는다 (§91)
    view = station[station.index("function showView(view, options) {"):]
    view = view[:view.index("\n}\n")]
    assert 'if (ui.view[ui.mode] !== view && el("askDialog").open) el("askDialog").close("cancel");' in view


def test_a_pending_plan_gets_a_bar_at_the_bottom_with_its_decision(client):
    """③ 승인 고정 바 (§99) — 계획이 승인 대기일 때만, "문항 n개 · 검증 m/10 · 경고 k" 과 [승인](수업이면 수업하기) · [거부].
    셈은 아래 검증 칸과 같은 함수(`checkSummary`)로 한다 (§104 B4 — 예전 "검증 통과 m/10" 은 아래 칸과 기준이 달랐다).
    잘못된 순서 — 승인 · 거부 뒤 · 다른 탭에서는 바가 없다."""
    station = _page(client, "/station.html")
    assert 'id="planBar" role="region"' in station and 'id="planBarApprove"' in station and 'id="planBarReject"' in station
    bar = station[station.index("function renderPlanBar() {"):]
    bar = bar[:bar.index("\n}\n")]
    assert 'ui.view.teacher === "plan" && Boolean(plan) && plan.status === "pending"' in bar
    assert "checkSummary(plan.findings || [])" in bar
    assert 'const target = room.id ? el("classApproveBtn") : el("approveBtn");' in bar
    summary = station[station.index("function checkSummary(findings) {"):]
    summary = summary[:summary.index("\n}\n")]
    assert "PLAN_TEN_CHECKS.length" in summary and station.count('"recent_duplicate", "estimated_seconds",\n];') == 1
    findings = station[station.index("function renderFindings(entries) {"):]
    findings = findings[:findings.index("\n}\n")]
    assert findings.count("checkSummary(entries)") == 3  # 아래 검증 칸의 세 문장 모두 같은 셈
    verdict = station[station.index("function renderVerdict(plan) {"):]
    assert "renderPlanBar();" in verdict[:verdict.index("\n}\n")]


def test_a_wrong_answer_says_how_many_letters_were_off(client):
    """학생 정답 공개(오답) 제목 (§100) — 같은 길이에서 한 글자만 다르면 "아깝다! 한 글자가 달랐어요", 여럿이면 "n글자가 달랐어요".
    잘못된 경우 — 글자 수가 다르거나 순서만 바뀐 답은 "아쉬워요" 그대로. 함수를 node 로 실제로 돌린다."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node 가 없어 학생 화면 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    join = _page(client, "/join.html")
    start = join.index("function wrongTitle(answer, expected) {")
    body = join[start:join.index("\n}\n", start) + 2]
    cases = [["VWB", "VWL"], ["BVW", "VWL"], ["VW", "VWL"], ["WVL", "VWL"], ["", "VWL"]]
    script = body + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(([a, e]) => wrongTitle(a, e))));"
    result = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        "아깝다! 한 글자가 달랐어요", "3글자가 달랐어요", "아쉬워요", "아쉬워요", "아쉬워요",
    ]


def test_an_empty_request_still_makes_a_plan_and_a_dim_pair_button_says_why(client):
    """③ 1:1 에서 요청 칸이 비면 기본 요청 문장으로 만든다(아무 반응 없이 멈추지 않게), 이름이 비면 칸 옆에 적는다.
    ④ [두 글자 비교 시범] 이 꺼져 있으면 까닭 한 줄 (§100)."""
    station = _page(client, "/station.html")
    create = station[station.index("async function createPlan() {"):]
    create = create[:create.index("\n}\n")]
    assert 'el("planNote").textContent = "요청을 입력하세요."' not in create
    assert "request = room.id ? CLASS_REQUEST_EXAMPLE : RX_REQUEST_EXAMPLE;" in create
    assert 'el("planLearnerNote").hidden = Boolean(learner);' in create
    assert 'id="planLearnerNote" hidden>학습자 이름을 적어 주세요<' in station
    assert 'id="livePairNote" hidden>정답 공개 뒤 틀린 답이 나오면 켜져요<' in station
    assert 'el("livePairNote").hidden = !open || !el("livePair").disabled;' in station


def test_overlapping_buttons_are_trimmed(client):
    """겹치는 버튼 정리 (§101). ④ [손 멈추기] → [잠깐 멈추기] + 한 줄 설명, 머리 줄 [비상 정지] 는 그대로. [보여주기] 는 자동이 꺼진 준비 ·
    멈춤 뒤에만 — 잘못된 순서(답 받는 중 · 자동 진행 중 준비)에는 숨는다. 교사 머리 줄에 [학습자 모드로] 없음(1:1 탭 버튼만).
    ① [모의 손 화면 열기] 는 기술 정보 안. ⑤ [다음 세트 요청 문장 만들기] 는 숨김(자리 · 코드는 남김)."""
    station = _page(client, "/station.html")
    assert 'id="liveStop" disabled>잠깐 멈추기<kbd>Esc</kbd></button>' in station and ">손 멈추기<" not in station
    assert 'id="liveStopNote">[잠깐 멈추기] — 학생 화면에 "잠깐 멈췄어요" 가 뜹니다. [보여주기] 로 그 문항을 이어서 합니다.<' in station
    assert 'id="estopBtn">비상 정지</button>' in station
    render = station[station.index("function renderLive("):]
    render = render[:render.index("\n}\n")]
    # 정답 공개까지 끝난 문항에서 멈췄으면 [보여주기] 대신 [다음 문항 →] (§104 B1 — 멈춤 조건을 좁힘)
    assert 'const presentable = open && live && ((phase === "ready" && !live.auto) || (phase === "paused" && !revealedPause));' in render
    assert 'const revealedPause = Boolean(open && live && phase === "paused" && live.result);' in render
    assert 'body[data-mode="teacher"] .modeSwitch { display: none; }' in station
    assert 'id="rxLearnerBtn" type="button">학습자 모드로</button>' in station
    raw = station[station.index("<summary>기술 정보 — 전기팀·개발자용</summary>"):]
    raw = raw[:raw.index("</details>")]
    assert 'id="mockhandBtn"' in raw
    assert 'id="nextPrepDraft" type="button" disabled hidden>' in station



def test_the_tv_has_a_full_screen_button_dimmed_during_a_set(client):
    """TV [전체 화면] (§102) — 누르면 전체 화면, 다시 누르면 해제(Esc 는 브라우저가). 수업 중(대기 · 세트 사이가 아닐 때)에는 흐리게."""
    tv = _page(client, "/tv.html")
    assert '<button type="button" id="fullBtn">전체 화면</button>' in tv
    assert "if (document.fullscreenElement) Promise.resolve(document.exitFullscreen()).catch(fail);" in tv
    assert "else Promise.resolve(document.documentElement.requestFullscreen()).catch(fail);" in tv
    assert 'body:not([data-phase="none"]):not([data-phase="lobby"]):not([data-phase="set_done"]) #fullBtn { opacity: 0.25; }' in tv


def test_live_shortcuts_press_the_real_buttons_only_when_they_apply(client):
    """④ 단축키 (§102) — Space 는 답 받는 중이면 [정답 공개], 정답 공개면 [다음 문항], R 은 [천천히 한 번 더], Esc 는 [잠깐 멈추기].
    잘못된 순서 · 자리 — 손 움직이는 중 Space, 꺼진 버튼, 입력 칸에 커서, 확인 창이 떠 있을 때, ④ 가 아닐 때는 아무것도 누르지 않는다.
    함수를 node 로 실제로 돌린다(화면 요소는 흉내)."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node 가 없어 단축키 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    station = _page(client, "/station.html")
    # 단축키는 버튼 안 <kbd> 칩으로 (§108 AE3 — 따로 있던 "단축키: …" 문단 `liveKeys` 를 지웠다)
    for chip in ('id="liveReplay" disabled>천천히 한 번 더<kbd>R</kbd></button>',
                 'id="liveReveal" disabled>정답 공개<kbd id="liveRevealKey">Space</kbd></button>',
                 'id="liveStop" disabled>잠깐 멈추기<kbd>Esc</kbd></button>',
                 'id="liveNext" disabled>다음 문항 →<kbd id="liveNextKey" hidden>Space</kbd></button>'):
        assert chip in station, chip
    assert 'id="liveKeys"' not in station and "단축키: Space" not in station
    render = _station_fn(station, "renderLive")
    assert 'el("liveRevealKey").hidden = phase === "reveal";' in render
    assert 'el("liveNextKey").hidden = phase !== "reveal";' in render
    assert 'document.addEventListener("keydown", liveShortcut);' in station
    start = station.index("function liveShortcut(event) {")
    body = station[start:station.index("\n}\n", start) + 2]
    harness = """
const pressed = [];
const buttons = {};
for (const id of ["liveReveal", "liveNext", "liveReplay", "liveStop"]) {
  buttons[id] = { id, disabled: false, hidden: false, click() { pressed.push(id); } };
}
buttons.askDialog = { open: false };
const el = (id) => buttons[id];
const ui = { mode: "teacher", view: { teacher: "live" } };
const room = { id: 1, live: { phase: "answering" } };
function key(k, extra = {}) {
  const event = { key: k, target: { tagName: "BODY" }, preventDefault() {}, ...extra };
  liveShortcut(event);
}
const out = [];
function step(label, fn) { pressed.length = 0; fn(); out.push([label, pressed.slice()]); }
step("space answering", () => { room.live.phase = "answering"; key(" "); });
step("space reveal", () => { room.live.phase = "reveal"; key(" "); });
step("space moving", () => { room.live.phase = "moving"; key(" "); });
step("r", () => { key("r"); });
step("esc", () => { key("Escape"); });
step("disabled", () => { room.live.phase = "reveal"; buttons.liveNext.disabled = true; key(" "); buttons.liveNext.disabled = false; });
step("in input", () => { room.live.phase = "answering"; key(" ", { target: { tagName: "INPUT" } }); });
step("dialog open", () => { buttons.askDialog.open = true; key("Escape"); buttons.askDialog.open = false; });
step("other tab", () => { ui.view.teacher = "plan"; key(" "); ui.view.teacher = "live"; });
step("no class", () => { room.id = null; key("r"); room.id = 1; });
step("held key", () => { key("r", { repeat: true }); });
step("hangul r", () => { key("ㄱ", { code: "KeyR" }); });
step("space on estop", () => { room.live.phase = "answering"; key(" ", { target: { tagName: "BUTTON", id: "estopBtn" } }); });
step("space on reveal", () => { room.live.phase = "answering"; key(" ", { target: { tagName: "BUTTON", id: "liveReveal" } }); });
console.log(JSON.stringify(out));
"""
    result = subprocess.run([node, "-e", body + harness], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert dict(json.loads(result.stdout)) == {
        "space answering": ["liveReveal"], "space reveal": ["liveNext"], "space moving": [],
        "r": ["liveReplay"], "esc": ["liveStop"], "disabled": [], "in input": [], "dialog open": [],
        "other tab": [], "no class": [], "held key": [], "hangul r": ["liveReplay"],
        "space on estop": [], "space on reveal": ["liveReveal"],
    }


def test_a_refused_drive_is_shown_on_the_live_screen(client):
    """손을 보여 주지 못했을 때(예: [잠깐 멈추기] 직후 [보여주기] — 안전 게이트의 최소 간격) 서버의 교사 채널 오류를 ④ 에 적는다 (§103).
    예전에는 단계만 멈춤으로 돌아가고 아무 말이 없었다."""
    station = _page(client, "/station.html")
    attach = station[station.index("function attachClass(id) {"):]
    attach = attach[:attach.index("\n}\n")]
    assert 'if (event && event.type === "error") {' in attach
    assert "손을 보여 주지 못했습니다 (${event.code}). 잠시 뒤 [보여주기] 를 다시 누르세요." in attach


# --------------------------------------------------------------------------- #
# 교사 화면 한 흐름 — 숫자 탭 대신 단계 · 메뉴 (DECISIONS §104, AA1~AA6 · B1~B5)
# --------------------------------------------------------------------------- #

def _station_fn(station, name):
    start = station.index(f"function {name}(")
    return station[start:station.index("\n}\n", start) + 2]


def test_the_teacher_header_has_no_numbered_tabs_only_status_tv_menu_and_stop(client):
    """머리 줄 (AA2 · AA3) — 로고 · 반 상태 · [TV 화면] · [메뉴 ▾] · [비상 정지]. 숫자 탭(1. ~ 5.)은 없고, 단계 표시는 버튼이 아니다."""
    station = _page(client, "/station.html")
    nav = station[station.index('<div class="navGroup" id="teacherNav"'):station.index('<div class="modeSwitch">')]
    for gone in ("1. 수업 준비", "2. 글자 시범", "3. 문제 세트", "4. 수업 진행", "5. 결과", 'class="navItem"', "data-view="):
        assert gone not in nav, gone
    for kept in ('id="classStatus"', 'id="tvBtn"', 'id="menuBtn"', 'id="estopBtn">비상 정지</button>'):
        assert kept in nav, kept
    assert nav.index('id="classStatus"') < nav.index('id="tvBtn"') < nav.index('id="menuBtn"') < nav.index('id="estopBtn"')
    menu = nav[nav.index('id="teacherMenu"'):nav.index("</ul>")]
    assert [m for m in ("history", "rx", "tech", "guide") if f'data-menu="{m}"' in menu] == ["history", "rx", "tech", "guide"]
    for said in ("지난 기록 (전체 결과)", "개별 처방 (1:1)", "로봇손 상태 · 기술 정보", "사용 가이드", "수업을 끝낸 뒤에 할 수 있어요"):
        assert said in menu, said
    steps = station[station.index('<ol class="flowSteps" id="flowSteps"'):]
    steps = steps[:steps.index("</ol>")]
    assert "<button" not in steps and [s for s in ("수업 준비", "수업 진행", "결과") if s in steps] == ["수업 준비", "수업 진행", "결과"]
    # 수업이 열려 있으면 개별 처방은 흐리게 + 까닭
    controls = _station_fn(station, "renderClassControls")
    assert 'el("menuRx").disabled = open;' in controls and 'el("menuRxNote").hidden = !open;' in controls
    assert "if (room.id) return;" in _station_fn(station, "menuAction")


def test_the_body_follows_the_class_and_panels_return_to_it(client):
    """본문은 수업 상태가 고른다 (AA2) — 수업 준비(수업 열기 · 학생 받기)와 수업 진행(세트 · 세트 끝 · 수업 끝). 글자 시범 · 문제 세트 ·
    결과 · 메뉴 화면은 패널이고 [수업으로 돌아가기] 로 닫는다. 잘못된 순서 — 패널을 보는 중에는 수업이 바뀌어도 끌려가지 않는다."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node 가 없어 단계 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    station = _page(client, "/station.html")
    assert 'const STAGE_VIEWS = ["setup", "live"];' in station
    render = _station_fn(station, "renderClass")
    assert ('if (ui.mode === "teacher" && STAGE_VIEWS.includes(ui.view.teacher) && ui.view.teacher !== stageView()) '
            "showView(stageView());") in render
    assert 'el("classOpenCard").hidden = open;' in render and 'el("lobbyCard").hidden = !open;' in render
    view = _station_fn(station, "showView")
    assert 'show("backRow", !STAGE_VIEWS.includes(view));' in view
    # 운영 안내 접힌 카드(AA4)는 사용 가이드 화면으로 옮겼다 — 수업 준비 아래에는 링크 한 줄 (§108 AE5)
    assert 'show("ops"' not in view and "opsCard" not in station
    setup = station[station.index('<div class="tstage" id="teacherSetupView" hidden>'):]
    setup = setup[:setup.index("<!-- 메뉴 › 로봇손 상태")]
    assert '<p class="guideLink"><a href="#guide" id="guideLink">사용 가이드 열기</a></p>' in setup
    assert 'el("guideLink").addEventListener("click", (event) => { event.preventDefault(); openGuide(); });' in station
    harness = (
        "const SET_RUNNING = " + json.dumps(["ready", "moving", "answering", "reveal", "paused"]) + ";\n"
        + _station_fn(station, "stageView")
        + """
const room = { live: null };
const out = {};
for (const phase of [null, "lobby", "ready", "moving", "answering", "reveal", "paused", "set_done", "finished"]) {
  room.live = phase ? { phase } : null;
  out[String(phase)] = stageView();
}
console.log(JSON.stringify(out));
""")
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "null": "setup", "lobby": "setup", "ready": "live", "moving": "live", "answering": "live",
        "reveal": "live", "paused": "live", "set_done": "live", "finished": "live",
    }


def test_the_lobby_and_end_cards_carry_the_next_steps(client):
    """학생 받기 · 세트 끝 · 수업 끝의 버튼 (AA2 · AA5 · AA6) — 학생 받기 [글자 시범] [문제 세트 만들기], 수업을 열면 TV 안내 한 줄,
    세트 끝 [글자 시범] [다음 세트 만들기] [결과 보기] [수업 끝내기], 수업 끝 [결과 자세히] [새 수업 열기].
    [다음 무리 받기] 는 없다 — 부스 기능을 지웠다(§108). 수업은 언제나 [수업 끝내기] → [새 수업 열기]."""
    station = _page(client, "/station.html")
    lobby = station[station.index('id="lobbyCard"'):]
    lobby = lobby[:lobby.index('id="classOpenNote"')]
    for said in ('id="lobbyDemoBtn">글자 시범<', 'id="classStartBtn" type="button" disabled>문제 세트 만들기 →<',
                 "TV에는 [TV 화면] 창을 띄우세요. 디스플레이는 확장(Win + P). 이 화면에는 정답이 보입니다."):
        assert said in lobby, said
    navy = station[station.index('<div id="setDone" hidden>'):]
    navy = navy[:navy.index('<div class="card" id="liveControlCard" aria-labelledby="liveControlTitle">')]
    for button in ("setDemoBtn", "setNextBtn", "setResultBtn", "setEndBtn", "newClassBtn"):
        assert f'id="{button}"' in navy, button
    for gone in ("nextGroupBtn", "nextGroupRow", "isBoothClass", "BOOTH_CLASS_KEY", "다음 무리", "부스"):
        assert gone not in station, gone
    done = _station_fn(station, "renderSetDone")
    assert 'el("setDemoBtn").hidden = !setDone;' in done
    assert 'el("setResultBtn").textContent = ended ? "결과 자세히" : "결과 보기";' in done
    # [수업 끝내기] 는 언제나 한 번 묻는다 — 묻기를 건너뛰는 길([다음 무리 받기] 의 asked)이 없어졌다 (§108)
    assert "const sure = await ask(" in _station_fn(station, "endClass")
    # 세트 도중에 끝내는 길은 ④ 직접 조작 아래 (숫자 탭 ① 이 없어져서)
    assert 'el("liveEndRow").hidden = !(open && SET_RUNNING.includes(phase));' in _station_fn(station, "renderLive")


def test_a_revealed_item_stopped_by_estop_offers_next_and_teacher_words(client):
    """B1 — 정답 공개 뒤 [비상 정지] 로 멈추면 [보여주기] 는 숨고 [다음 문항 →] 이 켜진다. 거부되면 서버 원문 대신 교사 말(코드는 괄호)."""
    station = _page(client, "/station.html")
    render = _station_fn(station, "renderLive")
    assert 'el("liveNext").disabled = !open || !["reveal", "ready", "paused"].includes(phase);' in render
    action = _station_fn(station, "classAction")
    assert "el(\"liveError\").textContent = classActionFailure(name, error);" in action
    assert "error.message" not in action
    failure = _station_fn(station, "classActionFailure")
    assert "error.message" not in failure and "error.detail" not in failure
    assert "이 문항은 정답을 이미 공개했어요. [다음 문항 →] 으로 넘어가세요." in failure


def test_the_confirm_keeps_focus_inside_and_carries_an_estop(client):
    """B5 — 확인 창이 떠 있으면 Tab 은 창 안([확인] [취소] [비상 정지])에서만 돌고, Esc 는 취소. 창 안의 [비상 정지] 는 손을 멈추고 묻던 것을 취소한다.
    머리 줄 [비상 정지] 는 그대로 마우스로 눌린다(§91 — 모달이 아니다)."""
    station = _page(client, "/station.html")
    dialog = station[station.index('<dialog id="askDialog"'):station.index("</dialog>")]
    assert 'id="askStop">비상 정지</button>' in dialog
    ask = _station_fn(station, "ask")
    assert 'if (event.key !== "Tab") return;' in ask
    assert 'const stops = [el("askOk"), el("askCancel"), el("askStop")];' in ask
    assert 'if (event.key === "Escape") { event.preventDefault(); dialog.close("cancel"); return; }' in ask
    assert "showModal" not in station
    stop = station[station.index('el("askStop").addEventListener("click"'):]
    stop = stop[:stop.index("\n});\n")]
    assert 'el("askDialog").close("cancel");' in stop and "emergencyStop();" in stop


def test_the_plan_bar_and_the_findings_count_the_same_way(client):
    """B4 — 고정 바 "검증 m/10 · 경고 k" 와 아래 검증 칸이 같은 셈이다. 접힌 예상 시간 경고만 있으면 둘 다 10/10(경고 없음) —
    예전에는 바만 9/10 이었다. 함수를 node 로 돌린다."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node 가 없어 검증 셈 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    station = _page(client, "/station.html")
    internal = station[station.index("const INTERNAL_CHECKS = "):]
    internal = internal[:internal.index(";\n") + 2]
    ten = station[station.index("const PLAN_TEN_CHECKS = ["):]
    ten = ten[:ten.index("];\n") + 3]
    cases = [
        [],
        [{"check": "estimated_seconds", "action": "warning"}],
        [{"check": "weak_pairs_covered", "action": "warning"}],
        [{"check": "hold_ms_range", "action": "clamped"}, {"check": "hold_ms_range", "action": "clamped"},
         {"check": "recent_duplicate", "action": "warning"}],
        [{"check": "letters_in_poses", "action": "removed"}],
    ]
    script = internal + ten + _station_fn(station, "checkSummary") + \
        f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(checkSummary)));"
    result = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        "검증 10/10", "검증 10/10", "검증 10/10 · 경고 1", "검증 9/10 · 경고 1", "검증 9/10",
    ]


def test_the_tv_takes_class_events_at_once_but_draws_only_the_tv_payload(client):
    """B2 — TV 는 수업 소켓 이벤트를 받자마자 `/api/class/tv` 를 다시 읽는다(1초 읽기는 그대로 남는다). 이벤트 내용으로는 그리지 않는다 —
    화면에 나오는 칸은 늘 서버가 TV 용으로 고른 것이다(정답은 공개 단계에만, §89)."""
    tv = _page(client, "/tv.html")
    follow = tv[tv.index("async function follow(open) {"):]
    follow = follow[:follow.index("\n}\n")]
    assert 'fetch("/api/class/current"' in follow and "/ws/class/${id}" in follow
    handler = follow[follow.index("socket.onmessage = (message) => {"):]
    handler = handler[:handler.index("\n    };")]
    assert "poll();" in handler and "render(" not in handler and "textContent" not in handler
    assert "follow(Boolean(payload.open));" in tv and "setInterval(poll, POLL_MS);" in tv


def test_every_id_on_the_station_page_is_unique(client):
    """한 화면에 두 모드가 있다 — 같은 id 가 둘이면 `el()` 이 앞의 것을 잡아 버튼이 말없이 먹통이 된다
    (§104 직접 확인에서 [수업으로 돌아가기] 가 학습자 [한 글자 지우기] 와 id 가 겹쳐 눌리지 않았다)."""
    station = _page(client, "/station.html")
    markup = station[:station.index("<script>")]
    ids = re.findall(r'\sid="([^"]+)"', markup)
    assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})


def test_the_flow_line_is_plain_text_and_hides_on_menu_screens(client):
    """AB1 (§105) — 단계 표시는 번호 · 버튼 모양 없는 한 줄 글자, 지금 단계만 굵게. 메뉴 화면 넷과 1:1 에서 연 문제 세트에서는 숨긴다."""
    station = _page(client, "/station.html")
    css = station[:station.index("</style>")]
    rules = "\n".join(line for line in css.splitlines() if ".flowSteps" in line)
    for gone in ("counter", "border-radius", "background"):
        assert gone not in rules, gone
    assert '#teacherMode .flowSteps li + li::before { content: "›";' in rules
    assert "font-weight: 800" in rules
    view = _station_fn(station, "showView")
    assert ('show("flowSteps", !(ui.fromMenu || ["rx", "tech", "guide"].includes(view) || '
            '(view === "plan" && ui.planFrom === "rx")));') in view
    assert 'if (ui.mode === "teacher") ui.fromMenu = Boolean(options && options.menu);' in view
    menu = _station_fn(station, "menuAction")
    for opened in ('showView("confusion", { menu: true });', 'showView("rx", { menu: true });', 'showView("tech", { menu: true });'):
        assert opened in menu, opened
    assert 'showView("guide", { menu: true });' in _station_fn(station, "openGuide")


def test_finished_sets_show_only_the_summary_and_the_bar_hides_duplicate_buttons(client):
    """AB2 · AB3 (§105) — 세트 끝 · 수업 끝에는 조작 카드 · 실시간 응답을 숨긴다. 고정 바가 떠 있으면 본문 [승인] [거부] 를 숨긴다
    (고정 바는 숨은 진짜 버튼을 누른다 — 규칙은 한 곳, §99)."""
    station = _page(client, "/station.html")
    live = _station_fn(station, "renderLive")
    assert 'const over = ["set_done", "finished"].includes(phase);' in live
    for card in ("liveAutoCard", "liveControlCard", "liveAnswersCol"):
        assert f'el("{card}").hidden = over;' in live, card
    assert '<section id="liveAnswersCol">' in station
    bar = _station_fn(station, "renderPlanBar")
    assert bar.index('el("planActions").classList.toggle("barred", on);') < bar.index("if (!on) return;")
    assert "#teacherMode #planActions.barred > button { display: none; }" in station
    assert ('el("planBarApprove").addEventListener("click", () => (room.id ? el("classApproveBtn") : el("approveBtn")).click());'
            in station)


def test_the_ai_call_log_sits_folded_under_the_plan_and_in_tech(client):
    """AB5 (§105 · §48) — AI 호출 기록은 한 패널(#logPanel)이 문제 세트 아래와 기술 정보를 옮겨 다닌다. 기본은 접힘."""
    station = _page(client, "/station.html")
    plan = station[station.index('<div class="tsingle" id="teacherPlanView" hidden>'):]
    plan = plan[:plan.index("<!-- 4. 수업 진행")]
    assert '<div id="planLogSlot"></div>' in plan
    assert station.count('id="logPanel"') == 1
    assert '<details class="card devInfo" id="devLog">' in station  # open 없음 — 접힌 채
    view = _station_fn(station, "showView")
    assert 'if (view === "plan") el("planLogSlot").appendChild(el("logPanel"));' in view
    assert 'if (view === "tech") el("teacherTechView").appendChild(el("logPanel"));' in view
    assert 'el("logCount").classList.toggle("hasBlocked", Boolean(teacher.blocked));' in station


def test_class_failures_speak_teacher_words_with_the_raw_text_folded(client):
    """AB6 (§105) — 수업 열기 · 비상 정지 · 수업 상태 읽기 실패는 화면 위쪽 한 줄 교사 말, 서버 원문은 접힌 개발자 정보 안.
    상태 읽기 실패는 머리 안이라 세트 진행 중에도 보이고, 다시 읽히면 지워진다."""
    station = _page(client, "/station.html")
    head = station[station.index('<div class="theader">'):station.index('id="flowSteps"')]
    assert 'id="teacherAlert" role="alert" hidden' in head
    assert '<details class="alertRaw"><summary>개발자 정보</summary><p class="rawline" id="teacherAlertRaw"></p></details>' in head
    script = station[station.index("<script>"):]
    assert "error.message" not in "\n".join(l for l in script.splitlines() if "classOpenNote" in l or "estopNote" in l)
    assert 'teacherAlert("open", ' in _station_fn(station, "openClass")
    assert 'teacherAlert("estop", ' in _station_fn(station, "emergencyStop")
    refresh = _station_fn(station, "refreshClass")
    assert refresh.index('teacherAlert("refresh", ') < refresh.index('clearTeacherAlert("refresh");')
    alert = _station_fn(station, "teacherAlert")
    assert 'el("teacherAlertRaw").textContent = error ? `${error.code || "오류"} — ${error.message || ""}` : "";' in alert


def test_ending_a_class_draws_the_end_card_without_a_setup_flash(client):
    """AB7 (§105) — 끝난 수업에서 떨어질 때 마지막 상태를 바로 넘겨 한 번만 그린다(빈 상태로 그리면 수업 준비로 깜박인다)."""
    station = _page(client, "/station.html")
    detach = _station_fn(station, "detachClass")
    assert detach.index("room.live = last || null;") < detach.index("renderClass();")
    assert 'detachClass(ended && ended.phase === "finished" ? ended : null);' in _station_fn(station, "endClass")
    assert "detachClass(room.live);" in _station_fn(station, "refreshClass")



def test_a_class_gone_from_the_server_stops_the_retry(client):
    """§105 리뷰 — 서버를 다시 켜 수업이 없으면(CLASS_NOT_FOUND) 3초 재시도를 멈추고 떨어진다. 떨어진 뒤 온 지난 수업의 실패는 버린다."""
    station = _page(client, "/station.html")
    refresh = _station_fn(station, "refreshClass")
    assert refresh.index("const id = room.id;") < refresh.index("await teacherCall(")
    assert refresh.index("if (room.id !== id) return;") < refresh.index('if (error.code === "CLASS_NOT_FOUND") {')
    assert refresh.index('if (error.code === "CLASS_NOT_FOUND") {') < refresh.index("room.retry = setTimeout(")
    assert 'teacherAlert("demo", ' in _station_fn(station, "endDemo")


def test_panel_failures_speak_teacher_words_with_the_raw_text_folded(client):
    """§106 — 결과 · 학생 상세 · 문제 세트 · 글자 목록 · 시범 글자 실패는 그 칸에 교사 말 한 줄, 서버 원문은 접힌 "개발자 정보" 안.
    교사 스크립트에서 서버 원문을 칸 글자로 바로 쓰는 곳이 없다(접기 안 · 로봇손 상태 원값 표만 예외)."""
    station = _page(client, "/station.html")
    failure = _station_fn(station, "showFailure")
    assert 'add(dev, "summary", null, "개발자 정보");' in failure
    assert 'add(dev, "p", "rawline", `${error.code || "오류"} — ${error.message || ""}`);' in failure
    script = station[station.index("<script>"):]
    raw = [line.strip() for line in script.splitlines() if "error.message" in line]
    assert sorted(raw) == sorted([
        'add(raw, "dd", null, error.message);',  # 로봇손 상태 — 접힌 원래 값 표 (§59)
        'add(dev, "p", "rawline", `${error.code || "오류"} — ${error.message || ""}`);',
        'el("teacherAlertRaw").textContent = error ? `${error.code || "오류"} — ${error.message || ""}` : "";',
        'el("planHintCode").textContent = hint ? error.message : "";',
    ]), raw
    assert '<details class="alertRaw" id="planHintRaw" hidden><summary>개발자 정보</summary><p class="rawline" id="planHintCode"></p></details>' in station
    for called in ('showFailure("statsError", ', 'showFailure("studentsError", ', 'showFailure("planError", ',
                   'showFailure("demoKeysError", ', 'showFailure("demoError", '):
        assert called in script, called


def test_the_ended_class_is_titled_class_over(client):
    """§106 — 수업이 끝난 단계의 수업 진행 화면 제목은 "수업 끝". 수업 상태가 바뀔 때도 다시 그린다."""
    station = _page(client, "/station.html")
    assert 'ended: ["수업 끝", ' in station
    head = _station_fn(station, "renderHead")
    # §108 AE5 — 세트 끝 · 학생 받기 lede 가 더해져 키를 고르는 식으로 바뀌었다(끝난 수업 → "수업 끝" 은 그대로, 동작은 lede 테스트가 node 로 확인)
    assert 'const key = view === "live" && phase === "finished" ? "ended"' in head
    assert "renderHead();" in _station_fn(station, "showView")
    assert '{ renderFlow(); renderHead(); }' in _station_fn(station, "renderClass")



# --------------------------------------------------------------------------- #
# 다시 연결 · 수업 찾기 (DECISIONS §107)
# --------------------------------------------------------------------------- #

def _join_fn(join, name):
    start = join.index(f"function {name}(")
    return join[start:join.index("\n}\n", start) + 2]


def _run_node(script):
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node 가 없어 화면 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    result = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_the_student_socket_reconnects_with_growing_gaps_and_checks_me_every_15_seconds(client):
    """§107 — 소켓이 닫히면 1 · 2 · 4 … 30초 간격으로 다시 연다(열리면 1초로 되돌림). connect() 를 다시 불러도
    폴링은 하나다. 소켓이 있어도 15초마다 /me 를 한 번 읽는다. 화면을 다시 켜면 바로 읽는다.
    잘못된 경우 — 참여가 풀렸거나 수업이 끝났으면 다시 열지 않는다. 함수를 node 로 실제로 돌린다."""
    import json

    join = _page(client, "/join.html")
    for const in ("const CHECK_MS = 15000;", "const RECONNECT_FIRST_MS = 1000;", "const RECONNECT_MAX_MS = 30000;"):
        assert const in join, const
    start = join.index('document.addEventListener("visibilitychange"')
    visibility = join[start:join.index("\n});\n", start) + 5]
    body = "\n".join(_join_fn(join, name) for name in ("connect", "pollMe", "scheduleReconnect"))
    harness = """
const POLL_MS = 4000, CHECK_MS = 15000, RECONNECT_FIRST_MS = 1000, RECONNECT_MAX_MS = 30000;
const state = { classId: 7, token: "t", view: null, socket: null, poll: null, reconnect: null, retryMs: 1000, checkedAt: 0 };
const location = { protocol: "http:", host: "pc:8000" };
const sockets = [];
class WebSocket { constructor(url) { this.url = url; this.closed = false; sockets.push(this); } close() { this.closed = true; } }
let intervals = 0; const timeouts = []; let refreshes = 0; let visible = null;
function setInterval(work, ms) { intervals += 1; return intervals; }
function setTimeout(work, ms) { timeouts.push({ work, ms }); return timeouts.length; }
function clearTimeout() {}
function refresh() { refreshes += 1; state.checkedAt = Date.now(); }
const document = { visibilityState: "visible", addEventListener(type, handler) { if (type === "visibilitychange") visible = handler; } };
const out = {};
connect(); connect();
out.intervals = intervals;
out.firstQuiet = sockets[0].closed && sockets[0].onclose === null && timeouts.length === 0;
const delays = [];
for (let i = 0; i < 7; i += 1) {
  sockets[sockets.length - 1].onclose();
  const job = timeouts[timeouts.length - 1];
  delays.push(job.ms);
  job.work();
}
out.delays = delays;
out.socketsAfter = sockets.length;
sockets[sockets.length - 1].onopen();
out.resetTo = state.retryMs;
// 소켓이 있고 방금 읽었다 — 읽지 않는다. 15초가 지났다 — 읽는다. 소켓이 없다 — 읽는다
let before = refreshes; state.checkedAt = Date.now(); pollMe(); out.freshSkip = refreshes === before;
before = refreshes; state.checkedAt = Date.now() - 16000; pollMe(); out.staleRead = refreshes === before + 1;
// 화면을 다시 켬 — 소켓이 있으면 읽기만, 없으면 바로 다시 연다
""" + visibility + """
before = refreshes; const count = sockets.length; visible(); out.visibleRead = refreshes === before + 1 && sockets.length === count;
state.socket = null; state.retryMs = 16000; visible(); out.visibleReconnect = sockets.length === count + 1 && state.retryMs === 1000;
state.socket = null; before = refreshes; pollMe(); out.noSocketRead = refreshes === before + 1;
// 잘못된 경우 — 수업이 끝났거나 참여가 풀렸으면 다시 열지 않는다
const waiting = timeouts.length;
state.view = { phase: "finished" }; state.socket = null; scheduleReconnect(); out.finishedStays = timeouts.length === waiting;
state.view = null; state.token = null; scheduleReconnect(); out.leftStays = timeouts.length === waiting;
out.intervalsEnd = intervals;
console.log(JSON.stringify(out));
"""
    out = json.loads(_run_node(body + harness))
    assert out["intervals"] == 1 and out["intervalsEnd"] == 1, out
    assert out["firstQuiet"], out
    assert out["delays"] == [1000, 2000, 4000, 8000, 16000, 30000, 30000], out
    assert out["socketsAfter"] == 9 and out["resetTo"] == 1000, out
    for key in ("freshSkip", "staleRead", "visibleRead", "visibleReconnect", "noSocketRead", "finishedStays", "leftStays"):
        assert out[key], (key, out)


def test_a_teacher_tab_without_a_class_finds_one_opened_elsewhere(client):
    """§107 — 수업 전부터 열어 둔 교사 탭은 몇 초마다 열린 수업을 찾아 붙는다(단계 화면은 renderClass 가 따라간다).
    잘못된 경우 — 이미 붙었거나 이 탭이 여는 중이거나 학습자 모드면 찾지 않고, 수업이 없는 것은 알리지 않는다."""
    import json

    station = _page(client, "/station.html")
    assert "const CLASS_WATCH_MS = 3000;" in station
    assert "room.watch = setInterval(watchForClass, CLASS_WATCH_MS);" in _station_fn(station, "startTeacher")
    opening = _station_fn(station, "openClass")
    assert opening.index("room.opening = true;") < opening.index("await teacherCall(") < opening.index("room.opening = false;")
    watch = _station_fn(station, "watchForClass")
    harness = """
const room = { id: null, opening: false };
const ui = { mode: "teacher" };
let calls = 0, attached = [], answer = { class_id: 4 }, alerts = 0;
async function teacherCall(method, path) { calls += 1; if (!answer) { const e = new Error("none"); e.code = "CLASS_NOT_FOUND"; throw e; } return answer; }
function attachClass(id) { attached.push(id); room.id = id; }
function teacherAlert() { alerts += 1; }
(async () => {
  const out = {};
  answer = null; await watchForClass(); out.noneQuiet = attached.length === 0 && alerts === 0;
  answer = { class_id: 4 }; await watchForClass(); out.attached = attached.slice();
  calls = 0; await watchForClass(); out.attachedSkip = calls === 0;
  room.id = null; room.opening = true; calls = 0; await watchForClass(); out.openingSkip = calls === 0;
  room.opening = false; ui.mode = "learner"; calls = 0; await watchForClass(); out.learnerSkip = calls === 0;
  console.log(JSON.stringify(out));
})();
"""
    out = json.loads(_run_node("async " + watch + harness))
    assert out == {"noneQuiet": True, "attached": [4], "attachedSkip": True, "openingSkip": True, "learnerSkip": True}, out


def test_the_auto_switch_always_shows_its_state(client):
    """AE3 (§108) — #liveAutoBtn 은 role="switch" aria-checked 스위치. 글자는 "자동 진행" + 상태 낱말 ON/OFF,
    "직접 진행 중" 칩은 꺼졌을 때만 CSS 가 보인다(§110). 판 아래 한 줄도 켜짐 · 꺼짐에 따라.
    id · 누르면 서버에 반대 값을 보내는 동작은 그대로."""
    import json
    import shutil
    import subprocess

    station = _page(client, "/station.html")
    assert ('<button type="button" class="switch" id="liveAutoBtn" role="switch" aria-checked="true" disabled>'
            '자동 진행<span class="state">ON</span><span class="stateChip">직접 진행 중</span></button>' in station)
    assert '#teacherMode button.switch[aria-checked="true"] .stateChip { display: none; }' in station
    assert 'el("liveAutoBtn").addEventListener("click", () => classAction("auto", { enabled: !room.live.auto }));' in station
    render = _station_fn(station, "renderLive")
    start = render.index("  const autoOn =")
    snippet = render[start:render.index('el("liveNextKey")', start)]
    snippet = snippet[:snippet.rindex("\n")]
    node = shutil.which("node")
    assert node, "node 가 없어 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    harness = """
const attrs = {}; const state = { textContent: "" }; const line = { textContent: "" };
const els = { liveAutoBtn: { setAttribute: (k, v) => { attrs[k] = v; }, querySelector: () => state },
  liveAutoCard: { querySelector: () => line }, liveRevealKey: {}, liveNextKey: {} };
const el = (id) => els[id];
const out = [];
for (const [live, phase] of [[null, ""], [{ auto: true }, "answering"], [{ auto: false }, "reveal"]]) {
""" + snippet + """
  out.push([attrs["aria-checked"], state.textContent, line.textContent, els.liveRevealKey.hidden]);
}
console.log(JSON.stringify(out));
"""
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        ["true", "ON", "모두 내거나 15초 → 정답 공개 → 3초 뒤 다음 문항", False],
        ["true", "ON", "모두 내거나 15초 → 정답 공개 → 3초 뒤 다음 문항", False],
        ["false", "OFF", "버튼을 눌러야 다음으로 넘어가요", True],
    ]


def test_the_result_toolbar_groups_its_buttons(client):
    """AE4 (§108) — 결과 줄은 [판별 | 단어]("문항") · [오늘 수업 | 전체 기록]("범위") 두 묶음(role=group + aria-label, 선택은 aria-pressed),
    새로고침은 오른쪽 끝 아이콘 버튼(aria-label). id 는 그대로. 묶음 사이 간격이 묶음 안 간격보다 넓다."""
    station = _page(client, "/station.html")
    bar = station[station.index('<div class="toolbar">'):]
    bar = bar[:bar.index('<div class="card">')]
    track = bar[bar.index('<div class="seg" role="group" aria-label="문항">'):]
    track = track[:track.index("</div>")]
    assert 'id="trackDiscrimination" aria-pressed="true">판별<' in track and 'id="trackWord" aria-pressed="false">단어<' in track
    assert '<span class="segName" aria-hidden="true">문항</span>' in track
    scope = bar[bar.index('<div class="seg" role="group" aria-label="범위">'):]
    scope = scope[:scope.index("</div>")]
    assert 'id="scopeToday" aria-pressed="true">오늘 수업<' in scope and 'id="scopeAll" aria-pressed="false">전체 기록<' in scope
    assert "statsRefresh" not in track and "statsRefresh" not in scope
    # 아이콘은 SVG — ↻ 는 화면 글꼴에 없던 기호 (AJ). 이름(aria-label)은 그대로
    refresh = '<button class="iconBtn" type="button" id="statsRefresh" aria-label="새로고침" title="새로고침"><svg '
    assert refresh in bar and bar.index('id="statsScope"') < bar.index(refresh)
    assert ".toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-6);" in station
    assert ".toolbar .seg { display: flex; align-items: center; gap: var(--sp-2); }" in station
    assert 'el("statsRefresh").addEventListener("click", loadStats);' in station


def test_the_usage_guide_collects_the_explanations(client):
    """AE5 (§108) — 메뉴 › 사용 가이드: ① 수업 흐름 ② 버튼 ③ 단축키 표 ④ 문제가 생겼을 때 카드 넷 + ⑤ 접기 순서 (§110 AG3).
    카드에서 옮긴 설명이 ⑤ 접기 안에 글자 그대로 남는다(지우지 않았다). 외부 주소가 없다. 첫 화면 링크는 #guide, 예전 #ops 도 연다."""
    station = _page(client, "/station.html")
    guide = station[station.index('<div class="tsingle" id="teacherGuideView" hidden>'):]
    guide = guide[:guide.index("<!-- 개별 처방 (1:1)")]
    heads = ["<h2>① 수업 흐름 한눈에", "<h2>② 자주 쓰는 버튼", "<h2>③ 단축키", "<h2>④ 문제가 생겼을 때", "<summary>⑤ 더 보기"]
    assert [guide.index(h) for h in heads] == sorted(guide.index(h) for h in heads)
    # ⑤ 접기 — AE5 의 긴 글(흐름 · 모든 버튼 · 화면 읽는 법 · 단축키 · 문제 해결 · 운영 안내)이 이 안에
    more = guide[guide.index('<details class="card">'):guide.index("</details>", guide.index('<details class="card">'))]
    for sub in ("수업 흐름 자세히", "모든 버튼 뜻", "화면 읽는 법", "단축키 자세히", "문제가 생겼을 때 자세히", "운영 안내 · 수업 전에 확인하세요"):
        assert f'<h3 class="sub">{sub}</h3>' in more, sub
    # 남색 카드에서 옮긴 [정답 가리기] 설명 (§110 AG1)
    assert "이 교사 화면의 정답 글자만 가림 (학생 · TV 와 무관). 이 화면이 학생에게 보이면 가리세요" in guide
    for trouble in ("학생이 못 들어옴", "손이 안 움직임", "서버를 다시 켰을 때", "비상 정지"):
        assert f'<h3 class="sub">{trouble}</h3>' in more, trouble
    for key in ("<kbd>Space</kbd>", "<kbd>R</kbd>", "<kbd>Esc</kbd>"):
        assert key in guide, key
    # 카드에서 옮긴 설명 — 지우지 않고 여기로
    for moved in ("들어오는 대로 이름이 붙습니다", "“첫 참여”", "늦게 온 학생은 다음 문항부터", "학생 화면에 “?” 만 보입니다",
                  "중립 자세는 글자 사이 신호를", "요청을 비워 두면 기본 요청 문장으로", "서로 상관없는 글자를 이어 보여 주는 문항",
                  "만든 방법(AI 모델 또는 규칙)", "유지는 손이 한 글자를 보여 주는 시간", "스테이션이 계획을 규칙으로 다시 확인한 결과",
                  "곧 [시작] 을 누르지 않으면", "제출은 정오답과 별개입니다", "수업이 열려 있으면 수업을 끝낸 뒤에 만듭니다",
                  "그 밖에는 저절로 바뀌지 않습니다"):
        assert moved in more, moved
    # 명세서 11장 운영 안내는 ⑤ 에 그대로
    ops = more[more.index('<ol class="ops" id="ops">'):]
    for said in ("8000번 포트", "휴대용 공유기", "[비상 정지]", "기본 비밀번호는 0000"):
        assert said in ops, said
    assert "http://" not in guide and "https://" not in guide and "//" not in guide.replace("<!--", "")
    assert 'if (ui.mode === "teacher" && ["#guide", "#ops"].includes(location.hash)) openGuide();' in station
    index = _page(client, "/index.html")
    assert '<a href="/station.html?mode=teacher#guide">사용 가이드</a>' in index


def test_teacher_ledes_say_what_to_do_now(client):
    """AE5 (§108) — 단계 제목 아래 lede 는 "지금 할 일" 한 문장. 수업 준비는 수업 전 / 학생 받기, 수업 진행은 세트 · 세트 끝 · 수업 끝으로 나뉜다.
    마침표 없이 한 줄, 세트 중에는 단계 · 자동 진행에 따라 (§110)."""
    import json
    import shutil
    import subprocess

    station = _page(client, "/station.html")
    head = station[station.index("const TEACHER_HEAD = {"):]
    head = head[:head.index("};") + 2]
    for said in ('setup: ["수업 준비", "[수업 시작하기] 를 누르세요"]',  # v4 (§111) — 반 이름 입력 없앰
                 'lobby: ["수업 준비", "학생이 다 들어오면 [문제 세트 만들기 →] 를 누르세요"]',
                 'plan: ["문제 세트", "계획을 만들고 아래 바에서 승인하세요"]',
                 'live: ["수업 진행", "손을 보여 주고 답을 받습니다 — 자동 진행이 켜져 있으면 저절로 넘어갑니다"]'):
        assert said in head, said
    node = shutil.which("node")
    assert node, "node 가 없어 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    lede = station[station.index("const LIVE_LEDE = {"):]
    lede = lede[:lede.index("\n};") + 3]
    harness = head.replace("const TEACHER_HEAD", "var TEACHER_HEAD") + "\n" + lede + "\n" + """
const els = { teacherTitle: {}, teacherLede: {} };
const el = (id) => els[id];
const ui = { view: {} };
let room = {};
""" + _station_fn(station, "renderHead") + """
const out = [];
for (const [view, id, phase, auto] of [["setup", null, ""], ["setup", 3, "lobby"], ["live", 3, "answering", true], ["live", 3, "set_done"],
    ["live", 3, "finished"], ["live", 3, "reveal", false], ["live", 3, "moving", true]]) {
  ui.view.teacher = view; room = { id, live: phase ? { phase, auto } : null };
  renderHead();
  out.push(els.teacherLede.textContent);
}
console.log(JSON.stringify(out));
"""
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        "[수업 시작하기] 를 누르세요",
        "학생이 다 들어오면 [문제 세트 만들기 →] 를 누르세요",
        "학생이 답하는 중이에요 — 자동 진행이 켜져 있어 저절로 넘어갑니다",
        "세트가 끝났습니다 — 다음 세트를 만들거나 결과를 보거나 수업을 끝내세요",
        "오늘 수업이 끝났습니다 — 결과를 보거나 새 수업을 여세요",
        "자동 진행이 꺼져 있어요 — [다음 문항] 을 누르세요",
        "손을 보여 주고 답을 받습니다 — 자동 진행이 켜져 있으면 저절로 넘어갑니다",
    ]


def test_the_set_end_stat_boxes_draw_each_track_apart_from_the_live_state(client):
    """§109 AF2 — 세트 끝 숫자 칸은 판별 · 단어를 따로(트랙을 섞지 않는다) 이미 받은 수업 상태로만 그린다. 서버 호출 없음, 읽는 글은 요약."""
    station = _page(client, "/station.html")
    assert '<ul class="setStats" id="setDoneStats" aria-hidden="true" hidden></ul>' in station
    done = _station_fn(station, "renderSetDone")
    stats = done[done.index('const stats = el("setDoneStats");'):done.index("stats.hidden = stats.children.length === 0;")]
    assert 'for (const track of ["discrimination", "word"]) {' in stats
    assert "(live.accuracy_by_track || {})[track]" in stats and "(live.judged_by_track || {})[track]" in stats
    assert "fetch(" not in done and "api(" not in done
    assert 'el("setDoneStats").hidden = true;' in done.split("if (!done) return;")[0]


def test_the_live_steps_name_each_item_and_close_out_at_set_end(client):
    """§110 AG — 문항 진행 줄은 칸마다 "번호 + 판별/단어". 지금 칸은 "진행 중"(정답 공개 뒤 "정답 공개"), 답이 없던 칸은 "답 없음",
    세트가 끝나면 지금 칸도 끝 표시(대기로 남지 않는다). 남은 초는 #liveTime 칩에 답 받는 중에만."""
    import json
    import shutil
    import subprocess

    station = _page(client, "/station.html")
    assert '<span class="timeChip" id="liveTime"></span>' in station
    render = _station_fn(station, "renderLive")
    assert ('el("liveTime").textContent = phase === "answering" && typeof live.seconds_left === "number" '
            '? `${live.seconds_left}초` : "";') in render
    assert "초 남음" not in render
    node = shutil.which("node")
    assert node, "node 가 없어 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    harness = """
const TRACK_LABEL = { discrimination: "판별", word: "단어" };
const LOW_ITEM_ACCURACY = 0.6;
function clear(node) { node.children = []; }
function add(parent, tag, className, text) {
  const node = { tag, className, textContent: text, children: [], setAttribute() {} };
  parent.children.push(node); return node;
}
const list = { children: [] };
const el = () => list;
""" + _station_fn(station, "renderSteps") + """
const items = [{ seq: 1, track: "discrimination", accuracy: 0.5 }, { seq: 2, track: "discrimination" }, { seq: 3, track: "word" }];
const out = [];
for (const [phase, seq] of [["answering", 1], ["reveal", 2], ["set_done", 3], ["finished", 2]]) {
  renderSteps({ phase, seq, items });
  out.push(list.children.map((li) => `${li.children[0].textContent}|${li.children[1].textContent}`));
}
console.log(JSON.stringify(out));
"""
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        ["1 판별|진행 중", "2 판별|대기", "3 단어|대기"],
        ["1 판별|50%", "2 판별|정답 공개", "3 단어|대기"],
        ["1 판별|50%", "2 판별|답 없음", "3 단어|답 없음"],
        ["1 판별|50%", "2 판별|답 없음", "3 단어|—"],
    ]


def test_the_plan_card_shows_quick_start_target_chip_and_folds_the_details(client):
    """§110 AG2 — 문제 세트: 빠르게 시작 판 안 [랜덤 3문항], 수업 중 대상은 칩(#planTargetChip)이고 #planLearner 칸은 srOnly(값 · 읽기 전용 그대로),
    "[승인] 을 눌러야 로봇손이 움직입니다." 는 지우지 않고 [?] 안에, 계획 표는 순서 · 종류 · 글자 세 칸, 만든 방법 · 유지 · 검증은 접기 안."""
    station = _page(client, "/station.html")
    card = station[station.index('<div class="tsingle" id="teacherPlanView" hidden>'):station.index('<div id="planLogSlot">')]
    quick = card[card.index('<div class="quickStart">'):card.index('<h3 class="formTitle">')]
    assert 'id="randomPlanBtn" type="button">랜덤 3문항<' in quick
    help_box = card[card.index('<details class="help">'):card.index('<div id="planView" hidden>')]
    assert "<strong>[승인] 을 눌러야 로봇손이 움직입니다.</strong>" in help_box and 'id="planLearnerHint"' in help_box
    assert '<thead><tr><th>순서</th><th>종류</th><th>글자</th></tr></thead>' in card
    more = card[card.index('<details class="more">'):card.index('id="planActions"')]
    for inner in ('id="planMeta"', 'id="planRationale"', 'id="planHoldLine"', 'id="planFindings"'):
        assert inner in more, inner
    target = _station_fn(station, "renderPlanTarget")
    assert 'el("planTargetChip").hidden = !open;' in target
    assert 'el("planLearnerField").classList.toggle("srOnly", open);' in target
    assert "input.readOnly = true;" in target


def test_small_v2_touches_qr_title_rate_chips_and_picked_key(client):
    """§110 AG4 — 학생 받기 QR 판 위 "학생은 QR 을 찍어요", 결과 학생 표 정답률은 .rateChip(100% .ok, 그 밖 .low),
    join.html 답하기의 방금 누른 글자 노랑은 :focus 가 아니라 누른 버튼의 .picked(아이폰에서도 보이게). [지우기] · 새 문항이면 지운다."""
    station = _page(client, "/station.html")
    lobby = station[station.index('id="lobbyCard"'):station.index('id="qrBox"')]
    assert '<h3 class="sub">학생은 QR 을 찍어요</h3>' in lobby
    students = _station_fn(station, "renderStudents")
    assert 'add(cell, "span", rate === "100%" ? "rateChip ok" : "rateChip low", rate);' in students
    join = _page(client, "/join.html")
    assert ".keys button.picked:not(.erase) { border: 2px solid var(--yellow); background: var(--yellow-soft); }" in join
    assert ":focus { border: 2px solid var(--yellow)" not in join
    assert 'button.addEventListener("click", () => { typeLetter(letter); markPicked(button); });' in join
    assert 'erase.addEventListener("click", () => { setAnswer(state.answer.slice(0, -1)); markPicked(null); });' in join
    answer = join[join.index("function renderAnswer(view) {"):]
    answer = answer[:answer.index("\n}\n")]
    assert "markPicked(null);" in answer


def test_today_students_table_uses_rate_chips_with_counts(client):
    """§110 AH — 결과 "오늘 수업" 학생 표(판별 (오늘) · 단어 (오늘))도 전체 기록 표처럼 .rateChip — 100% .ok, 그 밖 .low.
    칩 글자는 "맞힌 수 / 답한 수 · n%", 답이 없으면 "—". 트랙은 따로 센다. 함수를 node 로 돌린다."""
    import json
    import shutil
    import subprocess

    station = _page(client, "/station.html")
    fn = station[station.index("async function loadTodayStudents(ticket) {"):]
    fn = fn[:fn.index("\n}\n") + 2]
    loop = fn[fn.index('    for (const track of ["discrimination", "word"]) {'):fn.index('  add(view, "p", "note", "학생 상세')]
    loop = loop[:loop.rindex("  }\n")]  # 학생 줄 for 의 닫는 괄호는 빼고 트랙 for 만
    node = shutil.which("node")
    assert node, "node 가 없어 함수를 돌릴 수 없다 (verify 에는 node 가 필요하다)"
    harness = """
function add(parent, tag, className, text) {
  const node = { tag, className, textContent: text, children: [] };
  parent.children.push(node); return node;
}
const out = [];
for (const row of [
  { by_track: { discrimination: { correct: 1, answered: 1 }, word: { correct: 0, answered: 0 } } },
  { by_track: { discrimination: { correct: 2, answered: 3 }, word: { correct: 1, answered: 1 } } },
]) {
  const tr = { children: [] };
""" + loop + """
  out.push(tr.children.map((td) => td.children.length ? `${td.children[0].className}|${td.children[0].textContent}` : td.textContent));
}
console.log(JSON.stringify(out));
"""
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        ["rateChip ok|1 / 1 · 100%", "—"],
        ["rateChip low|2 / 3 · 67%", "rateChip ok|1 / 1 · 100%"],
    ]
