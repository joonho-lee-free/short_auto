"""📝 앱 안 기획: aion-shopping-shorts-factory 스킬 규칙으로 영상별 카피 7종 + 대사 + 장면 3개를 만듦.

Claude 대화를 오가지 않고 앱이 직접 (설정의 OpenAI 키) campaign.json 을 만든다.
장면(shots) 3개 = 15초를 5초씩 나눈 것. 생성 모델에 따라 조각 수가 달라도 장면을 합쳐 씀.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.shopping.campaigns import read_state
from app.shopping.guide import read_analysis
from app.shopping.plan import normalize_plan, write_plan

DEFAULT_FORMATS = ["시연", "추천", "리뷰", "언박싱", "ASMR"]
FORMAT_GUIDE = {
    "가이드형": "가이드 영상의 훅 방식·장면 순서·컷 리듬·설득 흐름을 그대로 따르되 문장·장면은 새로 (구조만 차용)",
    "시연": "제품이 실제로 작동하는 장면이 주인공. 같은 앵글 고정으로 전/후 변화, 버튼 누르면 반응하는 순간, 작동 부위 익스트림 클로즈업",
    "추천": "일상 공간(원룸·거실·책상)에 제품이 놓인 그림. 제품 있는 공간 vs 없는 공간, 손이 제품을 가리킴",
    "리뷰": "장단점 정리형. 손이 제품을 돌려보며 마감·재질 클로즈업. 실제 구매·사용 경험을 지어내지 말고 제품 사실만으로 장단점",
    "언박싱": "탑다운 앵글, 손으로 상자를 열고 완충재를 걷어내며 제품이 드러나는 리빌",
    "ASMR": "대사 없음. 손만 등장, 매크로 클로즈업, 제품 고유의 소리(버튼·다이얼·뚜껑·작동음)가 주인공. 음악 없음",
}


def distribute_formats(count: int, has_guide: bool, recommended: list[str] | None = None) -> list[str]:
    """영상 N개의 포맷 순서. 가이드가 있으면 1번 = 가이드형, 나머지는 추천 순서대로 돌아가며."""
    order = [f for f in (recommended or []) if f in DEFAULT_FORMATS]
    order += [f for f in DEFAULT_FORMATS if f not in order]
    out: list[str] = []
    if has_guide and count > 0:
        out.append("가이드형")
    i = 0
    while len(out) < count:
        out.append(order[i % len(order)])
        i += 1
    return out


RULES = """[반드시 지킬 규칙 — aion-shopping-shorts-factory 하우스 스타일]
- 너는 대한민국 상위 0.1% 쇼핑 숏폼 기획자·카피라이터. 실제 사람이 친구에게 추천하듯 자연스러운 구어체. 광고 티·번역투·AI 문체 금지.
- 영상 1편 = 15초 세로(9:16). 첫 3초 = 후킹(호기심·문제·결과). 구조: 상황 → 갈등 → 해결 → 혜택 → CTA.
- 제품이 화면의 주인공 (화면 시간 70% 이상). 사람은 손·팔·뒷모습 위주, 얼굴은 최대 1~2초.
- 등장인물은 한국인, 배경은 한국 집(원룸·아파트 거실·주방·책상).
- spoken_lines = 실제로 말하는 한국어 대사 1~2문장, 합쳐서 25~40자. ASMR 은 [] (대사 없음).
- 제품 사실(아래 [상품])에 없는 기능·수치·효능을 지어내지 말 것. 실제 구매·사용 경험("2주 써봤어요", "내돈내산")을 지어내지 말 것.
- 제3자 브랜드명·로고·쇼핑몰 이름 금지. 영상 안 글자(자막·제목) 없음 — 자막·대제목·CTA는 앱이 따로 입힘.
- thumbnail_text: 10~12자 내외 2줄 (' / ' 로 구분), 숫자·금액 활용. title: 10~12자.
- cta: 15자 안쪽 구매 유도 한 줄 (예: 궁금하면 아래에서 확인해보세요).
- youtube_description: 제품 키워드 2~3회 자연스럽게 + 끝에 해시태그 5개. seo_tags: 10개 (#포함).
- tiktok / instagram: 짧은 후킹 + CTA, 링크 자리는 [틱톡_링크안내] / [인스타_링크안내].
- 같은 포맷이 여러 편이면 상황·인물(자취생·신혼부부·부모님 선물 등)·첫 장면을 서로 다르게.
- shots: 15초를 5초씩 나눈 장면 3개. 각 장면은 영어로:
  image = 그 장면의 '멈춰 있는 첫 화면' 묘사 (제품 위치·구도·조명·공간, 손이 보이면 손만),
  motion = 그 5초 동안 무엇이 움직이는지 (카메라 움직임 + 손 동작 + 제품 작동),
  sound = 들리는 소리 (제품 소리·환경음; 음악·말소리는 쓰지 말 것).
  shots[1], shots[2] 는 앞 장면에서 자연스럽게 이어지게 (같은 공간·조명).
- callouts: 화면 중앙에 크게 띄울 포인트 2~3개. 각 8자 이내 명사형 (예: "FM·AM·SW", "LED 손전등", "USB 충전").
  [상품] 메모·사진에 있는 사실만. 문장·감탄사·이모지 금지."""

LOOP_RULES = """[무한 루프 — 끝이 처음으로 자연스럽게 이어지게]
- spoken_lines 의 마지막 문장은 끝맺지 말고, 첫 문장 앞에 붙여 읽으면 한 문장이 되는 '반쪽 문장'으로 끝낼 것.
  예) 첫 문장 "이 라디오 하나면 캠핑 준비 끝이에요." / 마지막 "그래서 요즘 가방에 꼭 넣는 게 바로" → 이어 읽으면 "…바로 이 라디오 하나면…".
- 대사로 CTA("아래에서 확인") 를 말하지 말 것 — CTA 는 화면 띠·설명란이 맡음. cta 칸은 그대로 채움.
- shots[2] 의 motion 은 마지막에 shots[0] image 와 같은 구도·위치로 돌아오며 끝나게 (끝 화면 = 첫 화면).
- 구조: 후킹 → 상황 → 해결 → 혜택 → (첫 문장으로 이어지는 반쪽 문장)."""


from app.shopping.features import prompt_lines as feature_lines  # noqa: E402


def build_prompt(state: dict, analysis: dict | None, formats: list[str], start_index: int) -> str:
    prod = state.get("product") or {}
    guide = state.get("guide") or {}
    lines = [
        RULES,
        *(["", LOOP_RULES] if (state.get("template") or {}).get("loop", True) else []),
        "",
        "[상품]",
        f"- 이름: {prod.get('name') or state.get('name')}",
        f"- 가격: {prod.get('price') or '알 수 없음'}",
        f"- 메모(사실): {prod.get('notes') or '-'}",
        *feature_lines(state),
    ]
    if analysis:
        p = analysis.get("product") or {}
        if p.get("selling_points"):
            lines.append("- 가이드 분석 장점(참고, 사진과 다르면 무시): " + ", ".join(map(str, p["selling_points"])))
    if guide and analysis:
        hook = analysis.get("hook") or {}
        lines += ["", "[가이드 영상 구조 — 구조만 참고, 문장 재사용 금지]", f"- 훅: {hook.get('type', '')} / {hook.get('first_3s', '')}"]
        for t in (analysis.get("timeline") or [])[:8]:
            if isinstance(t, dict):
                lines.append(f"  · {t.get('t', '')}: {t.get('screen', '')}")
        for k in ("persuasion", "cut_rhythm"):
            if analysis.get(k):
                lines.append(f"- {k}: {analysis[k]}")
    lines += ["", f"[만들 영상 — 정확히 {len(formats)}편]"]
    for i, f in enumerate(formats):
        lines.append(f"- index {start_index + i}: {f} — {FORMAT_GUIDE.get(f, '')}")
    idxs = ", ".join(str(start_index + i) for i in range(len(formats)))
    lines += [
        "",
        f"⚠️ videos 배열에 반드시 {len(formats)}개를 넣을 것 (index {idxs} 각각 하나씩, 빠뜨리거나 합치지 말 것). 아래 예시는 1개만 보인 것.",
        'JSON 하나만 출력: {"videos": [{"index": 1, "format": "...", "title": "...", "thumbnail_text": "... / ...", '
        '"script": "[0-5초 화면] … [발화] \\"…\\" …", "spoken_lines": ["..."], "cta": "...", "youtube_description": "...", '
        '"seo_tags": ["#..."], "tiktok": "...", "instagram": "...", "callouts": ["...", "..."], '
        '"shots": [{"image": "...", "motion": "...", "sound": "..."}, {…}, {…}]}]}',
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 🧬 복제형: 가이드 컷 구조 그대로 (컷 수·길이·순서·카메라·말 역할), 표현만 바꿈
# ---------------------------------------------------------------------------
CHARS_PER_SECOND = 6.0  # 1.4배속 한국어 TTS 기준 대략 1초에 6글자 (공백 포함)
VARIANTS = [
    "자취하는 20대 · 원룸",
    "맞벌이 신혼부부 · 아파트 주방/거실",
    "아이 키우는 30대 · 바쁜 아침",
    "부모님 선물 · 본가 거실",
    "캠핑·차박 · 야외",
    "직장인 · 사무실 책상",
    "반려동물 키우는 집",
    "주말 집콕 · 베란다",
]

REPLICATE_RULES = """[🧬 복제형 — 가이드 영상의 구조를 그대로, 표현만 우리 것]
- 아래 [가이드 컷 구성]의 컷 수·순서·각 컷 길이·카메라·동작·말의 역할을 그대로 따른다. 컷을 빼거나 합치거나 순서를 바꾸지 말 것.
- 바꾸는 것: 상품(우리 상품), 사람(한국인 손·부분), 공간(한국 집), 대사 문장(새로 씀). 가이드 대사를 번역·인용하지 말 것.
- cuts[i].line: 그 컷에서 말할 한국어 대사. 길이는 [대사 최대 글자] 이하, 컷 길이의 60~90%를 채우게. 말 없는 컷(말: 없음)은 "".
- cuts[i].image: 그 컷 첫 화면 (영어) — 가이드 컷의 구도·카메라를 그대로, 제품은 우리 상품, 손만 보이게.
- cuts[i].motion: 그 컷 동안의 움직임 (영어) — 가이드 컷의 카메라·동작을 그대로.
- cuts[i].sound: 들리는 소리 (영어, 음악·말소리 제외).
- cuts[i].action_ko: 그 컷에서 '우리 제품'이 하는 행동·보이는 모습 (한국어 한 문장, 예: "손가락이 버튼을 누르자 디스플레이 숫자가 올라감").
- cuts[i].camera_ko: 카메라 (한국어, 예: "탑다운 클로즈업, 천천히 밀고 들어감").
- cuts[i].background_ko: 배경·공간 (한국어, 가이드와 다른 한국 공간, 예: "원룸 책상, 오후 햇빛").
- cuts[i].screen_text: 가이드 컷에 화면 자막이 있으면 같은 역할의 '우리' 강조 문구 (8자 이내), 없으면 "".
- 대사는 실제 사람이 친구에게 말하듯 자연스러운 구어체, 줄바꿈 기호·따옴표 없이 한 줄로."""


def guide_cuts(analysis: dict | None) -> list[dict]:
    return [c for c in ((analysis or {}).get("cuts") or []) if isinstance(c, dict) and float(c.get("seconds") or 0) > 0]


def line_budget(seconds: float) -> int:
    return max(0, int((float(seconds) - 0.4) * CHARS_PER_SECOND))


def build_replicate_prompt(state: dict, analysis: dict | None, cuts: list[dict], index: int, total: int, used_hooks: list[str]) -> str:
    prod = state.get("product") or {}
    loop = (state.get("template") or {}).get("loop", True)
    variant = VARIANTS[(index - 1) % len(VARIANTS)]
    length = sum(float(c["seconds"]) for c in cuts)
    lines = [
        RULES.split("- shots:")[0].rstrip(),  # 하우스 스타일·사실 규칙 (장면 3개 규칙은 복제형에선 cuts 로 대체)
        "",
        REPLICATE_RULES,
    ]
    if loop:
        lines += ["- 무한 루프: 마지막 컷 대사는 첫 컷 대사 앞에 이어 읽히는 '반쪽 문장'으로 끝내고, 마지막 컷 화면은 첫 컷 구도로 돌아오며 끝남. CTA 를 말하지 말 것."]
    lines += [
        "",
        "[상품]",
        f"- 이름: {prod.get('name') or state.get('name')}",
        f"- 가격: {prod.get('price') or '알 수 없음'}",
        f"- 메모(사실): {prod.get('notes') or '-'}",
        *feature_lines(state),
    ]
    p = (analysis or {}).get("product") or {}
    if p.get("selling_points"):
        lines.append("- 가이드 분석 장점(참고, 사진·메모와 다르면 무시): " + ", ".join(map(str, p["selling_points"])))
    hook = (analysis or {}).get("hook") or {}
    if hook:
        lines.append(f"- 가이드 훅: {hook.get('type', '')} / {hook.get('first_3s', '')}")
    lines += ["", f"[가이드 컷 구성 — {len(cuts)}컷 · 총 {length:.1f}초, 이대로 복제]"]
    for i, c in enumerate(cuts):
        lines.append(f"- 컷 {i + 1} · {float(c['seconds']):.1f}초 · 역할 {c.get('role') or '-'} · 화면: {c.get('screen') or '-'} · "
                     f"카메라/동작: {' / '.join(x for x in (c.get('camera'), c.get('action')) if x) or '-'} · "
                     f"말: {c.get('speech') or '없음'} · 화면 자막: {c.get('onscreen_text') or '없음'}"
                     f"{'(' + c['text_position'] + ')' if c.get('text_position') else ''} · 대사 최대 {line_budget(c['seconds']) if c.get('speech') or not any(x.get('speech') for x in cuts) else 0}자")
    lines += [
        "",
        f"[이번 편 = {index}/{total}편] 상황·인물: {variant} (구조는 같고 상황·첫 훅 문장·공간만 이걸로 바꿈)",
    ]
    if used_hooks:
        lines.append("- 앞 편에서 이미 쓴 첫 대사 (겹치지 않게): " + " / ".join(used_hooks))
    lines += [
        "",
        f"⚠️ cuts 배열에 정확히 {len(cuts)}개 (컷 1~{len(cuts)} 순서대로).",
        'JSON 하나만 출력: {"title": "...", "thumbnail_text": "... / ...", "cta": "...", "youtube_description": "...", '
        '"seo_tags": ["#..."], "tiktok": "...", "instagram": "...", "callouts": ["...", "..."], '
        '"cuts": [{"line": "...", "image": "...", "motion": "...", "sound": "...", "action_ko": "...", "camera_ko": "...", '
        '"background_ko": "...", "screen_text": "..."}]}',
    ]
    return "\n".join(lines)


def make_replicate_plan(path: Path, state: dict, analysis: dict, client, count: int, progress=None) -> list[dict]:
    cuts = guide_cuts(analysis)
    videos: list[dict] = []
    used: list[str] = []
    for i in range(1, count + 1):
        if progress:
            progress.step(2, f"{i}/{count}편 쓰는 중 — 가이드 {len(cuts)}컷 구조 그대로")
        got = None
        for _ in range(2):  # 컷 수가 안 맞으면 한 번 더
            try:
                data = client.analyze(build_replicate_prompt(state, analysis, cuts, i, count, used))
            except Exception:  # noqa: BLE001
                data = None
            items = (data or {}).get("cuts") if isinstance(data, dict) else None
            if isinstance(items, list) and len([c for c in items if isinstance(c, dict)]) >= len(cuts):
                got = data
                break
        if got is None:
            raise ValueError(f"{i}번 기획에서 컷 {len(cuts)}개를 다 받지 못했어요. 다시 눌러 주세요.")
        items = [c for c in got["cuts"] if isinstance(c, dict)][: len(cuts)]
        budget_cut = not any(c.get("speech") for c in cuts)
        for c, g in zip(items, cuts):
            c["seconds"] = float(g["seconds"])  # 길이·역할은 가이드 그대로 (앱이 정함)
            c["role"] = g.get("role", "")
            c["guide"] = " · ".join(x for x in (g.get("screen"), g.get("camera"), g.get("action")) if x)
            cap = line_budget(g["seconds"]) if (g.get("speech") or budget_cut) else 0
            line = " ".join(str(c.get("line") or "").replace("\\n", " ").split())
            c["line"] = line if cap else ""
        got.update({"index": i, "format": "복제형", "cuts": items})
        first = next((c["line"] for c in items if c.get("line")), "")
        if first:
            used.append(first[:30])
        videos.append(got)
    return videos


def make_plan(path: Path, settings, analysis_client_factory, count: int, progress=None) -> dict:
    state = read_state(path)
    analysis = read_analysis(path)
    client0 = analysis_client_factory(settings.openai_api_key, settings.openai_analysis_model)
    if (state.get("gen_settings") or {}).get("plan_mode", "replicate") == "replicate" and guide_cuts(analysis):
        if progress:
            progress.step(1, f"복제형 — 가이드 {len(guide_cuts(analysis))}컷 구조로 {count}편")
        videos = make_replicate_plan(path, state, analysis or {}, client0, count, progress)
        if progress:
            progress.step(3, "저장 중")
        prod = state.get("product") or {}
        from app.shopping.plan import clean_coupang_url

        plan = normalize_plan({"product": {"name": prod.get("name") or state.get("name"), "url": clean_coupang_url(prod.get("coupang_url", ""))},
                               "videos": videos})
        plan["source"] = "app"
        plan["mode"] = "replicate"
        write_plan(path, plan)
        return plan
    has_guide = bool(state.get("guide") and analysis)
    formats = distribute_formats(count, has_guide, (analysis or {}).get("recommended_formats"))
    client = client0
    by_index: dict[int, dict] = {}

    def ask(fmts: list[str], start: int) -> None:
        """fmts 편을 요청해서 by_index 에 채움. AI 가 편수를 덜 주면 받은 만큼만."""
        try:
            data = client.analyze(build_prompt(state, analysis, fmts, start))
        except Exception:  # noqa: BLE001 — 한 번 실패해도 아래에서 한 편씩 다시 시도
            return
        got = data.get("videos") if isinstance(data, dict) else None
        if not isinstance(got, list):
            return
        items = [v for v in got if isinstance(v, dict)]
        wanted = set(range(start, start + len(fmts)))
        # index 가 제대로 붙어 있으면 그 번호로, 아니면 순서대로
        try:
            ids = [int(v.get("index")) for v in items]
        except (TypeError, ValueError):
            ids = []
        use_ids = len(ids) == len(items) and len(set(ids)) == len(ids) and set(ids) <= wanted
        for k, v in enumerate(items[: len(fmts)]):
            idx = ids[k] if use_ids else start + k
            if idx in by_index:
                continue
            f = fmts[idx - start]
            v["index"] = idx  # 번호·포맷은 앱이 정한 대로
            v["format"] = f
            if f == "ASMR":
                v["spoken_lines"] = []
            by_index[idx] = v

    for c0 in range(0, len(formats), 5):
        chunk = formats[c0: c0 + 5]
        if progress:
            progress.step(2, f"대본·카피 쓰는 중 ({c0 + 1}~{c0 + len(chunk)}번 / 총 {len(formats)}편)")
        ask(chunk, c0 + 1)
    # 빠진 편은 한 편씩 다시 (최대 2번)
    for attempt in range(2):
        missing = [i for i in range(1, len(formats) + 1) if i not in by_index]
        if not missing:
            break
        for i in missing:
            if progress:
                progress.step(2, f"빠진 {i}번 다시 쓰는 중 ({len(by_index)}/{len(formats)}편 완료)")
            ask([formats[i - 1]], i)
    if not by_index:
        raise ValueError("기획 결과를 읽지 못했어요. 다시 눌러 주세요.")
    missing = [i for i in range(1, len(formats) + 1) if i not in by_index]
    if missing:
        raise ValueError(f"{len(formats)}편 중 {len(by_index)}편만 만들어졌어요 (빠진 번호: {', '.join(map(str, missing))}). 다시 눌러 주세요.")
    videos = [by_index[i] for i in sorted(by_index)]
    if progress:
        progress.step(3, "저장 중")
    prod = state.get("product") or {}
    from app.shopping.plan import clean_coupang_url

    plan = normalize_plan({"product": {"name": prod.get("name") or state.get("name"), "url": clean_coupang_url(prod.get("coupang_url", ""))},
                           "videos": videos})
    plan["source"] = "app"
    write_plan(path, plan)
    return plan


def plan_steps() -> list[str]:
    return ["상품·가이드 정리", "포맷 배분", "편별 대본·카피·장면", "저장"]


def summary_line(plan: dict) -> str:
    fm = [f"{int(v['index']):03d} {v['format']}" for v in plan.get("videos", [])]
    return f"{len(fm)}편 기획 완료: " + " · ".join(fm)


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False)
