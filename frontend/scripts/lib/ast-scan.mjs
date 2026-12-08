import ts from "typescript";

const report = (onError, message) => {
  if (typeof onError === "function") onError(message);
  else throw new Error(message);
};

/** 解析 .ts/.tsx 为 AST；解析诊断字段缺失或含语法错误时失败关闭（fail-closed）。 */
export function parseSource(fileName, text, onError) {
  const sf = ts.createSourceFile(
    fileName,
    text,
    ts.ScriptTarget.Latest,
    true,
    fileName.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  );
  if (!("parseDiagnostics" in sf)) {
    report(
      onError,
      `${fileName} 无法读取解析诊断：本版 typescript 的 SourceFile 上没有 \`parseDiagnostics\` 字段` +
        `（请改用公开 API 如 \`ts.createProgram\` + \`program.getSyntacticDiagnostics()\`）`
    );
    return sf;
  }
  const diags = sf.parseDiagnostics;
  if (diags.length > 0) {
    const first = diags[0];
    const { line, character } = sf.getLineAndCharacterOfPosition(first.start ?? 0);
    report(
      onError,
      `${fileName}:${line + 1}:${character + 1} 解析失败：` +
        ts.flattenDiagnosticMessageText(first.messageText, " ") +
        (diags.length > 1 ? `（另有 ${diags.length - 1} 条同类诊断）` : "")
    );
  }
  return sf;
}

export function walk(node, visit) {
  visit(node);
  node.forEachChild((child) => walk(child, visit));
}
