"""💬 실시간 댓글 대응 봇 (서버 PC 상주)
10분마다 부산아입니꺼 유튜브·페이스북(2026-12-12 추가) 새 시청자 댓글 확인 → 쇼츠알람 텔레그램으로 댓글·답글 초안 + [승인][수정][무시]
승인: 초안 그대로 대댓글 / 수정: 다음에 보내는 채팅 문장을 대댓글로 / 무시: 넘김
실행: python tools/comments/comment_bot.py   (첫 실행은 기존 댓글을 '본 것'으로만 표시)"""
import json, os, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api"))
from app import youtube_upload as yt  # noqa: E402
from app.channels import G, MAIN_PAGE, graph, meta_pages  # noqa: E402

CHANNEL, EVERY = "liveinbusan", 600
STATE = ROOT / "comment_bot_state.json"
ENV = dict(re.findall(r"^(\w+)=(.*)$", (ROOT / ".env").read_text("utf-8"), re.M))
TG = f"https://api.telegram.org/bot{ENV['TELEGRAM_BOT_TOKEN']}/"
CHAT = str(ENV["TELEGRAM_CHAT_ID"]).strip()
TONE = ("너는 유튜브·페이스북 채널 '부산아입니꺼'(부산 여행·맛집·축제 소개 쇼츠) 운영자다. 시청자 댓글에 달 대댓글을 한국어 표준어로 1~2문장, "
        "친근하고 밝게, 이모지 0~1개로 써라. 비난·불만에는 맞장구치지 말고 공손하게 도움 되는 정보로 돌려라. 숫자·시간·장소를 지어내지 마라. "
        "영상 정보에 있는 사실만 쓰고, 모르는 건 영상 설명·고정 댓글을 보시라고 안내해라. 정치·욕설·광고·무관한 댓글이면 답글 대신 정확히 'SKIP' 만 써라. 답글 문장만 출력.")


def req(url, body=None):
    r = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=70).read())


def tg(method, **kw): return req(TG + method, kw)


def draft(video, text, info=""):
    try:
        r = req_openai({"model": ENV.get("OPENAI_ANALYSIS_MODEL") or "gpt-4.1-mini",
                        "messages": [{"role": "system", "content": TONE}, {"role": "user", "content": f"영상: {video}\n영상 정보:\n{info[:2500]}\n\n댓글: {text}"}]})
        return r["choices"][0]["message"]["content"].strip()
    except Exception as e: return f"(초안 실패: {str(e)[:60]}) 수정으로 직접 써 주세요"


def req_openai(body):
    r = urllib.request.Request("https://api.openai.com/v1/chat/completions", json.dumps(body).encode(),
                               {"Content-Type": "application/json", "Authorization": "Bearer " + ENV["OPENAI_API_KEY"]})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())


def load(): return json.loads(STATE.read_text("utf-8")) if STATE.exists() else {"seen": [], "pending": {}, "editing": None, "offset": 0, "n": 0}
def save(s): STATE.write_text(json.dumps(s, ensure_ascii=False), "utf-8")


def card(s, parent, title, author, text, url, info="", where="유튜브"):
    d = draft(title, text, info); s["n"] += 1; k = str(s["n"])
    s["pending"][k] = {"parent": parent, "draft": d, "url": url}
    tg("sendMessage", chat_id=CHAT, disable_web_page_preview=True,
       text=f"💬 새 댓글 · 부산아입니꺼 {where}\n🎬 {title}\n👤 {author}: {text}\n\n✍️ 답글 초안:\n{d}\n\n{url}",
       reply_markup={"inline_keyboard": [[{"text": "✅ 승인", "callback_data": "ok:" + k}, {"text": "✏️ 수정", "callback_data": "ed:" + k}, {"text": "🙈 무시", "callback_data": "no:" + k}]]})


def video(vid):
    sn = (yt.api(ROOT, CHANNEL, f"videos?part=snippet&id={vid}")["items"] or [{"snippet": {"title": vid}}])[0]["snippet"]
    ours = [t["snippet"]["topLevelComment"]["snippet"] for t in yt.api(ROOT, CHANNEL, f"commentThreads?part=snippet&videoId={vid}&maxResults=50")["items"]]
    ours = [c["textOriginal"] for c in ours if c.get("authorChannelId", {}).get("value") == sn.get("channelId")]
    return {"title": sn.get("title", vid), "info": "\n".join([sn.get("description", "")] + ours)}


def check(s, notify=True):
    me = yt.api(ROOT, CHANNEL, "channels?part=id&mine=true")["items"][0]["id"]
    items = yt.api(ROOT, CHANNEL, f"commentThreads?part=snippet&allThreadsRelatedToChannelId={me}&maxResults=50&order=time")["items"]
    titles = {}
    for t in reversed(items):
        c = t["snippet"]["topLevelComment"]["snippet"]
        if t["id"] in s["seen"]: continue
        s["seen"].append(t["id"])
        if not notify or c.get("authorChannelId", {}).get("value") == me or t["snippet"]["totalReplyCount"]: continue
        vid = t["snippet"]["videoId"]
        if vid not in titles: titles[vid] = video(vid)
        card(s, t["id"], titles[vid]["title"], c["authorDisplayName"], c["textOriginal"], f"https://www.youtube.com/watch?v={vid}&lc={t['id']}", titles[vid]["info"])
    check_fb(s, notify and s.get("fb_init")); s["fb_init"] = True  # 처음 한 번은 기존 페북 댓글을 본 것으로만
    s["seen"] = s["seen"][-500:]


def page(): return [p for p in meta_pages(ROOT) if p["id"] == MAIN_PAGE][0]


def check_fb(s, notify=True):
    """페북 페이지 최근 게시물(14일)의 새 시청자 댓글 (페이지가 단 댓글·이미 답글 단 댓글은 빼고)."""
    t = page()["token"]; since = int(time.time()) - 14 * 86400
    for p in reversed(graph(MAIN_PAGE + "/posts", t, fields="id,message,permalink_url,comments.limit(50){id,from,message,comment_count}", since=since, limit=25).get("data", [])):
        for c in (p.get("comments") or {}).get("data", []):
            key = "fb:" + c["id"]
            if key in s["seen"]: continue
            s["seen"].append(key)
            if not notify or (c.get("from") or {}).get("id") == MAIN_PAGE or c.get("comment_count"): continue
            msg = p.get("message") or ""
            card(s, key, msg.split("\n")[0][:60], (c.get("from") or {}).get("name", "페북 사용자"), c.get("message", ""), p.get("permalink_url", ""), msg, "페이스북")


def post(s, k, text):
    p = s["pending"].pop(k, None)
    if not p: return "이미 처리된 댓글이에요."
    if p["parent"].startswith("fb:"): graph_post(p["parent"][3:] + "/comments", message=text)
    elif p["parent"] != "TEST": yt.reply(ROOT, CHANNEL, p["parent"], text)
    else: return f"🧪 테스트라 유튜브엔 안 올렸어요. 실제라면 이 문장이 올라가요: {text}"
    return f"✅ 답글 올렸어요: {text}\n{p['url']}"


def graph_post(path, **q):
    q["access_token"] = page()["token"]
    return json.loads(urllib.request.urlopen(urllib.request.Request(G + path, urllib.parse.urlencode(q).encode()), timeout=60).read())


def handle(s, u):
    if (q := u.get("callback_query")):
        if str(q["message"]["chat"]["id"]) != CHAT: return
        act, k = q["data"].split(":")
        for m, kw in (("answerCallbackQuery", {"callback_query_id": q["id"]}), ("editMessageReplyMarkup", {"chat_id": CHAT, "message_id": q["message"]["message_id"], "reply_markup": {"inline_keyboard": []}})):
            try: tg(m, **kw)
            except Exception: pass  # 버튼을 두 번 누르면 텔레그램이 400(이미 바뀜)을 줌 → 무시
        if k not in s["pending"]: return  # 이미 처리한 카드
        if act == "ok": msg = post(s, k, s["pending"].get(k, {}).get("draft", ""))
        elif act == "ed": s["editing"] = k; msg = "✏️ 올릴 답글 문장을 이 채팅에 보내 주세요."
        else: s["pending"].pop(k, None); msg = "🙈 무시했어요."
        tg("sendMessage", chat_id=CHAT, text=msg)
    elif (m := u.get("message")) and str(m["chat"]["id"]) == CHAT and s.get("editing") and m.get("text"):
        k, s["editing"] = s["editing"], None
        tg("sendMessage", chat_id=CHAT, text=post(s, k, m["text"]))


def main():
    s, first, last = load(), not STATE.exists(), 0
    if "--test" in sys.argv:
        v = video("Nm5qFkWNIXA"); card(s, "TEST", "[테스트] " + v["title"], "테스트시청자", "해운대 빛축제 몇 시까지 해요? 주차는 어디가 편해요?", "(테스트 카드)", v["info"]); save(s)
    while True:
        try:
            if time.time() - last > EVERY: check(s, notify=not first); first, last = False, time.time(); save(s)
            for u in tg("getUpdates", offset=s["offset"], timeout=50, allowed_updates=["message", "callback_query"])["result"]:
                s["offset"] = u["update_id"] + 1
                try: handle(s, u)
                except Exception as e: tg("sendMessage", chat_id=CHAT, text=f"⚠️ 처리 실패: {str(e)[:150]}")
                save(s)
        except Exception as e:
            print(time.strftime("%F %T"), "오류:", e, flush=True); time.sleep(30)


if __name__ == "__main__":
    main()
