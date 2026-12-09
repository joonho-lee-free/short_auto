"""쇼츠오토 대시보드용 얇은 API 연결. 분리할 때는 이 파일만 다른 앱에 붙이면 된다."""
import re, traceback, urllib.error, urllib.parse
from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse
from . import blog

def mask(t):  # 오류 문구에 섞인 키는 앞 6자리만 보여 줌
    return re.sub(r"[\w+/=-]{20,}", lambda m: m[0][:6] + "…", t)

def create_blog_router() -> APIRouter:
    r = APIRouter(prefix="/api/blog/{client}")

    def safe(fn, *a, **k):
        try: return fn(*a, **k)
        except KeyError as e:
            if e.args[0] not in (*blog.KEY_FILES, "OPENAI_API_KEY"):
                traceback.print_exc(); raise HTTPException(500, f"서버 오류 KeyError: {e}")
            f = blog.KEY_FILES.get(e.args[0], "")
            raise HTTPException(400, f"{e.args[0]} 키가 없습니다. short_auto\\키관리\\{f} 파일에 값을 넣거나 short_auto\\.env에 추가한 뒤 서버를 다시 켜 주세요")
        except ValueError as e: raise HTTPException(400, str(e))
        except urllib.error.HTTPError as e:  # 외부 API(네이버·OpenAI)가 거절한 경우: 상대가 보낸 이유를 그대로 보여 줌
            host = urllib.parse.urlparse(e.url or "").hostname or "외부 API"
            hint = {"api.searchad.naver.com": " 검색광고 키(엑세스라이선스·비밀키·customer_id)가 맞는지, 서로 바뀌어 들어가지 않았는지 확인해 주세요.",
                    "openapi.naver.com": " 개발자센터 client_id·client_secret과 그 앱에 '검색' API가 켜져 있는지 확인해 주세요.",
                    "api.openai.com": " OPENAI_API_KEY와 사용 한도를 확인해 주세요."}.get(host, "")
            raise HTTPException(502, f"{host} 응답 {e.code}: {mask(e.read().decode('utf-8', 'ignore')[:300])}.{hint}")
        except urllib.error.URLError as e: raise HTTPException(502, f"외부 서버에 연결하지 못했어요: {e.reason}")
        except Exception as e:
            traceback.print_exc(); raise HTTPException(500, f"서버 오류 {type(e).__name__}: {e}")

    @r.get("")
    def state(client: str):
        d = blog.cdir(client)
        styles = {p.stem: blog.load(p) for p in (d / "style").glob("*.json")}
        return {"config": blog.config(client), "index": blog.load(d / "index.json", {}), "styles": styles, "posts": blog.posts(client)}

    @r.put("/config")
    def put_config(client: str, cfg: dict = Body(...)):
        blog.save(blog.cdir(client) / "config.json", {**blog.config(client), **cfg}); return blog.config(client)

    @r.post("/style/{blog_id}")
    def style(client: str, blog_id: str): return safe(blog.style, client, blog_id)

    @r.post("/rank/{blog_id}")
    def rank(client: str, blog_id: str): return safe(blog.rank, client, blog_id)

    @r.post("/posts")
    def new_post(client: str, blog_id: str = Body(...), topic: str = Body(...), kind: str = Body("info")): return safe(blog.new_post, client, blog_id, topic, kind)

    @r.put("/posts/{slug}/links")
    def links(client: str, slug: str, links: dict = Body(..., embed=True)): return safe(blog.set_links, client, slug, links)

    @r.post("/keywords/lookup")
    def lookup(client: str, hints: str = Body(..., embed=True)): return safe(blog.lookup, hints)

    @r.post("/keywords/ai")
    def ai_lookup(client: str, keyword: str = Body(""), biz: str = Body(""), month: str = Body(""), theme: str = Body("")):
        return safe(blog.ai_lookup, keyword, biz, month, theme)

    @r.post("/keywords/pick")
    def pick(client: str, keyword: str = Body(...), rows: list = Body(...)): return safe(blog.pick_keywords, keyword, rows)

    @r.put("/posts/{slug}/topic")
    def topic(client: str, slug: str, topic: str = Body(...), topic_volume: int = Body(0), keywords: list = Body([])):
        return safe(blog.save_topic, client, slug, topic, topic_volume, keywords)

    @r.post("/posts/{slug}/analyze")
    def analyze(client: str, slug: str, keyword: str = Body(..., embed=True)): return safe(blog.analyze, client, slug, keyword)

    @r.get("/photos")
    def photos(client: str): return safe(blog.library, client)

    @r.get("/photos/{h}")
    def photo(client: str, h: str): return FileResponse(safe(blog.photo_file, client, h))

    @r.put("/posts/{slug}/photos")
    def choose(client: str, slug: str, picks: list = Body(..., embed=True)): return safe(blog.choose_photos, client, slug, picks)

    @r.post("/posts/{slug}/images/open")
    def open_images(client: str, slug: str): return safe(blog.open_images, client, slug)

    @r.post("/posts/{slug}/write")
    def write(client: str, slug: str, keyword: str = Body(..., embed=True)): return safe(blog.run, client, slug, keyword)

    @r.put("/posts/{slug}")
    def update(client: str, slug: str, fields: dict = Body(...)):
        return safe(blog.update_post, client, slug, **{k: v for k, v in fields.items() if k in ("title", "published", "topic", "revenue", "memo", "blog_id")})

    @r.delete("/posts/{slug}")
    def delete(client: str, slug: str): safe(blog.delete_post, client, slug); return {"ok": True}

    return r
