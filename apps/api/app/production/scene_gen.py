"""🎨 씬 이미지·영상 만들기 (Higgsfield), 다음 씬 이어받기, 다시 만들기.

service.py 에서 옮겨 옴. service 는 이 이름들을 그대로 다시 내보냄 (예전 import 그대로 동작)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
from openai import OpenAI

from app.core.paths import find_repo_root
from app.core.settings import AppSettings
from app.production.placement import NO_SQUARE_VIDEO_MODELS, square_prompt
from app.production.pricing import EXACT_DURATION_MODELS
from app.production.project_settings import aspect_phrase, get_aspect_ratio, get_image_aspect, image_extra_prompt, read_production_settings, video_extra_prompt, with_global_prompt
from app.production.constants import CHARACTER_META_FILENAME, CHARACTER_REF_FILENAME, CONCEPT_KIT_FILENAME, MODEL_ALIAS_MAP, PRODUCT_REF_PREFIX, SCENES_DIR_NAME, VIDEO_SCENES_FILENAME


def _run_higgsfield_generate(*args, **kwargs):
    """테스트가 service._run_higgsfield_generate 를 바꿔치기하므로 service 를 거쳐 부름."""
    from app.production import service

    return service._run_higgsfield_generate(*args, **kwargs)


def is_square(*args, **kwargs):
    """테스트가 service.is_square 를 바꿔치기하므로 service 를 거쳐 부름."""
    from app.production import service

    return service.is_square(*args, **kwargs)


def _generate_fallback_clay_image(target_path: Path, scene_id: int, prompt_summary: str, is_final: bool = False) -> None:
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (576, 1024), color=(15, 23, 42))
        draw = ImageDraw.Draw(img)
        colors = [
            (37, 99, 235), (16, 185, 129), (245, 158, 11),
            (14, 165, 233), (139, 92, 246), (236, 72, 153)
        ]
        accent = colors[(scene_id - 1) % len(colors)]
        draw.rounded_rectangle([30, 40, 546, 984], radius=24, fill=(26, 32, 44), outline=accent, width=4)

        # 상단 배지
        badge_text = f"SCENE {scene_id} " + ("FINAL FRAME" if is_final else "START IMAGE")
        draw.rounded_rectangle([60, 70, 516, 130], radius=12, fill=accent)
        draw.text((288, 100), badge_text, anchor="mm", fill=(255, 255, 255))

        # 일러스트 원
        draw.ellipse([148, 180, 428, 460], fill=(30, 41, 59), outline=accent, width=3)
        draw.ellipse([218, 250, 358, 390], fill=accent)
        draw.text((288, 320), "ANIME", anchor="mm", fill=(255, 255, 255))

        # 나레이션 및 프롬프트 요약
        draw.text((288, 520), "VINTAGE ANIME 9:16", anchor="mm", fill=accent)
        draw.rounded_rectangle([60, 570, 516, 880], radius=12, fill=(15, 23, 42), outline=(51, 65, 85), width=2)

        lines = [
            f"Scene {scene_id} Continuity State",
            "----------------------------",
            prompt_summary[:100],
        ]
        y = 610
        for line in lines:
            draw.text((80, y), line[:38], fill=(226, 232, 240))
            y += 35

        target_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(target_path, "PNG")
    except Exception:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


def _product_ref_images(project_dir: Path, exclude: Path | None = None, limit: int = 3) -> list[Path]:
    """🛍️ 쇼핑 쇼츠에서 넘어온 프로젝트의 상품 사진 (scenes/prodref_*). ⭐ 고른 사진 먼저, 여러 칸 사진은 뺌."""
    d = project_dir / SCENES_DIR_NAME
    files = sorted(p for p in d.glob(f"{PRODUCT_REF_PREFIX}*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
    if not files:
        return []
    starred: list[str] = []
    try:
        starred = json.loads((project_dir / "shopping_link.json").read_text(encoding="utf-8")).get("ref_images") or []
    except Exception:
        pass
    order = [p for n in starred for p in files if p.name == PRODUCT_REF_PREFIX + n] + [p for p in files if p.name[len(PRODUCT_REF_PREFIX):] not in starred]
    try:
        from app.shopping.collage import is_collage

        single = [p for p in order if not is_collage(p)]
        order = single or order
    except Exception:
        pass
    out = []
    for p in order:
        if exclude is not None and exclude.exists() and p.read_bytes()[:2048] == exclude.read_bytes()[:2048]:
            continue
        out.append(p)
    return out[:limit]


def generate_scene_image_for_project(
    project_dir: Path,
    scene_id: int,
    settings: AppSettings,
    model_name: str = "nano_banana_pro",
) -> Path:
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 비디오 씬을 생성해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_scene = None
    for sc in raw_scenes:
        if sc.get("scene_id") == scene_id:
            target_scene = sc
            break

    if not target_scene:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    aspect_ratio = get_image_aspect(project_dir, target_scene)
    prompt = target_scene.get("start_image_prompt", "")
    if not prompt:
        prompt = f"Japanese vintage retro anime style, {aspect_phrase(aspect_ratio)} scene {scene_id}, 1980s-1990s hand-drawn cel animation aesthetic"

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)
    start_image_path = scenes_dir / f"scene_{scene_id:02d}_start.png"
    final_frame_path = scenes_dir / f"scene_{scene_id:02d}_final.png"
    video_path = scenes_dir / f"scene_{scene_id:02d}_video.mp4"

    # 주인공 캐릭터 일관성 고정 (공통 주인공 character_ref.png 및 씬별 예제 scene_XX_ref.png 확인)
    ref_images: list[Path] = []
    global_char_ref = project_dir / CHARACTER_REF_FILENAME
    scene_char_ref = scenes_dir / f"scene_{scene_id:02d}_ref.png"
    use_protagonist = bool(target_scene.get("use_protagonist", True))
    # 🛍️ 쇼핑(벤치마킹) 씬: 참고 이미지 = 구도(원본 대표 장면) 또는 상품 사진 → 주인공 고정 대신 '구도 + 상품 모양'
    ref_role = target_scene.get("ref_role") if scene_char_ref.exists() else None
    shop_clause = ""
    if ref_role in ("composition", "product"):
        product_refs = _product_ref_images(project_dir, exclude=scene_char_ref)
        ref_images = [scene_char_ref] + product_refs
        bg = str(target_scene.get("background") or "").strip()
        if ref_role == "composition":
            shop_clause = (
                "Reference image 1 is a LAYOUT GUIDE ONLY: copy its camera angle, framing, product position, scale and hand position. "
                "Do NOT copy its room, furniture, props, people, hands, clothing, text, logos or the product shown in it — recreate the scene "
                "in a different Korean home with new lighting. "
                "Ignore any subtitles, captions, stickers or overlaid words in reference image 1 — never reproduce them. "
                + ("The product must look exactly like the product in the other reference images (shape, color, details). " if product_refs else "")
            )
        else:
            shop_clause = "The reference images show the product: keep its exact shape, color and details. "
        if bg:
            shop_clause += f"Background: {bg}. "
        shop_clause += ("ONE single continuous full-frame photo, one camera angle — NOT a collage, NO split screen, NO panels, NO grid. "
                        "No text, no captions, no logos, no watermarks. ")
        use_protagonist = False
    elif scene_char_ref.exists():
        ref_images.append(scene_char_ref)
    if global_char_ref.exists() and use_protagonist:
        ref_images.append(global_char_ref)

    char_meta_path = project_dir / CHARACTER_META_FILENAME
    char_desc = ""
    if char_meta_path.exists():
        try:
            char_meta = json.loads(char_meta_path.read_text(encoding="utf-8"))
            char_desc = str(char_meta.get("description", "")).strip()
        except Exception:
            char_desc = ""

    if not use_protagonist:
        char_desc = ""
    if shop_clause:
        prompt = f"{shop_clause}{prompt}"
    elif ref_images or char_desc:
        lock_clause = "Maintain 100% identical protagonist character identity, face, hairstyle, and outfit from the provided reference image"
        if char_desc:
            lock_clause += f" ({char_desc})"
        if lock_clause not in prompt:
            prompt = f"{lock_clause}. {prompt}"

    # 🎭 조연 캐릭터 일관성 고정: 이 씬에 등장하는 조연의 기준 이미지 + 외모 DNA
    try:
        from app.production.characters import supporting_lock_for_scene

        from app.production.characters import composition_clause

        sup_refs, sup_clause = supporting_lock_for_scene(project_dir, target_scene)
        ref_images.extend(sup_refs)
        if sup_clause and sup_clause not in prompt:
            prompt = f"{prompt.rstrip()} {sup_clause}."
        # 🎬 선택한 등장인물 조합에 맞춘 연출 (주인공 단독 / 함께 / 조연 중심)
        comp = composition_clause(project_dir, target_scene)
        if comp and comp not in prompt:
            prompt = f"{prompt.rstrip()} {comp}"
    except Exception as exc:
        print(f"[Supporting character lock] 생략: {exc}")

    # 📝 이미지 AI 전체 지시문 (제작 설정에서 입력)
    prompt = with_global_prompt(prompt, image_extra_prompt(read_production_settings(project_dir)))
    if aspect_ratio == "1:1":
        prompt = square_prompt(prompt)

    # 이미지를 새로 생성/수정하므로, 과거 생성되었던 구버전 비디오와 마지막 프레임은 깔끔히 초기화
    if final_frame_path.exists():
        try:
            final_frame_path.unlink()
        except Exception:
            pass
    if video_path.exists():
        try:
            video_path.unlink()
        except Exception:
            pass
    stale_preview = scenes_dir / f"scene_{scene_id:02d}_preview.mp4"
    if stale_preview.exists():
        try:
            stale_preview.unlink()
        except Exception:
            pass

    last_err: Exception | None = None

    # 1. 힉스필드 모델 시도 (nano_banana_pro, gpt_image_2, seedream_v5_pro, flux_3_image 등)
    if model_name != "dall-e-3":
        try:
            image_url = _run_higgsfield_generate(
                job_type=model_name or "nano_banana_pro",
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                reference_images=ref_images if ref_images else None,
                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
            )
            resp = httpx.get(image_url, timeout=90.0, follow_redirects=True)
            if resp.status_code == 200 and len(resp.content) > 1000:
                start_image_path.write_bytes(resp.content)
                if shop_clause:
                    # 여러 칸(콜라주)으로 나오면 한 번 더 (영상도 칸으로 움직이는 걸 막음)
                    try:
                        from app.shopping.collage import is_collage

                        if is_collage(start_image_path):
                            image_url = _run_higgsfield_generate(
                                job_type=model_name or "nano_banana_pro",
                                prompt="IMPORTANT: the previous attempt came out as several stacked panels. Draw exactly ONE scene as ONE photo. " + prompt,
                                aspect_ratio=aspect_ratio, reference_images=ref_images,
                                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
                            )
                            r2 = httpx.get(image_url, timeout=90.0, follow_redirects=True)
                            if r2.status_code == 200 and len(r2.content) > 1000:
                                start_image_path.write_bytes(r2.content)
                    except Exception as exc:  # noqa: BLE001
                        print(f"[Collage check] 생략: {exc}")
                try:  # 💳 씬 그림도 크레딧 기록 (Nano Banana Pro 1k = 2, 다른 모델은 금액 모름 → +?)
                    from app.production.pricing import record_usage_credits

                    record_usage_credits(project_dir, scene_id, model_name or "nano_banana_pro", 0,
                                         2.0 if (model_name or "nano_banana_pro") == "nano_banana_pro" else None)
                except Exception as exc:  # noqa: BLE001
                    print(f"[Credit usage] 기록 생략: {exc}")
                return start_image_path
            raise RuntimeError(f"이미지 다운로드 실패 (HTTP {resp.status_code})")
        except Exception as exc:
            last_err = exc
            print(f"[Higgsfield Image Error - Scene {scene_id}]: {exc}")

    # 2. OpenAI DALL-E 3 시도
    if settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            image_resp = client.images.generate(
                model="dall-e-3",
                prompt=prompt[:950],
                size={"16:9": "1792x1024", "1:1": "1024x1024"}.get(aspect_ratio, "1024x1792"),
                quality="standard",
                n=1,
            )
            dalle_url = image_resp.data[0].url if image_resp.data else None
            if dalle_url:
                resp = httpx.get(dalle_url, timeout=60.0, follow_redirects=True)
                if resp.status_code == 200 and len(resp.content) > 1000:
                    start_image_path.write_bytes(resp.content)
                    return start_image_path
        except Exception as exc:
            if last_err is None:
                last_err = exc
            print(f"[DALL-E 3 Fallback Error - Scene {scene_id}]: {exc}")

    if last_err is not None:
        raise RuntimeError(f"Scene {scene_id} AI 이미지 생성 실패: {last_err}")

    # 3. Fallback 그래픽 생성
    _generate_fallback_clay_image(start_image_path, scene_id, prompt, is_final=False)
    return start_image_path


def exact_clip_seconds(model_name: str, scene_seconds: float) -> int | None:
    """씬 길이에 맞춘 클립 길이 (올림, 모델 범위 안). 1초 단위가 안 되는 모델은 None (요금표 길이로 맞춤)."""
    rng = EXACT_DURATION_MODELS.get(MODEL_ALIAS_MAP.get(model_name, model_name))
    if not rng or scene_seconds <= 0:
        return None
    import math

    return int(max(rng[0], min(rng[1], math.ceil(scene_seconds - 0.05))))


def generate_scene_video_for_project(
    project_dir: Path,
    scene_id: int,
    settings: AppSettings,
    model_name: str = "grok_video_v15_lite",
    duration: int = 5,
    multi_shots: bool = False,
    match_prev_frame: bool = True,
    include_voiceover: bool = False,
    usage_kind: str = "generate",
) -> Path:
    model_name = MODEL_ALIAS_MAP.get(model_name, model_name)
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 비디오 씬을 생성해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_scene = None
    for sc in raw_scenes:
        if sc.get("scene_id") == scene_id:
            target_scene = sc
            break

    if not target_scene:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    scenes_dir = project_dir / SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)

    current_scene_image = scenes_dir / f"scene_{scene_id:02d}_start.png"
    # 📤 직접 올린 오프닝 이미지 (있으면 영상 첫 프레임으로 우선 사용)
    opening_image = scenes_dir / f"scene_{scene_id:02d}_opening.png"
    if not current_scene_image.exists() and not opening_image.exists():
        raise FileNotFoundError(f"Scene {scene_id}의 시작 이미지가 없습니다. 먼저 이미지를 생성하거나 업로드해주세요.")

    # 🎬 키프레임 연속성 연동 (match_prev_frame):
    # Scene 2 이상이고 match_prev_frame이 True인 경우:
    #   - 시작 프레임: 이전 씬의 마지막 비디오 프레임
    #   - 종료 프레임: 이번 씬의 생성 이미지 (Kling/Seedance 등)
    # match_prev_frame이 False이거나 Scene 1인 경우:
    #   - 시작 프레임: 이번 씬의 생성 이미지 (단독 이미지 모션)
    #   - 종료 프레임: None
    supports_end_frame = any(k in model_name for k in ("kling", "seedance", "minimax"))
    if opening_image.exists():
        # 오프닝(업로드) → 시작 이미지로 이어지는 영상
        start_image_path = opening_image
        end_image = current_scene_image if (supports_end_frame and current_scene_image.exists()) else None
    elif scene_id > 1 and match_prev_frame:
        prev_final_frame = scenes_dir / f"scene_{scene_id - 1:02d}_final.png"
        if prev_final_frame.exists():
            start_image_path = prev_final_frame
            end_image = current_scene_image if any(k in model_name for k in ("kling", "seedance", "minimax")) else None
        else:
            start_image_path = current_scene_image
            end_image = None
    else:
        start_image_path = current_scene_image
        end_image = None

    # 📐 영상 비율은 실제 첫 화면을 따름 (1:1 이미지 → 1:1 영상)
    aspect_ratio = get_aspect_ratio(project_dir)
    if aspect_ratio == "9:16" and is_square(start_image_path):
        if model_name in NO_SQUARE_VIDEO_MODELS:
            raise ValueError(f"{model_name} 모델은 1:1 영상을 지원하지 않아요. Grok · Kling 등 1:1 지원 모델로 바꾸거나 이미지를 9:16으로 다시 만들어 주세요.")
        aspect_ratio = "1:1"

    prompt = target_scene.get("video_prompt", "")
    if not prompt:
        prompt = target_scene.get("start_image_prompt", "") + ", cinematic subtle motion"

    narration_text = str(target_scene.get("narration", "")).strip()
    if include_voiceover and narration_text and narration_text not in prompt:
        prompt = (
            f"{prompt.rstrip('. ')}. "
            f'Professional Korean voiceover narrator speaks clearly in Korean: "{narration_text}". '
            "Strictly NO on-screen text, NO subtitles, NO letters."
        )

    # 📝 영상 AI 전체 지시문 (제작 설정에서 입력)
    prompt = with_global_prompt(prompt, video_extra_prompt(read_production_settings(project_dir)))
    if aspect_ratio == "1:1":
        prompt = square_prompt(prompt)

    video_path = scenes_dir / f"scene_{scene_id:02d}_video.mp4"
    final_frame_path = scenes_dir / f"scene_{scene_id:02d}_final.png"
    had_video_before = video_path.exists()

    # ⏱️ 1초 단위로 길이를 정할 수 있는 모델은 씬 길이(= 나레이션 길이 + 여백)에 딱 맞춰 생성 (5·10초로 반올림하지 않음)
    #    음성 전(나레이션은 있는데 아직 성우 음성이 없음)이면 화면의 '예상 약 N초'로 보낸 길이를 씀
    has_voice = (scenes_dir / f"scene_{scene_id:02d}_voice.wav").exists()
    narrated = bool(str(target_scene.get("narration") or "").strip())
    scene_secs = float(duration) if (narrated and not has_voice and duration) else float(target_scene.get("target_duration") or duration)
    exact = exact_clip_seconds(model_name, scene_secs)
    if exact is not None:
        duration = exact

    # 힉스필드 비디오 생성 CLI 실행 (Kling/Seedance 등은 start_image와 end_image 2개 모두 전달)
    video_url = _run_higgsfield_generate(
        job_type=model_name or "grok_video_v15_lite",
        prompt=prompt,
        start_image=start_image_path,
        end_image=end_image,
        aspect_ratio=aspect_ratio,
        duration=duration,
        multi_shots=multi_shots,
        timeout_minutes=20,
        exact_duration=exact is not None,
    )

    resp = httpx.get(video_url, timeout=120.0)
    if resp.status_code != 200:
        raise RuntimeError(f"비디오 다운로드 실패 ({resp.status_code}): {video_url}")
    video_path.write_bytes(resp.content)
    try:  # 🖼️ 이미지 무빙을 쓰던 씬이면 화면을 새 영상으로 (이미지 무빙 파일은 그대로 보관)
        from app.production.still_motion import after_ai_video

        after_ai_video(project_dir, scene_id)
    except Exception as exc:  # noqa: BLE001
        print(f"[Video] 이미지 무빙 정리 생략: {exc}")

    # 💳 크레딧 사용 기록 (이미 영상이 있던 씬을 다시 만들면 재생성으로 집계). 기록 실패는 생성 결과에 영향 없음
    try:
        from app.production.pricing import record_usage

        record_usage(
            project_dir,
            find_repo_root(),
            scene_id,
            model_name or "grok_video_v15_lite",
            duration,
            kind="regenerate" if (usage_kind == "regenerate" or had_video_before) else "generate",
        )
    except Exception as exc:
        print(f"[Credit usage] 기록 생략: {exc}")

    # ffmpeg으로 생성된 비디오의 실제 마지막 프레임 정밀 추출
    try:
        extract_cmd = [
            "ffmpeg", "-sseof", "-0.1", "-i", str(video_path),
            "-update", "1", "-q:v", "1", str(final_frame_path), "-y"
        ]
        subprocess.run(extract_cmd, capture_output=True, check=True)
    except Exception:
        if not final_frame_path.exists():
            final_frame_path.write_bytes(start_image_path.read_bytes())

    # 🎬 완성 미리보기: 이 씬 나레이션 음성(없으면 생성 시도) + 자막을 입힌 scene_XX_preview.mp4
    try:
        from app.production.structured_scenes import build_scene_preview, generate_scene_voice, voice_path

        if not voice_path(project_dir, scene_id).exists() and narration_text:
            try:
                generate_scene_voice(project_dir, scene_id, settings)  # 내부에서 미리보기까지 생성
            except Exception as exc:
                print(f"[Scene voice] 생략: {exc}")
        build_scene_preview(project_dir, scene_id)
    except Exception as exc:
        print(f"[Scene preview] 생략: {exc}")

    return video_path


def pass_continuity_frame_to_next_scene(project_dir: Path, scene_id: int) -> Path:
    scenes_dir = project_dir / SCENES_DIR_NAME
    current_final = scenes_dir / f"scene_{scene_id:02d}_final.png"
    if not current_final.exists():
        raise FileNotFoundError(f"Scene {scene_id}의 마지막 프레임이 없습니다.")

    next_id = scene_id + 1
    next_start = scenes_dir / f"scene_{next_id:02d}_start.png"
    next_start.write_bytes(current_final.read_bytes())
    return next_start


def refine_and_regenerate_scene(
    project_dir: Path,
    scene_id: int,
    feedback: str,
    target: str,
    settings: AppSettings,
    model_name: str | None = None,
    duration: int = 5,
    multi_shots: bool = False,
    match_prev_frame: bool = True,
) -> None:
    video_scenes_path = project_dir / VIDEO_SCENES_FILENAME
    if not video_scenes_path.exists():
        raise FileNotFoundError("video_scenes.json이 없습니다. 먼저 비디오 씬을 생성해주세요.")

    raw_scenes = json.loads(video_scenes_path.read_text(encoding="utf-8"))
    target_idx = None
    target_scene = None
    for idx, sc in enumerate(raw_scenes):
        if sc.get("scene_id") == scene_id:
            target_idx = idx
            target_scene = sc
            break

    if target_scene is None or target_idx is None:
        raise ValueError(f"Scene {scene_id}를 찾을 수 없습니다.")

    concept_kit_path = project_dir / CONCEPT_KIT_FILENAME
    concept_kit_data = {}
    if concept_kit_path.exists():
        try:
            concept_kit_data = json.loads(concept_kit_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    client = OpenAI(api_key=settings.openai_api_key)
    model_llm = "gpt-4o-mini" if "mini" in settings.openai_analysis_model else settings.openai_analysis_model

    # 🎬 씬 매칭(원테이크) 여부에 따른 조건부 프레이밍 분기:
    is_matched_mode = bool(scene_id > 1 and match_prev_frame)

    if target in ("image", "prompt_image"):
        # 🎨 이미지 전용 프롬프트 개선
        if is_matched_mode:
            scene_role_guide = f"""
[★ 핵심 모드: 씬 매칭(원테이크) - 클라이맥스 목적지 프레임 (Climax Destination Frame)]
- 이 씬(Scene {scene_id})은 이전 씬의 마지막 비디오 프레임과 매칭되어 이어지는 연속 시퀀스입니다.
- AI 비디오 생성기(Kling 등)에서 이 이미지는 0초 시작점이 아니라, 비디오가 끝나는 5초 지점에 도달하는 [종료/도착 앵커 프레임]으로 주입됩니다!
- 따라서 이 이미지는 대본 나레이션의 핵심 원리나 결과가 시각적으로 가장 극대화되어 펼쳐진 '씬의 클라이맥스 정점/최종 결과 상태(Climax Destination)'를 담아야 합니다.
- 0초 시작 구도가 아니라, 5초 동안 카메라가 움직여 최종 도착한 완성된 상태의 피사체와 구도를 영문으로 작성하세요.
"""
        else:
            scene_role_guide = f"""
[★ 일반 모드: 단독 씬 시작 이미지 (Start Frame)]
- 이 씬(Scene {scene_id})은 단독으로 재생되는 독립 씬(또는 첫 씬)입니다.
- 이 이미지는 비디오 0초 시작 지점의 초기 상태 앵커 프레임(Start Frame)입니다.
- 대본 나레이션 도입부의 시작 구도와 피사체의 초기 상태를 영문으로 작성하세요.
"""

        prompt = f"""당신은 세계 최고의 AI 이미지 프롬프트 디렉터입니다.
사용자의 피드백을 100% 반영하여, 현재 씬(Scene {scene_id})의 영문 이미지 프롬프트를 새롭게 전면 재작성하세요.

[현재 씬 정보]
- 씬 번호: Scene {scene_id}
- 대본 나레이션: {target_scene.get('narration', '')}
- 기존 이미지 프롬프트: {target_scene.get('start_image_prompt', '')}
- 컨셉 스타일: {concept_kit_data.get('visual_style', 'Japanese vintage retro anime style (1980s-1990s hand-drawn cel animation), vertical 9:16 portrait')}
- 피사체/조명: {concept_kit_data.get('color_and_lighting', 'Warm nostalgic vintage anime lighting')}
- 씬 매칭(클라이맥스 목적지) 적용 여부: {'적용 (도착점 클라이맥스)' if is_matched_mode else '미적용 (0초 시작 프레임)'}
{scene_role_guide}
[사용자의 이미지 수정 피드백 (최우선 절대 원칙)]
"{feedback}"

[★ 프롬프트 재작성 핵심 규칙 - 엄격 준수]
1. [구버전 모순 전면 삭제]: 사용자의 피드백과 모순되거나 상충하는 기존 프롬프트의 구도, 동작, 자세는 반드시 완전히 삭제하세요. 옛날 표현을 어설프게 남겨두면 절대 안 됩니다.
2. [피드백 동작 최우선 배치 (Head Sentence)]: 사용자가 요구한 핵심 동작 및 피사체의 물리적 상호작용을 프롬프트 맨 첫머리에 가장 명확하고 직관적으로 서술하세요.
3. [도구/사물 사용 및 신체 결합의 물리적 정합성 (Affordance & Spatial Geometry)]:
   - 사물이나 도구를 사용하는 동작을 묘사할 때는 기하학적 접촉 부위와 피사체의 공간 배치를 극도로 정밀하게 묘사하세요.
4. [주연 캐릭터 락 (Hero Character Lock)]: 대본 및 컨셉 키트에 정의된 핵심 주인공의 고유 명칭과 비주얼 특징을 일관되게 명시하세요.
5. [나레이션 직결 시각화 원칙 (Narration-Driven Visual Metaphor)]: 해당 씬의 나레이션 핵심 메시지를 시청자가 1초 만에 이해할 수 있는 구체적인 시각적 은유와 상호작용 장치를 화면 중심에 배치하세요.
6. [스타일 및 화면 비율 유지]: 일본 빈티지 애니메이션 스타일 및 9:16 세로형 화면(Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic, nostalgic warm film grain, hand-painted anime background, soft cel shading)은 일관되게 유지하세요.
7. [텍스트 금지]: 끝에 strictly NO text, NO letters를 반드시 포함하세요.

반드시 다음 pure JSON으로만 응답하세요:
{{
  "start_image_prompt": "완벽하게 재작성된 영문 이미지 프롬프트"
}}
"""
        response = client.chat.completions.create(
            model=settings.openai_analysis_model or "gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()

        try:
            parsed = json.loads(content)
            if parsed.get("start_image_prompt"):
                target_scene["start_image_prompt"] = parsed["start_image_prompt"].strip()
        except Exception:
            pass

        target_scene["last_image_feedback"] = feedback
        target_scene["last_feedback"] = feedback

    elif target in ("video", "prompt_video"):
        # 🎬 비디오 전용 프롬프트 개선
        if is_matched_mode:
            motion_role_guide = f"""
[★ 핵심 모드: 씬 매칭(원테이크 도킹) - 이전 씬 끝 ➔ 이번 씬 클라이맥스 목적지 도킹]
- 이 씬(Scene {scene_id})은 이전 씬(Scene {scene_id - 1})의 마지막 프레임에서 출발하여, 이번 씬의 클라이맥스 목적지 이미지({target_scene.get('start_image_prompt', '')})로 5초간 카메라 무빙을 거쳐 부드럽게 도킹(Docking)하는 원테이크 연결 비디오입니다!
- 영상 프롬프트 작성 공식:
  1) Starting from: 이전 씬의 마지막 샷 구도/피사체 상태에서 출발 명시.
  2) Dynamic Motion: 5초간의 끊김 없는 부드러운 카메라 무빙과 일본 빈티지 애니메이션 피사체의 역동적 변화.
  3) Finishing on: 이번 씬의 클라이맥스 목적지 이미지의 구도와 피사체에 완벽히 도킹하여 안착.
"""
        else:
            motion_role_guide = f"""
[★ 일반 모드: 단독 씬 모션]
- 이 씬(Scene {scene_id})은 시작 이미지({target_scene.get('start_image_prompt', '')})에서 단독으로 출발하는 비디오입니다.
- 시작 이미지의 구도에서 출발하여 자연스러운 카메라 무빙과 피사체 움직임을 1개 영문 문단으로 작성하세요.
"""

        prompt = f"""당신은 세계 최고의 AI 영상 모션 디렉터입니다.
사용자의 피드백을 100% 반영하여, 현재 씬(Scene {scene_id})의 영문 비디오 모션 프롬프트를 새롭게 전면 재작성하세요.

[현재 씬 정보]
- 씬 번호: Scene {scene_id}
- 대본 나레이션: {target_scene.get('narration', '')}
- 이미지 프롬프트 (목적지/시작점): {target_scene.get('start_image_prompt', '')}
- 기존 비디오 프롬프트: {target_scene.get('video_prompt', '')}
- 씬 매칭 적용 여부: {'적용 (원테이크 도킹 비디오)' if is_matched_mode else '미적용 (단독 시작 이미지 모션)'}
{motion_role_guide}
[사용자의 영상 모션 수정 피드백 (최우선 절대 원칙)]
"{feedback}"

[★ 비디오 프롬프트 재작성 핵심 규칙 - 엄격 준수]
1. [구버전 모션 전면 삭제]: 사용자 피드백과 모순되거나 상충하는 기존의 카메라 워킹 및 피사체 움직임은 완전히 삭제하세요.
2. [피드백 모션 최우선 연출]: 사용자가 요구한 핵심 모션(예: 특정 카메라 앵글, 피사체 반응, 액션 변화)을 비디오 프롬프트의 중심 축으로 직관적이고 다이내믹하게 서술하세요.
3. [자연스러운 연속성]: 끊김이나 점프컷 없이 1개의 매끄러운 영문 문단으로 작성하세요 (Smooth continuous vintage 2D cel anime animation, no jump cuts).

반드시 다음 pure JSON으로만 응답하세요:
{{
  "video_prompt": "완벽하게 재작성된 영문 비디오 프롬프트"
}}
"""
        response = client.chat.completions.create(
            model=settings.openai_analysis_model or "gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()

        try:
            parsed = json.loads(content)
            if parsed.get("video_prompt"):
                target_scene["video_prompt"] = parsed["video_prompt"].strip()
        except Exception:
            pass

        target_scene["last_video_feedback"] = feedback
        target_scene["last_feedback"] = feedback

    else:
        # both: 전체 프롬프트 수정
        if is_matched_mode:
            both_guide = f"""
[★ 핵심 모드: 씬 매칭(원테이크) - 클라이맥스 목적지 이미지 & 도킹 비디오]
1. start_image_prompt: 비디오의 종료 지점(5초 뒤)에 도달하는 [씬의 클라이맥스 목적지 / 최종 결과 정점 프레임]으로 작성.
2. video_prompt: 이전 씬 끝에서 출발하여 카메라 무빙 후 이번 씬 클라이맥스 목적지에 완벽히 도킹하는 1개 영문 문단으로 작성.
"""
        else:
            both_guide = f"""
[★ 일반 모드: 단독 씬 시작 이미지 & 모션]
1. start_image_prompt: 비디오 0초 시작 지점의 초기 상태 앵커 프레임으로 작성.
2. video_prompt: 시작 이미지에서 출발하는 자연스러운 카메라 모션으로 작성.
"""

        prompt = f"""당신은 세계 최고의 AI 쇼츠 영상 디렉터이자 프롬프트 엔지니어입니다.
사용자의 피드백을 100% 반영하여, 현재 씬(Scene {scene_id})의 이미지 프롬프트와 비디오 모션 프롬프트를 전면 재작성하세요.

[현재 씬 정보]
- 씬 번호: Scene {scene_id}
- 대본 나레이션: {target_scene.get('narration', '')}
- 기존 이미지 프롬프트: {target_scene.get('start_image_prompt', '')}
- 기존 비디오 프롬프트: {target_scene.get('video_prompt', '')}
- 씬 매칭 적용 여부: {'적용 (도착점 클라이맥스)' if is_matched_mode else '미적용 (시작 프레임)'}
{both_guide}
[사용자의 피드백 (최우선 절대 원칙)]
"{feedback}"

[★ 핵심 규칙]
1. 사용자의 피드백과 모순되는 기존 구도/동작/모션을 완전히 삭제하세요.
2. 피드백 핵심 내용을 이미지와 비디오 프롬프트의 가장 앞부분에 명확하게 배치하세요.
3. 사물/도구 상호작용 시, 피사체와 도구의 실제 기능적 접촉 부위(팁, 손잡이 등)와 올바른 신체 부위가 물리적으로 상식에 맞게 정밀 결합되도록 서술하세요.
4. 일본 빈티지 애니메이션 스타일 및 9:16 세로형 비율(Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic)을 유지하세요.
5. 이미지 프롬프트 끝에는 strictly NO text, NO letters를 명시하세요.

반드시 다음 pure JSON으로만 응답하세요:
{{
  "start_image_prompt": "완벽하게 재작성된 영문 이미지 프롬프트",
  "video_prompt": "완벽하게 재작성된 영문 비디오 프롬프트"
}}
"""
        response = client.chat.completions.create(
            model=settings.openai_analysis_model or "gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = response.choices[0].message.content.strip()
        if content.startswith("```json"):
            content = content[7:-3].strip()
        elif content.startswith("```"):
            content = content[3:-3].strip()

        try:
            parsed = json.loads(content)
            if parsed.get("start_image_prompt"):
                target_scene["start_image_prompt"] = parsed["start_image_prompt"].strip()
            if parsed.get("video_prompt"):
                target_scene["video_prompt"] = parsed["video_prompt"].strip()
        except Exception:
            pass

        target_scene["last_feedback"] = feedback
        target_scene["last_image_feedback"] = feedback
        target_scene["last_video_feedback"] = feedback

    raw_scenes[target_idx] = target_scene
    video_scenes_path.write_text(json.dumps(raw_scenes, ensure_ascii=False, indent=2), encoding="utf-8")

    # target에 따른 실제 재생성 실행
    if target in ("image", "both"):
        img_model = model_name or "nano_banana_pro"
        generate_scene_image_for_project(project_dir, scene_id, settings, model_name=img_model)

    if target in ("video", "both"):
        vid_model = model_name or "grok_video_v15_lite"
        generate_scene_video_for_project(
            project_dir,
            scene_id,
            settings,
            model_name=vid_model,
            duration=duration,
            multi_shots=multi_shots,
            match_prev_frame=match_prev_frame,
            usage_kind="regenerate",
        )
