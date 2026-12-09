"""네이버 블로그 자동화 파이프라인 (쇼츠오토와 독립). 외부 의존성 없음."""
import base64, hashlib, hmac, html, json, math, os, re, shutil, time, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
for f in (ROOT / ".env", ROOT.parent / ".env"):  # blog_auto/.env 우선, 없으면 short_auto/.env
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1); v.strip() and os.environ.setdefault(k.strip(), v.strip().strip('"'))
# short_auto/키관리/*.txt 에 넣은 키도 읽기 (.env에 없을 때만, 파일의 마지막 단어를 값으로)
KEY_FILES = {"NAVER_SEARCHAD_API_KEY": "엑세스라이선스.txt", "NAVER_SEARCHAD_SECRET_KEY": "비밀키.txt",
             "NAVER_SEARCHAD_CUSTOMER_ID": "customer_id.txt", "NAVER_CLIENT_ID": "client_id.txt", "NAVER_CLIENT_SECRET": "client_secret.txt"}
KEY_SHAPES = {"NAVER_SEARCHAD_API_KEY": r"0100000000[0-9a-f]{20,}", "NAVER_SEARCHAD_SECRET_KEY": r"AQAAAA[\w+/=-]{10,}",
              "NAVER_SEARCHAD_CUSTOMER_ID": r"(?<![\w])\d{5,9}(?![\w])"}  # 파일에 설명 글이 섞여 있어도 키 모양만 골라냄
for k, name in KEY_FILES.items():
    f = ROOT.parent / "키관리" / name
    words = f.read_text(encoding="utf-8-sig").split() if f.exists() else []
    if not os.environ.get(k) and words:
        m = re.search(KEY_SHAPES.get(k, r"$^"), " ".join(words))
        os.environ[k] = m[0] if m else words[-1].split(":")[-1]
E = os.environ

# ---------- 공통 ----------
def http(url, headers=None, data=None, raw=False):
    h = {"User-Agent": "Mozilla/5.0", **(headers or {})}
    body = json.dumps(data).encode() if data is not None else None
    if body: h["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, body, h), timeout=120) as r:
        t = r.read().decode("utf-8", "ignore")
    return t if raw else json.loads(t)

def cdir(client): return ROOT / "clients" / client
def load(p, default=None): p = Path(p); return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
def save(p, obj):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
def config(client):
    c = load(cdir(client) / "config.json", {}) or {}
    blogs = c.get("blogs") or ([c["blog_id"]] if c.get("blog_id") else [])
    return {"blogs": list(dict.fromkeys(filter(None, map(blog_id_of, blogs)))), "banned": c.get("banned", [])}

def blog_id_of(v):  # 'https://blog.naver.com/abc', 'abc.naver.com', '@abc' → 'abc'
    v = v.strip().lstrip("@")
    m = re.search(r"blog\.naver\.com/([\w-]+)", v)
    return m[1] if m else re.sub(r"(\.blog)?\.naver\.com.*$|^https?://", "", v).strip("/")
def post_path(client, slug): return cdir(client) / "posts" / slug / "post.json"
def get_post(client, slug):
    rec = load(post_path(client, slug))
    if not rec: raise ValueError("글을 찾을 수 없습니다")
    return fix_id(rec)
def fix_id(rec):  # 예전에 주소 형태로 저장된 아이디 정리
    if rec.get("blog_id"): rec["blog_id"] = blog_id_of(rec["blog_id"])
    return rec

def llm(prompt):
    d = {"model": E.get("BLOG_MODEL", "gpt-4.1"), "response_format": {"type": "json_object"},
         "messages": [{"role": "user", "content": prompt}]}
    r = http("https://api.openai.com/v1/chat/completions", {"Authorization": "Bearer " + E["OPENAI_API_KEY"]}, d)
    return json.loads(r["choices"][0]["message"]["content"])

def search(q, display=10, start=1):
    h = {"X-Naver-Client-Id": E["NAVER_CLIENT_ID"], "X-Naver-Client-Secret": E["NAVER_CLIENT_SECRET"]}
    return http(f"https://openapi.naver.com/v1/search/blog.json?display={display}&start={start}&query=" + urllib.parse.quote(q), h)

def shop(q, n=10):  # 네이버 쇼핑 검색: 상품 수, 가격대, 상위 상품명
    h = {"X-Naver-Client-Id": E["NAVER_CLIENT_ID"], "X-Naver-Client-Secret": E["NAVER_CLIENT_SECRET"]}
    r = http(f"https://openapi.naver.com/v1/search/shop.json?display={n}&query=" + urllib.parse.quote(q), h)
    prices = [int(i["lprice"]) for i in r["items"] if i.get("lprice")]
    return {"total": r["total"], "min": min(prices, default=0), "max": max(prices, default=0),
            "products": [text_of(i["title"]) for i in r["items"]][:5]}

BUY_WORDS = ("추천", "비교", "후기", "리뷰", "가격", "순위", "최저가", "구매", "브랜드", "가성비")
DISCLOSURE = "이 포스팅은 네이버 쇼핑 커넥트 활동의 일환으로, 판매 발생 시 수수료를 제공받습니다."
LINK = re.compile(r"\[상품링크:\s*([^\]]+)\]")

def post_html(url):  # 네이버 블로그 글 → 본문 HTML (모바일 페이지)
    m = re.search(r"blog\.naver\.com/([\w-]+)/(\d+)", url)
    if not m: return ""
    t = http(f"https://m.blog.naver.com/{m[1]}/{m[2]}", {"User-Agent": "Mozilla/5.0 (iPhone)"}, raw=True)
    i = t.find("se-main-container")
    return t[i:t.find("se-viewer-footer", i) if "se-viewer-footer" in t[i:] else None] if i >= 0 else ""

def text_of(h): return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))).strip()

def difficulty(docs, comp):  # 키워드 난이도 0~100
    return round(min(100, 0.7 * 15 * math.log10(docs + 1) + {"낮음": 0, "중간": 15, "높음": 30}.get(comp, 15)))

# ---------- 00 말투 프로필 ----------
def style(client, blog_id):  # 블로그 아이디별 말투
    d = cdir(client); texts = [p.read_text(encoding="utf-8") for p in sorted((d / "samples" / blog_id).glob("*.txt"))]
    if not texts:  # 샘플 파일이 없으면 그 블로그 RSS 최근 글
        rss = http(f"https://rss.blog.naver.com/{blog_id}.xml", raw=True)
        texts = [text_of(post_html(u)) for u in re.findall(r"<link>(https://blog\.naver\.com/[^<]+)</link>", rss)[:8]]
    texts = [t[:3000] for t in texts if t][:10]
    if not texts: raise ValueError(f"블로그 {blog_id}의 글을 가져오지 못했어요. samples/{blog_id}/*.txt 에 글을 넣어 주세요")
    prof = llm("다음 블로그 글들의 말투를 분석해 JSON으로: {endings:[자주 쓰는 어미], sentence_length:'짧음/보통/김', "
               "phrases:[자주 쓰는 표현], opening:'글 시작 방식', closing:'마무리 방식', tone:'한 줄 요약', example:'이 말투로 쓴 3문장'}\n\n"
               + "\n\n---\n\n".join(texts))
    save(d / "style" / f"{blog_id}.json", prof); return prof

# ---------- 01 키워드 발굴 ----------
def lookup(hints):  # 네이버 키워드 도구와 같은 조회 (힌트 최대 5개, 결과 전부)
    seeds = [h.strip().replace(" ", "") for h in re.split(r"[,\n]", hints) if h.strip()][:5]
    if not seeds: raise ValueError("조회할 키워드를 입력하세요")
    ts, path = str(int(time.time() * 1000)), "/keywordstool"
    sig = base64.b64encode(hmac.new(E["NAVER_SEARCHAD_SECRET_KEY"].encode(), f"{ts}.GET.{path}".encode(), hashlib.sha256).digest()).decode()
    h = {"X-Timestamp": ts, "X-API-KEY": E["NAVER_SEARCHAD_API_KEY"], "X-Customer": E["NAVER_SEARCHAD_CUSTOMER_ID"], "X-Signature": sig}
    res = http(f"https://api.searchad.naver.com{path}?" + urllib.parse.urlencode({"hintKeywords": ",".join(seeds), "showDetail": 1}), h)
    num = lambda v: 5 if isinstance(v, str) else v  # "< 10"
    return [{"keyword": k["relKeyword"], "pc": k["monthlyPcQcCnt"], "mobile": k["monthlyMobileQcCnt"],
             "volume": num(k["monthlyPcQcCnt"]) + num(k["monthlyMobileQcCnt"]),
             "pc_clk": k.get("monthlyAvePcClkCnt", 0), "mo_clk": k.get("monthlyAveMobileClkCnt", 0),
             "pc_ctr": k.get("monthlyAvePcCtr", 0), "mo_ctr": k.get("monthlyAveMobileCtr", 0), "comp": k["compIdx"],
             "ads": k.get("plAvgDepth", 0), "buy": any(w in k["relKeyword"] for w in BUY_WORDS)} for k in res["keywordList"]]

def ai_lookup(kw, biz="", month="", theme=""):  # ① AI 추천 조회: 업종·시즌에 맞는 후보를 AI가 뽑고 → 네이버 검색량 조회
    cond = ", ".join(x for x in [f"업종 {biz}" if biz else "", f"{month}월" if month else "", f"시즌 테마 {theme}" if theme else ""] if x)
    if cond: kw = ""  # AI 조건이 있으면 조건만 기준 (키워드 칸에 남은 다른 주제가 섞이지 않게)
    if not (kw.strip() or cond): raise ValueError("키워드나 AI 조건(업종·시즌)을 하나 이상 입력하세요")
    res = llm(f"""네이버 블로그 글감용 검색 키워드 후보 20개와, 이 주제의 핵심 단어를 JSON으로 주세요.
{('주제: ' + kw) if kw.strip() else '조건: ' + cond}
keywords: 사람들이 실제로 검색할 법한 2~4단어 조합(지역·가격·비교·후기·방법·시즌 수식어 등), 띄어쓰기 없이.
core: 이 주제와 관련된 키워드라면 반드시 하나는 들어갈 핵심 단어 5~10개 (예: 웨딩 → 웨딩, 결혼, 예식, 스드메, 신부).
형식: {{"keywords": [...], "core": [...]}}""")
    seeds = list(dict.fromkeys(([kw.replace(" ", "")] if kw.strip() else []) + [str(x).replace(" ", "") for x in res.get("keywords", []) if str(x).strip()]))[:20]
    core = {str(c).replace(" ", "") for c in res.get("core", []) if len(str(c).strip()) >= 2} | {w for w in re.split(r"[\s,]+", f"{kw} {biz} {theme}") if len(w) >= 2}
    rows = {}
    for i in range(0, len(seeds), 5):  # 네이버 키워드 도구는 한 번에 5개까지
        for r in lookup(",".join(seeds[i:i + 5])):
            if r["keyword"] in seeds or any(c in r["keyword"] for c in core):  # 네이버 연관어 중 주제와 무관한 것은 버림
                rows.setdefault(r["keyword"], {**r, "ai": r["keyword"] in seeds})
    return sorted(rows.values(), key=lambda r: (not r["ai"], -r["volume"]))

COMP_RANK = {"낮음": 0, "중간": 1, "높음": 2}
def pick_keywords(kw, rows, n=12):  # ① 조회 결과 중 블로그 상위노출 가능성이 높은 키워드를 AI가 추천 (검색광고 통계 숫자만 사용)
    cand = [r for r in rows if r.get("volume", 0) >= 100]
    cand = sorted(cand, key=lambda r: (COMP_RANK.get(r.get("comp"), 1), -r["volume"]))[:150]
    if not cand: raise ValueError("월간 검색량 100 이상인 키워드가 없어요")
    table = "\n".join(f"{r['keyword']}\t{r['volume']}\t{r.get('comp')}\t{r.get('mo_ctr', 0)}" for r in cand)
    res = llm(f"""주제 '{kw}'로 네이버 블로그를 쓸 때 상위 노출 가능성이 높은 키워드 {n}개를 골라 JSON으로:
{{"picks": [{{"keyword": "표에 있는 그대로", "type": "메인|서브|롱테일", "reason": "한 문장"}}]}}
기준: 월 검색량이 적당(대략 500~2만)하고 경쟁이 낮거나 중간, 정보·후기·방법·비교처럼 블로그로 답할 수 있는 검색 의도, 주제와의 관련성.
너무 넓은 키워드(검색량 수십만)나 브랜드·쇼핑몰 이름은 피하기.
키워드\t월검색량\t광고경쟁\t모바일클릭률(%)
{table}""")
    known = {r["keyword"]: r for r in cand}
    return [{**known[p["keyword"]], "type": p.get("type", ""), "reason": p.get("reason", "")} for p in res.get("picks", []) if p.get("keyword") in known][:n]

def save_topic(client, slug, topic, topic_volume, keywords):  # ① 저장: 주제 키워드 + 추가한 키워드
    if not topic.strip(): raise ValueError("주제 키워드가 비어 있어요")
    return update_post(client, slug, topic=topic.strip(), topic_volume=topic_volume, keywords=keywords)

# ---------- 02 상위글 벤치마킹 ----------
# 약관(2026-09): 검색 결과 본문은 AI에 넣거나 오래 저장하지 않음 → 숫자만 세고 본문은 버림
EXP_WORDS = ("직접", "방문", "다녀", "써보", "써봤", "먹어", "제가", "저는", "솔직", "내돈내산", "실제로")
FEATURES = {"maps": "지도", "videos": "동영상", "tables": "표", "price": "가격 정보", "hours": "영업시간", "exp": "경험 표현(3회 이상)"}

def body_text(h):  # 본문 글자만: 스마트에디터 문단(se-text-paragraph). 없으면 스크립트·스타일을 뺀 전체
    paras = re.findall(r'<p class="se-text-paragraph[^"]*"[^>]*>(.*?)</p>', h, re.S)
    return " ".join(text_of(p) for p in paras) if paras else text_of(re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", h, flags=re.S))

def measure(h, kw, title=""):
    t, k = body_text(h), kw.replace(" ", "")
    comp = lambda name: len(re.findall(rf"se-component se-{name}\b", h))
    ti = text_of(title).replace(" ", "").find(k)
    return {"chars": len(t.replace(" ", "")), "images": h.count("se-image-resource"), "videos": comp("video"), "maps": comp("placesMap") + comp("map"),
            "tables": comp("table"), "links": comp("oglink"), "headings": comp("sectionTitle") + comp("quotation"),
            "bold": len(re.findall(r"<b>|<strong>", h)), "keyword": t.replace(" ", "").count(k),
            "kw_title": ti >= 0, "kw_front": 0 <= ti <= 3, "kw_intro": k in t[:150].replace(" ", ""),
            "exp": sum(t.count(w) for w in EXP_WORDS), "price": bool(re.search(r"\d[\d,]*\s*원", t)),
            "hours": bool(re.search(r"영업\s*시간|운영\s*시간|\d{1,2}:\d{2}\s*[~-]", t)), "sponsor": bool(re.search(r"협찬|원고료|소정의|제공\s*받", t))}

def median(v): v = sorted(v); n = len(v); return (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2) if v else 0

def benchmark(kw, n=10):  # ② 상위글 분석 → 기준값(중앙값·범위) + 전략
    try: items = [i for i in search(kw, 30)["items"] if "blog.naver.com" in i["link"]][:n]
    except (KeyError, OSError): items = []
    top = []
    for r, it in enumerate(items, 1):
        try: m = measure(post_html(it["link"]), kw, it["title"])
        except OSError: continue
        if m["chars"] < 300: continue
        d = it.get("postdate", "")
        top.append({"rank": r, "blog_id": blog_id_of(it.get("bloggerlink", "") or it["link"]), "link": it["link"], "title": text_of(it["title"]),
                    "date": f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else "",
                    "days": (datetime.now() - datetime.strptime(d, "%Y%m%d")).days if len(d) == 8 else None, **m})
    if not top:  # 검색 실패·결과 없음 → 기본값
        avg = {"chars": 2000, "images": 8, "keyword": 6, "headings": 4, "bold": 5}
        return {"v": 2, "keyword": kw, "at": datetime.now().isoformat(timespec="minutes"), "top": [], "avg": avg, "median": avg, "range": {},
                "strategy": {"title": f"'{kw} 짧은 소제목', 공백 포함 {title_max(kw)}자 이내", "gaps": ["상위글을 가져오지 못해 기본 기준값을 썼어요"], "must": []}}
    nums = ("chars", "images", "videos", "headings", "tables", "maps", "keyword", "bold", "exp", "days")
    med = {k: round(median([t[k] for t in top if t[k] is not None])) for k in nums}
    rng = {k: [min(t[k] for t in top if t[k] is not None), max(t[k] for t in top if t[k] is not None)] for k in nums if any(t[k] is not None for t in top)}
    N, has = len(top), lambda f: sum(1 for t in top if (t[f] >= 3 if f == "exp" else t[f]))
    gaps = [f"{label}: 상위 {N}개 중 {has(f)}개만 있음 → 넣으면 차별화" for f, label in FEATURES.items() if 0 < has(f) <= N * 0.3]
    must = [f"{label}: 상위 {N}개 중 {has(f)}개가 넣음 → 꼭 포함" for f, label in FEATURES.items() if has(f) >= N * 0.7]
    if has("sponsor") >= N * 0.5: gaps.append(f"협찬 글이 {has('sponsor')}/{N}개 → 내돈내산·솔직 후기로 차별화")
    if med["days"] >= 90: gaps.append(f"상위글 중앙값이 {med['days']}일 전 → {datetime.now().year}년 최신 정보 강조")
    gaps.append("상위글에 없는 정보(직접 찍은 사진, 실제 가격·방문일, 개인 경험)를 넣기")  # DIA가 보는 독창성
    avg = {"chars": med["chars"], "images": med["images"] + 2, "keyword": max(3, med["keyword"]), "headings": max(3, med["headings"]), "bold": med["bold"]}
    return {"v": 2, "keyword": kw, "at": datetime.now().isoformat(timespec="minutes"), "top": top, "median": med, "range": rng, "avg": avg,
            "strategy": {"title": f"'{kw} 짧은 소제목', 공백 포함 {title_max(kw)}자 이내 (상위 {N}개 중 {has('kw_front')}개가 키워드를 앞쪽에 배치)", "gaps": gaps, "must": must,
                         "intro": f"첫 문단에 키워드 (상위 {N}개 중 {has('kw_intro')}개)"}}

def targets(bench):  # 목표 글자 수 = 상위글 중앙값 (예전에 ×1.1로 저장된 분석도 중앙값으로)
    a = dict(bench["avg"])
    if bench.get("median", {}).get("chars"): a["chars"] = bench["median"]["chars"]
    return a

def analyze(client, slug, kw):  # ② 단독 실행: 결과(숫자만)를 글에 저장
    return update_post(client, slug, benchmark=benchmark(kw))

# ---------- 03~04 기획·본문 ----------
def write(kw, bench, style_prof, related, issues=None, products=None, memo=""):
    a, st = targets(bench), bench.get("strategy", {})
    shop_rule = (f"\n수익형(쇼핑커넥트) 글: 상품 비교·실사용 후기 구조로 쓰고, 상품을 소개하는 자리마다 '[상품링크: 상품명]' 줄을 넣으세요(최대 5개). "
                 f"후보 상품: {', '.join(products)}. 과장·허위 효능 표현 금지. JSON에 \"products\": [링크를 넣은 상품명]도 포함.") if products else ""
    return llm(f"""네이버 블로그 글을 기획하고 작성해 JSON으로 답하세요.
키워드: {kw}
목표(상위글 분석): 공백 제외 {a['chars']}자 내외, 키워드 {a['keyword']}회, 소제목 {a['headings']}개, 볼드 {a['bold']}회 이하, 이미지 {a['images']}장
본문 전략(본문에만 반영, 주제와 맞지 않는 항목은 무시): {'; '.join(st.get('must', []) + st.get('gaps', []))}
제목 규칙: '{kw} 짧은 소제목' 형식, 키워드로 시작, 공백 포함 {title_max(kw)}자 이내 (예: '{kw} 고르는 법').
제목에 본문 요소 나열(가격·지도·경험 등), 쉼표, 가운뎃점(·), 과장 표현({', '.join(TITLE_BAN)}) 금지. 제목 후보 3개도 같은 규칙.
내 실제 경험 메모(있으면 반드시 반영, 없는 경험은 지어내지 말고 '[직접 경험 추가: 넣을 내용]' 줄로 자리만 남길 것): {memo or '없음'}
규칙: 첫 문단은 키워드를 포함한 100자 내외 요약. 소제목은 '## ', 볼드는 '**'. 이미지 자리는 '[이미지: 장면 설명]' 줄로 표시.
과한 서식, 이모지 남발, '알아보겠습니다/결론적으로' 같은 AI 같은 문투 금지. 실제 경험처럼 구체적으로.
말투 프로필: {json.dumps(style_prof or {}, ensure_ascii=False)}
태그 후보(연관 키워드): {', '.join(related[:20])}
{('이전 초안의 문제(반드시 고칠 것): ' + '; '.join(issues)) if issues else ''}{shop_rule}
형식: {{"intent":"검색 의도","titles":["제목1","제목2","제목3"],"title":"최종 제목","body":"마크다운 본문","tags":["5~10개"]}}""")

# ---------- 05 SEO·품질 검수 ----------
TITLE_BAN = ("모두 공개", "총정리", "완벽", "끝판왕", "필독", "역대급", "충격", "무조건", "BEST")
def title_max(kw): return 25 if len(kw.replace(" ", "")) >= 8 else 20  # 기본 20자, 키워드가 길면 25자
def title_issues(t, kw):  # 네이버 노출용 제목 검사: 키워드 시작, 길이, 나열·과장 금지
    n = title_max(kw)
    return [m for ok, m in [(t.replace(" ", "").startswith(kw.replace(" ", "")), f"제목이 키워드 '{kw}'로 시작하지 않음"),
                            (len(t) <= n, f"제목 {len(t)}자 (공백 포함 {n}자 이내)"), (not re.search(r"[·,]", t), "제목에 요소 나열(쉼표·가운뎃점)"),
                            (not any(w in t for w in TITLE_BAN), "제목에 과장 표현")] if not ok]

AI_PHRASES = ["알아보겠습니다", "결론적으로", "살펴보겠습니다", "도움이 되셨길", "다양한", "중요합니다"]
def check(post, kw, bench, banned=()):
    b, a = post["body"], targets(bench); plain = re.sub(r"\[(이미지|상품링크|직접 경험 추가):[^\]]*\]|[#*]", "", b)
    chars, kwc = len(plain.replace(" ", "").replace("\n", "")), plain.count(kw)
    intro = next((p for p in plain.split("\n") if p.strip()), "")
    emoji = len(re.findall(r"[\U0001F300-\U0001FAFF☀-➿]", b)); bold = b.count("**") // 2
    rules = [(0.8 * a["chars"] <= chars <= 1.3 * a["chars"], f"분량 {chars}자 (기준 {a['chars']}자)"),
             (max(3, 0.7 * a["keyword"]) <= kwc <= 1.5 * a["keyword"] + 2, f"키워드 {kwc}회 (기준 {a['keyword']}회)"),
             (kw in intro and len(intro) <= 160, "첫 문단은 키워드 포함 100자 내외 요약이어야 함"),
             (bold <= max(5, 1.5 * a["bold"]) and bold <= 15, f"볼드 과다 {bold}회"), (emoji <= 5, f"이모지 과다 {emoji}개"),
             (5 <= len(post.get("tags", [])) <= 10, "태그는 5~10개"),
             (b.count("[이미지:") >= 0.7 * a["images"], f"이미지 자리 {b.count('[이미지:')}개 (목표 {a['images']}장)")]
    issues = [msg for ok, msg in rules if not ok] + title_issues(post.get("title", ""), kw)
    issues += [f"금지어 '{w}'" for w in banned if w and w in b] + [f"AI 문투 '{p}'" for p in AI_PHRASES if b.count(p) >= 2]
    if post.get("kind") == "shop":
        final = post.get("final", b); n = len(LINK.findall(b))
        issues += [m for ok, m in [(DISCLOSURE in final, "대가성 문구 없음"), (n <= 5, f"상품 링크 과다 {n}개 (5개 이하)"),
                                   (n > 0, "상품 링크 자리가 없음"), (not LINK.search(final), f"링크 미입력 {len(LINK.findall(final))}개")] if not ok]
    return {"chars": chars, "keyword": kwc, "bold": bold, "emoji": emoji, "issues": issues}

def new_post(client, blog_id, topic, kind="info", title="새 글"):
    if not blog_id: raise ValueError("블로그 아이디를 고르세요")  # 주제는 나중에 ①에서 정해도 됨
    slug = datetime.now().strftime("%Y%m%d-%H%M%S")
    rec = {"slug": slug, "blog_id": blog_id_of(blog_id), "topic": topic.strip(), "kind": kind, "title": title, "keyword": "", "keywords": [],
           "created": datetime.now().isoformat(timespec="minutes"), "published": False}
    save(cdir(client) / "posts" / slug / "post.json", rec); return rec

def update_post(client, slug, **fields):
    rec = get_post(client, slug); rec.update(fields); save(post_path(client, slug), rec); return rec

def delete_post(client, slug):  # 휴지통으로 이동 (되살릴 수 있게)
    src = cdir(client) / "posts" / slug
    if not src.exists(): raise ValueError("글을 찾을 수 없습니다")
    (cdir(client) / "_휴지통").mkdir(exist_ok=True); src.rename(cdir(client) / "_휴지통" / slug)

def render(post):  # 링크 자리를 실제 링크로 바꾼 최종 본문 (수익형은 대가성 문구를 맨 위에)
    links = post.get("links", {})
    b = LINK.sub(lambda m: f"👉 {m[1].strip()}: {links[m[1].strip()]}" if links.get(m[1].strip()) else m[0], post["body"])
    return f"{DISCLOSURE}\n\n{b}" if post.get("kind") == "shop" else b

def set_links(client, slug, links):
    rec = get_post(client, slug); rec["links"] = {k: v.strip() for k, v in links.items() if v.strip()}
    rec["final"] = render(rec); rec["check"] = check(rec, rec["keyword"], rec["benchmark"], config(client)["banned"])
    save(post_path(client, slug), rec); write_md(client, rec); return rec

def write_md(client, rec):
    save(cdir(client) / "posts" / rec["slug"] / "post.md", f"# {rec['title']}\n\n{rec['final']}\n\n" + " ".join("#" + t for t in rec["tags"]))

def run(client, slug, kw):  # 02 → 03~04 → 05 (실패 시 1회 재작성). 다시 쓰면 같은 글을 갱신
    d = cdir(client); old = get_post(client, slug)
    ob = old.get("benchmark") or {}
    bench = ob if ob.get("keyword") == kw and ob.get("v") == 2 else benchmark(kw)  # 예전 방식 분석이면 자동으로 다시 분석
    prof = load(d / "style" / f"{old.get('blog_id', '')}.json")
    related = [r["keyword"] for r in old.get("keywords", []) if r["keyword"] != kw]
    kind = old.get("kind", "info"); products = shop(kw)["products"] if kind == "shop" else None
    def draft(issues=None):
        po = {**write(kw, bench, prof, related, issues, products, old.get("memo", "")), "kind": kind}; po["final"] = render(po)
        return po, check(po, kw, bench, config(client)["banned"])
    post, rep = draft()
    real = [i for i in rep["issues"] if not i.startswith("링크 미입력")]  # 링크는 나중에 넣으니 재작성 사유 아님
    if real: post, rep = draft(real)
    # 같은 글을 덮어씀 (다시 쓰기로 새 글이 생기지 않게). 직접 바꾼 제목만 유지
    title = post["title"] if old["title"] in ("새 글", old.get("ai_title")) else old["title"]
    rec = {**old, **post, "title": title, "ai_title": post["title"], "keyword": kw, "check": rep, "benchmark": bench, "links": {}}
    save(post_path(client, slug), rec); write_md(client, rec); return rec

def posts(client):  # ⑤ 검수는 불러올 때마다 현재 기준으로 다시 계산 (기준이 바뀌어도 바로 반영)
    banned, out = config(client)["banned"], []
    for f in (cdir(client) / "posts").glob("*/post.json"):
        rec = fix_id(load(f))
        if rec.get("check") and rec.get("body") and rec.get("benchmark"): rec["check"] = check(rec, rec["keyword"], rec["benchmark"], banned)
        out.append(rec)
    return sorted(out, key=lambda p: p["slug"], reverse=True)

# ---------- 06 이미지: 내 사진 + 사용 기록 ----------
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"}
def photo_dir(client): d = cdir(client) / "사진"; d.mkdir(parents=True, exist_ok=True); return d

def library(client):  # 사진 폴더 읽기. 파일 지문(sha256)으로 이름·위치가 바뀌어도 같은 사진을 알아봄
    d, log = photo_dir(client), load(cdir(client) / "photos.json", {"files": {}, "used": {}})
    files = {}
    for f in sorted(d.rglob("*")):
        if f.suffix.lower() not in PHOTO_EXT: continue
        rel, st = f.relative_to(d).as_posix(), f.stat()
        old = log["files"].get(rel, {})
        h = old["h"] if old.get("m") == st.st_mtime and old.get("s") == st.st_size else hashlib.sha256(f.read_bytes()).hexdigest()
        files[rel] = {"h": h, "m": st.st_mtime, "s": st.st_size}
    log["files"] = files; save(cdir(client) / "photos.json", log)
    return [{"hash": v["h"], "file": k, "used": log["used"].get(v["h"], [])} for k, v in files.items()]

def photo_file(client, h):
    rel = next((k for k, v in load(cdir(client) / "photos.json", {"files": {}})["files"].items() if v["h"] == h), None)
    if not rel: raise ValueError("사진을 찾을 수 없어요. 사진 폴더를 다시 읽어 주세요")
    return photo_dir(client) / rel

def choose_photos(client, slug, picks):  # 사진 자리 순서대로 고른 사진 → 글 폴더에 01_키워드.jpg 로 복사 + 사용 기록
    rec, log = get_post(client, slug), load(cdir(client) / "photos.json", {"files": {}, "used": {}})
    out = cdir(client) / "posts" / slug / "images"; shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    for h in list(log["used"]):  # 이 글의 예전 선택은 지움
        keep = [u for u in log["used"][h] if u["slug"] != slug]
        if keep: log["used"][h] = keep
        else: del log["used"][h]
    names, kw = [], re.sub(r"[^\w가-힣]", "", rec.get("keyword") or rec.get("topic") or "photo")
    for i, h in enumerate(picks, 1):
        if not h: continue
        src = photo_file(client, h); name = f"{i:02d}_{kw}{src.suffix.lower()}"
        shutil.copy2(src, out / name); names.append(name)
        log["used"].setdefault(h, []).append({"slug": slug, "blog_id": rec.get("blog_id", ""), "at": datetime.now().isoformat(timespec="minutes")})
    save(cdir(client) / "photos.json", log)
    return update_post(client, slug, photos=picks, images=names)

def open_images(client, slug):  # 글의 사진 폴더를 탐색기로 열기 (네이버 에디터로 끌어다 놓기용)
    out = cdir(client) / "posts" / slug / "images"
    if not out.exists(): raise ValueError("먼저 ⑥에서 사진을 골라 저장하세요")
    if hasattr(os, "startfile"): os.startfile(out)
    return {"path": str(out)}

# ---------- 08 블로그 지수·순위 ----------
def find_rank(kw, blog_id):
    for start in range(1, 1000, 100):
        items = search(kw, 100, start)["items"]
        for i, it in enumerate(items):
            if f"blog.naver.com/{blog_id}/" in it["link"]: return start + i
        if len(items) < 100: break
    return None

def grade(s):
    if s is None: return "측정 전"
    if s < 30: return "일반"
    if s < 65: return f"준최적 {int((s - 30) // 5) + 1}"
    return f"최적 {min(3, int((s - 65) // 12) + 1)}"

def rank(client, blog_id):  # 블로그 아이디별 지수
    d = cdir(client)
    kws = {p["keyword"] for p in posts(client) if p["published"] and p["keyword"] and p.get("blog_id") == blog_id}
    if not kws: raise ValueError(f"{blog_id} 블로그에 발행 표시된 글이 없습니다")
    hist, today, rows = load(d / "ranks" / f"{blog_id}.json", {}), datetime.now().strftime("%Y-%m-%d"), []
    for kw in kws:
        r = find_rank(kw, blog_id); docs = search(kw, 1)["total"]
        rows.append({"keyword": kw, "rank": r, "difficulty": difficulty(docs, "중간")})
        hist.setdefault(kw, {})[today] = r
    top10 = [r for r in rows if r["rank"] and r["rank"] <= 10]
    pos = sum(max(0, 100 - (r["rank"] - 1) * 3) for r in rows if r["rank"]) / len(rows)
    score = round(0.4 * 100 * len(top10) / len(rows) + 0.3 * pos + 0.3 * sum(r["difficulty"] for r in top10) / len(rows))
    idx = {"score": score, "grade": grade(score), "checked": today, "rows": rows}
    save(d / "ranks" / f"{blog_id}.json", hist)
    save(d / "index.json", {**load(d / "index.json", {}), blog_id: idx}); return idx
