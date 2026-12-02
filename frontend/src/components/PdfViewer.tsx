import { useEffect, useMemo, useState } from "react";
import { Icon } from "./Icons";
import { fileStatus } from "../api";
import { Button } from "./ui";

/**
 * Page-image reader (design §7): the browser never receives the PDF. Every page arrives as a
 * server-rendered PNG that already carries the 保密 / 责任 / 凭证 watermarks, so saving the image
 * still leaves the mark on it.
 */
export function PdfViewer({
  docId,
  version,
  page,
  pages,
  corpus,
  onPageChange,
}: {
  docId: string;
  version?: string;
  page: number | null;
  pages: number;
  corpus?: string;
  onPageChange?: (page: number) => void;
}) {
  const [current, setCurrent] = useState(Math.max(1, page ?? 1));
  const [zoom, setZoom] = useState<"fit" | "actual">("fit");
  const [availability, setAvailability] = useState<"checking" | "available" | "error">("checking");
  const [fileError, setFileError] = useState("");
  const [imageError, setImageError] = useState("");

  useEffect(() => { setCurrent(Math.max(1, page ?? 1)); }, [docId, page]);

  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (version) params.set("version", version);
    if (corpus) params.set("corpus", corpus);
    return params.toString() ? `?${params}` : "";
  }, [version, corpus]);

  const pageUrl = (number: number) =>
    `/api/documents/${encodeURIComponent(docId)}/pages/${number}.png${query}`;

  useEffect(() => {
    const controller = new AbortController();
    setAvailability("checking");
    setFileError("");
    fileStatus(`/api/documents/${encodeURIComponent(docId)}/file${query}`, controller.signal)
      .then((status) => {
        if (status >= 200 && status < 300) { setAvailability("available"); return; }
        setFileError(status === 404 ? "原文件已缺失或已移动，请刷新资料库后重试"
          : status === 422 ? "文档已更新，请刷新资料库后重试"
            : status === 403 ? "没有这份资料的查阅权限"
              : `无法预览原文件（HTTP ${status}）`);
        setAvailability("error");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setFileError((error as Error).message || "无法检查原文件，请稍后重试");
        setAvailability("error");
      });
    return () => controller.abort();
  }, [docId, query]);

  // Warm the next page so flipping feels instant; the server cache makes a repeat hit cheap.
  useEffect(() => {
    if (availability !== "available" || (pages && current >= pages)) return;
    const image = new Image();
    image.src = pageUrl(current + 1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [availability, current, pages]);

  useEffect(() => { setImageError(""); }, [current]);

  function jump(next: number) {
    const clamped = Math.min(Math.max(1, next), Math.max(1, pages || 1));
    setCurrent(clamped);
    onPageChange?.(clamped);
  }

  return <div className="flex min-h-0 flex-1 flex-col">
    <div className="flex flex-wrap items-center gap-[8px] pb-[10px] text-caption text-[var(--slate)]">
      <Button size="sm" disabled={current <= 1} onClick={() => jump(current - 1)}>上一页</Button>
      <span aria-live="polite" className="font-code tabular-nums">第 {current} 页{pages ? ` / 共 ${pages} 页` : ""}</span>
      <Button size="sm" disabled={pages > 0 && current >= pages} onClick={() => jump(current + 1)}>下一页</Button>
      <span className="mx-1 h-4 w-px bg-[var(--hairline)]" />
      <Button size="sm" variant={zoom === "fit" ? "primary" : "outline"} onClick={() => setZoom("fit")}>适应宽度</Button>
      <Button size="sm" variant={zoom === "actual" ? "primary" : "outline"} onClick={() => setZoom("actual")}>原始大小</Button>
      <span className="ml-auto inline-flex items-center gap-[4px] text-[var(--stone)]" title="每一页都由服务端加水印后下发">
        <Icon name="doc" size={12} /> 已加水印
      </span>
    </div>
    {availability === "checking" ? <p role="status" className="py-[16px] text-body text-[var(--steel)]">正在读取…</p> : null}
    {availability === "error" ? <p role="alert" className="py-[16px] text-body text-[var(--red)]">{fileError}</p> : null}
    {availability === "available" ? <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-[var(--hairline)] bg-[var(--surface-sink)] p-2">
      <img
        key={current}
        src={pageUrl(current)}
        alt={`第 ${current} 页`}
        onError={() => setImageError("这一页读取失败，请翻页或稍后重试")}
        className={zoom === "fit" ? "mx-auto block h-auto w-full max-w-[900px] bg-white" : "mx-auto block h-auto max-w-none bg-white"}
        style={zoom === "actual" ? { width: 900 } : undefined}
      />
      {imageError ? <p role="alert" className="py-2 text-body text-[var(--red)]">{imageError}</p> : null}
    </div> : null}
    <p className="pt-[10px] text-caption text-[var(--stone)]">
      逐页图片阅读：原文件不下发，页面上已有保密与账户水印。
    </p>
  </div>;
}
