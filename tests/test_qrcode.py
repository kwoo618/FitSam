"""오프라인 QR 부호기 `web/vendor/qrcode.js` — 알려진 값과 맞춘다 (DECISIONS §67).

부호기를 내려받지 않고 직접 썼으므로, 표준 예시 값으로 핵심 부품을 고정한다:
Reed-Solomon(HELLO WORLD 1-M), 형식 정보(M, 마스크 0), 버전 정보(7).
휴대폰으로 실제로 읽히는지는 REVIEW_QUEUE 실기 확인 목록에 있다.
**Node 가 없으면 건너뛰지 않고 실패한다** (`tests/test_page_js.py` 와 같은 기준) — 건너뛰면 검사가 조용히 꺼진다.
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

QR = REPO_ROOT / "web" / "vendor" / "qrcode.js"
NODE = shutil.which("node")

SCRIPT = r"""
const qr = require(process.argv[1]);
const data = [32,91,11,120,209,114,220,77,67,64,236,17,236,17,236,17];
const q = qr.encode("http://192.168.0.12:8000/join");
const rows = [];
for (let r = 0; r < q.size; r++) { let s = ""; for (let c = 0; c < q.size; c++) s += q.dark(r, c) ? "1" : "0"; rows.push(s); }
const long = qr.encode("http://192.168.100.200:8000/join?" + "x".repeat(150));
console.log(JSON.stringify({
  rs: qr._reedSolomon(data, 10),
  format: qr._formatBits(0),
  version7: qr._versionBits(7),
  hello: qr._dataCodewords(Array.from(Buffer.from("hi")), 1),
  size: q.size, version: q.version, rows,
  longVersion: long.version,
}));
"""


@pytest.fixture(scope="module")
def out():
    if NODE is None:
        pytest.fail(
            f"{QR.relative_to(REPO_ROOT).as_posix()}: node is not installed, so the QR encoder cannot be checked "
            "(install Node.js; this check is not skipped on purpose)"
        )
    result = subprocess.run(
        [NODE, "-e", SCRIPT, str(QR)], capture_output=True, text=True, check=True
    )
    return json.loads(result.stdout)


def test_reed_solomon_matches_the_standard_example(out):
    assert out["rs"] == [196, 35, 39, 119, 235, 215, 231, 226, 93, 23]


def test_format_and_version_bits_match_the_tables(out):
    assert format(out["format"], "015b") == "101010000010010"  # M, 마스크 0
    assert format(out["version7"], "018b") == "000111110010010100"


def test_byte_mode_codewords(out):
    # 0100 | 00000010 | 'h' 'i' | 0000 → 패딩 EC 11
    assert out["hello"][:4] == [0x40, 0x26, 0x86, 0x90]
    assert out["hello"][4:6] == [0xEC, 0x11] and len(out["hello"]) == 16


def test_a_join_address_has_finders_and_timing(out):
    rows, n = out["rows"], out["size"]
    assert n == 17 + 4 * out["version"]
    finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for r in range(7):
        assert rows[r][:7] == finder[r]
        assert rows[r][n - 7:] == finder[r]
        assert rows[n - 7 + r][:7] == finder[r]
    timing = rows[6][8:n - 8]
    assert timing == ("10" * n)[: len(timing)]
    assert rows[n - 8][8] == "1"  # 늘 어두운 칸


def test_longer_text_moves_to_a_larger_version(out):
    assert 7 <= out["longVersion"] <= 10


def test_the_vendor_file_loads_nothing_from_outside():
    text = QR.read_text(encoding="utf-8")
    for word in ("fetch(", "XMLHttpRequest", "import(", "require(", "WebSocket", "<script"):
        assert word not in text, word
