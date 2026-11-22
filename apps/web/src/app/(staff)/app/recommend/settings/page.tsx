import type { Metadata } from "next";

import { ScoringSettingsPage } from "@/features/recommendations/components/scoring-settings";

export const metadata: Metadata = { title: "Scoring weights" };

export default function Page() {
  return <ScoringSettingsPage />;
}
