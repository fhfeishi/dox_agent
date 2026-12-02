/** The two departments and their sections: one source for the admin console, the ingest form and grouping. */
export const DEPARTMENTS = [
  { id: "robot", name: "AI 与机器人自动化", sections: [
    ["perceive", "感知与视觉"], ["learn", "学习与决策"], ["control", "控制与系统"],
    ["mechanism", "机构与人机"], ["publicity", "宣传管理科"]] },
  { id: "medical", name: "AI 与医疗", sections: [
    ["imaging", "影像与形态"], ["signal", "信号与组学"], ["clinical", "临床决策"],
    ["data", "数据与平台"], ["publicity", "宣传管理科"]] },
] as const;

export const SECTION_NAME: Record<string, string> =
  Object.fromEntries(DEPARTMENTS.flatMap((item) => item.sections.map(([id, name]) => [id, name])));

export const sectionsOf = (departmentId: string | null | undefined) =>
  DEPARTMENTS.find((item) => item.id === departmentId)?.sections ?? [];
