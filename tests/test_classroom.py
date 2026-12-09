"""1:N 수업 — 핏샘 v2 명세서 5장 · 6장 · 7.2 · 9장, DECISIONS §67.

mock 손 + 학생 기기 3대를 흉내 내어 수업을 끝까지 돌린다. 학생 기기는 교사 PC 가 아닌
주소에서 온다. 구동은 인라인, 시계는 주입, 자동 진행 타이머는 손으로 터뜨린다.
"""

import json

import pytest
from fastapi.testclient import TestClient

from server.classroom import Phase
from server.db import Database, Item, Learner, TrainingSession
from server.device.mock import MockDevice
from server.routes import build_station, class_channel, create_app
from server.safety import LockNotHeldError, RateLimitError, UnsupportedLettersError
from server.session import drive_item
from server.stats import track_summary
from tests.conftest import REAL_POSES, REAL_WORDS

TEACHER_PC = ("127.0.0.1", 52000)


def student_device(n):
    return (f"192.168.0.{20 + n}", 53000 + n)


class FakeScheduler:
    """자동 진행 타이머를 모았다가 테스트가 터뜨린다."""

    def __init__(self, clock):
        self.clock = clock
        self.jobs = []

    def __call__(self, delay, work):
        self.jobs.append((delay, work))
        return None

    def fire(self):
        """지금 쌓여 있는 타이머만, 시계를 그만큼 밀며 터뜨린다. 터지며 새로 건 타이머는
        다음 `fire()` 몫이다. 오래된 것은 스스로 무시한다."""
        jobs, self.jobs = self.jobs, []
        for delay, work in jobs:
            self.clock.advance(delay)
            work()
        return len(jobs)

    def advance_item(self):
        """답 시간 종료(공개) → 3초 뒤 다음 문항."""
        self.fire()
        self.fire()


@pytest.fixture
def scheduler(clock):
    return FakeScheduler(clock)


@pytest.fixture
def station(config, clock, scheduler):
    return build_station(
        config_path=REAL_POSES,
        words_path=REAL_WORDS,
        database=Database.in_memory(),
        device=MockDevice(config, sleep=clock.sleep),
        clock=clock,
        background=lambda work: work(),
        scheduler=scheduler,
    )


@pytest.fixture
def app(station):
    return create_app(station)


@pytest.fixture
def teacher(app):
    with TestClient(app, client=TEACHER_PC) as client:
        yield client


def _student(app, n):
    return TestClient(app, client=student_device(n))


def _open_and_plan(teacher, discrimination=3, word=1):
    opened = teacher.post("/api/class", json={"name": "수어 기초"})
    assert opened.status_code == 201, opened.text
    plan = teacher.post("/api/agent/plan", json={
        "learner_name": "수어 기초 반", "request": "기본 세트",
        "discrimination_items": discrimination, "word_items": word,
    })
    assert plan.status_code == 201, plan.text
    return opened.json()["class_id"], plan.json()["plan_id"]


def _join(client, class_id, no, name):
    response = client.post(f"/api/class/{class_id}/join", json={"student_no": no, "name": name})
    assert response.status_code == 201, response.text
    return response.json()["token"]


def _students_events(station, class_id):
    return list(station.hub._recent.get(class_channel(class_id, "students"), []))


def _wrong(letters):
    """같은 길이, 첫 글자만 다른 답."""
    other = "B" if letters[0] != "B" else "D"
    return other + letters[1:]


# --------------------------------------------------------------------------- #
# 끝까지 — 학생 3명
# --------------------------------------------------------------------------- #

def test_three_students_run_a_whole_class_on_the_mock_hand(station, app, teacher, scheduler):
    class_id, plan_id = _open_and_plan(teacher)

    a, b, c = _student(app, 1), _student(app, 2), _student(app, 3)
    with a, b, c:
        # 같은 이름, 다른 학번 (명세서 9장 3번)
        ta = _join(a, class_id, "20261034", "김민지")
        tb = _join(b, class_id, "20261077", "김민지")
        tc = _join(c, class_id, "20261007", "이서준")
        assert a.post(f"/api/class/{class_id}/input-mode", json={"token": ta, "mode": "typing"}).status_code == 200

        live = teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id}).json()
        total = live["total"]
        assert total == 4

        seen = 0
        while True:
            live = teacher.get(f"/api/class/{class_id}/live").json()
            if live["phase"] == Phase.FINISHED:
                break
            assert live["phase"] == Phase.ANSWERING, live["phase"]
            seen += 1
            expected = live["item"]["letters"]

            # 문항 중 학생 쪽에는 정답이 없다 (명세서 9장 6번)
            me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
            assert me["phase"] == Phase.ANSWERING
            assert "result" not in me and "expected" not in json.dumps(me)
            for event in _students_events(station, class_id):
                if event.get("phase") in (Phase.MOVING, Phase.ANSWERING):
                    assert "expected" not in event

            # A 는 맞히고, B 는 고쳐 낸 뒤 틀리고, C 는 내지 않는다
            assert a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": expected}).status_code == 200
            assert b.post(f"/api/class/{class_id}/answer", json={"token": tb, "answer": expected}).status_code == 200
            assert b.post(f"/api/class/{class_id}/answer", json={"token": tb, "answer": _wrong(expected)}).status_code == 200
            assert teacher.get(f"/api/class/{class_id}/live").json()["submitted"] == 2

            # C 가 내지 않으니 자동 공개는 15초 타이머가 한다, 3초 뒤 다음 문항
            scheduler.fire()
            assert teacher.get(f"/api/class/{class_id}/live").json()["phase"] == Phase.REVEAL
            scheduler.fire()

        assert seen == total
        # 끝난 뒤 학생 화면은 요약을 받는다
        done = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert done["phase"] == Phase.FINISHED
        disc = done["summary"]["by_track"]["discrimination"]
        assert disc["correct"] == disc["answered"] == 3

    with station.database.session() as db:
        learners = {row.name: row.id for row in db.query(Learner).all()}
        # 같은 이름 · 다른 학번은 다른 기록 (9장 3번)
        assert learners["20261034 김민지"] != learners["20261077 김민지"]

        def items_of(name):
            return (
                db.query(Item)
                .join(TrainingSession, Item.session_id == TrainingSession.id)
                .filter(TrainingSession.learner_id == learners[name])
                .all()
            )

        a_items, b_items, c_items = items_of("20261034 김민지"), items_of("20261077 김민지"), items_of("20261007 이서준")
        # A 의 답은 A 의 기록에만, B 의 답은 B 의 기록에만 (9장 2번)
        assert len(a_items) == len(b_items) == total
        assert all(i.result == "correct" and i.answer == i.letters for i in a_items)
        assert all(i.result != "correct" and i.answer == _wrong(i.letters) for i in b_items)
        assert {i.session_id for i in a_items}.isdisjoint({i.session_id for i in b_items})
        # 무응답은 오답으로 세지 않는다 — 기록에 없다 (9장 4번)
        assert c_items == []
        for track in ("discrimination", "word"):
            summary = track_summary(db, track, learner_id=learners["20261007 이서준"])
            assert summary.answered == 0 and summary.wrong == 0
        # 트랙은 문항마다 그대로 — 판별 3 · 단어 1
        assert sorted(i.track for i in a_items) == ["discrimination"] * 3 + ["word"]
        # 응답 시간 기준점(손 도달)과 제출 시각이 남는다
        assert all(i.ready_at is not None and i.answered_at >= i.ready_at for i in a_items)
        # 세션은 전부 닫혔다
        sessions = db.query(TrainingSession).filter(TrainingSession.source == "class").all()
        assert sessions and all(s.status == "done" for s in sessions)

    room = station.classes[class_id]
    c_state = [s for s in room.students.values() if s.student_no == "20261007"][0]
    assert c_state.no_answers == total
    # 락을 놓았다
    assert station.lock.holder() is None
    # 학생 A 의 입력 방법은 기록 세션의 계획에 남았다
    with station.database.session() as db:
        row = db.get(TrainingSession, [s for s in room.students.values() if s.student_no == "20261034"][0].session_id)
        assert json.loads(row.plan_json)["input_mode"] == "typing"


def test_the_class_reveals_when_everyone_has_answered(station, app, teacher, scheduler):
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": expected})
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert me["phase"] == Phase.REVEAL
        assert me["result"]["result"] == "correct" and me["result"]["expected"] == expected
        reveal = [e for e in _students_events(station, class_id) if e.get("phase") == Phase.REVEAL]
        assert reveal and reveal[-1]["expected"] == expected


# --------------------------------------------------------------------------- #
# 늦게 온 학생 · 단계 · 수정
# --------------------------------------------------------------------------- #

def test_a_late_student_starts_at_the_next_item(station, app, teacher, scheduler):
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a, _student(app, 2) as late:
        ta = _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        tl = _join(late, class_id, "2", "나")
        refused = late.post(f"/api/class/{class_id}/answer", json={"token": tl, "answer": "VW"})
        assert refused.status_code == 409 and refused.json()["code"] == "CLASS_STATE"
        assert teacher.get(f"/api/class/{class_id}/live").json()["eligible"] == 1
        scheduler.advance_item()  # 1번 공개 → 2번
        room = station.classes[class_id]
        late_state = room.student(tl)
        assert late_state.no_answers == 0  # 놓친 문항은 그 학생의 무응답이 아니다
        assert teacher.get(f"/api/class/{class_id}/live").json()["eligible"] == 2
        del ta


def test_answers_are_refused_outside_the_answer_phase(app, teacher):
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "1", "가")
        response = a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": "V"})
        assert response.status_code == 409 and response.json()["code"] == "CLASS_STATE"
        stranger = a.post(f"/api/class/{class_id}/answer", json={"token": "nope", "answer": "V"})
        assert stranger.status_code == 403 and stranger.json()["code"] == "STUDENT_UNKNOWN"


def test_the_same_number_under_another_name_is_refused(app, teacher):
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a, _student(app, 2) as b:
        first = _join(a, class_id, "20261034", "김민지")
        assert _join(a, class_id, "20261034", "김민지") == first  # 다시 참여는 같은 학생
        response = b.post(f"/api/class/{class_id}/join", json={"student_no": "20261034", "name": "박하린"})
        assert response.status_code == 409 and response.json()["code"] == "STUDENT_NO_IN_USE"
        bad = b.post(f"/api/class/{class_id}/join", json={"student_no": "abc", "name": "가"})
        assert bad.status_code == 400 and bad.json()["code"] == "STUDENT_INVALID"


def test_a_slow_replay_is_recorded_as_the_second_attempt(station, app, teacher, scheduler):
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": _wrong(expected)})
        live = teacher.post(f"/api/class/{class_id}/replay").json()
        assert live["attempt"] == 2 and live["phase"] == Phase.ANSWERING
        # 천천히 — 설정의 가장 긴 유지, 또박또박
        assert live["item"]["hold_ms"] == station.config.timing.hold_max_ms
        assert live["item"]["boundary"] == "explicit"
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": expected})
        teacher.post(f"/api/class/{class_id}/reveal")
    with station.database.session() as db:
        rows = db.query(Item).order_by(Item.id).all()
        assert [(r.seq, r.attempt, r.result) for r in rows] == [(1, 1, "wrong"), (1, 2, "correct")]


def test_the_pair_demo_needs_a_wrong_pair_and_records_nothing(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        # 공개 전에는 안 된다 — 두 글자 비교가 곧 정답이다
        early = teacher.post(f"/api/class/{class_id}/demo-pair")
        assert early.status_code == 409
        expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": _wrong(expected)})
        teacher.post(f"/api/class/{class_id}/reveal")
        with station.database.session() as db:
            before = db.query(Item).count()
        shown = teacher.post(f"/api/class/{class_id}/demo-pair")
        assert shown.status_code == 200, shown.text
        assert shown.json()["letters"] == [expected[0], _wrong(expected)[0]]
        with station.database.session() as db:
            assert db.query(Item).count() == before


def test_a_hidden_demo_does_not_tell_students_the_letter(station, app, teacher):
    class_id, _plan = _open_and_plan(teacher)
    teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V", "hidden": True})
    demo = [e for e in _students_events(station, class_id) if e.get("type") == "demo"][-1]
    assert demo["letter"] is None and demo["pairs"] == []
    teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V", "hidden": False})
    demo = [e for e in _students_events(station, class_id) if e.get("type") == "demo"][-1]
    assert demo["letter"] == "V" and any(p["letter"] == "W" for p in demo["pairs"])
    # 시범은 기록하지 않는다
    with station.database.session() as db:
        assert db.query(Item).count() == 0


def test_no_demo_while_an_item_is_on(app, teacher):
    class_id, plan_id = _open_and_plan(teacher)
    teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
    response = teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V"})
    assert response.status_code == 409 and response.json()["code"] == "CLASS_STATE"


def test_only_one_class_is_open_and_it_holds_the_hand(station, teacher):
    _open_and_plan(teacher)
    again = teacher.post("/api/class", json={"name": "또"})
    assert again.status_code == 409 and again.json()["code"] == "CLASS_ALREADY_OPEN"
    # 수업이 락을 쥐고 있으니 1:1 세션은 시작하지 못한다
    session = teacher.post("/api/sessions", json={"learner_name": "누구"})
    assert session.status_code == 409


def test_stopping_pauses_the_students_and_ending_releases_the_hand(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher)
    teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
    live = teacher.post(f"/api/class/{class_id}/stop").json()
    assert live["phase"] == Phase.PAUSED
    assert _students_events(station, class_id)[-1]["phase"] == Phase.PAUSED
    teacher.post(f"/api/class/{class_id}/end")
    assert station.lock.holder() is None
    # 손 놓기(강제 해제)도 수업을 접는다
    class_id2, _ = _open_and_plan(teacher)
    teacher.post("/api/device/reset")
    assert station.classes[class_id2].phase == Phase.FINISHED
    assert station.lock.holder() is None


# --------------------------------------------------------------------------- #
# 채점 없는 구동도 안전 게이트를 지난다 (명세서 9장 5번)
# --------------------------------------------------------------------------- #

def _drive(station, session_id, letters, **kw):
    timing = station.config.timing
    return drive_item(
        station.config, station.device, station.gate, station.lock, session_id, letters,
        track=kw.get("track", "discrimination"), hold_ms=timing.hold_min_ms,
        transition_ms=timing.transition_ms, boundary="direct",
        depth_unlocked=kw.get("depth_unlocked", False), clock=station.clock,
    )


def test_unscored_driving_goes_through_the_safety_gate(station, teacher, clock):
    class_id, _plan = _open_and_plan(teacher)
    session_id = station.classes[class_id].teacher_session_id

    # 지원 글자
    with pytest.raises(UnsupportedLettersError):
        _drive(station, session_id, "VAZ")
    # 락 — 락을 쥔 세션이 아니면 못 움직인다
    with pytest.raises(LockNotHeldError):
        _drive(station, session_id + 100, "VW")
    # 각도 제한 — 게이트를 지난 값만 장치로 간다(clamp 는 게이트 안, test_safety 가 고정)
    calls = []
    original = station.gate.authorize_steps

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    station.gate.authorize_steps = spy
    clock.advance(10)
    _drive(station, session_id, "VW")
    assert calls and calls[0][1]["purpose"] == "item"
    # 속도 제한 — 시계가 멈춘 채 곧바로 다시 부르면 거부
    station.device._sleep = lambda seconds: None
    clock.advance(10)
    _drive(station, session_id, "BD")
    with pytest.raises(RateLimitError):
        _drive(station, session_id, "BD")


def test_a_student_cannot_drive_the_class(app, teacher):
    class_id, plan_id = _open_and_plan(teacher)
    with _student(app, 1) as a:
        for path in ("start", "present", "reveal", "next", "replay", "stop", "demo-pair", "demo-letter", "end", "heartbeat", "auto"):
            response = a.post(f"/api/class/{class_id}/{path}", json={"plan_id": plan_id, "letter": "V", "enabled": True})
            assert response.status_code == 403, path
            assert response.json()["code"] == "TEACHER_ONLY"
        assert a.get(f"/api/class/{class_id}/live").status_code == 403


# --------------------------------------------------------------------------- #
# 검토에서 나온 것 — 문항 중 내 기록 · 비상 정지 · 학생 소켓 · 빠진 계획
# --------------------------------------------------------------------------- #

def test_my_record_is_not_sent_while_a_replay_is_answered(station, app, teacher):
    """[천천히 한 번 더] 2차 시도 중에 1차 답의 정오 · 짝이 학생 쪽으로 나가지 않는다 (9장 6번)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": _wrong(expected)})
        teacher.post(f"/api/class/{class_id}/replay")
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert me["phase"] == Phase.ANSWERING and me["attempt"] == 2
        assert "letters" not in me and "progress" not in me and "result" not in me
        assert expected not in json.dumps(me)
        lobby = a.get(f"/api/class/{class_id}/me", params={"token": ta})
        assert lobby.status_code == 200


def test_the_emergency_stop_pauses_the_class_and_its_timers(station, app, teacher, scheduler):
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a:
        _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        assert teacher.get(f"/api/class/{class_id}/live").json()["phase"] == Phase.ANSWERING
        assert teacher.post("/api/device/stop").status_code == 200
        assert teacher.get(f"/api/class/{class_id}/live").json()["phase"] == Phase.PAUSED
        assert _students_events(station, class_id)[-1]["phase"] == Phase.PAUSED
        pose = dict(station.device.current_flex())
        scheduler.advance_item()  # 예약돼 있던 자동 공개 · 다음은 무효
        live = teacher.get(f"/api/class/{class_id}/live").json()
        assert live["phase"] == Phase.PAUSED and live["seq"] == 1
        assert dict(station.device.current_flex()) == pose  # 손이 다시 움직이지 않았다


def test_answers_taken_before_a_pause_are_kept_on_next(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "1", "가")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": expected})
        teacher.post(f"/api/class/{class_id}/stop")
        teacher.post(f"/api/class/{class_id}/next")
    with station.database.session() as db:
        assert [(r.seq, r.result) for r in db.query(Item).all()] == [(1, "correct")]


def test_a_student_socket_gets_only_the_student_channel(station, app, teacher):
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a:
        with a.websocket_connect(f"/ws/class/{class_id}") as ws:
            station.hub.publish(class_channel(class_id, "teacher"), {"type": "error", "detail": "secret"})
            station.hub.publish(class_channel(class_id, "students"), {"type": "roster", "count": 9})
            event = ws.receive_json()
            while event.get("type") != "roster" or event.get("count") != 9:
                assert event.get("type") != "error", event
                event = ws.receive_json()


def test_starting_without_a_plan_is_a_structured_failure(teacher):
    class_id, _plan = _open_and_plan(teacher)
    response = teacher.post(f"/api/class/{class_id}/start", json={})
    assert response.status_code == 400 and response.json()["code"] == "PLAN_REQUIRED"


# --------------------------------------------------------------------------- #
# 응답 시간 — 손이 멈춘 때부터 낸 때까지, 서버 시각 (명세서 6장)
# --------------------------------------------------------------------------- #

def test_the_response_time_runs_from_the_hand_stopping_to_the_submission(station, app, teacher, clock):
    """스키마를 바꾸지 않는다 — `items.ready_at` · `answered_at` 두 칸에 이미 남는다. 학생 화면은
    수업 끝 · 대기에서만 받고(문항 중에는 없다), 트랙은 합치지 않는다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=1)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        # 판별은 2.5초, 단어는 6초 뒤에 낸다 — 두 값이 서로의 칸으로 새지 않는지 본다
        for wait in (2.5, 6.0):
            expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
            clock.advance(wait)
            a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": expected})
            during = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
            assert during["phase"] == Phase.ANSWERING and "response_ms" not in during
            teacher.post(f"/api/class/{class_id}/reveal")
            revealed = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
            assert revealed["phase"] == Phase.REVEAL and "response_ms" not in revealed
            teacher.post(f"/api/class/{class_id}/next")
        done = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
    assert done["phase"] == Phase.FINISHED
    with station.database.session() as db:
        stored = {
            row.track: (row.answered_at - row.ready_at).total_seconds() * 1000
            for row in db.query(Item).all()
        }
    assert set(stored) == {"discrimination", "word"}
    assert stored["discrimination"] >= 2500 and stored["word"] >= 6000
    assert stored["discrimination"] != stored["word"]
    assert done["response_ms"]["this_class"] == stored
    assert done["response_ms"]["overall"] == stored
    # 교사 결과 탭이 쓰는 기존 창구에도 같은 값이 나온다
    stats = teacher.get("/api/learners/20261034%20김민지/stats").json()
    for track, value in stored.items():
        assert stats["by_track"][track]["avg_response_ms"] == value
