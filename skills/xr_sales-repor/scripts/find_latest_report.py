# -*- coding: utf-8 -*-
"""
查找 output 目录下已生成的报告。

用法:
  # 查找所有报告
  python find_latest_report.py

  # 按区域过滤
  python find_latest_report.py --region 四川

  # 按区域+类型过滤，只返回最新一个
  python find_latest_report.py --region 四川 --type weekly --latest

  # 指定自定义 output 目录
  python find_latest_report.py --output-dir /data/xr_sales-repor/output

返回: JSON格式（stdout）
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8')
except (AttributeError, OSError):
    pass


def get_default_output_dir():
    """默认 output 目录：脚本所在位置的 ../output"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(script_dir, "..", "output")


def find_reports(output_dir, region=None, report_type=None):
    """扫描 output 目录，返回报告列表（按时间戳降序）"""
    output_dir = os.path.abspath(output_dir)
    if not os.path.isdir(output_dir):
        return []

    reports = []
    pattern = re.compile(r"工作主线分析-(.+?)-(\d{8})-(\d{8})-(\d{4}_\d{4})")

    for name in os.listdir(output_dir):
        full_path = os.path.join(output_dir, name)
        if not os.path.isdir(full_path):
            continue

        m = pattern.match(name)
        if not m:
            continue

        r_region = m.group(1)
        start_raw = m.group(2)
        end_raw = m.group(3)
        timestamp = m.group(4)

        # 区域过滤
        if region and region not in r_region:
            continue

        # 格式化日期
        start_fmt = f"{start_raw[:4]}-{start_raw[4:6]}-{start_raw[6:]}"
        end_fmt = f"{end_raw[:4]}-{end_raw[4:6]}-{end_raw[6:]}"

        # 判断周报/月报
        try:
            d_start = datetime.strptime(start_raw, "%Y%m%d")
            d_end = datetime.strptime(end_raw, "%Y%m%d")
            days = (d_end - d_start).days + 1
            r_type = "weekly" if days <= 7 else "monthly"
        except ValueError:
            r_type = "unknown"

        if report_type and r_type != report_type:
            continue

        # 检查关键文件（兼容 report_备用.xlsx / report_备用.pdf）
        has_pdf = (os.path.exists(os.path.join(full_path, "report.pdf"))
                   or os.path.exists(os.path.join(full_path, "report_备用.pdf")))
        has_md = os.path.exists(os.path.join(full_path, "report.md"))
        has_html = os.path.exists(os.path.join(full_path, "report.html"))
        has_xlsx = (os.path.exists(os.path.join(full_path, "report.xlsx"))
                    or os.path.exists(os.path.join(full_path, "report_备用.xlsx")))
        summary_dir = os.path.join(full_path, "data", "summary")
        has_summary = os.path.isdir(summary_dir)

        summary_files = []
        if has_summary:
            summary_files = sorted(os.listdir(summary_dir))

        reports.append({
            "dir_name": name,
            "path": full_path,
            "region": r_region,
            "start_date": start_fmt,
            "end_date": end_fmt,
            "timestamp": timestamp,
            "type": r_type,
            "days": days if r_type != "unknown" else None,
            "files": {
                "pdf": has_pdf,
                "md": has_md,
                "html": has_html,
                "xlsx": has_xlsx,
                "summary": has_summary,
                "summary_files": summary_files,
            },
        })

    # 按时间戳降序
    reports.sort(key=lambda x: x["timestamp"], reverse=True)
    return reports


def main():
    parser = argparse.ArgumentParser(description="查找已生成的报告")
    parser.add_argument("--region", default=None, help="区域名称过滤（模糊匹配）")
    parser.add_argument("--type", default=None, choices=["weekly", "monthly"],
                        help="报告类型过滤")
    parser.add_argument("--latest", action="store_true", help="只返回最新一个")
    parser.add_argument("--output-dir", default=None,
                        help="自定义 output 目录路径（默认为 ../../output）")
    args = parser.parse_args()

    output_dir = args.output_dir or get_default_output_dir()
    reports = find_reports(output_dir, region=args.region, report_type=args.type)

    if not reports:
        result = {
            "found": False,
            "count": 0,
            "msg": "未找到匹配的报告",
            "search_dir": os.path.abspath(output_dir),
        }
    elif args.latest:
        result = {
            "found": True,
            "count": 1,
            "latest": reports[0],
        }
    else:
        result = {
            "found": True,
            "count": len(reports),
            "latest": reports[0],
            "all": reports,
        }

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
