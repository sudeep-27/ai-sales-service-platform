"use client";

import { createContext, useContext, useState } from "react";

import { ApiLeadsRepository, type LeadsRepository } from "./repository";

const LeadsContext = createContext<LeadsRepository | null>(null);

export function LeadsProvider({ children }: { children: React.ReactNode }) {
  // One repository per browser session, so all views share its change notifications.
  const [repository] = useState<LeadsRepository>(() => new ApiLeadsRepository());
  return <LeadsContext.Provider value={repository}>{children}</LeadsContext.Provider>;
}

export function useLeadsRepository(): LeadsRepository {
  const value = useContext(LeadsContext);
  if (!value) throw new Error("useLeadsRepository must be used inside <LeadsProvider>");
  return value;
}
