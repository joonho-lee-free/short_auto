import React, { useEffect, useState } from "react";
import { AbsoluteFill, Img, OffthreadVideo, Sequence, continueRender, delayRender, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

/**
 * 🎞️ 03 PPT 모션그래픽 틀 (가로 1920×1080). 제작사례 = 공공 입찰 샘플 '장애인기업 구매실적 소개영상'
 * (outputs/261214_1702_제작사례_장애인기업_소개영상). 원칙: 제작사례와 같은 방식·동일 이상 퀄리티, 장면은 필요할 때만 고침.
 * 제작사례의 장치를 그대로: 왼쪽 위 색 태그(문제=분홍·해법=초록·증거=노랑) · 오른쪽 위 라벨 · 실제 영상/사진을 폰·16:9 화면 틀에 ·
 * 오른쪽 단계 목록이 차례로 켜짐 · 페이지 화면 + 팔로워 배지 + 플랫폼 연결선 · 숫자 원 · 타임라인 · 나레이션에 맞춰 바뀌는 아래 자막.
 * 장면 종류: title · icons · stat · equation · phone · media · dual · phones · page · reports · timeline · end
 * 내용은 <프로젝트>/slides.json, 만들기는 apps/api/app/production/ppt_motion.py (자료 자르기·나레이션·음악·렌더)
 */
type Item = { icon?: string; label: string; note?: string; hot?: boolean };
export interface Slide {
  type: "title" | "icons" | "stat" | "equation" | "phone" | "media" | "dual" | "phones" | "page" | "reports" | "timeline" | "end";
  sec: number; nar?: string; narSec?: number; caption?: string;
  tag?: string; tone?: "hot" | "ok" | "proof";
  kicker?: string; title?: string; sub?: string;
  value?: number; unit?: string; ring?: number; pill?: string;
  items?: Item[]; left?: string; right?: string; badge?: string;
  media?: string[];            // public 자료 이름 (ppt_motion.py 가 넣어 줌)
  labels?: Item[];             // 화면 틀 아래 이름표
  meta?: string;               // 16:9 화면 위 작은 설명
  chips?: string[];            // page: 연결되는 플랫폼
}
export interface PptProps { slides: Slide[]; label?: string; fontFaces?: { family: string; weight: number; file: string }[] }

// 진짜 플랫폼 마크 (gilbarbara/logos, CC0 — src/brand/icons-credits.json) + 우리 페이지 실제 쇼츠 썸네일 (12/18 대표: page 장면)
import ytLogo from "./brand/youtube.svg";
import igLogo from "./brand/instagram.svg";
import th1 from "./brand/c_hohojung.jpg";
import th2 from "./brand/c_gukbap.jpg";
import th3 from "./brand/c_quiz.jpg";

const FONT = 'Pretendard, "Malgun Gothic", sans-serif';
const G = "#2ee6a8", HOT = "#ff5c7a", Y = "#ffd54a", INK = "#f2f6ff", MUTE = "#9aa6c4";
const TONE = { hot: HOT, ok: G, proof: Y };

const Rich: React.FC<{ t?: string }> = ({ t = "" }) => <>{t.split(/(\{[^}]+\})/).map((p, i) => p.startsWith("{") ? <span key={i} style={{ color: G }}>{p.slice(1, -1)}</span> : p)}</>;
const useK = () => { const f = useCurrentFrame(), { fps } = useVideoConfig(); return { f, fps, s: (d = 0, c = { damping: 16, stiffness: 120 }) => spring({ frame: f - d, fps, config: c }) }; };
const up = (v: number, px = 40): React.CSSProperties => ({ opacity: Math.min(1, v * 1.4), transform: `translateY(${(1 - v) * px}px)` });
const isVid = (n: string) => /\.(mp4|mov|webm)$/i.test(n);
const Media: React.FC<{ name?: string; style?: React.CSSProperties }> = ({ name, style }) => !name ? null : isVid(name)
  ? <OffthreadVideo src={staticFile(name)} muted style={{ width: "100%", height: "100%", objectFit: "cover", ...style }} />
  : <Img src={staticFile(name)} style={{ width: "100%", height: "100%", objectFit: "cover", ...style }} />;

const Bg: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ background: "radial-gradient(ellipse at 0% 0%, #0f3b3a 0%, transparent 40%), radial-gradient(ellipse at 85% 100%, #2a1d6b 0%, transparent 45%), #050a16" }}>
      <AbsoluteFill style={{ backgroundImage: "linear-gradient(#ffffff0a 1px,transparent 1px),linear-gradient(90deg,#ffffff0a 1px,transparent 1px)", backgroundSize: "120px 120px", backgroundPosition: `0 ${f * 0.3}px` }} />
      {[[300, 200, G], [1700, 300, Y], [1560, 860, "#7c6cff"], [240, 880, "#ffffff"]].map(([x, y, c], i) => (
        <div key={i} style={{ position: "absolute", left: x as number, top: (y as number) + Math.sin((f + i * 40) / 30) * 12, width: i === 2 ? 34 : 14, height: i === 2 ? 34 : 14, borderRadius: 20, background: c as string, boxShadow: `0 0 20px ${c}`, opacity: 0.85 }} />
      ))}
    </AbsoluteFill>
  );
};

// ── 공용 틀 ──
const Phone: React.FC<{ name?: string; w?: number; v?: number }> = ({ name, w = 330, v = 1 }) => (
  <div style={{ ...up(v, 70), width: w, height: w * 1.95, borderRadius: w * 0.12, background: "#1a1f2e", padding: w * 0.04, boxShadow: "0 30px 60px #0009, 0 0 0 2px #ffffff22" }}>
    <div style={{ width: "100%", height: "100%", borderRadius: w * 0.085, overflow: "hidden", background: "#000" }}><Media name={name} /></div>
  </div>
);
const Wide: React.FC<{ name?: string; w?: number; v?: number; meta?: string }> = ({ name, w = 1040, v = 1, meta }) => (
  <div style={{ ...up(v, 60), position: "relative", width: w }}>
    {meta ? <div style={{ position: "absolute", right: 0, top: -46, fontSize: 26, color: "#cfd8ee", fontWeight: 600 }}>{meta}</div> : null}
    <div style={{ width: w, height: (w * 9) / 16, borderRadius: 22, overflow: "hidden", boxShadow: "0 30px 60px #0009, 0 0 0 2px #ffffff22", position: "relative" }}>
      <Media name={name} />
      {/* 모서리 표시 (제작사례 HUD) */}
      {[["left", "top"], ["right", "top"], ["left", "bottom"], ["right", "bottom"]].map(([x, y], i) => (
        <div key={i} style={{ position: "absolute", [x]: 18, [y]: 18, width: 34, height: 34, [`border${y === "top" ? "Top" : "Bottom"}`]: "3px solid #ffffffaa", [`border${x === "left" ? "Left" : "Right"}`]: "3px solid #ffffffaa" } as React.CSSProperties} />
      ))}
    </div>
  </div>
);
const Label: React.FC<{ it?: Item; v: number }> = ({ it, v }) => !it ? null : (
  <div style={{ ...up(v, 20), textAlign: "center", marginTop: 22 }}>
    <div style={{ fontSize: 36, fontWeight: 800, color: G }}>{it.label}</div>
    {it.note ? <div style={{ fontSize: 26, color: "#cfd8ee", marginTop: 4 }}>{it.note}</div> : null}
  </div>
);
// 단계 목록: 장면 동안 하나씩 켜지고, 지나간 건 흐려짐 (제작사례 '오프닝 타이틀 모션 → 챕터 전환 …')
const Steps: React.FC<{ items: Item[]; len: number; w?: number }> = ({ items, len, w = 640 }) => {
  const { f, s } = useK();
  const gap = (len * 0.72) / Math.max(1, items.length);
  return (
    <div style={{ display: "grid", gap: 34, width: w }}>
      {items.map((it, i) => {
        const at = 10 + i * gap, v = s(at), cur = f >= at && (i === items.length - 1 || f < at + gap);
        return (
          <div key={i} style={{ display: "flex", gap: 22, alignItems: "flex-start", opacity: f < at ? 0 : cur ? 1 : 0.6, transform: `translateX(${(1 - v) * 60}px)` }}>
            <div style={{ width: 54, height: 54, borderRadius: 27, flex: "none", background: cur ? G : "#2ee6a833", color: "#06221a", display: "grid", placeItems: "center", fontSize: 30, fontWeight: 900 }}>{i + 1}</div>
            <div><div style={{ fontSize: 42, fontWeight: 800, color: INK }}>{it.label}</div>{it.note ? <div style={{ fontSize: 27, color: MUTE, marginTop: 6 }}>{it.note}</div> : null}</div>
          </div>
        );
      })}
    </div>
  );
};
const Head: React.FC<{ s: Slide; size?: number; align?: "center" | "left" }> = ({ s, size = 110, align = "center" }) => {
  const { s: sp } = useK();
  return (
    <div style={{ textAlign: align }}>
      {s.kicker ? <div style={{ ...up(sp(0)), fontSize: 38, color: MUTE, fontWeight: 700, marginBottom: 14 }}><Rich t={s.kicker} /></div> : null}
      <div style={{ ...up(sp(4, { damping: 12, stiffness: 140 }), 60), fontSize: size, fontWeight: 900, color: INK, letterSpacing: -2, lineHeight: 1.18, whiteSpace: "pre-line" }}><Rich t={s.title} /></div>
      {s.sub ? <div style={{ ...up(sp(12)), fontSize: 40, color: "#cfd8ee", fontWeight: 600, marginTop: 22 }}><Rich t={s.sub} /></div> : null}
    </div>
  );
};
const Card: React.FC<{ it: Item; v: number; w?: number }> = ({ it, v, w = 300 }) => (
  <div style={{ ...up(v, 60), width: w, padding: "34px 20px", borderRadius: 28, textAlign: "center", background: it.hot ? "#ff5c7a1a" : "#ffffff0d", border: `3px solid ${it.hot ? HOT : "#ffffff22"}`, boxShadow: it.hot ? `0 0 40px ${HOT}55` : "none" }}>
    <div style={{ fontSize: 92, lineHeight: 1.1 }}>{it.icon}</div>
    <div style={{ fontSize: 40, fontWeight: 800, color: it.hot ? HOT : INK, marginTop: 14 }}>{it.label}</div>
    {it.note ? <div style={{ fontSize: 28, color: MUTE, marginTop: 8 }}>{it.note}</div> : null}
  </div>
);

const Scene: React.FC<{ s: Slide; len: number }> = ({ s, len }) => {
  const { f, fps, s: sp } = useK();
  const items = s.items || [], m = s.media || [], lb = s.labels || [];
  switch (s.type) {
    case "icons":
      return <div><Head s={s} size={80} /><div style={{ display: "flex", gap: 40, justifyContent: "center", marginTop: 70 }}>{items.map((it, i) => <Card key={i} it={it} v={sp(14 + i * 8)} />)}</div></div>;
    case "stat": {
      const p = interpolate(f, [8, 8 + fps * 1.4], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
      const n = Math.round((s.value || 0) * (1 - Math.pow(1 - p, 3))), R = 190, C = 2 * Math.PI * R;
      return (
        <div style={{ display: "flex", alignItems: "center", gap: 90 }}>
          <div style={{ position: "relative", width: 460, height: 460 }}>
            <svg width="460" height="460" style={{ transform: "rotate(-90deg)" }}>
              <circle cx="230" cy="230" r={R} stroke="#ffffff14" strokeWidth="30" fill="none" />
              <circle cx="230" cy="230" r={R} stroke={G} strokeWidth="30" fill="none" strokeLinecap="round" strokeDasharray={C} strokeDashoffset={C * (1 - (s.ring ?? 1) * p)} style={{ filter: `drop-shadow(0 0 14px ${G})` }} />
            </svg>
            <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", fontSize: (s.value || 0).toLocaleString().length > 3 ? 104 : 150, fontWeight: 900, color: INK, letterSpacing: -4 }}>
              <span>{n.toLocaleString()}<span style={{ fontSize: 70, color: G }}>{s.unit}</span></span>
            </div>
          </div>
          <div style={{ maxWidth: 820 }}>
            {s.kicker ? <div style={{ ...up(sp(10)), fontSize: 40, color: MUTE, fontWeight: 700 }}><Rich t={s.kicker} /></div> : null}
            <div style={{ ...up(sp(16), 50), fontSize: 84, fontWeight: 900, color: INK, letterSpacing: -2, lineHeight: 1.2, marginTop: 12, whiteSpace: "pre-line" }}><Rich t={s.title} /></div>
            {s.pill ? <div style={{ ...up(sp(26)), display: "inline-block", marginTop: 26, fontSize: 30, fontWeight: 800, color: Y, border: `2px solid ${Y}`, borderRadius: 99, padding: "8px 22px" }}>{s.pill}</div> : null}
          </div>
        </div>
      );
    }
    case "equation": {
      const box = (t: string, v: number, hot: boolean) => <div style={{ ...up(v, 50), padding: "50px 64px", borderRadius: 32, fontSize: 74, fontWeight: 900, color: hot ? G : INK, border: `4px solid ${hot ? G : "#ffffff30"}`, background: hot ? "#2ee6a814" : "#ffffff0a", boxShadow: hot ? `0 0 50px ${G}44` : "none", whiteSpace: "pre-line", textAlign: "center" }}>{t}</div>;
      return (
        <div style={{ textAlign: "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 60, justifyContent: "center" }}>
            {box(s.left || "", sp(4), false)}
            <div style={{ fontSize: 130, fontWeight: 900, color: G, transform: `scale(${sp(14, { damping: 8, stiffness: 200 })})` }}>=</div>
            {box(s.right || "", sp(22), true)}
          </div>
          {s.sub ? <div style={{ ...up(sp(32)), fontSize: 44, color: "#cfd8ee", fontWeight: 600, marginTop: 56 }}><Rich t={s.sub} /></div> : null}
        </div>
      );
    }
    case "phone": // 왼쪽 제목 + 차례로 켜지는 단계, 오른쪽 폰 속 실제 영상 (제작사례 '홍보 쇼츠 연간 구독 납품')
      return (
        <div style={{ display: "flex", alignItems: "center", gap: 150, width: 1640 }}>
          <div style={{ flex: 1 }}><Head s={s} size={84} align="left" /><div style={{ marginTop: 50 }}><Steps items={items} len={len} w={760} /></div></div>
          <div><Phone name={m[0]} w={360} v={sp(6)} /><Label it={lb[0]} v={sp(14)} /></div>
        </div>
      );
    case "media": // 16:9 실제 영상 + 오른쪽 단계 (제작사례 '품질은 결과물로 보여드립니다')
      return (
        <div style={{ display: "flex", alignItems: "center", gap: 70, width: 1720 }}>
          <Wide name={m[0]} w={1000} v={sp(4)} meta={s.meta} />
          <Steps items={items} len={len} w={640} />
        </div>
      );
    case "dual": // 같은 소재 가로 16:9 + 세로 9:16
      return (
        <div style={{ display: "flex", alignItems: "center", gap: 80 }}>
          <div><Wide name={m[0]} w={1040} v={sp(4)} /><Label it={lb[0]} v={sp(12)} /></div>
          <div><Phone name={m[1]} w={330} v={sp(12)} /><Label it={lb[1]} v={sp(20)} /></div>
        </div>
      );
    case "phones": // 폰 여러 대 (제작사례 '관광 홍보만이 아닙니다')
      return (
        <div style={{ textAlign: "center" }}>
          <Head s={s} size={70} />
          <div style={{ display: "flex", gap: 90, justifyContent: "center", marginTop: 46 }}>
            {m.map((n, i) => <div key={i}><Phone name={n} w={290} v={sp(10 + i * 8)} /><Label it={lb[i]} v={sp(18 + i * 8)} /></div>)}
          </div>
        </div>
      );
    case "page": { // 제작사례 '함께 알립니다' 구도 그대로 (대표 12/17: 이 구도가 이해 잘 됨): 왼쪽 실제 페이스북 화면 + '팔로워 12만명' 강조
      // → 가운데 폰(영상) → 오른쪽 유튜브·릴스 동시 업로드. media = [페이스북 화면(대문_2026-12/fb_page.png, 932×1150), 폰 영상]
      const draw = (d: number) => interpolate(f, [d, d + 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
      const bv = sp(len * 0.22, { damping: 9, stiffness: 180 }), l1 = draw(22), l2 = draw(len * 0.42), yv = sp(len * 0.42 + 6), rv = sp(len * 0.42 + 14);
      const line = (x1: number, y1: number, x2: number, y2: number, c: string, p: number) =>
        <line x1={x1} y1={y1} x2={x1 + (x2 - x1) * p} y2={y1 + (y2 - y1) * p} stroke={c} strokeWidth={5} strokeLinecap="round" style={{ filter: `drop-shadow(0 0 8px ${c})` }} />;
      const box = (t: React.ReactNode, sub: string, c: string, top: number, v: number) => (
        <div style={{ ...up(v, 40), position: "absolute", left: 1262, top, width: 518, height: 198, borderRadius: 24, border: `3px solid ${c}`, background: `${c}22`, boxShadow: `0 0 40px ${c}33`, display: "grid", placeContent: "center", textAlign: "center" }}>
          <div style={{ fontSize: 66, fontWeight: 900, color: INK, display: "flex", alignItems: "center", gap: 18, justifyContent: "center" }}>{t}</div>
          <div style={{ fontSize: 30, fontWeight: 700, color: "#d6dcef", marginTop: 6 }}>{sub}</div>
        </div>
      );
      return (
        <div style={{ position: "absolute", left: 0, top: 0, width: 1920, height: 1080 }}>
          <div style={{ position: "absolute", left: 0, right: 0, top: 66 }}><Head s={s} size={62} /></div>
          <svg width={1920} height={1080} style={{ position: "absolute", left: 0, top: 0 }}>
            {line(640, 520, 826, 545, G, l1)}{line(1162, 485, 1262, 452, "#ff4d5e", l2)}{line(1162, 645, 1262, 685, "#d94fc0", l2)}
          </svg>
          {/* 12/18 대표: 페이스북 화면도 가운데 폰과 같은 크기의 휴대폰 틀에 (위 = 실제 페이지 화면, 아래 = 우리 실제 쇼츠 썸네일) */}
          <div style={{ ...up(sp(6), 50), position: "absolute", left: 300, top: 190 }}>
            <div style={{ position: "absolute", left: 0, right: 0, top: -46, fontSize: 28, fontWeight: 800, color: "#6fa8ff", textAlign: "center", whiteSpace: "nowrap" }}>실제 페이스북 페이지 화면</div>
            <div style={{ width: 340, height: 663, borderRadius: 41, background: "#1a1f2e", padding: 13.6, boxShadow: "0 30px 60px #0009, 0 0 0 3px #2f7bff, 0 0 50px #2f7bff88" }}>
              <div style={{ position: "relative", width: "100%", height: "100%", borderRadius: 29, overflow: "hidden", background: "#fff" }}>
                <Media name={m[0]} style={{ height: "auto", display: "block" }} />
                <div style={{ display: "flex", gap: 16, padding: "10px 14px 8px", fontSize: 17, fontWeight: 800, color: "#65676b", borderTop: "1px solid #e4e6eb" }}>
                  <span>게시물</span><span style={{ color: "#1877f2", borderBottom: "3px solid #1877f2", paddingBottom: 4 }}>릴스</span><span>사진</span>
                </div>
                <div style={{ display: "flex", gap: 3, padding: "0 3px" }}>
                  {[th1, th2, th3].map((t, i) => <Img key={i} src={t} style={{ width: "33.3%", aspectRatio: "9 / 16", objectFit: "cover", borderRadius: 4 }} />)}
                </div>
                <div style={{ position: "absolute", left: 90, top: 345, width: 178, height: 32, borderRadius: 7, border: `4px solid ${Y}`, opacity: bv, boxShadow: `0 0 16px ${Y}` }} />
              </div>
            </div>
          </div>
          {s.badge ? <div style={{ position: "absolute", left: 150, top: 640, fontSize: 58, fontWeight: 900, color: "#111", background: "#fff", border: `6px solid ${Y}`, borderRadius: 22, padding: "18px 34px", whiteSpace: "nowrap", transform: `scale(${bv})`, transformOrigin: "30% 50%", boxShadow: `0 0 40px ${Y}88, 0 16px 34px #0009` }}>{s.badge}</div> : null}
          <div style={{ position: "absolute", left: 822, top: 190 }}><Phone name={m[1]} w={340} v={sp(14)} /></div>
          {box(<><Img src={ytLogo} style={{ height: 62 }} />유튜브</>, "쇼츠 동시 업로드", "#ff4d5e", 270, yv)}
          {box(<><Img src={igLogo} style={{ height: 66 }} />릴스</>, "인스타그램 동시 업로드", "#d94fc0", 660, rv)}
        </div>
      );
    }
    case "reports": // 실제 보고서 화면 여러 장
      return (
        <div style={{ textAlign: "center" }}>
          <Head s={s} size={74} />
          <div style={{ display: "flex", gap: 70, justifyContent: "center", alignItems: "flex-start", marginTop: 46 }}>
            {m.map((n, i) => (
              <div key={i} style={{ ...up(sp(10 + i * 10), 60), transform: `rotate(${(i - (m.length - 1) / 2) * 4}deg) translateY(${(1 - sp(10 + i * 10)) * 60}px)` }}>
                <div style={{ width: 400, height: 560, borderRadius: 20, overflow: "hidden", background: "#fff", boxShadow: "0 30px 60px #000a, 0 0 0 3px #ffffff33" }}><Media name={n} style={{ objectFit: "cover", objectPosition: "top" }} /></div>
                <Label it={lb[i]} v={sp(20 + i * 10)} />
              </div>
            ))}
          </div>
        </div>
      );
    case "timeline": {
      const W = 1500, step = W / Math.max(1, items.length - 1);
      const p = interpolate(f, [10, 10 + items.length * 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
      return (
        <div>
          <Head s={s} size={84} />
          <div style={{ position: "relative", width: W, height: 300, marginTop: 90 }}>
            <div style={{ position: "absolute", left: 0, top: 60, height: 8, width: W, background: "#ffffff14", borderRadius: 4 }} />
            <div style={{ position: "absolute", left: 0, top: 60, height: 8, width: W * p, background: `linear-gradient(90deg, ${G}, ${Y})`, borderRadius: 4, boxShadow: `0 0 16px ${G}` }} />
            {items.map((it, i) => {
              const v = sp(10 + i * 10, { damping: 10, stiffness: 180 });
              return (
                <div key={i} style={{ position: "absolute", left: i * step - 110, top: 0, width: 220, textAlign: "center", opacity: Math.min(1, v * 1.5) }}>
                  <div style={{ width: 128, height: 128, margin: "0 auto", borderRadius: 64, background: "#0c1a36", border: `5px solid ${it.hot ? HOT : G}`, display: "grid", placeItems: "center", fontSize: 62, transform: `scale(${0.4 + 0.6 * v})` }}>{it.icon}</div>
                  <div style={{ fontSize: 38, fontWeight: 800, color: it.hot ? HOT : INK, marginTop: 20 }}>{i + 1}. {it.label}</div>
                  {it.note ? <div style={{ fontSize: 27, color: MUTE, marginTop: 6 }}>{it.note}</div> : null}
                </div>
              );
            })}
          </div>
        </div>
      );
    }
    case "end":
      return <div style={{ textAlign: "center" }}><Head s={s} size={120} />{s.badge ? <div style={{ ...up(sp(20)), display: "inline-block", marginTop: 50, fontSize: 46, fontWeight: 900, color: "#06221a", background: G, padding: "20px 50px", borderRadius: 99, boxShadow: `0 0 40px ${G}88` }}>{s.badge}</div> : null}</div>;
    default:
      return <Head s={s} size={150} />;
  }
};

// 아래 자막: 나레이션을 쉼표·마침표로 나눠 말하는 동안 차례로 (제작사례처럼 한 줄씩)
const Caption: React.FC<{ s: Slide; len: number }> = ({ s, len }) => {
  const { f, fps } = useK();
  const text = s.caption || s.nar || "";
  if (!text) return null;
  const parts = text.includes("|") ? text.split("|").map((p) => p.trim()) : text.split(/(?<=[,.?!])\s+/).reduce<string[]>((a, p) => (a.length && (a[a.length - 1] + p).length < 26 ? [...a.slice(0, -1), a[a.length - 1] + " " + p] : [...a, p]), []);
  const total = (s.narSec || len / fps - 0.9) * fps, start = 0.35 * fps, chars = parts.reduce((a, p) => a + p.length, 0);
  let acc = start, cur = parts[parts.length - 1];
  for (const p of parts) { const d = (p.length / chars) * total; if (f < acc + d) { cur = p; break; } acc += d; }
  return (
    <div style={{ position: "absolute", left: 0, right: 0, bottom: 52, textAlign: "center" }}>
      <span style={{ fontSize: 40, fontWeight: 700, color: "#fff", background: "#0a0f1ccc", padding: "14px 34px", borderRadius: 14, border: "1px solid #ffffff1a" }}>{cur}</span>
    </div>
  );
};

// 12/18 대표: 오른쪽 위 라벨이 "busanlocal" 이면 홈페이지 로고(흰 busan + 주황 local)에 글리치 — 평소엔 옅은 색 번짐, 약 1.5초마다 짧게 흔들림
const GlitchLogo: React.FC = () => {
  const f = useCurrentFrame(), t = f % 45, on = t < 5, j = on ? [3, -5, 4, -2, 0][t] : 0;
  const word = (dx: number, c?: string) => <><span style={{ color: c ?? "#fff" }}>busan</span><span style={{ color: c ?? "#ff7a2f" }}>local</span></>;
  const layer = (dx: number, c: string, clip: string) => <div style={{ position: "absolute", left: dx, top: 0, opacity: 0.8, clipPath: clip, mixBlendMode: "screen" }}>{word(dx, c)}</div>;
  return (
    <div style={{ position: "absolute", right: 60, top: 34, fontSize: 40, fontWeight: 900, letterSpacing: "-0.02em", transform: `translateX(${j}px) skewX(${on ? j * 2 : 0}deg)` }}>
      <div style={{ position: "relative" }}>
        {layer(on ? -6 : -2, "#00e5ff", on ? "inset(0 0 52% 0)" : "inset(0)")}
        {layer(on ? 6 : 2, "#ff2d6f", on ? "inset(48% 0 0 0)" : "inset(0)")}
        <div style={{ position: "relative" }}>{word(0)}</div>
      </div>
    </div>
  );
};

const Frame: React.FC<{ s: Slide; len: number; label?: string }> = ({ s, len, label }) => {
  const f = useCurrentFrame();
  const fade = interpolate(f, [0, 8, len - 8, len], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const tc = TONE[s.tone || "ok"];
  return (
    <AbsoluteFill style={{ fontFamily: FONT, opacity: fade }}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", paddingBottom: 70, paddingTop: s.tag ? 40 : 0 }}><Scene s={s} len={len} /></AbsoluteFill>
      {s.tag ? <div style={{ position: "absolute", left: 80, top: 56, fontSize: 28, fontWeight: 800, color: tc === Y ? "#2a2000" : "#fff", background: tc === Y ? Y : tc === HOT ? HOT : "#11a77a", padding: "8px 22px", borderRadius: 99 }}>{s.tag}</div> : null}
      {label === "busanlocal" ? <GlitchLogo /> : label ? <div style={{ position: "absolute", right: 60, top: 40, fontSize: 28, fontWeight: 800, color: "#cfd8ee" }}><Rich t={label} /></div> : null}
      <Caption s={s} len={len} />
    </AbsoluteFill>
  );
};

export const pptFrames = (slides: Slide[], fps: number) => slides.reduce((a, s) => a + Math.round(s.sec * fps), 0);

export const PptMotion: React.FC<PptProps> = ({ slides, label, fontFaces = [] }) => {
  const { fps } = useVideoConfig();
  const [handle] = useState(() => (fontFaces.length ? delayRender("ppt fonts") : null));
  useEffect(() => {
    if (handle === null) return;
    Promise.all(fontFaces.map(async (ff) => {
      try { document.fonts.add(await new FontFace(ff.family, `url(${staticFile(`fonts/${ff.file}`)})`, { weight: String(ff.weight) }).load()); } catch (e) { console.warn(e); }
    })).finally(() => continueRender(handle));
  }, [handle]);
  let at = 0;
  return (
    <AbsoluteFill>
      <Bg />
      {slides.map((s, i) => {
        const len = Math.round(s.sec * fps), from = at; at += len;
        return <Sequence key={i} from={from} durationInFrames={len}><Frame s={s} len={len} label={label} /></Sequence>;
      })}
    </AbsoluteFill>
  );
};
