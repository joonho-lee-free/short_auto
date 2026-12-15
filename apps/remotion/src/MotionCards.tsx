import React, { useEffect, useState } from "react";
import {
  AbsoluteFill, OffthreadVideo, Sequence, continueRender, delayRender, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";

/** 🏷️ 모션 카드: place = 📍장소(이름+주소) · person = 👤인물(이름+직함) · slogan = 큰 강조 문구 */
export interface MotionCard {
  type: "place" | "person" | "slogan" | "quote" | "rank";
  title: string;
  sub?: string;
  t0: number; // 초
  t1: number;
}

export interface CardsOverlayProps {
  videoSrc: string;
  cards: MotionCard[];
  durationInFrames: number;
  width?: number;
  height?: number;
  fontFaces?: { family: string; weight: number; file: string }[];
}

const FONT = 'Pretendard, "Malgun Gothic", sans-serif';
const ACCENT = "#ff4d6d";

// 들어오기(spring) × 나가기(마지막 0.3초 페이드)
const useInOut = (len: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame, fps, config: { damping: 14, stiffness: 120 } });
  const exit = interpolate(frame, [len - fps * 0.3, len], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return { frame, fps, enter, exit };
};

const PlaceCard: React.FC<{ c: MotionCard; len: number }> = ({ c, len }) => {
  const { frame, fps, enter, exit } = useInOut(len);
  const drop = spring({ frame, fps, config: { damping: 9, stiffness: 160 } }); // 핀이 톡 떨어짐
  const reveal = spring({ frame: frame - 6, fps, config: { damping: 18 } }); // 글자 상자 밀려 나옴
  return (
    <div style={{ position: "absolute", left: 50, top: "15%", display: "flex", alignItems: "center", opacity: exit }}>
      <svg width="132" height="168" viewBox="0 0 24 30" style={{ transform: `translateY(${(1 - drop) * -260}px)`, filter: "drop-shadow(0 6px 10px rgba(0,0,0,.5))", zIndex: 2 }}>
        <path d="M12 0C5.4 0 0 5.3 0 11.8 0 20.6 12 30 12 30s12-9.4 12-18.2C24 5.3 18.6 0 12 0z" fill={ACCENT} />
        <circle cx="12" cy="11.5" r="4.6" fill="#fff" />
      </svg>
      <div style={{ overflow: "hidden", marginLeft: -18, clipPath: `inset(0 ${(1 - reveal) * 100}% 0 0)` }}>
        <div style={{ background: "rgba(255,255,255,.95)", borderRadius: 26, padding: "22px 40px 22px 44px", boxShadow: "0 10px 30px rgba(0,0,0,.35)", fontFamily: FONT }}>
          <div style={{ fontSize: 82, fontWeight: 900, color: "#111", letterSpacing: -2, whiteSpace: "nowrap" }}>{c.title}</div>
          {c.sub ? <div style={{ fontSize: 46, fontWeight: 700, color: "#555", marginTop: 4, whiteSpace: "nowrap", opacity: enter }}>{c.sub}</div> : null}
        </div>
      </div>
    </div>
  );
};

const PersonCard: React.FC<{ c: MotionCard; len: number }> = ({ c, len }) => {
  const { enter, exit } = useInOut(len);
  return (
    <div style={{ position: "absolute", left: 0, bottom: "30%", display: "flex", opacity: exit, fontFamily: FONT, transform: `translateX(${(enter - 1) * 900}px)` }}>
      <div style={{ width: 22, background: ACCENT }} />
      <div style={{ background: "rgba(10,10,20,.82)", padding: "20px 48px 22px 32px" }}>
        <div style={{ fontSize: 70, fontWeight: 900, color: "#fff", letterSpacing: -2, whiteSpace: "nowrap" }}>{c.title}</div>
        {c.sub ? <div style={{ fontSize: 40, fontWeight: 700, color: "#ffd166", marginTop: 2, whiteSpace: "nowrap" }}>{c.sub}</div> : null}
      </div>
    </div>
  );
};

const SloganCard: React.FC<{ c: MotionCard; len: number }> = ({ c, len }) => {
  const { frame, fps, exit } = useInOut(len);
  const chars = Array.from(c.title);
  const size = chars.length > 10 ? 104 : 136;
  const line = spring({ frame: frame - chars.length * 2 - 4, fps, config: { damping: 20 } });
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: exit, fontFamily: FONT, paddingBottom: 240 }}>
      <div style={{ display: "flex", whiteSpace: "pre" }}>
        {chars.map((ch, i) => {
          const s = spring({ frame: frame - i * 2, fps, config: { damping: 10, stiffness: 180 } }); // 한 글자씩 튀어나옴
          return (
            <span key={i} style={{
              display: "inline-block", fontSize: size, fontWeight: 900, color: "#fff", letterSpacing: -3,
              transform: `translateY(${(1 - s) * 80}px) scale(${0.4 + 0.6 * s})`, opacity: Math.min(1, s * 1.5),
              WebkitTextStroke: "8px #000", paintOrder: "stroke fill", textShadow: "0 8px 24px rgba(0,0,0,.8)",
            }}>{ch}</span>
          );
        })}
      </div>
      <div style={{ height: 12, width: `${line * 60}%`, background: ACCENT, borderRadius: 6, marginTop: 8 }} />
      {c.sub ? <div style={{ fontSize: 52, fontWeight: 800, color: "#ffd166", marginTop: 18, opacity: line, WebkitTextStroke: "5px #000", paintOrder: "stroke fill" }}>{c.sub}</div> : null}
    </AbsoluteFill>
  );
};

/** 📖 책 속 한 문장: 종이 카드 위 문장이 천천히 떠오르고, 아래 작은 출처 */
const QuoteCard: React.FC<{ c: MotionCard; len: number }> = ({ c, len }) => {
  const { frame, fps, enter, exit } = useInOut(len);
  const words = c.title.split(" ");
  const src = interpolate(frame, [words.length * 4 + 6, words.length * 4 + 20], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", opacity: exit, fontFamily: FONT, paddingBottom: 120 }}>
      <div style={{
        width: "84%", background: "rgba(250,243,230,.94)", borderRadius: 18, padding: "56px 56px 44px", boxShadow: "0 18px 50px rgba(0,0,0,.45)",
        transform: `translateY(${(1 - enter) * 60}px) scale(${0.94 + 0.06 * enter})`, opacity: enter,
      }}>
        <div style={{ fontSize: 120, lineHeight: 0.6, color: "#c8a46a", fontFamily: "Georgia, serif" }}>“</div>
        <div style={{ fontSize: 66, fontWeight: 800, color: "#2b2118", lineHeight: 1.42, letterSpacing: -2, wordBreak: "keep-all" }}>
          {words.map((w, i) => {
            const s = interpolate(frame, [i * 4, i * 4 + 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
            return <span key={i} style={{ opacity: s, display: "inline-block", transform: `translateY(${(1 - s) * 18}px)`, marginRight: 16 }}>{w}</span>;
          })}
        </div>
        {c.sub ? <div style={{ fontSize: 36, fontWeight: 600, color: "#8a7560", marginTop: 26, textAlign: "right", opacity: src }}>— {c.sub}</div> : null}
      </div>
    </AbsoluteFill>
  );
};

/** 🏆 순위판: 영상 처음부터 왼쪽에 1~N 칸, 순위 카드 씬이 시작될 때 그 칸에 이름이 톡 (가장 최근 이름은 노란색) */
const RANK_COLOR = ["#ffd54a", "#e6e6e6", "#e0a060"];
const RankBoard: React.FC<{ ranks: MotionCard[] }> = ({ ranks }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const k = height / 1920;
  const at = (c: MotionCard) => Math.round(c.t0 * fps);
  const rankOf = (c: MotionCard) => Math.min(10, Math.max(1, parseInt(c.sub || "", 10) || 1));
  const n = Math.max(5, ...ranks.map(rankOf));
  const shown = ranks.filter((c) => frame >= at(c));
  const latest = shown.length ? shown.reduce((a, b) => (at(b) > at(a) ? b : a)) : null;
  return (
    <div style={{ position: "absolute", left: 46 * k, top: "61%", fontFamily: FONT }}>
      {Array.from({ length: n }, (_, i) => {
        const c = shown.filter((x) => rankOf(x) === i + 1).pop();
        const pop = c ? spring({ frame: frame - at(c), fps, config: { damping: 10, stiffness: 170 } }) : 0;
        const stroke = { WebkitTextStroke: `${7 * k}px #000`, paintOrder: "stroke fill", textShadow: "0 6px 16px rgba(0,0,0,.7)" } as const;
        return (
          <div key={i} style={{ display: "flex", alignItems: "baseline", height: 104 * k, whiteSpace: "nowrap" }}>
            <span style={{ fontSize: 84 * k, fontWeight: 900, color: RANK_COLOR[i] ?? "#fff", width: 92 * k, ...stroke }}>{i + 1}.</span>
            {c ? <span style={{ fontSize: 70 * k, fontWeight: 900, letterSpacing: -2 * k, color: c === latest ? "#ffe14d" : "#fff",
              display: "inline-block", transformOrigin: "left center", transform: `scale(${0.3 + 0.7 * pop})`, opacity: Math.min(1, pop * 1.5), ...stroke }}>{c.title}</span> : null}
          </div>
        );
      })}
    </div>
  );
};

const CARD = { place: PlaceCard, person: PersonCard, slogan: SloganCard, quote: QuoteCard };

/** 합친 영상(소리 포함) 위에 모션 카드만 얹는 컴포지션 */
export const CardsOverlay: React.FC<CardsOverlayProps> = ({ videoSrc, cards, fontFaces = [] }) => {
  const { fps } = useVideoConfig();
  const ranks = cards.filter((c) => c.type === "rank");
  const [handle] = useState(() => (fontFaces.length ? delayRender("card fonts") : null));
  useEffect(() => {
    if (handle === null) return;
    Promise.all(fontFaces.map(async (f) => {
      try {
        const face = new FontFace(f.family, `url(${staticFile(`fonts/${f.file}`)})`, { weight: String(f.weight) });
        document.fonts.add(await face.load());
      } catch (e) { console.warn(`[fonts] ${f.file}`, e); }
    })).finally(() => continueRender(handle));
  }, [handle]);

  return (
    <AbsoluteFill style={{ backgroundColor: "#000" }}>
      <OffthreadVideo src={staticFile(videoSrc)} style={{ width: "100%", height: "100%" }} />
      {ranks.length ? <Sequence from={0} durationInFrames={Math.max(1, Math.round(Math.max(...ranks.map((c) => c.t1)) * fps))}><RankBoard ranks={ranks} /></Sequence> : null}
      {cards.map((c, i) => {
        if (c.type === "rank") return null;
        const Comp = CARD[c.type];
        const from = Math.round((c.t0 + 0.15) * fps);
        const len = Math.max(fps, Math.round(Math.min(c.t1 - c.t0 - 0.15, c.type === "quote" ? 9 : 3.5) * fps));
        return Comp ? <Sequence key={i} from={from} durationInFrames={len}><Comp c={c} len={len} /></Sequence> : null;
      })}
    </AbsoluteFill>
  );
};
