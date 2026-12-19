"""🎨 힉스필드 크레딧 사용량: 설치된 higgsfield CLI로 잔액·거래내역을 읽음 (크레딧 안 씀). 10분마다 갱신해 운영/힉스필드.json 에 저장 → 대시보드."""
import json, shutil, subprocess, time
from collections import defaultdict
from pathlib import Path


def _hf(*args: str) -> dict:
    exe = shutil.which("higgsfield") or shutil.which("higgsfield.cmd")
    if not exe: raise RuntimeError("higgsfield CLI가 없어요")
    p = subprocess.run([exe, *args, "--json"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if p.returncode: raise RuntimeError((p.stderr or p.stdout).strip()[-200:])
    return json.loads(p.stdout)


def collect(root: Path) -> dict:
    st = _hf("account", "status")
    tx, cur = [], ""  # 구독 지급(grant)이 나올 때까지 100개씩 넘겨 읽음 (MCP로 많이 쓴 날도 이번 달 사용이 빠지지 않게)
    for _ in range(20):
        page = _hf("account", "transactions", "--size", "100", *(["--cursor", cur] if cur else []))
        tx += page.get("items", []); cur = page.get("cursor") or ""
        if not cur or not page.get("items") or any(t["action"] == "grant" for t in page["items"]): break
    since = next((t["created_at"] for t in tx if t["action"] == "grant"), "")  # 마지막 구독 크레딧 지급 = 이번 달 시작
    spent = [t for t in tx if t["action"] == "spend" and t["created_at"] >= since]
    from datetime import datetime, timedelta, timezone
    kst = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=9))).date().isoformat()
    today = round(sum(-t["credits"] for t in spent if kst(t["created_at"]) == time.strftime("%Y-%m-%d")), 1)
    by_model: dict = defaultdict(float)
    for t in spent: by_model[t["display_name"]] += -t["credits"]
    projects = []  # 쇼츠오토 프로젝트별 기록 (outputs/<프로젝트>/credit_usage.json)
    for f in (root / "outputs").glob("*/credit_usage.json"):
        rows = [r for r in json.loads(f.read_text("utf-8")) if r.get("at", "") >= since[:19]]
        if rows: projects.append({"name": f.parent.name, "count": len(rows), "credits": sum(r.get("credits") or 0 for r in rows)})
    return {"plan": st.get("subscription_plan_type", ""), "left": st.get("credits", 0), "since": since[:10],
            "used": round(sum(by_model.values()), 1), "today": today, "by_model": sorted(([k, round(v, 1)] for k, v in by_model.items()), key=lambda x: -x[1])[:8],
            "projects": sorted(projects, key=lambda x: -x["count"])[:8], "checked": time.strftime("%m-%d %H:%M")}


def cached(root: Path) -> dict | None:
    """10분 넘었으면 새로 읽고, 실패하면 마지막 값."""
    f = root / "운영" / "힉스필드.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 600:
        try: f.write_text(json.dumps(collect(root), ensure_ascii=False), "utf-8")
        except Exception as e: print("힉스필드 사용량 실패:", e)
    return json.loads(f.read_text("utf-8")) if f.exists() else None
