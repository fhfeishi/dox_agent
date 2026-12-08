import { createBrowserRouter, Navigate, Outlet, useNavigate, useParams, useSearchParams } from "react-router";
import { lazy, Suspense } from "react";
import { App } from "./App";
import { AuthGate, useAuth } from "./auth";
import { LayoutProvider } from "./layout";
import { AppProvider } from "./store";
import { AnalysisShell } from "./components/AnalysisShell";
import { useDocuments } from "./useDocuments";

const Overview = lazy(() => import("./components/Overview").then((m) => ({ default: m.Overview })));
const CorpusDetail = lazy(() => import("./components/CorpusDetail").then((m) => ({ default: m.CorpusDetail })));
const DocumentPreview = lazy(() => import("./components/DocumentPreview").then((m) => ({ default: m.DocumentPreview })));
function LibraryPage() {
  const { corpusId = "", docId } = useParams();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { documents, error } = useDocuments(Boolean(docId), corpusId);
  const doc = documents.find((item) => item.doc_id === docId);
  const version = search.get("version");
  const closeDocument = () => {
    const next = new URLSearchParams(search); next.delete("version");
    void navigate({ pathname: `/library/${encodeURIComponent(corpusId)}/documents`, search: next.toString() });
  };
  return <>
    <CorpusDetail key={corpusId} corpusId={corpusId} onClose={() => void navigate("/library")} />
    {docId ? <Suspense fallback={null}>
      {doc && (!version || version === doc.version)
        ? <DocumentPreview doc={doc} page={null} corpus={corpusId}
          onClose={closeDocument} />
        : <div role="alert" className="fixed inset-x-1/4 top-1/3 z-50 rounded-xl border bg-[var(--canvas)] p-6">
          {error || (doc ? "资料已更新，请返回列表重新选择" : "资料正在读取或已不可用")}
          <button className="ml-4 text-[var(--link)]" onClick={closeDocument}>返回资料列表</button>
        </div>}
    </Suspense> : null}
  </>;
}


function Root() {
  return <LayoutProvider><AppProvider><App /></AppProvider></LayoutProvider>;
}

function RoleIndex() {
  return <Navigate to="/home" replace />;
}

/**
 * /login 是登录页自己的地址（2026-12-07）。
 *
 * 「登入另一个用户」打开的 /login?u=<账户> 需要落在这里：AuthGate 会在未登录时渲染
 * 登录表单，登录成功后把 ?u= 去掉、回到首页。原来路由表里没有这条，带 ?u= 的地址
 * 落到 "*" 兜底，登录成功后停在 /login 显示「页面不存在」。
 */
function LoginIndex() {
  const { role } = useAuth();
  const [params] = useSearchParams();
  if (!role) return null;
  const wanted = params.get("u");
  return <Navigate to={wanted ? `/?u=${encodeURIComponent(wanted)}` : "/"} replace />;
}

function OverviewPage() {
  const { can } = useAuth();
  if (!can("view_overview_build") && !can("view_overview_domains")) return <Navigate to="/home" replace />;
  return <Suspense fallback={null}><Overview /></Suspense>;
}

export const router = createBrowserRouter([{
  Component: () => <AuthGate><Root /></AuthGate>,
  children: [
    { index: true, Component: RoleIndex },
    { path: "login", Component: LoginIndex },
    { path: "home", lazy: async () => ({ Component: (await import("./components/WorkspaceHome")).WorkspaceHome }) },
    { path: "overview/:area?", Component: OverviewPage },
    { path: "results", lazy: async () => ({ Component: (await import("./components/ResultsPage")).ResultsPage }) },
    { path: "results/:artifactId", lazy: async () => ({ Component: (await import("./components/ReportPage")).ReportPage }) },
    { path: "chat", lazy: async () => ({ Component: (await import("./components/ChatView")).ChatView }) },
    { path: "library", Component: Outlet, children: [
      { index: true, lazy: async () => ({ Component: (await import("./components/LibraryHome")).LibraryHome }) },
      { path: "mine/:libraryId", lazy: async () => ({ Component: (await import("./components/PersonalLibrary")).PersonalLibraryPage }) },
      { path: ":corpusId", Component: LibraryPage, children: [
        { path: "documents" }, { path: "documents/:docId" }, { path: "targets/four-facets" },
      ] },
    ] },
    { path: "tasks", Component: AnalysisShell, children: [
      { index: true, lazy: async () => ({ Component: (await import("./components/ListingViews")).TasksView }) },
      { path: "results", element: <Navigate to="/results" replace /> },
    ] },
    { path: "intelligence", lazy: async () => ({ Component: (await import("./components/IntelligenceView")).IntelligenceView }) },
    { path: "ingest", lazy: async () => ({ Component: (await import("./components/IngestWorkbench")).IngestWorkbench }) },
    { path: "experts", lazy: async () => ({ Component: (await import("./components/ExpertsPage")).ExpertsAdminPage }) },
    { path: "artifacts", element: <Navigate to="/results" replace /> },
    { path: "prompts", element: <Navigate to="/tasks" replace /> },
    { path: "review", Component: Outlet, children: [
      { index: true, element: <Navigate to="/review/formal" replace /> },
      { path: ":kind", lazy: async () => ({ Component: (await import("./components/review/ReviewWorkbench")).ReviewWorkbench }) },
      { path: "templates", lazy: async () => ({ Component: (await import("./components/ReviewTemplates")).ReviewTemplates }) },
      { path: "templates/:id", lazy: async () => ({ Component: (await import("./components/ReviewTemplates")).ReviewTemplateDetail }) },
      { path: "guidelines", element: <Navigate to="/review/templates" replace /> },
      { path: "evidence", lazy: async () => ({ Component: (await import("./components/review/ReviewEvidence")).ReviewEvidence }) },
      { path: "runs/:id", lazy: async () => ({ Component: (await import("./components/review/ReviewReport")).ReviewRunPage }) },
    ] },
    { path: "*", Component: () => <p className="p-6">页面不存在。<a href="/library">返回资料库</a></p> },
  ],
}]);
