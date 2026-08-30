"use client";

import { useState } from "react";
import AssessmentWorkspace from "@/components/AssessmentWorkspace";
import LayoutShell from "@/components/LayoutShell";

export default function Home() {
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);

  return (
    <LayoutShell
      isSidebarOpen={isSidebarOpen}
      setIsSidebarOpen={setIsSidebarOpen}
    >
      <AssessmentWorkspace
        closeSidebar={() => setIsSidebarOpen(false)}
      />
    </LayoutShell>
  );
}