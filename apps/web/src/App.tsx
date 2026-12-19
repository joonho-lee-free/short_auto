import { useEffect, useMemo, useState } from "react";

import {
  addDirectReference,
  alignSubtitlesAndScenes,
  createProject,
  setProjectKind,
  extractReferenceAudio,
  fetchProductionState,
  fetchScriptsState,
  saveFinalScript,
  reviseFinalScript,
  createNewScript,
  undoFinalScript,
  fetchProjects,
  fetchReferenceState,
  fetchSettingsStatus,
  finalizeScript,
  generateAllSceneImages,
  generateConcepts,
  generateSceneImage,
  generateSceneVideo,
  passContinuityToNext,
  renderShorts,
  generateScriptCandidates,
  generateTtsAudio,
  getProject,
  regenerateSceneWithFeedback,
  runReferenceAnalysis,
  runReferenceStt,
  searchReferences,
  selectScriptCandidate,
  selectReference,
  updateProject,
  renameProjectFolder,
  deleteProject,
  renameAllProjectFolders,
  migrateLocalProjectKeys,
  updateScenePrompts
} from "./api";
import { CandidateDraftsPanel } from "./components/CandidateDraftsPanel";
import { FinalScriptPanel } from "./components/FinalScriptPanel";
import { CollapsibleSection } from "./components/CollapsibleSection";
import { REQUIRED_API_VERSION, fetchApiVersion } from "./apiVersion";
import { ProductionPanel } from "./components/ProductionPanel";
import { ProductionSetupPanel } from "./components/ProductionSetupPanel";
import { ShopReferenceBlock } from "./components/CutTools";
import { KIND_META, KindBadge, ProjectDashboard, SampleView, kindOf } from "./components/ProjectDashboard";
import { shoppingApi } from "./shoppingApi";
import { ProjectWorkflow } from "./components/ProjectWorkflow";
import { ReferenceAnalysisPanel } from "./components/ReferenceAnalysisPanel";
import { ReferenceSearchPanel } from "./components/ReferenceSearchPanel";
import { ReferenceTranscriptPanel } from "./components/ReferenceTranscriptPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import { TemplateStudioPanel } from "./components/TemplateStudioPanel";
import { ShopResearch, ShoppingPage, ShoppingUploadSection } from "./components/ShoppingPage";
import { BlogPage } from "./components/BlogPage";
import { SchedulePage } from "./components/SchedulePage";
import type {
  ProductionState,
  Project,
  ProjectKind,
  ReferenceSearchPayload,
  ReferenceState,
  ScriptsState,
  SettingsStatus,
  VideoSceneItem
} from "./types";

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat("ko-KR", {
    dateStyle: "medium",
    timeStyle: "short"
  }).format(date);
}

function folderErrorText(reason: unknown): string {
  const raw = reason instanceof Error ? reason.message : String(reason);
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    if (typeof parsed.detail === "string") return parsed.detail;
  } catch {
    /* 그대로 */
  }
  if (/not found/i.test(raw)) return "새 기능이 아직 서버에 안 켜졌어요. Ctrl+C 후 pnpm dev 로 다시 시작해 주세요.";
  return raw;
}


/** #studio?project=<id> 의 프로젝트 id (쇼핑 쇼츠 ⑨ 다듬기에서 연결) */
function hashProjectId(): string | null {
  const m = window.location.hash.match(/[?&]project=([^&]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export default function App() {
  const [projects, setProjects] = useState<readonly Project[]>([]);
  const [folderNotice, setFolderNotice] = useState<string | null>(null);
  const [isRenamingFolders, setIsRenamingFolders] = useState(false);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [referenceState, setReferenceState] = useState<ReferenceState | null>(null);
  const [scriptsState, setScriptsState] = useState<ScriptsState | null>(null);

  // 🔌 API 서버 버전 확인 (코드를 바꾼 뒤 서버를 재시작하지 않으면 새 기능이 동작하지 않음)
  const [apiVersion, setApiVersion] = useState<number | null | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    const check = async () => {
      const v = await fetchApiVersion();
      if (alive) setApiVersion(v);
    };
    void check();
    const timer = window.setInterval(check, 20000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);
  const apiOutdated = apiVersion !== undefined && (apiVersion === null || apiVersion < REQUIRED_API_VERSION);

  // 📁 패널 접기/펼치기 (이 브라우저에 기억)
  const SECTION_IDS = [
    "reference", "workflow", "transcript", "analysis", "candidates",
    "final-script", "setup", "production", "settings", "jobs", "files", "shopping", "shop-upload"
  ];
  const [collapsedSections, setCollapsedSections] = useState<Record<string, boolean>>(() => {
    try {
      return JSON.parse(window.localStorage.getItem("shortsAuto.collapsedSections") || "{}") as Record<string, boolean>;
    } catch {
      return {};
    }
  });
  function saveCollapsed(next: Record<string, boolean>) {
    setCollapsedSections(next);
    try {
      window.localStorage.setItem("shortsAuto.collapsedSections", JSON.stringify(next));
    } catch {
      // 저장 실패는 무시 (접힘 상태만 기억 안 됨)
    }
  }
  const isCollapsed = (id: string) => Boolean(collapsedSections[id]);
  const toggleSection = (id: string) => saveCollapsed({ ...collapsedSections, [id]: !collapsedSections[id] });
  const setAllSections = (collapsed: boolean) =>
    saveCollapsed(Object.fromEntries(SECTION_IDS.map((id) => [id, collapsed])));
  const [productionState, setProductionState] = useState<ProductionState | null>(null);
  const [templateKey, setTemplateKey] = useState(0);  // ⑤ 기획 → ⑥ 템플릿으로 보낼 때 템플릿 칸 새로 불러오기
  const [settings, setSettings] = useState<SettingsStatus | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isReferenceBusy, setIsReferenceBusy] = useState(false);
  const [isAudioBusy, setIsAudioBusy] = useState(false);
  const [isSttBusy, setIsSttBusy] = useState(false);
  const [isAnalysisBusy, setIsAnalysisBusy] = useState(false);
  const [isScriptBusy, setIsScriptBusy] = useState(false);
  const [isProductionBusy, setIsProductionBusy] = useState(false);
  const [videoTitle, setVideoTitle] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [isShoppingMode, setIsShoppingMode] = useState<boolean>(() =>
    window.location.hash.toLowerCase().startsWith("#shopping")
  );
  const [shopKey, setShopKey] = useState(0);
  const [isBlogMode, setIsBlogMode] = useState(() => window.location.hash.toLowerCase().startsWith("#blog"));
  // 📅 첫 화면 = 일정 달력 (주소에 # 없음 또는 #schedule)
  const isScheduleHash = () => /^#?$|^#schedule/i.test(window.location.hash);
  const [isScheduleMode, setIsScheduleMode] = useState(isScheduleHash);

  useEffect(() => {
    const onHashChange = () => {
      setIsShoppingMode(window.location.hash.toLowerCase().startsWith("#shopping"));
      setIsBlogMode(window.location.hash.toLowerCase().startsWith("#blog"));
      setIsScheduleMode(isScheduleHash());
      // 🛍️ 쇼핑 쇼츠 ⑨ 다듬기: #studio?project=<id> → 그 프로젝트를 골라서 엶 (방금 만든 프로젝트라 목록을 다시 읽음)
      const pid = hashProjectId();
      if (pid) {
        fetchProjects()
          .then((list) => {
            setProjects(list);
            const found = list.find((p) => p.project_id === pid);
            if (found) setSelectedProject(found);
          })
          .catch(() => undefined);
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    if (selectedProject?.project_title) {
      setVideoTitle(selectedProject.project_title);
    } else {
      setVideoTitle("");
    }
  }, [selectedProject?.project_id, selectedProject?.project_title]);

  useEffect(() => {
    let isActive = true;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const loadInitial = () => {
      Promise.all([fetchProjects(), fetchSettingsStatus()])
        .then(([loadedProjects, loadedSettings]) => {
          if (!isActive) {
            return;
          }
          setProjects(loadedProjects);
          setSettings(loadedSettings);
          const fromHash = hashProjectId();
          setSelectedProject((current) => (fromHash ? loadedProjects.find((p) => p.project_id === fromHash) : undefined) ?? current ?? loadedProjects[0] ?? null);
          setError(null);
          setIsLoading(false);
        })
        .catch((reason: unknown) => {
          if (!isActive) {
            return;
          }
          setError(reason instanceof Error ? reason.message : "데이터를 불러오지 못했습니다.");
          setIsLoading(false);
          retryTimer = setTimeout(loadInitial, 2000);
        });
    };

    loadInitial();

    return () => {
      isActive = false;
      if (retryTimer) {
        clearTimeout(retryTimer);
      }
    };
  }, []);

  useEffect(() => {
    if (!selectedProject) {
      setReferenceState(null);
      setScriptsState(null);
      setProductionState(null);
      return;
    }

    let isActive = true;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const loadProjectDetails = () => {
      Promise.all([
        fetchReferenceState(selectedProject.project_id),
        fetchScriptsState(selectedProject.project_id),
        fetchProductionState(selectedProject.project_id)
      ])
        .then(([reference, scripts, production]) => {
          if (isActive) {
            setReferenceState(reference);
            setScriptsState(scripts);
            setProductionState(production);
            setError(null);
          }
        })
        .catch((reason: unknown) => {
          if (isActive) {
            setError(reason instanceof Error ? reason.message : "프로젝트 상태를 불러오지 못했습니다.");
            retryTimer = setTimeout(loadProjectDetails, 2000);
          }
        });
    };

    loadProjectDetails();

    return () => {
      isActive = false;
      if (retryTimer) {
        clearTimeout(retryTimer);
      }
    };
  }, [selectedProject?.project_id]);

  const generatedFiles = useMemo(() => {
    return selectedProject ? Object.entries(selectedProject.generated_files) : [];
  }, [selectedProject]);

  /** 분류에 맞는 화면 주소: 프로젝트 화면 = #/ (쇼핑 캠페인 화면은 #shopping) */
  function goToKind(_kind: ProjectKind) {
    const want = "#/";
    if (window.location.hash !== want) window.location.hash = want;
  }

  /** 🛍️ 쇼핑 화면을 그 캠페인으로 열기 */
  function openCampaign(campaignId: string | null | undefined) {
    if (campaignId) {
      try { window.localStorage.setItem("shorts_auto_shopping_campaign", campaignId); } catch { /* 무시 */ }
      setShopKey((k) => k + 1);
    }
    window.location.hash = "#shopping";
  }

  /** 📝 ⑤ 기획 → 씬 대본을 만든 뒤: 이 프로젝트면 대본 섹션을 새로 불러와 펼치고 그쪽으로, 다른 프로젝트면 그 프로젝트로 */
  async function handleShopScriptReady(pid: string) {
    if (!selectedProject || pid !== selectedProject.project_id) {
      setProjects(await fetchProjects());
      window.location.hash = `#/?project=${encodeURIComponent(pid)}`;
      return;
    }
    try {
      setScriptsState(await fetchScriptsState(pid));
      setProductionState(await fetchProductionState(pid));
    } catch {
      // 다음 새로고침 때 다시
    }
    if (collapsedSections["final-script"]) saveCollapsed({ ...collapsedSections, "final-script": false });
    window.setTimeout(() => document.getElementById("sec-final-script")?.scrollIntoView({ behavior: "smooth", block: "start" }), 250);
  }

  function handleSelectProject(project: Project) {
    setSelectedProject(project);
    goToKind(kindOf(project));
  }

  async function handleCreateProject(kind: ProjectKind, title: string, channel = "") {
    if (kind === "shop" || kind === "template") {
      // 🛍️ 쇼츠 · 🧩 쇼츠템플릿: 프로젝트 + 같은 이름의 쇼핑 캠페인(① 리서치 ~ ⑤ 기획)을 같이 만들고 프로젝트 화면으로
      const c = await shoppingApi.create(title, true, kind);
      const list = await fetchProjects();
      setProjects(list);
      const home = list.find((p) => p.project_id === c.project_id);
      if (!home) {
        throw new Error("쇼핑 캠페인은 만들었지만 쇼츠 프로젝트가 안 생겼어요 — 서버를 다시 켜(Ctrl+C → pnpm dev) 주세요");
      }
      setSelectedProject(home);
      goToKind(kind);  // 프로젝트 화면 (제목 + 쇼핑 ①~⑤ + 씬 대본 + …)
      setError(null);
      return;
    }
    const project = await createProject(title, kind, channel);
    setProjects((current) => [project, ...current]);
    setSelectedProject(project);
    goToKind(kind);
    setError(null);
  }

  async function handleChangeKind(kind: ProjectKind) {
    if (!selectedProject || kindOf(selectedProject) === kind) return;
    try {
      const project = await setProjectKind(selectedProject.project_id, kind);
      setProjects((current) => current.map((p) => (p.project_id === project.project_id ? project : p)));
      setSelectedProject(project);
      goToKind(kind);
    } catch (reason) {
      setError(folderErrorText(reason));
    }
  }

  async function handleEditTitle() {
    if (!selectedProject) {
      return;
    }
    const titleInput = window.prompt("Project title", selectedProject.project_title);
    if (titleInput === null) {
      return;
    }
    const title = titleInput.trim() || "untitled";

    try {
      let project = await updateProject(selectedProject.project_id, { project_title: title });
      // 📁 제목을 바꾸면 outputs 폴더 이름도 프로젝트명으로 맞춤 (실패해도 제목 변경은 유지)
      const oldId = project.project_id;
      try {
        const renamed = await renameProjectFolder(oldId);
        project = renamed.project;
        migrateLocalProjectKeys(oldId, project.project_id);
        setFolderNotice(
          project.project_id !== oldId ? `📁 폴더 이름을 ${project.project_id} (으)로 바꿨어요.` : null
        );
      } catch (reason) {
        setFolderNotice(`📁 폴더 이름은 그대로예요: ${folderErrorText(reason)}`);
      }
      setProjects((current) => current.map((item) => (item.project_id === oldId ? project : item)));
      setSelectedProject(project);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "프로젝트 제목을 바꾸지 못했습니다.");
    }
  }

  // 🗑️ 지금 프로젝트 삭제 (폴더는 outputs/_휴지통 으로 옮김)
  async function handleDeleteProject() {
    if (!selectedProject) return;
    const name = selectedProject.project_title || selectedProject.project_id;
    if (
      !window.confirm(
        `'${name}' 프로젝트를 삭제할까요?\n\n대본·씬·이미지·영상이 모두 목록에서 사라져요.\n폴더는 outputs/_휴지통 으로 옮겨지니, 실수로 지웠다면 탐색기에서 다시 꺼낼 수 있어요.`
      )
    )
      return;
    setIsRenamingFolders(true);
    try {
      const result = await deleteProject(selectedProject.project_id);
      setProjects(result.projects);
      setSelectedProject(result.projects[0] ?? null);
      setFolderNotice(`🗑️ '${name}' 프로젝트를 삭제했어요. (휴지통: outputs/_휴지통)`);
      setError(null);
    } catch (reason) {
      setFolderNotice(`🗑️ 삭제 실패: ${folderErrorText(reason)}`);
    } finally {
      setIsRenamingFolders(false);
    }
  }

  // 📁 모든 프로젝트 폴더 이름을 프로젝트명으로 정리 (예: 261112_0835 → 261112_0835_니체)
  async function handleRenameAllFolders() {
    setIsRenamingFolders(true);
    try {
      const result = await renameAllProjectFolders();
      for (const r of result.renamed) migrateLocalProjectKeys(r.old, r.new);
      setProjects(result.projects);
      setSelectedProject((current) => {
        if (!current) return result.projects[0] ?? null;
        const moved = result.renamed.find((r) => r.old === current.project_id);
        const id = moved ? moved.new : current.project_id;
        return result.projects.find((p) => p.project_id === id) ?? current;
      });
      const parts: string[] = [];
      parts.push(result.renamed.length > 0 ? `📁 ${result.renamed.length}개 폴더 이름을 프로젝트명으로 바꿨어요.` : "📁 바꿀 폴더가 없어요. (이미 정리됨)");
      if (result.failed.length > 0) {
        parts.push(`못 바꾼 폴더 ${result.failed.length}개: ` + result.failed.map((f) => `${f.old}(${f.error})`).join(", "));
      }
      setFolderNotice(parts.join(" "));
    } catch (reason) {
      setFolderNotice(`📁 폴더 정리 실패: ${folderErrorText(reason)}`);
    } finally {
      setIsRenamingFolders(false);
    }
  }

  async function runReferenceAction(action: () => Promise<unknown>) {
    if (!selectedProject) {
      return;
    }
    setIsReferenceBusy(true);
    try {
      await action();
      const [project, state] = await Promise.all([
        getProject(selectedProject.project_id),
        fetchReferenceState(selectedProject.project_id)
      ]);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setReferenceState(state);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "레퍼런스 작업에 실패했습니다.");
    } finally {
      setIsReferenceBusy(false);
    }
  }

  async function runScriptAction(action: () => Promise<unknown>) {
    if (!selectedProject) {
      return;
    }
    setIsScriptBusy(true);
    try {
      await action();
      const [project, state] = await Promise.all([
        getProject(selectedProject.project_id),
        fetchScriptsState(selectedProject.project_id)
      ]);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setScriptsState(state);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "대본 작업에 실패했습니다.");
    } finally {
      setIsScriptBusy(false);
    }
  }

  function handleReferenceSearch(payload: ReferenceSearchPayload) {
    if (!selectedProject) {
      return;
    }
    void runReferenceAction(() => searchReferences(selectedProject.project_id, payload));
  }

  function handleAddDirectReference(url: string) {
    if (!selectedProject) {
      return;
    }
    // Direct URL 추가 후 자동으로 해당 영상을 Selected Reference로 선택
    void runReferenceAction(async () => {
      const result = await addDirectReference(selectedProject.project_id, url);
      if (result.candidate?.video_id) {
        await selectReference(selectedProject.project_id, result.candidate.video_id);
      }
    });
  }

  function handleSelectReference(videoId: string) {
    if (!selectedProject) {
      return;
    }
    void runReferenceAction(() => selectReference(selectedProject.project_id, videoId));
  }

  // 프로젝트 대분류 → 보여줄 화면 (자동 = 워크플로우, 쇼츠템플릿·쇼츠 = 쇼핑 기획 + 씬 작업)
  const viewKind: ProjectKind = kindOf(selectedProject);
  const [pickedRef, setPickedRef] = useState("");  // 🛍️ ① 리서치에서 고른 영상 → 📼 레퍼런스 영상 (#시각 = 같은 영상 다시 골라도 반영)
  const shopLike = viewKind === "shop" || viewKind === "template";  // ① 리서치 ~ ⑤ 기획(쇼핑 캠페인)을 쓰는 분류
  const hasAudio = Boolean(selectedProject?.generated_files?.reference_audio);
  const hasSelectedReference = Boolean(selectedProject?.selected_reference_path || referenceState?.selected_reference);

  async function handleExtractAudio() {
    if (!selectedProject) {
      return;
    }
    setIsAudioBusy(true);
    try {
      await extractReferenceAudio(selectedProject.project_id);
      const [project, state] = await Promise.all([
        getProject(selectedProject.project_id),
        fetchReferenceState(selectedProject.project_id)
      ]);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setReferenceState(state);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "오디오 추출에 실패했습니다.");
    } finally {
      setIsAudioBusy(false);
    }
  }

  async function handleRunStt() {
    if (!selectedProject) {
      return;
    }
    setIsSttBusy(true);
    try {
      await runReferenceStt(selectedProject.project_id);
      const [project, state] = await Promise.all([
        getProject(selectedProject.project_id),
        fetchReferenceState(selectedProject.project_id)
      ]);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setReferenceState(state);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "STT 변환에 실패했습니다.");
    } finally {
      setIsSttBusy(false);
    }
  }

  async function handleAnalyzeReference() {
    if (!selectedProject) {
      return;
    }
    setIsAnalysisBusy(true);
    try {
      await runReferenceAnalysis(selectedProject.project_id);
      const [project, state] = await Promise.all([
        getProject(selectedProject.project_id),
        fetchReferenceState(selectedProject.project_id)
      ]);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setReferenceState(state);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "레퍼런스 분석에 실패했습니다.");
    } finally {
      setIsAnalysisBusy(false);
    }
  }

  function handleGenerateCandidates(feedback?: string) {
    if (!selectedProject) {
      return;
    }
    const trimmed = feedback?.trim();
    void runScriptAction(() =>
      trimmed
        ? generateScriptCandidates(selectedProject.project_id, trimmed)
        : generateScriptCandidates(selectedProject.project_id)
    );
  }

  function handleSelectScriptCandidate(candidateId: string) {
    if (!selectedProject) {
      return;
    }
    void runScriptAction(() => selectScriptCandidate(selectedProject.project_id, candidateId));
  }

  function handleFinalizeScript(feedback: string) {
    if (!selectedProject) {
      return;
    }
    void runScriptAction(async () => {
      const result = await finalizeScript(selectedProject.project_id, feedback);
      const prod = await fetchProductionState(selectedProject.project_id);
      setProductionState(prod);
      return result;
    });
  }

  function handleSaveFinalScript(script: string) {
    if (!selectedProject) {
      return;
    }
    void runScriptAction(async () => {
      // 대본만 저장 (씬 카드는 [씬 일괄 적용하기]로 반영)
      return saveFinalScript(selectedProject.project_id, script, false);
    });
  }

  function handleReviseScript(feedback: string) {
    if (!selectedProject) {
      return;
    }
    void runScriptAction(() => reviseFinalScript(selectedProject.project_id, feedback));
  }

  function handleUndoScript() {
    if (!selectedProject) {
      return;
    }
    void runScriptAction(() => undoFinalScript(selectedProject.project_id));
  }

  function handleCreateNewScript(instruction: string, mode: "verbatim" | "ai" | "reference" = "verbatim") {
    if (!selectedProject) {
      return;
    }
    void runScriptAction(() => createNewScript(selectedProject.project_id, instruction, mode));
  }

  function handleApplyScenesFromScript() {
    if (!selectedProject || !scriptsState?.final_script) {
      return;
    }
    const script = scriptsState.final_script;
    void runScriptAction(async () => {
      const result = await saveFinalScript(selectedProject.project_id, script, true);
      const prod = await fetchProductionState(selectedProject.project_id);
      setProductionState(prod);
      return result;
    });
  }

  async function refreshScriptsState() {
    if (!selectedProject) {
      return;
    }
    try {
      setScriptsState(await fetchScriptsState(selectedProject.project_id));
    } catch {
      // 대본 새로고침 실패는 무시 (씬 카드 저장은 이미 완료)
    }
  }

  async function handleGenerateProduction() {
    if (!selectedProject) {
      return;
    }
    setIsProductionBusy(true);
    try {
      const updated = await generateTtsAudio(selectedProject.project_id);
      setProductionState(updated);
      const project = await getProject(selectedProject.project_id);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "음성 생성 및 씬 분할에 실패했습니다.");
      throw reason;
    } finally {
      setIsProductionBusy(false);
    }
  }

  async function handleGenerateConcepts() {
    if (!selectedProject) {
      return;
    }
    setIsProductionBusy(true);
    try {
      const updated = await generateConcepts(selectedProject.project_id);
      setProductionState(updated);
      const project = await getProject(selectedProject.project_id);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "비디오 씬 및 연속성 설계에 실패했습니다.");
    } finally {
      setIsProductionBusy(false);
    }
  }

  async function handleGenerateSceneImage(sceneId: number, model?: string) {
    if (!selectedProject) {
      return;
    }
    // 전역 isProductionBusy를 켜지 않아 다른 씬들의 시작 이미지 생성을 동시 클릭 가능하도록 지원
    try {
      const updated = await generateSceneImage(selectedProject.project_id, sceneId, model);
      setProductionState((prev) => {
        if (!prev || !prev.video_scenes || !updated.video_scenes) return updated;
        const prevScenes = prev.video_scenes;
        const mergedScenes: readonly VideoSceneItem[] = updated.video_scenes.map((uScene) => {
          const pScene = prevScenes.find((p) => p.scene_id === uScene.scene_id);
          return {
            ...uScene,
            start_image_url: uScene.start_image_url ?? pScene?.start_image_url ?? null,
            generated_video_url: uScene.generated_video_url ?? pScene?.generated_video_url ?? null,
            final_frame_url: uScene.final_frame_url ?? pScene?.final_frame_url ?? null,
          };
        });
        return {
          ...updated,
          video_scenes: mergedScenes,
        };
      });
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : `Scene ${sceneId} 이미지 생성 실패`);
    }
  }

  async function handleGenerateAllSceneImages(model: string = "nano_banana_pro") {
    if (!selectedProject) {
      return;
    }
    setIsProductionBusy(true);
    try {
      const updated = await generateAllSceneImages(selectedProject.project_id, model);
      setProductionState(updated);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "전체 씬 이미지 생성 실패");
    } finally {
      setIsProductionBusy(false);
    }
  }

  async function handleGenerateSceneVideo(
    sceneId: number,
    model: string = "grok_video_v15_lite",
    duration: number = 5,
    multiShots: boolean = false,
    matchPrevFrame: boolean = true
  ) {
    if (!selectedProject) {
      return;
    }
    // 전역 isProductionBusy를 켜지 않아 앞씬 매칭 OFF 등 다른 씬의 비디오를 동시 생성 가능하도록 지원
    try {
      const updated = await generateSceneVideo(selectedProject.project_id, sceneId, model, duration, multiShots, matchPrevFrame);
      setProductionState((prev) => {
        if (!prev || !prev.video_scenes || !updated.video_scenes) return updated;
        const prevScenes = prev.video_scenes;
        const mergedScenes: readonly VideoSceneItem[] = updated.video_scenes.map((uScene) => {
          const pScene = prevScenes.find((p) => p.scene_id === uScene.scene_id);
          return {
            ...uScene,
            start_image_url: uScene.start_image_url ?? pScene?.start_image_url ?? null,
            generated_video_url: uScene.generated_video_url ?? pScene?.generated_video_url ?? null,
            final_frame_url: uScene.final_frame_url ?? pScene?.final_frame_url ?? null,
          };
        });
        return {
          ...updated,
          video_scenes: mergedScenes,
        };
      });
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : `Scene ${sceneId} 비디오 생성 실패`);
    }
  }

  async function handlePassContinuity(sceneId: number) {
    if (!selectedProject) {
      return;
    }
    setIsProductionBusy(true);
    try {
      const updated = await passContinuityToNext(selectedProject.project_id, sceneId);
      setProductionState(updated);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : `Scene ${sceneId} 연속성 인계 실패`);
    } finally {
      setIsProductionBusy(false);
    }
  }

  async function handleRegenerateSceneWithFeedback(
    sceneId: number,
    feedback: string,
    target: "image" | "video" | "both" | "prompt_only",
    model?: string,
    duration: number = 5,
    multiShots: boolean = false,
    matchPrevFrame: boolean = true
  ) {
    if (!selectedProject) {
      return;
    }
    setIsProductionBusy(true);
    try {
      const updated = await regenerateSceneWithFeedback(
        selectedProject.project_id,
        sceneId,
        feedback,
        target,
        model,
        duration,
        multiShots,
        matchPrevFrame
      );
      setProductionState(updated);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : `Scene ${sceneId} 피드백 재생성 실패`);
    } finally {
      setIsProductionBusy(false);
    }
  }

  async function handleUpdateScenePrompts(
    sceneId: number,
    startImagePrompt?: string,
    videoPrompt?: string
  ) {
    if (!selectedProject) {
      return;
    }
    try {
      const updated = await updateScenePrompts(
        selectedProject.project_id,
        sceneId,
        startImagePrompt,
        videoPrompt
      );
      setProductionState(updated);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : `Scene ${sceneId} 프롬프트 수정 실패`);
    }
  }

  async function handleRenderShorts(title?: string) {
    if (!selectedProject) {
      return;
    }
    setIsProductionBusy(true);
    try {
      const updated = await renderShorts(selectedProject.project_id, title);
      setProductionState(updated);
      const project = await getProject(selectedProject.project_id);
      setSelectedProject(project);
      setProjects((current) =>
        current.map((item) => (item.project_id === project.project_id ? project : item))
      );
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "최종 쇼츠 비디오 렌더링에 실패했습니다.");
    } finally {
      setIsProductionBusy(false);
    }
  }

  async function handleTitleChange(newTitle: string) {
    setVideoTitle(newTitle);
    if (!selectedProject) {
      return;
    }
    try {
      const updated = await updateProject(selectedProject.project_id, {
        project_title: newTitle
      });
      setSelectedProject(updated);
      setProjects((current) =>
        current.map((item) => (item.project_id === updated.project_id ? updated : item))
      );
    } catch {
      // 타이핑 도중 실시간 저장은 실패하더라도 조용히 무시 (화면 입력 보존)
    }
  }

  // 📝 블로그는 별도 영역: 사이드바와 본문을 BlogPage가 통째로 그림
  if (isBlogMode) return <main className="app-shell"><BlogPage /></main>;
  if (isScheduleMode) return <SchedulePage />;

  return (
    <main className="app-shell">
      <aside className="sidebar" aria-label="Project dashboard">
        <div className="brand-block">
          <span className="brand-mark" aria-hidden="true" />
          <span>
            <strong>Shorts Auto</strong>
            <small>Phase 1</small>
          </span>
        </div>

        <button type="button" className="secondary-button" onClick={() => { window.location.hash = ""; }}>📅 일정 달력</button>
        <ProjectDashboard
          onCreateProject={handleCreateProject}
          onSelectProject={handleSelectProject}
          onOpenShopping={() => { window.location.hash = "#blog"; }}
          isShoppingMode={isShoppingMode || isBlogMode}
          projects={projects}
          selectedProjectId={selectedProject?.project_id ?? null}
        />
      </aside>

      <section className="content">
        {isLoading ? <p className="status-banner">프로젝트와 설정을 불러오는 중입니다.</p> : null}
        {error ? <p className="status-banner status-banner--warning">API 연결 전: {error}</p> : null}

        {isShoppingMode ? (
          <ShoppingPage key={shopKey} />
        ) : selectedProject ? (
          <article className="dashboard">
            <header className="project-hero">
              <div>
                <p className="eyebrow">Current project</p>
                <h1>{selectedProject.display_name}</h1>
                <p className="muted">{selectedProject.project_title}</p>
              </div>
              <div className="hero-side">
                <div style={{ display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" }}>
                  {/* 프로젝트 대분류: 만들 때 고른 분류의 화면만 보여줌 (바꾸면 화면도 바뀜) */}
                  <KindBadge kind={viewKind} />
                  <select
                    value={viewKind}
                    onChange={(e) => void handleChangeKind(e.target.value as ProjectKind)}
                    title="이 프로젝트의 분류를 바꿔요 (화면도 그 분류로 바뀜)"
                    style={{ padding: "7px 8px", borderRadius: "8px", border: "1px solid #cbd5e1", fontSize: "0.82rem", fontWeight: 700 }}
                  >
                    {(["auto", "template", "shop", "sample"] as const).map((k) => (
                      <option key={k} value={k}>분류: {KIND_META[k].icon} {KIND_META[k].label}</option>
                    ))}
                  </select>
                  {shopLike && (
                    <button
                      type="button"
                      onClick={() => openCampaign(selectedProject.campaign_id)}
                      style={{ padding: "8px 14px", borderRadius: "8px", fontWeight: 800, fontSize: "0.85rem", cursor: "pointer", background: "#fff7ed", color: "#c2410c", border: "1px solid #fb923c" }}
                    >
                      🛍️ 쇼핑 캠페인으로
                    </button>
                  )}
                  <button className="secondary-button" onClick={handleEditTitle} type="button">
                    Edit title
                  </button>
                  <button
                    className="secondary-button"
                    onClick={() => void handleRenameAllFolders()}
                    disabled={isRenamingFolders}
                    type="button"
                    title="outputs 폴더 이름을 프로젝트명으로 정리해요 (예: 261112_0835 → 261112_0835_니체). 작업 중인 프로젝트는 건너뛰어요."
                  >
                    {isRenamingFolders ? "⏳ 정리 중…" : "📁 폴더 이름 정리"}
                  </button>
                  <button
                    className="secondary-button"
                    onClick={() => void handleDeleteProject()}
                    disabled={isRenamingFolders}
                    type="button"
                    title="이 프로젝트를 삭제해요. 폴더는 outputs/_휴지통 으로 옮겨져서 필요하면 되살릴 수 있어요."
                    style={{ color: "#b91c1c", borderColor: "#fca5a5" }}
                  >
                    🗑️ 프로젝트 삭제
                  </button>
                </div>
                {folderNotice ? (
                  <p style={{ fontSize: "0.8rem", color: "#334155", margin: "6px 0 0" }}>
                    {folderNotice}{" "}
                    <button
                      type="button"
                      onClick={() => setFolderNotice(null)}
                      style={{ background: "transparent", border: "none", color: "#64748b", cursor: "pointer" }}
                    >
                      ✕
                    </button>
                  </p>
                ) : null}
                <dl className="hero-meta" aria-label="Project metadata">
                  <div>
                    <dt>Project ID</dt>
                    <dd>{selectedProject.project_id}</dd>
                  </div>
                  <div>
                    <dt>Updated</dt>
                    <dd>{formatDate(selectedProject.updated_at)}</dd>
                  </div>
                </dl>
              </div>
            </header>

            {viewKind === "sample" ? (
              <SampleView project={selectedProject} />
            ) : (
            <>
            {!!selectedProject.settings_snapshot.case_template && (
              <div style={{ margin: "0 0 12px", padding: "10px 14px", borderRadius: 8, background: KIND_META.template.bg, border: "1px solid #c4b5fd", color: "#5b21b6", fontSize: "0.85rem", lineHeight: 1.6 }}>
                🧩 <b>{String(selectedProject.settings_snapshot.case_template_name ?? selectedProject.settings_snapshot.case_template)}</b> 템플릿 프로젝트예요. 원본은 프로젝트 폴더 <code>case/src/</code> 에 넣고 <code>case/spec.json</code> 을 채운 뒤 preview → render 하면 <code>final.mp4</code> 가 나와요 (운영/쇼츠_기본규칙.md 「제작템플릿」 순서).
              </div>
            )}
            {apiOutdated && (
              <div
                role="alert"
                style={{
                  margin: "0 0 12px",
                  padding: "12px 16px",
                  borderRadius: "8px",
                  border: "2px solid #dc2626",
                  background: "#fef2f2",
                  color: "#991b1b",
                  fontSize: "14px",
                  fontWeight: 600
                }}
              >
                {apiVersion === null
                  ? "⚠️ API 서버에 연결할 수 없습니다. 터미널에서 pnpm dev 가 켜져 있는지 확인해 주세요."
                  : "⚠️ API 서버가 예전 코드로 실행 중이라 새 기능(나레이션 생성·미리보기 등)이 동작하지 않습니다. 터미널에서 Ctrl + C 로 끄고 pnpm dev 를 다시 실행해 주세요."}
              </div>
            )}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "8px", margin: "0 0 10px" }}>
              <button type="button" className="secondary-button" style={{ width: "auto", padding: "4px 12px", fontSize: "12px" }} onClick={() => setAllSections(true)}>
                ▸ 모두 접기
              </button>
              <button type="button" className="secondary-button" style={{ width: "auto", padding: "4px 12px", fontSize: "12px" }} onClick={() => setAllSections(false)}>
                ▾ 모두 펼치기
              </button>
            </div>
            <div className="dashboard-grid">
              {viewKind === "template" && (
                <div style={{ gridColumn: "1 / -1", padding: "10px 14px", borderRadius: 8, background: "#f5f3ff", border: "1px solid #c4b5fd", color: "#5b21b6", fontSize: "0.85rem", fontWeight: 600 }}>
                  🧩 쇼츠템플릿 프로젝트 — <strong>① 리서치 ~ ④ 사진(정면·측면)</strong> → <strong>⑤ 기획</strong>에서 편을 골라 <strong>🧩 이 편으로 템플릿 만들기</strong> → <strong>⑥ 템플릿</strong>(크레딧 확인 후 완성 영상) → ⬇ 받아서 업로드.
                  손볼 편만 <strong>⑦ 씬별 나누기</strong> → 아래 씬 카드에서 자막·✨ 강조 문구·🔊 효과음 → 합치기 = 수정본.
                </div>
              )}
              {viewKind === "shop" && (
                <div style={{ gridColumn: "1 / -1", padding: "10px 14px", borderRadius: 8, background: "#fff7ed", border: "1px solid #fdba74", color: "#9a3412", fontSize: "0.85rem", fontWeight: 600 }}>
                  🛍️ 쇼츠 프로젝트 — <strong>📼 레퍼런스 영상 URL</strong> → <strong>✂️ 씬별 나누기</strong> → 씬 카드의 <strong>📼 원본 → 씬 영상</strong>(씬 속 씬 나누기 · 🤖 자막 지우기) → 나레이션 + 자막 + 효과 → <strong>⬇️ 이 씬 받기</strong> 또는 <strong>🎬 전체 씬 합치기</strong>(순서 바꾸기).
                </div>
              )}
              {viewKind === "shop" && (
                <CollapsibleSection id="shop-research" title="🛍️ ① 해외 리서치 — 영상을 고르면 📼 레퍼런스 영상으로" subtitle="Research" collapsed={isCollapsed("shop-research")} onToggle={toggleSection} fullWidth>
                  <ShopResearch onPickUrl={(u) => {
                    setPickedRef(`${u}#${Date.now()}`);
                    window.setTimeout(() => document.getElementById("shop-reference")?.scrollIntoView({ behavior: "smooth", block: "center" }), 150);
                  }} />
                </CollapsibleSection>
              )}
              {viewKind === "shop" && (
                <ShopReferenceBlock projectId={selectedProject.project_id} hasScenes={(productionState?.video_scenes ?? []).length > 0}
                  onUpdated={(next) => setProductionState(next)} pickedUrl={pickedRef} />
              )}
              {/* 🛍️ 쇼츠는 레퍼런스 영상 편집기로 단순화 (2026-11-21) — ① 리서치 ~ ⑤ 기획 · ⑥ 씬 대본은 🧩 템플릿에서만 */}
              {viewKind === "template" && selectedProject.campaign_id && (
                <CollapsibleSection id="shopping" title={viewKind === "template" ? "🧩 ① 리서치 ~ ⑤ 기획 (④ 사진은 정면·측면)" : "🛍️ 쇼핑 쇼츠 ① 리서치 ~ ⑤ 기획"} subtitle="Shopping shorts" collapsed={isCollapsed("shopping")} onToggle={toggleSection} fullWidth>
                  <ShoppingPage key={`${selectedProject.campaign_id}-${shopKey}`} lockedCampaignId={selectedProject.campaign_id}
                    lockedProjectId={selectedProject.project_id} hideUpload onScriptReady={(pid) => void handleShopScriptReady(pid)}
                    templateMode={viewKind === "template"}
                    onTemplateReady={() => {
                      setTemplateKey((k) => k + 1);
                      if (collapsedSections["template"]) saveCollapsed({ ...collapsedSections, template: false });
                      window.setTimeout(() => document.getElementById("sec-template")?.scrollIntoView({ behavior: "smooth", block: "start" }), 300);
                    }} />
                </CollapsibleSection>
              )}
              {viewKind === "template" && !selectedProject.campaign_id && (
                <div style={{ gridColumn: "1 / -1", fontSize: "0.82rem", color: "#9a3412" }}>
                  이 프로젝트에 연결된 쇼핑 캠페인을 찾지 못했어요. 왼쪽 "🛍️ 쇼핑 쇼츠 캠페인 열기"에서 진행해 주세요.
                </div>
              )}
              {!shopLike && (<>
              <CollapsibleSection id="reference" title="레퍼런스 검색" subtitle="Search and link" collapsed={isCollapsed("reference")} onToggle={toggleSection} fullWidth>
              <ReferenceSearchPanel
                  candidates={referenceState?.candidates ?? []}
                  isBusy={isReferenceBusy}
                  onAddDirect={handleAddDirectReference}
                  onSearch={handleReferenceSearch}
                  onSelect={handleSelectReference}
                  selectedReference={referenceState?.selected_reference ?? null}
                />
              </CollapsibleSection>
              <CollapsibleSection id="workflow" title="작업 단계" subtitle="Production pipeline" collapsed={isCollapsed("workflow")} onToggle={toggleSection} rowSpan={2}>
              <ProjectWorkflow
                  currentStep={selectedProject.current_step}
                  hasAnalysis={Boolean(referenceState?.analysis || selectedProject?.generated_files?.reference_analysis)}
                  hasAudio={hasAudio}
                  hasSelectedReference={hasSelectedReference}
                  isAnalysisBusy={isAnalysisBusy}
                  isAudioBusy={isAudioBusy}
                  isSttBusy={isSttBusy}
                  stepStatuses={selectedProject.step_statuses}
                />
              </CollapsibleSection>
              <CollapsibleSection id="transcript" title="레퍼런스 대본" subtitle="Reference script" collapsed={isCollapsed("transcript")} onToggle={toggleSection}>
              <ReferenceTranscriptPanel
                  hasAudio={hasAudio}
                  hasSelectedReference={hasSelectedReference}
                  isAudioBusy={isAudioBusy}
                  isSttBusy={isSttBusy}
                  onExtractAudio={handleExtractAudio}
                  onRunStt={handleRunStt}
                  referenceScript={referenceState?.reference_script ?? null}
                />
              </CollapsibleSection>
              <CollapsibleSection id="analysis" title="레퍼런스 분석 리포트" subtitle="Reference report" collapsed={isCollapsed("analysis")} onToggle={toggleSection} fullWidth>
              <ReferenceAnalysisPanel
                  analysisMarkdown={referenceState?.analysis_markdown ?? null}
                  isBusy={isAnalysisBusy}
                  onAnalyze={handleAnalyzeReference}
                />
              </CollapsibleSection>
              <CollapsibleSection id="candidates" title="대본 후보" subtitle="Script drafts" collapsed={isCollapsed("candidates")} onToggle={toggleSection} fullWidth>
              <CandidateDraftsPanel
                  candidates={scriptsState?.candidates ?? []}
                  isBusy={isScriptBusy}
                  onGenerate={handleGenerateCandidates}
                  onSelect={handleSelectScriptCandidate}
                  selectedCandidateId={scriptsState?.selected_candidate?.candidate_id ?? null}
                  videoTitle={videoTitle}
                  onTitleChange={handleTitleChange}
                />
              </CollapsibleSection>
              </>)}
              {viewKind === "auto" && (
              <CollapsibleSection id="final-script" title="최종 대본" subtitle="Final TTS script" collapsed={isCollapsed("final-script")} onToggle={toggleSection} fullWidth>
              <FinalScriptPanel
                  finalScript={scriptsState?.final_script ?? null}
                  isBusy={isScriptBusy}
                  onFinalize={handleFinalizeScript}
                  selectedCandidate={scriptsState?.selected_candidate ?? null}
                  ttsValidation={scriptsState?.tts_validation ?? null}
                  onSaveScript={handleSaveFinalScript}
                  onApplyScenes={handleApplyScenesFromScript}
                  onRevise={handleReviseScript}
                  onCreateNew={handleCreateNewScript}
                  finalTitle={scriptsState?.final_title ?? ""}
                  finalSource={scriptsState?.final_source ?? ""}
                historyCount={scriptsState?.history_count ?? 0}
                onUndo={handleUndoScript}
                  productionScenes={productionState?.video_scenes ?? []}
                />
              </CollapsibleSection>
              )}
              {viewKind === "template" && (
                <CollapsibleSection id="template" title="⑥ 템플릿 → 완성 영상 · ⑦ 씬별 나누기 (선택)" subtitle="Template" collapsed={isCollapsed("template")} onToggle={toggleSection} fullWidth>
                  <TemplateStudioPanel key={`${selectedProject.project_id}-${templateKey}`} projectId={selectedProject.project_id} hasScenes={(productionState?.video_scenes ?? []).length > 0}
                    sceneCount={Math.max(0, ...(productionState?.video_scenes ?? []).map((v) => v.scene_id))}
                    onImported={async () => { try { setProductionState(await fetchProductionState(selectedProject.project_id)); } catch { /* 다음 새로고침 때 */ }
                      if (collapsedSections["production"]) saveCollapsed({ ...collapsedSections, production: false });
                      window.setTimeout(() => document.getElementById("sec-production")?.scrollIntoView({ behavior: "smooth", block: "start" }), 250); }} />
                </CollapsibleSection>
              )}
              {viewKind === "template" && (productionState?.video_scenes ?? []).length > 0 && (
                <div style={{ gridColumn: "1 / -1", fontSize: "0.85rem", fontWeight: 800, color: "#5b21b6", padding: "6px 2px 0" }}>
                  🎬 ⑦ 씬별 나누기 결과 — 완성 영상을 장면별로 나눈 씬이에요. 목소리는 템플릿 그대로(씬마다 🎙️ 나레이션 다시 생성으로 우리 성우로 교체 가능), 자막·✨ 강조 문구·🔊 효과음을 얹고 합쳐요.
                </div>
              )}
              {(viewKind !== "template" || (productionState?.video_scenes ?? []).length > 0) && (<>
              <CollapsibleSection id="setup" title="제작 설정 → 전체 씬 일괄 적용" subtitle="Setup" collapsed={isCollapsed("setup")} onToggle={toggleSection} fullWidth>
              <ProductionSetupPanel
                  projectId={selectedProject.project_id}
                  productionState={productionState}
                  isBusy={isProductionBusy || isScriptBusy}
                  onUpdated={(next) => setProductionState(next)}
                />
              </CollapsibleSection>
              <CollapsibleSection id="production" title="씬 카드 · 음성 · 이미지/영상 · 렌더링" subtitle="Production" collapsed={isCollapsed("production")} onToggle={toggleSection} fullWidth>
              <ProductionPanel
                  hasFinalScript={Boolean(scriptsState?.final_script || selectedProject.generated_files?.final_script || (productionState?.video_scenes ?? []).length > 0)}
                  isBusy={isProductionBusy}
                  onGenerateAllSceneImages={handleGenerateAllSceneImages}
                  onGenerateConcepts={handleGenerateConcepts}
                  onGenerateProduction={handleGenerateProduction}
                  onGenerateSceneImage={handleGenerateSceneImage}
                  onGenerateSceneVideo={handleGenerateSceneVideo}
                  onPassContinuity={handlePassContinuity}
                  onRegenerateWithFeedback={handleRegenerateSceneWithFeedback}
                  onUpdateScenePrompts={handleUpdateScenePrompts}
                  onScriptChanged={refreshScriptsState}
                  onRenderShorts={handleRenderShorts}
                  productionState={productionState}
                  onProductionStateChange={(next) => setProductionState(next)}
                  projectId={selectedProject.project_id}
                  projectTitle={selectedProject.project_title}
                  videoTitle={videoTitle}
                  onTitleChange={handleTitleChange}
                />
              </CollapsibleSection>
              </>)}
              {shopLike && selectedProject.campaign_id && (
                <CollapsibleSection id="shop-upload" title="📤 업로드 카피 — SNS별 제목·설명·태그 (최종 합치기 뒤)" subtitle="Upload copy" collapsed={isCollapsed("shop-upload")} onToggle={toggleSection} fullWidth>
                  <ShoppingUploadSection campaignId={selectedProject.campaign_id} />
                </CollapsibleSection>
              )}
              <CollapsibleSection id="settings" title="설정" subtitle="Project defaults" collapsed={isCollapsed("settings")} onToggle={toggleSection}>
                <SettingsPanel settings={settings} />
              </CollapsibleSection>

              <CollapsibleSection id="jobs" title="작업 기록" subtitle="Recent work" collapsed={isCollapsed("jobs")} onToggle={toggleSection}>
              <section className="panel" aria-labelledby="jobs-title">
                  <div className="section-header">
                    <div>
                      <p className="eyebrow">Jobs</p>
                      <h2 id="jobs-title">Recent work</h2>
                    </div>
                    <span className="count-pill">{selectedProject.job_history.length}</span>
                  </div>
                  {selectedProject.job_history.length > 0 ? (
                    <ul className="job-list">
                      {selectedProject.job_history.map((job) => (
                        <li key={job.job_id}>
                          <span>
                            <strong>{job.label}</strong>
                            <small>{job.job_type}</small>
                          </span>
                          <span className={`state-pill state-pill--${job.state}`}>{job.state}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="empty-state">아직 실행된 작업이 없습니다.</p>
                  )}
                </section>
              </CollapsibleSection>

              <CollapsibleSection id="files" title="생성 파일" subtitle="Generated files" collapsed={isCollapsed("files")} onToggle={toggleSection}>
              <section className="panel" aria-labelledby="files-title">
                  <div className="section-header">
                    <div>
                      <p className="eyebrow">Outputs</p>
                      <h2 id="files-title">Generated files</h2>
                    </div>
                    <span className="count-pill">{generatedFiles.length}</span>
                  </div>
                  {generatedFiles.length > 0 ? (
                    <dl className="file-list">
                      {generatedFiles.map(([label, path]) => (
                        <div key={label}>
                          <dt>{label}</dt>
                          <dd>{path}</dd>
                        </div>
                      ))}
                    </dl>
                  ) : (
                    <p className="empty-state">생성된 파일이 없습니다.</p>
                  )}
                </section>
              </CollapsibleSection>
            </div>
            </>
            )}
          </article>
        ) : (
          <section className="panel empty-workspace" aria-label="Empty workspace">
            <p className="eyebrow">Workspace</p>
            <h1>Create a project to begin.</h1>
          </section>
        )}
      </section>
    </main>
  );
}
