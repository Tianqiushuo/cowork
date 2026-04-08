#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
销售数字人 API 大数组导出与分块摘要脚本。
当任一数组超过 100 条时，将全量数据导出为 Excel，并生成分块摘要表供报告引用。
用法: python export_crm_arrays_to_excel.py --json <api_response.json> --customer <客户全称> [--out-dir <目录>]
"""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

try:
    import openpyxl
except ImportError:
    print("ERROR: 请先安装依赖: pip install openpyxl", flush=True)
    raise


ARRAY_CONFIG = {
    "CustomerVisitRecord": {"name_cn": "拜访记录", "date_key": "拜访日期", "stats_keys": ["客户名称"]},
    "CustomerProjectRecord": {"name_cn": "项目记录", "date_key": "跟进时间", "stats_keys": ["渠道名称", "项目状态"]},
    "CustomerClueInfo": {"name_cn": "线索信息", "date_key": "线索时间范围", "stats_keys": ["SXF触达渠道", "线索类型"]},
    "CustomerContactInfo": {"name_cn": "联系人", "date_key": "UpdateDate", "stats_keys": ["Name"]},
    "CustomerOrderInfo": {"name_cn": "下单明细", "date_key": "下单时间", "stats_keys": ["关联渠道", "行业", "产品线"]},
}

CHUNK_SIZE = 100
DATE_CANDIDATE_RE = re.compile(
    r"(\d{4}[年/\-.]\d{1,2}(?:[月/\-.]\d{1,2})?(?:[ T]\d{1,2}:\d{1,2}(?::\d{1,2})?)?(?:秒)?(?:日)?)"
)


def safe_str(v):
    if v is None:
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return str(v).strip()


def flatten_row(obj):
    if not isinstance(obj, dict):
        return {}
    return {k: safe_str(v) for k, v in obj.items()}


def parse_candidate_datetime(text):
    normalized = safe_str(text)
    if not normalized:
        return None
    normalized = (
        normalized.replace("年", "-")
        .replace("月", "-")
        .replace("日", "")
        .replace("秒", "")
        .replace("/", "-")
        .replace(".", "-")
        .replace("T", " ")
    )
    normalized = re.sub(r"\s+", " ", normalized).strip(" -")
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y-%m",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(normalized, fmt)
        except ValueError:
            continue
    return None


def extract_datetimes(value):
    text = safe_str(value)
    if not text:
        return []
    matches = DATE_CANDIDATE_RE.findall(text)
    parsed = [dt for dt in (parse_candidate_datetime(m) for m in matches) if dt]
    if parsed:
        return parsed
    fallback = parse_candidate_datetime(text)
    return [fallback] if fallback else []


def get_date_range(rows, date_key):
    parsed_vals = []
    for row in rows:
        parsed_vals.extend(extract_datetimes(row.get(date_key)))
    if not parsed_vals:
        return "", ""
    return (
        min(parsed_vals).strftime("%Y-%m-%d %H:%M:%S"),
        max(parsed_vals).strftime("%Y-%m-%d %H:%M:%S"),
    )


def distinct_values(rows, key):
    return set(safe_str(r.get(key)) for r in rows if r.get(key))


def write_sheet_from_rows(wb, sheet_name, rows, date_key, stats_keys):
    if not rows:
        ws = wb.create_sheet(sheet_name)
        ws.append(["（无数据）"])
        return

    all_keys = []
    seen = set()
    for r in rows:
        for k in r:
            if k not in seen:
                seen.add(k)
                all_keys.append(k)

    ws = wb.create_sheet(sheet_name)
    ws.append(all_keys)
    for r in rows:
        ws.append([r.get(k, "") for k in all_keys])

    if len(rows) > CHUNK_SIZE:
        ws_sum = wb.create_sheet(sheet_name + "_分块摘要")
        header = ["块序号", "本块条数", "时间起", "时间止"] + [f"{k}(去重数)" for k in stats_keys]
        ws_sum.append(header)

        for i in range(0, len(rows), CHUNK_SIZE):
            chunk = rows[i : i + CHUNK_SIZE]
            date_lo, date_hi = get_date_range(chunk, date_key)
            ws_sum.append(
                [i // CHUNK_SIZE + 1, len(chunk), date_lo, date_hi]
                + [len(distinct_values(chunk, k)) for k in stats_keys]
            )

        date_lo, date_hi = get_date_range(rows, date_key)
        ws_sum.append(
            ["全量", len(rows), date_lo, date_hi]
            + [len(distinct_values(rows, k)) for k in stats_keys]
        )


def main():
    parser = argparse.ArgumentParser(description="将 API 返回中的大数组导出为 Excel，并生成分块摘要")
    parser.add_argument("--json", required=True, help="API 返回的 JSON 文件路径（含 data 的完整响应）")
    parser.add_argument("--customer", required=True, help="客户工商全称，用于生成文件名")
    parser.add_argument("--out-dir", default=None, help="Excel 输出目录，默认为本 skill 的 output 目录")
    args = parser.parse_args()

    json_path = Path(args.json)
    if not json_path.is_file():
        print(f"ERROR: 文件不存在: {json_path}", flush=True)
        return 1

    with open(json_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    data = raw.get("data") if isinstance(raw, dict) else None
    if not data:
        print("ERROR: JSON 中缺少 data 节点", flush=True)
        return 1

    xr_crm = data.get("xr_crm") or {}

    # 自动定位输出目录：优先使用用户指定，否则使用 skill 的 output 目录
    if args.out_dir:
        out_dir = Path(args.out_dir)
    else:
        skill_root = Path(__file__).resolve().parent.parent
        out_dir = skill_root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    safe_name = re.sub(r'[<>:"/\\|?*]', "_", args.customer)[:50]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    excel_path = out_dir / f"{safe_name}_销售数字人数据_{ts}.xlsx"

    wb = openpyxl.Workbook()
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]

    overflow_arrays = []
    for arr_key, config in ARRAY_CONFIG.items():
        raw_rows = xr_crm.get(arr_key)
        rows = [flatten_row(r) for r in raw_rows if isinstance(r, dict)] if isinstance(raw_rows, list) else []
        stats_keys = [k for k in config["stats_keys"] if any(r.get(k) for r in rows)]
        write_sheet_from_rows(wb, config["name_cn"], rows, config["date_key"], stats_keys or ["（无）"])
        if len(rows) > CHUNK_SIZE:
            overflow_arrays.append(f"{config['name_cn']}({arr_key}): {len(rows)} 条，已导出并生成分块摘要")

    if not wb.sheetnames:
        wb.create_sheet("说明").append(["本客户无任何数组数据或 data.xr_crm 为空"])

    wb.save(excel_path)
    print(
        json.dumps(
            {
                "excel_path": str(excel_path),
                "overflow_arrays": overflow_arrays,
                "message": f"已导出至 {excel_path}",
            },
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    exit(main() or 0)
