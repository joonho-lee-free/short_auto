// 비주얼 스타일별 기본 전체 지시문
// - 이미지: 그 스타일 형태로 출력 + 주인공과 배경이 같은 질감·조명으로 자연스럽게 묻어나도록
// - 영상: 그 스타일에 맞는 움직임 질감 + 주인공 외형 유지
// 제작 설정의 "이미지/영상 AI 전체 지시문" 칸에 자동으로 채워지고, 모든 씬 프롬프트 끝에 붙습니다.

export interface StyleDirective {
  readonly image: string;
  readonly video: string;
}

export const STYLE_DIRECTIVES: Readonly<Record<string, StyleDirective>> = {
  claymation: {
    image:
      "Everything in the frame is a handcrafted claymation miniature set: the protagonist and the entire background are sculpted from the same matte plasticine with visible fingerprints and tool marks, sharing one soft studio key light and creamy bokeh, so the character sits naturally inside the diorama. Keep the protagonist's clay face, hair and outfit identical to the reference.",
    video:
      "Stop-motion claymation movement at about 12 fps with slight frame-to-frame clay jitter, small handmade imperfections, gentle miniature-set camera moves; the protagonist's clay face, hair and outfit stay identical throughout, no morphing into realistic humans."
  },
  vintage_anime: {
    image:
      "Hand-drawn 1980s-90s cel animation look: the protagonist and the hand-painted watercolor background share the same warm film grain, line weight and color palette so the character blends naturally into the scene. Keep the protagonist's face, hairstyle and outfit identical to the reference.",
    video:
      "Limited 2D cel animation motion with subtle held frames, gentle pans across the painted background, soft film grain flicker; keep the protagonist's design on-model in every frame."
  },
  ai_composite: {
    image:
      "Photorealistic live-action cinematography: the protagonist is lit by the same motivated light sources as the real environment, with matching color temperature, contact shadows and depth of field so the character looks physically present in the location. Keep the protagonist's face and outfit identical to the reference.",
    video:
      "Natural cinematic live-action motion with realistic physics, steady gimbal or dolly camera, consistent lighting between shots; the protagonist's face and outfit stay identical, no warping."
  },
  pixar_3d: {
    image:
      "Stylized 3D animated feature look: the protagonist and the environment share the same subsurface-scattered materials, soft global illumination and color grading so the character feels part of the same rendered world. Keep the protagonist's model, proportions and outfit identical to the reference.",
    video:
      "Smooth 3D character animation with squash-and-stretch acting, expressive faces and fluid camera moves; keep the character model and outfit consistent in every frame."
  },
  korean_webtoon: {
    image:
      "High-quality Korean webtoon panel: the protagonist and the background are drawn with the same crisp linework and digital cel coloring under one lighting mood so the character blends into the panel. Keep the protagonist's face, hair and outfit identical to the reference.",
    video:
      "Webtoon-style motion comic animation: subtle parallax between character and background layers, gentle zooms, light particle effects; keep the protagonist's drawing consistent."
  },
  cyberpunk: {
    image:
      "Neon cyberpunk scene: the protagonist is lit by the same neon signs and holographic light of the environment, with rain-slick reflections on both character and street so they blend naturally. Keep the protagonist's face and outfit identical to the reference.",
    video:
      "Moody sci-fi camera drift through neon light, flickering signs, falling rain and reflections; keep the protagonist's face and outfit consistent."
  },
  oriental_ink: {
    image:
      "East Asian ink-wash painting: the protagonist and the landscape are painted with the same brush strokes, ink gradients and paper texture under warm lantern light so the figure melts into the scene. Keep the protagonist's face and attire identical to the reference.",
    video:
      "Slow painterly motion with drifting mist, ink bleeding transitions and gentle scroll-like camera pans; keep the protagonist's appearance consistent."
  }
};

export function styleDirective(styleId: string | null | undefined): StyleDirective | null {
  if (!styleId) return null;
  return STYLE_DIRECTIVES[styleId] ?? null;
}
