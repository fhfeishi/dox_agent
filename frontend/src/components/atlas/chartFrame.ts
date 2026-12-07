let probe: HTMLDivElement | null = null;

export function chartHeight(host: Element): number {
  if (!host.isConnected) return 0;
  if (!probe) {
    probe = document.createElement("div");
    probe.style.cssText =
      "position:fixed;left:-9999px;top:0;width:0;height:var(--atlas-chart-h);pointer-events:none";
  }
  host.appendChild(probe);
  const height = probe.getBoundingClientRect().height;
  probe.remove();
  return height;
}

export function fitChart(frame: Element, content: Element, floor = 520, cap = 1600): number {
  const viewport = frame.closest("main");
  const viewportBox = viewport?.getBoundingClientRect();
  const box = frame.getBoundingClientRect();
  const contentBox = content.getBoundingClientRect();
  const chrome = Math.max(0, box.height - contentBox.height);
  const available =
    (viewport?.clientHeight ?? globalThis.innerHeight) -
    (box.top - (viewportBox?.top ?? 0) + (viewport?.scrollTop ?? globalThis.scrollY)) -
    12;
  return Math.round(Math.max(floor, Math.min(cap, available - chrome)));
}
