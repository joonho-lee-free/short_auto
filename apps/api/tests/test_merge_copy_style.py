import json
from pathlib import Path

from app.production import merge_compose as mc


def _proj(root: Path, name: str) -> Path:
    p = root / name
    p.mkdir()
    (p / "project.json").write_text("{}", encoding="utf-8")
    return p


def test_copy_style_keeps_order(tmp_path: Path):
    src = _proj(tmp_path, "src")
    dst = _proj(tmp_path, "dst")
    s = mc.normalize_settings(None)
    s["title"]["enabled"] = True
    s["title"]["lines"][0]["text"] = "원래 프로젝트 제목"
    s["transition"] = {"type": "flash", "seconds": 0.5}
    mc.settings_path(src).write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    d = mc.normalize_settings(None)
    d["excluded"] = ["x|y"]
    mc.settings_path(dst).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    assert mc.copy_style_from(dst, src)
    out = mc.read_settings(dst)
    assert out["title"]["lines"][0]["text"] == "원래 프로젝트 제목" and out["transition"]["type"] == "flash"
    assert out["excluded"] == ["x|y"]
    assert not mc.copy_style_from(dst, _proj(tmp_path, "empty"))
