"use client";

import { useMemo, useState } from "react";
import { absoluteAssetUrl } from "@/lib/api";

export default function DocumentViewer({ document, regions }) {
  const regionPages = useMemo(() => [...new Set(regions.map((r) => r.page))], [regions]);
  const [page, setPage] = useState(regionPages[0] || 1);
  const [zoom, setZoom] = useState(0.75);
  const pageData = document.pages.find((p) => p.page === page) || document.pages[0];
  const visible = regions.filter((r) => r.page === page);

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        background: "#f8fafc",
        minHeight: 0,
        overflow: "hidden",
      }}
    >
      {/* Toolbar */}
      <div
        style={{
          flexShrink: 0,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "8px 14px",
          background: "white",
          borderBottom: "1px solid #e2e8f0",
          gap: 10,
        }}
      >
        {/* Zoom controls (left) */}
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <button
            className="viewer-button"
            onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}
            aria-label="Zoom out"
          >
            −
          </button>
          <span style={{ fontSize: 11, color: "#64748b", fontWeight: 600, minWidth: 42, textAlign: "center" }}>
            {Math.round(zoom * 100)}%
          </span>
          <button
            className="viewer-button"
            onClick={() => setZoom((z) => Math.min(3, z + 0.25))}
            aria-label="Zoom in"
          >
            +
          </button>
          <button className="viewer-button" style={{ padding: "0 8px" }} onClick={() => setZoom(1)}>
            Fit
          </button>
        </div>

        {/* Page navigation (right) */}
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <button
            className="viewer-button"
            aria-label="Previous page"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            ‹
          </button>
          <span style={{ fontSize: 11, color: "#64748b", fontWeight: 600, minWidth: 72, textAlign: "center" }}>
            Page {page} of {document.pageCount}
          </span>
          <button
            className="viewer-button"
            aria-label="Next page"
            disabled={page >= document.pageCount}
            onClick={() => setPage((p) => p + 1)}
          >
            ›
          </button>
        </div>
      </div>

      {/* Multi-page continuation notice */}
      {regionPages.length > 1 && (
        <div
          style={{
            flexShrink: 0,
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "6px 14px",
            background: "#fffbeb",
            borderBottom: "1px solid #fde68a",
            fontSize: 11,
            color: "#92400e",
          }}
        >
          <span>Answer continues:</span>
          {regionPages.map((num) => (
            <button
              key={num}
              onClick={() => setPage(num)}
              style={{
                background: "none",
                border: "none",
                padding: 0,
                fontSize: 11,
                fontWeight: page === num ? 800 : 600,
                color: "#f97316",
                textDecoration: "underline",
                cursor: "pointer",
              }}
            >
              page {num}
            </button>
          ))}
        </div>
      )}

      {/* Page canvas */}
      <div
        style={{
          flex: 1,
          overflow: "auto",
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "center",
          padding: 20,
        }}
      >
        <div
          style={{
            position: "relative",
            width: Math.min(pageData.width, 860) * zoom,
            aspectRatio: `${pageData.width}/${pageData.height}`,
            background: "white",
            boxShadow: "0 4px 24px rgba(0,0,0,0.12)",
            flexShrink: 0,
          }}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={absoluteAssetUrl(pageData.imageUrl)}
            alt={`Answer sheet page ${page}`}
            style={{ position: "absolute", inset: 0, width: "100%", height: "100%", userSelect: "none" }}
            draggable={false}
          />
          {visible.map((region, idx) => (
            <div
              key={`${page}-${idx}`}
              aria-label="Mapped answer region"
              style={{
                position: "absolute",
                left: `${(region.bbox.x / region.pageWidth) * 100}%`,
                top: `${(region.bbox.y / region.pageHeight) * 100}%`,
                width: `${(region.bbox.width / region.pageWidth) * 100}%`,
                height: `${(region.bbox.height / region.pageHeight) * 100}%`,
                border: "2.5px solid #f97316",
                borderRadius: 4,
                background: "rgba(249,115,22,0.08)",
                boxShadow: "0 0 0 2px rgba(255,255,255,0.7)",
                pointerEvents: "none",
              }}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
