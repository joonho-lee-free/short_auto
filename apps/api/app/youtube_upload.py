"""📤 유튜브 업로드 (YouTube Data API v3, 표준 라이브러리만).
준비: Google Cloud에서 받은 OAuth 클라이언트(데스크톱 앱) JSON → C:/short_auto/youtube_client_secret.json
채널마다 한 번 로그인: python -m app.youtube_upload login liveinbusan   (브라우저가 열리면 계정·채널 선택)
  → youtube_token_<채널>.json 저장 (전부 git 제외, 값은 출력하지 않음)
업로드: upload(root, "liveinbusan", "영상.mp4", "제목", "설명", ["태그"], privacy="private")
심사(감사) 통과 전에는 API로 올린 영상이 비공개로 잠김 → 유튜브 스튜디오에서 공개로 바꾸면 됨."""
import http.server, json, secrets, sys, time, urllib.parse, urllib.request, webbrowser
from pathlib import Path

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/youtube.force-ssl"
ROOT = Path(__file__).resolve().parents[3]


def client(root: Path) -> dict:
    d = json.loads((root / "youtube_client_secret.json").read_text("utf-8"))
    return d.get("installed") or d["web"]


def post(url: str, data: dict) -> dict:
    return json.loads(urllib.request.urlopen(url, urllib.parse.urlencode(data).encode(), timeout=30).read())


def login(root: Path, channel: str) -> str:
    c, state, code = client(root), secrets.token_urlsafe(16), {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get("state") == state: code.update(q)
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("로그인 완료. 이 창은 닫아도 돼요.".encode())
        def log_message(self, *a): pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H); redirect = f"http://127.0.0.1:{srv.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({"client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPES, "access_type": "offline", "prompt": "consent select_account", "state": state})
    print("브라우저에서 로그인하세요:", url); webbrowser.open(url)
    while "code" not in code and "error" not in code: srv.handle_request()
    if "error" in code: raise RuntimeError(code["error"])
    tok = post("https://oauth2.googleapis.com/token", {"code": code["code"], "client_id": c["client_id"], "client_secret": c["client_secret"], "redirect_uri": redirect, "grant_type": "authorization_code"})
    tok["expires_at"] = time.time() + tok["expires_in"]
    (root / f"youtube_token_{channel}.json").write_text(json.dumps(tok), "utf-8")
    me = api(root, channel, "channels?part=snippet&mine=true")
    return (me.get("items") or [{}])[0].get("snippet", {}).get("title", "?")


def access(root: Path, channel: str) -> str:
    f = root / f"youtube_token_{channel}.json"; tok = json.loads(f.read_text("utf-8"))
    if time.time() > tok["expires_at"] - 60:
        c = client(root); new = post("https://oauth2.googleapis.com/token", {"refresh_token": tok["refresh_token"], "client_id": c["client_id"], "client_secret": c["client_secret"], "grant_type": "refresh_token"})
        tok.update(new, expires_at=time.time() + new["expires_in"]); f.write_text(json.dumps(tok), "utf-8")
    return tok["access_token"]


def api(root: Path, channel: str, path: str, body: dict | None = None) -> dict:
    h = {"Authorization": "Bearer " + access(root, channel), "Content-Type": "application/json; charset=UTF-8"}
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/" + path, json.dumps(body).encode() if body else None, h)
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def upload(root: Path, channel: str, video: str, title: str, desc: str = "", tags: list | None = None, privacy: str = "private") -> str:
    body = json.dumps({"snippet": {"title": title[:100], "description": desc, "tags": tags or [], "categoryId": "19"}, "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}).encode()
    data = Path(video).read_bytes(); h = {"Authorization": "Bearer " + access(root, channel)}
    init = urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", body,
                                  {**h, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(data))})
    loc = urllib.request.urlopen(init, timeout=60).headers["Location"]
    r = json.loads(urllib.request.urlopen(urllib.request.Request(loc, data, {**h, "Content-Type": "video/mp4"}, method="PUT"), timeout=3600).read())
    return "https://youtu.be/" + r["id"]



def comment(root: Path, channel: str, video_id: str, text: str) -> str:
    """영상에 첫 댓글 (commentThreads.insert, 50단위)"""
    return api(root, channel, "commentThreads?part=snippet", {"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text}}}})["id"]


def reply(root: Path, channel: str, parent_id: str, text: str) -> str:
    """댓글에 대댓글 (comments.insert, 50단위)"""
    return api(root, channel, "comments?part=snippet", {"snippet": {"parentId": parent_id, "textOriginal": text}})["id"]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["login"]: print("연결된 채널:", login(ROOT, sys.argv[2]))
    elif sys.argv[1:2] == ["upload"]:  # upload <채널> <영상> <제목> [private|unlisted|public]
        ch, video, title = sys.argv[2:5]; privacy = (sys.argv[5:6] or ["private"])[0]
        s = api(ROOT, ch, "channels?part=snippet&mine=true")["items"][0]["snippet"]; me = s["title"]
        if s.get("customUrl", "").lower() != "@" + ch.lower(): sys.exit(f"채널이 다릅니다: {me} {s.get('customUrl')} (기대 @{ch}). login {ch} 로 다시 연결하세요.")
        print(f"채널 확인: {me}\n업로드 중: {Path(video).name} ({Path(video).stat().st_size // 1024:,} KB) → {privacy}")
        url = upload(ROOT, ch, video, title, privacy=privacy); print("완료:", url)
        v = api(ROOT, ch, "videos?part=snippet,status&id=" + url.rsplit("/", 1)[1])["items"][0]
        print(f"확인: {v['snippet']['channelTitle']} / {v['snippet']['title']} / 공개 상태 = {v['status']['privacyStatus']}")
