"""핏샘 v2 학생 화면(`join.html`)과 첫 화면(`index.html`)의 규칙.

명세서 4장 "학생 화면 정보 노출 규칙" · 9장 6번, DECISIONS §65 · §66.

- 문항이 진행 중인 화면(손을 보세요 · 답하기)에는 정답도 짝 힌트도 없다.
  짝 힌트는 시범 · 정답 공개 · 내 기록에만 있다 (§65 — §52 · §56 을 v2 에서 바꿈).
- 학생 화면에 영어 코드 · ms 단위 · 서버 원문이 없다.
- 글꼴은 이 서버가 내고 외부 주소를 부르지 않는다. 그라데이션 · 그림자 · 흐림이 없다.
"""

import re

from tests.test_routes import client, station  # noqa: F401


def _page(client, path):
    return client.get(path).text.replace("\r\n", "\n")


def _screen(body, name):
    """`<main id="screenX" data-screen="x">` 하나의 마크업."""
    start = re.search(rf'<main id="\w+" data-screen="{name}"', body).start()
    return body[start:body.index("</main>", start)]


def _visible(markup):
    markup = re.sub(r"<!--.*?-->", "", markup, flags=re.S)
    return re.sub(r"<[^>]+>", " ", markup)


def _style(body):
    return re.sub(r"/\*.*?\*/", "", body[body.index("<style>"):body.index("</style>")], flags=re.S)


def _script(body):
    return body[body.index("<script>"):body.index("</script>")]


# --------------------------------------------------------------------------- #
# 문항 중 — 정답 · 짝 힌트 없음
# --------------------------------------------------------------------------- #

def test_the_screens_during_an_item_carry_no_answer_and_no_pair_hint(client):
    body = _page(client, "/join.html")
    for name in ("watch", "answer"):
        markup = _screen(body, name)
        text = _visible(markup)
        for forbidden in ("짝", "헷갈", "pair", "Pair"):
            assert forbidden not in markup, (name, forbidden)
        # "정답이 공개되기 전까지 고칠 수 있어요" 안내만 된다 — 정답 자체를 적는 자리가 없다.
        assert text.replace("정답이 공개되기", "").count("정답") == 0, name
        # 큰 글자 자리가 없다 — 글자를 적을 곳이 없다.
        assert "demoLetter" not in markup and "compare" not in markup, name
    watch = _visible(_screen(body, "watch"))
    assert not re.search(r"[A-Za-z]", watch), watch


def test_pair_hints_live_only_on_demo_reveal_and_me(client):
    body = _page(client, "/join.html")
    assert "헷갈리기 쉬운 짝" in _screen(body, "demo")
    assert "헷갈리기 쉬운 짝" in _screen(body, "reveal")
    assert "조금 더 볼 글자" in _screen(body, "me")


def test_the_hand_moving_screen_is_dark(client):
    body = _page(client, "/join.html")
    style = _style(body)
    assert "--night: #172F60;" in style
    assert 'body[data-screen="watch"]' in style and "var(--night)" in style


# --------------------------------------------------------------------------- #
# 개발자용 정보 없음
# --------------------------------------------------------------------------- #

def test_the_student_markup_shows_no_codes_or_milliseconds(client):
    body = _page(client, "/join.html")
    markup = body[body.index("<body"):body.index("<script>")]
    text = _visible(markup)
    # 브랜드 표기 FITSAM 과 "교사 PC" 만 영문 예외다 (REVIEW_QUEUE 단계 0 · 1).
    words = set(re.findall(r"[A-Za-z_]+", text)) - {"FITSAM", "PC"}
    assert not words, words
    assert not re.search(r"\d\s*ms\b", body)


def test_the_student_script_never_prints_server_text(client):
    script = _script(_page(client, "/join.html"))
    for line in script.splitlines():
        if "textContent" in line or "innerHTML" in line:
            assert "detail" not in line and ".message" not in line, line
    assert "innerHTML" not in script


# --------------------------------------------------------------------------- #
# 글꼴 · 외부 주소 · 장식
# --------------------------------------------------------------------------- #

def test_the_new_pages_use_local_fonts_and_no_external_address(client):
    for path in ("/join.html", "/index.html"):
        body = _page(client, path)
        assert "http://" not in body and "https://" not in body and "<link" not in body and "<script src=" not in body
        fonts = re.findall(r'url\("(fonts/[^"]+\.woff2)"\)', body)
        assert fonts, path
        for font in fonts:
            assert client.get(f"/{font}").status_code == 200, font
        assert 'src="img/fitsam_icon.png"' in body
        style = _style(body)
        for effect in ("gradient", "box-shadow", "text-shadow", "blur", "filter:"):
            assert effect not in style, (path, effect)


def test_the_role_screen_has_both_cards(client):
    body = _page(client, "/index.html")
    text = _visible(body)
    for said in ("수업에 참여하기", "수업 운영하기", "학번", "이름", "교사 비밀번호",
                 "교사는 설계하고, 학생은 보고 익히는 맞춤형 지문자 로봇손", "운영 안내"):
        assert said in text, said
    assert 'id="studentNo"' in body and 'id="teacherPassword"' in body
