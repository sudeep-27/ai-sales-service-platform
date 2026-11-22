/** Pure helpers for the troubleshooting guidance panel (tested in support.test.ts). */
import type { GuidancePassage } from "./api";

export function splitPassages(passages: GuidancePassage[]): {
  general: GuidancePassage[];
  technical: GuidancePassage[];
} {
  return {
    general: passages.filter((p) => !p.for_technicians),
    technical: passages.filter((p) => p.for_technicians),
  };
}

/** The last part of a heading path ("Guide > Section > Sub" → "Sub"). */
export function sectionTitle(heading: string): string {
  return heading.split(" > ").at(-1) ?? heading;
}
