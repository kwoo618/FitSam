"""DB 파일 위치 — 저장소 기준 절대 경로, `FITSAM_DB_PATH` 로 바꿀 수 있다 (DECISIONS §71).

예전에는 상대 경로(`station.db`)라 다른 폴더에서 띄우면 그 폴더에 빈 DB 가 생길 수 있었다.
저장소의 `station.db` 는 열지 않는다 — 경로 계산과 임시 폴더의 파일로만 본다.
"""

from pathlib import Path

import pytest

from server import db
from server.db import DB_PATH_ENV, DEFAULT_DB_PATH, Database, database_path, database_url
from server.device.mock import MockDevice
from server.routes import build_station
from tests.conftest import REAL_POSES, REAL_WORDS, REPO_ROOT


@pytest.fixture(autouse=True)
def no_db_env(monkeypatch):
    monkeypatch.delenv(DB_PATH_ENV, raising=False)


def test_the_default_is_station_db_at_the_repo_root_whatever_the_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert DEFAULT_DB_PATH == REPO_ROOT / "station.db"
    assert database_path() == DEFAULT_DB_PATH
    assert database_path().is_absolute()
    assert database_url() == "sqlite+pysqlite:///" + DEFAULT_DB_PATH.as_posix()
    assert db.DEFAULT_DATABASE_URL == database_url()


def test_fitsam_db_path_picks_another_file(tmp_path, monkeypatch):
    target = tmp_path / "booth" / "rehearsal.db"
    monkeypatch.setenv(DB_PATH_ENV, str(target))
    assert database_path() == target
    assert database_url().endswith(target.as_posix())


def test_a_relative_fitsam_db_path_is_relative_to_the_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(DB_PATH_ENV, "rehearsal.db")
    assert database_path() == (REPO_ROOT / "rehearsal.db").resolve()


def test_a_blank_fitsam_db_path_means_the_default(monkeypatch):
    monkeypatch.setenv(DB_PATH_ENV, "   ")
    assert database_path() == DEFAULT_DB_PATH


def test_the_station_built_from_another_folder_writes_to_the_chosen_file(tmp_path, monkeypatch, config):
    """서버를 띄우는 경로(`build_station()` 의 기본 DB)가 현재 폴더가 아니라 정한 파일을 연다."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    target = tmp_path / "rehearsal.db"
    monkeypatch.setenv(DB_PATH_ENV, str(target))
    station = build_station(
        config_path=REAL_POSES, words_path=REAL_WORDS,
        device=MockDevice(config, sleep=lambda s: None), background=lambda w: w(),
    )
    try:
        assert Path(station.database.url.split("///", 1)[1]) == target
        assert target.exists()
        assert not (elsewhere / "station.db").exists()
    finally:
        station.database.engine.dispose()  # Windows 에서 임시 폴더 정리 때 파일이 잠겨 있지 않게


def test_without_the_variable_the_database_points_at_the_repo_file(tmp_path, monkeypatch):
    """파일을 열지는 않는다(엔진은 첫 연결 때 연다) — 다른 폴더에서도 URL 이 저장소 파일이다."""
    monkeypatch.chdir(tmp_path)
    assert Database().url == database_url(DEFAULT_DB_PATH)
    assert not (tmp_path / "station.db").exists()
