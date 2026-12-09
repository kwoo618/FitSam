"""페이지 안 스크립트의 JS 구문 — `node --check`.

pytest 는 페이지의 JS 를 실행하지 않는다. 후속 B 때 `station.html` 에 같은 이름을 두 번 선언해
스크립트 전체가 돌지 않았는데 테스트는 모두 통과했다. 그래서 페이지마다 `src` 없는 `<script>` 를
이어 붙여(브라우저에서 한 전역을 같이 쓰므로, 블록 사이의 이름 충돌도 잡히게) `node --check` 로 본다.

**Node 가 없으면 건너뛰지 않고 실패한다** — 건너뛰면 이 검사가 조용히 꺼진다.
"""

import re
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

PAGES = ("station.html", "join.html", "index.html", "mockhand.html", "tv.html")
NODE = shutil.which("node")
# `src` 가 있는 것(vendor/qrcode.js)은 따로 파일이라 여기서 보지 않는다 (`tests/test_qrcode.py`).
# `\s` 앞에서만 `src` 로 본다 — `data-src=` 는 `src` 가 아니다.
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\ssrc\s*=)[^>]*>(.*?)</script>", re.S | re.I)


def join_inline_scripts(html: str) -> str:
    return "\n;\n".join(m.group(1) for m in INLINE_SCRIPT.finditer(html))


def inline_scripts(page: str) -> str:
    return join_inline_scripts((REPO_ROOT / "web" / page).read_text(encoding="utf-8"))


@pytest.mark.parametrize("page", PAGES)
def test_the_inline_scripts_of_each_page_parse(page, tmp_path):
    if NODE is None:
        pytest.fail(
            f"web/{page}: node is not installed, so the page scripts cannot be syntax-checked "
            "(install Node.js; this check is not skipped on purpose)"
        )
    code = inline_scripts(page)
    assert code.strip(), f"web/{page}: no inline <script> found"
    target = tmp_path / f"{page}.js"
    target.write_text(code, encoding="utf-8")
    result = subprocess.run([NODE, "--check", str(target)], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, f"web/{page}: node --check failed\n{result.stderr}"


def test_the_check_catches_a_name_declared_twice_across_blocks(tmp_path):
    """검사 자체가 동작하는지 — 지난번 결함(같은 이름 `const` 두 번)을 잡아야 한다."""
    if NODE is None:
        pytest.fail("node is not installed (this check is not skipped on purpose)")
    page = (
        "<script>const seconds = 1;</script><p></p><script src=\"x.js\">SRC_BODY</script>"
        "<script data-src=\"y\">function seconds() {}</script>"
    )
    code = join_inline_scripts(page)
    assert "SRC_BODY" not in code and "function seconds" in code
    target = tmp_path / "twice.js"
    target.write_text(code, encoding="utf-8")
    result = subprocess.run([NODE, "--check", str(target)], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode != 0 and "seconds" in result.stderr
