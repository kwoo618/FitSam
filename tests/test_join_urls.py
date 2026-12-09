"""학생 접속 주소 고르기 — ① 수업 열기의 주소 · QR (DECISIONS §69).

교사 PC 에 가상 어댑터(Hyper-V, VMware 등)가 있으면 주소가 여럿이다. 예전에는 글자 순으로
정렬해 첫 주소를 QR 로 냈고, 가상 어댑터 주소가 앞서면 학생이 닿지 못하는 QR 이 나왔다.
이제 `FITSAM_JOIN_HOST` → 기본 경로 어댑터 → 나머지(OS 순서) 이고, 교사가 화면에서 고른다.
"""

import re
import socket

import pytest
from fastapi.testclient import TestClient

from server import auth
from server.db import Database
from server.device.mock import MockDevice
from server.routes import api, build_station, create_app
from tests.conftest import REAL_POSES, REAL_WORDS
from tests.conftest import REPO_ROOT

PAGE = REPO_ROOT / "web" / "station.html"

TEACHER_PC = ("127.0.0.1", 54000)
# 가상 어댑터 주소가 글자 순으로 기본 경로 주소보다 앞선다 ("172…" < "192…").
VIRTUAL = "172.24.80.1"
OTHER_VIRTUAL = "192.168.126.1"
DEFAULT_ROUTE = "192.168.0.7"


@pytest.fixture(autouse=True)
def no_join_host(monkeypatch):
    monkeypatch.delenv(auth.JOIN_HOST_ENV, raising=False)


@pytest.fixture
def adapters(monkeypatch):
    """이 PC 의 어댑터 — OS 가 가상 어댑터를 먼저 준다. 기본 경로는 `DEFAULT_ROUTE` 쪽이다."""
    listed = [VIRTUAL, OTHER_VIRTUAL, DEFAULT_ROUTE, "127.0.0.1"]

    def fake_getaddrinfo(host, port, family=0, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 0)) for a in listed]

    monkeypatch.setattr(api.socket, "getaddrinfo", fake_getaddrinfo)
    route = {"address": DEFAULT_ROUTE}
    monkeypatch.setattr(api, "default_route_address", lambda: route["address"])
    return route


@pytest.fixture
def teacher(config, clock):
    station = build_station(
        config_path=REAL_POSES,
        words_path=REAL_WORDS,
        database=Database.in_memory(),
        device=MockDevice(config, sleep=clock.sleep),
        clock=clock,
        background=lambda work: work(),
    )
    with TestClient(create_app(station), client=TEACHER_PC) as client:
        yield client


def _hosts(teacher):
    opened = teacher.post("/api/class", json={"name": "수어 기초"})
    assert opened.status_code == 201, opened.text
    return [re.match(r"^http://([^/:]+)", url).group(1) for url in opened.json()["join_urls"]]


def test_the_default_route_address_comes_first_even_if_a_virtual_one_sorts_ahead(adapters, teacher):
    assert sorted([VIRTUAL, DEFAULT_ROUTE])[0] == VIRTUAL  # 전제: 글자 순이면 가상 어댑터가 첫째
    hosts = _hosts(teacher)
    assert hosts[0] == DEFAULT_ROUTE
    # 나머지는 OS 가 준 순서 그대로, 한 번씩. 루프백은 없다.
    assert hosts == [DEFAULT_ROUTE, VIRTUAL, OTHER_VIRTUAL]


def test_without_a_default_route_the_adapter_list_is_kept_in_os_order(adapters, teacher):
    adapters["address"] = None
    assert _hosts(teacher) == [VIRTUAL, OTHER_VIRTUAL, DEFAULT_ROUTE]


def test_fitsam_join_host_comes_first(adapters, teacher, monkeypatch):
    monkeypatch.setenv(auth.JOIN_HOST_ENV, " Teacher-PC.local ")
    assert _hosts(teacher) == ["teacher-pc.local", DEFAULT_ROUTE, VIRTUAL, OTHER_VIRTUAL]


@pytest.mark.parametrize("bad", ["", "   ", "http://x/", "a b", "-x", "x:8000"])
def test_a_malformed_join_host_is_ignored(adapters, teacher, monkeypatch, bad):
    monkeypatch.setenv(auth.JOIN_HOST_ENV, bad)
    assert _hosts(teacher)[0] == DEFAULT_ROUTE


def test_the_configured_join_host_passes_the_host_check(teacher, monkeypatch):
    """`FITSAM_JOIN_HOST` 로 낸 주소로 학생이 들어오면 Host 검사(§68)에 걸리지 않아야 한다."""
    monkeypatch.setattr(auth, "lan_addresses", lambda: frozenset())
    assert teacher.get("/api/auth/whoami", headers={"Host": "teacher-pc.local"}).status_code == 403
    monkeypatch.setenv(auth.JOIN_HOST_ENV, "teacher-pc.local")
    assert teacher.get("/api/auth/whoami", headers={"Host": "teacher-pc.local:8000"}).status_code == 200


class _FakeSocket:
    def __init__(self, address=None, fail=False):
        self.address, self.fail = address, fail
        self.calls = []

    def __call__(self, family, kind):
        self.calls.append(("socket", family, kind))
        return self

    def connect(self, target):
        self.calls.append(("connect", target))
        if self.fail:
            raise OSError("network is unreachable")

    def getsockname(self):
        return (self.address, 50000)

    def close(self):
        self.calls.append(("close",))

    def send(self, *args):
        raise AssertionError("default_route_address must not send")

    sendto = sendall = send


def test_the_default_route_is_read_from_a_udp_socket_without_sending(monkeypatch):
    fake = _FakeSocket("192.168.0.7")
    monkeypatch.setattr(auth.socket, "socket", fake)
    assert auth.default_route_address() == "192.168.0.7"
    assert fake.calls[0] == ("socket", socket.AF_INET, socket.SOCK_DGRAM)
    assert [c[0] for c in fake.calls] == ["socket", "connect", "close"]


@pytest.mark.parametrize("fake", [_FakeSocket(fail=True), _FakeSocket("0.0.0.0"), _FakeSocket("127.0.0.1")])
def test_no_default_route_means_none(monkeypatch, fake):
    monkeypatch.setattr(auth.socket, "socket", fake)
    assert auth.default_route_address() is None
    assert fake.calls[-1] == ("close",)


def test_the_teacher_page_lets_the_teacher_pick_the_address_and_the_qr_follows():
    text = PAGE.read_text(encoding="utf-8")
    assert 'id="joinPick"' in text
    # 글자 순 정렬도, "QR 은 첫 주소" 고정도 없다. QR 은 고른 주소다.
    render = text[text.index("function renderClass()"):text.index("function renderJoinPick(")]
    assert "urls[0] ||" in render  # 고른 것이 없을 때만 서버 순서의 첫 주소
    assert "renderQr(chosen)" in render
    assert "room.pickedUrl" in render
    assert ".sort(" not in render


def test_every_listed_join_address_passes_the_host_check(teacher, monkeypatch):
    """목록(QR 포함)에 나온 주소로 들어온 학생이 Host 검사(§68)에 막히지 않는다 — 기본 경로 주소가
    `getaddrinfo` 목록에 없어도."""
    listed = [VIRTUAL, OTHER_VIRTUAL]
    monkeypatch.setattr(
        api.socket, "getaddrinfo",
        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (x, 0)) for x in listed],
    )
    monkeypatch.setattr(api, "default_route_address", lambda: DEFAULT_ROUTE)
    monkeypatch.setattr(auth, "default_route_address", lambda: DEFAULT_ROUTE)
    monkeypatch.setenv(auth.JOIN_HOST_ENV, "teacher-pc.local")
    hosts = _hosts(teacher)
    assert hosts == ["teacher-pc.local", DEFAULT_ROUTE, VIRTUAL, OTHER_VIRTUAL]
    for host in hosts:
        response = teacher.get("/api/auth/whoami", headers={"Host": f"{host}:8000"})
        assert response.status_code == 200, (host, response.text)


# --------------------------------------------------------------------------- #
# 첫 화면 아래 접속 주소 — 교사 PC 에서는 학생 주소(첫 주소)를 적는다 (후속 P2-7)
# --------------------------------------------------------------------------- #

def test_whoami_gives_the_teacher_pc_the_first_join_address(adapters, teacher):
    me = teacher.get("/api/auth/whoami").json()
    assert me["teacher_pc"] is True
    assert re.match(r"^http://([^/:]+)", me["join_url"]).group(1) == DEFAULT_ROUTE


def test_whoami_gives_a_student_device_no_join_address(adapters, config, clock):
    station = build_station(
        config_path=REAL_POSES, words_path=REAL_WORDS, database=Database.in_memory(),
        device=MockDevice(config, sleep=clock.sleep), clock=clock, background=lambda work: work(),
    )
    with TestClient(create_app(station), client=("192.168.0.23", 51000)) as student:
        me = student.get("/api/auth/whoami").json()
    assert "join_url" not in me and "class_run" not in me


def test_the_home_page_shows_the_join_address_instead_of_loopback():
    home = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'if (me.join_url) el("address").textContent' in home
    # 교사 칩은 노랑 (시안)
    assert 'class="pill teacherPill"' in home
    assert ".pill.teacherPill { background: var(--yellow)" in home


# --------------------------------------------------------------------------- #
# ① 수업 준비 정리 (DECISIONS §80, 후속 U5)
# --------------------------------------------------------------------------- #

def test_whoami_says_whether_this_is_the_class_run(adapters, teacher, monkeypatch):
    monkeypatch.delenv("FITSAM_CLASS_RUN", raising=False)
    assert teacher.get("/api/auth/whoami").json()["class_run"] is False
    monkeypatch.setenv("FITSAM_CLASS_RUN", "1")
    assert teacher.get("/api/auth/whoami").json()["class_run"] is True


def test_the_run_script_marks_the_class_run_and_passes_the_gateway_address():
    script = (REPO_ROOT / "scripts" / "run_class.ps1").read_text(encoding="utf-8-sig")
    assert '$env:FITSAM_CLASS_RUN = "1"' in script
    assert "IPv4DefaultGateway" in script and "$env:FITSAM_JOIN_HOST =" in script
    # 이미 정해 둔 주소는 덮지 않는다
    assert "if (-not $env:FITSAM_JOIN_HOST)" in script
    assert script.index('$env:FITSAM_CLASS_RUN = "1"') < script.index("-m uvicorn")


def test_the_setup_shows_one_address_folds_the_rest_and_warns_on_a_loopback_run():
    text = PAGE.read_text(encoding="utf-8")
    roster = text[text.index('aria-labelledby="rosterTitle"'):text.index('id="classStartBtn"')]
    # QR 은 들어온 학생과 같은 카드 · 같은 줄
    assert 'class="joinRow"' in roster and 'id="qrCanvas"' in roster and 'id="roster"' in roster
    # 첫 주소 하나만 보이고 나머지는 "다른 주소" 접기 안
    more = roster[roster.index('id="joinMore"'):roster.index("</details>")]
    assert "<summary>다른 주소</summary>" in more and 'id="joinPick"' in more
    assert 'id="classRunWarn"' in text and "지금은 학생 기기가 접속할 수 없는 실행입니다" in text
    assert 'el("classRunWarn").hidden = me.class_run !== false;' in text
    # 수업이 붙고 · 끝나고 · 세트가 바뀌면 로봇손 상태를 다시 읽는다
    detach = text[text.index("function detachClass("):]
    assert "loadStation();" in detach[:detach.index("\n}\n")]
    refresh = text[text.index("async function refreshClass("):]
    refresh = refresh[:refresh.index("\n}\n")]
    assert 'room.live.phase !== room.lastPhase && ["lobby", "set_done"].includes(room.live.phase)' in refresh
    assert "loadStation();" in refresh
