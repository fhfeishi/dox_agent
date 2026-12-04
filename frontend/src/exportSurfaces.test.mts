import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 导出出口只有服务端（设计 §6.1，2026-12-04）。
 *
 * 教训：对话工作台的「导出诊断 JSON」原来在浏览器里拼一个 Blob 直接下载——绕过服务端，
 * 没有水印，也不受导出清单管理，等于一个能随手转发的原件。这条测试钉住：组件里不许
 * 自己造文件下载。
 */

const ROOT = new URL('./', import.meta.url).pathname;

function componentFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return componentFiles(path);
    return entry.name.endsWith('.tsx') || entry.name.endsWith('.ts') ? [path] : [];
  });
}

test('no component builds its own download blob', () => {
  const offenders: string[] = [];
  for (const path of componentFiles(join(ROOT, 'components'))) {
    const body = readFileSync(path, 'utf8');
    if (!body.includes('createObjectURL') || !body.includes('download')) continue;
    // 允许：把服务端已经做好（带水印）的字节转成下载链接。判据是 createObjectURL 的参数
    // 来自一次 await 的服务端调用，而不是页面上拼出来的字符串。
    const fromServer = /createObjectURL\(\s*await\s/.test(body);
    if (!fromServer) offenders.push(path);
  }
  assert.deepEqual(offenders, [], 'these components build a download blob instead of using a server export');
});

test('the session export carries its diagnostics inside the PDF, not as a second file', () => {
  const body = readFileSync(join(ROOT, 'sessionExport.ts'), 'utf8');
  assert.ok(body.includes('diagnostics'), 'session export must accept diagnostics');
  assert.ok(!body.includes('application/json'), 'a JSON download would bypass the watermark');
});
