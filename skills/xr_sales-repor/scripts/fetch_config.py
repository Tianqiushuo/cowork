# -*- coding: utf-8 -*-
"""
从API获取区域报告配置
用法:
  # 仅获取配置（输出到stdout）
  python fetch_config.py --region 四川 --quarter Q2

  # 获取配置并组装完整配置文件（自动生成带时间戳的文件名）
  python fetch_config.py --region 四川 --quarter Q2 --type weekly --start 2026-04-20 --end 2026-04-26

  # 自定义输出路径
  python fetch_config.py --region 四川 --quarter Q2 --type weekly --start 2026-04-20 --end 2026-04-26 --output custom_config.json
"""
import argparse
import json
import os
import sys
import urllib.request
import urllib.parse
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except (AttributeError, OSError):
    pass

# 默认API地址，会被API返回的 api_base 覆盖
DEFAULT_API_BASE = "http://200.200.0.76/sd/index.php/api/agent"


def fetch_config(region, quarter, api_base=None):
    """调用API获取区域季度配置"""
    base = api_base or DEFAULT_API_BASE
    region_encoded = urllib.parse.quote(region)
    url = f"{base}/getReportInfo?quarter={quarter}&region={region_encoded}"

    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")

        data = json.loads(raw)
        if data.get("code") != 0:
            return None, f"API返回错误: code={data.get('code')}, msg={data.get('msg', '未知')}"

        return data["data"], None

    except urllib.error.URLError as e:
        return None, f"网络请求失败: {e}"
    except json.JSONDecodeError as e:
        return None, f"API返回非JSON内容: {e}"
    except Exception as e:
        return None, f"未知错误: {e}"


def build_full_config(api_data, report_type, week_start, week_end):
    """将API数据与用户参数合并为 gen_report.py 所需的完整配置"""
    return {
        "report_type": report_type,
        "region": api_data["region"],
        "quarter": api_data["quarter"],
        "year": int(api_data["year"]),
        "quarter_start": api_data["quarter_start"],
        "quarter_end": api_data["quarter_end"],
        "report_week_start": week_start,
        "report_week_end": week_end,
        "api_base": api_data["api_base"],
        "targets": api_data["targets"],
    }


def generate_config_filename(region, quarter, report_type, start_date, end_date):
    """生成带时间戳的配置文件名

    格式: config_{区域}{季度}_{类型}_{开始日期}_{结束日期}_{时间戳}.json
    示例: config_四川区Q2_monthly_20260401_20260430_20260503_2230.json
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    start_str = start_date.replace("-", "")
    end_str = end_date.replace("-", "")
    type_str = "weekly" if report_type == "weekly" else "monthly"

    return f"config_{region}{quarter}_{type_str}_{start_str}_{end_str}_{timestamp}.json"


def main():
    parser = argparse.ArgumentParser(description="获取区域报告配置")
    parser.add_argument("--region", required=True, help="区域名称: 四川、深圳、华南、西北 等")
    parser.add_argument("--quarter", required=True, help="季度: Q1、Q2、Q3、Q4")
    parser.add_argument("--type", default=None, choices=["weekly", "monthly"],
                        help="报告类型（可选，指定后生成完整配置）")
    parser.add_argument("--start", default=None, help="报告周期开始日期 YYYY-MM-DD")
    parser.add_argument("--end", default=None, help="报告周期结束日期 YYYY-MM-DD")
    parser.add_argument("--output", default=None, help="输出配置文件路径（不指定则自动生成到 configs/ 目录）")
    parser.add_argument("--api-base", default=None, help="自定义API基础地址")
    args = parser.parse_args()

    # 获取API配置
    api_data, err = fetch_config(args.region, args.quarter, args.api_base)
    if err:
        print(json.dumps({"error": True, "msg": err}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)

    # 如果提供了完整参数，组装完整配置
    if args.type and args.start and args.end:
        result = build_full_config(api_data, args.type, args.start, args.end)

        # 确定输出路径
        if args.output:
            output_path = os.path.abspath(args.output)
        else:
            # 自动生成文件名到 configs/ 目录
            script_dir = os.path.dirname(os.path.abspath(__file__))
            skill_root = os.path.dirname(script_dir)
            configs_dir = os.path.join(skill_root, "configs")
            os.makedirs(configs_dir, exist_ok=True)

            filename = generate_config_filename(
                api_data["region"],
                api_data["quarter"],
                args.type,
                args.start,
                args.end
            )
            output_path = os.path.join(configs_dir, filename)

        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2))
        print(f"配置已写入: {output_path}")
    else:
        result = api_data
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
