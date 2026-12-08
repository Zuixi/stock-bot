#!/usr/bin/env bash
# 自托管字体子集生成（仅构建期；需 python3 + fonttools[woff] + brotli）。
# 用法：bash scripts/subset-fonts.sh [OUT_DIR]
set -euo pipefail

OUT_DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)/public/fonts}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

NOTO_VF_URL="https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans/Variable/TTF/Subset/NotoSansSC-VF.ttf"
PLEX_URL="https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexmono"
NOTO_WEIGHTS=(400 500 600)

echo "==> 准备工具（fontTools + brotli）"
python3 - <<'PY'
import sys
try:
    import fontTools, brotli  # noqa: F401
except ImportError:
    sys.exit("缺少 fontTools/brotli：python3 -m pip install 'fonttools[woff]' brotli")
PY
PYFTSUBSET="$(command -v pyftsubset || echo python3 -m fontTools.subset)"
INSTANCER="$(command -v fonttools || echo python3 -m fontTools)"

echo "==> 下载字体源（不入库）"
curl -sSL -o "$WORK/NotoSansSC-VF.ttf" "$NOTO_VF_URL"
curl -sSL -o "$WORK/IBMPlexMono-Regular.ttf" "$PLEX_URL/IBMPlexMono-Regular.ttf"
curl -sSL -o "$WORK/IBMPlexMono-SemiBold.ttf" "$PLEX_URL/IBMPlexMono-SemiBold.ttf"

echo "==> 提取前端源码字符集"
SRC_ROOT="$(cd "$(dirname "$0")/../src" && pwd)"
python3 - "$SRC_ROOT" "$WORK/charset.txt" <<'PY'
import os, sys
root, out = sys.argv[1], sys.argv[2]
chars = set("0123456789+-%.,:;()[]{}<>/\\| \u00b7\u2014\u2018\u2019\u201c\u201d\u2026\uff0c\u3002\uff1a\uff1b\uff01\uff1f\uff08\uff09\u300a\u300b")
for dp, _, fns in os.walk(root):
    for fn in fns:
        if fn.endswith((".ts", ".tsx", ".css", ".html")):
            with open(os.path.join(dp, fn), encoding="utf-8", errors="ignore") as fh:
                chars.update(fh.read())
p = os.path.join(root, "..", "index.html")
if os.path.exists(p):
    with open(p, encoding="utf-8", errors="ignore") as fh:
        chars.update(fh.read())
with open(out, "w", encoding="utf-8") as fh:
    fh.write("".join(sorted(chars)))
print(f"    字符集 {len(chars)} 个字符（其中 CJK {sum(1 for c in chars if '\u4e00' <= c <= '\u9fff')} 个）")
PY

echo "==> 实例化并子集化（woff2）"
mkdir -p "$OUT_DIR"
for w in "${NOTO_WEIGHTS[@]}"; do
  $INSTANCER varLib.instancer -q -o "$WORK/noto-$w.ttf" "$WORK/NotoSansSC-VF.ttf" "wght=$w" >/dev/null
  $PYFTSUBSET "$WORK/noto-$w.ttf" --text-file="$WORK/charset.txt" --flavor=woff2 \
    --layout-features='*' --no-hinting --desubroutinize \
    --output-file="$OUT_DIR/noto-sans-sc-$w.subset.woff2" >/dev/null
done
printf '0123456789+-%%,.万亿' > "$WORK/charset-num.txt"
$PYFTSUBSET "$WORK/IBMPlexMono-Regular.ttf" --text-file="$WORK/charset-num.txt" --flavor=woff2 \
  --output-file="$OUT_DIR/ibm-plex-mono-400.subset.woff2" >/dev/null
$PYFTSUBSET "$WORK/IBMPlexMono-SemiBold.ttf" --text-file="$WORK/charset-num.txt" --flavor=woff2 \
  --output-file="$OUT_DIR/ibm-plex-mono-600.subset.woff2" >/dev/null

echo "==> 产物体积（对照 §0-C 预算：Noto 约 120KB×2 字重、Plex 约 15KB）"
ls -l "$OUT_DIR"
NOTO_TOTAL=$(stat -f%z "$OUT_DIR/noto-sans-sc-400.subset.woff2" 2>/dev/null || stat -c%s "$OUT_DIR/noto-sans-sc-400.subset.woff2")
if [ "$NOTO_TOTAL" -gt 122880 ]; then
  echo "    ❌ 单字重 Noto 子集 = ${NOTO_TOTAL} B > 预算 122,880 B —— 依 §0-C 裁定应降级 **C2**" >&2
  exit 2
fi
echo "    ✅ 在预算内 —— 在 src/app/styles/theme.css 中配置 @font-face 与 --font-ui/--font-num 即可启用"
