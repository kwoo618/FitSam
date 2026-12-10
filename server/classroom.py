"""1:N 수업 — 교사 PC 1대 + 로봇손 1대 + 학생 기기 여럿 (핏샘 v2 명세서 5장 · 6장 · 7.2).

DECISIONS §67 이 이 파일의 결정이다.

```
대기 ──[문제 시작]──▶ 문항 표시(손이 움직임) ──손 멈춤──▶ 답 받기
  ▲                                                      │
  │                                     모두 제출 또는 시간 종료(기본 15초)
  │                                                      ▼
수업 끝 ◀──마지막 문항── 다음 문항 ◀──3초──  정답 공개
```

세션이 둘로 갈린다 (명세서 6장).

- **교사 세션** 하나 — `sessions.source = "class"`, 학습자 없음. 로봇손 락을 쥐고 구동만 한다.
  채점 대상이 아니다. 수업을 여는 순간 락을 잡고, 끝날 때 놓는다.
- **학생 기록 세션** 학생마다 하나 — 같은 `source`, 학습자는 "학번 이름". 락이 없다. 기존
  `items` · `confusions` 에 쓰므로 통계 · 혼동 행렬 · 내 진행이 그대로 읽는다. 스키마는 그대로다.

지키는 것
- 구동은 `session.drive_item()` · `drive_demo()` 뿐이다 — 안전 게이트를 지난다 (R4).
- 학생 A 의 답은 A 의 기록 세션에만 들어간다. 토큰이 학생을 가른다.
- 정답은 공개 전에는 학생 쪽으로 나가지 않는다. 학생 채널에는 학생용 사건만 싣는다.
- 무응답은 오답이 아니다. `items` 에 넣지 않고(넣을 칸이 없다) 수업 안에서 따로 센다.
- 트랙은 문항마다 그대로 기록한다. 합친 숫자를 만들지 않는다.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import select

from server import judge as judge_module
from server.config import Config
from server.db import (
    BOUNDARY_EXPLICIT,
    RESULT_CORRECT,
    TRACK_DISCRIMINATION,
    TRACKS,
    Confusion,
    Database,
    Item,
    Learner,
    TrainingSession,
    get_or_create_learner,
)
from server.device import DeviceAdapter, DeviceBusyError, DeviceCancelledError
from server.safety import SafetyGate, SessionLock
from server.session import INPUT_MODES, SessionError, SessionPlan, drive_demo, drive_item
from server.study import REFERENCE_POSES, StudySchemaOutdatedError

__all__ = [
    "CLASS_SOURCE",
    "Classroom",
    "ClassError",
    "ClassNotFoundError",
    "ClassPlanRequiredError",
    "ClassStateError",
    "PlannedItem",
    "Student",
    "StudentInvalidError",
    "StudentNumberInUseError",
    "StudentUnknownError",
    "close_orphaned_classes",
    "normalize_student_no",
]

logger = logging.getLogger(__name__)

CLASS_SOURCE = "class"

# 명세서 5장 · REVIEW_QUEUE Q3 · Q7 의 기본값. 하드웨어 값이 아니다 (R1 과 무관).
ANSWER_SECONDS = 15
REVEAL_SECONDS = 3

# 학번은 숫자만. 이름은 비어 있지 않게, 너무 길지 않게.
# `\d` 는 전각 · 다른 문자 체계의 숫자까지 받는다 — "２００３" 이 "2003" 과 다른 학생이 됐다.
# NFKC 로 반각으로 바꾼 뒤 ASCII 숫자만 받는다 (§107).
STUDENT_NO = re.compile(r"^[0-9]{1,12}$")

NAME_MAX = 20


def normalize_student_no(student_no: Optional[str]) -> str:
    """학번을 NFKC 로 정규화하고 앞뒤 공백을 뗀다. 전각 "２００３" → "2003"."""
    return unicodedata.normalize("NFKC", student_no or "").strip()


# 무응답 표시. `judge` 의 결과 값과 겹치지 않는다 — DB 에는 들어가지 않는다.
NO_ANSWER = "no_answer"


class Phase:
    LOBBY = "lobby"          # 열림, 문제 시작 전
    READY = "ready"          # 문항이 정해졌고 아직 손이 보여 주지 않았다
    MOVING = "moving"        # 손이 움직인다 — 학생 화면은 "손을 보세요"
    ANSWERING = "answering"  # 손이 멈췄다 — 답을 받는다
    REVEAL = "reveal"        # 정답 공개
    PAUSED = "paused"        # 손 멈추기 · 비상 정지
    SET_DONE = "set_done"    # 한 세트가 끝났다 — 수업은 열린 채, 같은 학생들로 다음 세트 (DECISIONS §78)
    FINISHED = "finished"    # 교사가 [수업 끝내기] 를 눌렀다


# --------------------------------------------------------------------------- #
# 실패 — 코드로만 말한다 (구조화된 실패)
# --------------------------------------------------------------------------- #

class ClassError(SessionError):
    code = "CLASS_ERROR"
    http_status = 400


class ClassStateError(ClassError):
    """지금 수업 단계에서 할 수 없는 요청."""

    code = "CLASS_STATE"
    http_status = 409


class ClassNotFoundError(ClassError):
    code = "CLASS_NOT_FOUND"
    http_status = 404


class ClassAlreadyOpenError(ClassError):
    code = "CLASS_ALREADY_OPEN"
    http_status = 409


class ClassPlanRequiredError(ClassError):
    code = "PLAN_REQUIRED"
    http_status = 400


class StudentInvalidError(ClassError):
    code = "STUDENT_INVALID"
    http_status = 400


class StudentMovedError(ClassError):
    """같은 학번 · 이름이 다른 기기로 다시 들어왔다 — 이 토큰(앞 기기)은 더 쓰지 않는다 (§94)."""

    code = "STUDENT_MOVED"
    http_status = 409


class StudentNumberInUseError(ClassError):
    """이 수업에 같은 학번이 다른 이름으로 이미 들어와 있다."""

    code = "STUDENT_NO_IN_USE"
    http_status = 409


class StudentUnknownError(ClassError):
    """학생 토큰이 이 수업의 것이 아니다."""

    code = "STUDENT_UNKNOWN"
    http_status = 403


# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class PlannedItem:
    track: str
    letters: str
    hold_ms: int
    boundary: str


@dataclass
class Student:
    token: str
    student_no: str
    name: str
    learner_name: str
    learner_id: int
    session_id: int
    first_time: bool
    # 이 학생이 답할 수 있는 첫 문항 번호. 늦게 온 학생은 다음 문항부터 (명세서 5장).
    first_seq: int
    input_mode: str = "buttons"
    # (문항 번호, 시도) → (답, 제출 시각). 공개 전까지 고칠 수 있다.
    answers: Dict[Tuple[int, int], Tuple[str, datetime]] = field(default_factory=dict)
    # 공개된 결과. 학생 자신에게만 나간다.
    results: List[Dict[str, object]] = field(default_factory=list)
    no_answers: int = 0
    # 이 학생의 기록 세션이 열려 있는가. 세트가 끝나면 닫고, 다음 세트를 시작할 때 새로 연다 (§78).
    session_open: bool = True
    # 다른 기기로 다시 들어온 횟수 — 교사 ① 학생 상자의 작은 표시 (§94)
    device_changes: int = 0
    # 앞 세트들의 결과 · 기록 세션 — 수업 끝 요약은 오늘 수업 전체 합계다 (§86). 세트 끝 요약은 이번 세트만.
    earlier_results: List[Dict[str, object]] = field(default_factory=list)
    earlier_sessions: List[int] = field(default_factory=list)

    @property
    def class_session_ids(self) -> List[int]:
        """이 수업에서 이 학생이 쓴 기록 세션 전부(앞 세트 + 지금)."""
        return [*self.earlier_sessions, self.session_id]


Scheduler = Callable[[float, Callable[[], None]], object]


def thread_scheduler(delay: float, work: Callable[[], None]) -> object:
    timer = threading.Timer(delay, work)
    timer.daemon = True
    timer.start()
    return timer


class Classroom:
    """수업 하나. 메서드는 어느 스레드에서 불러도 된다 (안쪽 잠금)."""

    def __init__(
        self,
        class_id: int,
        name: str,
        *,
        config: Config,
        database: Database,
        device: DeviceAdapter,
        gate: SafetyGate,
        lock: SessionLock,
        clock: Callable[[], datetime],
        background: Callable[[Callable[[], None]], None],
        publish: Callable[[str, Dict[str, object]], None],
        scheduler: Scheduler = thread_scheduler,
        answer_seconds: int = ANSWER_SECONDS,
        reveal_seconds: int = REVEAL_SECONDS,
    ) -> None:
        self.class_id = class_id
        self.name = name
        self._config = config
        self._db = database
        self._device = device
        self._gate = gate
        self._lock = lock
        self._clock = clock
        self._background = background
        # publish(audience, event) — audience 는 "students" 또는 "teacher"
        self._publish = publish
        self._scheduler = scheduler
        self.answer_seconds = answer_seconds
        self.reveal_seconds = reveal_seconds

        self._guard = threading.RLock()
        self.phase = Phase.LOBBY
        self.auto = True
        self.teacher_session_id: Optional[int] = None
        self.students: Dict[str, Student] = {}
        # 다른 기기로 옮겨 가 더는 쓰지 않는 토큰 — 앞 기기에 "다른 기기에서 참여 중" 을 알린다 (§94)
        self._moved_tokens: set = set()
        self.items: List[PlannedItem] = []
        self.plan_id: Optional[int] = None
        self._depth_unlocked = False
        self.index = -1           # 지금 문항 (0부터). 시작 전 -1
        self.attempt = 1
        self._shown: Optional[PlannedItem] = None  # 지금 시도에 실제로 보여 준 값
        self._presented_at: Optional[datetime] = None
        self._ready_at: Optional[datetime] = None
        self._answer_started: Optional[datetime] = None
        # 답 받기에 들어간 시도 (seq, attempt). 같은 시도를 다시 보여줘도 응답 시간 기준점은 첫 도달이다.
        self._answer_key: Optional[Tuple[int, int]] = None
        self._revealed: set = set()   # 공개(기록)까지 끝난 (seq, attempt)
        self._tick = 0                # 예약된 타이머가 아직 유효한가
        self.demo: Optional[Dict[str, object]] = None
        self.item_stats: Dict[Tuple[int, int], Dict[str, object]] = {}
        # 끝난 세트 수, 이 수업에서 연 학생 기록 세션 전부 — "오늘 수업" 결과의 범위 (§78)
        self.sets_done = 0
        self._drive_tick = 0
        # 세트 도중에 수업을 끝냈다 — 끝까지 가지 못한 그 세트도 수업 끝 요약에 센다 (§96)
        self.cut_set = False
        self.record_session_ids: List[int] = []
        # 손이 보여 주는 중 몇 번째 글자인가 — 학생 · TV 에는 번호만 (글자는 없다, §79)
        self._letter = 0
        self._letter_total = 0

    # ------------------------------------------------------------------ #
    # 열기 · 닫기
    # ------------------------------------------------------------------ #

    def open(self) -> None:
        """교사 세션 행을 만들고 로봇손 락을 잡는다."""
        if not self._db.sessions_allow_no_learner():
            # 공부와 같은 사정이다 (DECISIONS §63). 학습자 없는 행을 받지 못한다.
            raise StudySchemaOutdatedError(
                "the sessions table still requires a learner; run tools/migrate_db.py"
            )
        with self._db.session() as db:
            row = TrainingSession(
                learner_id=None,
                status="running",
                source=CLASS_SOURCE,
                plan_json=SessionPlan(discrimination_items=0, word_items=0).as_json(),
                started_at=self._clock(),
            )
            db.add(row)
            db.commit()
            session_id = row.id
        try:
            self._lock.acquire(session_id)
        except Exception:
            self._close_row(session_id, "aborted")
            raise
        self.teacher_session_id = session_id

    def heartbeat(self) -> None:
        self._lock.heartbeat(self._teacher())

    def end(self, *, status: str = "done") -> None:
        """수업을 닫는다. 학생 기록 세션 · 교사 세션 행을 닫고 손을 안전 자세로, 락을 놓는다.
        두 번 불러도 안전하다."""
        with self._guard:
            if self.phase == Phase.FINISHED and self.teacher_session_id is None:
                return
            self._tick += 1
            if self.phase not in (Phase.LOBBY, Phase.SET_DONE, Phase.FINISHED):
                self.cut_set = True
            self.phase = Phase.FINISHED
            self.demo = None
            for student in self.students.values():
                self._close_row(student.session_id, status)
            session_id = self.teacher_session_id
            self.teacher_session_id = None
        try:
            if session_id is not None:
                self._close_row(session_id, status)
                try:
                    try:
                        self._device.safe()
                    except DeviceBusyError:
                        # 손이 움직이는 중에 끝냈다(세트 도중 · 시범 중) — 즉시 정지(안전 자세)로 (§103).
                        # 예전에는 여기서 500 이 나고 학생 화면에 수업 끝이 알려지지 않았다
                        self._device.stop()
                finally:
                    self._lock.release(session_id)
        finally:
            self._emit_phase()  # 장치가 실패해도 학생 · 교사 화면은 수업 끝을 안다

    # ------------------------------------------------------------------ #
    # 학생
    # ------------------------------------------------------------------ #

    def join(self, student_no: str, name: str) -> Student:
        student, rejoined = self._join(student_no, name)
        if rejoined:
            # 학생 채널에도 알린다 — 앞 기기가 다시 읽고 "다른 기기에서 참여 중" 으로 바로 넘어간다
            self._publish("students", {"type": "roster", "count": len(self.students)})
            self._changed()  # 교사 ① 학생 상자에 "기기 바꿈"
        return student

    def _join(self, student_no: str, name: str) -> Tuple[Student, bool]:
        student_no = normalize_student_no(student_no)
        name = " ".join((name or "").split())
        if not STUDENT_NO.match(student_no) or not name or len(name) > NAME_MAX:
            raise StudentInvalidError(
                "student_no must be digits and name must be 1-20 characters"
            )
        with self._guard:
            if self.phase == Phase.FINISHED:
                raise ClassStateError("this class has ended")
            for student in self.students.values():
                if student.student_no == student_no:
                    if student.name != name:
                        raise StudentNumberInUseError(
                            f"student_no {student_no} already joined under another name"
                        )
                    # 같은 학번 · 이름으로 다시 들어왔다 — 같은 학생(같은 기록 · 답)이 새 토큰을 받는다. 앞 기기의 토큰은
                    # 더 쓰지 않는다 — 두 기기가 한 학생으로 답을 번갈아 덮어쓰지 않게 (§94)
                    self._moved_tokens.add(student.token)
                    del self.students[student.token]
                    student.token = secrets.token_urlsafe(24)
                    student.device_changes += 1
                    self.students[student.token] = student
                    return student, True
            learner_name = f"{student_no} {name}"
            with self._db.session() as db:
                existing = db.query(Learner).filter(Learner.name == learner_name).first()
                first_time = existing is None
                learner = get_or_create_learner(db, learner_name)
                row = TrainingSession(
                    learner_id=learner.id,
                    status="running",
                    source=CLASS_SOURCE,
                    plan_json=self._student_plan("buttons").as_json(),
                    started_at=self._clock(),
                )
                db.add(row)
                db.commit()
                self.record_session_ids.append(row.id)
                student = Student(
                    token=secrets.token_urlsafe(24),
                    student_no=student_no,
                    name=name,
                    learner_name=learner_name,
                    learner_id=learner.id,
                    session_id=row.id,
                    first_time=first_time,
                    # 손이 아직 보여 주지 않은 문항(READY)부터는 답할 수 있다
                    first_seq=(
                        self._seq if self.phase == Phase.READY
                        else 1 if self.phase == Phase.SET_DONE   # 다음 세트는 처음부터
                        else self._seq + 1
                    ),
                )
            self.students[student.token] = student
        self._publish("students", {"type": "roster", "count": len(self.students)})
        self._changed()
        return student, False

    def student(self, token: str) -> Student:
        student = self.students.get(token or "")
        if student is None:
            if token and token in self._moved_tokens:
                raise StudentMovedError("this student joined again from another device")
            raise StudentUnknownError("unknown student token for this class")
        return student

    def set_input_mode(self, token: str, mode: str) -> None:
        student = self.student(token)
        if mode not in INPUT_MODES:
            raise ClassStateError(f"input_mode is {mode!r}, expected one of {list(INPUT_MODES)}")
        with self._guard:
            started = self.phase not in (Phase.LOBBY, Phase.SET_DONE)  # 세트 사이에는 다음 세트 방법을 고른다 (§78)
            if started and self.index >= 0 and student.first_seq <= self._seq:
                # 시작 후 변경 불가 (명세서 4장 학생 1)
                if student.input_mode == mode:
                    return
                raise ClassStateError("the input mode is chosen before the first item")
            student.input_mode = mode
            with self._db.session() as db:
                row = db.get(TrainingSession, student.session_id)
                if row is not None:
                    row.plan_json = self._student_plan(mode).as_json()
                    db.commit()

    def submit(self, token: str, answer: str) -> None:
        """답을 받는다. 공개 전까지 다시 내면 바꾼다. 채점은 공개 때 한다."""
        student = self.student(token)
        text = (answer or "").strip().upper()
        if not text or not text.isalpha() or len(text) > 12:
            raise StudentInvalidError("answer must be 1-12 letters")
        with self._guard:
            if self.phase != Phase.ANSWERING:
                raise ClassStateError(f"answers are not being taken now ({self.phase})")
            if student.first_seq > self._seq:
                raise ClassStateError("this item started before the student joined")
            student.answers[(self._seq, self.attempt)] = (text, self._clock())
            everyone = self._everyone_answered()
        self._changed()
        if everyone and self.auto:
            try:
                self.reveal()
            except ClassStateError:
                pass  # 타이머가 먼저 공개했다. 답은 이미 받았다.

    # ------------------------------------------------------------------ #
    # 교사 — 진행
    # ------------------------------------------------------------------ #

    def start(self, items: List[PlannedItem], *, plan_id: Optional[int], depth_unlocked: bool) -> None:
        """세트를 시작한다 — 대기(LOBBY)에서, 또는 앞 세트가 끝난 뒤(SET_DONE)에 같은 학생들로 (§78)."""
        if not items:
            raise ClassStateError("the plan has no item")
        with self._guard:
            if self.phase not in (Phase.LOBBY, Phase.SET_DONE):
                raise ClassStateError(f"the class has already started ({self.phase})")
            self.items = list(items)
            self.plan_id = plan_id
            self._depth_unlocked = depth_unlocked
            self.index = 0
            self.attempt = 1
            # 세트마다 새로 센다 — 문항 번호가 1부터 다시 시작하므로 (seq, attempt) 열쇠도 새로
            self.item_stats = {}
            self._revealed = set()
            self._answer_key = None
            self._shown = None
            self.demo = None
            self.phase = Phase.READY
            for student in self.students.values():
                student.earlier_results.extend(student.results)  # 수업 끝 합계용으로 남긴다 (§86)
                student.answers = {}
                student.results = []
                student.no_answers = 0
                student.first_seq = 1
                with self._db.session() as db:
                    if not student.session_open:
                        # 앞 세트의 기록 세션은 닫혔다 — 이 세트의 기록 세션을 새로 연다
                        row = TrainingSession(
                            learner_id=student.learner_id,
                            status="running",
                            source=CLASS_SOURCE,
                            plan_json=self._student_plan(student.input_mode).as_json(),
                            started_at=self._clock(),
                        )
                        db.add(row)
                        db.commit()
                        student.earlier_sessions.append(student.session_id)
                        student.session_id = row.id
                        student.session_open = True
                        self.record_session_ids.append(row.id)
                    else:
                        row = db.get(TrainingSession, student.session_id)
                        if row is not None:
                            row.plan_json = self._student_plan(student.input_mode).as_json()
                            db.commit()
        self.present()

    def present(self) -> None:
        """지금 문항을 손으로 보여 준다. 채점을 기다리지 않는다."""
        with self._guard:
            if self.phase == Phase.ANSWERING:
                pass  # [보여주기] 한 번 더 — 같은 시도
            elif self.phase in (Phase.READY, Phase.PAUSED):
                if (self._seq, self.attempt) in self._revealed:
                    raise ClassStateError("this item has been revealed; go to the next item")
            else:
                raise ClassStateError(f"cannot present while {self.phase}")
            item = self._current_shown()
            self._shown = item
            self._tick += 1
            self.demo = None
            self.phase = Phase.MOVING
            seq, attempt = self._seq, self.attempt
            session_id = self._teacher()
            self._letter, self._letter_total = 1, len(item.letters)
            # 멈춘 뒤 같은 시도를 다시 보여 주면 앞 워커가 아직 돌 수 있다 — 번호는 이 보여 주기의 것만
            shown_tick = self._tick
            # 구동 번호 — 보여 주기마다만 오른다(`_tick` 은 자동 켜기 · 끄기에도 오른다). 실패가 이 구동의 것인지 가린다 (§103)
            self._drive_tick = shown_tick
        self._emit_phase()
        self._emit_letter(shown_tick)

        def next_letter(index: int) -> None:
            # `drive_item` 은 글자 하나를 다 보여 준 뒤 부른다 — 다음 글자로 번호를 올린다
            with self._guard:
                # 구동 번호로 본다 — `_tick` 은 손이 움직이는 중 자동 켜기 · 끄기에도 올라 진행 번호가 멈췄다 (§104)
                if self.phase != Phase.MOVING or self._drive_tick != shown_tick:
                    return
                if index + 1 >= self._letter_total:
                    return
                self._letter = index + 2
            self._emit_letter(shown_tick)

        def work() -> None:
            try:
                presented_at, ready_at = drive_item(
                    self._config, self._device, self._gate, self._lock, session_id,
                    item.letters,
                    track=item.track,
                    hold_ms=item.hold_ms,
                    transition_ms=self._transition_ms(attempt),
                    boundary=item.boundary,
                    depth_unlocked=self._depth_unlocked,
                    clock=self._clock,
                    on_ready=next_letter,
                )
            except Exception as exc:  # noqa: BLE001 - 실패는 코드로 화면에 알린다
                code = getattr(exc, "code", "DEVICE_FAILED")
                logger.warning("class %s item %s was not presented: %s", self.class_id, seq, exc)
                with self._guard:
                    if self._drive_tick != shown_tick or self.phase == Phase.FINISHED:
                        # (수업을 끝내며 손을 즉시 정지했으면 그 구동의 실패는 알릴 것이 없다)
                        # 그사이 멈추고(잠깐 멈추기 · 비상 정지) 다시 보여 주기 시작했다 — 이 실패는 멈춘 앞 구동의 것이다.
                        # 새 구동을 멈춤으로 되돌리지 않는다 (§103)
                        return
                    if self.phase == Phase.MOVING:
                        self.phase = Phase.PAUSED
                self._publish("teacher", {"type": "error", "code": code, "detail": str(exc)})
                self._emit_phase()
                return
            with self._guard:
                if self.phase != Phase.MOVING or (self._seq, self.attempt) != (seq, attempt):
                    return  # 그사이 멈췄다
                if self._answer_key != (seq, attempt):
                    # [보여주기] 한 번 더는 기준점을 옮기지 않는다 — 먼저 낸 답의 응답 시간이 음수가 된다.
                    self._presented_at = presented_at
                    self._ready_at = ready_at
                    self._answer_key = (seq, attempt)
                self.phase = Phase.ANSWERING
                tick = self._tick
                self._answer_started = self._clock()
            self._emit_phase()
            if self.auto:
                self._scheduler(self.answer_seconds, lambda: self._on_timer(tick, self.reveal))

        self._background(work)

    def reveal(self) -> None:
        """정답 공개. 이 시도의 답을 채점해 학생별 기록 세션에 남긴다."""
        with self._guard:
            if self.phase != Phase.ANSWERING:
                raise ClassStateError(f"cannot reveal while {self.phase}")
            self._record_attempt()
            self.phase = Phase.REVEAL
            self._tick += 1
            tick = self._tick
        self._emit_phase()
        if self.auto:
            self._scheduler(self.reveal_seconds, lambda: self._on_timer(tick, self.next))

    def next(self) -> None:
        """다음 문항. 마지막이면 **세트를 끝낸다** — 수업은 열린 채다 (§78).
        답 받는 중이면 넘어가지 않고 **정답 공개만 한다** — 학생이 정답을 못 본 채 다음 문항으로 가지 않게.
        한 번 더 누르면 그때 넘어간다."""
        with self._guard:
            answering = self.phase == Phase.ANSWERING
        if answering:
            try:
                self.reveal()
            except ClassStateError:
                with self._guard:
                    if self.phase != Phase.REVEAL:
                        raise
                # 그사이 자동 타이머가 먼저 공개했다 — 교사가 바란 일이 이미 일어났다
            return
        with self._guard:
            if self.phase == Phase.PAUSED and self._answer_key == (self._seq, self.attempt):
                # 답 받던 중에 멈췄어도 이미 낸 답은 버리지 않는다.
                self._record_attempt()
            elif self.phase not in (Phase.REVEAL, Phase.READY, Phase.PAUSED):
                raise ClassStateError(f"cannot move on while {self.phase}")
            if self.index + 1 >= len(self.items):
                finished = True
            else:
                finished = False
                self.index += 1
                self.attempt = 1
                self.phase = Phase.READY
        if finished:
            self._finish_set()
            return
        self.present()

    def _finish_set(self) -> None:
        """세트 끝 — 학생 기록 세션을 닫고 손을 안전 자세로. 교사 세션과 로봇손 락은 그대로 둔다
        (같은 학생들로 다음 세트를 바로 시작한다). 수업은 교사가 [수업 끝내기] 를 눌러야 닫힌다."""
        with self._guard:
            if self.phase == Phase.SET_DONE:
                return  # 마지막 문항의 [다음] 과 자동 타이머가 겹쳤다 — 한 번만 끝낸다
            if self.phase == Phase.FINISHED:
                return  # 그사이 수업이 끝났다 — 세트 끝으로 되돌리지 않는다 (§107)
            self._tick += 1
            self.phase = Phase.SET_DONE
            self.sets_done += 1
            self.demo = None
            closing = []
            for student in self.students.values():
                if student.session_open:
                    closing.append(student.session_id)
                    student.session_open = False
            session_id = self._teacher()
        for record_id in closing:
            self._close_row(record_id, "done")
        try:
            self._device.safe()  # 안전 자세가 먼저 — 락 갱신이 실패해도 손은 쉬게 한다
            self._lock.heartbeat(session_id)
        finally:
            self._emit_phase()

    def replay(self) -> None:
        """[천천히 한 번 더] — 같은 문항을 느린 유지 · 또박또박으로. 두 번째 시도로 기록한다."""
        with self._guard:
            if self.attempt != 1 or self.phase not in (Phase.ANSWERING, Phase.REVEAL):
                raise ClassStateError("a slow replay follows the first attempt once")
            if self.phase == Phase.ANSWERING:
                # 첫 시도의 답은 첫 시도로 남긴다 (정답은 학생에게 내보내지 않는다).
                self._record_attempt()
            self.attempt = 2
            self.phase = Phase.READY
        self.present()

    def take_over(self) -> bool:
        """교사가 직접 조작했다 — 자동 진행을 멈춘다. 자동이 켜져 있었으면 True (화면이 알린다)."""
        with self._guard:
            was_auto = self.auto
        if was_auto:
            self.set_auto(False)
        return was_auto

    def stop(self) -> None:
        """[손 멈추기] — 손을 즉시 멈추고 학생 화면은 "잠깐 멈췄어요"."""
        self._device.stop()
        self.pause()

    def pause(self) -> None:
        """수업을 멈춤으로. 예약된 자동 진행을 무효로 한다 (`_tick`).
        비상 정지(`/api/device/stop`)도 이것을 부른다 — 손만 멈추고 18초 뒤 다음 문항이
        스스로 움직이면 안 된다."""
        with self._guard:
            self._tick += 1
            if self.phase in (Phase.MOVING, Phase.ANSWERING, Phase.READY, Phase.REVEAL):
                self.phase = Phase.PAUSED
        self._emit_phase()

    def set_auto(self, enabled: bool) -> None:
        with self._guard:
            self.auto = bool(enabled)
            self._tick += 1
            tick = self._tick
            phase = self.phase
        if enabled and phase == Phase.ANSWERING:
            self._scheduler(self.answer_seconds, lambda: self._on_timer(tick, self.reveal))
        elif enabled and phase == Phase.REVEAL:
            self._scheduler(self.reveal_seconds, lambda: self._on_timer(tick, self.next))
        self._changed()

    # ------------------------------------------------------------------ #
    # 교사 — 시범 (기록 없음)
    # ------------------------------------------------------------------ #

    def demo_letter(self, letter: str, *, hidden: bool) -> None:
        """글자(또는 중립 · 안전 자세) 하나를 시범한다. 학생 화면에도 방송한다."""
        text = (letter or "").strip()
        with self._guard:
            if self.phase in (Phase.MOVING, Phase.ANSWERING, Phase.FINISHED):
                raise ClassStateError(f"no demo while {self.phase}")
            session_id = self._teacher()
            # 시범 중에 자동 [다음] 이 손을 빼앗지 않게 자동 진행 예약을 지운다. 다음은 교사가 누른다.
            self._tick += 1
        if text in REFERENCE_POSES:
            pose = self._gate.authorize_reference(session_id, text)
            self._lock.heartbeat(session_id)
            self._device.move_to(pose, self._config.timing.transition_ms, self._config.timing.hold_min_ms)
            shown: Dict[str, object] = {"type": "demo", "pose": text, "letter": None, "pairs": []}
        else:
            text = text.upper()
            if len(text) != 1:
                raise ClassStateError("a demo shows exactly one letter")
            drive_demo(
                self._config, self._device, self._gate, self._lock, session_id, text,
                hold_ms=self._config.timing.hold_min_ms,
            )
            shown = {
                "type": "demo",
                "pose": None,
                "letter": None if hidden else text,
                "hidden": bool(hidden),
                # 가리고 맞혀 보기에서는 짝도 싣지 않는다 — 짝이 곧 답이다.
                "pairs": [] if hidden else self._pairs_for(text),
            }
        with self._guard:
            self.demo = shown
        self._publish("students", shown)
        self._changed()

    def demo_end(self) -> None:
        """시범을 끝낸다 — 학생 화면은 시범에서 대기실로 (세트 사이면 대기실, §93). 손은 그대로 둔다."""
        with self._guard:
            if self.demo is None or self.phase in (Phase.MOVING, Phase.ANSWERING):
                return  # 끝낼 시범이 없다 — 두 번 눌러도 안전하다
            self.demo = None
        self._emit_phase()

    def demo_pair(self) -> Tuple[str, str]:
        """[두 글자 비교 시범] — 이 문항에서 가장 많이 나온 오답 쌍. 공개 뒤에만 (답을 보여 주므로)."""
        with self._guard:
            if self.phase != Phase.REVEAL:
                raise ClassStateError("the pair demo follows the reveal")
            stats = self.item_stats.get((self._seq, self.attempt)) or {}
            pairs: Counter = stats.get("pairs") or Counter()  # type: ignore[assignment]
            if not pairs:
                raise ClassStateError("no wrong pair for this item")
            (expected, given), _ = pairs.most_common(1)[0]
            session_id = self._teacher()
            self._tick += 1  # 자동 [다음] 예약을 지운다 — 시범이 3초보다 길다
        drive_demo(
            self._config, self._device, self._gate, self._lock, session_id,
            expected + given, hold_ms=self._config.timing.hold_max_ms,
        )
        event = {
            "type": "demo",
            "pose": None,
            "letter": None,
            "hidden": False,
            "pair": [expected, given],
            "pairs": [p for p in self._pairs_for(expected) if p["letter"] == given],
        }
        with self._guard:
            self.demo = event
        self._publish("students", event)
        self._changed()
        return expected, given

    # ------------------------------------------------------------------ #
    # 보기
    # ------------------------------------------------------------------ #

    def student_view(self, token: str) -> Dict[str, object]:
        """학생 한 명에게 나가는 것. **정답은 공개된 뒤에만, 자기 것만.**"""
        student = self.student(token)
        with self._guard:
            view: Dict[str, object] = {
                "class_id": self.class_id,
                "class_name": self.name,
                "phase": self.phase,
                "seq": self._seq,
                "total": len(self.items),
                "attempt": self.attempt,
                "students": len(self.students),
                "student_no": student.student_no,
                "name": student.name,
                # 이 학번이 처음 온 수업인가 — 대기실 "지난 수업" 칸이 "첫 수업이에요" 가 된다 (§83). 자기 것만
                "first_time": student.first_time,
                "input_mode": student.input_mode,
                # 대기 · 세트 사이에는 다음 세트 방법을 고른다 (§78)
                "input_mode_fixed": self.phase not in (Phase.LOBBY, Phase.SET_DONE)
                and self.index >= 0 and student.first_seq <= self._seq,
                "answer_seconds": self.answer_seconds,
                "eligible": student.first_seq <= self._seq,
                "demo": self.demo,
                **self._letter_view(),
            }
            if self.phase == Phase.ANSWERING:
                current = student.answers.get((self._seq, self.attempt))
                view["my_answer"] = current[0] if current else ""
                view["seconds_left"] = self._seconds_left()
                # 칸 수만 — 글자는 아니다.
                view["length"] = len(self._shown.letters) if self._shown else None
            if self.phase == Phase.REVEAL and student.results:
                last = student.results[-1]
                if (last["seq"], last["attempt"]) == (self._seq, self.attempt):
                    view["result"] = last
            if self.phase == Phase.SET_DONE:
                view["summary"] = self._student_summary(student)  # 이번 세트
            elif self.phase == Phase.FINISHED:
                view["summary"] = self._student_summary(student, whole_class=True)  # 오늘 수업 전체 (§86)
            return view

    def tv_view(self) -> Dict[str, object]:
        """교실 TV (§77). 학생 이름 · 답은 없다 — 단계 · 번호 · 인원 · 제출 수. 정답 글자열은 정답 공개 단계에만
        (학생 휴대폰에 이미 공개된 뒤다)."""
        with self._guard:
            key = (self._seq, self.attempt)
            eligible = [s for s in self.students.values() if s.first_seq <= self._seq]
            return {
                "class_name": self.name,
                "phase": self.phase,
                "seq": self._seq,
                "total": len(self.items),
                "attempt": self.attempt,
                "students": len(self.students),
                "submitted": sum(1 for s in eligible if key in s.answers),
                "eligible": len(eligible),
                **self._letter_view(),
                **({"expected": self.items[self._seq - 1].letters}
                   if self.phase == Phase.REVEAL and self._seq else {}),
            }

    def _letter_view(self) -> Dict[str, int]:
        """손이 보여 주는 중일 때만 글자 번호 (호출자가 `_guard` 를 쥐고 있다)."""
        if self.phase != Phase.MOVING or not self._letter_total:
            return {}
        return {"letter": self._letter, "letter_total": self._letter_total}

    def live(self) -> Dict[str, object]:
        """교사 화면 ④. 정답 글자열은 여기(교사)에만 있다."""
        with self._guard:
            current = self.items[self.index] if 0 <= self.index < len(self.items) else None
            shown = self._shown if current is not None else None
            key = (self._seq, self.attempt)
            eligible = [s for s in self.students.values() if s.first_seq <= self._seq]
            answers = [s.answers.get(key) for s in eligible]
            submitted = [a for a in answers if a is not None]
            distribution = Counter(a[0] for a in submitted)
            times = [
                (a[1] - self._ready_at).total_seconds()
                for a in submitted
                if self._ready_at is not None
            ]
            stats = self.item_stats.get(key)
            per_item = []
            for seq in range(1, len(self.items) + 1):
                row = self.item_stats.get((seq, 2)) or self.item_stats.get((seq, 1))
                per_item.append({
                    "seq": seq,
                    "track": self.items[seq - 1].track,
                    "accuracy": row["accuracy"] if row else None,
                    "replayed": (seq, 2) in self.item_stats,
                })
            return {
                "class_id": self.class_id,
                "class_name": self.name,
                "phase": self.phase,
                "auto": self.auto,
                "seq": self._seq,
                "total": len(self.items),
                "attempt": self.attempt,
                "plan_id": self.plan_id,
                "item": None if shown is None else {
                    "track": shown.track,
                    "letters": shown.letters,
                    "hold_ms": shown.hold_ms,
                    "boundary": shown.boundary,
                },
                "seconds_left": self._seconds_left() if self.phase == Phase.ANSWERING else None,
                "answer_seconds": self.answer_seconds,
                "submitted": len(submitted),
                "eligible": len(eligible),
                "distribution": [
                    {"answer": a, "count": n} for a, n in distribution.most_common()
                ],
                "avg_seconds": (sum(times) / len(times)) if times else None,
                "result": None if stats is None else {
                    k: v for k, v in stats.items() if k != "pairs"
                },
                "wrong_pairs": [] if stats is None else [
                    {"expected": e, "given": g, "count": n}
                    for (e, g), n in stats["pairs"].most_common()  # type: ignore[union-attr]
                ],
                "accuracy_by_track": self._class_accuracy(),
                # 이번 세트에 채점된 답 수(트랙별) — ④ 세트 끝 요약의 "제출" (§85)
                "judged_by_track": {
                    track: sum(
                        int(stats["judged"])  # type: ignore[arg-type]
                        for (seq, _attempt), stats in self.item_stats.items()
                        if self.items[seq - 1].track == track
                    )
                    for track in TRACKS
                },
                "items": per_item,
                "students": [
                    {
                        "student_no": s.student_no,
                        "name": s.name,
                        "first_time": s.first_time,
                        "device_changes": s.device_changes,
                        "input_mode": s.input_mode,
                        "submitted": s.answers.get(key) is not None,
                        "eligible": s.first_seq <= self._seq,
                        "no_answers": s.no_answers,
                    }
                    for s in sorted(self.students.values(), key=lambda s: s.student_no)
                ],
                "demo": self.demo,
                "sets_done": self.sets_done,
                "cut_set": self.cut_set,
            }

    # ------------------------------------------------------------------ #
    # 안쪽
    # ------------------------------------------------------------------ #

    @property
    def _seq(self) -> int:
        """지금 문항 번호 (1부터). 시작 전 0."""
        return self.index + 1

    def _teacher(self) -> int:
        if self.teacher_session_id is None:
            raise ClassStateError("this class has ended")
        return self.teacher_session_id

    def _current_shown(self) -> PlannedItem:
        item = self.items[self.index]
        if self.attempt == 1:
            return item
        # 천천히 한 번 더 — 적응 규칙의 첫 오답과 같은 값 (RuleAdaptation.on_wrong_first)
        return PlannedItem(
            track=item.track,
            letters=item.letters,
            hold_ms=self._config.timing.hold_max_ms,
            boundary=BOUNDARY_EXPLICIT,
        )

    def _transition_ms(self, attempt: int) -> int:
        timing = self._config.timing
        return timing.transition_slow_ms if attempt == 2 else timing.transition_ms

    def _student_plan(self, mode: str) -> SessionPlan:
        disc = sum(1 for i in self.items if i.track == TRACK_DISCRIMINATION)
        return SessionPlan(
            discrimination_items=disc,
            word_items=len(self.items) - disc,
            input_mode=mode,
        )

    def _everyone_answered(self) -> bool:
        key = (self._seq, self.attempt)
        eligible = [s for s in self.students.values() if s.first_seq <= self._seq]
        return bool(eligible) and all(key in s.answers for s in eligible)

    def _seconds_left(self) -> Optional[int]:
        if self._answer_started is None:
            return None
        spent = (self._clock() - self._answer_started).total_seconds()
        return max(0, int(round(self.answer_seconds - spent)))

    def _record_attempt(self) -> None:
        """이 시도를 채점해 학생별 기록 세션에 쓴다. 한 번만 (`_revealed`)."""
        key = (self._seq, self.attempt)
        if key in self._revealed:
            return
        self._revealed.add(key)
        item = self._shown or self._current_shown()
        correct = judged = 0
        pairs: Counter = Counter()
        with self._db.session() as db:
            for student in self.students.values():
                if student.first_seq > self._seq:
                    continue
                given = student.answers.get(key)
                if given is None:
                    # 무응답 — 오답이 아니다. 기록하지 않고 따로 센다 (명세서 6장).
                    student.no_answers += 1
                    student.results.append({
                        "seq": self._seq, "attempt": self.attempt, "track": item.track,
                        "expected": item.letters, "answer": "", "result": NO_ANSWER,
                        "hints": [],
                    })
                    continue
                answer, answered_at = given
                judgement = judge_module.judge(item.letters, answer)
                row = Item(
                    session_id=student.session_id,   # 이 학생의 기록 세션에만
                    seq=self._seq,
                    track=item.track,
                    letters=item.letters,
                    hold_ms=item.hold_ms,
                    transition_ms=self._transition_ms(self.attempt),
                    boundary=item.boundary,
                    presented_at=self._presented_at,
                    ready_at=self._ready_at,
                    answered_at=answered_at,
                    answer=answer,
                    result=judgement.result,
                    attempt=self.attempt,
                )
                db.add(row)
                db.flush()
                for c in judgement.confusions:
                    db.add(Confusion(
                        item_id=row.id, track=item.track,
                        position=c.position, expected=c.expected, given=c.given,
                    ))
                    pairs[(c.expected, c.given)] += 1
                judged += 1
                correct += judgement.result == RESULT_CORRECT
                student.results.append({
                    "seq": self._seq, "attempt": self.attempt, "track": item.track,
                    "expected": item.letters, "answer": answer, "result": judgement.result,
                    "hints": self._hints(judgement),
                })
            db.commit()
        self.item_stats[key] = {
            "judged": judged,
            "correct": correct,
            "no_answer": sum(
                1 for s in self.students.values()
                if s.first_seq <= self._seq and key not in s.answers
            ),
            "accuracy": (correct / judged) if judged else None,
            "pairs": pairs,
        }

    def _hints(self, judgement: judge_module.Judgement) -> List[Dict[str, str]]:
        """틀린 칸의 손가락 차이 설명 — 설정의 혼동쌍 힌트 (공개 뒤에만)."""
        found = []
        for c in judgement.confusions:
            for pair in self._config.confusion_pairs:
                if frozenset(pair.pair) == frozenset((c.expected, c.given)):
                    found.append({"expected": c.expected, "given": c.given, "hint": pair.hint})
                    break
        return found

    def _pairs_for(self, letter: str) -> List[Dict[str, str]]:
        """이 글자와 헷갈리기 쉬운 짝 — 설정의 혼동쌍 (시범 화면용)."""
        out = []
        for pair in self._config.confusion_pairs:
            if letter in pair.pair:
                other = pair.pair[1] if pair.pair[0] == letter else pair.pair[0]
                out.append({"letter": other, "hint": pair.hint})
        return out

    def _class_accuracy(self) -> Dict[str, Optional[float]]:
        """트랙별로만. 합친 숫자는 만들지 않는다."""
        out: Dict[str, Optional[float]] = {}
        for track in TRACKS:
            judged = correct = 0
            for (seq, _attempt), stats in self.item_stats.items():
                if self.items[seq - 1].track == track:
                    judged += int(stats["judged"])  # type: ignore[arg-type]
                    correct += int(stats["correct"])  # type: ignore[arg-type]
            out[track] = (correct / judged) if judged else None
        return out

    def _student_summary(self, student: Student, *, whole_class: bool = False) -> Dict[str, object]:
        """학생 요약 — 기본은 이번 세트, `whole_class` 면 오늘 수업의 모든 세트 합계 (§86). 트랙은 따로."""
        results = [*student.earlier_results, *student.results] if whole_class else student.results
        by_track: Dict[str, Dict[str, object]] = {}
        for track in TRACKS:
            rows = [r for r in results if r["track"] == track and r["result"] != NO_ANSWER]
            by_track[track] = {
                "answered": len(rows),
                "correct": sum(1 for r in rows if r["result"] == RESULT_CORRECT),
                "no_answer": sum(
                    1 for r in results if r["track"] == track and r["result"] == NO_ANSWER
                ),
            }
        return {"by_track": by_track, "session_id": student.session_id}

    def _on_timer(self, tick: int, action: Callable[[], None]) -> None:
        with self._guard:
            if tick != self._tick:
                return  # 그사이 다른 일이 있었다
        try:
            action()
        except ClassError as exc:
            logger.info("class %s timer skipped: %s", self.class_id, exc)
        except DeviceCancelledError as exc:
            # 세트 끝 직전에 수업을 끝냈다 — end() 의 정지가 _finish_set 의 안전 자세를 취소했다 (§107).
            # 타이머 스레드에서 잡히지 않은 예외로 남기지 않는다.
            logger.info("class %s timer action cancelled: %s", self.class_id, exc)

    def _close_row(self, session_id: int, status: str) -> None:
        with self._db.session() as db:
            row = db.get(TrainingSession, session_id)
            if row is not None and row.status == "running":
                row.status = status
                row.ended_at = self._clock()
                db.commit()

    def _emit_letter(self, shown_tick: int) -> None:
        """"글자 2 / 3" — 번호만 나간다. 글자 이름 · 자세는 없다 (R7, §79)."""
        with self._guard:
            if self.phase != Phase.MOVING or self._drive_tick != shown_tick:  # 이 구동의 번호만 (§104)
                return
            event = {"type": "progress", "seq": self._seq, "letter": self._letter, "letter_total": self._letter_total}
        self._publish("students", event)
        self._changed()

    def _emit_phase(self) -> None:
        with self._guard:
            event = {
                "type": "phase",
                "phase": self.phase,
                "seq": self._seq,
                "total": len(self.items),
                "attempt": self.attempt,
                "students": len(self.students),
            }
            if self.phase == Phase.ANSWERING and self._shown is not None:
                event["length"] = len(self._shown.letters)
                event["answer_seconds"] = self.answer_seconds
            if self.phase == Phase.REVEAL and self._shown is not None:
                # 공개 뒤에만 정답이 학생 채널로 나간다.
                event["expected"] = self._shown.letters
        self._publish("students", event)
        self._changed()

    def _changed(self) -> None:
        self._publish("teacher", {"type": "changed"})


def close_orphaned_classes(
    database: Database,
    lock: SessionLock,
    clock: Callable[[], datetime],
    *,
    keep: Iterable[int] = (),
) -> List[int]:
    """서버 기동 때 — 이전 프로세스가 남긴 수업 세션(`source="class"`, running)을 aborted 로 닫고,
    락이 그중 하나에 물려 있으면 놓는다 (§107).

    수업은 메모리에만 있으므로 프로세스가 죽으면 그 수업을 이어 갈 수 없다. 남은 행은 고아다.
    락 만료 · heartbeat 규칙은 그대로다 — 공개 메서드 `holder()` · `release()` 만 쓴다 (R4, §50.5).
    `keep` 은 이 프로세스가 지금 들고 있는 세션 id (건드리지 않는다). 닫은 세션 id 를 돌려준다.
    """
    kept = set(keep)
    with database.session() as db:
        rows = db.scalars(
            select(TrainingSession).where(
                TrainingSession.source == CLASS_SOURCE,
                TrainingSession.status == "running",
            )
        ).all()
        closed = [row.id for row in rows if row.id not in kept]
        now = clock()
        for row in rows:
            if row.id in kept:
                continue
            row.status = "aborted"
            row.ended_at = now
        db.commit()
    holder = lock.holder()
    if holder is not None and holder in closed:
        lock.release(holder)
    return closed
