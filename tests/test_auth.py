"""교사 인증 — 핏샘 v2 명세서 2장 · 9장 1번, DECISIONS §67.

학생 기기(교사 PC 가 아닌 주소)는 구동 · 승인 · 장치 · 기록 API 를 부를 수 없다. 교사
로그인은 교사 PC 자신에서만 되고, 다른 주소는 비밀번호가 맞아도 거부된다.
"""

from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from server import auth
from server.auth import COOKIE_NAME, TeacherAuth
from server.db import Database
from server.device.mock import MockDevice
from server.routes import build_station, create_app
from server.routes.events import MCP_LOG_CHANNEL
from tests.conftest import REAL_POSES, REAL_WORDS

STUDENT_DEVICE = ("192.168.0.23", 51000)
TEACHER_PC = ("127.0.0.1", 51001)


@pytest.fixture
def station(config, clock):
    return build_station(
        config_path=REAL_POSES,
        words_path=REAL_WORDS,
        database=Database.in_memory(),
        device=MockDevice(config, sleep=clock.sleep),
        clock=clock,
        background=lambda work: work(),
        auth=TeacherAuth(password="correct horse"),
    )


@pytest.fixture
def app(station):
    return create_app(station)


def _blocked(station):
    return [e for e in station.hub._recent.get(MCP_LOG_CHANNEL, []) if e.get("type") == "blocked"]


def test_the_teacher_pc_is_only_the_loopback_address():
    """실제 서버에서 교사 PC 로 보는 주소는 루프백 둘뿐이다. 테스트용 이름은 들어 있지 않다."""
    assert auth.TEACHER_PC_HOSTS == frozenset({"127.0.0.1", "::1"})
    assert "testclient" not in auth.TEACHER_PC_HOSTS


DRIVE_AND_ADMIN = [
    ("POST", "/api/device/stop", None),
    ("POST", "/api/device/reset", None),
    ("POST", "/api/sessions", {"learner_name": "누구"}),
    ("POST", "/api/sessions/1/present", None),
    ("POST", "/api/sessions/1/sequence", {"letters": "VW"}),
    ("POST", "/api/sessions/1/demo-letter", {"letter": "V"}),
    ("POST", "/api/study-sessions", {}),
    ("POST", "/api/agent/plan", {"learner_name": "x", "request": "y"}),
    ("POST", "/api/agent/plans/1/approve", None),
    ("POST", "/api/class", {"name": "수어 기초"}),
    ("POST", "/api/class/1/start", {"plan_id": 1}),
    ("POST", "/api/class/1/present", None),
    ("POST", "/api/class/1/demo-letter", {"letter": "V"}),
    ("POST", "/api/class/1/reveal", None),
    ("GET", "/api/class/1/live", None),
    ("POST", "/api/mcp-log", {"type": "tool_call"}),
    # 다른 학생 기록 · 혼동 행렬도 교사 것이다
    ("GET", "/api/learners/20261034%20김민지/progress", None),
    ("GET", "/api/learners", None),
    ("GET", "/api/stats/confusion?track=discrimination", None),
    ("GET", "/api/device/status", None),
]


@pytest.mark.parametrize("method,path,body", DRIVE_AND_ADMIN)
def test_a_student_device_cannot_drive_approve_or_read_records(station, app, method, path, body):
    with TestClient(app, client=STUDENT_DEVICE) as student:
        response = student.request(method, path, json=body)
    assert response.status_code == 403, (path, response.text)
    assert response.json()["code"] == "TEACHER_ONLY"
    blocked = _blocked(station)
    assert blocked and blocked[-1]["reason"] == "TEACHER_ONLY"
    assert unquote(path.split("?")[0]) in blocked[-1]["name"]


def test_a_student_device_cannot_open_the_teacher_sockets(app):
    from starlette.websockets import WebSocketDisconnect

    with TestClient(app, client=STUDENT_DEVICE) as student:
        for path in ("/ws/device", "/ws/mcp-log", "/ws/session/1"):
            with pytest.raises(WebSocketDisconnect):
                with student.websocket_connect(path) as ws:
                    ws.receive_json()


def test_the_teacher_login_refuses_other_addresses_even_with_the_right_password(station, app):
    with TestClient(app, client=STUDENT_DEVICE) as student:
        response = student.post("/api/auth/teacher", json={"password": "correct horse"})
        assert response.status_code == 403
        assert response.json()["code"] == "TEACHER_PC_ONLY"
        assert COOKIE_NAME not in response.cookies
        # 쿠키가 없으니 여전히 막힌다.
        assert student.post("/api/device/stop").status_code == 403
        assert student.get("/api/auth/whoami").json() == {
            "teacher_pc": False, "teacher": False, "password_required": True,
        }
    assert any(e["reason"] == "TEACHER_PC_ONLY" for e in _blocked(station))


def test_the_teacher_logs_in_on_the_teacher_pc(app):
    with TestClient(app, client=TEACHER_PC) as teacher:
        wrong = teacher.post("/api/auth/teacher", json={"password": "nope"})
        assert wrong.status_code == 401 and wrong.json()["code"] == "TEACHER_PASSWORD"
        right = teacher.post("/api/auth/teacher", json={"password": "correct horse"})
        assert right.status_code == 200
        assert teacher.get("/api/auth/whoami").json()["teacher"] is True
        assert teacher.post("/api/device/stop").status_code == 200


def test_without_a_password_set_any_value_passes_on_the_teacher_pc(config, clock):
    station = build_station(
        config_path=REAL_POSES, words_path=REAL_WORDS, database=Database.in_memory(),
        device=MockDevice(config, sleep=clock.sleep), clock=clock,
        background=lambda work: work(), auth=TeacherAuth(password=None),
    )
    with TestClient(create_app(station), client=TEACHER_PC) as teacher:
        assert teacher.post("/api/auth/teacher", json={"password": "아무거나"}).status_code == 200
    with TestClient(create_app(station), client=STUDENT_DEVICE) as student:
        assert student.post("/api/auth/teacher", json={"password": ""}).status_code == 403


def test_student_routes_stay_open_to_student_devices(app):
    with TestClient(app, client=STUDENT_DEVICE) as student:
        assert student.get("/api/letters").status_code == 200
        missing = student.get("/api/class/current")
        assert missing.status_code == 404 and missing.json()["code"] == "CLASS_NOT_FOUND"
        # 정적 화면은 누구나 받는다 (학생 화면 · 첫 화면)
        assert student.get("/join.html").status_code == 200
        assert student.get("/index.html").status_code == 200


def test_the_password_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv(auth.PASSWORD_ENV, "s3cret")
    assert TeacherAuth.from_env().check_password("s3cret")
    assert not TeacherAuth.from_env().check_password("other")
    monkeypatch.delenv(auth.PASSWORD_ENV)
    assert TeacherAuth.from_env().check_password("anything")


def test_an_unpatched_auth_does_not_treat_the_test_client_as_the_teacher_pc():
    """conftest 의 선언 없이 만든 판정은 `"testclient"` 를 교사 PC 로 보지 않는다."""

    class Conn:
        class client:
            host = "testclient"

    real = TeacherAuth(teacher_hosts=auth.TEACHER_PC_HOSTS)
    assert not real.is_teacher_pc(Conn())
    Conn.client.host = "127.0.0.1"
    assert real.is_teacher_pc(Conn())
