import type { ComponentProps } from "react";

export function MarkdownTable(props: ComponentProps<"table">) {
  return (
    <div className="md-table-wrap">
      <table {...props} />
    </div>
  );
}

export const markdownComponents = { table: MarkdownTable };
