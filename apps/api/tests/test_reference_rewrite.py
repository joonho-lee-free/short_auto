"""🎬 레퍼런스로 새로 쓰기: 프롬프트 규칙 · 요청 모드."""

from app.scripts.generation import build_reference_rewrite_prompt
from app.scripts.models import NewScriptRequest


def test_prompt_rules():
    t = build_reference_rewrite_prompt("레퍼런스 받아쓰기 본문", "직장인 대상")
    for word in ("콜드오픈", "8~9", "1분 10초", "1.4배속", "책 속 내용", "레퍼런스 받아쓰기 본문", "직장인 대상"):
        assert word in t
    assert "[추가 지시]" not in build_reference_rewrite_prompt("본문")


def test_request_mode():
    assert NewScriptRequest(instruction="-", mode="reference").mode == "reference"
