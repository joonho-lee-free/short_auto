import json
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from app.production.case_template import init_spec, resolve
from app.projects.models import PROJECT_KINDS, Project, StepName, StepState, default_step_statuses, utc_now_iso

SHOP_LINK_FILENAME = "shopping_link.json"  # 쇼핑 쇼츠에서 넘어온 프로젝트 표시 (분류 정보가 없던 예전 프로젝트 구분용)


# 프로젝트 폴더 이름 = YYMMDD_HHMM 또는 YYMMDD_HHMM_프로젝트명 (outputs 폴더에서 이름으로 알아보기 쉽게)
PROJECT_ID_RE = re.compile(r"^(\d{6}_\d{4})(?:_([\w\-]{1,40}))?$")
TIMESTAMP_RE = re.compile(r"^\d{6}_\d{4}$")
FOLDER_NAME_MAX = 40


def _validate_timestamp(value: str) -> str:
    if not TIMESTAMP_RE.fullmatch(value or ""):
        raise ValueError("project_id must match YYMMDD_HHMM")
    try:
        datetime.strptime(value, "%y%m%d_%H%M")
    except ValueError as exc:
        raise ValueError("project_id must be a valid YYMMDD_HHMM timestamp") from exc
    return value


def _validate_project_id(project_id: str) -> str:
    m = PROJECT_ID_RE.fullmatch(project_id or "")
    if not m:
        raise ValueError("project_id must match YYMMDD_HHMM or YYMMDD_HHMM_<name>")
    _validate_timestamp(m.group(1))
    return project_id


def project_timestamp(project_id: str) -> str:
    """폴더 이름 앞의 YYMMDD_HHMM 부분."""
    return project_id[:11]


def folder_slug(project_title: str) -> str:
    """프로젝트명을 폴더 이름에 쓸 수 있게: 한글·영문·숫자·-·_ 만 남기고 나머지(공백·기호)는 _ 로."""
    slug = re.sub(r"[^\w\-]+", "_", (project_title or "").strip(), flags=re.UNICODE)
    slug = re.sub(r"_+", "_", slug).strip("_-")
    if slug.lower() == "untitled":
        return ""
    return slug[:FOLDER_NAME_MAX].rstrip("_-")


def project_id_for(timestamp: str, project_title: str) -> str:
    slug = folder_slug(project_title)
    return f"{timestamp}_{slug}" if slug else timestamp


def _ensure_contained(base_dir: Path, path: Path) -> Path:
    resolved_base = base_dir.resolve()
    resolved_path = path.resolve()
    try:
        resolved_path.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError("project path must stay under outputs_dir") from exc
    return resolved_path


def _project_path(outputs_dir: Path, project_id: str) -> Path:
    valid_project_id = _validate_project_id(project_id)
    return _ensure_contained(outputs_dir, outputs_dir / valid_project_id)


def _project_json_path(outputs_dir: Path, project_id: str) -> Path:
    return _project_path(outputs_dir, project_id) / "project.json"


def _display_name(project_id: str, project_title: str) -> str:
    yymmdd = project_id.split("_")[0]
    clean_title = project_title.strip() or "untitled"
    return f"{yymmdd}_{clean_title}"


def _write_project(outputs_dir: Path, project: Project, create_missing: bool) -> None:
    folder = _project_path(outputs_dir, project.project_id)
    path = folder / "project.json"
    if create_missing:
        folder.mkdir(parents=True, exist_ok=False)
    elif not folder.is_dir() or not path.is_file():
        raise FileNotFoundError(f"Project does not exist: {project.project_id}")
    payload = json.dumps(project.model_dump(), ensure_ascii=False, indent=2)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=folder,
            prefix=".project.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(payload)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def save_project(outputs_dir: Path, project: Project) -> None:
    _write_project(outputs_dir, project, create_missing=False)


def _load_project(path: Path) -> Project:
    """project.json 읽기. 분류(kind)가 없던 예전 프로젝트는 쇼핑에서 넘어온 흔적이 있으면 shop, 아니면 auto."""
    data = json.loads(path.read_text(encoding="utf-8"))
    link = path.parent / SHOP_LINK_FILENAME
    if not data.get("kind"):
        data["kind"] = "shop" if link.exists() else "auto"
    elif data.get("kind") not in PROJECT_KINDS:  # 없어진 분류(예전 manual 수동) → 자동
        data["kind"] = "auto"
    if link.exists():
        try:
            data["campaign_id"] = json.loads(link.read_text(encoding="utf-8")).get("campaign_id")
        except (OSError, ValueError):
            pass
    return Project.model_validate(data)


CHANNELS_DIR = Path(__file__).resolve().parents[4] / "assets" / "channels"


def list_channel_presets() -> list[str]:
    """📺 프리셋이 있는 채널 (assets/channels/<채널>/preset 폴더)."""
    return sorted(p.parent.name for p in CHANNELS_DIR.glob("*/preset") if p.is_dir())


def create_project(outputs_dir: Path, project_title: str, now: str, kind: str = "auto", channel: str = "", case_template: str = "") -> Project:
    ts = _validate_timestamp(now)
    # 같은 분(YYMMDD_HHMM)에 만든 프로젝트가 이미 있으면 다음 분으로 (라우터가 다시 시도)
    if outputs_dir.exists() and any(
        child.is_dir() and (child.name == ts or child.name.startswith(ts + "_")) for child in outputs_dir.iterdir()
    ):
        raise FileExistsError(f"Project timestamp already used: {ts}")
    project_id = _validate_project_id(project_id_for(ts, project_title))
    timestamp = utc_now_iso()
    project = Project(
        project_id=project_id,
        project_title=project_title.strip() or "untitled",
        display_name=_display_name(project_id, project_title),
        kind=kind if kind in PROJECT_KINDS else "auto",
        created_at=timestamp,
        updated_at=timestamp,
        step_statuses=default_step_statuses(),
        channel=channel if channel in list_channel_presets() else None,
    )
    if case_template:  # 번호(09·9번)·이름(04_숏_가게소개)·종류(shop_intro) 모두 받음 → 없거나 자동 틀이 없으면 400
        t = resolve(case_template)
        case_template = t["engine"]
        project.settings_snapshot = {"case_template": case_template, "case_template_name": f"{t['code']} {t['title']}"}
    _write_project(outputs_dir, project, create_missing=True)
    if case_template:  # 🧩 제작사례 템플릿으로 시작: case/spec.json + case/src/ 준비
        init_spec(_project_path(outputs_dir, project_id), case_template)
    if project.channel:  # 채널 편집 기본틀(제작·합치기 설정, finish.json)을 그대로 복사 → 누가 만들어도 같은 결과
        for f in (CHANNELS_DIR / project.channel / "preset").iterdir():
            shutil.copy2(f, _project_path(outputs_dir, project_id) / f.name)
    return project


def read_project(outputs_dir: Path, project_id: str) -> Project:
    return _load_project(_project_json_path(outputs_dir, project_id))


def list_projects(outputs_dir: Path) -> list[Project]:
    if not outputs_dir.exists():
        return []
    projects: list[Project] = []
    for child in outputs_dir.iterdir():
        project_json = child / "project.json"
        if child.is_dir() and project_json.exists():
            try:
                project = _load_project(project_json)
                _validate_project_id(project.project_id)
                projects.append(project)
            except (ValidationError, ValueError):
                continue
    return sorted(projects, key=lambda project: (project_timestamp(project.project_id), project.project_id), reverse=True)


def update_project_title(outputs_dir: Path, project_id: str, project_title: str) -> Project:
    project = read_project(outputs_dir, project_id)
    project.project_title = project_title.strip() or "untitled"
    project.display_name = _display_name(project.project_id, project.project_title)
    project.updated_at = utc_now_iso()
    _write_project(outputs_dir, project, create_missing=False)
    return project


def update_project_kind(outputs_dir: Path, project_id: str, kind: str) -> Project:
    if kind not in PROJECT_KINDS:
        raise ValueError(f"kind must be one of {', '.join(PROJECT_KINDS)}")
    project = read_project(outputs_dir, project_id)
    project.kind = kind  # type: ignore[assignment]
    project.updated_at = utc_now_iso()
    _write_project(outputs_dir, project, create_missing=False)
    return project


def update_project_step(
    outputs_dir: Path,
    project_id: str,
    step_name: StepName,
    state: StepState,
    message: str,
) -> Project:
    project = read_project(outputs_dir, project_id)
    matching_status = None
    for status in project.step_statuses:
        if status.name == step_name:
            matching_status = status
            break
    if matching_status is None:
        raise ValueError(f"Step status not found: {step_name}")
    project.current_step = step_name
    matching_status.state = state
    matching_status.message = message
    project.updated_at = utc_now_iso()
    save_project(outputs_dir, project)
    return project

def rename_project_folder(outputs_dir: Path, project_id: str) -> tuple[Project, str]:
    """폴더 이름을 지금 프로젝트명에 맞춤 (YYMMDD_HHMM_프로젝트명). (프로젝트, 예전 id)를 돌려줌.

    - 작업(음성·이미지·영상 생성 등)이 돌고 있으면 바꾸지 않음
    - 폴더 안 파일은 모두 상대 경로로 저장되어 있어 이름만 바꾸면 그대로 동작
    """
    project = read_project(outputs_dir, project_id)
    new_id = _validate_project_id(project_id_for(project_timestamp(project_id), project.project_title))
    if new_id == project_id:
        return project, project_id
    running = [j for j in project.job_history if isinstance(j, dict) and j.get("state") == "running"]
    if running:
        raise ValueError("작업이 진행 중이라 폴더 이름을 바꿀 수 없어요. 작업이 끝난 뒤 다시 눌러 주세요.")
    src = _project_path(outputs_dir, project_id)
    dst = _project_path(outputs_dir, new_id)
    if dst.exists():
        raise ValueError(f"같은 이름의 폴더가 이미 있어요: {new_id}")
    try:
        os.rename(src, dst)
    except PermissionError as exc:
        raise ValueError(
            "폴더가 사용 중이라 이름을 바꾸지 못했어요. 탐색기·영상 플레이어 등에서 이 프로젝트 파일을 닫고 다시 눌러 주세요."
        ) from exc
    except OSError as exc:
        raise ValueError(f"폴더 이름을 바꾸지 못했어요: {exc}") from exc
    project.project_id = new_id
    project.updated_at = utc_now_iso()
    try:
        _write_project(outputs_dir, project, create_missing=False)
    except Exception:
        os.rename(dst, src)  # project.json 저장 실패 시 원래 이름으로
        raise
    return project, project_id


def rename_all_project_folders(outputs_dir: Path) -> dict:
    """모든 프로젝트 폴더를 프로젝트명으로 정리."""
    renamed: list[dict] = []
    failed: list[dict] = []
    for project in list_projects(outputs_dir):
        try:
            updated, old = rename_project_folder(outputs_dir, project.project_id)
            if updated.project_id != old:
                renamed.append({"old": old, "new": updated.project_id, "title": updated.project_title})
        except (ValueError, OSError) as exc:
            failed.append({"old": project.project_id, "title": project.project_title, "error": str(exc)})
    return {"renamed": renamed, "failed": failed}


TRASH_DIR_NAME = "_휴지통"


def delete_project(outputs_dir: Path, project_id: str) -> str:
    """🗑️ 프로젝트 삭제: 폴더를 outputs/_휴지통/ 으로 옮김 (실수로 지워도 탐색기에서 되살릴 수 있게). 옮긴 위치를 돌려줌."""
    project = read_project(outputs_dir, project_id)
    running = [j for j in project.job_history if isinstance(j, dict) and j.get("state") == "running"]
    if running:
        raise ValueError("작업이 진행 중인 프로젝트는 삭제할 수 없어요. 작업이 끝난 뒤 다시 눌러 주세요.")
    src = _project_path(outputs_dir, project_id)
    trash = outputs_dir / TRASH_DIR_NAME
    trash.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%y%m%d_%H%M%S")
    dst = trash / f"{project_id}__삭제_{stamp}"
    try:
        os.rename(src, dst)
    except PermissionError as exc:
        raise ValueError(
            "폴더가 사용 중이라 삭제하지 못했어요. 탐색기·영상 플레이어 등에서 이 프로젝트 파일을 닫고 다시 눌러 주세요."
        ) from exc
    except OSError as exc:
        raise ValueError(f"삭제하지 못했어요: {exc}") from exc
    return str(dst)
