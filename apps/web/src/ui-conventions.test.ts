/**
 * Source-level checks of the UI rules in CLAUDE.md and docs/DESIGN_SYSTEM.md, so the
 * Prompt 8 frontend review cannot quietly regress: every action works or explains why
 * not, icon-only controls have names, only native controls are clickable, dates and
 * money go through lib/format, and every in-app link points at a real page.
 */
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const SRC = fileURLToPath(new URL(".", import.meta.url));

function sourceFiles(dir: string = SRC): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.tsx?$/.test(name) && !name.endsWith(".test.ts") ? [path] : [];
  });
}

const FILES = sourceFiles().map((path) => ({
  path: relative(SRC, path),
  text: readFileSync(path, "utf8"),
}));
const TSX = FILES.filter((f) => f.path.endsWith(".tsx"));

function lineOf(text: string, index: number): number {
  return text.slice(0, index).split("\n").length;
}

/** The opening tag starting at `start`, skipping `>` inside `{...}` expressions. */
function openingTag(text: string, start: number): string {
  let depth = 0;
  for (let i = start; i < text.length; i++) {
    const c = text[i];
    if (c === "{") depth++;
    else if (c === "}") depth--;
    else if (c === ">" && depth === 0) return text.slice(start, i + 1);
  }
  return text.slice(start);
}

function buttons(): { where: string; tag: string; body: string }[] {
  const found: { where: string; tag: string; body: string }[] = [];
  for (const file of TSX) {
    for (const match of file.text.matchAll(/<(Button|button)\b/g)) {
      const tag = openingTag(file.text, match.index);
      const close = file.text.indexOf(`</${match[1]}>`, match.index);
      const body =
        tag.endsWith("/>") || close === -1 ? "" : file.text.slice(match.index + tag.length, close);
      found.push({ where: `${file.path}:${lineOf(file.text, match.index)}`, tag, body });
    }
  }
  return found;
}

describe("UI conventions", () => {
  it("finds the source files", () => {
    expect(TSX.length).toBeGreaterThan(50);
  });

  it("every button does something: a click handler, a form submit, a link or passed-through props", () => {
    const dead = buttons()
      .filter(({ tag }) => !/onClick|type="submit"|asChild|\{\.\.\.|form=/.test(tag))
      .map(({ where }) => where);
    expect(dead).toEqual([]);
  });

  it("icon-only buttons have an accessible name", () => {
    const unnamed = buttons()
      .filter(({ tag, body }) => {
        if (/aria-label/.test(tag) || /sr-only/.test(body)) return false;
        const visibleText = body
          .replace(/<[A-Z][\w.]*[^>]*\/>/g, "") // self-closing components such as icons
          .replace(/<[^>]*>/g, "")
          .replace(/\s/g, "");
        return visibleText === "";
      })
      .map(({ where }) => where);
    expect(unnamed).toEqual([]);
  });

  it("only native interactive elements take clicks (keyboard users can reach them)", () => {
    const offenders = TSX.flatMap((file) =>
      [...file.text.matchAll(/<(div|span|li|tr|td|p|section)\b[^>]*\sonClick=/g)].map(
        (m) => `${file.path}:${lineOf(file.text, m.index)}`,
      ),
    );
    expect(offenders).toEqual([]);
  });

  it("has no placeholder links or not-yet-built features on show", () => {
    const offenders = TSX.flatMap((file) =>
      [...file.text.matchAll(/href="#"|coming soon|planned for phase|not implemented/gi)].map(
        (m) => `${file.path}:${lineOf(file.text, m.index)}`,
      ),
    );
    expect(offenders).toEqual([]);
  });

  it("formats dates, times and money only through lib/format", () => {
    const offenders = FILES.filter((f) => f.path !== join("lib", "format.ts")).flatMap((file) =>
      [...file.text.matchAll(/toLocale(Date|Time)?String\(/g)].map(
        (m) => `${file.path}:${lineOf(file.text, m.index)}`,
      ),
    );
    expect(offenders).toEqual([]);
  });

  it("every in-app link points at an existing page", () => {
    const pages = join(SRC, "app", "(staff)");
    const missing = new Set<string>();
    for (const file of FILES) {
      for (const m of file.text.matchAll(/["`](\/app(?:\/[a-z][a-z-]*)*)/g)) {
        const route = m[1] ?? "";
        if (!existsSync(join(pages, route))) missing.add(`${route} (${file.path})`);
      }
    }
    expect([...missing]).toEqual([]);
  });
});
