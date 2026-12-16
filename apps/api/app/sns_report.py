"""📊 성과 보고서 — 매일(어제 ↔ 그제·7일 평균), 주간(지난주 ↔ 그 전주, 월요일), 월간(지난달 ↔ 그 전달, 1일). 2026-12-15 대표 지시.
차트 HTML → Edge로 PNG(영업 제안서에 바로 붙이기) → 운영/성과리포트/{일간,주간,월간}/{key}.html·png·json 저장.
08시 넘으면 텔레그램에 차트 사진, 클라우드(대시보드 📊 성과 보고서, 카톡 링크)에도 올림 — deliver()는 push_loop가 부름."""
import base64, json, subprocess, tempfile, time, urllib.request, uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from dotenv import dotenv_values
from PIL import Image, ImageChops

from app.channels import YOUTUBE, graph, meta_pages
from app.core.claude_cli import ask
from app.sns_daily import KST, _chans, _try

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
DIR = {"daily": "일간", "weekly": "주간", "monthly": "월간"}
COLOR = {"yt": "#ff0033", "fb": "#1877f2", "ig": "#e1306c"}
BG = "#0f172a"
n = lambda v: "-" if v is None else f"{v:,}"


def _out(root: Path) -> Path: return root / "운영" / "성과리포트"


def _chs(root: Path) -> list:
    """[(키, 이름, 플랫폼)] — 발행 칸에서 숨긴 계정은 뺌."""
    from app.publish import HIDDEN
    out = [("yt:" + h, f"{nm} 유튜브", "yt") for nm, h in YOUTUBE]
    for p in _try(lambda: meta_pages(root), []):
        if p["name"] not in HIDDEN: out.append(("fb:" + p["id"], f"{p['name']} 페북", "fb"))
        if p.get("ig") and p.get("ig_name") not in HIDDEN: out.append(("ig:" + p["ig"], f"{p['ig_name']} 인스타", "ig"))
    return out


def _series(root: Path, h: dict, key: str, days: list) -> list:
    """날짜별 채널 전체 값: 유튜브 = 채널.json 누적 조회 차이, 페북 = 하루 게시물 조회(page_media_view), 인스타 = 하루 도달 (메타에 날짜별로 직접 물음)."""
    if key.startswith("yt:"):
        v = lambda d: h.get(d.isoformat(), {}).get(key, {}).get("조회")
        return [v(d) - v(d - timedelta(days=1)) if v(d) is not None and v(d - timedelta(days=1)) is not None else None for d in days]
    pid = key[3:]; p = next(x for x in meta_pages(root) if pid in (x["id"], x.get("ig")))
    ts = lambda d: int(datetime(d.year, d.month, d.day, tzinfo=KST).timestamp())
    fb = key.startswith("fb:")  # 페북 end_time = 그 다음 날, 인스타 end_time = 그날
    r = graph(pid + "/insights", p["token"], metric="page_media_view" if fb else "reach", period="day", since=ts(days[0] - timedelta(days=1)), until=ts(days[-1] + timedelta(days=2)))["data"]
    m = {date.fromisoformat(v["end_time"][:10]) - timedelta(days=1 if fb else 0): v["value"] for v in (r[0]["values"] if r else [])}
    return [m.get(d) for d in days]


def _fol(h: dict, key: str, d: date) -> int | None:
    x = h.get(d.isoformat(), {}).get(key, {}); return x.get("구독", x.get("팔로워"))


def _avg(xs: list, k: str) -> int | None: v = [x[k] for x in xs if x.get(k) is not None]; return round(sum(v) / len(v)) if v else None
def _keep(x: dict) -> str: return "".join([f' · 3초 유지 {x["keep"]}%' if x.get("keep") is not None else "", f' · 평균 {x["avgs"]}초' if x.get("avgs") is not None else ""])  # 🎬 2026-12-16 대표


def _pct(cur, base) -> float | None: return None if cur is None or not base else (cur - base) / base * 100


# ───────── 숫자 ─────────
def daily_data(root: Path, day: date) -> dict:
    h = _try(lambda: json.loads((root / "운영" / "채널.json").read_text("utf-8"))["history"], {})
    days = [day - timedelta(days=i) for i in range(13, -1, -1)]
    chans, names = [], set()
    for key, name, pl in _chs(root):
        s = _try(lambda: _series(root, h, key, days), [None] * len(days))
        if not any(s): continue
        wk = [v for v in s[-8:-1] if v is not None]
        f0, f1 = _fol(h, key, day - timedelta(days=1)), _fol(h, key, day)
        chans.append({"name": name, "pl": pl, "unit": "하루 도달" if pl == "ig" else "하루 조회", "series": s, "cur": s[-1], "prev": s[-2], "avg7": round(sum(wk) / len(wk)) if wk else None,
                      "fol": f1, "fol_d": f1 - f0 if f0 is not None and f1 is not None else None})
        names.add(name)
    sd = _try(lambda: json.loads((root / "운영" / "sns_daily.json").read_text("utf-8")), {})
    posts = [{"ch": c["name"], **p} for c in sd.get("channels", []) if sd.get("date") == day.isoformat() and c["name"] in names for p in c["posts"]]
    return {"kind": "daily", "key": day.isoformat(), "title": f"{day.month}월 {day.day}일 일간 성과", "sub": "어제 하루 ↔ 그제 · 최근 7일 평균",
            "days": [d.isoformat()[5:] for d in days], "chans": chans, "posts": sorted(posts, key=lambda x: -x["views"])[:8]}


def _agg(root: Path, s: datetime, u: datetime, keys: set) -> tuple:
    """기간에 올린 글: 채널별 {글 수, 조회, ♥, 💬} + 형식별 조회 목록 + 전체 글."""
    per, kinds, posts = {}, {}, []
    for name, key, get in _chans(root, s, u):
        if key not in keys: continue
        xs = _try(get, []); pl = key[:2]
        per[name] = {"pl": pl, "cnt": len(xs), "v": sum(x["views"] for x in xs), "r": sum(x["reactions"] for x in xs), "c": sum(x["comments"] for x in xs), "keep": _avg(xs, "keep"), "avgs": _avg(xs, "avgs")}
        for x in xs: kinds.setdefault(f"{name.rsplit(' ', 1)[-1]} {x['kind']}", []).append(x["views"]); posts.append({"ch": name, **x})
    return per, kinds, posts


def period_data(root: Path, kind: str, s: date, u: date, ps: date, key: str, title: str, sub: str, top: int) -> dict:
    """주간·월간: [s, u) 기간을 [ps, s) 기간과 비교. 조회는 글 기준(그 기간에 올린 글이 지금까지 받은 조회)."""
    t = lambda d: datetime(d.year, d.month, d.day, tzinfo=KST)
    keys = {k for k, _, _ in _chs(root)}
    cur, ck, cp = _agg(root, t(s), t(u), keys); prev, pk, _ = _agg(root, t(ps), t(s), keys)
    chans = [{"name": nm, "pl": c["pl"], **{k: c[k] for k in ("cnt", "v", "r", "c", "keep", "avgs")}, "pkeep": (prev.get(nm) or {}).get("keep"), "pv": (prev.get(nm) or {}).get("v"), "pcnt": (prev.get(nm) or {}).get("cnt"),
              "avg": c["v"] // c["cnt"] if c["cnt"] else 0, "pavg": (prev[nm]["v"] // prev[nm]["cnt"]) if prev.get(nm, {}).get("cnt") else None}
             for nm, c in cur.items() if c["cnt"] or prev.get(nm, {}).get("cnt")]
    kinds = sorted(({"k": k, "avg": sum(v) // len(v), "cnt": len(v), "pavg": sum(pk[k]) // len(pk[k]) if pk.get(k) else None} for k, v in ck.items()), key=lambda x: -x["avg"])
    return {"kind": kind, "key": key, "title": title, "sub": sub, "chans": chans, "kinds": kinds[:8], "posts": sorted(cp, key=lambda x: -x["views"])[:top]}


# ───────── 🧠 CEO 판단 (2026-12-15 대표: 잘된 점·잘못된 점·개선 방향, 목표에서 역산·비판 모드) ─────────
GOAL_DOCS = ["작업내용/20261210_01_월1000만_역산_단계계획.md", "운영/부산아입니꺼_페북_살리기_전략.md", "운영/성과리포트/2026-12_결과보고서_중간.md"]


def review(root: Path, d: dict) -> dict:
    """서버 PC Claude가 목표 문서를 읽고 이 보고서 숫자를 냉정하게 판단 → {score, verdict, good, bad, next}. 실패하면 {}."""
    past = [json.loads(f.read_text("utf-8")).get("summary", "") for f in sorted((_out(root) / DIR[d["kind"]]).glob("*.json"))[-4:] if f.stem != d["key"]]
    prompt = (f"너는 이 회사의 CEO·COO다. 최종 목표는 '페북·인스타·유튜브 채널이 살아나서, 그 채널을 보고 고객(부산 관공서·상인회·가게)이 들어오는 것' → 월 순수익 1,000만이다.\n"
              f"먼저 이 파일들을 읽고 지금 단계·기준값·전략을 확인해: {', '.join(GOAL_DOCS)}\n"
              f"그다음 아래 {d['title']} 데이터를 목표에서 거꾸로 따져서(역설계) 냉정하게 평가해. 비판 모드: 칭찬 위주 금지, 모든 항목에 숫자 근거, 데이터에 없는 건 지어내지 말 것.\n"
              "채널 규칙(운영/쇼츠_기본규칙.md)을 지키는 행동만 제안: 댓글·번호 남기기 유도 금지(메타 불이익), 가짜 참여 금지, 발행은 대표 승인 뒤.\n"
              "판단 기준: ① 채널 성장(팔로워·구독·도달) ② 영업 대상 눈에 띄기(공공·상인회·가게 주제 글 성과) ③ 문의로 이어질 신호(댓글·공유·저장) ④ 결과보고서 기준값 대비.\n"
              'JSON 한 개만 출력: {"score": 0~100 (이 기간이 목표에 얼마나 다가갔나), "verdict": "한 줄 판정(40자 이내)", '
              '"good": ["잘된 점, 최대 3개"], "bad": ["잘못된 점, 최대 3개"], "next": ["다음 기간에 바꿀 구체 행동, 최대 3개"]} — 모든 항목은 숫자 넣은 한 문장, 60자 안팎\n\n'
              f"[이번 데이터]\n{json.dumps({k: v for k, v in d.items() if k != 'days'}, ensure_ascii=False)}\n\n[지난 같은 보고서 요약]\n" + "\n---\n".join(past))
    t = ask(root, prompt, tools="Read", timeout=600)
    r = json.loads(t[t.find("{"):t.rfind("}") + 1]) if "{" in t else {}
    return {k: r[k] for k in ("score", "verdict", "good", "bad", "next") if k in r}


# ───────── 차트 HTML ─────────
CSS = f"""*{{box-sizing:border-box;margin:0}}body{{background:{BG};font-family:'Malgun Gothic',sans-serif;color:#e2e8f0;width:1080px;padding:36px}}
.hd{{background:linear-gradient(120deg,#7c3aed,#2563eb 55%,#06b6d4);border-radius:24px;padding:30px 34px;margin-bottom:22px}}
.hd h1{{font-size:44px;font-weight:800;color:#fff}}.hd p{{font-size:20px;color:#e0e7ff;margin-top:8px}}
.sec{{background:#1e293b;border-radius:20px;padding:24px 26px;margin-bottom:18px}}.sec h2{{font-size:24px;margin-bottom:16px;color:#f8fafc}}
.cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}.card{{background:#0f172a;border-radius:16px;padding:18px;border-top:6px solid}}
.card .nm{{font-size:17px;color:#94a3b8}}.card .big{{font-size:40px;font-weight:800;margin:6px 0;color:#fff}}.card .sm{{font-size:15px;color:#94a3b8;margin-top:4px}}
.up{{color:#22c55e;font-weight:700}}.dn{{color:#f43f5e;font-weight:700}}.na{{color:#64748b}}
.row{{display:grid;grid-template-columns:300px 1fr 120px;align-items:center;gap:12px;margin:9px 0;font-size:17px}}
.bar{{height:22px;border-radius:11px;background:linear-gradient(90deg,#f59e0b,#ef4444)}}.pbar{{height:8px;border-radius:4px;background:#475569;margin-top:4px}}
.rv{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}.rv div{{background:#0f172a;border-radius:14px;padding:16px;font-size:17px;line-height:1.5}}.rv b{{display:block;font-size:19px;margin-bottom:6px}}
.sc{{display:flex;align-items:center;gap:18px;margin-bottom:14px}}.sc .num{{font-size:56px;font-weight:800;background:linear-gradient(90deg,#f59e0b,#ef4444);-webkit-background-clip:text;color:transparent}}.sc p{{font-size:21px}}
.ft{{font-size:14px;color:#64748b;text-align:right;margin-top:8px}}"""


def _d(cur, base, label: str) -> str:
    p = _pct(cur, base)
    return f'<span class="na">{label} —</span>' if p is None else f'<span class="{"up" if p >= 0 else "dn"}">{"▲" if p >= 0 else "▼"}{abs(p):.0f}%</span> <span class="na">{label}</span>'


def _spark(vals: list, color: str, labels: list) -> str:
    """막대 추이 (마지막 날 진하게 + 숫자)."""
    w, h, m = 300, 120, max([v or 0 for v in vals] + [1]); bw = w / len(vals)
    r = "".join(f'<rect x="{i * bw + 2:.1f}" y="{h - 18 - (v or 0) / m * (h - 40):.1f}" width="{bw - 4:.1f}" height="{max((v or 0) / m * (h - 40), 1.5):.1f}" rx="3" fill="{color}" opacity="{1 if i == len(vals) - 1 else .4}"/>' for i, v in enumerate(vals))
    return (f'<svg width="100%" viewBox="0 0 {w} {h}">{r}<text x="{w - 2}" y="12" fill="#fff" font-size="13" text-anchor="end">{n(vals[-1])}</text>'
            f'<text x="0" y="{h - 2}" fill="#64748b" font-size="12">{labels[0]}</text><text x="{w}" y="{h - 2}" fill="#64748b" font-size="12" text-anchor="end">{labels[-1]}</text></svg>')


def _rows(items: list, val, label, prev=None) -> str:
    m = max([val(x) for x in items] + [1])
    return "".join(f'<div class="row"><div>{label(x)}</div><div><div class="bar" style="width:{max(val(x) / m * 100, 1):.0f}%"></div>'
                   + (f'<div class="pbar" style="width:{min(prev(x) / m * 100, 100):.0f}%"></div>' if prev and prev(x) else "") + f'</div><b style="text-align:right">{n(val(x))}</b></div>' for x in items)


def html(d: dict) -> str:
    sec, rv = [], d.get("review") or {}
    if rv:
        col = lambda t, c, xs: f'<div><b style="color:{c}">{t}</b>' + "".join(f"· {x}<br>" for x in xs) + "</div>"
        sec.append(f'<div class="sec"><h2>🧠 CEO 판단 (목표: 채널 활성화 → 고객 유치)</h2><div class="sc"><span class="num">{rv.get("score", "-")}점</span><p>{rv.get("verdict", "")}</p></div>'
                   f'<div class="rv">{col("✅ 잘된 점", "#22c55e", rv.get("good", []))}{col("❌ 잘못된 점", "#f43f5e", rv.get("bad", []))}{col("🎯 다음에 바꿀 것", "#38bdf8", rv.get("next", []))}</div></div>')
    if d["kind"] == "daily":
        sec.append('<div class="sec"><h2>📈 채널 전체 하루 조회 (14일 추이)</h2><div class="cards">' + "".join(
            f'<div class="card" style="border-color:{COLOR[c["pl"]]}"><div class="nm">{c["name"]} · {c["unit"]}</div><div class="big">{n(c["cur"])}</div>'
            f'<div>{_d(c["cur"], c["prev"], "그제")} &nbsp; {_d(c["cur"], c["avg7"], "7일 평균")}</div>{_spark(c["series"], COLOR[c["pl"]], d["days"])}'
            f'<div class="sm">{"구독" if c["pl"] == "yt" else "팔로워"} {n(c["fol"])}{" ({:+,})".format(c["fol_d"]) if c["fol_d"] else ""}</div></div>' for c in d["chans"]) + "</div></div>")
        if d["posts"]: sec.append('<div class="sec"><h2>🔥 어제 올린 글 (조회 순)</h2>' + _rows(d["posts"], lambda x: x["views"], lambda x: f'<small class="na">{x["ch"]} · {x["kind"]}{_keep(x)}</small><br>{x["title"][:16]}') + "</div>")
    else:
        sec.append('<div class="sec"><h2>📊 채널별 조회 (올린 글 합계)</h2><div class="cards">' + "".join(
            f'<div class="card" style="border-color:{COLOR[c["pl"]]}"><div class="nm">{c["name"]}</div><div class="big">{n(c["v"])}</div><div>{_d(c["v"], c["pv"], "전 기간")}</div>'
            f'<div class="sm">글 {c["cnt"]}개 (전 {n(c["pcnt"])}) · 평균 {n(c["avg"])} {_d(c["avg"], c["pavg"], "")}</div><div class="sm">♥ {n(c["r"])} · 💬 {n(c["c"])}</div>' + (f'<div class="sm">🎬 영상{_keep(c)}' + (f' (전 {c["pkeep"]}%)' if c.get("pkeep") is not None else "") + '</div>' if _keep(c) else "") + '</div>' for c in d["chans"]) + "</div></div>")
        if d["kinds"]: sec.append('<div class="sec"><h2>🧩 형식별 글 1개 평균 조회 (회색 = 전 기간)</h2>' + _rows(d["kinds"], lambda x: x["avg"], lambda x: f'{x["k"]} <small class="na">{x["cnt"]}개</small>', lambda x: x["pavg"]) + "</div>")
        if d["posts"]: sec.append(f'<div class="sec"><h2>🏆 TOP {len(d["posts"])}</h2>' + _rows(d["posts"], lambda x: x["views"], lambda x: f'<small class="na">{x["at"][5:10]} · {x["ch"]} · {x["kind"]}{_keep(x)}</small><br>{x["title"][:16]}') + "</div>")
    return (f'<!doctype html><meta charset="utf-8"><style>{CSS}</style><div class="hd"><h1>{d["title"]}</h1><p>부산아입니꺼 · 마음서재 | {d["sub"]}</p></div>'
            + "".join(sec) + f'<div class="ft">만든 시각 {datetime.now(KST):%Y-%m-%d %H:%M} · 페북 = 하루 게시물 조회, 인스타 = 하루 도달 (메타 기준) · 3초 유지 = 처음 3초를 넘기지 않고 본 비율 (인스타 100−건너뛴 비율, 페북 유지 그래프 3초)</div>')


def summary(d: dict) -> str:
    """텔레그램 사진 설명·대시보드 목록용 짧은 글."""
    if d["kind"] == "daily":
        lines = [f'{c["name"]} {n(c["cur"])} (그제 {n(c["prev"])}, 7일 평균 {n(c["avg7"])})' for c in d["chans"]]
        if d["posts"]: lines.append(f'🔥 {d["posts"][0]["ch"]} · {d["posts"][0]["title"][:18]} {n(d["posts"][0]["views"])}')
    else:
        lines = [f'{c["name"]} 글 {c["cnt"]}개 · 조회 {n(c["v"])} (전 {n(c["pv"])}){_keep(c)}' for c in d["chans"]]
        if d["posts"]: lines.append(f'🏆 {d["posts"][0]["ch"]} · {d["posts"][0]["title"][:18]} {n(d["posts"][0]["views"])}')
    rv = d.get("review") or {}
    if rv: lines += [f'🧠 {rv.get("score", "-")}점 · {rv.get("verdict", "")}', *[f"🎯 {x}" for x in rv.get("next", [])[:3]]]
    return f'📊 {d["title"]}\n' + "\n".join(lines)


# ───────── 저장·그림·보내기 ─────────
def save(root: Path, d: dict) -> Path:
    d["review"] = _try(lambda: review(root, d), {})
    f = _out(root) / DIR[d["kind"]] / d["key"]; f.parent.mkdir(parents=True, exist_ok=True)
    f.with_suffix(".html").write_text(html(d), "utf-8")
    png = f.with_suffix(".png")
    with tempfile.TemporaryDirectory() as tmp:  # 2배 해상도 (제안서용)
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={tmp}", "--window-size=1080,3200",
                        "--force-device-scale-factor=2", f"--screenshot={png}", f.with_suffix(".html").as_uri()], capture_output=True, timeout=120)
    im = Image.open(png).convert("RGB"); box = ImageChops.difference(im, Image.new("RGB", im.size, BG)).getbbox()
    im.crop((0, 0, im.width, min(box[3] + 60, im.height))).save(png)
    f.with_suffix(".json").write_text(json.dumps({**d, "summary": summary(d), "made": datetime.now(KST).isoformat(timespec="minutes"), "sent": {}}, ensure_ascii=False, indent=1), "utf-8")
    return png


def make(root: Path, today: date | None = None) -> list:
    """없는 보고서만 만듦: 어제 일간, 지난주(월~일) 주간, 지난달 월간. maybe_collect가 어제 수집 뒤 부름."""
    today = today or datetime.now(KST).date(); made = []
    y = today - timedelta(days=1); mon = today - timedelta(days=today.weekday() + 7); m1 = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    pm1 = (m1 - timedelta(days=1)).replace(day=1)
    jobs = [("daily", y.isoformat(), lambda: daily_data(root, y)),
            ("weekly", f"{mon.isoformat()}", lambda: period_data(root, "weekly", mon, mon + timedelta(days=7), mon - timedelta(days=7), mon.isoformat(),
                                                                     f"{mon.month}/{mon.day}~{(mon + timedelta(days=6)).month}/{(mon + timedelta(days=6)).day} 주간 성과", "지난주 ↔ 그 전주", 5)),
            ("monthly", m1.strftime("%Y-%m"), lambda: period_data(root, "monthly", m1, today.replace(day=1), pm1, m1.strftime("%Y-%m"), f"{m1.year}년 {m1.month}월 월간 성과", "지난달 ↔ 그 전달", 10))]
    for kind, key, get in jobs:
        if not (_out(root) / DIR[kind] / f"{key}.json").exists():
            p = _try(lambda: save(root, get()))
            if p: made.append(p)
    return made


def _tg_photo(root: Path, png: Path, caption: str) -> None:
    env, b = dotenv_values(root / ".env"), uuid.uuid4().hex
    field = lambda k, v: f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body = field("chat_id", env["TELEGRAM_CHAT_ID"]) + field("caption", caption[:1000]) + \
        f'--{b}\r\nContent-Disposition: form-data; name="photo"; filename="{png.name}"\r\nContent-Type: image/png\r\n\r\n'.encode() + png.read_bytes() + f"\r\n--{b}--\r\n".encode()
    # 사진으로 보내야 메시지 안에 차트가 바로 보임 (텔레그램이 긴 변 2560px로 줄임 → 2배 해상도라 글씨는 그대로 읽힘)
    urllib.request.urlopen(urllib.request.Request(f'https://api.telegram.org/bot{env["TELEGRAM_BOT_TOKEN"]}/sendPhoto', body,
                                                  {"Content-Type": f"multipart/form-data; boundary={b}"}), timeout=60).read()


def deliver(root: Path, push) -> None:
    """push_loop 1분마다: 아직 안 보낸 보고서 → 클라우드(push), 08시 넘으면 텔레그램 (만든 지 하루 안 된 것만)."""
    now = datetime.now(KST)
    for f in sorted(_out(root).glob("*/*.json")):
        d = _try(lambda: json.loads(f.read_text("utf-8")), {})
        if d.get("kind") not in DIR or not f.with_suffix(".png").exists(): continue
        s, png = d.setdefault("sent", {}), f.with_suffix(".png"); before = dict(s)
        if not s.get("cloud") and _try(lambda: push({k: d[k] for k in ("kind", "key", "title", "summary")} | {"png": base64.b64encode(png.read_bytes()).decode()}) is not None):
            s["cloud"] = now.isoformat(timespec="minutes")
        if not s.get("tg") and now.strftime("%H:%M") >= "08:01" and d.get("made", "") >= (now - timedelta(days=1)).isoformat() and _try(lambda: _tg_photo(root, png, d["summary"]) or True):
            s["tg"] = now.isoformat(timespec="minutes"); time.sleep(3)  # 여러 장 연달아 보내면 텔레그램이 막음
        if s != before: f.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":  # 수동: python -m app.sns_report [YYYY-MM-DD 기준 오늘]
    import sys
    r = Path(__file__).resolve().parents[3]
    print(make(r, date.fromisoformat(sys.argv[1]) if sys.argv[1:] else None))
