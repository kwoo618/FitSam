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


def test_without_a_password_set_the_default_0000_is_checked_on_the_teacher_pc(config, clock, monkeypatch):
    """환경변수가 없으면 기본 비밀번호 0000 (DECISIONS §108). 다른 값은 거부, 학생 기기는 0000 이어도 거부."""
    monkeypatch.delenv(auth.PASSWORD_ENV, raising=False)
    station = build_station(
        config_path=REAL_POSES, words_path=REAL_WORDS, database=Database.in_memory(),
        device=MockDevice(config, sleep=clock.sleep), clock=clock,
        background=lambda work: work(), auth=TeacherAuth.from_env(),
    )
    with TestClient(create_app(station), client=TEACHER_PC) as teacher:
        assert teacher.get("/api/auth/whoami").json()["password_required"] is True
        wrong = teacher.post("/api/auth/teacher", json={"password": "아무거나"})
        assert wrong.status_code == 401 and wrong.json()["code"] == "TEACHER_PASSWORD"
        assert teacher.post("/api/auth/teacher", json={"password": ""}).status_code == 401
        assert teacher.post("/api/auth/teacher", json={"password": "0000"}).status_code == 200
    with TestClient(create_app(station), client=STUDENT_DEVICE) as student:
        assert student.post("/api/auth/teacher", json={"password": "0000"}).status_code == 403


def test_student_routes_stay_open_to_student_devices(app):
    with TestClient(app, client=STUDENT_DEVICE) as student:
        assert student.get("/api/letters").status_code == 200
        missing = student.get("/api/class/current")
        assert missing.status_code == 404 and missing.json()["code"] == "CLASS_NOT_FOUND"
        # 정적 화면은 누구나 받는다 (학생 화면 · 첫 화면)
        assert student.get("/join.html").status_code == 200
        assert student.get("/index.html").status_code == 200


def test_the_first_address_sends_other_devices_to_join(app):
    """첫 화면 `/` (§104 AA1) — 교사 PC 는 교사 로그인(`index.html`), 교사 PC 가 아닌 기기는 학생 참여 화면(`/join`).
    안내일 뿐이다 — 학생 기기가 `index.html` 을 직접 열어도 받기는 하지만(위 테스트) 교사가 되지는 못한다."""
    with TestClient(app, client=STUDENT_DEVICE) as student:
        response = student.get("/", follow_redirects=False)
        assert response.status_code in (302, 307) and response.headers["location"] == "/join"
        assert student.get("/").url.path == "/join.html"
    with TestClient(app, client=TEACHER_PC) as pc:
        response = pc.get("/", follow_redirects=False)
        assert response.headers["location"] == "/index.html"


def test_the_password_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv(auth.PASSWORD_ENV, "s3cret")
    assert TeacherAuth.from_env().check_password("s3cret")
    assert not TeacherAuth.from_env().check_password("other")
    monkeypatch.delenv(auth.PASSWORD_ENV)
    assert TeacherAuth.from_env().check_password(auth.DEFAULT_PASSWORD)
    assert auth.DEFAULT_PASSWORD == "0000"
    assert not TeacherAuth.from_env().check_password("anything")
    # 빈 값도 "없음" 으로 본다 — 확인 없이 통과하지 않는다
    monkeypatch.setenv(auth.PASSWORD_ENV, "")
    assert TeacherAuth.from_env().check_password("0000")
    assert not TeacherAuth.from_env().check_password("")


def test_an_unpatched_auth_does_not_treat_the_test_client_as_the_teacher_pc():
    """conftest 의 선언 없이 만든 판정은 `"testclient"` 를 교사 PC 로 보지 않는다."""

    class Conn:
        class client:
            host = "testclient"

    real = TeacherAuth(teacher_hosts=auth.TEACHER_PC_HOSTS)
    assert not real.is_teacher_pc(Conn())
    Conn.client.host = "127.0.0.1"
    assert real.is_teacher_pc(Conn())


# ---- 교사 판정 좁히기 (DECISIONS §68) -------------------------------------------------
# TestClient 는 `Host: testserver` 를 보낸다. 이 서버 자신의 Origin 은 아래 값이다.
SELF_ORIGIN = "http://testserver"
OTHER_SITE = "http://evil.example"


def _teacher_cookie(app):
    with TestClient(app, client=TEACHER_PC) as teacher:
        response = teacher.post("/api/auth/teacher", json={"password": "correct horse"})
        assert response.status_code == 200
        return response.cookies[COOKIE_NAME]


def test_loopback_with_another_sites_origin_and_no_cookie_is_refused(station, app):
    """교사 PC 브라우저에서 연 다른 사이트가 보낸 요청 — 루프백이어도 막고 기록한다."""
    with TestClient(app, client=TEACHER_PC) as browser:
        response = browser.post("/api/device/stop", headers={"Origin": OTHER_SITE})
    assert response.status_code == 403
    assert response.json()["code"] == "FOREIGN_ORIGIN"
    blocked = _blocked(station)
    assert blocked[-1]["reason"] == "FOREIGN_ORIGIN" and "/api/device/stop" in blocked[-1]["name"]


def test_loopback_without_browser_headers_passes_without_a_cookie(app):
    """MCP 서버처럼 Origin · Sec-Fetch-Site 가 없는 교사 PC 의 요청은 쿠키 없이 통과한다."""
    with TestClient(app, client=TEACHER_PC) as mcp:
        assert mcp.post("/api/device/stop").status_code == 200
        assert mcp.get("/api/auth/whoami").json()["teacher"] is True


def test_loopback_with_its_own_origin_and_the_cookie_passes(app):
    cookie = _teacher_cookie(app)
    with TestClient(app, client=TEACHER_PC) as browser:
        # 쿠키 없는 브라우저 요청은 같은 사이트라도 교사가 아니다
        bare = browser.post("/api/device/stop", headers={"Origin": SELF_ORIGIN})
        assert bare.status_code == 403 and bare.json()["code"] == "TEACHER_ONLY"
        browser.cookies.set(COOKIE_NAME, cookie)
        ok = browser.post("/api/device/stop", headers={"Origin": SELF_ORIGIN})
        assert ok.status_code == 200, ok.text
        fetched = browser.get("/api/device/status", headers={"Sec-Fetch-Site": "same-origin"})
        assert fetched.status_code == 200


def test_a_student_address_with_the_teacher_cookie_is_refused(station, app):
    cookie = _teacher_cookie(app)
    with TestClient(app, client=STUDENT_DEVICE) as student:
        student.cookies.set(COOKIE_NAME, cookie)
        response = student.post("/api/device/stop", headers={"Origin": SELF_ORIGIN})
        assert response.status_code == 403 and response.json()["code"] == "TEACHER_ONLY"
        assert student.post("/api/device/stop").status_code == 403
        assert student.get("/api/auth/whoami").json()["teacher"] is False
    assert _blocked(station)[-1]["reason"] == "TEACHER_ONLY"


def test_cross_site_fetch_metadata_is_refused_even_with_the_cookie(app):
    """Origin 이 없는 다른 사이트 요청(GET 이미지 등)도 Sec-Fetch-Site 로 막는다."""
    cookie = _teacher_cookie(app)
    with TestClient(app, client=TEACHER_PC) as browser:
        browser.cookies.set(COOKIE_NAME, cookie)
        for site in ("cross-site", "same-site"):
            response = browser.get("/api/device/status", headers={"Sec-Fetch-Site": site})
            assert response.status_code == 403 and response.json()["code"] == "FOREIGN_ORIGIN"
        evil = browser.post("/api/device/stop", headers={"Origin": OTHER_SITE})
        assert evil.status_code == 403 and evil.json()["code"] == "FOREIGN_ORIGIN"
        null = browser.post("/api/device/stop", headers={"Origin": "null"})
        assert null.status_code == 403 and null.json()["code"] == "FOREIGN_ORIGIN"


def test_another_sites_origin_is_refused_on_student_routes_too(station, app):
    """학생 로그인 · 참여 경로도 다른 사이트에서 부를 수 없다 (교사 로그인 CSRF 포함)."""
    with TestClient(app, client=TEACHER_PC) as browser:
        login = browser.post(
            "/api/auth/teacher", json={"password": "correct horse"}, headers={"Origin": OTHER_SITE}
        )
        assert login.status_code == 403 and login.json()["code"] == "FOREIGN_ORIGIN"
        assert COOKIE_NAME not in login.cookies
    with TestClient(app, client=STUDENT_DEVICE) as student:
        assert student.get("/api/letters", headers={"Origin": OTHER_SITE}).status_code == 403
        assert student.get("/api/letters", headers={"Origin": SELF_ORIGIN}).status_code == 200


def test_a_host_header_that_is_not_this_server_is_refused(station, app):
    """DNS 리바인딩 — 다른 이름으로 들어온 요청은 루프백 · 비브라우저라도 막는다."""
    with TestClient(app, client=TEACHER_PC) as client:
        response = client.post("/api/device/stop", headers={"Host": "evil.example"})
        assert response.status_code == 403 and response.json()["code"] == "FOREIGN_HOST"
        for name in ("127.0.0.1:8000", "localhost:8000", "[::1]:8000"):
            assert client.post("/api/device/stop", headers={"Host": name}).status_code == 200, name
    assert any(e["reason"] == "FOREIGN_HOST" for e in _blocked(station))


def test_the_server_names_are_loopback_names_plus_the_lan_addresses():
    """실제 서버가 받는 `Host` 는 루프백 이름 셋 + 이 PC 의 LAN 주소다. 테스트용 이름은 없다."""
    assert auth.LOCAL_NAMES == frozenset({"127.0.0.1", "localhost", "::1"})
    assert "testserver" not in auth.LOCAL_NAMES

    class Conn:
        def __init__(self, host):
            self.headers = {"host": host}

    real = TeacherAuth(lan_reader=lambda: frozenset({"192.168.0.10"}))
    assert real.host_allowed(Conn("192.168.0.10:8000"))
    assert real.host_allowed(Conn("localhost:8000"))
    assert not real.host_allowed(Conn("192.168.0.11:8000"))
    assert not real.host_allowed(Conn("evil.example"))
    assert not real.host_allowed(Conn(""))


def test_sockets_use_the_same_rules(station, app):
    from starlette.websockets import WebSocketDisconnect

    cookie = _teacher_cookie(app)
    with TestClient(app, client=TEACHER_PC) as browser:
        # 다른 사이트의 페이지가 학생 소켓에 붙는 것도 막는다
        for path in ("/ws/device", "/ws/class/1"):
            with pytest.raises(WebSocketDisconnect):
                with browser.websocket_connect(path, headers={"Origin": OTHER_SITE}) as ws:
                    ws.receive_json()
        # 자기 Origin 이어도 쿠키 없는 브라우저는 교사 소켓에 못 붙는다
        with pytest.raises(WebSocketDisconnect):
            with browser.websocket_connect("/ws/device", headers={"Origin": SELF_ORIGIN}) as ws:
                ws.receive_json()
        browser.cookies.set(COOKIE_NAME, cookie)
        with browser.websocket_connect("/ws/device", headers={"Origin": SELF_ORIGIN}) as ws:
            assert ws.receive_json()
    reasons = {e["reason"] for e in _blocked(station)}
    assert {"FOREIGN_ORIGIN", "TEACHER_ONLY"} <= reasons


def test_pages_send_a_browser_without_the_teacher_cookie_to_the_first_screen(app):
    """교사 화면은 로그인 안 된 브라우저를 첫 화면으로 보내고, 첫 화면의 사용 가이드 링크는
    교사로 들어온 브라우저에만 보인다 (§68 — 로그인 전에는 그 링크가 되돌아오는 길이 된다)."""
    with TestClient(app, client=TEACHER_PC) as client:
        station_page = client.get("/station.html").text
        index_page = client.get("/index.html").text
    assert 'fetch("/api/auth/whoami")' in station_page
    assert 'if (!me.teacher) location.replace("/");' in station_page
    assert '<span id="opsLink" hidden>' in index_page
    assert 'el("opsLink").hidden = !me.teacher;' in index_page
