"""교사 인증 — 시연용 임시 인증 (핏샘 v2 명세서 2장, DECISIONS §67).

**교체 지점은 이 파일 하나다.** 정식 인증을 붙일 때 여기만 바꾼다.

규칙
- 교사 로그인(`POST /api/auth/teacher`)은 **교사 PC 자신**(루프백 주소)에서 온 요청만 받는다.
  학생 기기(다른 주소)는 비밀번호가 맞아도 교사가 될 수 없다.
- 비밀번호: 환경변수 `FITSAM_TEACHER_PASSWORD` 가 있으면 확인하고, 없으면 아무 값이나 통과.
- `/api` 는 **기본이 교사 전용**이다. 학생이 부를 수 있는 길은 `STUDENT_ROUTES` 에 적은
  것뿐이다 — 새 API 를 만들고 여기 적지 않으면 학생에게 닫혀 있다 (기본 거부).
- 교사로 보는 요청: 교사 쿠키가 있거나, 교사 PC 자신에서 온 요청. 뒤쪽은 MCP 서버
  (`mcp_server/`, 교사 PC 의 REST 클라이언트, v2 에서 바꾸지 않는다)와 CURI 1:1 흐름이
  쿠키 없이 돌기 위한 것이다. 쿠키는 교사 PC 에서만 발급되므로, 어느 쪽이든 로봇손을
  움직일 수 있는 것은 교사 PC 뿐이다.
- 거부는 MCP 로그 채널에 `blocked` 줄로 남긴다 (교사 화면의 AI 호출 기록).
"""

from __future__ import annotations

import hmac
import os
import re
import secrets
import threading
from typing import Callable, FrozenSet, Optional, Set

from starlette.requests import HTTPConnection

from server.session import SessionError

__all__ = [
    "COOKIE_NAME",
    "LOOPBACK_HOSTS",
    "PASSWORD_ENV",
    "TeacherAuth",
    "TeacherPasswordError",
    "TeacherPcOnlyError",
    "is_student_route",
    "is_student_socket",
]

PASSWORD_ENV = "FITSAM_TEACHER_PASSWORD"
COOKIE_NAME = "fitsam_teacher"
# 교사 PC 자신. uvicorn 이 넘겨주는 클라이언트 주소다.
TEACHER_PC_HOSTS: FrozenSet[str] = frozenset({"127.0.0.1", "::1"})
LOOPBACK_HOSTS: FrozenSet[str] = TEACHER_PC_HOSTS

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
    ) -> None:
        self._password = password
        self._teacher_hosts = teacher_hosts
        self._token_factory = token_factory
        self._tokens: Set[str] = set()
        self._guard = threading.Lock()

    @classmethod
    def from_env(cls) -> "TeacherAuth":
        return cls(password=os.environ.get(PASSWORD_ENV) or None)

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

    def is_teacher(self, conn: HTTPConnection) -> bool:
        return self.has_cookie(conn) or self.is_teacher_pc(conn)

    def check_password(self, given: str) -> bool:
        if self._password is None:
            return True
        return hmac.compare_digest(given.encode("utf-8"), self._password.encode("utf-8"))

    def issue(self) -> str:
        token = self._token_factory()
        with self._guard:
            self._tokens.add(token)
        return token
