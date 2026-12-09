"""⑨ 다듬기: 쇼핑 쇼츠 1편 → short_auto 프로젝트 (제작 설정 → 씬 → 마무리 합치기 그대로 사용).

클립 1 → 씬 1, 클립 2 → 씬 2 … 순서대로.
씬마다: 음성 없는 클립(scene_XX_video.mp4) · 시작 장면(scene_XX_start.png) · 그 컷 대사 음성(scene_XX_voice.wav)
       · 나레이션 · 🖼️ 이미지용(시작 장면) / 🎥 영상용(움직임) 지문
제작 설정(자막 스타일·음성 속도)은 캠페인 것을 복사, 합치기의 대제목은 썸네일 문구로 채워 두되 꺼 둠 (켤지는 ⑨에서 결정).
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from app.shopping.campaigns import now_iso, read_state, update_state
from app.shopping.plan import read_plan


def _scene_items(path: Path, index: int, video: dict) -> list[dict]:
    work = path / "gen" / f"{index:03d}"
    cuts = video.get("cuts") or []
    items: list[dict] = []
    if cuts:
        for k, c in enumerate(cuts, start=1):
            clip = work / f"cut_{k}.mp4"
            if not clip.exists():
                raise ValueError(f"{index}번 {k}번째 컷 클립이 없어요. ⑥에서 다시 생성해 주세요.")
            items.append({
                "video": clip,
                "start": work / f"cut_{k}_start.png",
                "voice": work / f"cut_{k}_voice.wav",
                "narration": (c.get("line") or "").strip(),
                "image": c.get("image", ""),
                "motion": c.get("motion", ""),
                "seconds": float(c.get("seconds") or 3.0),
                "title": c.get("role") or f"컷 {k}",
            })
        return items
    # 다양화형(한 번에 만든 클립): 한 씬
    clip = work / "joined.mp4"
    if not clip.exists():
        raise ValueError(f"{index}번 원본 클립(gen/{index:03d})이 없어요. ⑥에서 다시 생성해 주세요.")
    shots = video.get("shots") or [{}]
    items.append({
        "video": clip, "start": work / "start.png", "voice": work / "voice.wav",
        "narration": " ".join(x for x in video.get("spoken_lines") or [] if x.strip()),
        "image": shots[0].get("image", ""), "motion": " Then ".join(s.get("motion", "") for s in shots if s.get("motion")),
        "seconds": 15.0, "title": video.get("format") or "영상",
    })
    return items


def _create_project(outputs: Path, title: str, now: datetime | None = None, kind: str = "shop") -> str:
    from app.projects.service import create_project

    t = now or datetime.now()
    for _ in range(30):  # 같은 분에 만든 프로젝트가 있으면 다음 분으로
        try:
            return create_project(outputs, title, t.strftime("%y%m%d_%H%M"), kind=kind).project_id
        except FileExistsError:
            t += timedelta(minutes=1)
    raise RuntimeError("프로젝트 이름(시간)을 정하지 못했어요")


PRODUCT_REF_PREFIX = "prodref_"  # 프로젝트 scenes/ 안에 복사한 상품 사진 (씬 참고 이미지로 고를 수 있음)


def _campaign_kind(outputs: Path, state: dict) -> str:
    """캠페인의 첫 프로젝트 분류를 따라감 (🧩 쇼츠 템플릿 캠페인에서 새로 만드는 편도 템플릿)."""
    pid = state.get("project_id")
    try:
        k = json.loads((outputs / pid / "project.json").read_text(encoding="utf-8")).get("kind") if pid else None
    except Exception:  # noqa: BLE001
        k = None
    return k if k in ("shop", "template") else "shop"


def create_home_project(outputs: Path, path: Path, name: str, now: datetime | None = None, kind: str = "shop") -> str:
    """🛍️ 새 프로젝트 → 쇼츠: 캠페인과 같은 이름의 쇼츠 프로젝트를 바로 만들어 둠.
    ⑩ 씬으로 보내기를 처음 할 때 (아직 씬이 없으면) 이 프로젝트에 씬이 들어감."""
    pid = _create_project(outputs, name, now, kind="template" if kind == "template" else "shop")
    (outputs / pid / "shopping_link.json").write_text(json.dumps({"campaign_id": path.name, "index": None, "home": True},
                                                                  ensure_ascii=False, indent=2), encoding="utf-8")
    update_state(path, lambda st: st.update({"project_id": pid}))
    return pid


def link_project_to_campaign(outputs: Path, project_id: str) -> str:
    """이미 있는 프로젝트를 🛍️ 쇼츠로 바꿀 때: 쇼핑 캠페인이 연결돼 있지 않으면 같은 이름으로 새로 만들어 연결.
    반환 = 연결된 campaign_id."""
    from app.projects.service import read_project
    from app.shopping import campaigns as cp

    proj = outputs / project_id
    link = proj / "shopping_link.json"
    if link.exists():
        try:
            cid = json.loads(link.read_text(encoding="utf-8")).get("campaign_id")
            if cid:
                cp.campaign_dir(outputs, cid)  # 캠페인이 실제로 있으면 그대로
                return cid
        except Exception:  # noqa: BLE001 — 캠페인이 지워졌으면 새로 만듦
            pass
    title = read_project(outputs, project_id).project_title
    st = cp.create_campaign(outputs, title)
    path = cp.campaign_dir(outputs, st["campaign_id"])
    link.write_text(json.dumps({"campaign_id": path.name, "index": None, "home": True}, ensure_ascii=False, indent=2), encoding="utf-8")
    update_state(path, lambda s: s.update({"project_id": project_id}))
    return path.name


def _home_project_if_free(outputs: Path, state: dict) -> str | None:
    """캠페인을 만들 때 같이 만든 프로젝트가 아직 비어 있고 다른 영상이 안 쓰면 그 프로젝트를 씀."""
    from app.production import service as svc

    pid = state.get("project_id")
    if not pid or not (outputs / pid / "project.json").is_file() or (outputs / pid / svc.VIDEO_SCENES_FILENAME).exists():
        return None
    used = {((r or {}).get("studio") or {}).get("project_id") for r in (state.get("results") or {}).values()}
    return None if pid in used else pid


def _setup_project(path: Path, outputs: Path, state: dict, video: dict, index: int, now: datetime | None) -> tuple[str, Path, Path]:
    """프로젝트 만들기 + 제작 설정·합치기 설정 복사 + 상품 사진 복사."""
    title = f"쇼핑 {(state.get('product') or {}).get('name') or state.get('name')} {index:03d}"
    pid = _home_project_if_free(outputs, state) or _create_project(outputs, title, now)
    proj, scenes_dir = _init_project(path, outputs / pid, state, video, index)
    return pid, proj, scenes_dir


def _init_project(path: Path, proj: Path, state: dict, video: dict, index: int) -> tuple[Path, Path]:
    """프로젝트에 캠페인 제작 설정·합치기 설정·상품 사진·연결 정보를 넣음."""
    from app.production import merge_compose as mc
    from app.production import service as svc
    from app.production.project_settings import PRODUCTION_SETTINGS_FILENAME

    scenes_dir = proj / svc.SCENES_DIR_NAME
    scenes_dir.mkdir(parents=True, exist_ok=True)

    # 제작 설정: 캠페인 자막 스타일·음성 속도 그대로
    src_ps = path / PRODUCTION_SETTINGS_FILENAME
    if src_ps.exists():
        shutil.copy2(src_ps, proj / PRODUCTION_SETTINGS_FILENAME)
    # 합치기: 캠페인 설정 + 대제목 2줄은 썸네일 문구로 채움 (켤지는 마무리 합치기에서 결정 → 꺼 둠)
    merge = mc.read_settings(path)
    lines = [x.strip() for x in str(video.get("thumbnail_text") or video.get("title") or "").split("/") if x.strip()][:2]
    base = (merge.get("title") or {}).get("lines") or [{"text": "", "color": "#ffffff", "size": 90}, {"text": "", "color": "#ffdd00", "size": 90}]
    base = (base + [{"text": "", "color": "#ffdd00", "size": 90}] * 2)[:2]
    merge.setdefault("title", {})
    merge["title"]["lines"] = [dict(base[i], text=(lines[i] if i < len(lines) else "")) for i in range(2)]
    merge["title"]["enabled"] = False
    # write_settings 는 '다음 새 프로젝트 기본값'까지 바꾸므로 파일만 직접 씀
    mc.settings_path(proj).write_text(json.dumps(mc.normalize_settings(merge), ensure_ascii=False, indent=2), encoding="utf-8")

    # 상품 사진 → 씬 참고 이미지 후보 + 시작 장면 만들 때 제품 모양 참고
    img_dir = path / "product" / "images"
    if img_dir.exists():
        for f in sorted(img_dir.iterdir()):
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                shutil.copy2(f, scenes_dir / f"{PRODUCT_REF_PREFIX}{f.name}")
    (proj / "shopping_link.json").write_text(json.dumps({"campaign_id": path.name, "index": index,
                                                          "ref_images": (state.get("gen_settings") or {}).get("ref_images") or []},
                                                         ensure_ascii=False, indent=2), encoding="utf-8")
    return proj, scenes_dir


# ---------------------------------------------------------------------------
# 📝 ⑤ 기획 1편 → SHORTS_AUTO '씬 대본' (최종 대본 섹션) — 씬 카드는 [씬 일괄 적용하기] 때 만들어짐
# ---------------------------------------------------------------------------
SHOP_SCRIPT_META = "shop_script.json"


def _plan_video(path: Path, index: int) -> tuple[dict, list[dict], list[dict]]:
    from app.shopping.guide import read_analysis

    plan = read_plan(path) or {"videos": []}
    video = next((v for v in plan.get("videos", []) if int(v["index"]) == index), None)
    if video is None:
        raise ValueError(f"{index}번 영상이 기획에 없어요")
    cuts = video.get("cuts") or []
    if not cuts:
        raise ValueError("이 편은 컷 구성이 없어요. ② 가이드 분석(컷 나누기) 후 ⑤ 🧬 복제형으로 기획을 다시 만들어 주세요.")
    gcuts = [c for c in ((read_analysis(path) or {}).get("cuts") or []) if isinstance(c, dict)]
    return video, cuts, gcuts


def _guide_meta(c: dict, g: dict) -> dict:
    ours = str(c.get("screen_text") or "").strip()
    return {
        "narration": (c.get("line") or "").strip(),
        "background": c.get("background_ko", ""),
        "guide_text": {
            "screen": g.get("screen", ""), "camera": g.get("camera", ""), "action": g.get("action", ""), "role": g.get("role", ""),
            "speech": g.get("speech", ""), "onscreen": g.get("onscreen_text", ""), "position": g.get("text_position", ""),
            "ours": c.get("screen_text", ""), "t0": g.get("t0"), "t1": g.get("t1"),
            "speech_original": g.get("speech_original", ""), "speech_ko": g.get("speech_ko", ""),
            "onscreen_original": g.get("onscreen_original", ""), "onscreen_ko": g.get("onscreen_ko", ""),
            "has_text": bool(g.get("has_text") or g.get("onscreen_original") or g.get("onscreen_text")),
        },
        "emphasis": {"text": ours, "pos": _emph_pos(g.get("text_position", "")), "color": "#ffe14d", "size": 84} if ours else None,
        "frame": g.get("frame", ""),
        "clip": g.get("clip", ""),
        "start_image_prompt": c.get("image", ""),
        "video_prompt": c.get("motion", ""),
    }


def plan_to_script(path: Path, outputs: Path, index: int, project_id: str | None = None, new_project: bool = False,
                   now: datetime | None = None) -> dict:
    """기획 1편 → 프로젝트의 최종 대본(씬 대본). 씬 카드는 아직 안 만듦 — 대본을 보고 고친 뒤 [씬 일괄 적용하기].

    project_id: 이 프로젝트에 (쇼츠 프로젝트 화면에서 누를 때). 없으면 캠페인의 쇼츠 프로젝트(비어 있으면) 또는 새 쇼츠 프로젝트.
    new_project: 새 쇼츠 프로젝트로."""
    from app.projects.service import read_project, save_project
    from app.production import service as svc
    from app.scripts.files import FINAL_SCRIPT_FILE, FINAL_SCRIPT_STATE_FILE, write_final_script_state
    from app.scripts.generation import build_final_script_state
    from app.scripts.structured import StructuredScene, format_structured_script

    state = read_state(path)
    video, cuts, gcuts = _plan_video(path, index)
    pid: str | None = None
    if project_id and not new_project:
        if not (outputs / project_id / "project.json").is_file():
            raise ValueError("프로젝트를 찾을 수 없어요")
        pid = project_id
    if pid is None and not new_project:
        home = state.get("project_id")
        if home and (outputs / home / "project.json").is_file() and not (outputs / home / svc.VIDEO_SCENES_FILENAME).exists():
            pid = home
    if pid is None:
        title = f"쇼핑 {(state.get('product') or {}).get('name') or state.get('name')} {index:03d}"
        pid = _create_project(outputs, title, now, kind=_campaign_kind(outputs, state))
    proj = outputs / pid
    _init_project(path, proj, state, video, index)

    structured = []
    metas = []
    for sid, c in enumerate(cuts, start=1):
        g = gcuts[sid - 1] if sid - 1 < len(gcuts) else {}
        m = _guide_meta(c, g)
        image = c.get("action_ko") or c.get("image", "")
        if m["background"]:
            image = f"{image} (배경: {m['background']})" if image else f"배경: {m['background']}"
        structured.append(StructuredScene(scene_number=sid, title=c.get("role") or f"컷 {sid}", duration=float(c.get("seconds") or 3.0),
                                          narration=m["narration"], character_action=image,
                                          camera_action=c.get("camera_ko") or c.get("motion", "")))
        metas.append(m)
    script = format_structured_script(structured)
    title = str(video.get("title") or video.get("thumbnail_text") or "").replace(" / ", " ").strip()
    write_final_script_state(proj, build_final_script_state(f"shopping_plan_{index:03d}", "", script, title))
    (proj / SHOP_SCRIPT_META).write_text(json.dumps({"campaign_id": path.name, "index": index, "format": video.get("format", ""), "scenes": metas},
                                                    ensure_ascii=False, indent=2), encoding="utf-8")
    project = read_project(outputs, pid)
    project.generated_files["final_script"] = FINAL_SCRIPT_FILE
    project.generated_files["final_script_state"] = FINAL_SCRIPT_STATE_FILE
    save_project(outputs, project)

    info = {"project_id": pid, "at": now_iso(), "scenes": len(structured), "mode": "script"}

    def fn(st: dict) -> None:
        st["results"].setdefault(str(index), {})["studio"] = info
        if not st.get("project_id"):
            st["project_id"] = pid

    update_state(path, fn)
    return info


def attach_shop_meta(proj: Path) -> int:
    """[씬 일괄 적용하기] 뒤: 기획에서 온 씬에 원본 대표 장면·컷 영상·원문/번역·배경·강조 문구·참고 이미지를 붙임.
    나레이션이 같은 씬끼리 먼저 짝짓고, 없으면 순서대로. 이미 있는 값·파일은 건드리지 않음. 반환 = 붙인 씬 수."""
    from app.production import service as svc

    meta_f = proj / SHOP_SCRIPT_META
    scenes_f = proj / svc.VIDEO_SCENES_FILENAME
    if not meta_f.exists() or not scenes_f.exists():
        return 0
    meta = json.loads(meta_f.read_text(encoding="utf-8"))
    from app.shopping.campaigns import SHOPPING_DIR_NAME

    camp = proj.parent / SHOPPING_DIR_NAME / str(meta.get("campaign_id") or "")
    metas: list[dict] = list(meta.get("scenes") or [])
    scenes = json.loads(scenes_f.read_text(encoding="utf-8"))
    scenes_dir = proj / svc.SCENES_DIR_NAME
    used: set[int] = set()
    done = 0
    for pos, sc in enumerate(scenes):
        narr = str(sc.get("narration") or "").strip()
        k = next((i for i, m in enumerate(metas) if i not in used and narr and m.get("narration") == narr), None)
        if k is None and pos < len(metas) and pos not in used:
            k = pos
        if k is None:
            continue
        used.add(k)
        m = metas[k]
        sid = int(sc.get("scene_id", pos + 1))
        sc["use_protagonist"] = False  # 쇼핑: 상품이 주인공
        if not sc.get("guide_text"):
            sc["guide_text"] = m.get("guide_text")
        if not sc.get("background") and m.get("background"):
            sc["background"] = m["background"]
        if not sc.get("emphasis") and m.get("emphasis"):
            sc["emphasis"] = m["emphasis"]
        sc.setdefault("merge_ambient", False)
        frame = camp / m["frame"] if m.get("frame") else None
        if frame and frame.exists():
            gj = scenes_dir / f"scene_{sid:02d}_guide.jpg"
            if not gj.exists():
                shutil.copy2(frame, gj)
            if not (scenes_dir / f"scene_{sid:02d}_ref.png").exists() and _to_png(frame, scenes_dir / f"scene_{sid:02d}_ref.png"):
                sc.update({"ref_role": "composition", "ref_source": "guide"})
        clip = camp / m["clip"] if m.get("clip") else None
        if clip and clip.exists() and not (scenes_dir / f"scene_{sid:02d}_guide.mp4").exists():
            shutil.copy2(clip, scenes_dir / f"scene_{sid:02d}_guide.mp4")
        done += 1
    scenes_f.write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    return done


def _write_scenes(proj: Path, scenes: list[dict]) -> None:
    from app.production import service as svc
    from app.scripts.structured import StructuredScene, format_structured_script

    (proj / svc.VIDEO_SCENES_FILENAME).write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    # 최종 대본(씬 구조) = 씬 카드와 같게 (말 없는 컷도 씬으로 남도록 이미지·영상 지문 포함)
    script = format_structured_script([
        StructuredScene(scene_number=s["scene_id"], title=s["title"], duration=float(s["video_duration"]), narration=s["narration"],
                        character_action=s["character_action"], camera_action=s["camera_action"])
        for s in scenes
    ])
    (proj / "final_script.md").write_text(script + "\n", encoding="utf-8")


def _emph_pos(where: str) -> str:
    w = str(where or "").lower()
    if any(k in w for k in ("top", "upper", "위", "상단")):
        return "top"
    if any(k in w for k in ("bottom", "lower", "아래", "하단")):
        return "bottom"
    return "middle"


def _to_png(src: Path, dest: Path) -> bool:
    import subprocess

    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-frames:v", "1", str(dest)], capture_output=True)
    return res.returncode == 0 and dest.exists()


def export_plan_to_project(path: Path, outputs: Path, index: int, settings=None, now: datetime | None = None, make_voices: bool = True) -> dict:
    """🧬 기획(컷별) → short_auto 프로젝트, 영상 만들기 '전에'.

    씬마다: 나레이션 · 🖼️ 제품 행동 · 🎥 카메라 · 배경 · 참고 이미지(원본 대표 장면, 바꿀 수 있음) · 원본 화면 자막(참고)
    · 시작 이미지/영상 지문(영어) · 길이 = 원본 컷 길이 (나레이션이 길면 나레이션에 맞춰 늘어남).
    make_voices: 나레이션 음성을 미리 만들어서 씬 길이를 정해 둠 (나레이션 먼저 → 클립 길이 자동)."""
    from app.shopping.guide import read_analysis

    state = read_state(path)
    plan = read_plan(path) or {"videos": []}
    video = next((v for v in plan.get("videos", []) if int(v["index"]) == index), None)
    if video is None:
        raise ValueError(f"{index}번 영상이 기획에 없어요")
    cuts = video.get("cuts") or []
    if not cuts:
        raise ValueError("이 편은 컷 구성이 없어요. ② 가이드 분석(컷 나누기) 후 ⑤ 🧬 복제형으로 기획을 다시 만들어 주세요.")
    gcuts = [c for c in ((read_analysis(path) or {}).get("cuts") or []) if isinstance(c, dict)]
    pid, proj, scenes_dir = _setup_project(path, outputs, state, video, index, now)

    scenes: list[dict] = []
    t = 0.0
    for sid, c in enumerate(cuts, start=1):
        g = gcuts[sid - 1] if sid - 1 < len(gcuts) else {}
        secs = float(c.get("seconds") or 3.0)
        sc = {
            "scene_id": sid,
            "title": c.get("role") or f"컷 {sid}",
            "target_duration": round(secs, 3),
            "video_duration": round(secs, 3),  # 원본 컷 길이 (나레이션이 더 길면 그만큼 늘어남)
            "start": round(t, 3),
            "end": round(t + secs, 3),
            "duration_frames": max(24, int(round(secs * 24))),
            "narration": (c.get("line") or "").strip(),
            "character_action": c.get("action_ko") or c.get("image", ""),  # 🖼️ 주인공(제품) 행동
            "camera_action": c.get("camera_ko") or c.get("motion", ""),  # 🎥 카메라
            "start_image_prompt": c.get("image", ""),
            "video_prompt": c.get("motion", ""),
            "continuity": {"camera": "9:16 vertical portrait framing", "subject_state": "", "lighting": "", "handoff_description": f"Scene {sid}",
                           "prev_final_frame_url": None},
            "is_locked": False,
            "video_model": "kling_o3_flf",
            "merge_ambient": False,  # 🌊 원래 소리는 기본 뺌 (씬 카드에서 켬)
            "use_protagonist": False,  # 쇼핑: 주인공 캐릭터 대신 상품이 주인공
            "background": c.get("background_ko", ""),
            "guide_text": {
                "screen": g.get("screen", ""), "camera": g.get("camera", ""), "action": g.get("action", ""), "role": g.get("role", ""),
                "speech": g.get("speech", ""), "onscreen": g.get("onscreen_text", ""), "position": g.get("text_position", ""),
                "ours": c.get("screen_text", ""), "t0": g.get("t0"), "t1": g.get("t1"),
                # 참고용 원문 · 🇰🇷 번역 (결과물에 그대로 쓰지 않음)
                "speech_original": g.get("speech_original", ""), "speech_ko": g.get("speech_ko", ""),
                "onscreen_original": g.get("onscreen_original", ""), "onscreen_ko": g.get("onscreen_ko", ""),
                "has_text": bool(g.get("has_text") or g.get("onscreen_original") or g.get("onscreen_text")),
            },
            "skip": False,
        }
        ours = str(c.get("screen_text") or "").strip()
        if ours:  # ✨ 원본에 화면 자막이 있던 컷 → 우리 강조 문구를 같은 위치에 (씬 카드에서 고칠 수 있음)
            sc["emphasis"] = {"text": ours, "pos": _emph_pos(g.get("text_position", "")), "color": "#ffe14d", "size": 84}
        frame = path / g["frame"] if g.get("frame") else None
        if frame and frame.exists():
            shutil.copy2(frame, scenes_dir / f"scene_{sid:02d}_guide.jpg")  # 원본 대표 장면 (참고용, 결과물엔 안 들어감)
            if _to_png(frame, scenes_dir / f"scene_{sid:02d}_ref.png"):
                sc.update({"ref_role": "composition", "ref_source": "guide"})
        clip = path / g["clip"] if g.get("clip") else None
        if clip and clip.exists():
            shutil.copy2(clip, scenes_dir / f"scene_{sid:02d}_guide.mp4")  # ▶ 원본 컷 영상 조각 (참고용)
        scenes.append(sc)
        t += secs
    _write_scenes(proj, scenes)

    voices = 0
    if make_voices and settings is not None:
        from app.production.structured_scenes import generate_scene_voice, rebuild_audio_timeline

        for sc in scenes:
            if sc["narration"]:
                try:
                    generate_scene_voice(proj, sc["scene_id"], settings)
                    voices += 1
                except Exception as exc:  # noqa: BLE001 — 음성은 프로젝트에서 다시 만들 수 있음
                    print(f"[shopping→project] 씬 {sc['scene_id']} 음성 생략: {exc}")
        if voices:
            try:
                rebuild_audio_timeline(proj)
            except Exception as exc:  # noqa: BLE001
                print(f"[shopping→project] 타임라인 생략: {exc}")

    info = {"project_id": pid, "at": now_iso(), "scenes": len(scenes), "mode": "plan", "voices": voices}

    def fn(st: dict) -> None:
        st["results"].setdefault(str(index), {})["studio"] = info

    update_state(path, fn)
    return info


def export_to_project(path: Path, outputs: Path, index: int, now: datetime | None = None) -> dict:
    from app.production.project_settings import voice_signature
    from app.production.structured_scenes import rebuild_audio_timeline, voice_path
    from app.shopping.finishing import probe

    state = read_state(path)
    plan = read_plan(path) or {"videos": []}
    video = next((v for v in plan.get("videos", []) if int(v["index"]) == index), None)
    if video is None:
        raise ValueError(f"{index}번 영상이 기획에 없어요")
    items = _scene_items(path, index, video)

    pid, proj, scenes_dir = _setup_project(path, outputs, state, video, index, now)

    scenes: list[dict] = []
    t = 0.0
    for sid, it in enumerate(items, start=1):
        shutil.copy2(it["video"], scenes_dir / f"scene_{sid:02d}_video.mp4")
        if it["start"].exists():
            shutil.copy2(it["start"], scenes_dir / f"scene_{sid:02d}_start.png")
        vid_len = probe(it["video"])[0] or it["seconds"]
        sc = {
            "scene_id": sid,
            "title": it["title"],
            "target_duration": round(vid_len, 3),
            "video_duration": round(vid_len, 3),
            "start": round(t, 3),
            "end": round(t + vid_len, 3),
            "duration_frames": max(24, int(round(vid_len * 24))),
            "narration": it["narration"],
            "character_action": it["image"],  # 🖼️ 이미지용
            "camera_action": it["motion"],  # 🎥 영상용
            "start_image_prompt": it["image"],
            "video_prompt": it["motion"],
            "continuity": {"camera": "9:16 vertical portrait framing", "subject_state": "", "lighting": "", "handoff_description": f"Scene {sid}",
                           "prev_final_frame_url": None},
            "is_locked": False,
            "video_model": "kling_o3_flf",
            "merge_ambient": False,  # 🌊 원래 소리는 기본 뺌 (씬 카드에서 켬)
        }
        if it["narration"] and it["voice"].exists():
            shutil.copy2(it["voice"], voice_path(proj, sid))
            sc["voice_text"] = it["narration"]
            sc["voice_sig"] = voice_signature(proj, scene=sc)  # 같은 설정으로 만든 음성 → 다시 만들 필요 없음
        scenes.append(sc)
        t += vid_len
    _write_scenes(proj, scenes)
    if any(voice_path(proj, s["scene_id"]).exists() for s in scenes):
        rebuild_audio_timeline(proj)  # 나레이션 타임라인·자막 데이터

    info = {"project_id": pid, "at": now_iso(), "scenes": len(scenes), "mode": "clips"}

    def fn(st: dict) -> None:
        st["results"].setdefault(str(index), {})["studio"] = info

    update_state(path, fn)
    return info
