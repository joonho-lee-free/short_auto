"""📝 캡컷(CapCut) 등 편집 프로그램에 붙일 자막 파일 추출 (SRT / TXT).

프로젝트 폴더(outputs/<project_id>/)에 저장합니다.
- subtitles_capcut.srt : 시간 포함 자막 (캡컷 [텍스트] → [로컬 자막] → 자막 가져오기)
- subtitles_capcut.txt : 자막 문장만 한 줄씩 (복사/붙여넣기용)

타임라인 기준 (timeline):
- "merged" : 씬별 성우 + 씬 영상을 이어 붙인 [전체 씬 합치기] 결과(all_scenes_merged.mp4)와 같은 시간
- "final"  : 전체 나레이션(output_<속도>x.wav, 예: output_1.4x.wav) 및 이것으로 만든 final.mp4와 같은 시간
- "auto"   : 합친 영상/최종 영상 중 더 최근 것, 둘 다 없으면 전체 나레이션 기준
자막 나누기(줄당 글자 수 / 1~2줄)는 현재 자막 스타일 설정을 그대로 따릅니다.
"""

from __future__ import annotations

from app.production.subtitle_style import strip_marks  # noqa: E402  ✨ *강조* 표시는 SRT 에서 뺌

import json
import subprocess
from pathlib import Path

SRT_FILENAME = "subtitles_capcut.srt"
TXT_FILENAME = "subtitles_capcut.txt"
EXPORT_FILENAMES = (SRT_FILENAME, TXT_FILENAME)


def _duration(path: Path) -> float:
    if not path.exists():
        return 0.0
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
        )
        return max(0.0, float(res.stdout.strip() or 0))
    except Exception:
        return 0.0


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _scenes(project_dir: Path) -> list[dict]:
    from app.production.service import VIDEO_SCENES_FILENAME

    data = _read_json(project_dir / VIDEO_SCENES_FILENAME)
    if not isinstance(data, list):
        return []
    return sorted([sc for sc in data if isinstance(sc, dict)], key=lambda sc: int(sc.get("scene_id", 0)))


def _merged_timeline(project_dir: Path, scenes: list[dict]) -> list[dict]:
    """[전체 씬 합치기]와 같은 시간: 씬마다 (영상 길이, 성우+여백) 중 긴 쪽을 이어 붙이고, 자막은 성우 길이 동안."""
    from app.production.service import SCENES_DIR_NAME
    from app.production.structured_scenes import VOICE_PAD_SECONDS, preview_path, voice_pad, voice_path

    scenes_dir = project_dir / SCENES_DIR_NAME
    items: list[dict] = []
    cursor = 0.0
    for sc in scenes:
        sid = int(sc.get("scene_id", 0))
        vp = voice_path(project_dir, sid)
        voice_dur = _duration(vp)
        prev = preview_path(project_dir, sid)
        info = _read_json(scenes_dir / f"scene_{sid:02d}_preview.json") or {}
        clip_dur = float(info.get("duration") or 0) or _duration(prev)
        if clip_dur <= 0:
            video_dur = _duration(scenes_dir / f"scene_{sid:02d}_video.mp4")
            if video_dur > 0:
                clip_dur = voice_dur + voice_pad(sc) if voice_dur > 0 else video_dur
            elif voice_dur > 0:
                clip_dur = voice_dur + voice_pad(sc)
            else:
                clip_dur = float(sc.get("video_duration") or sc.get("target_duration") or 3.0)
        text = str(sc.get("narration", "")).strip()
        # 완성 영상으로 교체한 씬은 나레이션·자막을 입히지 않음
        if text and sc.get("clip_mode") != "finished":
            sub_end = voice_dur if voice_dur > 0 else clip_dur
            # scene: 씬별 직접 수정 자막을 쓰기 위해 함께 넘김
            items.append({"start": cursor, "end": cursor + sub_end, "text": text, "scene": sc})
        cursor += clip_dur
    return items


def _final_timeline(project_dir: Path, scenes: list[dict]) -> list[dict]:
    """final.mp4(전체 나레이션)와 같은 시간: scene_data 자막 블록 → STT → 씬 길이 순 (renderer.render_final_shorts와 동일)."""
    from app.production.service import RAW_STT_FILENAME, SCENE_DATA_FILENAME

    items: list[dict] = []
    sc_raw = _read_json(project_dir / SCENE_DATA_FILENAME)
    if isinstance(sc_raw, list):
        for item in sc_raw:
            for tb in item.get("text_blocks", []) or []:
                txt = str(tb.get("text", "")).strip()
                if txt:
                    items.append({"start": float(tb.get("start", 0.0)), "end": float(tb.get("end", 0.0)), "text": txt})
            if not item.get("text_blocks"):
                txt = str(item.get("subtitle") or item.get("text") or item.get("narration") or "").strip()
                if txt:
                    items.append({"start": float(item.get("start", 0.0)), "end": float(item.get("end", 0.0)), "text": txt})
    if not items:
        stt = _read_json(project_dir / RAW_STT_FILENAME)
        if isinstance(stt, list):
            for item in stt:
                txt = str(item.get("text", "")).strip()
                if txt:
                    items.append({"start": float(item.get("start", 0.0)), "end": float(item.get("end", 0.0)), "text": txt})
    if not items:
        t = 0.0
        for sc in scenes:
            dur = float(sc.get("target_duration", 6.0) or 6.0)
            if dur <= 0.1:
                dur = 6.0
            txt = str(sc.get("narration", "")).strip()
            if txt:
                items.append({"start": t, "end": t + dur, "text": txt})
            t += dur
    return items


def _pick_timeline(project_dir: Path, scenes: list[dict], timeline: str) -> str:
    from app.production.project_settings import tts_audio_path
    from app.production.service import SCENES_DIR_NAME

    if timeline in ("merged", "final"):
        return timeline
    merged = project_dir / SCENES_DIR_NAME / "all_scenes_merged.mp4"
    final = project_dir / "final.mp4"
    if merged.exists() and final.exists():
        return "merged" if merged.stat().st_mtime >= final.stat().st_mtime else "final"
    if merged.exists():
        return "merged"
    if final.exists():
        return "final"
    # 영상이 아직 없으면 전체 나레이션(output_1.2x.wav)과 같은 시간 → 캡컷에 그 음성 파일과 함께 넣으면 딱 맞음
    if tts_audio_path(project_dir).exists():
        return "final"
    return "merged"


def _srt_time(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_cues(project_dir: Path, timeline: str = "auto", keep_line_breaks: bool = True) -> tuple[list[dict], str]:
    """(자막 조각 목록, 실제 사용한 타임라인)."""
    from app.production.scene_subtitles import final_timeline_subtitles, project_measurer, scene_cue_texts, timed

    scenes = _scenes(project_dir)
    used = _pick_timeline(project_dir, scenes, timeline)
    raw = _merged_timeline(project_dir, scenes) if used == "merged" else _final_timeline(project_dir, scenes)
    if not raw:
        raise ValueError("자막으로 뽑을 나레이션이 없습니다. 먼저 대본/씬과 음성을 만들어 주세요.")
    # 영상에 입히는 자막과 똑같이: 씬별 직접 수정 자막 우선, 없으면 실제 글자 폭 기준 끊어쓰기
    if used == "merged":
        measure, params, _style = project_measurer(project_dir)
        cues = []
        for it in raw:
            texts, _src = scene_cue_texts(it["scene"], measure, params)
            cues.extend(timed(texts, it["start"], it["end"]))
    else:
        cues = final_timeline_subtitles(project_dir, raw)
    out: list[dict] = []
    for c in cues:
        text = str(c.get("text", "")).strip()
        if not text:
            continue
        if not keep_line_breaks:
            text = " ".join(text.split())
        start = round(float(c.get("start", 0.0)), 3)
        end = round(max(float(c.get("end", 0.0)), start + 0.3), 3)
        out.append({"start": start, "end": end, "text": text})
    # 겹침 방지 (앞 자막 끝 ≤ 다음 자막 시작)
    for a, b in zip(out, out[1:]):
        if a["end"] > b["start"]:
            a["end"] = max(a["start"] + 0.1, b["start"])
    return out, used


def export_subtitles(project_dir: Path, timeline: str = "auto", keep_line_breaks: bool = True) -> dict:
    cues, used = build_cues(project_dir, timeline, keep_line_breaks)
    srt_lines: list[str] = []
    for i, c in enumerate(cues, start=1):
        srt_lines += [str(i), f"{_srt_time(c['start'])} --> {_srt_time(c['end'])}", strip_marks(c["text"]).replace("\n", "\r\n"), ""]
    srt_path = project_dir / SRT_FILENAME
    txt_path = project_dir / TXT_FILENAME
    # 윈도우 편집 프로그램에서 한글이 깨지지 않도록 UTF-8 BOM + CRLF
    srt_path.write_text("\r\n".join(srt_lines), encoding="utf-8-sig", newline="")
    txt_path.write_text("\r\n".join(" ".join(strip_marks(c["text"]).split()) for c in cues) + "\r\n", encoding="utf-8-sig", newline="")
    return {
        "timeline": used,
        "cue_count": len(cues),
        "duration": round(cues[-1]["end"], 2) if cues else 0.0,
        "files": [SRT_FILENAME, TXT_FILENAME],
        "saved_dir": str(project_dir),
    }
