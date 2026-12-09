import type { ReactNode } from "react";

/**
 * 대시보드 패널 접기/펼치기 래퍼.
 * - 펼침: 패널을 그대로 보여주고, 위쪽 테두리에 작은 [▾ 접기] 탭을 띄움
 * - 접힘: 제목 한 줄만 보여주는 얇은 바 (클릭하면 펼침)
 */
interface CollapsibleSectionProps {
  readonly id: string;
  readonly title: string;
  readonly subtitle?: string;
  readonly collapsed: boolean;
  readonly onToggle: (id: string) => void;
  /** 그리드 전체 폭 사용 여부 */
  readonly fullWidth?: boolean;
  /** 펼쳤을 때 그리드 행 span (예: 작업 단계 패널) */
  readonly rowSpan?: number;
  readonly children: ReactNode;
}

export function CollapsibleSection({
  id,
  title,
  subtitle,
  collapsed,
  onToggle,
  fullWidth = false,
  rowSpan,
  children
}: CollapsibleSectionProps) {
  const gridStyle = {
    gridColumn: fullWidth ? "1 / -1" : undefined,
    gridRow: !collapsed && rowSpan ? `span ${rowSpan}` : undefined,
    minWidth: 0
  };

  if (collapsed) {
    return (
      <div id={`sec-${id}`} style={gridStyle}>
        <button
          type="button"
          onClick={() => onToggle(id)}
          aria-expanded={false}
          title="펼치기"
          style={{
            width: "100%",
            display: "flex",
            alignItems: "center",
            gap: "10px",
            padding: "13px 18px",
            // 접혀 있어도 눈에 띄게: 진한 왼쪽 띠 + 연한 색 배경 + 펼치기 알약 버튼
            border: "1.5px solid #a5b4fc",
            borderLeft: "6px solid #4f46e5",
            borderRadius: "10px",
            background: "linear-gradient(90deg, #eef2ff 0%, #f5f3ff 100%)",
            boxShadow: "0 2px 6px rgba(79, 70, 229, 0.12)",
            cursor: "pointer",
            textAlign: "left",
            font: "inherit",
            color: "#1e1b4b"
          }}
        >
          <span style={{ color: "#4f46e5", fontSize: "15px", width: "14px", fontWeight: 900 }}>▸</span>
          <strong style={{ fontSize: "15.5px", color: "#312e81" }}>{title}</strong>
          {subtitle && <span style={{ fontSize: "12px", color: "#6366f1", fontWeight: 600 }}>{subtitle}</span>}
          <span style={{ marginLeft: "auto", fontSize: "12.5px", color: "#ffffff", background: "#4f46e5", fontWeight: 800,
            padding: "4px 12px", borderRadius: "999px", whiteSpace: "nowrap" }}>▼ 펼치기</span>
        </button>
      </div>
    );
  }

  return (
    <div id={`sec-${id}`} style={{ ...gridStyle, position: "relative", display: "flex", flexDirection: "column" }} className="collapsible-section">
      <button
        type="button"
        onClick={() => onToggle(id)}
        aria-expanded={true}
        title={`${title} 접기`}
        style={{
          position: "absolute",
          top: "-11px",
          right: "14px",
          zIndex: 2,
          padding: "2px 10px",
          fontSize: "11.5px",
          fontWeight: 600,
          border: "1px solid #cbd5e1",
          borderRadius: "999px",
          background: "#ffffff",
          color: "#0e7490",
          cursor: "pointer",
          boxShadow: "0 1px 3px rgba(15,23,42,0.12)"
        }}
      >
        ▾ 접기
      </button>
      <div style={{ flex: 1, display: "flex", flexDirection: "column" }} className="collapsible-section__body">
        {children}
      </div>
    </div>
  );
}
