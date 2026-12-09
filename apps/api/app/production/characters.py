"""조연(서브) 캐릭터 관리 & 씬 이미지 일관성 고정.

- 저장 위치: project_dir/characters/supporting_characters.json, characters/char_<id>.png
- 각 조연: 이름, 사용자가 쓴 외모 설명, 이미지에서 뽑은 영문 외모 DNA, 기준 이미지
- 씬에 등장하는 조연 판별:
    1) 씬에 직접 지정한 character_ids 가 있으면 그대로 사용
    2) 없으면 씬 제목/나레이션/주인공 행동/카메라에 조연 이름이 나오면 자동 포함
- 씬 이미지 생성 시 등장 조연의 기준 이미지를 참조 이미지로 넘기고, 외모 DNA를 프롬프트에 고정합니다.
"""

from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path

from openai import OpenAI

from app.core.settings import AppSettings

CHARACTERS_DIR_NAME = "characters"
SUPPORTING_FILENAME = "supporting_characters.json"
MAX_SUPPORTING_REFS_PER_SCENE = 3


def _svc():
    from app.production import service

    return service


def _chars_dir(project_dir: Path) -> Path:
    d = project_dir / CHARACTERS_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _image_path(project_dir: Path, char_id: str) -> Path:
    return project_dir / CHARACTERS_DIR_NAME / f"char_{char_id}.png"


def read_supporting_characters(project_dir: Path) -> list[dict]:
    path = project_dir / CHARACTERS_DIR_NAME / SUPPORTING_FILENAME
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [c for c in data if isinstance(c, dict) and c.get("id")] if isinstance(data, list) else []
    except Exception:
        return []


def _write_supporting_characters(project_dir: Path, chars: list[dict]) -> None:
    (_chars_dir(project_dir) / SUPPORTING_FILENAME).write_text(
        json.dumps(chars, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def supporting_characters_for_state(project_dir: Path, project_id: str) -> list[dict]:
    out = []
    for c in read_supporting_characters(project_dir):
        img = _image_path(project_dir, c["id"])
        out.append(
            {
                "id": c["id"],
                "name": c.get("name", ""),
                "description": c.get("description", ""),
                "dna": c.get("dna", ""),
                "image_url": (
                    f"/api/projects/{project_id}/production/characters/{c['id']}/image"
                    if img.exists()
                    else None
                ),
            }
        )
    return out


def _find(chars: list[dict], char_id: str) -> dict:
    for c in chars:
        if c.get("id") == char_id:
            return c
    raise ValueError("조연 캐릭터를 찾을 수 없습니다.")


# ---------------------------------------------------------------------------
# 이미지 생성 / 업로드
# ---------------------------------------------------------------------------

def _to_english_sheet(prompt: str, style: str, role: str, settings: AppSettings) -> str:
    if not settings.openai_api_key:
        return prompt
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"Translate and expand the user's character description into a precise English visual character sheet prompt "
                        f"(single solo {role} full-body portrait, clear face, age, hairstyle, body type and signature outfit with colors, "
                        "plain simple background, strictly NO text, NO letters). Output ONLY the English description."
                    ),
                },
                {"role": "user", "content": f"Style: {style}\nCharacter: {prompt}"},
            ],
            temperature=0.3,
        )
        return (resp.choices[0].message.content or "").strip() or prompt
    except Exception:
        return prompt


def _generate_image(target: Path, full_prompt: str, model_name: str, settings: AppSettings) -> None:
    svc = _svc()
    target.parent.mkdir(parents=True, exist_ok=True)
    if model_name != "dall-e-3":
        try:
            url = svc._run_higgsfield_generate(
                job_type=model_name or "nano_banana_pro",
                prompt=full_prompt,
                aspect_ratio="9:16",
                resolution="2k" if "gpt" in model_name or "seedream" in model_name else "1k",
            )
            r = svc.httpx.get(url, timeout=90.0, follow_redirects=True)
            if r.status_code == 200 and len(r.content) > 1000:
                target.write_bytes(r.content)
                return
        except Exception as exc:
            print(f"[Supporting character] Higgsfield 실패: {exc}")
    if settings.openai_api_key:
        try:
            client = OpenAI(api_key=settings.openai_api_key)
            resp = client.images.generate(model="dall-e-3", prompt=full_prompt[:950], size="1024x1792", quality="standard", n=1)
            url = resp.data[0].url if resp.data else None
            if url:
                r = svc.httpx.get(url, timeout=60.0, follow_redirects=True)
                if r.status_code == 200 and len(r.content) > 1000:
                    target.write_bytes(r.content)
                    return
        except Exception as exc:
            print(f"[Supporting character] DALL-E 실패: {exc}")
    svc._generate_fallback_clay_image(target, 0, full_prompt, is_final=False)


def _style(style_hint: str | None, project_dir: Path) -> str:
    from app.production.project_settings import read_production_settings, strip_aspect_phrases

    hint = (style_hint or "").strip() or read_production_settings(project_dir)["default_style_hint"]
    return strip_aspect_phrases(hint)


def create_supporting_character(
    project_dir: Path,
    name: str,
    description: str,
    settings: AppSettings,
    *,
    model_name: str = "nano_banana_pro",
    style_hint: str | None = None,
    data_url: str | None = None,
) -> dict:
    """조연을 추가합니다. data_url 이 있으면 업로드 이미지 사용, 없으면 설명으로 AI 생성."""
    name = name.strip()
    description = description.strip()
    if not name:
        raise ValueError("조연 이름(역할)을 입력해주세요. 예: 장인, 젊은 목수의 어머니")
    # 이름만 먼저 등록해도 됨 (이미지는 나중에 카드에서 [AI 생성]/[이미지 교체])

    chars = read_supporting_characters(project_dir)
    same = next((c for c in chars if c.get("name", "").strip() == name), None)
    if same is not None:
        # 같은 요청이 다시 들어온 경우(생성이 오래 걸려 화면이 재시도) → 이미 만든 조연을 그대로 돌려줌
        if not data_url and (same.get("description", "").strip() == description) and (
            _image_path(project_dir, same["id"]).exists() or not description
        ):
            return same
        raise ValueError(f"'{name}' 이름의 조연이 이미 있습니다. 다른 호칭을 쓰거나 기존 조연을 [수정]하세요.")

    char = {"id": uuid.uuid4().hex[:8], "name": name, "description": description, "dna": ""}
    if data_url or description:
        _set_image(project_dir, char, settings, model_name=model_name, style_hint=style_hint, data_url=data_url)
    else:
        _chars_dir(project_dir)
    chars.append(char)
    _write_supporting_characters(project_dir, chars)
    return char


def _set_image(
    project_dir: Path,
    char: dict,
    settings: AppSettings,
    *,
    model_name: str,
    style_hint: str | None,
    data_url: str | None,
) -> None:
    svc = _svc()
    img = _image_path(project_dir, char["id"])
    _chars_dir(project_dir)
    if data_url:
        b64 = data_url.split(",", 1)[1] if "," in data_url else data_url
        raw = base64.b64decode(b64)
        if len(raw) < 50:
            raise ValueError("유효하지 않은 이미지 데이터입니다.")
        img.write_bytes(raw)
        hint = char.get("description") or char.get("name")
    else:
        style = _style(style_hint, project_dir)
        sheet = _to_english_sheet(char["description"], style, "supporting character", settings)
        _generate_image(img, f"{style}. Solo character reference of supporting character: {sheet}. Strictly NO text, NO letters.", model_name, settings)
        hint = sheet
    char["dna"] = svc._extract_character_vision_dna(img, settings, hint)


def regenerate_supporting_character(
    project_dir: Path,
    char_id: str,
    settings: AppSettings,
    *,
    description: str | None = None,
    model_name: str = "nano_banana_pro",
    style_hint: str | None = None,
    data_url: str | None = None,
) -> dict:
    chars = read_supporting_characters(project_dir)
    char = _find(chars, char_id)
    if description is not None and description.strip():
        char["description"] = description.strip()
    if not data_url and not str(char.get("description", "")).strip():
        raise ValueError(f"'{char.get('name')}' 외모 설명을 먼저 적어 주세요. ([수정]에서 설명 입력 후 [AI 생성])")
    _set_image(project_dir, char, settings, model_name=model_name, style_hint=style_hint, data_url=data_url)
    _write_supporting_characters(project_dir, chars)
    return char


def update_supporting_character(
    project_dir: Path,
    char_id: str,
    *,
    name: str | None = None,
    description: str | None = None,
    dna: str | None = None,
) -> dict:
    chars = read_supporting_characters(project_dir)
    char = _find(chars, char_id)
    if name is not None and name.strip():
        if any(c is not char and c.get("name", "").strip() == name.strip() for c in chars):
            raise ValueError(f"'{name.strip()}' 이름의 조연이 이미 있습니다.")
        char["name"] = name.strip()
    if description is not None:
        char["description"] = description.strip()
    if dna is not None and dna.strip():
        char["dna"] = dna.strip()
    _write_supporting_characters(project_dir, chars)
    return char


def delete_supporting_character(project_dir: Path, char_id: str) -> None:
    chars = read_supporting_characters(project_dir)
    remaining = [c for c in chars if c.get("id") != char_id]
    if len(remaining) == len(chars):
        raise ValueError("조연 캐릭터를 찾을 수 없습니다.")
    img = _image_path(project_dir, char_id)
    if img.exists():
        img.unlink()
    _write_supporting_characters(project_dir, remaining)

    # 씬에 직접 지정된 등장 목록에서도 제거
    svc = _svc()
    vs_path = project_dir / svc.VIDEO_SCENES_FILENAME
    if vs_path.exists():
        try:
            scenes = json.loads(vs_path.read_text(encoding="utf-8"))
            changed = False
            for sc in scenes:
                ids = sc.get("character_ids")
                if isinstance(ids, list) and char_id in ids:
                    sc["character_ids"] = [i for i in ids if i != char_id]
                    changed = True
            if changed:
                vs_path.write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 씬 일관성
# ---------------------------------------------------------------------------

def characters_in_scene(project_dir: Path, scene: dict, chars: list[dict] | None = None) -> list[dict]:
    chars = read_supporting_characters(project_dir) if chars is None else chars
    if not chars:
        return []
    explicit = scene.get("character_ids")
    if isinstance(explicit, list):
        wanted = set(explicit)
        return [c for c in chars if c["id"] in wanted]
    text = " ".join(
        str(scene.get(k) or "") for k in ("title", "narration", "character_action", "camera_action")
    )
    return [c for c in chars if c.get("name") and c["name"] in text]


def supporting_lock_for_scene(project_dir: Path, scene: dict) -> tuple[list[Path], str]:
    """씬 이미지 생성용: (조연 참조 이미지 목록, 프롬프트에 붙일 외모 고정 문구)."""
    present = characters_in_scene(project_dir, scene)
    refs: list[Path] = []
    clauses: list[str] = []
    for c in present:
        img = _image_path(project_dir, c["id"])
        if img.exists() and len(refs) < MAX_SUPPORTING_REFS_PER_SCENE:
            refs.append(img)
        look = c.get("dna") or c.get("description") or ""
        clauses.append(f"{c['name']} ({look})" if look else c["name"])
    clause = (
        "Supporting characters in this scene must look exactly like their reference images: " + "; ".join(clauses)
        if clauses
        else ""
    )
    return refs, clause


def cast_sheet_for_prompts(project_dir: Path) -> str:
    """프롬프트 생성 LLM에 넘길 등장인물 목록 (한 줄씩)."""
    lines = []
    for c in read_supporting_characters(project_dir):
        look = c.get("dna") or c.get("description") or ""
        lines.append(f"- {c.get('name')}: {look}")
    return "\n".join(lines)


def composition_clause(project_dir: Path, scene: dict) -> str:
    """선택한 등장인물에 맞춘 연출 지시:
    - 주인공만: 주인공 중심 구도
    - 주인공 + 조연: 함께 한 화면에서 상호작용하는 투샷/그룹샷
    - 조연만: 조연 중심, 주인공은 나오지 않음
    """
    use_main = bool(scene.get("use_protagonist", True))
    names = [c["name"] for c in characters_in_scene(project_dir, scene)]
    if use_main and names:
        who = ", ".join(names)
        return (
            f"Composition: the protagonist and {who} appear together in the same frame, "
            "naturally interacting with each other in one staged moment (two-shot / group shot), both clearly visible."
        )
    if use_main:
        return "Composition: protagonist-centered shot, the protagonist is the clear main focal subject of the frame."
    if names:
        who = ", ".join(names)
        return f"Composition: {who} as the main focal subject; the protagonist does NOT appear in this frame."
    return "Composition: no main character in focus; show the setting, objects and atmosphere of the scene."
