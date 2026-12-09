"""🎬 전체 씬 합치기 설정: 씬 선택·순서 + 쇼츠 대제목(2줄) + 위/아래 색상 띠(매트).

저장 위치: outputs/<프로젝트>/merge_settings.json

- 씬 선택·순서(order / excluded): 씬 번호 대신 "제목|나레이션 앞부분" 키로 기억 → 씬 추가·삭제로 번호가 바뀌어도 유지
  새로 생긴 씬은 대본 순서 위치에 자동으로 "포함" 상태로 들어갑니다.
- 대제목(title): 2줄(줄마다 글자·색·크기), 위쪽에 표시. 영상 내내 / 처음 N초만.
- 위 띠(top_band): 대제목 뒤 반투명 매트 (색·투명도·높이, 높이 자동=제목에 맞춤). 대제목과 같은 시간 동안 표시.
- 아래 띠(bottom_band): 자막 뒤 반투명 매트. 자막보다 아래 층에 깔리도록 씬 미리보기(자막 입히기) 단계에서 그립니다.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

MERGE_SETTINGS_FILENAME = "merge_settings.json"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_SETTINGS: dict = {
    "order": [],
    "excluded": [],
    "title": {
        "enabled": False,
        "lines": [
            {"text": "", "color": "#ffffff", "size": 92},
            {"text": "", "color": "#ff2d2d", "size": 92},
        ],
        "font": "",  # 비우면 자막 글꼴
        "bold": True,
        "outline": 6,
        "outline_color": "#000000",
        "y_pct": 5.0,  # 위에서 몇 % 지점부터
        "line_gap": 1.22,  # 줄 간격 (글자 크기 배수)
        "mode": "all",  # all = 영상 내내, first = 처음 N초
        "seconds": 3.0,
        "fade": True,
        # ✨ 깜빡임: style onoff(켜짐↔꺼짐) · pulse(숨쉬듯 흐려졌다 밝아짐) · color(색 바뀌기)
        #   seconds = 처음 몇 초만 깜빡임 (0 = 보이는 동안 내내), lines = all · 1 · 2, speed = slow · normal · fast
        "blink": {"enabled": False, "style": "onoff", "seconds": 3.0, "lines": "all", "speed": "normal", "color": "#ffe14d"},
    },
    # auto=True: 제목/자막에 맞춰 자동 (pad_pct = 위아래 여백, shift_pct = 위(-)·아래(+)로 옮기기)
    # auto=False: 직접 지정 (top_pct = 위에서 몇 %, from_bottom_pct = 아래에서 몇 %, height_pct = 두께)
    "top_band": {"enabled": True, "auto_height": True, "pad_pct": 2.2, "shift_pct": 0.0, "top_pct": 0.0, "height_pct": 20.0, "color": "#000000", "opacity": 55},
    "bottom_band": {"enabled": False, "auto": True, "pad_pct": 2.5, "shift_pct": 0.0, "height_pct": 16.0, "from_bottom_pct": 10.0, "color": "#000000", "opacity": 45},
}


BLINK_STYLES = ("onoff", "pulse", "color")
BLINK_PERIOD = {"slow": 1.0, "normal": 0.6, "fast": 0.36}  # 한 번 깜빡이는 데 걸리는 초 (켜짐+꺼짐)


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, x))


def _color(v, default: str) -> str:
    return v if isinstance(v, str) and _HEX.match(v) else default


def normalize_settings(raw: dict | None) -> dict:
    d = json.loads(json.dumps(DEFAULT_SETTINGS))
    raw = raw if isinstance(raw, dict) else {}
    d["order"] = [str(k) for k in raw.get("order", []) if isinstance(k, (str, int))][:500]
    d["excluded"] = [str(k) for k in raw.get("excluded", []) if isinstance(k, (str, int))][:500]
    d["transition"] = normalize_transition(raw.get("transition"))
    t_raw = raw.get("title") if isinstance(raw.get("title"), dict) else {}
    t = d["title"]
    t["enabled"] = bool(t_raw.get("enabled", t["enabled"]))
    lines = t_raw.get("lines") if isinstance(t_raw.get("lines"), list) else []
    for i in range(2):
        src = lines[i] if i < len(lines) and isinstance(lines[i], dict) else {}
        t["lines"][i] = {
            "text": " ".join(str(src.get("text", "")).split())[:60],
            "color": _color(src.get("color"), t["lines"][i]["color"]),
            "size": _num(src.get("size"), 30, 200, t["lines"][i]["size"]),
        }
    t["font"] = str(t_raw.get("font", "") or "").strip()[:80]
    t["bold"] = bool(t_raw.get("bold", True))
    t["outline"] = _num(t_raw.get("outline"), 0, 20, 6)
    t["outline_color"] = _color(t_raw.get("outline_color"), "#000000")
    t["y_pct"] = _num(t_raw.get("y_pct"), 0, 90, 5.0)
    t["line_gap"] = _num(t_raw.get("line_gap"), 0.9, 2.5, 1.22)
    t["mode"] = "first" if t_raw.get("mode") == "first" else "all"
    t["seconds"] = _num(t_raw.get("seconds"), 0.5, 60, 3.0)
    t["fade"] = bool(t_raw.get("fade", True))
    bl_raw = t_raw.get("blink") if isinstance(t_raw.get("blink"), dict) else {}
    bl = t["blink"]
    bl["enabled"] = bool(bl_raw.get("enabled", False))
    bl["style"] = bl_raw.get("style") if bl_raw.get("style") in BLINK_STYLES else "onoff"
    bl["seconds"] = _num(bl_raw.get("seconds"), 0, 60, 3.0)
    bl["lines"] = str(bl_raw.get("lines")) if str(bl_raw.get("lines")) in ("all", "1", "2") else "all"
    bl["speed"] = bl_raw.get("speed") if bl_raw.get("speed") in BLINK_PERIOD else "normal"
    bl["color"] = _color(bl_raw.get("color"), "#ffe14d")
    for key in ("top_band", "bottom_band"):
        b_raw = raw.get(key) if isinstance(raw.get(key), dict) else {}
        b = d[key]
        b["enabled"] = bool(b_raw.get("enabled", b["enabled"]))
        b["color"] = _color(b_raw.get("color"), b["color"])
        b["opacity"] = _num(b_raw.get("opacity"), 0, 100, b["opacity"])
        b["height_pct"] = _num(b_raw.get("height_pct"), 1, 80, b["height_pct"])
        b["pad_pct"] = _num(b_raw.get("pad_pct"), 0, 15, b["pad_pct"])
        b["shift_pct"] = _num(b_raw.get("shift_pct"), -30, 30, b["shift_pct"])
        if key == "top_band":
            b["auto_height"] = bool(b_raw.get("auto_height", True))
            b["top_pct"] = _num(b_raw.get("top_pct"), 0, 95, b["top_pct"])
        else:
            b["auto"] = bool(b_raw.get("auto", True))
            b["from_bottom_pct"] = _num(b_raw.get("from_bottom_pct"), 0, 80, b["from_bottom_pct"])
    return d


# 🎞️ 씬 전환 효과 (전체 씬 합치기에서 씬과 씬 사이) — ffmpeg xfade 이름
TRANSITIONS = {
    "none": None,
    "fade": "fadeblack",     # 검은 화면으로 페이드
    "dissolve": "fade",      # 겹치며 서서히
    "flash": "fadewhite",    # 화이트 플래시
    "zoom": "zoomin",        # 줌 전환
    "whip": "slideleft",     # 휙 넘기기
    "slide_up": "slideup",   # 위로 밀기
    "circle": "circleopen",  # 원형으로 열기
}
AUTO_TRANSITIONS = ("dissolve", "zoom", "whip", "flash", "slide_up")


def normalize_transition(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    kind = raw.get("type") if raw.get("type") in (*TRANSITIONS, "auto") else "none"
    return {"type": kind, "seconds": _num(raw.get("seconds"), 0.15, 1.0, 0.35)}


def transition_names(settings: dict, n_cuts: int) -> list[str]:
    """씬 경계마다 쓸 xfade 이름 (n_cuts = 씬 수 - 1). 없음이면 빈 목록."""
    t = settings.get("transition") or {}
    kind = t.get("type", "none")
    if kind == "none" or n_cuts <= 0:
        return []
    if kind == "auto":
        return [TRANSITIONS[AUTO_TRANSITIONS[i % len(AUTO_TRANSITIONS)]] for i in range(n_cuts)]
    return [TRANSITIONS[kind]] * n_cuts


def transition_sig(settings: dict) -> str:
    t = settings.get("transition") or {}
    return "" if t.get("type", "none") == "none" else json.dumps(t, sort_keys=True)


def settings_path(project_dir: Path) -> Path:
    return project_dir / MERGE_SETTINGS_FILENAME


def _style_part(settings: dict) -> dict:
    """프로젝트 사이에 이어지는 부분: 대제목 + 위/아래 띠 (씬 선택·순서는 제외)."""
    return {k: v for k, v in settings.items() if k not in ("order", "excluded")}


def _is_default_style(settings: dict) -> bool:
    return _style_part(settings) == _style_part(normalize_settings(None))


def read_settings(project_dir: Path) -> dict:
    p = settings_path(project_dir)
    s = normalize_settings(None)
    if p.exists():
        try:
            s = normalize_settings(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            s = normalize_settings(None)
    # 🔁 대제목·띠를 직접 바꾼 적 없으면 마지막으로 저장한 합치기 설정을 이어받음
    if _is_default_style(s):
        from app.production.shared_defaults import inherited

        def extract(d: dict):
            st = normalize_settings(d)
            return None if _is_default_style(st) else _style_part(st)

        shared = inherited(project_dir, "merge_style", MERGE_SETTINGS_FILENAME, extract)
        if isinstance(shared, dict):
            s = normalize_settings({**shared, "order": s["order"], "excluded": s["excluded"]})
    return s


def write_settings(project_dir: Path, raw: dict) -> dict:
    s = normalize_settings(raw)
    settings_path(project_dir).write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    # 🔁 다음 새 프로젝트도 이 대제목·띠 설정으로 시작
    from app.production.shared_defaults import set_shared

    set_shared(project_dir, "merge_style", _style_part(s))
    return s


def copy_style_from(project_dir: Path, src_dir: Path) -> bool:
    """📥 다른 프로젝트의 전체 씬 합치기 설정(대제목·띠·전환·강조 등)을 이 프로젝트로. 씬 선택·순서는 이 프로젝트 것 유지."""
    p = settings_path(src_dir)
    if not p.is_file():
        return False
    try:
        src = normalize_settings(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return False
    cur = read_settings(project_dir)
    write_settings(project_dir, {**_style_part(src), "order": cur["order"], "excluded": cur["excluded"]})
    return True


# ---------------------------------------------------------------------------
# 씬 선택·순서
# ---------------------------------------------------------------------------

def scene_keys(scenes: list[dict]) -> list[str]:
    """씬마다 번호가 바뀌어도 유지되는 키. 같은 키가 여러 개면 #2, #3 을 붙임."""
    seen: dict[str, int] = {}
    keys: list[str] = []
    for sc in scenes:
        base = f"{str(sc.get('title') or '').strip()}|{' '.join(str(sc.get('narration') or '').split())[:40]}"
        if base == "|":
            base = f"scene-{sc.get('scene_id')}"
        seen[base] = seen.get(base, 0) + 1
        keys.append(base if seen[base] == 1 else f"{base}#{seen[base]}")
    return keys


def merge_plan(project_dir: Path, settings: dict | None = None) -> list[dict]:
    """합치기 순서대로 [{scene_id, key, title, included}] (빠진 씬도 순서 자리 유지)."""
    from app.production.structured_scenes import _read_video_scenes

    settings = settings or read_settings(project_dir)
    scenes = sorted(_read_video_scenes(project_dir), key=lambda sc: int(sc.get("scene_id", 0)))
    keys = scene_keys(scenes)
    by_key = dict(zip(keys, scenes))
    excluded = set(settings.get("excluded") or [])
    ordered = [k for k in settings.get("order") or [] if k in by_key]
    # 새로 생긴 씬: 대본에서 바로 앞 씬 다음 자리에 끼워 넣음
    for i, k in enumerate(keys):
        if k in ordered:
            continue
        prev_keys = [pk for pk in keys[:i] if pk in ordered]
        pos = ordered.index(prev_keys[-1]) + 1 if prev_keys else 0
        ordered.insert(pos, k)
    return [
        {
            "scene_id": int(by_key[k].get("scene_id", 0)),
            "key": k,
            "title": str(by_key[k].get("title") or ""),
            "included": k not in excluded,
        }
        for k in ordered
    ]


def merge_plan_ids(project_dir: Path) -> list[int]:
    return [p["scene_id"] for p in merge_plan(project_dir) if p["included"]]


def settings_sig(settings: dict) -> str:
    """합친 결과에 영향을 주는 설정 (씬 미리보기에 들어가는 아래 띠는 미리보기 쪽에서 따로 확인)."""
    return json.dumps({"title": settings.get("title"), "top_band": settings.get("top_band")}, sort_keys=True, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 그리기 (ffmpeg drawbox + ASS)
# ---------------------------------------------------------------------------

def _ff_color(hex_color: str, opacity_pct: float) -> str:
    return f"0x{hex_color.lstrip('#').upper()}@{max(0.0, min(1.0, opacity_pct / 100.0)):.2f}"


def _ass_color(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _title_font(settings: dict, project_dir: Path) -> str:
    font = settings["title"].get("font") or ""
    if font:
        return font
    try:
        from app.production.subtitle_style import read_subtitle_style

        return read_subtitle_style(project_dir).get("font") or "Malgun Gothic"
    except Exception:
        return "Malgun Gothic"


def title_layout(settings: dict, project_dir: Path, width: int, height: int) -> list[dict]:
    """대제목 줄별 실제 크기(px, 화면 폭에 맞춰 자동 축소)와 위치."""
    from app.production.scene_subtitles import _estimate_width, _load_font

    t = settings["title"]
    k = min(width, height) / 1080.0
    font = _title_font(settings, project_dir)
    max_w = width * 0.92 - 2 * t["outline"] * k
    y = t["y_pct"] / 100.0 * height
    out = []
    for idx, ln in enumerate(t["lines"]):
        text = ln["text"].strip()
        if not text:
            continue
        px = ln["size"] * k
        f = _load_font(font, t["bold"], int(round(px)))
        w = float(f.getlength(text)) if f is not None else _estimate_width(text, px)
        shrunk = False
        if w > max_w and w > 0:
            px = px * max_w / w
            shrunk = True
        out.append({"text": text, "color": ln["color"], "px": px, "y": y, "shrunk": shrunk, "index": idx})
        y += px * t.get("line_gap", 1.22)
    return out


def _clip_box(y: float, h: float, height: int) -> tuple[float, float]:
    y = max(0.0, min(float(height) - 1, y))
    h = max(1.0, min(float(height) - y, h))
    return y, h


def top_band_box(settings: dict, project_dir: Path, width: int, height: int) -> tuple[float, float]:
    """위 띠 (y, h).
    자동: 대제목을 감싸는 띠 (여백 pad_pct 로 두께, shift_pct 로 위아래 이동).
    직접: top_pct(위에서 %) 부터 height_pct 두께."""
    b = settings["top_band"]
    if b.get("auto_height", True):
        lay = title_layout(settings, project_dir, width, height)
        if lay:
            pad = b.get("pad_pct", 2.2) / 100.0 * height
            top = lay[0]["y"] - pad
            bottom = lay[-1]["y"] + lay[-1]["px"] * 1.22 + pad
            shift = b.get("shift_pct", 0.0) / 100.0 * height
            top += shift
            bottom += shift
            # 제목이 맨 위 근처면 화면 꼭대기까지 붙여서 깔끔하게
            if top < 0.04 * height and shift <= 0:
                top = 0.0
            return _clip_box(top, bottom - top, height)
    return _clip_box(b.get("top_pct", 0.0) / 100.0 * height, b["height_pct"] / 100.0 * height, height)


def top_band_height(settings: dict, project_dir: Path, width: int, height: int) -> float:
    y, h = top_band_box(settings, project_dir, width, height)
    return y + h


def bottom_band_box(settings: dict, project_dir: Path, width: int, height: int) -> tuple[float, float] | None:
    """아래 띠 (y, h).
    자동: 자막 위치·크기에 맞춤 (여백 pad_pct 로 두께, shift_pct 로 위아래 이동).
    직접: from_bottom_pct(아래에서 %) 위로 height_pct 두께."""
    b = settings["bottom_band"]
    if not b.get("enabled"):
        return None
    if b.get("auto", True):
        try:
            from app.production.subtitle_style import effective_offset_pct, read_subtitle_style

            style = read_subtitle_style(project_dir)
            if style.get("position", "bottom") == "bottom" and style.get("pos_x") is None:
                k = min(width, height) / 1080.0
                lines = 1 if style.get("lines", 2) == 1 else 2
                text_h = float(style.get("size", 62)) * k * 1.3 * lines
                margin = effective_offset_pct(style, width, height) / 100.0 * height
                pad = b.get("pad_pct", 2.5) / 100.0 * height
                h = text_h + 2 * pad
                y = height - margin - text_h - pad + b.get("shift_pct", 0.0) / 100.0 * height
                return _clip_box(y, h, height)
        except Exception:
            pass
    h = b["height_pct"] / 100.0 * height
    y = height - b["from_bottom_pct"] / 100.0 * height - h
    return _clip_box(y, h, height)


def band_boxes_pct(settings: dict, project_dir: Path, width: int, height: int) -> dict:
    """화면에 보여줄 현재 띠 위치·두께(%) — 자동→직접으로 바꿀 때 지금 모양 그대로 시작하도록."""
    out: dict = {}
    try:
        y, h = top_band_box(settings, project_dir, width, height)
        out["top"] = {"top_pct": round(y / height * 100, 1), "height_pct": round(h / height * 100, 1)}
    except Exception:
        pass
    try:
        forced = json.loads(json.dumps(settings))
        forced["bottom_band"]["enabled"] = True
        box = bottom_band_box(forced, project_dir, width, height)
        if box:
            y, h = box
            out["bottom"] = {"from_bottom_pct": round((height - y - h) / height * 100, 1), "height_pct": round(h / height * 100, 1)}
    except Exception:
        pass
    return out


def bottom_band_filter(project_dir: Path, width: int, height: int) -> str:
    """씬 미리보기에서 자막 밑에 깔 drawbox (없으면 "")."""
    settings = read_settings(project_dir)
    box = bottom_band_box(settings, project_dir, width, height)
    if box is None:
        return ""
    y, h = box
    b = settings["bottom_band"]
    return f"drawbox=x=0:y={int(y)}:w=iw:h={int(h)}:color={_ff_color(b['color'], b['opacity'])}:t=fill"


def bottom_band_sig(project_dir: Path) -> str:
    s = read_settings(project_dir)
    return json.dumps(s["bottom_band"], sort_keys=True) if s["bottom_band"].get("enabled") else ""


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int((t % 3600) // 60):02d}:{t % 60:05.2f}"


def title_ass(settings: dict, project_dir: Path, width: int, height: int, duration: float) -> str | None:
    t = settings["title"]
    if not t.get("enabled"):
        return None
    lay = title_layout(settings, project_dir, width, height)
    if not lay:
        return None
    from app.production.subtitle_style import font_line_ratio

    k = min(width, height) / 1080.0
    font = _title_font(settings, project_dir)
    ratio = font_line_ratio(font, t["bold"])
    end = min(duration, t["seconds"]) if t["mode"] == "first" else duration
    fade = "{\\fad(200,350)}" if t.get("fade") else ""
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "ScaledBorderAndShadow: yes", "WrapStyle: 2", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Title,{font},{round(lay[0]['px'] * ratio)},&H00FFFFFF,&H000000FF,{_ass_color(t['outline_color'])},&H80000000,{-1 if t['bold'] else 0},0,0,0,100,100,0,0,1,{round(t['outline'] * k, 1)},{round(2 * k, 1)},8,0,0,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    bl = t.get("blink") or {}
    for i, ln in enumerate(lay):
        text = ln["text"].replace("{", "(").replace("}", ")")
        base = f"\\an8\\pos({width // 2},{int(ln['y'])})\\fs{round(ln['px'] * ratio)}\\c{_ass_color(ln['color'])}"
        blinking = bl.get("enabled") and (bl.get("lines", "all") == "all" or bl.get("lines") == str(ln.get("index", i) + 1))
        if not blinking:
            head.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(end)},Title,,0,0,0,,{fade}{{{base}}}{text}")
            continue
        head += _blink_events(bl, base, text, ln["color"], end, fade)
    return "\n".join(head)


def _blink_events(bl: dict, base: str, text: str, color: str, end: float, fade: str) -> list[str]:
    """✨ 깜빡이는 대제목 한 줄 → ASS 이벤트들. 깜빡임이 끝나면 그 뒤로는 그대로 보임."""
    period = BLINK_PERIOD.get(bl.get("speed"), 0.6)
    half = period / 2
    stop = end if not bl.get("seconds") else min(end, float(bl["seconds"]))
    out: list[str] = []
    style = bl.get("style", "onoff")
    if style == "onoff":
        t = 0.0
        while t < stop - 0.01:  # 켜짐 구간만 이벤트로 (꺼짐 = 아무것도 안 그림)
            out.append(f"Dialogue: 1,{_ass_time(t)},{_ass_time(min(t + half, stop))},Title,,0,0,0,,{{{base}}}{text}")
            t += period
    else:
        ms_half = int(half * 1000)
        swap = (f"\\alpha&HC8&", "\\alpha&H00&") if style == "pulse" else (f"\\c{_ass_color(bl.get('color', '#ffe14d'))}", f"\\c{_ass_color(color)}")
        steps, t_ms, k = [], 0, 0
        while t_ms < int(stop * 1000) - 10:
            dur = ms_half if style == "pulse" else 40  # 색 바뀌기는 거의 바로
            start = t_ms if style == "pulse" else t_ms + ms_half - 40
            steps.append(f"\\t({start},{start + dur},{swap[k % 2]})")
            if style != "pulse":
                steps.append(f"\\t({t_ms + 2 * ms_half - 40},{t_ms + 2 * ms_half},{swap[1]})")
                k = 0
            else:
                k += 1
            t_ms += ms_half if style == "pulse" else 2 * ms_half
        out.append(f"Dialogue: 1,{_ass_time(0)},{_ass_time(stop)},Title,,0,0,0,,{{{base}{''.join(steps)}}}{text}")
    if stop < end - 0.01:  # 깜빡임이 끝난 뒤 → 그대로 (사라질 때만 서서히)
        tail_fade = "{\\fad(0,350)}" if fade else ""
        out.append(f"Dialogue: 1,{_ass_time(stop)},{_ass_time(end)},Title,,0,0,0,,{tail_fade}{{{base}}}{text}")
    return out


# ---------------------------------------------------------------------------
# ✨ 씬별 화면 강조 문구 (씬 카드에서 씬마다 입력 → 합치기 때 그 씬이 나오는 동안만 표시)
# ---------------------------------------------------------------------------

EMPHASIS_POS_Y = {"top": 27.0, "middle": 46.0, "bottom": 64.0}  # 화면 위에서 % (대제목 띠·아래 자막과 안 겹치게)
EMPHASIS_DEFAULT = {"text": "", "pos": "middle", "color": "#ffe14d", "size": 84}


def normalize_emphasis(raw: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    text = "\n".join(ln.strip() for ln in str(raw.get("text") or "").replace("\r", "").split("\n") if ln.strip())[:60]
    pos = raw.get("pos") if raw.get("pos") in EMPHASIS_POS_Y else EMPHASIS_DEFAULT["pos"]
    return {"text": text, "pos": pos, "color": _color(raw.get("color"), EMPHASIS_DEFAULT["color"]),
            "size": int(_num(raw.get("size"), 40, 160, EMPHASIS_DEFAULT["size"]))}


def emphasis_events(scenes: list[dict], clip_seconds: list[float]) -> list[dict]:
    """합치는 순서의 씬들과 각 클립 길이 → [{text,pos,color,size,t0,t1}] (문구 있는 씬만)."""
    out: list[dict] = []
    t = 0.0
    for sc, secs in zip(scenes, clip_seconds):
        e = normalize_emphasis(sc.get("emphasis"))
        if e["text"] and secs > 0:
            out.append({**e, "t0": round(t, 3), "t1": round(t + secs, 3)})
        t += max(0.0, secs)
    return out


def emphasis_sig(scenes: list[dict]) -> str:
    items = [normalize_emphasis(sc.get("emphasis")) for sc in scenes]
    if not any(e["text"] for e in items):
        return ""
    return json.dumps(items, sort_keys=True, ensure_ascii=False)


def emphasis_ass_lines(events: list[dict], settings: dict, project_dir: Path, width: int, height: int) -> tuple[str, list[str]]:
    """(Style 줄, Dialogue 줄들). 살짝 커지며 나타나고(팝) 씬이 끝나기 직전에 사라짐."""
    from app.production.subtitle_style import font_line_ratio

    k = min(width, height) / 1080.0
    font = _title_font(settings, project_dir)
    ratio = font_line_ratio(font, True)
    style = (f"Style: Emph,{font},{round(EMPHASIS_DEFAULT['size'] * k * ratio)},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
             f"-1,0,0,0,100,100,0,0,1,{round(7 * k, 1)},{round(3 * k, 1)},5,{int(60 * k)},{int(60 * k)},0,1")
    lines: list[str] = []
    for e in events:
        y = int(height * EMPHASIS_POS_Y[e["pos"]] / 100)
        fs = round(e["size"] * k * ratio)
        text = e["text"].replace("{", "(").replace("}", ")").replace("\n", "\\N")
        end = max(e["t0"] + 0.3, e["t1"] - 0.05)
        tags = (f"{{\\an5\\pos({width // 2},{y})\\fs{fs}\\c{_ass_color(e['color'])}\\fad(120,150)\\q0"
                f"\\fscx82\\fscy82\\t(0,160,\\fscx106\\fscy106)\\t(160,260,\\fscx100\\fscy100)}}")
        lines.append(f"Dialogue: 2,{_ass_time(e['t0'])},{_ass_time(end)},Emph,,0,0,0,,{tags}{text}")
    return style, lines


def overlay_needed(settings: dict) -> bool:
    t = settings["title"]
    has_title = t.get("enabled") and any(ln["text"].strip() for ln in t["lines"])
    return bool(has_title)


def top_overlay_filter(settings: dict, project_dir: Path, width: int, height: int, duration: float, ass_name: str | None, cwd: Path | None = None) -> str:
    """위 띠 drawbox + 대제목 ass 필터 문자열."""
    t = settings["title"]
    parts: list[str] = []
    b = settings["top_band"]
    if b.get("enabled") and overlay_needed(settings):
        y, h = top_band_box(settings, project_dir, width, height)
        enable = f":enable='between(t,0,{min(duration, t['seconds']):.2f})'" if t["mode"] == "first" else ""
        parts.append(f"drawbox=x=0:y={int(y)}:w=iw:h={int(h)}:color={_ff_color(b['color'], b['opacity'])}:t=fill{enable}")
    if ass_name:
        from app.production.subtitle_style import ass_filter

        parts.append(ass_filter(ass_name, cwd))
    return ",".join(parts)


def apply_title_overlay(project_dir: Path, src: Path, dst: Path, duration: float, emphasis: list[dict] | None = None) -> bool:
    """합친 영상에 위 띠 + 대제목 (+ 씬별 강조 문구)을 얹음. 할 게 없으면 False."""
    from app.production.project_settings import get_frame_size

    settings = read_settings(project_dir)
    if not overlay_needed(settings) and not emphasis:
        return False
    width, height = get_frame_size(project_dir)
    tmp = src.parent / "_title_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        ass = title_ass(settings, project_dir, width, height, duration)
        if emphasis:
            style, lines = emphasis_ass_lines(emphasis, settings, project_dir, width, height)
            if not ass:
                ass = "\n".join([
                    "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "ScaledBorderAndShadow: yes", "WrapStyle: 0", "",
                    "[V4+ Styles]",
                    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                    "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                ])
            ass = ass.replace("\n\n[Events]", f"\n{style}\n\n[Events]", 1) + "\n" + "\n".join(lines)
        if ass:
            (tmp / "title.ass").write_text(ass, encoding="utf-8")
        vf = top_overlay_filter(settings, project_dir, width, height, duration, "title.ass" if ass else None, tmp)
        res = subprocess.run(
            ["ffmpeg", "-y", "-i", str(src.resolve()), "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(dst.resolve())],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp),
        )
        if res.returncode != 0:
            raise RuntimeError(f"대제목 넣기 실패: {res.stderr[-600:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return True


def render_overlay_preview(project_dir: Path) -> Path:
    """첫 번째 포함 씬 화면에 아래 띠 + 자막 예시 + 위 띠 + 대제목을 얹은 미리보기 PNG."""
    from app.production.project_settings import get_frame_size
    from app.production.scene_subtitles import scene_preview_subtitles
    from app.production.placement import fit_filter
    from app.production.structured_scenes import _read_video_scenes
    from app.production.subtitle_style import ass_header, ass_text, read_subtitle_style

    settings = read_settings(project_dir)
    width, height = get_frame_size(project_dir)
    scenes_dir = project_dir / "scenes"
    plan = [p for p in merge_plan(project_dir, settings) if p["included"]] or merge_plan(project_dir, settings)
    bg: Path | None = None
    scene: dict = {}
    by_id = {int(sc.get("scene_id", 0)): sc for sc in _read_video_scenes(project_dir)}
    for p in plan:
        sid = p["scene_id"]
        for name in (f"scene_{sid:02d}_video.mp4", f"scene_{sid:02d}_start.png", f"scene_{sid:02d}_opening.png"):
            if (scenes_dir / name).exists():
                bg = scenes_dir / name
                scene = by_id.get(sid, {})
                break
        if bg:
            break
    out = scenes_dir / "merge_title_preview.png"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    tmp = scenes_dir / "_title_preview_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        fit = fit_filter(project_dir, bg, width, height)
        chain = [fit]
        band = bottom_band_filter(project_dir, width, height)
        if band:
            chain.append(band)
        # 자막 예시 (첫 자막 화면)
        style = read_subtitle_style(project_dir)
        subs = scene_preview_subtitles(project_dir, scene, 3.0) if scene and scene.get("narration") else []
        if subs:
            ass = ass_header(style, width, height, name="Sub")
            ass.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,Sub,,0,0,0,,{ass_text(style, subs[0]['text'], width, height)}")
            (tmp / "sub.ass").write_text("\n".join(ass), encoding="utf-8")
            from app.production.subtitle_style import ass_filter as _af

            chain.append(_af("sub.ass", tmp))
        t_ass = title_ass(settings, project_dir, width, height, 5.0)
        if t_ass:
            (tmp / "title.ass").write_text(t_ass.replace("{\\fad(200,350)}", ""), encoding="utf-8")
        top = top_overlay_filter(settings, project_dir, width, height, 5.0, "title.ass" if t_ass else None, tmp)
        if top:
            chain.append(top)
        if bg is None:
            src = ["-f", "lavfi", "-i", f"color=c=0x334155:s={width}x{height}:d=1"]
        elif bg.suffix == ".mp4":
            src = ["-ss", "0.5", "-i", str(bg.resolve())]
        else:
            src = ["-i", str(bg.resolve())]
        res = subprocess.run(
            ["ffmpeg", "-y", *src, "-vf", ",".join(chain), "-frames:v", "1", str(out.resolve())],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(tmp),
        )
        if res.returncode != 0:
            raise RuntimeError(f"미리보기 실패: {res.stderr[-500:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out
