"use client";

import { useEffect } from "react";
import { useMemo, useState } from "react";
import DocumentViewer from "./DocumentViewer";
import QuestionList from "./QuestionList";

/* Mobile tab toggle */
function TabBar({ active, onChange }) {
  return (
    <div
      style={{
        display: "flex",
        background: "#f1f5f9",
        borderRadius: 10,
        padding: 3,
        margin: "12px 16px",
        flexShrink: 0,
      }}
    >
      {["Questions", "Answer Sheet"].map((tab) => (
        <button
          key={tab}
          onClick={() => onChange(tab)}
          style={{
            flex: 1,
            padding: "7px 0",
            borderRadius: 8,
            border: "none",
            fontSize: 13,
            fontWeight: 600,
            cursor: "pointer",
            background: active === tab ? "white" : "transparent",
            color: active === tab ? "#0f172a" : "#64748b",
            boxShadow: active === tab ? "0 1px 4px rgba(0,0,0,0.08)" : "none",
            transition: "background 0.15s",
          }}
        >
          {tab}
        </button>
      ))}
    </div>
  );
}

export default function ResultsWorkspace({ result, onReset }) {

   


  const [selectedId, setSelectedId] = useState(result.questions[0]?.id || null);
  const [mobileTab, setMobileTab] = useState("Questions");

  const mapping = result.mappings.find((m) => m.questionId === selectedId);
  const question = result.questions.find((q) => q.id === selectedId);
  const answer = result.answers.find((a) => a.id === mapping?.answerId);
  const regions = useMemo(() => mapping?.regions || [], [mapping]);

  const pageNums = regions.length ? [...new Set(regions.map((r) => r.page))] : [];

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        flex: 1,
        minHeight: 0,
        overflow: "hidden",
      }}
    >
      {/* Degraded warning */}
      {result.processing.stage === "DEGRADED" && (
        <div
          style={{
            flexShrink: 0,
            padding: "8px 16px",
            background: "#fffbeb",
            borderBottom: "1px solid #fde68a",
            fontSize: 12,
            color: "#92400e",
          }}
        >
          Limited processing: {result.processing.degradedReasons.join(", ").replaceAll("_", " ")}. No unavailable AI result was fabricated.
        </div>
      )}

      {/* ─── 3 Metrics Summary Box ─────────────────────────────────────────── */}
      <div
        style={{
          flexShrink: 0,
          background: "white",
          borderBottom: "1px solid #e2e8f0",
          padding: "10px 16px",
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: 12,
        }}
      >
        {/* Metric 1: Answered Questions */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            background: "#f0fdf4",
            border: "1px solid #bbf7d0",
            borderRadius: 10,
            padding: "8px 14px",
          }}
        >
          <div
            style={{
              width: 32,
              height: 32,
              borderRadius: "50%",
              background: "#22c55e",
              color: "white",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
              fontSize: 14,
            }}
          >
            ✓
          </div>
          <div>
            <div style={{ fontSize: 14, fontWeight: 800, color: "#15803d" }}>
              {result.summary.answered} / {result.summary.totalQuestions}
            </div>
            <div style={{ fontSize: 11, color: "#166534", fontWeight: 500 }}>Questions Answered</div>
          </div>
        </div>

        {/* Metric 2: Answer Regions Located */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            background: "#fff7ed",
            border: "1px solid #fed7aa",
            borderRadius: 10,
            padding: "8px 14px",
          }}
        >
          <div
            style={{
              width: 32,
              height: 32,
              borderRadius: "50%",
              background: "#f97316",
              color: "white",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
            }}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z" />
              <circle cx="12" cy="10" r="3" />
            </svg>
          </div>
          <div>
            <div style={{ fontSize: 14, fontWeight: 800, color: "#c2410c" }}>
              {result.mappings.reduce((acc, m) => acc + (m.regions ? m.regions.length : 0), 0)} Regions
            </div>
            <div style={{ fontSize: 11, color: "#9a3412", fontWeight: 500 }}>Locations Highlighted</div>
          </div>
        </div>

        {/* Metric 3: Unanswered / Skipped Questions */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            background: "#f8fafc",
            border: "1px solid #e2e8f0",
            borderRadius: 10,
            padding: "8px 14px",
          }}
        >
          <div
            style={{
              width: 32,
              height: 32,
              borderRadius: "50%",
              background: "#94a3b8",
              color: "white",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
              fontSize: 14,
              fontWeight: 700,
            }}
          >
            −
          </div>
          <div>
            <div style={{ fontSize: 14, fontWeight: 800, color: "#475569" }}>
              {result.summary.unanswered} Skipped
            </div>
            <div style={{ fontSize: 11, color: "#64748b", fontWeight: 500 }}>Questions Left Blank</div>
          </div>
        </div>
      </div>

      {/* Mobile tab bar (hidden on desktop) */}
      <div className="lg:hidden">
        <TabBar active={mobileTab} onChange={setMobileTab} />
      </div>

      {/* Main 3-column grid */}
      <div
        style={{
          flex: 1,
          display: "grid",
          minHeight: 0,
          overflow: "hidden",
          // Desktop: [questions list | document viewer | answer detail]
          // Mobile: single column
        }}
        className="results-grid"
      >
        {/* Column 1: Questions */}
        <div
          style={{ minHeight: 0, overflow: "hidden" }}
          className={`results-col-questions ${mobileTab !== "Questions" ? "mobile-hidden" : ""}`}
        >
          <QuestionList
            questions={result.questions}
            mappings={result.mappings}
            selectedId={selectedId}
            onSelect={(id) => { setSelectedId(id); setMobileTab("Answer Sheet"); }}
          />
        </div>

        {/* Column 2: Document Viewer */}
        <div
          style={{ minHeight: 0, overflow: "hidden", borderLeft: "1px solid #e2e8f0", borderRight: "1px solid #e2e8f0" }}
          className={`results-col-viewer ${mobileTab === "Questions" ? "mobile-hidden" : ""}`}
        >
          <DocumentViewer
            key={selectedId || "none"}
            document={result.answerSheet}
            regions={regions}
          />
        </div>

        {/* Column 3: Answer detail (desktop only) */}
        <div
          className="results-col-detail"
          style={{
            minHeight: 0,
            overflow: "hidden auto",
            padding: 20,
            background: "white",
          }}
        >
          {question ? (
            <>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
                <p style={{ margin: 0, fontSize: 11, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "#94a3b8" }}>Answer Sheet</p>
                <button
                  onClick={onReset}
                  style={{
                    background: "none",
                    border: "1px solid #e2e8f0",
                    borderRadius: 7,
                    padding: "4px 10px",
                    fontSize: 11,
                    fontWeight: 600,
                    color: "#64748b",
                    cursor: "pointer",
                  }}
                >
                  New
                </button>
              </div>

              {/* Question number + marks */}
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                <span
                  style={{
                    width: 28,
                    height: 28,
                    borderRadius: "50%",
                    background: "#f97316",
                    color: "white",
                    fontWeight: 800,
                    fontSize: 13,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    flexShrink: 0,
                  }}
                >
                  {question.displayNumber}
                </span>
                {mapping && (
                  <span
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      color: mapping.status === "ANSWERED" ? "#15803d" : "#64748b",
                    }}
                  >
                    {mapping.status === "ANSWERED" ? (mapping.maxMarks || 2) : 0}/{mapping.maxMarks || 2}
                  </span>
                )}
              </div>

              <p style={{ margin: "0 0 14px", fontSize: 13, color: "#334155", lineHeight: 1.6 }}>
                {question.text}
              </p>

              {/* Status + pages */}
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 14 }}>
                <Row label="Status" value={mapping?.status || "UNANSWERED"} />
                <Row label="Confidence" value={mapping ? `${Math.round(mapping.confidence * 100)}%` : "—"} />
                <Row label="Pages" value={pageNums.length ? pageNums.join(", ") : "—"} />
              </div>

              <hr style={{ border: "none", borderTop: "1px solid #f1f5f9", margin: "14px 0" }} />

              {/* Extracted answer text */}
              <p style={{ margin: "0 0 8px", fontSize: 11, fontWeight: 700, color: "#64748b" }}>Extracted answer</p>
              <div
                style={{
                  background: answer ? "#f0fdf4" : "#f8fafc",
                  border: `1px solid ${answer ? "#bbf7d0" : "#e2e8f0"}`,
                  borderRadius: 10,
                  padding: "12px 14px",
                  fontSize: 12,
                  color: "#1e293b",
                  lineHeight: 1.7,
                  whiteSpace: "pre-line",
                }}
              >
                {answer?.text || (mapping?.status === "UNANSWERED" ? "No answer was confidently identified." : "Review the highlighted region.")}
              </div>

              {/* AI Feedback */}
              {mapping?.evidence?.length > 0 && (
                <div
                  style={{
                    marginTop: 14,
                    border: "2px solid #d946ef",
                    borderRadius: 10,
                    padding: "10px 12px",
                  }}
                >
                  <p style={{ margin: "0 0 4px", fontSize: 11, fontWeight: 700, color: "#a21caf" }}>AI Feedback</p>
                  <p style={{ margin: 0, fontSize: 11, color: "#374151", lineHeight: 1.5 }}>
                    {mapping.evidence.join(" ")}
                  </p>
                </div>
              )}
            </>
          ) : (
            <p style={{ fontSize: 13, color: "#94a3b8", textAlign: "center", marginTop: 40 }}>
              Select a question to inspect its answer.
            </p>
          )}
        </div>
      </div>

      <style>{`
        .results-grid {
          grid-template-columns: 310px minmax(0, 1fr) 280px;
        }
        .results-col-questions,
        .results-col-viewer,
        .results-col-detail {
          display: flex;
          flex-direction: column;
        }
        @media (max-width: 1023px) {
          .results-grid {
            grid-template-columns: 1fr;
          }
          .results-col-detail {
            display: none;
          }
          .mobile-hidden {
            display: none !important;
          }
        }
      `}</style>
    </div>
  );
}

function Row({ label, value }) {
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
      <span style={{ fontSize: 12, color: "#64748b" }}>{label}</span>
      <span style={{ fontSize: 12, fontWeight: 700, color: "#0f172a" }}>{value}</span>
    </div>
  );
}
