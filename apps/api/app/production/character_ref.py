"""🧑 주인공 캐릭터 기준 이미지: 저장·생성·씬에서 가져오기·삭제.

service.py 에서 옮겨 옴. service 는 이 이름들을 그대로 다시 내보냄 (예전 import 그대로 동작)."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx
from openai import OpenAI

from app.core.settings import AppSettings
from app.production.constants import CHARACTER_META_FILENAME, CHARACTER_REF_FILENAME, SCENES_DIR_NAME
from app.production.scene_gen import _generate_fallback_clay_image


def _run_higgsfield_generate(*args, **kwargs):
    """테스트가 service._run_higgsfield_generate 를 바꿔치기하므로 service 를 거쳐 부름."""
    from app.production import service

    return service._run_higgsfield_generate(*args, **kwargs)


def _extract_character_vision_dna(
    image_path: Path,
    settings: AppSettings,
    user_hint: str | None = None,
) -> str:
    """
    OpenAI Vision(gpt-4o-mini)으로 주인공 레퍼런스 이미지를 분석하여
    모든 씬 프롬프트에 일관되게 주입할 영문 주인공 외모/복장 DNA 문장을 추출합니다.
    """
    if user_hint and user_hint.strip() and not settings.openai_api_key:
        return user_hint.strip()

    if not settings.openai_api_key or not image_path.exists():
        return (user_hint or "Consistent main protagonist from the reference image").strip()

    try:
        b64_data = base64.b64encode(image_path.read_bytes()).decode("ascii")
        client = OpenAI(api_key=settings.openai_api_key)
        hint_note = f"\nUser note: {user_hint.strip()}" if user_hint and user_hint.strip() else ""
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Describe this main character's exact visual appearance in one concise English phrase "
                                "(gender/age, exact hairstyle & hair color, eye/facial features, exact clothing/outfit & colors, key accessories) "
                                f"so an image generator can keep 100% character consistency across scenes.{hint_note}\n"
                                "Output ONLY the English character description phrase, nothing else."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64_data}"},
                        },
                    ],
                }
            ],
            temperature=0.2,
            max_tokens=150,
        )
        extracted = resp.choices[0].message.content.strip().strip('"')
        if extracted:
            return extracted
    except Exception:
        pass

    return (user_hint or "Consistent main protagonist from the reference image").strip()


def save_character_reference_image(
    project_dir: Path,
    data_url: str,
    description: str | None,
    settings: AppSettings,
    scene_id: int | None = None,
) -> None:
    """
    사용자가 업로드한 이미지(Base64 data URL)를:
    - scene_id가 없으면 프로젝트 전체 공통 주인공(character_ref.png)으로 저장 + Vision 외모 DNA 추출
    - scene_id가 있으면 해당 씬 전용 예제/참조 이미지(scenes/scene_XX_ref.png)로 저장
    """
    if "," in data_url:
        _, b64_part = data_url.split(",", 1)
    else:
        b64_part = data_url

    img_bytes = base64.b64decode(b64_part)
    if len(img_bytes) < 50:
        raise ValueError("유효하지 않은 이미지 데이터입니다.")

    if scene_id is not None and scene_id > 0:
        scenes_dir = project_dir / SCENES_DIR_NAME
        scenes_dir.mkdir(parents=True, exist_ok=True)
        target_p = scenes_dir / f"scene_{scene_id:02d}_ref.png"
        target_p.write_bytes(img_bytes)
        return

    char_ref_p = project_dir / CHARACTER_REF_FILENAME
    char_ref_p.write_bytes(img_bytes)

    dna = _extract_character_vision_dna(char_ref_p, settings, description)
    meta_p = project_dir / CHARACTER_META_FILENAME
    meta_p.write_text(json.dumps({"description": dna}, ensure_ascii=False, indent=2), encoding="utf-8")


def generate_character_reference_image(
    project_dir: Path,
    prompt: str,
    model_name: str,
    style_hint: str | None,
    settings: AppSettings,
) -> None:
    """
    주인공 외모 설명(한글/영문)을 입력받아 마스터 주인공 캐릭터 이미지(character_ref.png)를 AI로 먼저 생성하고 고정합니다.
    """
    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("생성할 주인공 설명을 입력해주세요.")

    style_str = (style_hint or "").strip() or "Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic"
    en_char_desc = clean_prompt

    if settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Translate and expand the user's character description into a precise English visual character sheet prompt "
                            "(single solo main protagonist portrait, clear face, hairstyle, and signature outfit, centered in 9:16 vertical portrait, strictly NO text, NO letters). "
                            "Output ONLY the English description."
                        ),
                    },
                    {"role": "user", "content": f"Style: {style_str}\nCharacter: {clean_prompt}"},
                ],
                temperature=0.3,
            )
            en_char_desc = resp.choices[0].message.content.strip()
        except Exception:
            pass

    full_img_prompt = f"{style_str}. Solo character portrait reference of main protagonist: {en_char_desc}. Strictly NO text, NO letters."
    char_ref_p = project_dir / CHARACTER_REF_FILENAME

    generated = False
    if model_name != "dall-e-3":
        try:
            img_url = _run_higgsfield_generate(
                job_type=model_name or "nano_banana_pro",
                prompt=full_img_prompt,
                aspect_ratio="9:16",
                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
            )
            r = httpx.get(img_url, timeout=90.0)
            if r.status_code == 200:
                char_ref_p.write_bytes(r.content)
                generated = True
        except Exception:
            pass

    if not generated and settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            image_resp = client.images.generate(
                model="dall-e-3",
                prompt=full_img_prompt[:950],
                size="1024x1792",
                quality="standard",
                n=1,
            )
            dalle_url = image_resp.data[0].url
            if dalle_url:
                r = httpx.get(dalle_url, timeout=60.0)
                if r.status_code == 200:
                    char_ref_p.write_bytes(r.content)
                    generated = True
        except Exception:
            pass

    if not generated:
        _generate_fallback_clay_image(char_ref_p, 0, full_img_prompt, is_final=False)

    dna = _extract_character_vision_dna(char_ref_p, settings, en_char_desc)
    meta_p = project_dir / CHARACTER_META_FILENAME
    meta_p.write_text(json.dumps({"description": dna}, ensure_ascii=False, indent=2), encoding="utf-8")


def set_character_reference_from_scene(
    project_dir: Path,
    scene_id: int,
    description: str | None,
    settings: AppSettings,
) -> None:
    """
    특정 씬의 생성된 시작 이미지(scene_XX_start.png)가 마음에 들 때,
    그 이미지를 프로젝트 전체 공통 주인공 레퍼런스(character_ref.png)로 즉시 지정합니다.
    """
    scenes_dir = project_dir / SCENES_DIR_NAME
    scene_img = scenes_dir / f"scene_{scene_id:02d}_start.png"
    if not scene_img.exists():
        raise FileNotFoundError(f"Scene {scene_id}의 시작 이미지가 없습니다.")

    char_ref_p = project_dir / CHARACTER_REF_FILENAME
    char_ref_p.write_bytes(scene_img.read_bytes())

    dna = _extract_character_vision_dna(char_ref_p, settings, description)
    meta_p = project_dir / CHARACTER_META_FILENAME
    meta_p.write_text(json.dumps({"description": dna}, ensure_ascii=False, indent=2), encoding="utf-8")


def delete_character_reference(
    project_dir: Path,
    scene_id: int | None = None,
) -> None:
    if scene_id is not None and scene_id > 0:
        ref_p = project_dir / SCENES_DIR_NAME / f"scene_{scene_id:02d}_ref.png"
        if ref_p.exists():
            ref_p.unlink()
        return

    for fname in (CHARACTER_REF_FILENAME, CHARACTER_META_FILENAME):
        p = project_dir / fname
        if p.exists():
            try:
                p.unlink()
            except Exception:
                pass
