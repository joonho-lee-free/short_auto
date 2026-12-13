from __future__ import annotations

import json
import math
import os
import re
import subprocess
from pathlib import Path

from app.core.paths import find_repo_root
from app.core.settings import AppSettings
from app.production.placement import fit_filter
from app.production.project_settings import get_frame_size

TTS_AUDIO_FILENAME = "output_1.2x.wav"
RAW_STT_FILENAME = "raw_stt.json"
SCENE_DATA_FILENAME = "scene_data.json"
VIDEO_SCENES_FILENAME = "video_scenes.json"
SCENES_DIR_NAME = "scenes"


from app.production.subtitle_style import read_subtitle_style, remotion_style, split_for_style, strip_marks  # noqa: E402


def split_subtitles_for_shorts(
    raw_items: list[dict],
    max_one_line: int = 16,
    target_chunk_max: int = 15,
) -> list[dict]:
    """
    유튜브 쇼츠(1080x1920)에 최적화된 1줄 자막 분할 알고리즘.
    - 16자 이하의 짧은 문장은 그대로 1줄 단일 팝업 유지.
    - 17자 이상의 긴 문장은 한국어 의미 단위(어절)로 8~15자 내외의 1줄 청크로 균형 분할.
    - 글자(음절) 수에 비례하여 start~end 시간을 정밀 배분.
    """
    result: list[dict] = []

    def _split_single_text(text: str) -> list[str]:
        cleaned = text.strip()
        if not cleaned:
            return []
        if len(cleaned) <= max_one_line:
            return [cleaned]

        words = cleaned.split()
        total_len = len(cleaned)
        k = max(2, math.ceil(total_len / target_chunk_max))
        ideal_len = total_len / k

        chunks: list[str] = []
        curr_words: list[str] = []
        curr_len = 0

        for i, w in enumerate(words):
            remaining_words = len(words) - i
            remaining_slots = k - len(chunks)
            cand_len = len(w) if not curr_words else curr_len + 1 + len(w)

            # 남은 단어 수와 슬롯 수가 같으면 강제 분할
            if remaining_slots > 1 and remaining_words <= remaining_slots - 1:
                if curr_words:
                    chunks.append(" ".join(curr_words))
                    curr_words = []
                    curr_len = 0
                    cand_len = len(w)

            # 균형 분할 판단
            if curr_words and remaining_slots > 1:
                diff_current = abs(curr_len - ideal_len)
                diff_next = abs(cand_len - ideal_len)
                if cand_len > target_chunk_max or (diff_current <= diff_next and curr_len >= 8):
                    chunks.append(" ".join(curr_words))
                    curr_words = [w]
                    curr_len = len(w)
                    continue

            curr_words.append(w)
            curr_len = cand_len

        if curr_words:
            # 마지막 청크가 4자 이하이고 앞 청크와 합쳐서 18자 이하면 결합
            if chunks and len(" ".join(curr_words)) <= 4 and (len(chunks[-1]) + 1 + len(" ".join(curr_words))) <= 18:
                chunks[-1] = chunks[-1] + " " + " ".join(curr_words)
            else:
                chunks.append(" ".join(curr_words))

        return chunks

    for item in raw_items:
        txt = str(item.get("text", "")).strip()
        start = float(item.get("start", 0.0))
        end = float(item.get("end", 0.0))
        dur = max(0.1, end - start)

        chunks = _split_single_text(txt)
        if not chunks:
            continue

        if len(chunks) == 1:
            result.append({"text": chunks[0], "start": round(start, 3), "end": round(end, 3)})
            continue

        # 글자 수(공백 제외) 비례 시간 배분
        total_chars = sum(max(1, len(re.sub(r"\s+", "", c))) for c in chunks)
        curr_t = start
        for c in chunks:
            c_chars = max(1, len(re.sub(r"\s+", "", c)))
            c_dur = dur * (c_chars / total_chars)
            c_end = curr_t + c_dur
            result.append({"text": c, "start": round(curr_t, 3), "end": round(c_end, 3)})
            curr_t = c_end

    return result


def _format_ass_time(seconds: float) -> str:
    """초 단위를 ASS 자막 시간 포맷 (H:MM:SS.cs)으로 변환"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    centis = int(round((seconds - int(seconds)) * 100))
    if centis >= 100:
        centis = 99
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def generate_ass_subtitles(project_dir: Path) -> Path:
    """
    scene_data.json 또는 raw_stt.json의 타임코드를 기반으로
    유튜브 쇼츠용 볼드 화이트 + 검정 외곽선 ASS 자막 파일 생성
    """
    ass_path = project_dir / "subtitles.ass"

    # 타임스탬프 텍스트 블록 수집
    blocks: list[dict] = []
    scene_data_path = project_dir / "scene_data.json"
    raw_stt_path = project_dir / RAW_STT_FILENAME

    if scene_data_path.exists():
        try:
            data = json.loads(scene_data_path.read_text(encoding="utf-8"))
            for item in data:
                for tb in item.get("text_blocks", []):
                    txt = tb.get("text", "").strip()
                    if txt:
                        blocks.append({
                            "start": float(tb.get("start", 0.0)),
                            "end": float(tb.get("end", 0.0)),
                            "text": txt,
                        })
        except Exception:
            blocks = []

    if not blocks and raw_stt_path.exists():
        try:
            stt = json.loads(raw_stt_path.read_text(encoding="utf-8"))
            for item in stt:
                txt = item.get("text", "").strip()
                if txt:
                    blocks.append({
                        "start": float(item.get("start", 0.0)),
                        "end": float(item.get("end", 0.0)),
                        "text": txt,
                    })
        except Exception:
            blocks = []

    # ASS 헤더 및 스타일 정의 (1080x1920 해상도 기준, 쇼츠 최적화)
    from app.core.media import ass_head

    ass_content = ass_head(1080, 1920, [
        "Style: ShortsDefault,AppleSDGothicNeo-Bold,56,&H00FFFFFF,&H000000FF,&H00111111,&H80000000,-1,0,0,0,100,100,0,0,1,5,2,2,60,60,260,1",
    ], wrap_style=None)

    for b in blocks:
        st = _format_ass_time(b["start"])
        et = _format_ass_time(b["end"])
        text = b["text"].replace("\n", "\\N")
        ass_content.append(f"Dialogue: 0,{st},{et},ShortsDefault,,0,0,0,,{text}")

    ass_path.write_text("\n".join(ass_content), encoding="utf-8")
    return ass_path


def _render_with_ffmpeg_fallback(
    video_path: Path,
    audio_path: Path,
    bgm_path: Path | None,
    bgm_volume: float,
    subtitles_list: list[dict],
    output_path: Path,
    tmp_dir: Path,
    width: int = 1080,
    height: int = 1920,
    subtitle_style: dict | None = None,
) -> Path:
    """
    Remotion(Node/Chrome) 렌더링이 Windows 환경(심볼릭 링크/브라우저 권한 등)에서 실패할 경우,
    FFmpeg + ASS 자막 필터 및 오디오 믹싱으로 즉시 final.mp4를 합성하는 고속 폴백 렌더러.
    """
    ass_path = tmp_dir / "fallback_subtitles.ass"
    from app.production.subtitle_style import ass_header, ass_text, normalize_subtitle_style

    _st = normalize_subtitle_style(subtitle_style)
    ass_lines = ass_header(_st, width, height, name="ShortsDefault")
    for b in subtitles_list:
        st = _format_ass_time(float(b.get("start", 0.0)))
        et = _format_ass_time(float(b.get("end", 0.0)))
        raw_txt = str(b.get("text", "")).strip()
        txt = ass_text(_st, raw_txt, width, height, float(b.get("end", 0.0)) - float(b.get("start", 0.0))) if raw_txt else ""
        if txt:
            ass_lines.append(f"Dialogue: 0,{st},{et},ShortsDefault,,0,0,0,,{txt}")
    ass_path.write_text("\n".join(ass_lines), encoding="utf-8")

    # Windows 경로의 콜론(:) 및 백슬래시(\) 이스케이프 (FFmpeg subtitles/ass 필터용)
    escaped_ass = ass_path.resolve().as_posix().replace(":", "\\:")
    # 🔤 프로젝트 폰트 폴더(short_auto/fonts)도 자막 글꼴로 쓰게
    from app.production.subtitle_style import ass_fontsdir_option

    fonts_opt = ass_fontsdir_option(None)

    has_bgm = bgm_path is not None and bgm_path.exists() and bgm_path.stat().st_size > 1000
    if has_bgm:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path.resolve()),
            "-i", str(audio_path.resolve()),
            "-stream_loop", "-1", "-i", str(bgm_path.resolve()),
            "-filter_complex",
            f"[0:v]ass='{escaped_ass}'{fonts_opt}[vout];[1:a]volume=1.0[a1];[2:a]volume={bgm_volume:.3f}[a2];[a1][a2]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(output_path.resolve()),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path.resolve()),
            "-i", str(audio_path.resolve()),
            "-vf", f"ass='{escaped_ass}'{fonts_opt}",
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(output_path.resolve()),
        ]

    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        # ASS 필터가 폰트/경로 이슈로 실패하면 자막 필터 없이 비디오+오디오만이라도 즉시 합성
        simple_cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path.resolve()),
            "-i", str(audio_path.resolve()),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(output_path.resolve()),
        ]
        subprocess.run(simple_cmd, capture_output=True, check=True)

    return output_path


def _get_video_duration(video_path: Path) -> float:
    """ffprobe로 비디오 실제 재생 시간 측정"""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path)
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        return float(res.stdout.strip())
    except Exception:
        return 6.0


def _run(cmd: list[str]) -> None:
    subprocess.run(cmd, capture_output=True, check=True)


def _still_clip(project_dir: Path, image: Path, dur: str, out: Path, width: int, height: int) -> None:
    """시작 이미지 → dur 초 24fps 정지 영상 (소리 없음)."""
    _run(["ffmpeg", "-y", "-loop", "1", "-i", str(image), "-vf", fit_filter(project_dir, image, width, height) + ",fps=24",
          "-t", dur, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(out)])


def _silence_wav(seconds: float, out: Path) -> None:
    _run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{seconds:.3f}",
          "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", str(out)])


def _concat_copy(clips: list[Path], list_file: Path, out: Path) -> None:
    list_file.write_text("\n".join(f"file '{c.resolve()}'" for c in clips), encoding="utf-8")
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out)])


def _project_title(project_dir: Path, title: str | None) -> str | None:
    """오프닝 타이틀: 인자 > project.json 의 project_title (untitled 제외)."""
    if title and title.strip():
        return title.strip()
    try:
        pj_path = project_dir / "project.json"
        if pj_path.exists():
            p_title = json.loads(pj_path.read_text(encoding="utf-8")).get("project_title")
            if p_title and p_title.strip() and p_title.strip() != "untitled":
                return p_title.strip()
    except Exception:
        pass
    return None


def _render_final_video(
    project_dir: Path, settings: AppSettings, video: Path, audio: Path, subtitles_list: list[dict], sub_style: dict,
    width: int, height: int, duration_frames: int, title: str | None, tmp_dir: Path, props_name: str,
) -> Path:
    """Remotion 으로 final.mp4 (실패하면 FFmpeg + ASS 자막 폴백)."""
    repo_root = find_repo_root()
    bgm_path = repo_root / settings.bgm_path
    final_output_path = project_dir / "final.mp4"
    has_bgm = bgm_path.exists() and bgm_path.stat().st_size > 1000
    bgm_volume = float(settings.bgm_volume) if has_bgm else 0.15

    # 프로젝트 루트 기준 상대 경로로 전달 (Remotion staticFile 호환)
    remotion_props = {
        "videoSrc": video.resolve().relative_to(repo_root.resolve()).as_posix(),
        "audioSrc": audio.resolve().relative_to(repo_root.resolve()).as_posix(),
        "bgmSrc": bgm_path.resolve().relative_to(repo_root.resolve()).as_posix() if has_bgm else None,
        "bgmVolume": bgm_volume,
        "subtitles": [{**b, "text": strip_marks(str(b.get("text", "")))} for b in subtitles_list],  # Remotion 은 *강조* 표시 없이
        "durationInFrames": duration_frames,
        "width": width,
        "height": height,
        "title": _project_title(project_dir, title),
        "subtitleStyle": remotion_style(sub_style, width, height),
    }
    props_file = tmp_dir / props_name
    props_file.write_text(json.dumps(remotion_props, ensure_ascii=False, indent=2), encoding="utf-8")

    remotion_render_script = repo_root / "apps" / "remotion" / "render.mjs"
    res = subprocess.run(
        ["node", str(remotion_render_script.resolve()), f"--props={props_file.resolve()}", f"--output={final_output_path.resolve()}"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(repo_root),
    )
    if res.returncode != 0:
        _render_with_ffmpeg_fallback(
            video_path=video, audio_path=audio, bgm_path=bgm_path if has_bgm else None, bgm_volume=bgm_volume,
            subtitles_list=subtitles_list, output_path=final_output_path, tmp_dir=tmp_dir,
            width=width, height=height, subtitle_style=sub_style,
        )
    return final_output_path


def _mark_render_succeeded(project_dir: Path, message: str) -> None:
    """project.json 의 Render 단계·렌더 작업을 성공으로."""
    project_json_path = project_dir / "project.json"
    if not project_json_path.exists():
        return
    try:
        p_data = json.loads(project_json_path.read_text(encoding="utf-8"))
        for step in p_data.get("step_statuses", p_data.get("steps", [])):
            if step.get("name") == "Render":
                step["state"] = "succeeded"
                step["status"] = "succeeded"
                step["message"] = message
        for job in p_data.get("jobs", []):
            if job.get("job_type") == "production_render":
                job["state"] = "succeeded"
                job["error_message"] = None
                job["output_paths"] = ["final.mp4"]
        p_data.setdefault("generated_files", {})["final_video"] = "final.mp4"
        project_json_path.write_text(json.dumps(p_data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def render_final_shorts(
    project_dir: Path,
    settings: AppSettings,
    title: str | None = None,
) -> Path:
    """
    모든 씬의 비디오를 나레이션 시간(target_duration)에 맞춰 배속 조절(setpts)하여 동기화하고,
    output_1.2x.wav(TTS) 및 channel BGM을 믹싱한 뒤 고품질 자막을 입혀 final.mp4를 렌더링합니다.
    """
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json 파일이 없습니다.")

    scenes_data = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    if not scenes_data:
        raise ValueError("렌더링할 비디오 씬 목록이 비어 있습니다.")

    # 프로젝트 화면비 (9:16 -> 1080x1920, 16:9 -> 1920x1080)
    width, height = get_frame_size(project_dir)

    # 🎯 나레이션 오디오(output_1.2x.wav)가 아직 없으면 자동으로 TTS + 자막 정렬 생성 시도,
    # 만약 대본이 없거나 TTS 생성이 불가능하면 스튜디오 렌더러(render_studio_shorts)로 자동 폴백
    raw_stt_path = project_dir / RAW_STT_FILENAME
    from app.production.project_settings import tts_audio_path as _tts_path_early

    wav_path = _tts_path_early(project_dir)
    if not wav_path.exists():
        try:
            from app.production.service import (
                align_subtitles_and_scenes_for_project,
                generate_tts_for_project,
            )

            generate_tts_for_project(project_dir, settings)
            if not (project_dir / SCENE_DATA_FILENAME).exists():
                align_subtitles_and_scenes_for_project(project_dir, settings)
        except Exception:
            return render_studio_shorts(project_dir, settings, title=title)

    if not wav_path.exists():
        return render_studio_shorts(project_dir, settings, title=title)

    # 🎯 렌더링 전 나레이션 오디오와 씬 타임코드 자동 동기화 보정:
    # STT 세그먼트와 실제 오디오 길이를 기반으로 각 씬의 start, end, target_duration을 1:1로 정밀 보정
    # 씬 단위 음성(씬 구조 대본) 타임라인은 이미 정확하므로 Whisper 재보정을 하지 않음
    has_scene_voices = any(sc.get("voice_duration") for sc in scenes_data)
    if raw_stt_path.exists() and wav_path.exists() and not has_scene_voices:
        try:
            from app.production.models import VideoSceneItem
            from app.production.service import calibrate_scenes_with_stt, _get_audio_duration

            audio_dur = _get_audio_duration(wav_path)
            stt_segments = json.loads(raw_stt_path.read_text(encoding="utf-8"))
            if audio_dur > 0 and stt_segments:
                vs_items = [VideoSceneItem.model_validate(sc) for sc in scenes_data]
                calibrated = calibrate_scenes_with_stt(vs_items, stt_segments, audio_dur)
                scenes_data = [item.model_dump() for item in calibrated]
                # 보정된 타임코드를 video_scenes.json에도 즉시 갱신 반영
                video_scenes_path.write_text(json.dumps(scenes_data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = scenes_dir / "_render_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    normalized_clips: list[Path] = []

    # 1. 씬별 비디오 배속 조정 및 정규화 클립 생성 (24 FPS 시네마틱 모션 보존)
    for sc in scenes_data:
        scene_id = int(sc["scene_id"])
        target_dur = float(sc.get("target_duration", 6.0))
        if target_dur <= 0.1:
            target_dur = 6.0

        video_path = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
        start_img_path = scenes_dir / f"scene_{scene_id:02d}_start.png"
        norm_clip_path = tmp_dir / f"norm_scene_{scene_id:02d}.mp4"

        if video_path.exists() and video_path.stat().st_size > 1000:
            # 실제 생성된 비디오가 있는 경우 -> 모션 드득거림 방지를 위해 1.0x 원본 속도 100% 유지
            actual_dur = _get_video_duration(video_path)
            if actual_dur <= 0.1:
                actual_dur = 6.0

            # 🎬 나레이션 시간(target_dur)에 맞춰 비디오 재생 속도(setpts) 정밀 동기화:
            # - 영상이 나레이션보다 짧으면 부드럽게 늘려서 정지 프레임 없이 끝까지 모션을 유지하고,
            # - 영상이 나레이션보다 길면 배속을 올려서 엔딩 목적지 프레임까지 잘림 없이 온전히 도달!
            pts_factor = target_dur / actual_dur
            filter_vf = f"setpts={pts_factor:.6f}*PTS," + fit_filter(project_dir, video_path, width, height) + ",fps=24"

            _run(["ffmpeg", "-y", "-i", str(video_path), "-vf", filter_vf, "-t", f"{target_dur:.3f}",
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(norm_clip_path)])
            normalized_clips.append(norm_clip_path)

        elif start_img_path.exists():
            # 비디오가 아직 없는 경우 -> 시작 이미지를 target_duration 동안 24 FPS 정지영상 클립으로 생성
            _still_clip(project_dir, start_img_path, str(target_dur), norm_clip_path, width, height)
            normalized_clips.append(norm_clip_path)
        else:
            raise FileNotFoundError(f"Scene {scene_id}의 비디오 또는 시작 이미지가 없습니다.")

    # 2. 정규화된 씬 클립들을 concat
    concatenated_video_path = tmp_dir / "concatenated.mp4"
    _concat_copy(normalized_clips, tmp_dir / "concat_list.txt", concatenated_video_path)

    # 3. Remotion 렌더링용 자막 데이터 및 쇼츠 1줄 최적화 분할 적용
    raw_subtitles: list[dict] = []
    scene_data_path = project_dir / SCENE_DATA_FILENAME
    raw_stt_path = project_dir / RAW_STT_FILENAME

    if scene_data_path.exists():
        try:
            sc_raw = json.loads(scene_data_path.read_text(encoding="utf-8"))
            for item in sc_raw:
                for tb in item.get("text_blocks", []):
                    txt = str(tb.get("text", "")).strip()
                    if txt:
                        raw_subtitles.append({
                            "start": float(tb.get("start", 0.0)),
                            "end": float(tb.get("end", 0.0)),
                            "text": txt,
                        })
                if not item.get("text_blocks"):
                    txt = str(item.get("subtitle") or item.get("text") or item.get("narration") or "").strip()
                    if txt:
                        raw_subtitles.append({
                            "start": float(item.get("start", 0.0)),
                            "end": float(item.get("end", 0.0)),
                            "text": txt,
                        })
        except Exception:
            raw_subtitles = []

    if not raw_subtitles and raw_stt_path.exists():
        try:
            stt = json.loads(raw_stt_path.read_text(encoding="utf-8"))
            for item in stt:
                txt = str(item.get("text", "")).strip()
                if txt:
                    raw_subtitles.append({
                        "start": float(item.get("start", 0.0)),
                        "end": float(item.get("end", 0.0)),
                        "text": txt,
                    })
        except Exception:
            raw_subtitles = []

    if not raw_subtitles:
        curr_sub_t = 0.0
        for sc in scenes_data:
            dur = float(sc.get("target_duration", 6.0))
            if dur <= 0.1:
                dur = 6.0
            txt = str(sc.get("narration", "")).strip()
            if txt:
                raw_subtitles.append({
                    "start": round(curr_sub_t, 3),
                    "end": round(curr_sub_t + dur, 3),
                    "text": txt,
                })
            curr_sub_t += dur

    # 긴 문장은 쇼츠 규격(1줄 8~15자 내외)에 맞춰 의미 단위 분할 및 시간 비례 배분
    _sub_style = read_subtitle_style(project_dir)
    # 🎬 씬별 직접 수정 자막 + 실제 글자 폭 기준 끊어쓰기 (실패 시 기존 방식)
    try:
        from app.production.scene_subtitles import final_timeline_subtitles

        subtitles_list = final_timeline_subtitles(project_dir, raw_subtitles)
    except Exception as exc:
        print(f"[Subtitles] 기존 자막 나누기로 대체: {exc}")
        subtitles_list = split_for_style(raw_subtitles, _sub_style)

    # 4. 나레이션 및 BGM 오디오 경로
    from app.production.project_settings import tts_audio_path as _tts_audio_path

    tts_audio_path = _tts_audio_path(project_dir)
    if not tts_audio_path.exists():
        raise FileNotFoundError(f"나레이션 오디오 파일이 없습니다: {tts_audio_path}")

    # 총 재생 시간 및 프레임 수 (24 FPS)
    total_frames = int(round(_get_video_duration(tts_audio_path) * 24))
    final_output_path = _render_final_video(
        project_dir, settings, concatenated_video_path, tts_audio_path, subtitles_list, _sub_style,
        width, height, max(24, total_frames), title, tmp_dir, "remotion_props.json",
    )
    _mark_render_succeeded(project_dir, "Final 9:16 shorts video rendered with speed sync & subtitles.")
    return final_output_path


def _has_audio_stream(video_path: Path) -> bool:
    """ffprobe로 비디오 파일 내에 오디오 스트림이 존재하는지 확인"""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "a",
        "-show_entries", "stream=index",
        "-of", "csv=p=0",
        str(video_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        return bool(res.stdout.strip())
    except Exception:
        return False


def render_studio_shorts(
    project_dir: Path,
    settings: AppSettings,
    title: str | None = None,
) -> Path:
    """
    #studio 직접 편집 스튜디오 전용 렌더러:
    - 피노키오 Qwen3-TTS(output_1.2x.wav) 없이도 렌더링 가능!
    - 각 씬 비디오(Veo 3.1 등)의 원본 성우 더빙 오디오를 1.0배속 그대로 보존하여 추출·결합하고,
    - 사용자가 각 씬에 직접 입력한 narration 대사를 각 씬 재생 시간에 맞춰 쇼츠 1줄 자막으로 분할하여
      Remotion으로 final.mp4를 합성합니다.
    """
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json 파일이 없습니다. 먼저 씬을 추가해주세요.")

    scenes_data = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    if not scenes_data:
        raise ValueError("렌더링할 비디오 씬 목록이 비어 있습니다.")

    # 프로젝트 화면비 (9:16 -> 1080x1920, 16:9 -> 1920x1080)
    width, height = get_frame_size(project_dir)

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = scenes_dir / "_studio_render_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    normalized_v_clips: list[Path] = []
    normalized_a_clips: list[Path] = []
    raw_subtitles: list[dict] = []
    curr_t = 0.0

    for sc in scenes_data:
        scene_id = int(sc["scene_id"])
        target_dur = float(sc.get("target_duration", 6.0))
        if target_dur <= 0.1:
            target_dur = 6.0

        video_path = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
        start_img_path = scenes_dir / f"scene_{scene_id:02d}_start.png"
        norm_v_path = tmp_dir / f"studio_v_{scene_id:02d}.mp4"
        norm_a_path = tmp_dir / f"studio_a_{scene_id:02d}.wav"

        if video_path.exists() and video_path.stat().st_size > 1000:
            clip_dur = _get_video_duration(video_path)
            if clip_dur <= 0.1:
                clip_dur = target_dur

            _run(["ffmpeg", "-y", "-i", str(video_path), "-vf", fit_filter(project_dir, video_path, width, height) + ",fps=24",
                  "-t", f"{clip_dur:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(norm_v_path)])
            normalized_v_clips.append(norm_v_path)

            if _has_audio_stream(video_path):
                _run(["ffmpeg", "-y", "-i", str(video_path), "-af", "apad", "-t", f"{clip_dur:.3f}",
                      "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", str(norm_a_path)])
            else:
                _silence_wav(clip_dur, norm_a_path)
            normalized_a_clips.append(norm_a_path)

        elif start_img_path.exists():
            clip_dur = target_dur
            _still_clip(project_dir, start_img_path, f"{clip_dur:.3f}", norm_v_path, width, height)
            normalized_v_clips.append(norm_v_path)
            _silence_wav(clip_dur, norm_a_path)
            normalized_a_clips.append(norm_a_path)
        else:
            raise FileNotFoundError(f"Scene {scene_id}의 비디오 또는 시작 이미지가 없습니다. 먼저 생성해주세요.")

        sc["start"] = round(curr_t, 3)
        sc["end"] = round(curr_t + clip_dur, 3)
        sc["target_duration"] = round(clip_dur, 3)
        sc["duration_frames"] = max(24, int(round(clip_dur * 24)))

        narration_txt = str(sc.get("narration", "")).strip()
        if narration_txt:
            raw_subtitles.append({
                "start": round(curr_t, 3),
                "end": round(curr_t + clip_dur, 3),
                "text": narration_txt,
            })

        curr_t += clip_dur

    # 보정된 씬 타이밍 저장
    video_scenes_path.write_text(json.dumps(scenes_data, ensure_ascii=False, indent=2), encoding="utf-8")

    # 비디오 concat
    concatenated_video_path = tmp_dir / "concatenated_studio.mp4"
    _concat_copy(normalized_v_clips, tmp_dir / "v_concat.txt", concatenated_video_path)

    # 오디오(Veo 3.1 성우 더빙 트랙) concat
    studio_audio_path = tmp_dir / "studio_voice.wav"
    _concat_copy(normalized_a_clips, tmp_dir / "a_concat.txt", studio_audio_path)

    # 쇼츠 1줄 자막 분할
    _sub_style = read_subtitle_style(project_dir)
    subtitles_list = split_for_style(raw_subtitles, _sub_style)

    final_output_path = _render_final_video(
        project_dir, settings, concatenated_video_path, studio_audio_path, subtitles_list, _sub_style,
        width, height, max(24, int(round(curr_t * 24))), title, tmp_dir, "remotion_studio_props.json",
    )
    _mark_render_succeeded(project_dir, "Studio 9:16 shorts video rendered with Veo voiceover & subtitles.")
    return final_output_path

