from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field


StepName = Literal["Reference", "STT", "Analysis", "Candidates", "Script", "Production", "Render"]
StepState = Literal["waiting", "running", "succeeded", "failed"]
# 프로젝트 대분류: auto = ⚡ 자동 워크플로우, template = 🧩 쇼츠 템플릿(Higgsfield Marketing Studio), shop = 🛍️ 쇼핑 쇼츠,
# sample = 🏆 제작사례(미팅·영업용 완성 영상 보관, 발행 일정에 안 들어감)
# (예전 manual = 🎬 수동 스튜디오는 없어짐 — 예전 수동 프로젝트는 자동으로 열림)
ProjectKind = Literal["auto", "template", "shop", "sample"]
PROJECT_KINDS: tuple[str, ...] = ("auto", "template", "shop", "sample")
CAMPAIGN_KINDS: tuple[str, ...] = ("shop", "template")  # ① 리서치 ~ ⑤ 기획(쇼핑 캠페인)을 같이 쓰는 분류


WORKFLOW_STEPS: list[StepName] = [
    "Reference",
    "STT",
    "Analysis",
    "Candidates",
    "Script",
    "Production",
    "Render",
]


class StepStatus(BaseModel):
    name: StepName
    state: StepState = "waiting"
    message: str = ""


class Project(BaseModel):
    project_id: str
    project_title: str
    display_name: str
    kind: ProjectKind = "auto"
    campaign_id: Optional[str] = None
    channel: Optional[str] = None  # 📺 채널 프리셋 (assets/channels/<채널>/preset 을 만들 때 복사)  # 🛍️ 쇼츠: 연결된 쇼핑 캠페인 (shopping_link.json)
    created_at: str
    updated_at: str
    current_step: StepName = "Reference"
    step_statuses: list[StepStatus] = Field(default_factory=list)
    selected_reference_path: Optional[str] = None
    selected_candidate_id: Optional[str] = None
    settings_snapshot: dict = Field(default_factory=dict)
    job_history: list[dict] = Field(default_factory=list)
    generated_files: dict[str, str] = Field(default_factory=dict)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_step_statuses() -> list[StepStatus]:
    return [
        StepStatus(name=step, state="running" if step == "Reference" else "waiting")
        for step in WORKFLOW_STEPS
    ]
