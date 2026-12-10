import { createContext, useContext, useEffect, useRef, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { useLocation, useMatch, useNavigate } from "react-router";
import type { DocumentInfo } from "./useDocuments";
import { usePanelSize, type PanelSize } from "./panelSize";

export type NavKey = "home" | "overview" | "chat" | "tasks" | "library" | "proposal" | "review" | "intelligence" | "results" | "experts";
export type InspectorTarget = { kind: "task"; taskId: string; edit?: boolean } |
  { kind: "template"; templateId: string; edit?: boolean } |
  { kind: "web"; snapshotId: string } |
  { kind: "input"; inputId: string } |
  { kind: "project"; corpusId: string; projectId: string; facet: string } |
  { kind: "review-template"; templateId: string } |
  { kind: "review-source"; fileId: string; page: number; title?: string; evidence?: boolean } |
  { kind: "corpus"; corpusId: string } | { kind: "report"; reportId: string; sessionKey: string } |
  { kind: "artifact"; artifactId: string } |
  { kind: "document"; doc: DocumentInfo; page: number | null; corpusId: string } |
  { kind: "execution"; runId?: string }
  | { kind: "target"; corpusId: string; docId: string; index: number }
  | { kind: "year"; corpusId: string; year: number };

function inspectorIdentity(target: InspectorTarget): string {
  switch (target.kind) {
    case "task": return `task:${target.taskId}${target.edit ? ":edit" : ""}`;
    case "template": return `template:${target.templateId}${target.edit ? ":edit" : ""}`;
    case "review-template": return "review-template:" + target.templateId;
    case "review-source": return "review-source:" + (target.evidence ? "evidence:" : "") + target.fileId + ":" + target.page;
    case "project": return "project:" + target.corpusId + ":" + target.projectId + ":" + target.facet;
    case "input": return "input:" + target.inputId;
    case "web": return `web:${target.snapshotId}`;
    case "corpus": return `corpus:${target.corpusId}`;
    case "report": return `report:${target.sessionKey}:${target.reportId}`;
    case "artifact": return `artifact:${target.artifactId}`;
    case "document": return `document:${target.corpusId}:${target.doc.doc_id}:${target.doc.version}:${target.page ?? 0}`;
    case "execution": return `execution:${target.runId ?? "latest"}`;
    case "target": return `target:${target.corpusId}:${target.docId}:${target.index}`;
    case "year": return `year:${target.corpusId}:${target.year}`;
  }
}
export type PreviewTarget = { doc: DocumentInfo; page: number | null; corpusId?: string } | null;

export interface LayoutValue {
  nav: NavKey;
  setNav: (n: NavKey) => void;
  toast: string | null;
  showToast: (message: string) => void;
  openPreview: (doc: DocumentInfo, page: number | null, corpusId: string) => void;
  openFullPreview: (doc: DocumentInfo, page: number | null, corpusId: string, returnToInspector?: boolean, focus?: string) => void;
  openEvidence: (doc: DocumentInfo, page: number | null, corpusId: string, focus?: string) => void;
  closeFullPreview: () => void;
  previewDoc: PreviewTarget;
  setPreviewDoc: Dispatch<SetStateAction<PreviewTarget>>;
  previewFocus: string | null;
  openCorpus: (id: string, view?: "files" | "target") => void;
  corpusView: "files" | "target";
  setCorpusView: (view: "files" | "target") => void;
  closeCorpus: () => void;
  newCorpusOpen: boolean;
  setNewCorpusOpen: Dispatch<SetStateAction<boolean>>;
  drawerOpen: boolean;
  setDrawerOpen: Dispatch<SetStateAction<boolean>>;
  inspectorOpen: boolean;
  chatDocked: boolean;
  setChatDocked: (docked: boolean) => void;
  toggleInspector: () => void;
  inspectorTarget: InspectorTarget | null;
  inspectorCanGoBack: boolean;
  inspectorPinned: boolean;
  inspectorSize: PanelSize;
  setInspectorSize: (size: PanelSize) => void;
  dockSize: PanelSize;
  setDockSize: (size: PanelSize) => void;
  showInspector: (target: InspectorTarget) => void;
  backInspector: () => void;
  toggleInspectorPinned: () => void;
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
}

const LayoutContext = createContext<LayoutValue | null>(null);

export function useLayout(): LayoutValue {
  const value = useContext(LayoutContext);
  if (!value) throw new Error("useLayout 必须在 <LayoutProvider> 内使用");
  return value;
}

export function LayoutProvider({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const routeParams: { corpusId?: string } = useMatch("/library/:corpusId/*")?.params ?? {};
  const navPaths: Record<NavKey, string> = { home: "/home", overview: "/overview", chat: "/chat", library: "/library", proposal: "/proposal", tasks: "/tasks", review: "/review", intelligence: "/intelligence", results: "/results", experts: "/experts" };
  const nav: NavKey = location.pathname === "/home" ? "home" : location.pathname.startsWith("/overview") ? "overview" : location.pathname.startsWith("/library") || location.pathname.startsWith("/ingest") ? "library"
    : location.pathname.startsWith("/proposal") ? "proposal"
    : location.pathname.startsWith("/tasks") ? "tasks" : location.pathname.startsWith("/results") ? "results"
      : location.pathname.startsWith("/intelligence") ? "intelligence" : location.pathname.startsWith("/experts") ? "experts"
        : location.pathname.startsWith("/review") ? "review" : "chat";
  const setNav = (value: NavKey) => { void navigate(navPaths[value]); };
  const corpusView = location.pathname.includes("/documents") ? "files" : "target";
  const setCorpusView = (view: "files" | "target") => {
    if (routeParams.corpusId) openCorpus(routeParams.corpusId, view);
  };
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [chatDocked, setChatDocked] = useState(false);
  const [inspectorStack, setInspectorStack] = useState<InspectorTarget[]>([]);
  const routeSearch = new URLSearchParams(location.search);
  const routeDoc = corpusView === "target" ? routeSearch.get("doc") : null;
  const routeFacet = Number(routeSearch.get("facet") ?? 0);
  const routeTarget: InspectorTarget | null = routeDoc && routeParams.corpusId
    ? { kind: "target", corpusId: routeParams.corpusId, docId: routeDoc,
        index: Number.isInteger(routeFacet) && routeFacet >= 0 && routeFacet < 4 ? routeFacet : 0 }
    : corpusView === "target" && routeParams.corpusId && routeSearch.get("project")
      ? { kind: "project", corpusId: routeParams.corpusId, projectId: routeSearch.get("project")!, facet: ["场景", "问题", "技术", "成果"].includes(routeSearch.get("dimension") ?? "") ? routeSearch.get("dimension")! : "场景" } : null;
  const routeTargetKey = routeTarget ? inspectorIdentity(routeTarget) : "";
  const previousRouteTarget = useRef("");
  useEffect(() => {
    if (routeTargetKey || previousRouteTarget.current) setInspectorOpen(Boolean(routeTargetKey));
    previousRouteTarget.current = routeTargetKey;
  }, [routeTargetKey]);
  function closeRouteTarget() {
    const search = new URLSearchParams(location.search);
    if (!search.has("doc")) search.delete("project");
    for (const key of ["doc", "facet", "version"]) search.delete(key);
    void navigate({ pathname: location.pathname, search: search.toString() });
  }

  const [inspectorPinned, setInspectorPinned] = useState(false);
  const [inspectorSize, setInspectorSize] = usePanelSize("inspector");
  const [dockSize, setDockSize] = usePanelSize("workspace");
  const inspectorNav = useRef<NavKey>(nav);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => typeof localStorage !== "undefined" && localStorage.getItem("dox.sidebar.collapsed") === "1",
  );
  const [previewDoc, setPreviewDoc] = useState<PreviewTarget>(null);
  const evidenceTrigger = useRef<HTMLElement | null>(null);
  const [previewFocus, setPreviewFocus] = useState<string | null>(null);
  const [fullPreviewReturnsToInspector, setFullPreviewReturnsToInspector] = useState(false);
  const [newCorpusOpen, setNewCorpusOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (drawerOpen) setInspectorOpen(false);
  }, [drawerOpen]);

  useEffect(() => {
    if (typeof localStorage === "undefined") return;
    localStorage.setItem("dox.sidebar.collapsed", sidebarCollapsed ? "1" : "0");
  }, [sidebarCollapsed]);

  useEffect(() => {
    if (inspectorNav.current !== nav) {
      inspectorNav.current = nav;
      if (!inspectorPinned) { setInspectorStack([]); if (!routeTargetKey) setInspectorOpen(false); }
    }
  }, [nav, inspectorPinned]);

  const toastTimer = useRef<number | undefined>(undefined);
  function showToast(message: string) {
    setToast(message);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2200);
  }

  function openPreview(doc: DocumentInfo, page: number | null, corpusId: string) {
    showInspector({ kind: "document", doc, page, corpusId });
  }

  function openFullPreview(doc: DocumentInfo, page: number | null, corpusId: string, returnToInspector = false, focus?: string) {
    setDrawerOpen(false);
    setInspectorOpen(false);
    setFullPreviewReturnsToInspector(returnToInspector);
    setPreviewFocus(focus ?? null);
    setPreviewDoc({ doc, page, corpusId });
  }

  function openEvidence(doc: DocumentInfo, page: number | null, corpusId: string, focus?: string) {
    evidenceTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    openFullPreview(doc, page, corpusId, true, focus);
  }

  function closeFullPreview() {
    setPreviewDoc(null);
    setPreviewFocus(null);
    if (fullPreviewReturnsToInspector) setInspectorOpen(true);
    setFullPreviewReturnsToInspector(false);
    requestAnimationFrame(() => evidenceTrigger.current?.focus());
  }

  function openCorpus(id: string, view: "files" | "target" = "files") {
    setInspectorOpen(false);
    setDrawerOpen(false);
    setPreviewDoc(null);
    void navigate(`/library/${encodeURIComponent(id)}/${view === "target" ? "targets/four-facets" : "documents"}`);
  }

  const panelTarget = routeTarget ?? inspectorStack[inspectorStack.length - 1] ?? null;
  const panelOpen = inspectorOpen && panelTarget !== null;

  function toggleInspector() {
    if (inspectorOpen && routeTarget) { closeRouteTarget(); return; }
    if (!inspectorOpen) {
      setDrawerOpen(false);
      setPreviewDoc(null);
    }
    setInspectorOpen((open) => !open);
  }

  function showInspector(target: InspectorTarget) {
    setDrawerOpen(false);
    setPreviewDoc(null);
    if (target.kind === "target") {
      const search = new URLSearchParams(location.search);
      search.set("doc", target.docId);
      search.set("facet", String(target.index));
      void navigate({ pathname: `/library/${encodeURIComponent(target.corpusId)}/targets/four-facets`, search: search.toString() });
      setInspectorOpen(true);
      return;
    }
    setInspectorStack((stack) => {
      const current = stack[stack.length - 1];
      if (current && inspectorIdentity(current) === inspectorIdentity(target)) return stack;
      if (current?.kind === "year" && target.kind === "year") return [...stack.slice(0, -1), target];
      return [...stack.slice(-3), target];
    });
    setInspectorOpen(true);
  }

  function backInspector() {
    if (routeTarget) { closeRouteTarget(); return; }
    setInspectorStack((stack) => stack.length > 1 ? stack.slice(0, -1) : stack);
  }

  function closeCorpus() {
    void navigate("/library");
  }


  const value: LayoutValue = {
    nav, setNav, toast, showToast, openPreview, openFullPreview, openEvidence, closeFullPreview,
    previewDoc, setPreviewDoc, previewFocus, openCorpus, corpusView, setCorpusView, closeCorpus,
    newCorpusOpen, setNewCorpusOpen, drawerOpen, setDrawerOpen,
    inspectorOpen: panelOpen, chatDocked, setChatDocked, toggleInspector, inspectorTarget: panelTarget,
    inspectorCanGoBack: Boolean(routeTarget) || inspectorStack.length > 1,
    inspectorPinned, inspectorSize, setInspectorSize, dockSize, setDockSize, showInspector, backInspector,
    toggleInspectorPinned: () => setInspectorPinned((pinned) => !pinned),
    sidebarCollapsed, toggleSidebar: () => setSidebarCollapsed((v) => !v),
  };
  return <LayoutContext.Provider value={value}>{children}</LayoutContext.Provider>;
}
