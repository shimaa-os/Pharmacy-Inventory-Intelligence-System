import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = resolve(process.cwd(), "src");

function walk(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? walk(path) : [path];
  });
}

function stripComments(code: string): string {
  return code
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .split("\n")
    .filter((line) => !line.trimStart().startsWith("//"))
    .join("\n");
}

/** JSX text nodes: `>some words<`, but not `>{expression}<`. */
const JSX_TEXT = />\s*[A-Za-z][^<>{}]*</g;
/** Visible attribute values written as literals instead of `{strings...}`. */
const LITERAL_VISIBLE_ATTRIBUTE = /\b(?:placeholder|aria-label|title|alt)="/;

const components = walk(SRC).filter(
  (path) =>
    path.endsWith(".tsx") && !path.endsWith(".test.tsx") && !path.includes(`${join("src", "test")}`),
);

describe("the strings module", () => {
  it("finds the components to check", () => {
    expect(components.length).toBeGreaterThan(0);
  });

  it("is the only place with user-visible text", () => {
    for (const path of components) {
      const code = stripComments(readFileSync(path, "utf8"));
      const name = relative(SRC, path).replaceAll("\\", "/");

      expect(code.match(JSX_TEXT) ?? [], `${name} renders literal text`).toEqual([]);
      expect(LITERAL_VISIBLE_ATTRIBUTE.test(code), `${name} has a literal visible attribute`).toBe(
        false,
      );
      expect(code.includes("@/lib/strings"), `${name} must import the strings module`).toBe(true);
    }
  });
});
