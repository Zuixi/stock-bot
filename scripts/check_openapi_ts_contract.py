#!/usr/bin/env python3
"""Mechanical OpenAPI <-> TypeScript contract gate for /api/v1/risk.

Loads FastAPI's ``app.openapi()`` in-process (zero running server/DB/Redis)
and verifies:
1. Every ``/api/v1/risk...`` endpoint path + HTTP method called in
   ``frontend/src/shared/api/risk.ts`` exists in OpenAPI ``paths``.
2. Every field (including nested object & array-item fields) expected by
   exported TypeScript response interfaces in ``risk.ts`` exists in the
   corresponding OpenAPI component schema (resolving ``$ref`` / ``anyOf``).
3. Every required field in backend request body schemas exists in the
   corresponding TypeScript input interface / inline body type.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
RISK_TS_PATH = ROOT / "frontend" / "src" / "shared" / "api" / "risk.ts"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Explicit mapping between TS interface names and OpenAPI component schema names.
RESPONSE_INTERFACE_MAP: dict[str, str] = {
    "RiskPositionRecord": "RiskPositionRecordOut",
    "RiskPortfolioOut": "RiskPortfolioOut",
    "RiskDashboardOut": "RiskDashboardOut",
    "WhatIfCheck": "WhatIfCheckOut",
    "WhatIfOut": "WhatIfOut",
    "StressScenarioOut": "StressScenarioOut",
    "StressTestOut": "StressTestOut",
    "SystemicRiskOut": "SystemicRiskOut",
    "RiskRuleConfigOut": "RiskRuleConfigOut",
    "RiskAuditLogOut": "RiskAuditLogOut",
    "RiskAuditSummaryOut": "RiskAuditSummaryOut",
}

REQUEST_INTERFACE_MAP: dict[str, str] = {
    "RiskPositionUpsertIn": "RiskPositionUpsertIn",
    "RiskPositionPatchIn": "RiskPositionPatchIn",
    "RiskAuditCreateIn": "RiskAuditCreateIn",
}

INLINE_BODY_FUNC_MAP: dict[str, str] = {
    "updateRiskPortfolio": "RiskPortfolioUpdateIn",
    "importRiskPositions": "RiskPositionImportIn",
    "runWhatIf": "WhatIfRequestIn",
    "runCustomStressTest": "CustomStressIn",
}


@dataclass
class TsField:
    name: str
    optional: bool
    nested: TsObject | None = None
    is_array: bool = False


@dataclass
class TsObject:
    fields: dict[str, TsField] = field(default_factory=dict)


def _find_matching_brace(text: str, open_idx: int) -> int:
    depth = 0
    in_str: str | None = None
    escape = False
    for idx in range(open_idx, len(text)):
        ch = text[idx]
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str is not None:
            escape = True
            continue
        if ch in ('"', "'", "`"):
            if in_str is None:
                in_str = ch
            elif in_str == ch:
                in_str = None
            continue
        if in_str is not None:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return idx
    raise ValueError(f"Unmatched '{{' at index {open_idx}")


def _split_top_level_entries(body: str) -> list[str]:
    entries: list[str] = []
    depth_brace = 0
    depth_angle = 0
    depth_paren = 0
    depth_bracket = 0
    in_str: str | None = None
    escape = False
    start = 0

    for idx, ch in enumerate(body):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str is not None:
            escape = True
            continue
        if ch in ('"', "'", "`"):
            if in_str is None:
                in_str = ch
            elif in_str == ch:
                in_str = None
            continue
        if in_str is not None:
            continue
        if ch == "{":
            depth_brace += 1
        elif ch == "}":
            depth_brace -= 1
        elif ch == "<":
            depth_angle += 1
        elif ch == ">":
            depth_angle = max(0, depth_angle - 1)
        elif ch == "(":
            depth_paren += 1
        elif ch == ")":
            depth_paren -= 1
        elif ch == "[":
            depth_bracket += 1
        elif ch == "]":
            depth_bracket -= 1
        elif (
            ch in (";", "\n")
            and depth_brace == 0
            and depth_angle == 0
            and depth_paren == 0
            and depth_bracket == 0
        ):
            chunk = body[start:idx].strip()
            if chunk:
                entries.append(chunk)
            start = idx + 1

    tail = body[start:].strip()
    if tail:
        entries.append(tail)
    return entries


def _parse_ts_object_body(body: str) -> TsObject:
    obj = TsObject()
    for entry in _split_top_level_entries(body):
        # Strip trailing semicolon / comma
        cleaned = entry.strip().rstrip(";,").strip()
        if not cleaned or cleaned.startswith("//"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)(\?)?\s*:\s*(.+)$", cleaned, re.DOTALL)
        if not m:
            continue
        name = m.group(1)
        optional = m.group(2) == "?"
        type_expr = m.group(3).strip()

        nested: TsObject | None = None
        is_array = False

        if type_expr.startswith("Array<") and "{" in type_expr:
            inner_open = type_expr.index("{")
            inner_close = _find_matching_brace(type_expr, inner_open)
            nested = _parse_ts_object_body(type_expr[inner_open + 1 : inner_close])
            is_array = True
        elif type_expr.startswith("{"):
            inner_close = _find_matching_brace(type_expr, 0)
            nested = _parse_ts_object_body(type_expr[1:inner_close])
            suffix = type_expr[inner_close + 1 :].strip()
            is_array = suffix.startswith("[]")

        obj.fields[name] = TsField(
            name=name,
            optional=optional,
            nested=nested,
            is_array=is_array,
        )
    return obj


def _parse_exported_interfaces(ts_text: str) -> dict[str, TsObject]:
    interfaces: dict[str, TsObject] = {}
    for m in re.finditer(r"export\s+interface\s+([A-Za-z0-9_]+)\s*\{", ts_text):
        name = m.group(1)
        open_idx = m.end() - 1
        close_idx = _find_matching_brace(ts_text, open_idx)
        interfaces[name] = _parse_ts_object_body(ts_text[open_idx + 1 : close_idx])
    return interfaces


def _parse_inline_body_params(ts_text: str) -> dict[str, TsObject]:
    bodies: dict[str, TsObject] = {}
    for func_name in INLINE_BODY_FUNC_MAP:
        pat = re.compile(
            rf"export\s+function\s+{re.escape(func_name)}\s*\([^)]*?\bbody\s*:\s*\{{",
            re.DOTALL,
        )
        m = pat.search(ts_text)
        if not m:
            continue
        open_idx = m.end() - 1
        close_idx = _find_matching_brace(ts_text, open_idx)
        bodies[func_name] = _parse_ts_object_body(ts_text[open_idx + 1 : close_idx])
    return bodies


def _extract_ts_endpoints(ts_text: str) -> list[tuple[str, str]]:
    """Extract (METHOD, normalized_path) pairs from request<...>(...) calls."""
    endpoints: list[tuple[str, str]] = []
    pat = re.compile(
        r"request<[^>]+>\(\s*([\"'`])(/api/v1/risk[^\"'`]*)\1\s*(?:,\s*(\{))?",
        re.DOTALL,
    )
    for m in pat.finditer(ts_text):
        raw_path = m.group(2)
        norm_path = re.sub(r"\$\{encodeURIComponent\(([^)]+)\)\}", r"{\1}", raw_path)
        method = "GET"
        if m.group(3) == "{":
            opts_open = m.start(3)
            opts_close = _find_matching_brace(ts_text, opts_open)
            opts_block = ts_text[opts_open : opts_close + 1]
            method_m = re.search(
                r"""method\s*:\s*["'](GET|POST|PUT|PATCH|DELETE)["']""", opts_block
            )
            if method_m:
                method = method_m.group(1)
        endpoints.append((method, norm_path))
    return endpoints


def _resolve_schema(
    node: dict[str, Any],
    components: dict[str, Any],
) -> dict[str, Any]:
    """Resolve $ref and nullable anyOf/allOf wrappers in OpenAPI 3.1 schemas."""
    cur = node
    seen: set[str] = set()
    while True:
        if "$ref" in cur:
            ref = cur["$ref"]
            if ref in seen:
                break
            seen.add(ref)
            name = ref.rsplit("/", 1)[-1]
            cur = components[name]
            continue
        if "anyOf" in cur:
            non_null = [s for s in cur["anyOf"] if s.get("type") != "null"]
            if len(non_null) == 1:
                cur = non_null[0]
                continue
        if "allOf" in cur and len(cur["allOf"]) == 1:
            cur = cur["allOf"][0]
            continue
        break
    return cur


def _verify_response_tree(
    ts_obj: TsObject,
    schema_node: dict[str, Any],
    components: dict[str, Any],
    path_prefix: str,
    errors: list[str],
) -> None:
    resolved = _resolve_schema(schema_node, components)
    props: dict[str, Any] = resolved.get("properties", {})
    for field_name, ts_field in ts_obj.fields.items():
        full_name = f"{path_prefix}.{field_name}"
        if field_name not in props:
            errors.append(f"Response field missing in OpenAPI schema: {full_name}")
            continue
        if ts_field.nested is not None:
            prop_schema = _resolve_schema(props[field_name], components)
            if ts_field.is_array:
                if prop_schema.get("type") != "array" or "items" not in prop_schema:
                    errors.append(
                        f"Expected array schema for {full_name}, got {prop_schema.get('type')}"
                    )
                    continue
                target_schema = prop_schema["items"]
            else:
                target_schema = prop_schema
            _verify_response_tree(
                ts_field.nested,
                target_schema,
                components,
                full_name,
                errors,
            )


def _verify_request_required_fields(
    ts_obj: TsObject,
    schema_node: dict[str, Any],
    components: dict[str, Any],
    label: str,
    errors: list[str],
) -> None:
    resolved = _resolve_schema(schema_node, components)
    required_fields: list[str] = resolved.get("required", [])
    props: dict[str, Any] = resolved.get("properties", {})
    for req_name in required_fields:
        ts_field = ts_obj.fields.get(req_name)
        if ts_field is None:
            errors.append(f"Required backend field missing in TS input {label}: {req_name}")
        elif ts_field.optional:
            errors.append(f"Required backend field is optional (?) in TS input {label}: {req_name}")
    for ts_name in ts_obj.fields:
        if ts_name not in props:
            errors.append(f"TS input field not in backend schema {label}: {ts_name}")


def main() -> int:
    if not RISK_TS_PATH.is_file():
        print(f"FAIL: missing {RISK_TS_PATH}", file=sys.stderr)
        return 1

    from app.main import app  # noqa: PLC0415

    openapi = app.openapi()
    paths: dict[str, Any] = openapi.get("paths", {})
    components: dict[str, Any] = openapi.get("components", {}).get("schemas", {})

    ts_text = RISK_TS_PATH.read_text(encoding="utf-8")
    errors: list[str] = []

    # 1. Verify every /api/v1/risk endpoint in risk.ts exists in OpenAPI paths.
    ts_endpoints = _extract_ts_endpoints(ts_text)
    if not ts_endpoints:
        errors.append("No /api/v1/risk endpoints parsed from frontend/src/shared/api/risk.ts")

    for method, path in ts_endpoints:
        path_item = paths.get(path)
        if path_item is None:
            errors.append(f"Endpoint path missing in OpenAPI: {method} {path}")
        elif method.lower() not in path_item:
            errors.append(f"HTTP method missing in OpenAPI: {method} {path}")

    # 2. Verify all response interfaces (including nested objects/arrays).
    interfaces = _parse_exported_interfaces(ts_text)
    verified_schemas = 0

    for ts_name, oa_name in RESPONSE_INTERFACE_MAP.items():
        ts_obj = interfaces.get(ts_name)
        if ts_obj is None:
            errors.append(f"TS interface not found in risk.ts: {ts_name}")
            continue
        oa_schema = components.get(oa_name)
        if oa_schema is None:
            errors.append(f"OpenAPI component schema not found: {oa_name}")
            continue
        _verify_response_tree(ts_obj, oa_schema, components, ts_name, errors)
        verified_schemas += 1

    # 3. Verify all request input interfaces & inline body schemas.
    for ts_name, oa_name in REQUEST_INTERFACE_MAP.items():
        ts_obj = interfaces.get(ts_name)
        if ts_obj is None:
            errors.append(f"TS input interface not found in risk.ts: {ts_name}")
            continue
        oa_schema = components.get(oa_name)
        if oa_schema is None:
            errors.append(f"OpenAPI input schema not found: {oa_name}")
            continue
        _verify_request_required_fields(ts_obj, oa_schema, components, ts_name, errors)
        verified_schemas += 1

    inline_bodies = _parse_inline_body_params(ts_text)
    for func_name, oa_name in INLINE_BODY_FUNC_MAP.items():
        ts_obj = inline_bodies.get(func_name)
        if ts_obj is None:
            errors.append(f"TS inline body param not found for function: {func_name}")
            continue
        oa_schema = components.get(oa_name)
        if oa_schema is None:
            errors.append(f"OpenAPI input schema not found: {oa_name}")
            continue
        _verify_request_required_fields(ts_obj, oa_schema, components, f"{func_name}(body)", errors)
        verified_schemas += 1

    if errors:
        print(f"FAIL OpenAPI<->TS contract ({len(errors)} error(s)):")
        for err in errors:
            print(f"  - {err}")
        return 1

    print(
        f"PASS OpenAPI<->TS contract: {len(ts_endpoints)} endpoints, "
        f"{verified_schemas} schemas verified"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
