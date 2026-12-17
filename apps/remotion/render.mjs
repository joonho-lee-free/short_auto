import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";
import path from "node:path";
import fs from "node:fs";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

async function main() {
  const args = process.argv.slice(2);
  let propsPath = null;
  let outputPath = null;

  for (const arg of args) {
    if (arg.startsWith("--props=")) {
      propsPath = arg.replace("--props=", "");
    } else if (arg.startsWith("--output=")) {
      outputPath = arg.replace("--output=", "");
    }
  }

  if (!propsPath || !outputPath) {
    console.error("Usage: node render.mjs --props=<props.json> --output=<output.mp4>");
    process.exit(1);
  }

  const rawProps = JSON.parse(fs.readFileSync(propsPath, "utf-8"));
  console.log(`[Remotion] Loaded props from ${propsPath}`);
  console.log(`[Remotion] Target output: ${outputPath}`);
  console.log(`[Remotion] Video frames: ${rawProps.durationInFrames}, Subtitles count: ${rawProps.subtitles?.length || 0}`);

  console.log("[Remotion] Bundling React composition...");
  const entryPoint = path.resolve(__dirname, "src/index.ts");
  const projectRoot = path.resolve(__dirname, "../../");

  // Stage only the required media files into an isolated publicDir to avoid copying node_modules/symlinks on Windows
  const stagedPublicDir = path.join(path.dirname(path.resolve(propsPath)), "_remotion_public");
  fs.rmSync(stagedPublicDir, { recursive: true, force: true });
  fs.mkdirSync(stagedPublicDir, { recursive: true });

  const stageMediaFile = (relOrAbsPath, targetName) => {
    if (!relOrAbsPath) return undefined;
    const srcAbs = path.isAbsolute(relOrAbsPath)
      ? relOrAbsPath
      : path.resolve(projectRoot, relOrAbsPath);
    if (!fs.existsSync(srcAbs)) return undefined;
    const ext = path.extname(srcAbs) || "";
    const fileName = `${targetName}${ext}`;
    fs.copyFileSync(srcAbs, path.join(stagedPublicDir, fileName));
    return fileName;
  };

  const stagedProps = {
    ...rawProps,
    videoSrc: stageMediaFile(rawProps.videoSrc, "video") || rawProps.videoSrc,
    audioSrc: stageMediaFile(rawProps.audioSrc, "audio") || rawProps.audioSrc,
    bgmSrc: stageMediaFile(rawProps.bgmSrc, "bgm"),
  };

  // 🎞️ 장면 자료(영상·사진): assets [{path, name}] → public/<name> (PptMotion 등)
  for (const a of rawProps.assets || []) {
    if (a?.path && a?.name && fs.existsSync(a.path)) fs.copyFileSync(a.path, path.join(stagedPublicDir, a.name));
  }

  // 🔤 프로젝트 폰트 폴더(short_auto/fonts)의 자막 글꼴을 public/fonts 로 복사 (컴포지션이 @font-face 로 불러옴)
  const faces = rawProps.fontFaces || rawProps.subtitleStyle?.fontFaces || [];
  const fontsDir = rawProps.fontsDir || rawProps.subtitleStyle?.fontsDir;
  if (faces.length && fontsDir && fs.existsSync(fontsDir)) {
    fs.mkdirSync(path.join(stagedPublicDir, "fonts"), { recursive: true });
    for (const f of faces) {
      const src = path.join(fontsDir, f.file);
      if (fs.existsSync(src)) fs.copyFileSync(src, path.join(stagedPublicDir, "fonts", f.file));
    }
    console.log(`[Remotion] Fonts staged: ${faces.map((f) => f.file).join(", ")}`);
  }

  const bundleLocation = await bundle({
    entryPoint,
    publicDir: stagedPublicDir,
  });

  const compositionId = rawProps.compositionId || "ShortsVideo";
  console.log(`[Remotion] Selecting composition '${compositionId}'...`);
  const composition = await selectComposition({
    serveUrl: bundleLocation,
    id: compositionId,
    inputProps: stagedProps,
  });

  console.log(`[Remotion] Rendering ${composition.durationInFrames} frames (${(composition.durationInFrames / 24).toFixed(1)}s)...`);
  const startTime = Date.now();

  await renderMedia({
    composition,
    serveUrl: bundleLocation,
    codec: "h264",
    outputLocation: path.resolve(outputPath),
    inputProps: stagedProps,
    concurrency: null, // CPU 코어 자동 최적화
    onProgress: ({ progress }) => {
      const pct = Math.round(progress * 100);
      if (pct % 10 === 0) {
        process.stdout.write(`\r[Remotion] Progress: ${pct}%`);
      }
    },
  });

  const durationSec = ((Date.now() - startTime) / 1000).toFixed(1);
  console.log(`\n[Remotion] ✅ Successfully rendered to ${outputPath} in ${durationSec}s`);
}

main().catch((err) => {
  console.error("[Remotion] Render failed:", err);
  process.exit(1);
});
