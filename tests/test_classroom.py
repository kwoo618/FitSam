"""1:N 수업 — 핏샘 v2 명세서 5장 · 6장 · 7.2 · 9장, DECISIONS §67.

mock 손 + 학생 기기 3대를 흉내 내어 수업을 끝까지 돌린다. 학생 기기는 교사 PC 가 아닌
주소에서 온다. 구동은 인라인, 시계는 주입, 자동 진행 타이머는 손으로 터뜨린다.
"""

import json
import queue
import threading

import pytest
from fastapi.testclient import TestClient

from server.classroom import Phase
from server.db import Database, Item, Learner, TrainingSession
from server.device.mock import MockDevice
from server.routes import build_station, class_channel, create_app
from server.safety import LockNotHeldError, RateLimitError, UnsupportedLettersError
from server.session import SessionError, drive_item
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
            if live["phase"] == Phase.SET_DONE:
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
        # 세트가 끝난 뒤 학생 화면은 요약을 받는다 — 수업은 열린 채, 손은 이 수업이 쥐고 있다 (§78)
        done = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert done["phase"] == Phase.SET_DONE
        disc = done["summary"]["by_track"]["discrimination"]
        assert disc["correct"] == disc["answered"] == 3
        assert station.lock.holder() is not None
        # 수업은 교사가 [수업 끝내기] 를 눌러야 닫힌다
        assert teacher.post(f"/api/class/{class_id}/end").status_code == 200
        assert a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()["phase"] == Phase.FINISHED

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
        # 다시 참여는 같은 학생이지만 새 토큰 — 앞 기기의 토큰은 더 쓰지 않는다 (§94)
        again = _join(a, class_id, "20261034", "김민지")
        assert again != first
        assert a.get(f"/api/class/{class_id}/me", params={"token": again}).json()["student_no"] == "20261034"
        assert a.get(f"/api/class/{class_id}/me", params={"token": first}).json()["code"] == "STUDENT_MOVED"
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


def test_a_one_to_one_approve_is_refused_while_a_class_is_open(station, teacher):
    """수업 중 1:1 [승인] 은 락을 묻기 전에 거부한다 — 계획의 학습자 이름(반 이름)이 학습자로
    생기지 않는다 (DECISIONS §73). 예전에는 409 LOCK_UNAVAILABLE 이면서 "수어 기초 반" 이 남았다."""
    _class_id, plan_id = _open_and_plan(teacher)
    response = teacher.post(f"/api/agent/plans/{plan_id}/approve", json={})
    assert response.status_code == 409 and response.json()["code"] == "CLASS_ALREADY_OPEN"
    names = [row["name"] for row in teacher.get("/api/learners").json()["learners"]]
    assert "수어 기초 반" not in names
    with station.database.session() as db:
        assert db.query(Learner).filter_by(name="수어 기초 반").count() == 0
    # 계획은 그대로 남아 수업에 쓸 수 있다
    started = teacher.post(f"/api/class/{_class_id}/start", json={"plan_id": plan_id})
    assert started.status_code == 200, started.text


def test_the_page_shows_only_the_class_approve_while_a_class_is_open():
    """화면도 같은 규칙 — 수업이 열려 있으면 [이 세트로 수업하기] 만, 없으면 1:1 [승인] 만 (§73)."""
    page = (REAL_POSES.parent.parent / "web" / "station.html").read_text(encoding="utf-8")
    controls = page[page.index("function renderClassControls()"):]
    controls = controls[:controls.index("\n}\n")]
    assert 'el("classApproveBtn").hidden = !open;' in controls
    assert 'el("approveBtn").hidden = open;' in controls


def test_live_chips_and_the_roster_show_the_student_number_for_namesakes(app, teacher):
    """동명이인 — 같은 이름 둘이 ④ 칩 · ① 상자에서 학번으로 갈린다 (후속 R1).
    서버는 둘을 따로 싣고, 화면은 두 곳 모두 학번(작게) · 이름(굵게)으로 그린다."""
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a, _student(app, 2) as b:
        _join(a, class_id, "20261034", "김민지")
        _join(b, class_id, "20261107", "김민지")
    students = teacher.get(f"/api/class/{class_id}/live").json()["students"]
    assert [(s["student_no"], s["name"]) for s in students] == [("20261034", "김민지"), ("20261107", "김민지")]
    page = (REAL_POSES.parent.parent / "web" / "station.html").read_text(encoding="utf-8")
    for fn in ("function renderLive(", "function renderRoster("):
        body = page[page.index(fn):]
        body = body[:body.index("\n}\n")]
        assert 'add(item, "small", null, student.student_no);' in body, fn


def test_the_random_three_set_runs_as_a_class_after_the_teacher_approves(app, teacher):
    """[랜덤 3문항](규칙 계획, §75 · §108)은 승인 대기로 멈추고, 교사가 [이 세트로 수업하기] 를 눌러야 시작한다."""
    opened = teacher.post("/api/class", json={"name": "3학년 2반"})
    class_id = opened.json()["class_id"]
    plan = teacher.post("/api/agent/plan", json={
        "learner_name": "3학년 2반", "request": "랜덤 3문항",
        "discrimination_items": 2, "word_items": 1, "planner": "rule",
    }).json()
    assert plan["status"] == "pending"
    with _student(app, 1) as phone:
        _join(phone, class_id, "1", "체험자")
    assert teacher.get(f"/api/class/{class_id}/live").json()["phase"] == "lobby"
    started = teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan["plan_id"]})
    assert started.status_code == 200, started.text
    assert teacher.get(f"/api/class/{class_id}/live").json()["total"] == 3


# 교실 TV — 정답 없음, 교사 PC 전용 (DECISIONS §77, 후속 U2)
TV_KEYS = {
    "open", "device_mode", "class_name", "phase", "seq", "total", "attempt",
    "students", "submitted", "eligible", "join_urls",
    "letter", "letter_total",  # 손이 보여 주는 중 몇 번째 글자인지 — 번호만 (§79)
    "expected",  # 정답 공개 단계에만 — 학생 휴대폰에 이미 공개된 뒤 (§89)
}


def _tv(teacher, secret=""):
    response = teacher.get("/api/class/tv")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) <= TV_KEYS, set(payload) - TV_KEYS
    text = json.dumps(payload, ensure_ascii=False)
    for letter in secret:
        assert letter not in text, (payload["phase"], letter, payload)
    return payload


def test_the_tv_shows_progress_but_never_the_answer(station, app, teacher):
    assert _tv(teacher) == {"open": False, "device_mode": "mock"}
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=1)
    with _student(app, 1) as a, _student(app, 2) as b:
        ta = _join(a, class_id, "20261034", "김민지")
        _join(b, class_id, "20261107", "김민지")
        lobby = _tv(teacher)
        assert lobby["phase"] == Phase.LOBBY and lobby["students"] == 2 and lobby["join_urls"]
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        live = teacher.get(f"/api/class/{class_id}/live").json()
        secret = _secret_letters(station, live["item"]["letters"])
        answering = _tv(teacher, secret)
        assert answering["phase"] == Phase.ANSWERING and (answering["seq"], answering["total"]) == (1, 3)
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": live["item"]["letters"]})
        assert (_tv(teacher, secret)["submitted"], _tv(teacher, secret)["eligible"]) == (1, 2)
        teacher.post(f"/api/class/{class_id}/reveal")
        # 공개 뒤에는 TV 에도 정답을 크게 (§89). 정답 말고 다른 칸에는 여전히 글자가 없다
        revealed = _tv(teacher)
        assert revealed["phase"] == Phase.REVEAL and revealed["expected"] == live["item"]["letters"]
        assert set(revealed) - {"expected"} <= TV_KEYS
        _tv_without_expected = {k: v for k, v in revealed.items() if k != "expected"}
        text = json.dumps(_tv_without_expected, ensure_ascii=False)
        assert not any(letter in text for letter in secret)
        # [천천히 한 번 더] 로 2차 시도에 들어가면 1차 정답은 TV 에서 사라진다
        teacher.post(f"/api/class/{class_id}/replay")
        assert "expected" not in _tv(teacher, secret)
        teacher.post(f"/api/class/{class_id}/reveal")
        assert _tv(teacher)["expected"] == live["item"]["letters"]
        # 다음 문항으로 가면 정답은 다시 사라진다
        teacher.post(f"/api/class/{class_id}/next")
        nxt = teacher.get(f"/api/class/{class_id}/live").json()
        assert "expected" not in _tv(teacher, _secret_letters(station, nxt["item"]["letters"]))


def test_a_student_device_cannot_read_the_tv(app, teacher):
    _open_and_plan(teacher)
    with _student(app, 1) as phone:
        response = phone.get("/api/class/tv")
    assert response.status_code == 403 and response.json()["code"] == "TEACHER_ONLY"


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
    assert done["phase"] == Phase.SET_DONE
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


# --------------------------------------------------------------------------- #
# 학생 채널 허용 목록 — 실제 소켓으로 받는다 (R7, 명세서 9장 6번)
# --------------------------------------------------------------------------- #

PHASE_KEYS = {"type", "phase", "seq", "total", "attempt", "students"}
DEMO_KEYS = {"type", "pose", "letter", "hidden", "pairs"}
# 두 글자 비교 시범(`pair`)은 공개 뒤에만 된다 (`Classroom.demo_pair`).
PAIR_DEMO_KEYS = DEMO_KEYS | {"pair"}
# 단계(마지막으로 받은 phase)별로 학생 채널 이벤트가 가질 수 있는 키. 여기 없는 키는 새는 것이다.
STUDENT_EVENT_KEYS = {
    Phase.LOBBY: {"roster": {"type", "count"}, "phase": PHASE_KEYS, "demo": DEMO_KEYS},
    # "글자 2 / 3" — 번호만 (§79)
    Phase.MOVING: {"roster": {"type", "count"}, "phase": PHASE_KEYS, "progress": {"type", "seq", "letter", "letter_total"}},
    Phase.ANSWERING: {"roster": {"type", "count"}, "phase": PHASE_KEYS | {"length", "answer_seconds"}},
    Phase.REVEAL: {"roster": {"type", "count"}, "phase": PHASE_KEYS | {"expected"}, "demo": PAIR_DEMO_KEYS},
    Phase.PAUSED: {"roster": {"type", "count"}, "phase": PHASE_KEYS, "demo": DEMO_KEYS},
    # 세트 끝 — 다음 세트 전이라 시범이 된다 (§78)
    Phase.SET_DONE: {"roster": {"type", "count"}, "phase": PHASE_KEYS, "demo": DEMO_KEYS},
    Phase.FINISHED: {"roster": {"type", "count"}, "phase": PHASE_KEYS},
}
PAIR_ENTRY_KEYS = {"letter", "hint"}
MARK = "test-mark"
# 소켓에서 이만큼 기다려도 표시가 오지 않으면 멈추지 말고 실패한다.
RECEIVE_TIMEOUT_SECONDS = 5.0


class StudentSocket:
    """학생 기기의 `/ws/class` 소켓에서 받은 것을 단계에 맞춰 검사한다.

    받을 것이 끝났는지 알려고 테스트가 학생 채널에 표시(`test-mark`)를 흘리고 그것이 올 때까지 읽는다.
    표시는 검사하지 않는다.
    """

    def __init__(self, ws, station, class_id):
        self.ws, self.station, self.class_id = ws, station, class_id
        self.phase = Phase.LOBBY
        self.marks = 0
        self.seen = {}  # 단계 → 받은 이벤트 종류
        # `receive_json` 에는 시한이 없다. 데몬 스레드가 받아 큐에 넣고, 테스트는 시한을 두고 꺼낸다.
        self._inbox = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                self._inbox.put(self.ws.receive_json())
            except Exception as exc:  # 소켓이 닫혔다
                self._inbox.put(exc)
                return

    def _receive(self):
        try:
            event = self._inbox.get(timeout=RECEIVE_TIMEOUT_SECONDS)
        except queue.Empty:
            pytest.fail(f"no student event within {RECEIVE_TIMEOUT_SECONDS}s (mark {self.marks} never came)")
        if isinstance(event, Exception):
            pytest.fail(f"the student socket closed: {event!r}")
        return event

    def drain(self, secret=""):
        """지금까지 나온 학생 이벤트를 받아 검사한다. `secret` — 손 움직임 · 답 받기 중에 나오면 안 되는 글자들."""
        self.marks += 1
        self.station.hub.publish(class_channel(self.class_id, "students"), {"type": MARK, "n": self.marks})
        while True:
            event = self._receive()
            if event.get("type") == MARK:
                if event["n"] == self.marks:
                    return
                continue
            if event.get("type") == "phase":
                self.phase = event["phase"]
            allowed = STUDENT_EVENT_KEYS[self.phase]
            assert event.get("type") in allowed, (self.phase, event)
            extra = set(event) - allowed[event["type"]]
            assert not extra, (self.phase, extra, event)
            for entry in event.get("pairs") or []:
                assert set(entry) <= PAIR_ENTRY_KEYS, entry
            if self.phase in (Phase.MOVING, Phase.ANSWERING):
                assert "expected" not in event
                text = json.dumps(event, ensure_ascii=False)
                for letter in secret:
                    assert letter not in text, (self.phase, letter, event)
            self.seen.setdefault(self.phase, set()).add(event["type"])


def _secret_letters(station, letters):
    """이 문항의 정답 글자열 + 그 글자들과 짝인 글자. 하나라도 문항 중 학생 이벤트에 있으면 샌 것이다."""
    secret = set(letters)
    for pair in station.config.confusion_pairs:
        if set(pair.pair) & set(letters):
            secret |= set(pair.pair)
    return "".join(sorted(secret))


def test_student_socket_events_carry_only_the_allowed_keys_in_every_phase(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=3, word=1)
    with _student(app, 1) as a:
        with a.websocket_connect(f"/ws/class/{class_id}") as ws:
            sock = StudentSocket(ws, station, class_id)
            ta = _join(a, class_id, "20261034", "김민지")
            teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
            # 대기 · 시범 — 보여 주기와 가리고 맞혀 보기
            assert teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V", "hidden": False}).status_code == 200
            assert teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "W", "hidden": True}).status_code == 200
            sock.drain()

            teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
            first, item = True, 0
            while True:
                live = teacher.get(f"/api/class/{class_id}/live").json()
                if live["phase"] == Phase.SET_DONE:
                    break
                assert live["phase"] == Phase.ANSWERING, live["phase"]
                expected = live["item"]["letters"]
                secret = _secret_letters(station, expected)
                item += 1
                sock.drain(secret)  # 손 움직임 → 답 받기
                if item == 2:
                    # 멈춤 — [손 멈추기] 뒤 시범 하나, 그리고 다음 문항
                    assert teacher.post(f"/api/class/{class_id}/stop").status_code == 200
                    assert teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V", "hidden": False}).status_code == 200
                    sock.drain()
                    teacher.post(f"/api/class/{class_id}/next")
                    continue
                assert a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": _wrong(expected)}).status_code == 200
                sock.drain(secret)
                if first:
                    # [천천히 한 번 더] — 2차 시도도 같은 기준
                    assert teacher.post(f"/api/class/{class_id}/replay").status_code == 200
                    sock.drain(secret)
                    a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": _wrong(expected)})
                    sock.drain(secret)
                assert teacher.post(f"/api/class/{class_id}/reveal").status_code == 200
                if first:
                    # 공개 뒤 두 글자 비교 시범
                    assert teacher.post(f"/api/class/{class_id}/demo-pair").status_code == 200
                    first = False
                sock.drain()
                teacher.post(f"/api/class/{class_id}/next")
            sock.drain()
            # 세트 끝 — 시범 하나, 그리고 교사가 수업을 닫는다 (§78)
            assert teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V", "hidden": False}).status_code == 200
            sock.drain()
            assert teacher.post(f"/api/class/{class_id}/end").status_code == 200
            sock.drain()

    # 기존 검사(최근 이벤트 목록) — 지우지 않는다
    for event in _students_events(station, class_id):
        if event.get("phase") in (Phase.MOVING, Phase.ANSWERING):
            assert "expected" not in event
    # 단계를 모두 지났다 — 허용 목록이 빈 검사가 되지 않게
    assert sock.seen[Phase.LOBBY] >= {"roster", "demo"}
    assert "phase" in sock.seen[Phase.MOVING]
    assert "phase" in sock.seen[Phase.ANSWERING]
    assert sock.seen[Phase.REVEAL] >= {"phase", "demo"}
    assert sock.seen[Phase.PAUSED] >= {"phase", "demo"}
    assert sock.seen[Phase.SET_DONE] >= {"phase", "demo"}
    assert "phase" in sock.seen[Phase.FINISHED]


def test_the_allowlist_check_catches_a_leaked_key_and_a_leaked_letter(station, app, teacher):
    """검사 자체가 동작하는지 — 답 받는 중에 정답 키나 글자가 나가면 실패해야 한다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        with a.websocket_connect(f"/ws/class/{class_id}") as ws:
            sock = StudentSocket(ws, station, class_id)
            _join(a, class_id, "1", "가")
            teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
            teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
            expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
            secret = _secret_letters(station, expected)
            sock.drain(secret)
            channel = class_channel(class_id, "students")
            station.hub.publish(channel, {"type": "roster", "count": 1, "result": "wrong"})
            with pytest.raises(AssertionError):
                sock.drain(secret)
            station.hub.publish(channel, {"type": "roster", "count": 1})
            sock.drain(secret)
            station.hub.publish(channel, {"type": "phase", "phase": Phase.ANSWERING, "seq": 1, "total": 1,
                                          "attempt": 1, "students": 1, "length": len(expected),
                                          "answer_seconds": 15, "attempt_hint": None})
            with pytest.raises(AssertionError):
                sock.drain(secret)
            # 허용된 키라도 값에 정답 글자가 들어가면 잡는다
            station.hub.publish(channel, {"type": "phase", "phase": Phase.ANSWERING, "seq": 1, "total": 1,
                                          "attempt": 1, "students": expected})
            with pytest.raises(AssertionError, match=r"\('answering', '[A-Z]'"):
                sock.drain(secret)


# --------------------------------------------------------------------------- #
# 세트가 끝나도 수업은 열린 채 — 같은 학생들로 다음 세트 (DECISIONS §78, 후속 U3)
# --------------------------------------------------------------------------- #

def _run_set(teacher, a, ta, class_id):
    while True:
        live = teacher.get(f"/api/class/{class_id}/live").json()
        if live["phase"] == Phase.SET_DONE:
            return live
        assert live["phase"] == Phase.ANSWERING, live["phase"]
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": live["item"]["letters"]})
        teacher.post(f"/api/class/{class_id}/reveal")
        teacher.post(f"/api/class/{class_id}/next")


def test_a_second_set_runs_with_the_same_students_in_new_record_sessions(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=1)
    with _student(app, 1) as a, _student(app, 2) as b:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        first = _run_set(teacher, a, ta, class_id)
        assert first["sets_done"] == 1 and station.open_class() is station.classes[class_id]
        holder = station.lock.holder()
        assert holder is not None
        # 세트 사이에 늦게 온 학생은 다음 세트 처음부터
        tb = _join(b, class_id, "20261077", "이서준")
        # 두 번째 세트 — 새 계획, 같은 수업, 같은 학생, 락은 그대로
        plan2 = teacher.post("/api/agent/plan", json={"learner_name": "수어 기초 반", "request": "둘째 세트", "discrimination_items": 1, "word_items": 1}).json()
        assert teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan2["plan_id"]}).status_code == 200
        assert station.lock.holder() == holder
        live = teacher.get(f"/api/class/{class_id}/live").json()
        assert (live["seq"], live["total"], live["submitted"], live["eligible"]) == (1, 2, 0, 2)
        b.post(f"/api/class/{class_id}/answer", json={"token": tb, "answer": live["item"]["letters"]})
        _run_set(teacher, a, ta, class_id)
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        # 요약은 이 세트 것 — 앞 세트와 합치지 않는다
        assert sum(t["answered"] for t in me["summary"]["by_track"].values()) == 2
        assert teacher.post(f"/api/class/{class_id}/end").status_code == 200
    room = station.classes[class_id]
    assert room.phase == Phase.FINISHED and station.lock.holder() is None
    with station.database.session() as db:
        rows = db.query(TrainingSession).filter(TrainingSession.id.in_(room.record_session_ids)).all()
        # A 는 세트마다 한 행(2), B 는 두 번째 세트 한 행 — 문항 번호가 겹쳐도 섞이지 않는다
        assert len(rows) == 3 and all(r.status == "done" for r in rows)
        per_session = {r.id: db.query(Item).filter(Item.session_id == r.id).count() for r in rows}
        assert sorted(per_session.values()) == [1, 2, 3]


def test_the_class_stays_open_after_a_set_until_the_teacher_ends_it(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        _run_set(teacher, a, ta, class_id)
        assert a.get("/api/class/current").json()["class_id"] == class_id
        # 세트가 끝났다고 다음 문항으로 가지는 않는다
        assert teacher.post(f"/api/class/{class_id}/next").status_code == 409
        again = teacher.post("/api/class", json={"name": "또"})
        assert again.status_code == 409 and again.json()["code"] == "CLASS_ALREADY_OPEN"


def test_between_sets_pause_and_stale_timers_do_nothing_and_the_mode_can_change(station, app, teacher, scheduler):
    """세트 끝(§78) — 멈춤 · 남은 자동 타이머는 단계를 바꾸지 않고, 학생은 다음 세트 입력 방법을 고를 수 있다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        live = teacher.get(f"/api/class/{class_id}/live").json()
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": live["item"]["letters"]})
        teacher.post(f"/api/class/{class_id}/reveal")  # 자동 진행이 [다음] 을 예약했다
        teacher.post(f"/api/class/{class_id}/next")    # 교사가 먼저 눌렀다 — 세트 끝
        room = station.classes[class_id]
        assert room.phase == Phase.SET_DONE and room.sets_done == 1
        scheduler.fire()  # 남은 타이머
        teacher.post(f"/api/class/{class_id}/stop")
        assert room.phase == Phase.SET_DONE and room.sets_done == 1
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert me["input_mode_fixed"] is False
        assert a.post(f"/api/class/{class_id}/input-mode", json={"token": ta, "mode": "buttons"}).status_code == 200


# --------------------------------------------------------------------------- #
# 속도 · "글자 2 / 3" (DECISIONS §79, 후속 U4)
# --------------------------------------------------------------------------- #

def test_the_teacher_speed_sets_every_hold_within_the_configured_range(station, app, teacher):
    timing = station.config.timing
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=1)
    teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
    assert teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id, "hold_ms": 1600}).status_code == 200
    room = station.classes[class_id]
    expected = min(max(1600, timing.hold_min_ms), timing.hold_max_ms)
    assert {item.hold_ms for item in room.items} == {expected}
    # 범위 밖은 설정 범위로 자른다 — 빠르게를 넘는 값이 와도 하한 아래로 가지 않는다
    teacher.post(f"/api/class/{class_id}/end")
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id, "hold_ms": 1})
    assert {item.hold_ms for item in station.classes[class_id].items} == {timing.hold_min_ms}
    teacher.post(f"/api/class/{class_id}/end")
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    bad = teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id, "hold_ms": "빨리"})
    assert bad.status_code == 400 and bad.json()["code"] == "CLASS_ERROR"
    huge = teacher.post(f"/api/class/{class_id}/start", content=b'{"plan_id": %d, "hold_ms": 1e400}' % plan_id,
                        headers={"content-type": "application/json"})
    assert huge.status_code == 400 and huge.json()["code"] == "CLASS_ERROR"
    assert station.classes[class_id].phase == Phase.LOBBY  # 시작하지 않았다


def test_watching_students_get_the_letter_number_but_not_the_letter(station, app, teacher):
    """손이 보여 주는 중 학생 · TV 에는 "글자 n / N" 번호만 — 글자 이름은 없다 (R7)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=0, word=1)
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
    room = station.classes[class_id]
    word = room.items[0].letters
    progress = [e for e in _students_events(station, class_id) if e.get("type") == "progress"]
    assert [e["letter"] for e in progress] == list(range(1, len(word) + 1))
    assert all(e["letter_total"] == len(word) and set(e) == {"type", "seq", "letter", "letter_total"} for e in progress)
    # 손이 다 보여 준 뒤(답 받기)에는 번호가 빠진다
    assert room.phase == Phase.ANSWERING and "letter" not in room.tv_view()


def test_toggling_auto_while_the_hand_moves_keeps_the_letter_number_going(station, app, teacher):
    """잘못된 순서 — 손이 움직이는 중에 자동을 끄고 켜도 "글자 n / N" 이 끝까지 오른다 (§104 B3).
    예전에는 자동 켜기 · 끄기가 올리는 번호(`_tick`)로 걸러서 진행 표시가 멈췄다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=0, word=1)
    room = station.classes[class_id]
    queued = []
    room._background = queued.append  # 구동을 쌓아 두었다가 자동을 바꾼 뒤에 돌린다
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        assert room.phase == Phase.MOVING
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": True})
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        queued[0]()
    word = room.items[0].letters
    progress = [e["letter"] for e in _students_events(station, class_id) if e.get("type") == "progress"]
    assert progress == list(range(1, len(word) + 1))
    assert room.phase == Phase.ANSWERING



# --------------------------------------------------------------------------- #
# ⑤ 결과 "오늘 수업" — 이 수업의 학생 기록 세션만 (DECISIONS §81, 후속 U6)
# --------------------------------------------------------------------------- #

def test_today_counts_only_this_class_records(station, app, teacher):
    # 지난 수업 — 같은 학생이 틀린 기록이 있다
    old_id, old_plan = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, old_id, "20261034", "김민지")
        teacher.post(f"/api/class/{old_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{old_id}/start", json={"plan_id": old_plan})
        expected = teacher.get(f"/api/class/{old_id}/live").json()["item"]["letters"]
        a.post(f"/api/class/{old_id}/answer", json={"token": ta, "answer": _wrong(expected)})
        teacher.post(f"/api/class/{old_id}/next")
        teacher.post(f"/api/class/{old_id}/end")
    # 오늘 수업 — 맞힌다 (판별 2)
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a, _student(app, 2) as b:
        ta = _join(a, class_id, "20261034", "김민지")
        _join(b, class_id, "20261077", "이서준")  # 답하지 않는다
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        _run_set(teacher, a, ta, class_id)
    today = teacher.get("/api/class/today", params={"track": "discrimination"}).json()
    assert today["class_id"] == class_id and today["class_name"] == "수어 기초"
    mine = {row["name"]: row["by_track"] for row in today["students"]}
    assert mine["20261034 김민지"]["discrimination"] == {"answered": 2, "correct": 2}
    assert mine["20261077 이서준"]["discrimination"] == {"answered": 0, "correct": 0}
    # 격자는 오늘 것만 — 대각선 밖(지난 수업의 오답)이 없다
    assert today["items"] == 2 and all(cell["diagonal"] for cell in today["cells"])
    every = teacher.get("/api/stats/confusion", params={"track": "discrimination"}).json()
    assert every["items"] == 3 and not all(cell["diagonal"] for cell in every["cells"])
    # 트랙은 합치지 않는다 · 학생 한 명으로 좁힌다 · 학생 기기는 못 본다
    assert teacher.get("/api/class/today", params={"track": "word"}).json()["items"] == 0
    assert teacher.get("/api/class/today", params={"track": "both"}).status_code == 400
    other = [r["learner_id"] for r in today["students"] if r["name"] == "20261077 이서준"][0]
    assert teacher.get("/api/class/today", params={"track": "discrimination", "learner_id": other}).json()["items"] == 0
    with _student(app, 3) as phone:
        assert phone.get("/api/class/today", params={"track": "discrimination"}).status_code == 403


def test_today_keeps_the_tracks_apart(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=1)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        _run_set(teacher, a, ta, class_id)
    disc = teacher.get("/api/class/today", params={"track": "discrimination"}).json()
    word = teacher.get("/api/class/today", params={"track": "word"}).json()
    assert (disc["items"], word["items"]) == (2, 1)
    assert disc["students"][0]["by_track"] == {
        "discrimination": {"answered": 2, "correct": 2}, "word": {"answered": 1, "correct": 1},
    }


def test_today_without_any_class_is_empty(teacher):
    today = teacher.get("/api/class/today", params={"track": "discrimination"}).json()
    assert today["class_id"] is None and today["students"] == [] and today["items"] == 0


def test_a_first_time_student_is_told_so_in_the_lobby(station, app, teacher):
    """대기실 "지난 수업 판별" 칸 — 첫 참여면 "첫 수업이에요" (§83). 다시 온 학번은 첫 참여가 아니다."""
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        assert a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()["first_time"] is True
    teacher.post(f"/api/class/{class_id}/end")
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        assert a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()["first_time"] is False


def test_the_live_view_counts_this_sets_answers_per_track(station, app, teacher):
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=1)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        done = _run_set(teacher, a, ta, class_id)
    assert done["judged_by_track"] == {"discrimination": 2, "word": 1}
    assert done["accuracy_by_track"] == {"discrimination": 1.0, "word": 1.0}


def test_the_class_end_summary_adds_every_set_but_the_set_end_shows_this_set(station, app, teacher):
    """학생 마지막 요약은 오늘 수업 전체(모든 세트) 합계, 세트 끝 요약은 이번 세트 (§86)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=1)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        for n in range(2):
            if n:  # 다음 세트는 새 계획으로 (한 계획은 한 번만 쓴다)
                plan_id = teacher.post("/api/agent/plan", json={"learner_name": "수어 기초 반", "request": "둘째 세트", "discrimination_items": 2, "word_items": 1}).json()["plan_id"]
            assert teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id}).status_code == 200
            _run_set(teacher, a, ta, class_id)
            me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
            assert me["summary"]["by_track"]["discrimination"]["answered"] == 2
        teacher.post(f"/api/class/{class_id}/end")
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
    assert me["phase"] == "finished"
    assert me["summary"]["by_track"]["discrimination"]["answered"] == 4
    assert me["summary"]["by_track"]["word"]["answered"] == 2  # 트랙은 따로 합친다
    assert me["response_ms"]["this_class"]["discrimination"] is not None


# --------------------------------------------------------------------------- #
# 순서를 어긴 누름 (후속 W · X)
# --------------------------------------------------------------------------- #

def test_next_while_answering_reveals_first_instead_of_skipping_the_answer(station, app, teacher):
    """[다음] 을 답 받는 중에 누르면 넘어가지 않고 정답 공개만 한다 — 학생이 정답을 본다 (§90)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        live = teacher.get(f"/api/class/{class_id}/live").json()
        assert live["phase"] == Phase.ANSWERING and live["seq"] == 1
        after = teacher.post(f"/api/class/{class_id}/next").json()
        assert (after["phase"], after["seq"]) == (Phase.REVEAL, 1)
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert me["phase"] == Phase.REVEAL and me["result"]["expected"] == live["item"]["letters"]
        # 한 번 더 누르면 그때 넘어간다
        assert teacher.post(f"/api/class/{class_id}/next").json()["seq"] == 2


def test_a_manual_control_during_auto_turns_auto_off(station, app, teacher):
    """자동 진행 중 직접 조작 — 자동을 멈추고 화면에 알린다 (§90)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        assert teacher.get(f"/api/class/{class_id}/live").json()["auto"] is True
        replay = teacher.post(f"/api/class/{class_id}/replay").json()
        assert replay["auto"] is False and replay["auto_stopped"] is True
        # 이미 꺼져 있으면 알리지 않는다
        assert teacher.post(f"/api/class/{class_id}/reveal").json()["auto_stopped"] is False


def test_a_demo_between_sets_reaches_students_and_ends_back_in_the_lobby(station, app, teacher):
    """세트 사이 글자 시범 (§93) — 학생 화면에도 뜨고, [시범 끝] 이면 시범이 사라진다(학생은 대기실). 끝낼 시범이 없을 때 눌러도 안전하다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        # 잘못된 순서 — 시범 전에 [시범 끝]
        assert teacher.post(f"/api/class/{class_id}/demo-end").status_code == 200
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        _run_set(teacher, a, ta, class_id)
        assert teacher.post(f"/api/class/{class_id}/demo-letter", json={"letter": "V", "hidden": False}).status_code == 200
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert me["phase"] == Phase.SET_DONE and me["demo"]["letter"] == "V"
        assert teacher.post(f"/api/class/{class_id}/demo-end").json()["demo"] is None
        me = a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()
        assert me["phase"] == Phase.SET_DONE and me["demo"] is None
        assert teacher.post(f"/api/class/{class_id}/demo-end").status_code == 200  # 두 번 눌러도
        # 학생 기기는 시범을 끝낼 수 없다 (교사 전용, R6)
        refused = a.post(f"/api/class/{class_id}/demo-end")
        assert refused.status_code == 403 and refused.json()["code"] == "TEACHER_ONLY"


def test_the_same_student_on_a_second_device_moves_and_the_first_device_stops(station, app, teacher):
    """같은 학번 · 이름이 다른 기기로 다시 들어오면 새 기기만 쓴다 (§94). 앞 기기의 답은 거부되고, 교사 ① 에 "기기 바꿈" 횟수."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as old_phone, _student(app, 2) as new_phone:
        old = _join(old_phone, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        new = _join(new_phone, class_id, "20261034", "김민지")
        assert new != old
        expected = teacher.get(f"/api/class/{class_id}/live").json()["item"]["letters"]
        # 잘못된 순서 — 옮긴 뒤 앞 기기로 답한다
        moved = old_phone.post(f"/api/class/{class_id}/answer", json={"token": old, "answer": expected})
        assert moved.status_code == 409 and moved.json()["code"] == "STUDENT_MOVED"
        assert new_phone.post(f"/api/class/{class_id}/answer", json={"token": new, "answer": expected}).status_code == 200
        live = teacher.get(f"/api/class/{class_id}/live").json()
    assert len(live["students"]) == 1 and live["students"][0]["device_changes"] == 1
    assert live["students"][0]["submitted"] is True


def test_ending_the_class_in_the_middle_of_a_set_still_counts_that_set(station, app, teacher):
    """세트 도중에 수업을 끝내면 그 세트도 센다 — 요약은 "2세트(마지막 세트는 중간에 끝냄)" (§96).
    세트를 끝낸 뒤 · 시작 전에 끝내면 중간에 끝낸 세트가 없다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        _run_set(teacher, a, ta, class_id)
        second = teacher.post("/api/agent/plan", json={
            "learner_name": "수어 기초 반", "request": "기본 세트", "discrimination_items": 2, "word_items": 0,
        }).json()["plan_id"]
        assert teacher.post(f"/api/class/{class_id}/start", json={"plan_id": second}).status_code == 200
        assert teacher.post(f"/api/class/{class_id}/end").status_code == 200
        live = teacher.get(f"/api/class/{class_id}/live").json()
    assert live["phase"] == Phase.FINISHED and live["sets_done"] == 1 and live["cut_set"] is True


def test_ending_a_class_after_stopping_the_hand_counts_the_cut_set(station, app, teacher):
    """[손 멈추기] 로 멈춘(paused) 세트에서 끝내도 중간에 끝낸 세트다 (§96)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=2, word=0)
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        assert teacher.post(f"/api/class/{class_id}/stop").status_code == 200
        assert teacher.get(f"/api/class/{class_id}/live").json()["phase"] == Phase.PAUSED
        teacher.post(f"/api/class/{class_id}/end")
        live = teacher.get(f"/api/class/{class_id}/live").json()
    assert live["sets_done"] == 0 and live["cut_set"] is True


def test_ending_the_class_between_sets_or_before_one_cuts_no_set(station, app, teacher):
    """잘못된 순서 — 세트를 시작하기 전 · 세트 끝에 [수업 끝내기] 를 눌러도 "중간에 끝냄" 은 없다 (§96)."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    assert teacher.post(f"/api/class/{class_id}/end").status_code == 200
    live = teacher.get(f"/api/class/{class_id}/live").json()
    assert live["sets_done"] == 0 and live["cut_set"] is False
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        _run_set(teacher, a, ta, class_id)
        teacher.post(f"/api/class/{class_id}/end")
        teacher.post(f"/api/class/{class_id}/end")  # 두 번 눌러도
        live = teacher.get(f"/api/class/{class_id}/live").json()
    assert live["sets_done"] == 1 and live["cut_set"] is False


def test_a_waiting_student_hears_at_once_when_a_classmate_joins(station, app, teacher):
    """대기실 "함께하는 친구 N명" 은 다른 학생이 들어올 때 바로 바뀐다 — 참여는 학생 채널에 인원(roster)을 보내고 학생 화면은 그 이벤트에 다시 읽는다 (Y2).
    잘못된 순서 — 같은 학생이 다른 기기로 다시 들어와도 인원은 늘지 않는다."""
    class_id, _plan = _open_and_plan(teacher)
    # 이벤트 허브는 마지막으로 기동한 클라이언트의 루프에 묶인다(실제 서버는 루프가 하나). 소켓을 여는 a 만 기동하고 b · c 는 요청만 보낸다
    b, c = _student(app, 2), _student(app, 3)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        with a.websocket_connect(f"/ws/class/{class_id}") as ws:
            inbox = queue.Queue()

            def read():
                while True:
                    try:
                        inbox.put(ws.receive_json())
                    except Exception as exc:  # 소켓이 닫혔다
                        inbox.put(exc)
                        return

            threading.Thread(target=read, daemon=True).start()

            def next_roster():
                while True:
                    try:
                        event = inbox.get(timeout=RECEIVE_TIMEOUT_SECONDS)
                    except queue.Empty:
                        pytest.fail("no roster event reached the waiting student")
                    assert not isinstance(event, Exception), event
                    if event.get("type") == "roster":
                        return event

            # 붙을 때 최근 이벤트(내가 들어온 인원 1)를 다시 받을 수 있다 — 2 가 올 때까지 읽는다
            _join(b, class_id, "20261035", "김민지")
            while next_roster()["count"] != 2:
                pass
            assert a.get(f"/api/class/{class_id}/me", params={"token": ta}).json()["students"] == 2
            while not inbox.empty():  # 앞서 쌓인 것(드물게 두 번 온 인원 2)을 비운다 — 아래 2 는 재참여가 보낸 것이어야 한다
                inbox.get_nowait()
            _join(c, class_id, "20261035", "김민지")  # 같은 학생이 다른 기기로
            assert next_roster()["count"] == 2


def test_a_stopped_drive_failing_late_does_not_pause_the_new_one(station, app, teacher, monkeypatch):
    """잘못된 순서 — [잠깐 멈추기] 직후 [보여주기] 를 누르면, 멈춘 앞 구동이 뒤늦게 실패해도 새 구동을 멈춤으로 되돌리지 않는다 (§103).
    직접 눌러 본 확인에서 [보여주기] 를 한 번 더 눌러야 했다."""
    import server.classroom as classroom_module

    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    room = station.classes[class_id]
    queued = []
    room._background = queued.append  # 구동을 바로 돌리지 않고 쌓아 둔다 — 순서를 테스트가 정한다
    real = classroom_module.drive_item
    calls = []

    def drive(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise SessionError("stopped by the teacher")  # 멈춘 앞 구동
        return real(*args, **kwargs)

    monkeypatch.setattr(classroom_module, "drive_item", drive)
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        assert teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id}).status_code == 200
        assert teacher.post(f"/api/class/{class_id}/stop").status_code == 200
        assert teacher.post(f"/api/class/{class_id}/present").status_code == 200
        assert len(queued) == 2
        queued[0]()  # 앞 구동이 이제야 실패한다
        assert room.phase == Phase.MOVING
        queued[1]()
        assert room.phase == Phase.ANSWERING


def test_ending_the_class_while_the_hand_moves_stops_it_and_tells_everyone(station, app, teacher, monkeypatch):
    """잘못된 순서 — 손이 움직이는 중에 [수업 끝내기]. 안전 자세 이동이 "움직이는 중" 으로 거부되면 즉시 정지로 손을 쉬게 하고,
    수업은 끝나고(200), 학생 채널에 끝 단계가 간다 (§103). 직접 눌러 본 확인에서 500 이 났다."""
    from server.device import DeviceBusyError

    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    room = station.classes[class_id]
    queued = []
    room._background = queued.append  # 구동을 돌리지 않는다 — 손이 움직이는 중인 채로 둔다
    with _student(app, 1) as a:
        token = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        assert room.phase == Phase.MOVING
        stops = []

        def busy():
            raise DeviceBusyError("device is already moving")

        monkeypatch.setattr(station.device, "safe", busy)
        real_stop = station.device.stop
        monkeypatch.setattr(station.device, "stop", lambda: (stops.append(1), real_stop()))
        response = teacher.post(f"/api/class/{class_id}/end")
        assert response.status_code == 200, response.text
        assert response.json()["phase"] == Phase.FINISHED and stops == [1]
        assert station.lock.holder() is None
        assert a.get(f"/api/class/{class_id}/me", params={"token": token}).json()["phase"] == Phase.FINISHED
        assert any(e.get("type") == "phase" and e.get("phase") == Phase.FINISHED for e in _students_events(station, class_id))
        # 끝내며 멈춘 그 구동이 이제 실패해도 끝난 수업의 교사 화면에 오류를 띄우지 않는다
        import server.classroom as classroom_module

        def refused(*args, **kwargs):
            raise SessionError("the motion was cancelled")

        monkeypatch.setattr(classroom_module, "drive_item", refused)
        queued[0]()
        teacher_events = list(station.hub._recent.get(class_channel(class_id, "teacher"), []))
        assert not any(e.get("type") == "error" for e in teacher_events)
        assert room.phase == Phase.FINISHED


def test_a_real_drive_failure_still_pauses_even_after_auto_was_toggled(station, app, teacher, monkeypatch):
    """§103 의 반대쪽 — 같은 구동이 실제로 실패하면(장치 · 게이트) 손이 움직이는 중에 자동을 켜고 껐더라도 멈춤 + 교사 오류 이벤트가 나간다.
    오래된 구동의 실패만 버린다."""
    import server.classroom as classroom_module

    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    room = station.classes[class_id]
    queued = []
    room._background = queued.append

    def drive(*args, **kwargs):
        raise SessionError("the device refused")

    monkeypatch.setattr(classroom_module, "drive_item", drive)
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": False})
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        assert room.phase == Phase.MOVING
        teacher.post(f"/api/class/{class_id}/auto", json={"enabled": True})  # 손이 움직이는 중에 자동을 켠다
        queued[0]()
    assert room.phase == Phase.PAUSED
    teacher_events = list(station.hub._recent.get(class_channel(class_id, "teacher"), []))
    assert any(e.get("type") == "error" for e in teacher_events)


# --------------------------------------------------------------------------- #
# 전각 학번 · 서버 재시작 · 세트 끝 타이머 (DECISIONS §107)
# --------------------------------------------------------------------------- #

def test_a_full_width_student_number_is_the_same_student_as_the_half_width_one(station, app, teacher):
    """§107 — 학번은 NFKC 로 반각으로 바꾼 뒤 ASCII 숫자만 받는다. "２００３" 은 "2003" 과 같은 학생이다.
    잘못된 경우 — NFKC 로도 ASCII 가 되지 않는 다른 문자 체계의 숫자는 받지 않는다."""
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a, _student(app, 2) as b:
        wide = _join(a, class_id, "２００３", "김민지")
        assert a.get(f"/api/class/{class_id}/me", params={"token": wide}).json()["student_no"] == "2003"
        narrow = _join(b, class_id, "2003", "김민지")  # 같은 학생이 다른 기기로 — 다시 참여
        assert a.get(f"/api/class/{class_id}/me", params={"token": wide}).json()["code"] == "STUDENT_MOVED"
        assert b.get(f"/api/class/{class_id}/me", params={"token": narrow}).json()["student_no"] == "2003"
        assert len(station.classes[class_id].students) == 1
        # 다른 이름으로 같은 학번(전각)은 막힌다 — 같은 학번이므로
        clash = b.post(f"/api/class/{class_id}/join", json={"student_no": "２００３", "name": "박하린"})
        assert clash.status_code == 409 and clash.json()["code"] == "STUDENT_NO_IN_USE"
        for bad in ("٢٠٠٣", "२००३", "2003a", "1234567890123"):
            refused = b.post(f"/api/class/{class_id}/join", json={"student_no": bad, "name": "가"})
            assert refused.status_code == 400 and refused.json()["code"] == "STUDENT_INVALID", bad
    with station.database.session() as db:
        names = [learner.name for learner in db.query(Learner).all()]
    assert "2003 김민지" in names and not any("２" in name for name in names)


def _restarted(station, config, clock, scheduler):
    """같은 DB 로 새 프로세스를 흉내 낸다 — 메모리의 수업은 없다."""
    return build_station(
        config_path=REAL_POSES,
        words_path=REAL_WORDS,
        database=station.database,
        device=MockDevice(config, sleep=clock.sleep),
        clock=clock,
        background=lambda work: work(),
        scheduler=scheduler,
    )


def test_a_restart_closes_the_previous_process_class_and_frees_the_hand(station, app, teacher, config, clock, scheduler):
    """§107 — 서버를 다시 켜면 이전 프로세스의 running 수업 세션(교사 · 학생 기록)을 aborted 로 닫고 그 락을 놓는다.
    [수업 열기] 가 60초 동안 LOCK_UNAVAILABLE 로 막히지 않는다. 락 만료 규칙은 그대로다(시계를 밀지 않는다)."""
    class_id, _plan = _open_and_plan(teacher)
    with _student(app, 1) as a:
        _join(a, class_id, "20261034", "김민지")
    room = station.classes[class_id]
    (student,) = room.students.values()
    teacher_id, record_id = room.teacher_session_id, student.session_id
    assert station.lock.holder() == teacher_id

    fresh = _restarted(station, config, clock, scheduler)
    with TestClient(create_app(fresh), client=TEACHER_PC) as again:
        with fresh.database.session() as db:
            for session_id in (teacher_id, record_id):
                row = db.get(TrainingSession, session_id)
                assert row.status == "aborted" and row.ended_at is not None, session_id
        assert fresh.lock.holder() is None
        opened = again.post("/api/class", json={"name": "다시"})
        assert opened.status_code == 201, opened.text


def test_a_restart_leaves_a_one_to_one_lock_and_this_process_class_alone(station, app, teacher, config, clock, scheduler):
    """§107 잘못된 경우 — 락이 수업이 아닌 세션(1:1)에 물려 있으면 놓지 않는다(만료 규칙에 맡긴다).
    이 프로세스가 들고 있는 수업의 세션은 기동 정리가 건드리지 않는다."""
    class_id, _plan = _open_and_plan(teacher)
    room = station.classes[class_id]
    assert station.close_orphaned_classes() == []
    with station.database.session() as db:
        assert db.get(TrainingSession, room.teacher_session_id).status == "running"
    assert station.lock.holder() == room.teacher_session_id

    teacher.post(f"/api/class/{class_id}/end")
    with station.database.session() as db:
        one = TrainingSession(learner_id=None, status="running", source="training", started_at=clock())
        db.add(one)
        db.commit()
        one_id = one.id
    station.lock.acquire(one_id)
    fresh = _restarted(station, config, clock, scheduler)
    assert fresh.close_orphaned_classes() == []
    assert fresh.lock.holder() == one_id


def test_ending_the_class_while_the_set_end_rests_the_hand_does_not_break_the_timer(station, app, teacher, scheduler, caplog):
    """§107 — 세트 끝 직전에 수업을 끝내면 end() 의 정지가 _finish_set 의 안전 자세를 취소한다(DeviceCancelledError).
    타이머 스레드에서 잡히지 않은 예외로 남지 않고 info 로그만 남는다. 수업은 끝난 채이고(세트 끝으로 되돌아가지 않는다) 손은 놓인다."""
    import logging

    from server.device import DeviceCancelledError

    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    with _student(app, 1) as a:
        ta = _join(a, class_id, "20261034", "김민지")
        teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
        live = teacher.get(f"/api/class/{class_id}/live").json()
        # 모두 답했다 — 자동 진행이 공개하고 [다음] 을 예약했다. 마지막 문항이라 그 [다음] 이 세트 끝이다
        a.post(f"/api/class/{class_id}/answer", json={"token": ta, "answer": live["item"]["letters"]})
    room = station.classes[class_id]
    assert room.phase == Phase.REVEAL
    device = station.device
    original = device.safe
    calls = []

    def safe_then_cancelled():
        calls.append("safe")
        if len(calls) == 1:
            device.safe = original
            room.end()  # 교사가 그 순간 [수업 끝내기] — 손을 멈춘다
            raise DeviceCancelledError("the motion was cancelled by stop")
        return original()

    device.safe = safe_then_cancelled
    with caplog.at_level(logging.INFO, logger="server.classroom"):
        scheduler.fire()  # 예외가 타이머 밖으로 나가지 않는다 (지난 답 시간 타이머는 스스로 무시한다)
    assert calls == ["safe"]
    assert room.phase == Phase.FINISHED
    assert station.lock.holder() is None
    assert any("cancelled" in record.getMessage() for record in caplog.records)


def test_a_set_end_after_the_class_ended_does_nothing(station, app, teacher):
    """§107 잘못된 경우 — 수업이 끝난 뒤 늦게 온 세트 끝은 단계를 세트 끝으로 되돌리지 않고 세트 수도 늘리지 않는다."""
    class_id, plan_id = _open_and_plan(teacher, discrimination=1, word=0)
    teacher.post(f"/api/class/{class_id}/start", json={"plan_id": plan_id})
    room = station.classes[class_id]
    teacher.post(f"/api/class/{class_id}/end")
    sets = room.sets_done
    room._finish_set()
    assert room.phase == Phase.FINISHED and room.sets_done == sets
