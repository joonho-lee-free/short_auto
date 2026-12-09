"""전수조사 엑셀(운영/영업/*전수분류.xlsx) → 운영/영업/부서.json (영업 대상 카드 데이터). 한 번만 돌리면 됨.
실행: uv run --project apps/api --with openpyxl python tools/gonggo/build_sales.py"""
import json, re
from collections import Counter
from pathlib import Path
import openpyxl

root = Path(__file__).resolve().parents[2]
src = next((root / "운영" / "영업").glob("*전수분류.xlsx"))
wb = openpyxl.load_workbook(src, read_only=True)
rows = [r for r in list(wb["전체185건"].iter_rows(values_only=True))[1:] if r[0]]
rows = [r for r in rows if r[11] != "전시·미디어아트 영상" and (r[6] or 0) <= 5.5e7]  # 우리 일이 아닌 전시 영상, 1인 범위 초과는 뺌


def members(name: str) -> list:  # "안전 분야 (구조구급과·자연재난과)" → 괄호 안, "공원도시과·공원여가정책과 (갈맷길)" → 괄호 밖
    m = re.match(r"([^(]+)\(([^)]+)\)", name)
    part = m[2] if m and "과" in m[2] else (m[1] if m else name)
    return [x.strip() for x in part.split("·") if x.strip()]


def card(name, mem, rs, top=None):
    fit = [r for r in rs if r[12] in ("상", "중")]
    firms = Counter(r[7] for r in rs)
    if top: months = sorted({int(x) for x in re.findall(r"(?<!\d)(\d{1,2})(?:~\d{1,2})?월", top[8])} | ({12} if "지금" in top[8] else set()))
    else: months = sorted({(int(r[3]) - 2) % 12 + 1 for r in fit}) if len(fit) >= 3 else []  # 발주 한 달 전 (3건 이상 반복된 부서만)
    return {"name": name, "members": mem, "rank": top[0] if top else 99, "n": len(rs), "total": sum(r[6] or 0 for r in rs),
            "fit": len(fit), "now": sum(1 for r in rs if r[10] == "지금 가능"), "after": sum(1 for r in rs if r[10] == "확인서 후"),
            "order_months": sorted({int(r[3]) for r in rs}), "pitch_months": months,
            "firms": firms.most_common(5), "locked": len(firms) == 1 and len(rs) >= 2,
            "what": top[4] if top else ", ".join(sorted({r[13] for r in rs if r[13]}))[:120],
            "why": top[7] if top else "", "when": top[8] if top else "", "firm_note": top[6] if top else "",
            "contracts": [{"date": str(r[1])[:10], "name": r[5], "amount": r[6], "firm": r[7], "entry": r[10], "fit": r[12]} for r in sorted(rs, key=lambda r: str(r[1]), reverse=True)]}


cards, used = [], set()
for t in list(wb["영업Top10"].iter_rows(values_only=True))[1:]:
    if not t[0]: continue
    mem = members(t[1]); rs = [r for r in rows if r[4] in mem]; used |= set(mem)
    cards.append(card(t[1], mem, rs, t))
for dept in sorted({r[4] for r in rows} - used):
    rs = [r for r in rows if r[4] == dept]
    if any(r[12] in ("상", "중") for r in rs): cards.append(card(dept, [dept], rs))
cards.sort(key=lambda c: (c["rank"], -c["fit"], -c["total"]))
out = root / "운영" / "영업" / "부서.json"
out.write_text(json.dumps({"source": src.name, "cards": cards}, ensure_ascii=False, indent=1), "utf-8")
print(len(cards), "개 부서 →", out)
