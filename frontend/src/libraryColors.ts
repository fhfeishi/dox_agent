import type { LibraryOverview } from "./api";

export const LIBRARY_HUES = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9"];
export const OTHER_LIBRARIES = "#8597ab";

export function rankLibraries(rows: LibraryOverview[]): LibraryOverview[] {
  return [...rows].sort((a, b) => b.projects - a.projects || a.corpus_id.localeCompare(b.corpus_id));
}

export function libraryColor(rows: LibraryOverview[], corpusId: string): string {
  const index = rankLibraries(rows).findIndex((row) => row.corpus_id === corpusId);
  return index >= 0 && index < LIBRARY_HUES.length ? LIBRARY_HUES[index] : OTHER_LIBRARIES;
}
