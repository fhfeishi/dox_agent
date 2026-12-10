import { fileURLToPath } from "node:url";
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

const root = fileURLToPath(new URL('.', import.meta.url));
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) && !name.includes('.test.') ? [path] : [];
  });
}
const files = sources(root).map((path) => ({ path: relative(root, path).replaceAll("\\", "/"), text: readFileSync(path, 'utf8') }));

const DIRECTIVE = /eslint|@ts-|prettier-ignore|https?:\/\//;

test('source carries no explanatory comments, only tool directives', () => {
  const offenders = files.flatMap(({ path, text }) =>
    text.split('\n').flatMap((line, index) => {
      const trimmed = line.trimStart();
      if (!trimmed.startsWith('//') || DIRECTIVE.test(trimmed)) return [];
      return [`${path}:${index + 1}`];
    }));
  assert.deepEqual(offenders, []);
});

test('block comments stay on one line', () => {
  const offenders = files.flatMap(({ path, text }) => {
    const found: string[] = [];
    for (const match of text.matchAll(/\/\*([\s\S]*?)\*\//g)) {
      if (match[1].trim().includes('\n')) found.push(path);
    }
    return found;
  });
  assert.deepEqual([...new Set(offenders)], []);
});