"""💬 자막 스타일 (위치 · 폰트 · 크기 · 색 · 외곽선 · 배경 박스).

production_settings.json 의 "subtitle_style" 에 저장되고,
씬 합치기(미리보기) · 전체 씬 합치기 · 최종 렌더링(FFmpeg 폴백 / Remotion)에 똑같이 적용됩니다.

크기·외곽선 값은 화면의 짧은 변이 1080px 일 때 기준(px)입니다.
"""

from __future__ import annotations

import os
import re
import struct
from functools import lru_cache
from pathlib import Path

# 폰트를 못 찾을 때 쓰는 줄 높이 비율 (맑은 고딕 기준)
DEFAULT_FONT_LINE_RATIO = 1.33

# 🔤 프로젝트 폰트 폴더 (short_auto/fonts): 여기 넣은 .ttf/.otf 는 윈도우에 설치하지 않아도
#    씬 합치기 · 전체 합치기 · 대제목 · 최종 렌더링(FFmpeg/Remotion) · 화면 미리보기에서 바로 쓸 수 있음
FONTS_DIR_NAME = "fonts"
_FONT_EXTS = (".ttf", ".otf", ".ttc")
_WEIGHTS = {
    "thin": 100, "extralight": 200, "ultralight": 200, "light": 300, "regular": 400, "normal": 400, "book": 400,
    "medium": 500, "semibold": 600, "demibold": 600, "bold": 700, "extrabold": 800, "ultrabold": 800,
    "black": 900, "heavy": 900,
}


@lru_cache(maxsize=1)
def project_fonts_dir() -> Path | None:
    try:
        from app.core.paths import find_repo_root

        d = find_repo_root() / FONTS_DIR_NAME
    except Exception:
        return None
    return d if d.is_dir() else None


def _sfnt_names(path: str, face_index: int = 0) -> dict[int, str]:
    """폰트 파일 name 테이블에서 윈도우용 이름 (1=패밀리, 2=스타일, 4=전체 이름). libass 는 1·4 로 글꼴을 찾음."""
    out: dict[int, str] = {}
    try:
        data = Path(path).read_bytes()
        base = 0
        if data[:4] == b"ttcf":
            base = struct.unpack(">I", data[12 + 4 * face_index: 16 + 4 * face_index])[0]
        num_tables = struct.unpack(">H", data[base + 4: base + 6])[0]
        name_off = None
        for t in range(num_tables):
            rec = base + 12 + 16 * t
            if data[rec: rec + 4] == b"name":
                name_off = struct.unpack(">I", data[rec + 8: rec + 12])[0]
        if name_off is None:
            return out
        _fmt, count, str_off = struct.unpack(">HHH", data[name_off: name_off + 6])
        for i in range(count):
            r = name_off + 6 + 12 * i
            pid, eid, lang, nid, length, off = struct.unpack(">HHHHHH", data[r: r + 12])
            if nid not in (1, 2, 4) or pid != 3:
                continue
            raw = data[name_off + str_off + off: name_off + str_off + off + length]
            text = raw.decode("utf-16-be", errors="ignore").strip()
            # 영어(0x409) 이름 우선
            if text and (nid not in out or lang == 0x409):
                out[nid] = text
    except Exception:
        return out
    return out


def _weight_of(family: str, style: str) -> int:
    for text in (style, family.split(" ")[-1] if " " in family else ""):
        key = re.sub(r"[\s_-]", "", (text or "").lower())
        if key in _WEIGHTS:
            return _WEIGHTS[key]
    return 400


@lru_cache(maxsize=1)
def project_font_faces() -> list[dict]:
    """프로젝트 폰트 폴더의 글꼴 목록: [{family, style, weight, file, korean}] (family = 자막 폰트 칸에 넣는 이름)."""
    d = project_fonts_dir()
    if d is None:
        return []
    try:
        from PIL import ImageFont
    except Exception:
        return []
    out: list[dict] = []
    for f in sorted(d.iterdir()):
        if f.suffix.lower() not in _FONT_EXTS or not f.is_file():
            continue
        try:
            font = ImageFont.truetype(str(f), 40)
            fam, sty = font.getname()
        except Exception:
            continue
        names = _sfnt_names(str(f))
        # 자막(libass)이 찾는 이름 = 윈도우 패밀리 이름 (예: "Pretendard ExtraBold", "MaruBuri Bold")
        fam = names.get(1) or fam
        sty = names.get(2) or sty
        if not fam:
            continue
        try:
            korean = font.getbbox("가")[2] > 0 and font.getmask("한").getbbox() is not None
        except Exception:
            korean = False
        full = names.get(4) or ""
        weight = _weight_of(full or fam, "") if _weight_of(full or fam, "") != 400 else _weight_of(fam, sty or "")
        out.append({"family": fam.strip(), "style": (sty or "Regular").strip(), "weight": weight, "file": f.name, "korean": bool(korean)})
    return out


def ass_fontsdir_option(cwd: Path | None = None) -> str:
    """libass 필터에 붙일 ':fontsdir=...' (프로젝트 폰트 폴더가 없으면 빈 문자열).

    cwd 기준 상대 경로를 우선 씀 → 윈도우 드라이브 콜론·공백·한글 경로를 FFmpeg 필터에 넣지 않아도 됨."""
    d = project_fonts_dir()
    if d is None:
        return ""
    if cwd is not None:
        try:
            rel = os.path.relpath(d.resolve(), Path(cwd).resolve()).replace("\\", "/")
            if rel and not re.search(r"[:\s',\[\];=]", rel):
                return f":fontsdir={rel}"
        except ValueError:
            pass
    return ":fontsdir='" + d.resolve().as_posix().replace(":", "\\:") + "'"


def ass_filter(ass_file: str, cwd: Path | None = None) -> str:
    """'ass=sub.ass' + 프로젝트 폰트 폴더 (cwd 는 ffmpeg 를 실행하는 폴더)."""
    return f"ass={ass_file}{ass_fontsdir_option(cwd)}"


def _font_dirs() -> list[Path]:
    dirs: list[Path] = []
    proj = project_fonts_dir()
    if proj is not None:
        dirs.append(proj)
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    dirs += [Path("C:/Windows/Fonts"), Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts")]
    seen: set[str] = set()
    out: list[Path] = []
    for d in dirs:
        key = str(d).lower()
        if key not in seen and d.exists():
            seen.add(key)
            out.append(d)
    return out


@lru_cache(maxsize=1)
def _font_index() -> dict[str, list[tuple[str, int, str]]]:
    """설치된 폰트: 소문자 패밀리 이름 → [(파일 경로, 컬렉션 번호, 스타일)]"""
    index: dict[str, list[tuple[str, int, str]]] = {}
    try:
        from PIL import ImageFont
    except Exception:
        return index
    for d in _font_dirs():
        for f in d.rglob("*"):
            if f.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            for i in range(8 if f.suffix.lower() == ".ttc" else 1):
                try:
                    fam, sty = ImageFont.truetype(str(f), 20, index=i).getname()
                except Exception:
                    break
                if fam:
                    index.setdefault(fam.strip().lower(), []).append((str(f), i, (sty or "").lower()))
                # 윈도우 패밀리 이름·전체 이름으로도 찾을 수 있게 (예: "Pretendard ExtraBold")
                for nid, alias in _sfnt_names(str(f), i).items():
                    key = alias.strip().lower()
                    if nid in (1, 4) and key and key != (fam or "").strip().lower():
                        entry = (str(f), i, (sty or "").lower())
                        if entry not in index.setdefault(key, []):
                            index[key].append(entry)
    return index


def _read_line_ratio(path: str, face_index: int) -> float | None:
    """폰트 파일의 OS/2 usWinAscent + usWinDescent / unitsPerEm (libass 가 글자 크기를 정하는 기준)."""
    try:
        data = Path(path).read_bytes()
        base = 0
        if data[:4] == b"ttcf":
            n = struct.unpack(">I", data[8:12])[0]
            if face_index >= n:
                return None
            base = struct.unpack(">I", data[12 + 4 * face_index: 16 + 4 * face_index])[0]
        num_tables = struct.unpack(">H", data[base + 4: base + 6])[0]
        tables: dict[bytes, int] = {}
        for t in range(num_tables):
            rec = base + 12 + 16 * t
            tag = data[rec: rec + 4]
            tables[tag] = struct.unpack(">I", data[rec + 8: rec + 12])[0]
        if b"OS/2" not in tables or b"head" not in tables:
            return None
        upm = struct.unpack(">H", data[tables[b"head"] + 18: tables[b"head"] + 20])[0]
        os2 = tables[b"OS/2"]
        win_asc, win_desc = struct.unpack(">HH", data[os2 + 74: os2 + 78])
        if upm <= 0 or win_asc + win_desc <= 0:
            return None
        ratio = (win_asc + win_desc) / upm
        return ratio if 0.8 <= ratio <= 2.5 else None
    except Exception:
        return None


@lru_cache(maxsize=64)
def font_line_ratio(font: str, bold: bool = True) -> float:
    """CSS 글자 크기 → libass Fontsize 환산 비율 (FFmpeg 자막을 화면 미리보기와 같은 크기로 맞춤)."""
    faces = _font_index().get((font or "").strip().lower())
    if not faces:
        return DEFAULT_FONT_LINE_RATIO
    want = "bold" if bold else "regular"
    faces = sorted(faces, key=lambda f: 0 if want in f[2] else 1)
    for path, idx, _sty in faces:
        r = _read_line_ratio(path, idx)
        if r:
            return r
    return DEFAULT_FONT_LINE_RATIO

POSITIONS = ("bottom", "middle", "top")

DEFAULT_SUBTITLE_STYLE: dict = {
    "position": "bottom",
    # 화면 가장자리(아래/위)에서 떨어진 거리, 화면 높이의 % (None = 화면비에 맞춰 자동)
    "offset_pct": None,
    "font": "Malgun Gothic",
    "size": 62,
    "bold": True,
    "color": "#FFFFFF",
    "outline": 5,
    "outline_color": "#000000",
    "shadow": 2,
    # 배경 박스 (켜면 외곽선 대신 반투명 박스)
    "box": False,
    "box_color": "#0A0F1D",
    "box_opacity": 0.8,
    # 한 줄 최대 글자 수
    "max_chars": 16,
    # 한 화면 자막 줄 수 (1 또는 2). 2면 긴 문장을 두 줄로 나눠 보여줌
    "lines": 2,
    # 자간 (1/1000 em, 포토샵/프리미어와 같은 단위. -50 = 글자 크기의 5% 좁게)
    "letter_spacing": -50,
    # 자막 나누기: "phrase" = 말 끊기는 곳(~가, ~고, 쉼표)에서 짧게 한 줄씩 / "fill" = 화면 가득 채워 (1~2줄)
    "split_mode": "phrase",
    # 짧게 끊기일 때 한 화면 최대 글자 수 (띄어쓰기 포함)
    "phrase_chars": 12,
    # ✨ 단어 강조: 자막에서 *단어* 로 감싼 곳 (+ 숫자·금액 자동) → 다른 색·조금 크게
    "highlight_color": "#FFE14D",
    "highlight_scale": 115,       # % (100 = 같은 크기)
    "auto_highlight": True,       # 숫자·금액·% 자동 강조
    # 💥 자막 등장: none = 그대로 · pop = 화면마다 톡 튀어나옴 · word = 단어가 말하는 순서대로 하나씩
    "animation": "none",
    # 직접 지정한 자막 중심 위치 (화면 가로/세로 %). None이면 위/가운데/아래 + 높이 사용
    "pos_x": None,
    "pos_y": None,
}

_HEX = re.compile(r"^#?[0-9a-fA-F]{6}$")


def _hex(value, fallback: str) -> str:
    v = str(value or "").strip()
    if not _HEX.match(v):
        return fallback
    return "#" + v.lstrip("#").upper()


def _num(value, fallback: float, lo: float, hi: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(lo, min(hi, v))


def normalize_subtitle_style(raw: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    d = DEFAULT_SUBTITLE_STYLE
    offset = raw.get("offset_pct")
    font = str(raw.get("font") or d["font"]).strip()
    font = re.sub(r"[,\n\r]", " ", font)[:60] or d["font"]
    return {
        "position": raw.get("position") if raw.get("position") in POSITIONS else d["position"],
        "offset_pct": None if offset in (None, "") else _num(offset, 14.5, 0, 45),
        "font": font,
        "size": int(_num(raw.get("size"), d["size"], 24, 140)),
        "bold": bool(raw.get("bold", d["bold"])),
        "color": _hex(raw.get("color"), d["color"]),
        "outline": _num(raw.get("outline"), d["outline"], 0, 14),
        "outline_color": _hex(raw.get("outline_color"), d["outline_color"]),
        "shadow": _num(raw.get("shadow"), d["shadow"], 0, 10),
        "box": bool(raw.get("box", d["box"])),
        "box_color": _hex(raw.get("box_color"), d["box_color"]),
        "box_opacity": _num(raw.get("box_opacity"), d["box_opacity"], 0, 1),
        "max_chars": int(_num(raw.get("max_chars"), d["max_chars"], 6, 30)),
        "lines": 1 if str(raw.get("lines", d["lines"])) == "1" else 2,
        "letter_spacing": int(_num(raw.get("letter_spacing"), d["letter_spacing"], -500, 400)),
        "split_mode": "fill" if raw.get("split_mode") == "fill" else d["split_mode"],
        "phrase_chars": int(_num(raw.get("phrase_chars"), d["phrase_chars"], 6, 24)),
        "highlight_color": _hex(raw.get("highlight_color"), d["highlight_color"]),
        "highlight_scale": int(_num(raw.get("highlight_scale"), d["highlight_scale"], 100, 140)),
        "auto_highlight": bool(raw.get("auto_highlight", d["auto_highlight"])),
        "animation": raw.get("animation") if raw.get("animation") in ANIMATIONS else d["animation"],
        "pos_x": None if raw.get("pos_x") in (None, "") else round(_num(raw.get("pos_x"), 50, 0, 100), 1),
        "pos_y": None if raw.get("pos_y") in (None, "") or raw.get("pos_x") in (None, "") else round(_num(raw.get("pos_y"), 80, 0, 100), 1),
    }


def read_subtitle_style(project_dir: Path) -> dict:
    from app.production.project_settings import read_production_settings

    return normalize_subtitle_style(read_production_settings(project_dir).get("subtitle_style"))


# 🎬 씬별 자막 효과: 이 씬만 다르게 (없는 항목 = 전체 설정 따름)
SCENE_FX_KEYS = ("animation", "highlight_color", "auto_highlight")


def normalize_scene_fx(raw: dict | None) -> dict:
    """씬별 덮어쓰기 값 정리. 빈 값·잘못된 값은 빼서 '전체 따름'으로."""
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}
    if raw.get("animation") in ANIMATIONS:
        out["animation"] = raw["animation"]
    v = str(raw.get("highlight_color") or "").strip()
    if _HEX.match(v):
        out["highlight_color"] = "#" + v.lstrip("#").upper()
    if isinstance(raw.get("auto_highlight"), bool):
        out["auto_highlight"] = raw["auto_highlight"]
    return out


def apply_scene_fx(style: dict, scene: dict | None) -> dict:
    fx = normalize_scene_fx((scene or {}).get("subtitle_fx"))
    return {**style, **fx} if fx else style


def scene_subtitle_style(project_dir: Path, scene: dict | None) -> dict:
    """전체 자막 스타일 + 이 씬의 효과 덮어쓰기."""
    return apply_scene_fx(read_subtitle_style(project_dir), scene)


def effective_offset_pct(style: dict, width: int, height: int) -> float:
    if style.get("offset_pct") is not None:
        return float(style["offset_pct"])
    return 6.5 if width > height else 14.5


def _ass_color(hex_color: str, alpha: float = 1.0) -> str:
    """#RRGGBB + 불투명도(1=불투명) → ASS &HAABBGGRR."""
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    a = int(round((1.0 - max(0.0, min(1.0, alpha))) * 255))
    return f"&H{a:02X}{b}{g}{r}".upper()


def ass_header(style: dict, width: int, height: int, name: str = "Sub") -> list[str]:
    """ASS 파일 머리말([Script Info] + [V4+ Styles] + [Events] Format)."""
    k = min(width, height) / 1080.0
    # 화면 미리보기/Remotion(CSS)의 글자 크기 = 글자 자체, libass Fontsize = 줄 높이 → 폰트 비율만큼 키워서 맞춤
    css_size = max(10, style["size"] * k)
    size = max(10, round(css_size * font_line_ratio(style["font"], bool(style.get("bold", True)))))
    alignment = {"bottom": 2, "middle": 5, "top": 8}[style["position"]]
    margin_v = 0 if style["position"] == "middle" else round(effective_offset_pct(style, width, height) / 100.0 * height)
    margin_lr = round(60 * k)
    primary = _ass_color(style["color"])
    if style["box"]:
        # BorderStyle 3 = 불투명 박스 (박스 색은 OutlineColour, 외곽선 두께가 박스 여백)
        border_style = 3
        outline_colour = _ass_color(style["box_color"], style["box_opacity"])
        back_colour = _ass_color("#000000", 0.0)
        outline = max(6, round(16 * k))
        shadow = 0
    else:
        border_style = 1
        outline_colour = _ass_color(style["outline_color"])
        back_colour = _ass_color("#000000", 0.5)
        outline = round(style["outline"] * k, 1)
        shadow = round(style["shadow"] * k, 1)
    bold = -1 if style["bold"] else 0
    # 자간: 1/1000 em → px
    spacing = round(style.get("letter_spacing", 0) / 1000.0 * css_size, 2)
    if style.get("pos_x") is not None:
        alignment = 5  # 직접 지정 위치는 자막 가운데 기준 (\pos 로 찍음)
    return [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "ScaledBorderAndShadow: yes",
        "WrapStyle: 2",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: {name},{style['font']},{size},{primary},&H000000FF,{outline_colour},{back_colour},{bold},0,0,0,100,100,{spacing},0,{border_style},{outline},{shadow},{alignment},{margin_lr},{margin_lr},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]


def has_custom_pos(style: dict) -> bool:
    return style.get("pos_x") is not None and style.get("pos_y") is not None


ANIMATIONS = ("none", "pop", "word")
_MARK_RE = re.compile(r"\*([^*\n]+)\*")
# 숫자·금액·% 등 (자동 강조)
_AUTO_HL_RE = re.compile(r"\d[\d,.]*\s?(?:만\s?원|천\s?원|원|%|퍼센트|배|초|분|시간|일|개월|년|kg|g|ml|L|cm|mm|m|개|명|위|등|번|가지|살)?")


def strip_marks(text: str) -> str:
    """✨ 강조 표시(*단어*) 빼고 글자만 (SRT·글자 폭 재기용)."""
    return _MARK_RE.sub(r"\1", str(text or ""))


def _segments(style: dict, text: str) -> list[tuple[str, bool]]:
    """[(글자, 강조?)] — *단어* 는 강조, 자동 강조면 숫자·금액도."""
    out: list[tuple[str, bool]] = []
    pos = 0
    for m in _MARK_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], False))
        out.append((m.group(1), True))
        pos = m.end()
    out.append((text[pos:], False))
    if not style.get("auto_highlight"):
        return [x for x in out if x[0]]
    res: list[tuple[str, bool]] = []
    for seg, hl in out:
        if hl or not seg:
            if seg:
                res.append((seg, hl))
            continue
        p = 0
        for m in _AUTO_HL_RE.finditer(seg):
            if not m.group(0).strip():
                continue
            if m.start() > p:
                res.append((seg[p:m.start()], False))
            res.append((m.group(0), True))
            p = m.end()
        if p < len(seg):
            res.append((seg[p:], False))
    return res


def _alpha_tags(style: dict, hidden: bool) -> str:
    """글자·외곽선(박스)·그림자 투명도 — 단어별 등장용."""
    if hidden:
        return "\\1a&HFF&\\3a&HFF&\\4a&HFF&"
    box_a = int(round((1.0 - max(0.0, min(1.0, float(style.get("box_opacity", 0.8))))) * 255)) if style.get("box") else 0
    shadow_a = 0 if style.get("box") else 0x80
    return f"\\1a&H00&\\3a&H{box_a:02X}&\\4a&H{shadow_a:02X}&"


def _styled_body(style: dict, text: str, dur: float | None) -> str:
    """✨ 강조 단어 + 💥 등장 효과를 ASS 태그로."""
    anim = style.get("animation", "none") if dur and dur > 0.2 else "none"
    segs = _segments(style, text.replace("\r", ""))
    hl_col = _ass_color(style.get("highlight_color", "#FFE14D"))
    base_col = _ass_color(style.get("color", "#FFFFFF"))
    scale = int(style.get("highlight_scale", 115))
    use_scale = scale != 100 and anim != "pop"  # 화면 통째로 튀어나오는 효과와 겹치지 않게
    # 단어별 등장 시각: 글자 수 비율로 (화면 길이의 85% 안에 다 나오게)
    total = sum(len(re.sub(r"\s", "", t)) for t, _ in segs) or 1
    done = 0
    parts: list[str] = []
    for seg, hl in segs:
        tokens = re.split(r"(\s+)", seg) if anim == "word" else [seg]
        for tok in tokens:
            if not tok:
                continue
            body = tok.replace("\n", "\\N")
            if anim == "word" and tok.strip():
                t0 = int(dur * 1000 * 0.85 * done / total)
                body = "{" + _alpha_tags(style, True) + f"\\t({t0},{t0 + 90}," + _alpha_tags(style, False) + ")}" + body
                done += len(re.sub(r"\s", "", tok))
            elif tok.strip():
                done += len(re.sub(r"\s", "", tok))
            if hl and tok.strip():
                open_ = "{\\1c" + hl_col + "&" + (f"\\fscx{scale}\\fscy{scale}" if use_scale else "") + "}"
                close = "{\\1c" + base_col + "&" + ("\\fscx100\\fscy100" if use_scale else "") + "}"
                body = open_ + body + close
            parts.append(body)
    out = "".join(parts)
    if anim == "pop":
        out = "{\\fscx70\\fscy70\\t(0,110,\\fscx108\\fscy108)\\t(110,190,\\fscx100\\fscy100)}" + out
    return out


def ass_text(style: dict, text: str, width: int, height: int, dur: float | None = None) -> str:
    """Dialogue 텍스트: 줄바꿈 변환 + ✨ 강조 단어 + 💥 등장 효과(dur 있을 때) + (직접 지정 위치면) pos 태그."""
    body = _styled_body(style, text, dur)
    if has_custom_pos(style):
        x = round(style["pos_x"] / 100.0 * width)
        y = round(style["pos_y"] / 100.0 * height)
        return "{\\an5\\pos(" + f"{x},{y}" + ")}" + body
    return body


def _balance_two_lines(text: str, max_chars: int) -> str:
    """한 덩어리 자막을 띄어쓰기 기준으로 길이가 비슷한 두 줄로 나눕니다 (짧으면 한 줄)."""
    t = " ".join(text.split())
    if len(t) <= max_chars:
        return t
    words = t.split(" ")
    if len(words) < 2:
        return t
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = max(len(a), len(b))
        if best is None or score < best[0]:
            best = (score, a, b)
    return f"{best[1]}\n{best[2]}"


def split_for_style(items: list[dict], style: dict) -> list[dict]:
    """자막 스타일(한 줄/두 줄, 줄당 글자 수)에 맞춰 자막을 나눕니다. 두 줄이면 text 안에 \n 이 들어갑니다."""
    from app.production.renderer import split_subtitles_for_shorts

    mc = int(style.get("max_chars", 16))
    if style.get("split_mode", "phrase") != "fill":
        # ✂️ 짧게 끊기: 한 화면 한 줄, phrase_chars 글자까지
        pc = int(style.get("phrase_chars", 12) or 12)
        return split_subtitles_for_shorts(items, max_one_line=pc, target_chunk_max=max(5, pc - 1))
    if style.get("lines", 2) == 2:
        chunks = split_subtitles_for_shorts(items, max_one_line=mc * 2, target_chunk_max=mc * 2 - 1)
        return [{**c, "text": _balance_two_lines(c["text"], mc)} for c in chunks]
    return split_subtitles_for_shorts(items, max_one_line=mc, target_chunk_max=max(6, mc - 1))


def remotion_style(style: dict, width: int, height: int) -> dict:
    """Remotion Subtitles 컴포넌트에 넘길 값 (px, 실제 화면 크기 기준)."""
    k = min(width, height) / 1080.0
    return {
        "position": style["position"],
        "offsetPx": round(effective_offset_pct(style, width, height) / 100.0 * height),
        "font": style["font"],
        "size": round(style["size"] * k),
        "bold": style["bold"],
        "color": style["color"],
        "outline": round(style["outline"] * k, 1),
        "outlineColor": style["outline_color"],
        "shadow": round(style["shadow"] * k, 1),
        "box": style["box"],
        "boxColor": style["box_color"],
        "boxOpacity": style["box_opacity"],
        "letterSpacingEm": style.get("letter_spacing", 0) / 1000.0,
        "lineHeight": round(font_line_ratio(style["font"], bool(style.get("bold", True))), 3),
        "posX": style.get("pos_x"),
        "posY": style.get("pos_y"),
        # 🔤 프로젝트 폰트 폴더의 글꼴 (render.mjs 가 파일을 복사하고 컴포지션이 @font-face 로 불러옴)
        "fontFaces": [
            {"family": f["family"], "weight": f["weight"], "file": f["file"]}
            for f in project_font_faces()
            if f["family"].lower() == str(style["font"]).strip().lower()
        ],
        "fontsDir": str(project_fonts_dir()) if project_fonts_dir() else None,
    }
