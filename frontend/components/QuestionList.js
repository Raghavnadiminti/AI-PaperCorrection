"use client";

const STATUS_COLORS = {
  ANSWERED: { bg: "#dcfce7", text: "#15803d" },
  UNANSWERED: { bg: "#f1f5f9", text: "#64748b" },
  AMBIGUOUS: { bg: "#fef9c3", text: "#854d0e" },
};

function ScorePill({ mapping }) {
  if (!mapping) return <span style={{ fontSize: 11, fontWeight: 700, color: "#94a3b8" }}>0/2</span>;
  const total = mapping.maxMarks || 2;
  const got = mapping.status === "ANSWERED" ? total : 0;
  const color = mapping.status === "ANSWERED" ? "#15803d" : mapping.status === "AMBIGUOUS" ? "#854d0e" : "#64748b";
  return (
    <span style={{ fontSize: 11, fontWeight: 700, color }}>
      {got}/{total}
    </span>
  );
}

export default function QuestionList({ questions, mappings, selectedId, onSelect }) {
  const byQuestion = new Map(mappings.map((m) => [m.questionId, m]));

  return (
    <aside
      style={{
        display: "flex",
        flexDirection: "column",
        borderRight: "1px solid #e2e8f0",
        background: "white",
        minHeight: 0,
        overflow: "hidden",
      }}
    >
      {/* Header */}
      <div style={{ padding: "14px 16px 12px", borderBottom: "1px solid #e2e8f0", flexShrink: 0 }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <p style={{ margin: 0, fontSize: 12, fontWeight: 700, color: "#0f172a" }}>
            Extracted Questions (from question paper)
          </p>
          <button
            style={{
              background: "none",
              border: "none",
              fontSize: 11,
              fontWeight: 600,
              color: "#f97316",
              padding: 0,
              cursor: "pointer",
            }}
          >
            Expand All
          </button>
        </div>
      </div>

      {/* Question list */}
      <div style={{ flex: 1, overflowY: "auto", padding: "8px 0" }}>
        {questions.length === 0 && (
          <p style={{ margin: "16px 14px", fontSize: 13, color: "#92400e", background: "#fffbeb", borderRadius: 8, padding: "10px 14px" }}>
            No questions extracted. Check degraded status or try a clearer scan.
          </p>
        )}

        {questions.map((question, idx) => {
          const mapping = byQuestion.get(question.id);
          const status = mapping?.status || "UNANSWERED";
          const isSelected = selectedId === question.id;
          const statusColor = STATUS_COLORS[status] || STATUS_COLORS.UNANSWERED;

          return (
            <div key={question.id}>
              <button
                onClick={() => onSelect(question.id)}
                style={{
                  width: "100%",
                  textAlign: "left",
                  padding: "10px 16px",
                  background: isSelected ? "#fff7ed" : "transparent",
                  border: "none",
                  borderLeft: isSelected ? "3px solid #f97316" : "3px solid transparent",
                  cursor: "pointer",
                  display: "flex",
                  alignItems: "flex-start",
                  gap: 10,
                  transition: "background 0.1s",
                }}
              >
                {/* Number circle */}
                <span
                  style={{
                    flexShrink: 0,
                    width: 22,
                    height: 22,
                    borderRadius: "50%",
                    background: isSelected ? "#f97316" : "#f1f5f9",
                    color: isSelected ? "white" : "#64748b",
                    fontSize: 11,
                    fontWeight: 700,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    marginTop: 1,
                  }}
                >
                  {idx + 1}
                </span>

                {/* Question text */}
                <span style={{ flex: 1, fontSize: 12, color: "#1e293b", lineHeight: 1.5, display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
                  {question.text}
                </span>

                {/* Score pill */}
                <span style={{ flexShrink: 0 }}>
                  <ScorePill mapping={mapping} />
                </span>

                {/* Chevron */}
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" strokeWidth="2" style={{ flexShrink: 0, marginTop: 3 }}>
                  {isSelected ? <polyline points="18 15 12 9 6 15" /> : <polyline points="6 9 12 15 18 9" />}
                </svg>
              </button>

              {/* Expanded AI feedback for selected */}
              {isSelected && mapping?.status === "ANSWERED" && (
                <div
                  style={{
                    margin: "0 14px 8px",
                    background: "white",
                    border: "2px solid #d946ef",
                    borderRadius: 10,
                    padding: "10px 12px",
                  }}
                >
                  <p style={{ margin: 0, fontSize: 11, fontWeight: 700, color: "#a21caf", marginBottom: 4 }}>AI Feedback</p>
                  <p style={{ margin: 0, fontSize: 11, color: "#374151", lineHeight: 1.5 }}>
                    {mapping.evidence?.join(" ") || "Answer identified with high confidence."}
                  </p>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </aside>
  );
}
