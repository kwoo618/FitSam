"""교사 인증 — 시연용 임시 인증 (핏샘 v2 명세서 2장, DECISIONS §67).

**교체 지점은 이 파일 하나다.** 정식 인증을 붙일 때 여기만 바꾼다.

규칙
- 교사 로그인(`POST /api/auth/teacher`)은 **교사 PC 자신**(루프백 주소)에서 온 요청만 받는다.
  학생 기기(다른 주소)는 비밀번호가 맞아도 교사가 될 수 없다.
- 비밀번호: 환경변수 `FITSAM_TEACHER_PASSWORD` 가 있으면 그 값, 없으면 기본값 `0000` (DECISIONS §108).
  `TeacherAuth(password=None)` (테스트 기본 판정)만 확인하지 않는다 — 서버를 띄우는 길(`from_env`)은 늘 확인한다.
- `/api` 는 **기본이 교사 전용**이다. 학생이 부를 수 있는 길은 `STUDENT_ROUTES` 에 적은
  것뿐이다 — 새 API 를 만들고 여기 적지 않으면 학생에게 닫혀 있다 (기본 거부).
- 교사로 보는 요청 (DECISIONS §68): **교사 PC 자신(루프백)에서 온 요청만**, 그리고
  - 브라우저 요청(`Origin` 또는 `Sec-Fetch-Site` 헤더가 있음)이면 교사 쿠키가 있어야 한다.
  - 두 헤더가 모두 없는 비브라우저 요청(MCP 서버 — `mcp_server/`, v2 에서 바꾸지 않는다)만
    쿠키 없이 통과한다.
  - 학생 기기(루프백이 아닌 주소)는 교사 쿠키를 들고 와도 교사가 아니다.
- 교사·학생 가리지 않고 `/api` · `/ws` 전부에 먼저 거는 검사 (`refusal`):
  - `Host` 가 127.0.0.1 · localhost · 이 PC 의 LAN 주소가 아니면 `FOREIGN_HOST` (DNS 리바인딩).
  - `Origin` 이 이 서버 주소가 아니거나 `Sec-Fetch-Site` 가 cross-site · same-site 면
    `FOREIGN_ORIGIN` (교사 PC 브라우저에서 연 다른 사이트가 보내는 요청).
- 거부는 MCP 로그 채널에 `blocked` 줄로 남긴다 (교사 화면의 AI 호출 기록).
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
import socket
import threading
import time
from typing import Callable, FrozenSet, Optional, Set
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection

from server.session import SessionError

__all__ = [
    "COOKIE_NAME",
    "FOREIGN_HOST",
    "FOREIGN_ORIGIN",
    "JOIN_HOST_ENV",
    "LOOPBACK_HOSTS",
    "PASSWORD_ENV",
    "DEFAULT_PASSWORD",
    "SERVER_NAMES",
    "TeacherAuth",
    "TeacherPasswordError",
    "TeacherPcOnlyError",
    "default_route_address",
    "is_student_route",
    "is_student_socket",
    "join_host",
    "class_run",
]

PASSWORD_ENV = "FITSAM_TEACHER_PASSWORD"
# 환경변수가 없을 때의 교사 비밀번호 (DECISIONS §108). 교사 로그인은 여전히 교사 PC(루프백)에서만 받는다.
DEFAULT_PASSWORD = "0000"
# 학생 접속 주소로 맨 앞에 내놓을 이 PC 의 주소(또는 이름). 어댑터가 여럿인 PC 에서 교사가 고정한다.
JOIN_HOST_ENV = "FITSAM_JOIN_HOST"
# `scripts/run_class.ps1` 이 넘기는 표시 — 모든 주소에서 받는 수업용 실행이다. 없으면 교사 화면이 경고한다 (DECISIONS 의 "① 수업 준비 정리" 절).
CLASS_RUN_ENV = "FITSAM_CLASS_RUN"
_HOST_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
# 기본 경로를 묻는 데만 쓰는 주소(TEST-NET-1, RFC 5737). UDP connect 는 패킷을 보내지 않는다.
_ROUTE_PROBE = ("192.0.2.1", 9)
COOKIE_NAME = "fitsam_teacher"
# 교사 PC 자신. uvicorn 이 넘겨주는 클라이언트 주소다.
TEACHER_PC_HOSTS: FrozenSet[str] = frozenset({"127.0.0.1", "::1"})
LOOPBACK_HOSTS: FrozenSet[str] = TEACHER_PC_HOSTS
# `Host` 헤더로 받는 이 서버의 이름. 여기에 이 PC 의 LAN 주소(`lan_addresses()`)를 더한다.
LOCAL_NAMES: FrozenSet[str] = frozenset({"127.0.0.1", "localhost", "::1"})
SERVER_NAMES: FrozenSet[str] = LOCAL_NAMES
# 브라우저가 다른 사이트에서 보낸 요청이라고 밝히는 값 (`Sec-Fetch-Site`).
FOREIGN_FETCH_SITES: FrozenSet[str] = frozenset({"cross-site", "same-site"})
FOREIGN_HOST = "FOREIGN_HOST"
FOREIGN_ORIGIN = "FOREIGN_ORIGIN"
# LAN 주소는 DHCP 로 바뀔 수 있어 다시 읽되, 학생 요청마다 읽지는 않는다. 표시용 주기다.
LAN_REFRESH_SECONDS = 30.0


def lan_addresses() -> FrozenSet[str]:
    """이 PC 의 루프백이 아닌 주소들. 못 읽으면 빈 집합 — 그러면 LAN 주소로 온 요청은 막힌다."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            address = str(info[4][0]).split("%")[0].lower()
            if not address.startswith("127.") and address != "::1":
                found.add(address)
    except OSError:
        pass
    # 학생 접속 주소의 첫째(QR)는 기본 경로 어댑터 주소다 (§69). `getaddrinfo` 에 없더라도 받는다.
    route = default_route_address()
    if route:
        found.add(route)
    return frozenset(found)


def default_route_address() -> Optional[str]:
    """기본 경로가 나가는 어댑터의 IPv4 주소. 가상 어댑터보다 이쪽이 학생 기기와 같은 망일 가능성이 크다.

    UDP 소켓을 connect 하고 getsockname 만 읽는다 — 패킷은 나가지 않는다. 기본 경로가 없으면
    (공유기 없는 교실 등) None 이고, 부르는 쪽은 예전 방식(어댑터 목록)으로 간다.
    """
    probe = None
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(_ROUTE_PROBE)
        address = str(probe.getsockname()[0])
    except OSError:
        return None
    finally:
        if probe is not None:
            probe.close()
    if address.startswith("127.") or address == "0.0.0.0":
        return None
    return address


def class_run() -> bool:
    """수업용 실행(`run_class.ps1`, `--host 0.0.0.0`)인가. 표시일 뿐 — 실제로 무엇에 묶였는지는 보지 않는다."""
    return (os.environ.get(CLASS_RUN_ENV) or "").strip() == "1"


def join_host() -> Optional[str]:
    """`FITSAM_JOIN_HOST` — 주소나 이름 하나. 비었거나 모양이 틀리면 None (틀린 것은 무시한다)."""
    value = (os.environ.get(JOIN_HOST_ENV) or "").strip().lower()
    if not value or not _HOST_NAME.match(value):
        return None
    return value


def _hostname(netloc: str) -> Optional[str]:
    try:
        name = urlsplit("//" + netloc).hostname
    except ValueError:
        return None
    return name.lower() if name else None

# 학생 기기가 부를 수 있는 `/api` 경로. **여기 없는 것은 전부 교사 전용이다.**
# 읽기 전용이거나, 학생 토큰으로 자기 것만 만지는 것들이다.
STUDENT_ROUTES = (
    ("GET", re.compile(r"^/api/auth/whoami$")),
    ("POST", re.compile(r"^/api/auth/teacher$")),  # 주소 검사는 라우트가 한다
    ("GET", re.compile(r"^/api/letters$")),
    ("GET", re.compile(r"^/api/class/current$")),
    ("POST", re.compile(r"^/api/class/\d+/join$")),
    ("POST", re.compile(r"^/api/class/\d+/input-mode$")),
    ("POST", re.compile(r"^/api/class/\d+/answer$")),
    ("GET", re.compile(r"^/api/class/\d+/me$")),
)
# 학생이 붙을 수 있는 WS. 학생에게는 학생용 사건만 나간다.
STUDENT_SOCKETS = (re.compile(r"^/ws/class/\d+$"),)


class TeacherPcOnlyError(SessionError):
    """교사 로그인은 교사 PC 자신에서만 (명세서 2장). 비밀번호가 맞아도 거부한다."""

    code = "TEACHER_PC_ONLY"
    http_status = 403


class TeacherPasswordError(SessionError):
    code = "TEACHER_PASSWORD"
    http_status = 401


def is_student_route(method: str, path: str) -> bool:
    return any(m == method and pattern.match(path) for m, pattern in STUDENT_ROUTES)


def is_student_socket(path: str) -> bool:
    return any(pattern.match(path) for pattern in STUDENT_SOCKETS)


class TeacherAuth:
    """교사 쿠키를 들고 있다. 서버를 다시 켜면 비워진다 (다시 로그인)."""

    def __init__(
        self,
        *,
        password: Optional[str] = None,
        teacher_hosts: Optional[FrozenSet[str]] = None,
        token_factory: Callable[[], str] = lambda: secrets.token_urlsafe(32),
        lan_reader: Callable[[], FrozenSet[str]] = lan_addresses,
    ) -> None:
        self._password = password
        self._teacher_hosts = teacher_hosts
        self._lan_reader = lan_reader
        self._lan: FrozenSet[str] = frozenset()
        self._lan_read_at: Optional[float] = None
        self._token_factory = token_factory
        self._tokens: Set[str] = set()
        self._guard = threading.Lock()

    @classmethod
    def from_env(cls) -> "TeacherAuth":
        return cls(password=os.environ.get(PASSWORD_ENV) or DEFAULT_PASSWORD)

    @property
    def password_required(self) -> bool:
        return self._password is not None

    def is_teacher_pc(self, conn: HTTPConnection) -> bool:
        client = conn.client
        # 따로 주지 않으면 부를 때마다 `LOOPBACK_HOSTS` 를 읽는다 — 테스트는 TestClient 의
        # 주소("testclient")를 교사 PC 로 선언한다 (tests/conftest.py).
        hosts = self._teacher_hosts if self._teacher_hosts is not None else LOOPBACK_HOSTS
        return client is not None and client.host in hosts

    def has_cookie(self, conn: HTTPConnection) -> bool:
        token = conn.cookies.get(COOKIE_NAME)
        if not token:
            return False
        with self._guard:
            return token in self._tokens

    @staticmethod
    def is_browser(conn: HTTPConnection) -> bool:
        """브라우저는 `Origin` 이나 `Sec-Fetch-Site` 를 붙인다. MCP 서버(httpx)는 둘 다 없다."""
        return "origin" in conn.headers or "sec-fetch-site" in conn.headers

    def _server_names(self) -> FrozenSet[str]:
        now = time.monotonic()
        with self._guard:
            stale = self._lan_read_at is None or now - self._lan_read_at > LAN_REFRESH_SECONDS
        if stale:
            lan = self._lan_reader()
            with self._guard:
                self._lan, self._lan_read_at = lan, now
        # `SERVER_NAMES` 는 부를 때마다 읽는다 — 테스트가 TestClient 의 이름을 더한다.
        # 교사가 `FITSAM_JOIN_HOST` 로 정한 이름도 학생 접속 주소이므로 받는다.
        configured = join_host()
        names = SERVER_NAMES | self._lan
        return names | {configured} if configured else names

    def host_allowed(self, conn: HTTPConnection) -> bool:
        name = _hostname(conn.headers.get("host", ""))
        if name is None:
            return False
        if name in SERVER_NAMES:
            return True
        return name in self._server_names()

    def foreign_origin(self, conn: HTTPConnection) -> bool:
        """다른 사이트에서 온 브라우저 요청인가. `Origin` 은 이 요청의 `Host` 와 같아야 한다."""
        if conn.headers.get("sec-fetch-site", "").lower() in FOREIGN_FETCH_SITES:
            return True
        origin = conn.headers.get("origin")
        if origin is None:
            return False
        try:
            parts = urlsplit(origin)
        except ValueError:
            return True
        if parts.scheme not in ("http", "https") or not parts.netloc:
            return True  # "null" (파일 · 샌드박스) 도 여기
        return parts.netloc.lower() != conn.headers.get("host", "").lower()

    def refusal(self, conn: HTTPConnection) -> Optional[str]:
        """교사 · 학생 가리지 않고 먼저 막을 요청이면 그 코드, 아니면 None."""
        if not self.host_allowed(conn):
            return FOREIGN_HOST
        if self.foreign_origin(conn):
            return FOREIGN_ORIGIN
        return None

    def is_teacher(self, conn: HTTPConnection) -> bool:
        """교사 PC 에서 왔고, 브라우저면 쿠키까지 있다. 학생 기기는 쿠키가 있어도 아니다."""
        if not self.is_teacher_pc(conn) or self.refusal(conn) is not None:
            return False
        return self.has_cookie(conn) or not self.is_browser(conn)

    def check_password(self, given: str) -> bool:
        if self._password is None:
            return True
        return hmac.compare_digest(given.encode("utf-8"), self._password.encode("utf-8"))

    def issue(self) -> str:
        token = self._token_factory()
        with self._guard:
            self._tokens.add(token)
        return token
