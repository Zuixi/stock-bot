import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const FRONTEND_ROOT = join(dirname(fileURLToPath(import.meta.url)), "../..");

export function walkFiles(dir, match) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walkFiles(full, match));
    else if (match.test(entry.name)) out.push(full);
  }
  return out;
}

export function createGate() {
  let failed = 0;
  const pass = (msg) => console.log(`PASS ${msg}`);
  const fail = (msg) => { console.log(`FAIL ${msg}`); failed += 1; };
  const check = (cond, passMsg, failMsg) => (cond ? pass(passMsg) : fail(failMsg));
  return { get failed() { return failed; }, pass, fail, check };
}

/** 剥掉 CSS 块注释（保留换行以维持行号；跳过 url(...) 与引号字符串内的 /*）。 */
export function stripCssComments(source) {
  let out = "", i = 0;
  const n = source.length;
  while (i < n) {
    const ch = source[i];
    if ((ch === "u" || ch === "U") && /^url\(/i.test(source.slice(i, i + 4))) {
      out += source.slice(i, i + 4);
      i += 4;
      let depth = 1, quote = null;
      while (i < n && depth > 0) {
        const c = source[i];
        if (quote) {
          out += c;
          if (c === "\\") { out += source[i + 1] ?? ""; i += 2; continue; }
          if (c === quote) quote = null;
        } else {
          if (c === '"' || c === "'") quote = c;
          else if (c === "(") depth += 1;
          else if (c === ")") depth -= 1;
          out += c;
        }
        i += 1;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      out += ch;
      i += 1;
      while (i < n) {
        if (source[i] === "\\") { out += source[i] + (source[i + 1] ?? ""); i += 2; continue; }
        out += source[i];
        if (source[i++] === ch) break;
      }
      continue;
    }
    if (ch === "/" && source[i + 1] === "*") {
      out += "  ";
      i += 2;
      while (i < n && !(source[i] === "*" && source[i + 1] === "/")) out += source[i++] === "\n" ? "\n" : " ";
      if (i < n) { out += "  "; i += 2; }
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
}

export function lineOf(text, index) {
  let line = 1;
  for (let i = 0; i < index && i < text.length; i += 1) if (text[i] === "\n") line += 1;
  return line;
}

function readVarArgs(text, start) {
  const args = [];
  let depth = 0, current = "", quote = null;
  for (let i = start; i < text.length; i += 1) {
    const ch = text[i];
    if (quote) {
      current += ch;
      if (ch === "\\") current += text[++i] ?? "";
      else if (ch === quote) quote = null;
      continue;
    }
    if (ch === '"' || ch === "'") { quote = ch; current += ch; continue; }
    if (ch === "(") { depth += 1; current += ch; continue; }
    if (ch === ")") {
      if (depth === 0) { args.push(current); return { args, end: i + 1 }; }
      depth -= 1; current += ch; continue;
    }
    if (ch === "," && depth === 0) { args.push(current); current = ""; continue; }
    current += ch;
  }
  args.push(current);
  return { args, end: text.length };
}

/** 解析文本里所有 var() 引用，逐引用判定自身是否有非空 fallback。 */
export function findVarRefs(text) {
  const refs = [];
  for (const m of text.matchAll(/\bvar\(/g)) {
    const { args } = readVarArgs(text, m.index + m[0].length);
    const nameMatch = (args[0] ?? "").trim().match(/^--[a-zA-Z0-9-]+/);
    if (nameMatch) {
      refs.push({ name: nameMatch[0], hasFallback: args.slice(1).some((a) => a.trim().length > 0), index: m.index });
    }
  }
  return refs;
}
