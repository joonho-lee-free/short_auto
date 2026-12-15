"""지도 이동 장면 만들기 (HyperFrames 컴포지션 생성).

사용: python make_route.py <stops.json> <out_dir>  → 렌더 →  python make_route.py cut <out_dir>
stops.json = {"title": ["12월 부산", "빛축제 3곳"], "seg": 3.6,  (stop "no" = 핀 숫자, 없으면 순서대로)
              "stops": [{"name": "남포동", "lat": 35.099, "lon": 129.031}, ...]}
구간 = [전체 지도 → 1번 핀] + [1→2] + [2→3] ...  각 구간 seg초. 렌더 후 구간별로 잘라 씬 영상으로 씀.
지도: Esri World_Imagery (키 없음, 화면에 출처 표기). 타일은 tiles/ 에 받아 두고 재사용 (z14 넓게 + z15 가까이).
"""
import json, math, shutil, subprocess, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
FONTS = Path(r"C:\short_auto_sandbox\hf-trial\busan-route\assets\fonts")
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
CX, CY = 540, 900
OX = OY = 0  # 캔버스 원점 (z15 픽셀), main 에서 정함


def abs_px(lat, lon):
    n = 2 ** 15 * 256
    r = math.radians(lat)
    return (lon + 180) / 360 * n, (1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n


def px(lat, lon):
    x, y = abs_px(lat, lon)
    return x - OX, y - OY


def tile(z, x, y, out):
    """타일 하나 (캐시 → 없으면 받기) → out/assets/tiles 로 복사, 파일 이름 반환."""
    name = f"{z}_{x}_{y}.jpg"
    cache = HERE / "tiles" / name
    if not cache.exists():
        cache.parent.mkdir(exist_ok=True)
        req = urllib.request.Request(ESRI.format(z=z, x=x, y=y), headers={"User-Agent": "map-route/1.0"})
        cache.write_bytes(urllib.request.urlopen(req, timeout=20).read())
    dst = out / "assets/tiles" / name
    if not dst.exists():
        shutil.copy(cache, dst)
    return name


def ease(t):  # 부드럽게 출발·도착
    return t * t * (3 - 2 * t)


def bez(a, c, b, p):
    return tuple((1 - p) ** 2 * a[i] + 2 * (1 - p) * p * c[i] + p * p * b[i] for i in (0, 1))


def main(cfg_path, out):
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    global OX, OY
    seg, stops = cfg.get("seg", 3.6), cfg["stops"]
    move = cfg.get("move", seg - 0.8)  # 경로 이동 시간 (나머지는 정보 카드 멈춤)
    ab = [abs_px(s["lat"], s["lon"]) for s in stops]
    x0, x1 = min(a[0] for a in ab), max(a[0] for a in ab)
    y0, y1 = min(a[1] for a in ab), max(a[1] for a in ab)
    OX, OY = int((x0 - 3500) // 512 * 512), int((y0 - 6000) // 512 * 512)
    W, H = int(x1 + 3500 - OX), int(y1 + 6000 - OY)
    pts = [px(s["lat"], s["lon"]) for s in stops]
    out = Path(out)
    (out / "assets/tiles").mkdir(parents=True, exist_ok=True)
    if not (out / "assets/fonts").exists():
        shutil.copytree(FONTS, out / "assets/fonts")
    imgs = []
    for tx in range(OX // 512, (OX + W) // 512 + 1):  # z14 넓은 바탕 (512px 로 표시)
        for ty in range(OY // 512, (OY + H) // 512 + 1):
            imgs.append(f'<img class="b" src="assets/tiles/{tile(14, tx, ty, out)}" style="left:{tx*512-OX}px;top:{ty*512-OY}px">')
    dx, dy = int(x0 - 1800) // 256, int(y0 - 2400) // 256  # z15 가까이 (점 주변, 가장자리는 흐리게 섞음)
    det = []
    for tx in range(dx, int(x1 + 1800) // 256 + 1):
        for ty in range(dy, int(y1 + 2400) // 256 + 1):
            det.append(f'<img class="d" src="assets/tiles/{tile(15, tx, ty, out)}" style="left:{(tx-dx)*256}px;top:{(ty-dy)*256}px">')
    dw, dh = (int(x1 + 1800) // 256 + 1 - dx) * 256, (int(y1 + 2400) // 256 + 1 - dy) * 256
    imgs.append(f'<div id="det" style="left:{dx*256-OX}px;top:{dy*256-OY}px;width:{dw}px;height:{dh}px">{"".join(det)}</div>')

    keys = []  # (t, map_x, map_y, scale)
    def cam(t, x, y, s):
        keys.append((round(t, 3), x, y, s))

    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    wide = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(0.3, 700 / (max(xs) - min(xs))))
    near = 1.1
    # 구간 0: 전체 → 1번 핀 (1.3초 머물렀다 1.2초 동안 확대, 로그 스케일)
    cam(0, *wide); cam(1.3, *wide)
    for i in range(1, 25):
        p = ease(i / 24)
        s = math.exp(math.log(wide[2]) + (math.log(near) - math.log(wide[2])) * p)
        cam(1.3 + 1.2 * i / 24, wide[0] + (pts[0][0] - wide[0]) * p, wide[1] + (pts[0][1] - wide[1]) * p, s)
    routes, dash = [], []
    for k in range(1, len(pts)):
        a, b = pts[k - 1], pts[k]
        d = math.dist(a, b)
        c = ((a[0] + b[0]) / 2 + (a[1] - b[1]) * 0.18, (a[1] + b[1]) / 2 - (b[0] - a[0]) * 0.18)  # 진행 방향 왼쪽으로 휘게
        routes.append(f'<path id="r{k}" class="route" d="M{a[0]:.1f},{a[1]:.1f} Q{c[0]:.1f},{c[1]:.1f} {b[0]:.1f},{b[1]:.1f}" pathLength="1"/>')
        t0, dur = seg * k + 0.2, move
        dip = min(0.4, d / 7000)  # 멀수록 더 많이 줌아웃
        cam(t0, *a, near)
        for i in range(1, 31):
            p = ease(i / 30)
            x, y = bez(a, c, b, p)
            cam(t0 + dur * i / 30, x, y, near * math.exp(-dip * 1.6 * math.sin(math.pi * p)))
            dash.append((k, round(t0 + dur * i / 30, 3), 1 - p))
    cam(seg * len(pts) - 0.01 + 0.0, *pts[-1], near)

    def kf(vals):  # [(t, props)] → gsap tl.to 연속 구간
        js, prev = [], 0.0
        for t, props in vals:
            if t <= prev and js:
                continue
            js.append(f"tl.to(SEL,{{{props},duration:{max(t - prev, 0.001):.3f},ease:'none'}},{prev:.3f});")
            prev = t
        return js

    cam_js = kf([(t, f"x:{CX - x * s:.1f},y:{CY - y * s:.1f},scale:{s:.4f}") for t, x, y, s in keys[1:]])
    cam_js = [j.replace("SEL", "'#cam'") for j in cam_js]
    pin_js = [j.replace("SEL", "'.pw'") for j in kf([(t, f"scale:{1 / s:.4f}") for t, x, y, s in keys[1:]])]
    rw_js = [j.replace("SEL", "'.route'") for j in kf([(t, f"strokeWidth:{16 / s:.2f}") for t, x, y, s in keys[1:]])]
    dash_js = []
    for k in range(1, len(pts)):
        dk = [(t, f"strokeDashoffset:{o:.4f}") for kk, t, o in dash if kk == k]
        start = dk[0][0] - (dk[1][0] - dk[0][0])
        prev = start
        for t, props in dk:
            dash_js.append(f"tl.to('#r{k}',{{{props},duration:{t - prev:.3f},ease:'none'}},{prev:.3f});")
            prev = t

    pins = []
    for i, (s, (x, y)) in enumerate(zip(stops, pts)):
        w = 70 + 58 * len(s["name"])
        pins.append(f'<g transform="translate({x:.1f} {y:.1f})"><g class="pw"><g class="pop" id="p{i}">'
                    f'<circle r="54" class="halo"/><circle r="26" class="dot"/><text y="11" class="num">{s.get("no", i + 1)}</text>'
                    f'<g class="tag" id="t{i}"><rect x="50" y="-50" rx="18" width="{w}" height="100"/>'
                    f'<text x="80" y="22">{s["name"]}</text></g></g></g></g>')
    total = seg * len(pts)
    tag_t = [2.4 if i == 0 else seg * i + move for i in range(len(pts))]
    tags = "".join(f"tl.to('#t{i}',{{autoAlpha:1,x:0,duration:0.35,ease:'back.out(2)'}},{t:.2f});" for i, t in enumerate(tag_t))
    cards, sfx = [], [("pop", 0.2 + 0.15 * i) for i in range(len(pts))] + [("whoosh", seg * k + 0.1) for k in range(1, len(pts))]
    for i, st in enumerate(stops):  # 📋 장소 정보 카드 (주소·시간·문의) — 캡처할 수 있게 구간 끝까지 멈춤
        sfx.append(("ding", tag_t[i]))
        inf = st.get("info")
        if not inf:
            continue
        rows = "".join(f'<div class="r"><b>{k}</b><span>{v}</span></div>' for k, v in inf["rows"])
        cards.append(f'<div class="info" id="i{i}"><div class="n">{i + 1:02d} · {st["name"]}</div><div class="t">{inf["title"]}</div>{rows}</div>')
        tags += f"tl.fromTo('#i{i}',{{autoAlpha:0,y:-40}},{{autoAlpha:1,y:0,duration:0.4,ease:'power3.out'}},{tag_t[i] + 0.4:.2f}).to('#i{i}',{{autoAlpha:0,duration:0.01}},{seg * (i + 1) - 0.02:.2f});"
        sfx.append(("pop", tag_t[i] + 0.4))
    (out / "sfx.json").write_text(json.dumps({"seg": seg, "n": len(pts), "events": sfx}), encoding="utf-8")
    t1, t2 = cfg["title"]
    html = f"""<!doctype html>
<html lang="ko" data-resolution="portrait"><head><meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>
@font-face{{font-family:Pretendard;font-weight:700;src:url(assets/fonts/Pretendard-Bold.otf)}}
@font-face{{font-family:Pretendard;font-weight:900;src:url(assets/fonts/Pretendard-Black.otf)}}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:1080px;height:1920px;overflow:hidden;background:#070b18}}
#root{{position:relative;width:1080px;height:1920px;overflow:hidden;font-family:Pretendard,sans-serif;color:#fff}}
#map{{position:absolute;inset:0}}
#cam{{position:absolute;left:0;top:0;width:{W}px;height:{H}px;transform-origin:0 0}}
#cam img{{position:absolute}}#cam img.b{{width:513px;height:513px}}#cam img.d{{width:257px;height:257px}}
#det{{position:absolute;-webkit-mask-image:linear-gradient(90deg,transparent,#000 900px,#000 calc(100% - 900px),transparent),linear-gradient(180deg,transparent,#000 900px,#000 calc(100% - 900px),transparent);-webkit-mask-composite:source-in;mask-composite:intersect}}#det img{{position:absolute}}
#cam svg{{position:absolute;left:0;top:0;overflow:visible}}
#night{{position:absolute;inset:0;background:rgba(6,12,40,.5);mix-blend-mode:multiply}}
.route{{fill:none;stroke:#ffd84d;stroke-width:16;stroke-linecap:round;stroke-dasharray:1 2;stroke-dashoffset:1;filter:drop-shadow(0 0 14px rgba(255,200,60,.9))}}
.halo{{fill:rgba(255,216,77,.3)}}.dot{{fill:#ff4f6d;stroke:#fff;stroke-width:7}}
.num{{fill:#fff;font-weight:900;font-size:32px;text-anchor:middle}}
.tag{{opacity:0;visibility:hidden}}.tag rect{{fill:rgba(7,11,24,.9);stroke:#ffd84d;stroke-width:3}}.tag text{{fill:#fff;font-weight:900;font-size:56px}}
#vign{{position:absolute;inset:0;background:linear-gradient(180deg,rgba(7,11,24,.8) 0%,rgba(7,11,24,0) 25%,rgba(7,11,24,0) 58%,rgba(7,11,24,.95) 100%)}}
#title{{position:absolute;left:0;right:0;top:300px;text-align:center}}
#title .k{{font-size:64px;font-weight:700;color:#ffd84d}}#title h1{{font-size:128px;font-weight:900;letter-spacing:-.03em;text-shadow:0 6px 30px rgba(0,0,0,.6)}}
.info{{position:absolute;left:60px;right:60px;top:250px;padding:34px 40px;border-radius:28px;background:rgba(7,11,24,.9);border-left:12px solid #ffd84d;opacity:0;visibility:hidden}}
.info .n{{font-size:36px;font-weight:700;color:#ffd84d}}.info .t{{font-size:66px;font-weight:900;letter-spacing:-.02em;margin:6px 0 18px}}
.info .r{{display:flex;gap:22px;font-size:40px;font-weight:700;line-height:1.55}}.info .r b{{color:#ffd84d;min-width:90px}}
#credit{{position:absolute;right:24px;bottom:24px;font-size:20px;padding:4px 10px;border-radius:6px;background:rgba(0,0,0,.55);color:rgba(255,255,255,.75)}}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total}" data-width="1080" data-height="1920">
<div id="map" class="clip" data-start="0" data-duration="{total}" data-track-index="0" data-layout-allow-overflow>
<div id="cam">{''.join(imgs)}<svg width="{W}" height="{H}">{''.join(routes)}{''.join(pins)}</svg></div>
<div id="night"></div><div id="vign"></div></div>
<div id="th" class="clip" data-start="0" data-duration="{total}" data-track-index="1"><div id="title"><div class="k">{t1}</div><h1>{t2}</h1></div></div>
<div id="ih" class="clip" data-start="0" data-duration="{total}" data-track-index="3">{''.join(cards)}</div>
<div id="ch" class="clip" data-start="0" data-duration="{total}" data-track-index="2" data-layout-ignore><div id="credit">지도: Esri, Maxar, Earthstar Geographics</div></div>
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
gsap.set('#cam', {{x:{CX - wide[0] * wide[2]:.1f}, y:{CY - wide[1] * wide[2]:.1f}, scale:{wide[2]:.4f}}});
gsap.set('.pw', {{scale:{1 / wide[2]:.4f}, transformOrigin:'0 0'}});
gsap.set('.pop', {{scale:0, transformOrigin:'0 0'}});
gsap.set('.tag', {{x:-20}});
{''.join(cam_js)}
{''.join(pin_js)}
{''.join(rw_js)}
{''.join(dash_js)}
tl.to('.pop', {{scale:1, duration:0.45, stagger:0.15, ease:'back.out(2.2)'}}, 0.2);
tl.from('#title', {{y:-40, autoAlpha:0, duration:0.5, ease:'power3.out'}}, 0.1).to('#title', {{autoAlpha:0, y:-40, duration:0.35, ease:'power2.in'}}, 1.4);
{tags}
window.__timelines["main"] = tl;
tl.seek(0);
</script></body></html>"""
    (out / "index.html").write_text(html, encoding="utf-8")
    for f in ("hyperframes.json", "meta.json", "package.json"):
        if not (out / f).exists():
            shutil.copy(FONTS.parent.parent / f, out / f)
    print(out / "index.html", f"{total}s", f"segments of {seg}s")


def cut(out):
    """렌더한 map.mp4 를 구간별 map_0.mp4 … 로 자르고 효과음(assets/sfx)을 입힘."""
    out = Path(out)
    meta = json.loads((out / "sfx.json").read_text(encoding="utf-8"))
    seg, sfxdir = meta["seg"], HERE.parent.parent / "assets/sfx"
    for k in range(meta["n"]):
        ev = [(n, t - seg * k) for n, t in meta["events"] if seg * k <= t < seg * (k + 1)]
        args, fl = ["ffmpeg", "-v", "error", "-y", "-ss", str(seg * k), "-t", str(seg), "-i", str(out / "map.mp4")], []
        for j, (n, t) in enumerate(ev):
            args += ["-i", str(sfxdir / f"{n}.wav")]
            fl.append(f"[{j + 1}]adelay={int(t * 1000)}:all=1[s{j}]")
        mix = "".join(f"[s{j}]" for j in range(len(ev)))
        fc = ";".join(fl + [f"{mix}amix=inputs={len(ev)}:normalize=0,apad,atrim=0:{seg}[a]"]) if ev else f"anullsrc=r=48000:cl=stereo,atrim=0:{seg}[a]"
        args += ["-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(seg), str(out / f"map_{k}.mp4")]
        subprocess.run(args, check=True)
        print(out / f"map_{k}.mp4", [n for n, _ in ev])


if __name__ == "__main__":
    cut(sys.argv[2]) if sys.argv[1] == "cut" else main(*sys.argv[1:3])
