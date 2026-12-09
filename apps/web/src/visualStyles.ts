export interface VisualStylePreset {
  readonly id: string;
  readonly label: string;
  readonly badge: string;
  readonly promptHint: string;
}

export const STUDIO_VISUAL_STYLES: readonly VisualStylePreset[] = [
  {
    id: "vintage_anime",
    label: "🎌 일본 빈티지 애니메이션",
    badge: "80~90년대 셀 애니",
    promptHint:
      "Japanese vintage retro anime style, vertical 9:16 portrait, 1980s-1990s hand-drawn cel animation aesthetic, nostalgic warm film grain, hand-painted anime background, soft cel shading",
  },
  {
    id: "claymation",
    label: "🧸 클레이 점토 애니메이션",
    badge: "3D 스톱모션 점토",
    promptHint:
      "Claymation style vertical 9:16 portrait, macro photography, handcrafted miniature plasticine clay figurines with visible fingerprints, soft studio directional lighting, creamy background bokeh",
  },
  {
    id: "ai_composite",
    label: "🎬 AI 실사 시네마틱 합성",
    badge: "초고화질 실사/합성",
    promptHint:
      "Photorealistic AI cinematic composite vertical 9:16 portrait, ultra-detailed live-action film photography, dramatic volumetric studio lighting, 8k RAW cinema camera aesthetic, shallow depth of field",
  },
  {
    id: "pixar_3d",
    label: "✨ 3D 픽사/디즈니 스타일",
    badge: "3D 캐릭터 애니",
    promptHint:
      "3D Pixar and Disney animation style, vertical 9:16 portrait, expressive stylized 3D characters, subsurface scattering, vibrant cinematic studio lighting, Octane render",
  },
  {
    id: "korean_webtoon",
    label: "📚 한국 고화질 웹툰/만화",
    badge: "웹툰 일러스트",
    promptHint:
      "High-quality Korean webtoon manhwa illustration style, vertical 9:16 portrait, sharp dynamic linework, dramatic digital cel coloring, glowing atmospheric lighting",
  },
  {
    id: "cyberpunk",
    label: "🌆 사이버펑크 네온 SF",
    badge: "미래 네온 감성",
    promptHint:
      "Cyberpunk futuristic neon aesthetic, vertical 9:16 portrait, rain-slicked reflections, holographic lighting, high-contrast cinematic sci-fi mood",
  },
  {
    id: "oriental_ink",
    label: "🖌️ 동양 수묵 담채화/시대극",
    badge: "전통 시대극 감성",
    promptHint:
      "Traditional East Asian ink wash painting and cinematic historical illustration style, vertical 9:16 portrait, expressive brushwork, atmospheric mist and warm lantern glow",
  },
  {
    id: "custom",
    label: "✍️ 직접 스타일 입력",
    badge: "커스텀 프롬프트",
    promptHint: "",
  },
];
