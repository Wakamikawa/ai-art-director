from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    description: str = ""
    cover_image_path: str = ""
    archived: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Reference(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    category: str = Field(index=True)  # design | render | content | supplement
    filename: str
    file_path: str
    thumb_path: str = ""
    cropped_path: str = ""
    sha256: str = Field(index=True)
    width: int = 0
    height: int = 0
    note: str = ""
    weight: int = 2  # 1~3
    tags_json: str = "[]"
    crop_box_json: str = ""  # [x, y, w, h] or ""
    suggested_crop_json: str = ""
    collage_panels_json: str = "[]"
    has_watermark: bool = False
    sort_order: int = 0
    analysis_json: str = ""
    analysis_cache_key: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Sketch(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    scene_id: Optional[int] = Field(default=None, foreign_key="scene.id", index=True)
    filename: str
    file_path: str
    thumb_path: str = ""
    overlay_path: str = ""
    lineart_path: str = ""
    sha256: str = Field(index=True)
    width: int = 0
    height: int = 0
    sketch_type: str = "perspective"  # topdown | birdseye | axonometric | perspective
    uses_color_legend: bool = False
    building_map_json: str = "{}"  # {"1": "主祠堂", ...}
    camera_json: str = "{}"
    analysis_json: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class StyleBible(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    version: int = 1
    summary_zh: str = ""
    content_json: str = "{}"
    conflicts_json: str = "[]"
    created_by: str = "ai"  # ai | user | preset | agent
    created_at: datetime = Field(default_factory=utcnow)


class Scene(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    name: str
    prompt_zh: str = ""
    content_notes_zh: str = ""
    building_map_json: str = "{}"
    render_preset: str = "realistic_soft"  # cel_2tone | cel_3tone | painterly | realistic_soft
    aspect_ratio: str = "16:9"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Job(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    scene_id: Optional[int] = Field(default=None, foreign_key="scene.id", index=True)
    job_type: str = "generate"  # analyze_refs | analyze_sketch | generate | edit | review
    engine_mode: str = "agent"  # agent | api | mock
    provider: str = "gemini"
    model: str = ""
    tier: str = "standard_2k"  # draft_1k | standard_2k | final_4k | agent_zero_api
    style_bible_version: int = 0
    brief_json: str = "{}"
    params_json: str = "{}"
    status: str = Field(default="queued", index=True)
    # queued | running | awaiting_agent | reviewing | succeeded | failed | cancelled
    progress: int = 0
    status_message: str = ""
    error_message: str = ""
    cost_estimate: float = 0.0
    cost_actual: float = 0.0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ImageRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    scene_id: Optional[int] = Field(default=None, foreign_key="scene.id", index=True)
    job_id: int = Field(foreign_key="job.id", index=True)
    parent_id: Optional[int] = Field(default=None, foreign_key="imagerecord.id", index=True)
    file_path: str
    thumb_path: str = ""
    width: int = 0
    height: int = 0
    variant_label: str = "变体 1"
    round_num: int = 1
    prompt_used: str = ""
    render_preset: str = "realistic_soft"
    selected: bool = False
    rating: int = 0  # 0~5
    meta_json: str = "{}"
    created_at: datetime = Field(default_factory=utcnow)


class Review(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    image_id: int = Field(foreign_key="imagerecord.id", index=True)
    reviewer: str = "ai"  # ai | agent | user
    model_used: str = ""
    overall: float = 0.0
    scores_json: str = "{}"
    issues_json: str = "[]"
    edit_plan_json: str = "{}"
    comment_zh: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class CostLedger(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: Optional[int] = Field(default=None, foreign_key="job.id", index=True)
    provider: str
    model: str
    operation: str  # analyze | generate | edit | review
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: datetime = Field(default_factory=utcnow, index=True)


class AppSetting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value_json: str = "{}"
    updated_at: datetime = Field(default_factory=utcnow)
