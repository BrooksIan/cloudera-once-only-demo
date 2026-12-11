/**
 * Catalog contract tests. The English catalog is the source of truth: every
 * other locale must define exactly the same key set, and no catalog may ship
 * empty strings (a missing translation silently renders as "" otherwise).
 */
import { describe, it, expect } from "vitest";
import i18n, { SUPPORTED_LOCALES } from "../ui/src/i18n.js";

type Tree = { [k: string]: string | Tree };

function flatten(tree: Tree, prefix = ""): string[] {
  return Object.entries(tree).flatMap(([k, v]) =>
    typeof v === "string" ? [prefix ? `${prefix}.${k}` : k] : flatten(v, prefix ? `${prefix}.${k}` : k),
  );
}

function catalog(lang: string): Tree {
  const store = i18n.services.resourceStore.data as Record<string, { translation: Tree }>;
  const res = store[lang]?.translation;
  expect(res, `locale "${lang}" is not registered in i18n`).toBeDefined();
  return res;
}

describe("i18n catalogs", () => {
  it("every supported locale is registered with a translation resource", () => {
    for (const lang of SUPPORTED_LOCALES) catalog(lang);
  });

  it("english catalog has no empty strings", () => {
    const en = flatten(catalog("en"));
    const values = Object.values(i18n.services.resourceStore.data.en.translation);
    expect(en.length).toBeGreaterThan(10);
    expect(JSON.stringify(values)).not.toMatch(/:\s*""/);
  });

  it("every non-English catalog has exactly the english key set", () => {
    const enKeys = flatten(catalog("en")).sort();
    for (const lang of SUPPORTED_LOCALES) {
      if (lang === "en") continue;
      const keys = flatten(catalog(lang)).sort();
      expect(keys, `locale "${lang}" key set differs from en`).toEqual(enKeys);
    }
  });

  it("placeholders in non-English catalogs match the english placeholders", () => {
    const placeholder = /\{\{\s*\w+\s*\}\}/g;
    const enTree = catalog("en");
    for (const lang of SUPPORTED_LOCALES) {
      if (lang === "en") continue;
      const tree = catalog(lang);
      const walk = (a: Tree, b: Tree, path: string) => {
        for (const key of Object.keys(a)) {
          const av = a[key];
          const bv = b[key] as string | Tree | undefined;
          if (typeof av === "string") {
            expect(typeof bv).toBe("string");
            expect((bv as string).match(placeholder)?.sort(), `${lang}:${path}${key} placeholders`).toEqual(
              av.match(placeholder)?.sort(),
            );
          } else {
            walk(av, bv as Tree, `${path}${key}.`);
          }
        }
      };
      walk(enTree, tree, "");
    }
  });
});
