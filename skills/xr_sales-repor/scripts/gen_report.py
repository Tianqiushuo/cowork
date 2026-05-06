# -*- coding: utf-8 -*-
"""
区域周报/月报生成脚本
功能：获取接口数据 → 存Excel → 生成MD/HTML/PDF报告
用法：python gen_report.py <配置文件路径>
示例：python gen_report.py configs/config_四川区Q2_monthly_20260401_20260430.json
"""
import json, os, sys, tempfile, urllib.request, base64, functools
from datetime import datetime

# === 沙箱环境输出兼容 ===
# 沙箱中 stdout 非 TTY，Python 默认全缓冲导致 print 输出被吞掉
# 1. 强制每次 print 都 flush
print = functools.partial(print, flush=True)
# 2. 安全设置 UTF-8 编码（沙箱 stdout 可能不支持 reconfigure）
try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except (AttributeError, OSError):
    pass

from openpyxl import Workbook
import matplotlib
matplotlib.use('Agg')  # 无头模式，不需要 GUI
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # 技能根目录
OUTPUT = os.path.join(BASE, "output")
os.makedirs(OUTPUT, exist_ok=True)
TMP = tempfile.gettempdir()

# ===== matplotlib 中文字体配置 =====
def _setup_chinese_font():
    """自动查找可用的中文字体"""
    candidates = [
        'SimHei', 'Microsoft YaHei', 'WenQuanYi Micro Hei', 'WenQuanYi Zen Hei',
        'Noto Sans CJK SC', 'Noto Sans SC', 'Source Han Sans SC', 'AR PL UMing CN',
        'Droid Sans Fallback', 'DejaVu Sans',
    ]
    available = {f.name for f in fm.fontManager.ttflist}
    for name in candidates:
        if name in available:
            return name
    return None

_CN_FONT = _setup_chinese_font()
if _CN_FONT:
    plt.rcParams['font.sans-serif'] = [_CN_FONT, 'DejaVu Sans']
else:
    plt.rcParams['font.sans-serif'] = ['DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

# ===== matplotlib 图表生成函数 =====
PALETTE_MPL = ['#2563eb', '#0f9f8f', '#f59e0b', '#7c3aed', '#ef4444', '#14b8a6', '#64748b', '#84cc16']

def _chart_to_base64(fig):
    """将 matplotlib figure 转为 base64 data URI（嵌入 HTML 无需外部文件）"""
    import io
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=150, bbox_inches='tight', facecolor='white', edgecolor='none')
    plt.close(fig)
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode('ascii')
    return f"data:image/png;base64,{b64}"

def make_bar_chart(labels, datasets, title=None, width=9, height=3.5, value_on_top=True):
    """生成分组柱形图，返回 base64 data URI
    datasets: [{"label": "目标", "data": [...], "color": "#xxx"}, ...]
    """
    fig, ax = plt.subplots(figsize=(width, height))
    import numpy as np
    x = np.arange(len(labels))
    n = len(datasets)
    bar_w = 0.7 / max(n, 1)
    for i, ds in enumerate(datasets):
        offset = (i - (n - 1) / 2) * bar_w
        bars = ax.bar(x + offset, ds['data'], bar_w, label=ds['label'],
                      color=ds.get('color', PALETTE_MPL[i % len(PALETTE_MPL)]),
                      edgecolor='white', linewidth=0.5, zorder=3)
        if value_on_top:
            for bar in bars:
                h = bar.get_height()
                if h > 0:
                    ax.text(bar.get_x() + bar.get_width() / 2, h, str(round(h, 1)),
                            ha='center', va='bottom', fontsize=9, fontweight='bold')
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=10)
    ax.set_ylim(bottom=0)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='y', alpha=0.3, zorder=0)
    if title:
        ax.set_title(title, fontsize=13, fontweight='bold', pad=12)
    if n > 1:
        ax.legend(fontsize=9, frameon=False)
    fig.tight_layout()
    return _chart_to_base64(fig)

def make_hbar_chart(labels, values, colors=None, title=None, width=9, height=None, show_pct=True):
    """生成水平条形图（按数值降序排列），返回 base64 data URI
    height 不指定时按类别数自动计算
    """
    # 按数值降序排列
    pairs = sorted(zip(labels, values), key=lambda x: x[1], reverse=True)
    s_labels = [p[0] for p in pairs]
    s_values = [p[1] for p in pairs]
    n = len(s_labels)
    if height is None:
        height = max(2.5, n * 0.45 + 1.0)
    bg = colors
    if bg:
        # 颜色也要跟着排序
        orig_order = {l: c for l, c in zip(labels, bg)}
        s_colors = [orig_order.get(l, PALETTE_MPL[i % len(PALETTE_MPL)]) for i, l in enumerate(s_labels)]
    else:
        s_colors = [PALETTE_MPL[i % len(PALETTE_MPL)] for i in range(n)]

    fig, ax = plt.subplots(figsize=(width, height))
    import numpy as np
    y = np.arange(n)
    bars = ax.barh(y, s_values, color=s_colors, edgecolor='white', linewidth=0.5, height=0.6, zorder=3)

    total = sum(s_values) if sum(s_values) > 0 else 1
    for bar, val in zip(bars, s_values):
        # 数值标签放在条形右侧
        pct_str = f'  ({val/total*100:.1f}%)' if show_pct and val > 0 else ''
        display_val = str(int(val)) if val == int(val) else f'{val:.1f}'
        ax.text(bar.get_width() + max(s_values) * 0.01, bar.get_y() + bar.get_height() / 2,
                f'{display_val}{pct_str}', ha='left', va='center', fontsize=9, fontweight='bold')

    ax.set_yticks(y)
    ax.set_yticklabels(s_labels, fontsize=10)
    ax.invert_yaxis()  # 最大值在最上面
    ax.set_xlim(0, max(s_values) * 1.3 if s_values else 1)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    ax.tick_params(axis='x', length=0)
    ax.set_xticklabels([])
    ax.grid(axis='x', alpha=0.2, zorder=0)
    if title:
        ax.set_title(title, fontsize=13, fontweight='bold', color='#1e3a8a', pad=12, loc='left')
    fig.tight_layout()
    return _chart_to_base64(fig)

# ===== 0. 加载配置 =====
config_file = sys.argv[1] if len(sys.argv) > 1 else None
if not config_file:
    print("❌ 用法: python gen_report.py <配置文件路径>")
    print("   示例: python gen_report.py configs/config_四川区Q2_monthly_20260401_20260430_20260503_2230.json")
    sys.exit(1)

# 支持相对路径和绝对路径
if not os.path.isabs(config_file):
    config_path = os.path.join(BASE, config_file)
else:
    config_path = config_file

if not os.path.exists(config_path):
    print(f"❌ 配置文件不存在: {config_path}")
    sys.exit(1)

with open(config_path, "r", encoding="utf-8") as f:
    CFG = json.load(f)

print(f"=== 加载配置：{CFG['region']} {CFG['quarter']} ===")

API = CFG["api_base"]
REGION = CFG["region"]
QUARTER = CFG["quarter"]
Q_START = CFG["quarter_start"]
Q_END = CFG["quarter_end"]
WK_START = CFG["report_week_start"]
WK_END = CFG["report_week_end"]
TARGETS = CFG["targets"]
PERSONNEL = CFG.get("personnel", {})

# ===== 0.5 报告类型检测与文案映射 =====
REPORT_TYPE = CFG.get("report_type", "weekly")
IS_MONTHLY = REPORT_TYPE == "monthly"
_P = "月" if IS_MONTHLY else "周"
_TP = "本月" if IS_MONTHLY else "本周"
_LP = "本月" if IS_MONTHLY else "上周"

_FILE_BASE = f"工作主线分析-{REGION}-{WK_START.replace('-','')}-{WK_END.replace('-','')}-{datetime.now().strftime('%m%d_%H%M')}"

TEXTS = {
    "report_title": f"{REGION}{_P}工作主线分析",
    "report_subtitle": f"{'月度' if IS_MONTHLY else ''}销售过程与经营结果综合检视 · 商机 / 渠道 / KA客户 / 项目管理",
    "file_base": _FILE_BASE,
    "last_period": f"{_LP}新增",
    "this_period": _TP,
    "period_action": f"{_TP}销售动作",
    "period_new_top": f"{_TP}新增商机TOP10",
    "period_channel": f"{_TP}渠道销售动作",
    "period_progress": f"{_TP}有明显进展",
    "period_no_progress": f"{_TP}无明显进展",
    "period_work": f"{_TP}工作量",
    "period_opp": f"{_TP}商机",
    "period_visit": f"{_TP}有拜访的KA客户明细",
    "period_ka_visit": f"{_TP}KA客户拜访明细",
    "period_new_proj": f"{_TP}新增",
    "next_period": "下月" if IS_MONTHLY else "下周",
    "next_plan": "下月计划" if IS_MONTHLY else "下周计划",
}

print(f"=== 报告类型：{'月报' if IS_MONTHLY else '周报'} ===")

# ===== 0.6 输出目录结构 =====
OUT_DIR = os.path.join(OUTPUT, TEXTS['file_base'])
os.makedirs(os.path.join(OUT_DIR, "data", "raw"), exist_ok=True)
os.makedirs(os.path.join(OUT_DIR, "data", "summary"), exist_ok=True)

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# URL编码区域名
import urllib.parse
REGION_ENCODED = urllib.parse.quote(REGION)

# ===== 1. 获取数据 =====
def fetch(url, save_name):
    path = os.path.join(TMP, save_name)
    print(f"  获取 {save_name}...")
    try:
        urllib.request.urlretrieve(url, path)
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        if content.startswith("<!DOCTYPE") or content.startswith("<html"):
            print(f"  ⚠️ {save_name} 返回HTML错误页面，尝试使用缓存")
            return None
        return json.loads(content)
    except Exception as e:
        print(f"  ⚠️ {save_name} 请求失败({e})，尝试使用缓存")
        return None

def fetch_all():
    area = REGION_ENCODED
    q2 = f"strTime={Q_START}&endTime={Q_END}"
    wk = f"strTime={WK_START}&endTime={WK_END}"
    full = f"strTime={CFG['year']}-01-01&endTime={Q_END}"

    apis = {
        "opp_q2":    f"{API}/getObjcetMoneyInfo?areaName={area}&{q2}",
        "opp_wk":    f"{API}/getObjcetMoneyInfo?areaName={area}&{wk}",
        "ch":        f"{API}/getCrmSalesChannelList?areaName={area}&{q2}",
        "cust_q2":   f"{API}/getCrmCustomerlList?areaName={area}&{q2}",
        "proj_q2":   f"{API}/getCrmObjectInfo?areaName={area}&{q2}",
        "proj_wk":   f"{API}/getCrmObjectInfo?areaName={area}&{wk}",
        "dp_q2":     f"{API}/getDayPlanInfo?areaName={area}&{q2}",
        "dp_wk":     f"{API}/getDayPlanInfo?areaName={area}&{wk}",
        "perf":      f"{API}/getPerformanceInfo?areaName={area}&{full}",
    }

    data = {}
    for name, url in apis.items():
        result = fetch(url, f"report_{name}.json")
        if result is None:
            # 尝试读缓存
            cache = os.path.join(TMP, f"report_{name}.json")
            if os.path.exists(cache):
                with open(cache, "r", encoding="utf-8") as f:
                    content = f.read()
                if not content.startswith("<!"):
                    result = json.loads(content)
            if result is None:
                # 尝试旧文件名
                old_names = {"opp_q2":"opp_q2","opp_wk":"opp_wk","ch":"v5_ch","cust_q2":"v5_cust_q2",
                             "proj_q2":"proj_q2","proj_wk":"proj_wk","dp_q2":"dp_q2","dp_wk":"dp_wk","perf":"perf"}
                old = os.path.join(TMP, f"{old_names.get(name, name)}.json")
                if os.path.exists(old):
                    with open(old, "r", encoding="utf-8") as f:
                        content = f.read()
                    if not content.startswith("<!"):
                        result = json.loads(content)
                        print(f"  ✅ 使用旧缓存 {old}")
        if result is None:
            print(f"  ❌ {name} 获取失败且无缓存")
            sys.exit(1)
        data[name] = result
    return data

print("=== 获取接口数据 ===")
raw = fetch_all()

opp_q2 = raw["opp_q2"]["data"]
opp_wk = raw["opp_wk"]["data"]
ch_list = raw["ch"]["data"]
cust_list = raw["cust_q2"]["data"]
proj_q2 = raw["proj_q2"]["data"]
proj_wk = raw["proj_wk"]["data"]
dp_q2 = raw["dp_q2"]["data"]
dp_wk = raw["dp_wk"]["data"]
perf_targets = raw["perf"]["data"]["人员发货业绩目标信息"]
perf_details = raw["perf"]["data"]["发货业绩明细表"]
print("=== 数据加载完成 ===\n")

# ===== 1.5 存储原始数据到Excel =====
def write_sheet(wb, name, rows):
    if not rows: return
    ws = wb.create_sheet(title=name[:31])
    headers = list(rows[0].keys())
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])

print("=== 写入Excel ===")
wb = Workbook()
wb.remove(wb.active)
write_sheet(wb, "商机-行业维度", opp_q2.get("商机-行业维度", []))
write_sheet(wb, "商机-人员维度", opp_q2.get("商机-部门人员维度", []))
write_sheet(wb, "商机-产品线维度", opp_q2.get("商机-产品线维度", []))
write_sheet(wb, "商机-客户维度", opp_q2.get("客户维度", []))
write_sheet(wb, "商机-渠道维度", opp_q2.get("渠道维度", []))
write_sheet(wb, f"商机-行业维度-{_LP}", opp_wk.get("商机-行业维度", []))
write_sheet(wb, f"商机-人员维度-{_LP}", opp_wk.get("商机-部门人员维度", []))
write_sheet(wb, f"商机-产品线维度-{_LP}", opp_wk.get("商机-产品线维度", []))
write_sheet(wb, f"商机-客户维度-{_LP}", opp_wk.get("客户维度", []))
write_sheet(wb, f"商机-渠道维度-{_LP}", opp_wk.get("渠道维度", []))
write_sheet(wb, "渠道明细", ch_list)
write_sheet(wb, "KA客户明细", cust_list)
write_sheet(wb, "项目明细-Q2", proj_q2)
write_sheet(wb, f"项目明细-{_LP}", proj_wk)
write_sheet(wb, "日报明细-Q2", dp_q2)
write_sheet(wb, f"日报明细-{_LP}", dp_wk)
write_sheet(wb, "业绩目标", perf_targets)
write_sheet(wb, "发货业绩明细", perf_details)
xl_path = os.path.join(OUT_DIR, "report.xlsx")
try:
    wb.save(xl_path)
except PermissionError:
    xl_path = os.path.join(OUT_DIR, "report_备用.xlsx")
    wb.save(xl_path)
print(f"✅ Excel已生成：{xl_path}\n")

# ===== 1.6 存储原始数据到JSON =====
print("=== 写入JSON数据 ===")
raw_dir = os.path.join(OUT_DIR, "data", "raw")
save_json(os.path.join(raw_dir, "opp_q2.json"), opp_q2)
save_json(os.path.join(raw_dir, "opp_wk.json"), opp_wk)
save_json(os.path.join(raw_dir, "channels.json"), ch_list)
save_json(os.path.join(raw_dir, "customers.json"), cust_list)
save_json(os.path.join(raw_dir, "projects_q2.json"), proj_q2)
save_json(os.path.join(raw_dir, "projects_wk.json"), proj_wk)
save_json(os.path.join(raw_dir, "daily_q2.json"), dp_q2)
save_json(os.path.join(raw_dir, "daily_wk.json"), dp_wk)
save_json(os.path.join(raw_dir, "performance.json"), {"targets": perf_targets, "details": perf_details})
save_json(os.path.join(OUT_DIR, "data", "config.json"), CFG)
print(f"✅ 原始数据JSON已生成：{raw_dir}（9个文件 + config.json）\n")

# ===== 2. 工具函数 =====
def pct(a, b): return f"{round(a/b*100,1)}%" if b else "0%"
def pv(a, b): return round(a/b*100,1) if b else 0
def rate_cls(r):
    """0–100 完成度数值 -> summary/KPI 色阶 class"""
    if r >= 50: return "rate-good"
    if r >= 30: return "rate-warn"
    return "rate-bad"
def fv(s):
    try: return float(s)
    except: return 0
def iv(data, name): return {i["行业"]:i for i in data["商机-行业维度"]}.get(name,{}).get("商机金额",0)
def pv2(data,name,f="商机金额"): return {i["产品线"]:i for i in data["商机-产品线维度"]}.get(name,{}).get(f,0)

def in_q2(ds):
    try: return datetime.strptime(Q_START, "%Y-%m-%d") <= datetime.strptime(str(ds)[:10], "%Y-%m-%d") <= datetime.strptime(Q_END, "%Y-%m-%d")
    except: return False

def in_week(ds):
    try: return datetime.strptime(WK_START, "%Y-%m-%d") <= datetime.strptime(str(ds)[:10], "%Y-%m-%d") <= datetime.strptime(WK_END, "%Y-%m-%d")
    except: return False

def safe_parse_date(ds):
    """安全解析日期字符串，失败返回 None"""
    try: return datetime.strptime(str(ds)[:10], "%Y-%m-%d")
    except: return None

def fmt_date_short(v):
    """预签/创建等日期列展示为 YYYY-MM-DD，空则 —"""
    s = str(v or "").strip()
    return s[:10] if s else "—"

def is_bq(p):
    """Q2必签+可控+勾选：预签日期在Q2 + 跟单中 + (必签/可控/季度保有)"""
    if not in_q2(p.get("预签日期","")): return False
    if p.get("项目状态名称") != "跟单中": return False
    rs = str(p.get("风险状态名称",""))
    if "必签" in rs or "95%" in rs: return True
    if "可控" in rs or "80%" in rs: return True
    if p.get("季度保有（1是0否）") == "1": return True
    return False

# ===== 3. 口径计算 =====
# 渠道
open_ch = set(c["渠道名称"] for c in ch_list if c.get("是否开口渠道")=="是")
sandbox_ch = set(c["渠道名称"] for c in ch_list if c.get("是否渠道沙盘（1是，0否）")=="1")
zongdai = set(c["渠道名称"] for c in ch_list if c.get("渠道关系名称")=="总代")

zd_prod_tgt = sum(fv(c.get("产出目标（Q2）")) for c in ch_list if c.get("渠道关系名称")=="总代")
zd_self_tgt = sum(fv(c.get("自产目标（Q2）")) for c in ch_list if c.get("渠道关系名称")=="总代")
if zd_prod_tgt==0: zd_prod_tgt=TARGETS['channel_distributor_output']
if zd_self_tgt==0: zd_self_tgt=TARGETS['channel_distributor_self']

ch_perf = {}
for d in perf_details:
    if not in_q2(d.get("业绩日期","")): continue
    amt = fv(d["业绩金额折后"])/10000
    is_self = d.get("产单类型")=="自产单"
    for f in ["合作渠道","下单渠道"]:
        cn = d.get(f,"")
        if cn:
            if cn not in ch_perf: ch_perf[cn]={"total":0,"self":0}
            ch_perf[cn]["total"]+=amt
            if is_self: ch_perf[cn]["self"]+=amt
            break

import re
def _auto_display(pk):
    """从用户名称自动提取显示名：去掉末尾的z编号/数字编号"""
    return re.sub(r'[zZ]?\d+$', '', pk) or pk

# 显示名：优先用 config personnel 覆盖，否则自动提取
name_display = {}
for t in perf_targets:
    pk = t["用户名称"]
    if pk in PERSONNEL and "display" in PERSONNEL[pk]:
        name_display[pk] = PERSONNEL[pk]["display"]
    else:
        name_display[pk] = _auto_display(pk)
p_opp_q2 = {p["跟进人"]:p for p in opp_q2["商机-部门人员维度"]}
p_opp_wk = {p["跟进人"]:p for p in opp_wk["商机-部门人员维度"]}
ka_names = set(c["客户名称"] for c in cust_list)

# 汇总
q2a=opp_q2["商机总金额"]; wka=opp_wk["商机总金额"]
q2c=opp_q2["商机总个数"]; wkc=opp_wk["商机总个数"]
ch_open_cnt=len(open_ch)
ch_visited_q2=set(d.get("拜访对象名称","") for d in dp_q2 if "渠道" in str(d.get("对象类型名称","")))
ch_open_visited=len(ch_visited_q2 & open_ch)
opp_ch_names=set(c["渠道-名称"] for c in opp_q2.get("渠道维度",[]))
ch_opp_cnt=len(opp_ch_names)
ch_out_names=set()
for d in perf_details:
    if not in_q2(d.get("业绩日期","")): continue
    for f in ["合作渠道","下单渠道"]:
        if d.get(f): ch_out_names.add(d[f]); break
ch_out_cnt=len(ch_out_names)
zd_prod_act=0
zd_self_act=0
for d in perf_details:
    if not in_q2(d.get("业绩日期","")): continue
    cn=d.get("下单渠道","")
    if cn in zongdai:
        amt=fv(d["业绩金额折后"])/10000
        zd_prod_act+=amt
        if d.get("产单类型")=="自产单":
            zd_self_act+=amt
ch50=len([n for n,v in ch_perf.items() if v["total"]>=50])
ch20=len([n for n,v in ch_perf.items() if v["total"]>=20])

ka_output=sum(fv(c.get("当前时间内-客户产出业绩",0)) for c in cust_list)
ka_out_cnt=len([c for c in cust_list if fv(c.get("当前时间内-客户产出业绩",0))>0])
ka_opp_cnt=len([c for c in cust_list if fv(c.get("当前时间内-客户商机金额",0))>0])
ka_opp_amt=sum(fv(c.get("当前时间内-客户商机金额",0)) for c in cust_list)

bq_q2=sum(fv(p["预签金额"]) for p in proj_q2 if is_bq(p))
bq_wk=sum(fv(p["预签金额"]) for p in proj_wk if is_bq(p))
active_q2=[p for p in proj_q2 if p["项目状态名称"]=="跟单中"]
# 跟单中 + 预签落在 Q2：与人员表「Q2保有」加总一致
q2by_total=round(sum(fv(p["预签金额"]) for p in active_q2 if in_q2(p.get("预签日期",""))),1)
good_proj=sorted([p for p in proj_q2 if p.get("项目周进展")=="本周有明显进展" and fv(p.get("预签金额",0))>5], key=lambda x:-fv(x["预签金额"]))
bad_proj=sorted([p for p in proj_q2 if p.get("项目周进展")=="本周无明显进展" and fv(p.get("预签金额",0))>=10 and p["项目状态名称"]=="跟单中"], key=lambda x:-fv(x["预签金额"]))
overdue=[p for p in active_q2 if int(p.get("未跟进天数",0) or 0)>7]

total_wk=len(dp_wk)
ind_counts={}
for d in dp_wk:
    ind=d.get("拜访对象所属行业") or "未知"
    ind_counts[ind]=ind_counts.get(ind,0)+1
ka_visit=sum(1 for d in dp_wk if "客户" in str(d.get("对象类型名称","")) and d.get("拜访对象名称","") in ka_names)

ch_dp_wk=[d for d in dp_wk if "渠道" in str(d.get("对象类型名称",""))]
ch_dp_total=len(ch_dp_wk)
ch_open_work=sum(1 for d in ch_dp_wk if d.get("拜访对象名称","") in open_ch)
ch_sb_work=sum(1 for d in ch_dp_wk if d.get("拜访对象名称","") in sandbox_ch)
ch_cats_all={}
for d in ch_dp_wk: c1=d.get("日报一级分类") or "未分类"; ch_cats_all[c1]=ch_cats_all.get(c1,0)+1
ch_dp_sb=[d for d in ch_dp_wk if d.get("拜访对象名称","") in sandbox_ch]
ch_cats_sb={}
for d in ch_dp_sb: c1=d.get("日报一级分类") or "未分类"; ch_cats_sb[c1]=ch_cats_sb.get(c1,0)+1

wk_new_proj=sorted([p for p in proj_q2 if in_week(p.get("创建时间",""))], key=lambda x:-fv(x.get("预签金额",0)))[:10]
ka_visited_names=set(d.get("拜访对象名称","") for d in dp_wk if "客户" in str(d.get("对象类型名称","")) and d.get("拜访对象名称","") in ka_names)
ka_visited=[c for c in cust_list if c["客户名称"] in ka_visited_names]
ka_visits_detail=[d for d in dp_wk if "客户" in str(d.get("对象类型名称","")) and d.get("拜访对象名称","") in ka_names]

persons=[]
for t in perf_targets:
    pk=t["用户名称"]; tgt=fv(t["Q2发货业绩目标"])
    q2p=round(sum(fv(d["业绩金额折后"]) for d in perf_details if d["业绩人"]==pk and in_q2(d["业绩日期"]))/10000,2)
    bq=round(sum(fv(p["预签金额"]) for p in proj_q2 if pk in p.get("销售员名称","") and is_bq(p)),1)
    my_proj=[p for p in active_q2 if pk in p.get("销售员名称","")]
    q2by=round(sum(fv(p["预签金额"]) for p in my_proj if in_q2(p.get("预签日期",""))),1)
    gap=round(tgt-q2p-bq,1)
    wk_new=round(sum(fv(p["预签金额"]) for p in proj_q2 if pk in p.get("销售员名称","") and in_week(p.get("创建时间",""))),1)
    wk_new_q2=round(sum(fv(p["预签金额"]) for p in proj_q2 if pk in p.get("销售员名称","") and in_week(p.get("创建时间","")) and in_q2(p.get("预签日期",""))),1)
    my_dp=[d for d in dp_wk if d.get("创建人名称","")==pk]
    cc=sum(1 for d in my_dp if "客户" in str(d.get("对象类型名称","")))
    chc=sum(1 for d in my_dp if "渠道" in str(d.get("对象类型名称","")))
    oq=p_opp_q2.get(pk,{}).get("商机金额",0); ow=p_opp_wk.get(pk,{}).get("商机金额",0)
    my_ind={}
    for dp in my_dp: ind=dp.get("拜访对象所属行业") or "未知"; my_ind[ind]=my_ind.get(ind,0)+1
    my_ch_cats={}
    for dp in my_dp:
        if "渠道" in str(dp.get("对象类型名称","")): c1=dp.get("日报一级分类") or "未分类"; my_ch_cats[c1]=my_ch_cats.get(c1,0)+1
    persons.append({"pk":pk,"nm":name_display.get(pk,pk),"dept":t["所属部门"],"tgt":tgt,
        "q2p":q2p,"bq":bq,"q2by":q2by,"gap":gap,"wk_new":wk_new,"wk_new_q2":wk_new_q2,
        "cc":cc,"chc":chc,"total":len(my_dp),"opp_q2":oq,"opp_wk":ow,"ind":my_ind,"ch_cats":my_ch_cats})

def top_key(d, default="暂无"):
    return max(d, key=d.get) if d else default

def fmt_amt(v):
    return round(v, 1)

def _diagnose_person(p, is_monthly=False):
    """根据人员数据生成诊断文案，月报阈值按4倍放大"""
    rate = pv(p['q2p'], p['tgt'])
    bq_rate = pv(p['bq'], p['tgt'])
    # 月报周期约4周，工作量阈值相应放大
    work_high = 30 if is_monthly else 8
    work_mid = 15 if is_monthly else 4
    if rate >= 30:
        return "发货进度良好"
    elif bq_rate >= 50:
        return "保有充足但签约转化偏慢，需加速签约发货"
    elif p['opp_q2'] >= p['tgt'] * 0.8:
        return "商机充足但保有不足，需加强项目推进转化"
    elif p['total'] >= work_high:
        return "工作量充足但商机不足，需调整工作方向提升有效性"
    elif p['total'] >= work_mid:
        return "工作量和商机均不足，需增加有效拜访量"
    else:
        return "工作量严重不足，需大幅提升拜访频次"

def fmt_count_dist(d):
    """人员本周工作量：行业/渠道分类 →『商企4个、医疗3个』，空为 暂无。"""
    if not d:
        return "暂无"
    return "、".join(f"{k}{v}个" for k, v in sorted(d.items(), key=lambda x: -x[1]))

def sort_pie_desc(labels, values, *, label_colors=None, palette=None):
    """饼图：按数值从大到小排；各扇区/图例同序。label_colors 按分类保色，否则按 palette 名次铺色。"""
    z = list(zip(labels, [float(v) for v in values]))
    z.sort(key=lambda t: t[1], reverse=True)
    l2 = [a for a, _ in z]
    v2 = [b for _, b in z]
    if label_colors is not None:
        bg2 = [label_colors.get(l, label_colors.get(str(l), "#64748b")) for l in l2]
    else:
        pl = palette or ["#2563eb"]
        bg2 = [pl[i % len(pl)] for i in range(len(l2))]
    return l2, v2, bg2

# 与 Chart 脚本中 palette 一致（饼图排序用）
PALETTE_PIE = ["#2563eb", "#0f9f8f", "#f59e0b", "#7c3aed", "#ef4444", "#14b8a6", "#64748b", "#84cc16"]
PIE_PROD_COLS = {"Wlan": "#2563eb", "Switch": "#0f9f8f", "IPSIP": "#f59e0b"}
pie2_l, pie2_v, pie2_bg = sort_pie_desc(
    ["Wlan", "Switch", "IPSIP"],
    [pv2(opp_q2, "Wlan"), pv2(opp_q2, "Switch"), pv2(opp_q2, "IPSIP")],
    label_colors=PIE_PROD_COLS,
)
pie3_l, pie3_v, pie3_bg = sort_pie_desc(list(ind_counts.keys()), list(ind_counts.values()), palette=PALETTE_PIE)
pie4_l, pie4_v, pie4_bg = sort_pie_desc(list(ch_cats_all.keys()), list(ch_cats_all.values()), palette=PALETTE_PIE)
if ch_cats_sb:
    pie5_l, pie5_v, pie5_bg = sort_pie_desc(list(ch_cats_sb.keys()), list(ch_cats_sb.values()), palette=PALETTE_PIE)
else:
    pie5_l, pie5_v, pie5_bg = (["无数据"], [1], [PALETTE_PIE[0]])

target_ind_work = ind_counts.get("医疗", 0) + ind_counts.get("高教", 0)
target_ind_work_rate = pct(target_ind_work, total_wk)
top_ind = top_key(ind_counts)
top_ch_cat = top_key(ch_cats_all)
good_people = sorted(persons, key=lambda p: (p["q2p"] + p["bq"]), reverse=True)[:2]
slow_people = sorted(persons, key=lambda p: p["gap"], reverse=True)[:3]
high_work_low_opp = [p for p in persons if p["total"] >= (30 if IS_MONTHLY else 8) and p["opp_wk"] == 0]
good_people_names = "、".join(p["nm"] for p in good_people) if good_people else "暂无"
slow_people_names = "、".join(p["nm"] for p in slow_people) if slow_people else "暂无"
focus_people_names = "、".join(p["nm"] for p in high_work_low_opp) if high_work_low_opp else "暂无明显工作量高但商机为零人员"
good_proj_amt = sum(fv(p.get("预签金额", 0)) for p in good_proj)
bad_proj_amt = sum(fv(p.get("预签金额", 0)) for p in bad_proj)
opp_gap = max(TARGETS['opportunity_total'] - q2a, 0)
medical_q2 = iv(opp_q2, "医疗")
edu_q2 = iv(opp_q2, "高教")
target_ind_opp = medical_q2 + edu_q2
target_ind_opp_rate = pct(target_ind_opp, q2a)
ka_gap = max(TARGETS['opportunity_ka'] - ka_opp_amt, 0)
ka_output_gap = max(TARGETS['ka_output'] - ka_output, 0)
channel_opp_rate = pct(ch_opp_cnt, ch_open_visited)
channel_output_rate = pct(ch_out_cnt, ch_opp_cnt)
ch_high_output_gap = max(10 - ch20, 0)
ch_unclear_work = ch_cats_all.get("未分类", 0) + ch_cats_all.get("意图不明", 0)
ch_unclear_rate = pct(ch_unclear_work, ch_dp_total)
ch_project_like_work = sum(ch_cats_all.get(x, 0) for x in ["项目工作", "客户梳理", "渠道合作"])
ch_project_like_rate = pct(ch_project_like_work, ch_dp_total)
bad_proj_top = "、".join(f"{p.get('项目简称','未命名')}({fmt_amt(fv(p.get('预签金额',0)))}万)" for p in bad_proj[:3]) or "暂无"
slow_people_brief = "、".join(f"{p['nm']}缺口{fmt_amt(p['gap'])}万" for p in slow_people) or "暂无"
focus_people_brief = "、".join(f"{p['nm']}{_TP}{p['total']}条动作/商机{p['opp_wk']}万" for p in high_work_low_opp) or "暂无"

# ===== 3.5 写入汇总JSON =====
summary_dir = os.path.join(OUT_DIR, "data", "summary")

# kpi_overview.json
_team_tgt = sum(p["tgt"] for p in persons)
_team_q2p = sum(p["q2p"] for p in persons)
_team_bq = sum(p["bq"] for p in persons)
_team_cover = round((_team_q2p + _team_bq) / _team_tgt * 100, 1) if _team_tgt > 0 else 0
save_json(os.path.join(summary_dir, "kpi_overview.json"), {
    "report_type": REPORT_TYPE,
    "region": REGION,
    "period": {"start": WK_START, "end": WK_END},
    "quarter": {"start": Q_START, "end": Q_END},
    "opportunity": {
        "q2_target": TARGETS['opportunity_total'], "q2_actual": q2a,
        "q2_rate": pct(q2a, TARGETS['opportunity_total']),
        "q2_count": q2c, "period_new_amount": wka, "period_new_count": wkc,
        "gap": round(opp_gap, 1),
        "medical_target": TARGETS['opportunity_medical'], "medical_actual": round(medical_q2, 1),
        "education_target": TARGETS['opportunity_education'], "education_actual": round(edu_q2, 1),
        "ka_target": TARGETS['opportunity_ka'], "ka_actual": round(ka_opp_amt, 1),
    },
    "channel": {
        "open_target": TARGETS['channel_open'], "open_visited": ch_open_visited, "open_total": ch_open_cnt,
        "opp_target": TARGETS['channel_opportunity'], "opp_actual": ch_opp_cnt,
        "output_target": TARGETS['channel_output'], "output_actual": ch_out_cnt,
        "distributor_output_target": round(zd_prod_tgt, 1), "distributor_output_actual": round(zd_prod_act, 1),
        "distributor_self_target": round(zd_self_tgt, 1), "distributor_self_actual": round(zd_self_act, 1),
        "ch_50w_plus": ch50, "ch_20w_plus": ch20,
    },
    "ka": {
        "output_target": TARGETS['ka_output'], "output_actual": round(ka_output, 1),
        "output_customers_target": TARGETS['ka_output_customers'], "output_customers_actual": ka_out_cnt,
        "opp_customers_target": TARGETS['ka_opportunity_customers'], "opp_customers_actual": ka_opp_cnt,
        "opp_amount": round(ka_opp_amt, 1),
    },
    "project": {
        "q2_retained": q2by_total, "bq_amount": round(bq_q2, 1), "bq_period": round(bq_wk, 1),
        "good_progress_count": len(good_proj), "good_progress_amount": round(good_proj_amt, 1),
        "bad_progress_count": len(bad_proj), "bad_progress_amount": round(bad_proj_amt, 1),
        "overdue_count": len(overdue), "active_count": len(active_q2),
    },
    "team": {
        "total_target": _team_tgt, "total_shipped": round(_team_q2p, 1),
        "total_bq": round(_team_bq, 1), "coverage_rate": _team_cover,
        "total_gap": round(_team_tgt - _team_q2p - _team_bq, 1),
    },
})

# opportunity.json
save_json(os.path.join(summary_dir, "opportunity.json"), {
    "total": {"q2_amount": q2a, "q2_count": q2c, "period_amount": wka, "period_count": wkc},
    "by_industry": [{"industry": i.get("行业",""), "q2_amount": fv(i.get("商机金额",0)), "q2_count": int(fv(i.get("商机个数",0)))} for i in opp_q2.get("商机-行业维度", [])],
    "by_industry_period": [{"industry": i.get("行业",""), "amount": fv(i.get("商机金额",0)), "count": int(fv(i.get("商机个数",0)))} for i in opp_wk.get("商机-行业维度", [])],
    "by_product": [{"product": i.get("产品线",""), "q2_amount": fv(i.get("商机金额",0)), "q2_count": int(fv(i.get("商机个数",0)))} for i in opp_q2.get("商机-产品线维度", [])],
    "top10_new": [{"name": p.get("项目简称",""), "customer": p.get("客户名称",""), "industry": p.get("大行业名称",""), "amount": fv(p.get("预签金额",0)), "sales": p.get("销售员名称",""), "channel": p.get("渠道名称",""), "created": str(p.get("创建时间",""))[:10]} for p in wk_new_proj],
    "industry_work_distribution": ind_counts,
})

# channel.json
_top_output_ch = sorted(ch_perf.items(), key=lambda x: -x[1]["total"])[:10]
save_json(os.path.join(summary_dir, "channel.json"), {
    "kpi": {
        "open": {"target": TARGETS['channel_open'], "visited": ch_open_visited, "total": ch_open_cnt},
        "opportunity": {"target": TARGETS['channel_opportunity'], "actual": ch_opp_cnt},
        "output": {"target": TARGETS['channel_output'], "actual": ch_out_cnt},
        "distributor_output": {"target": round(zd_prod_tgt,1), "actual": round(zd_prod_act,1)},
        "distributor_self": {"target": round(zd_self_tgt,1), "actual": round(zd_self_act,1)},
        "ch_50w_plus": {"target": TARGETS['channel_50w_plus'], "actual": ch50},
        "ch_20w_plus": {"target": TARGETS['channel_20w_plus'], "actual": ch20},
    },
    "work_distribution": ch_cats_all,
    "sandbox_distribution": ch_cats_sb,
    "top_output_channels": [{"name": n, "total": round(v["total"],1), "self": round(v["self"],1)} for n, v in _top_output_ch],
    "period_work": {"total": ch_dp_total, "open_channel": ch_open_work, "sandbox": ch_sb_work},
})

# ka_customer.json
save_json(os.path.join(summary_dir, "ka_customer.json"), {
    "kpi": {
        "output": {"target": TARGETS['ka_output'], "actual": round(ka_output,1)},
        "output_customers": {"target": TARGETS['ka_output_customers'], "actual": ka_out_cnt},
        "opp_customers": {"target": TARGETS['ka_opportunity_customers'], "actual": ka_opp_cnt},
        "opp_amount": round(ka_opp_amt, 1), "visit_count": ka_visit,
    },
    "visited_customers": [{"name": c["客户名称"], "level": c.get("客户等级",""), "industry": c.get("客户行业",""), "output": fv(c.get("当前时间内-客户产出业绩",0)), "opp_amount": fv(c.get("当前时间内-客户商机金额",0)), "visits": c.get("当前时间内-客户拜访次数",0)} for c in ka_visited],
})

# project.json
save_json(os.path.join(summary_dir, "project.json"), {
    "kpi": {"q2_retained": q2by_total, "bq_q2": round(bq_q2,1), "bq_period": round(bq_wk,1), "active_count": len(active_q2), "overdue_count": len(overdue)},
    "good_projects": [{"name": p.get("项目简称",""), "customer": p.get("客户名称",""), "industry": p.get("大行业名称",""), "amount": fv(p.get("预签金额",0)), "sign_date": str(p.get("预签日期",""))[:10], "sales": p.get("销售员名称",""), "risk": p.get("风险状态名称","")} for p in good_proj[:15]],
    "bad_projects": [{"name": p.get("项目简称",""), "customer": p.get("客户名称",""), "amount": fv(p.get("预签金额",0)), "sign_date": str(p.get("预签日期",""))[:10], "sales": p.get("销售员名称",""), "risk": p.get("风险状态名称",""), "days_no_follow": int(p.get("未跟进天数",0) or 0)} for p in bad_proj],
})

# personnel.json
save_json(os.path.join(summary_dir, "personnel.json"), {
    "persons": [{"name": p["nm"], "dept": p["dept"], "q2_target": p["tgt"], "q2_shipped": p["q2p"], "bq": p["bq"], "gap": p["gap"], "q2_retained": p["q2by"], "period_new_opp": p["wk_new"], "period_opp_amount": p["opp_wk"], "customer_visits": p["cc"], "channel_visits": p["chc"], "total_workload": p["total"], "industry_distribution": p["ind"], "channel_work_categories": p["ch_cats"]} for p in persons],
    "rankings": {
        "by_shipped": [p["nm"] for p in sorted(persons, key=lambda x: -x["q2p"])],
        "by_workload": [p["nm"] for p in sorted(persons, key=lambda x: -x["total"])],
    },
})
print(f"✅ 汇总数据JSON已生成：{summary_dir}（6个文件）\n")

mainline_rows = [
    {
        "stage": "目标牵引",
        "evidence": f"Q2商机{q2a}万，完成{pct(q2a,TARGETS['opportunity_total'])}，距6000万目标差{fmt_amt(opp_gap)}万；医疗+高教商机{fmt_amt(target_ind_opp)}万，占总商机{target_ind_opp_rate}。",
        "problem": f"目标行业已有结果，但{_TP}医疗+高教动作仅{target_ind_work}条，占{target_ind_work_rate}；KA商机{fmt_amt(ka_opp_amt)}万，仅完成{pct(ka_opp_amt,TARGETS['opportunity_ka'])}。",
        "plan": f"{'下月' if IS_MONTHLY else '下周'}销售动作按目标行业倒排：医疗/高教继续形成新增项目清单；KA客户必须补齐8家有商机客户池，每个客户明确预算、决策人、渠道和下一步动作。"
    },
    {
        "stage": "渠道共建",
        "evidence": f"有效触达开口渠道{ch_open_visited}家，商机渠道{ch_opp_cnt}家，触达转商机{channel_opp_rate}；有产出渠道{ch_out_cnt}家，商机转产出{channel_output_rate}。",
        "problem": f"总代产出{fmt_amt(zd_prod_act)}万，仅完成{pct(zd_prod_act,zd_prod_tgt)}；20万+产出渠道{ch20}家，距离10家目标差{ch_high_output_gap}家，说明卡点不在开口，而在联合客户推进和下单转化。",
        "plan": "对总代、沙盘渠道、已有商机渠道做分层作战：总代抓下单渠道与自产；沙盘渠道抓客户梳理和项目共访；普通商机渠道抓报价、POC、投标节点。"
    },
    {
        "stage": "客户经营",
        "evidence": f"KA客户产出{fmt_amt(ka_output)}万，产出客户{ka_out_cnt}家；有商机KA客户{ka_opp_cnt}家。",
        "problem": f"产出金额距80万目标差{fmt_amt(ka_output_gap)}万，有商机客户距8家目标差{max(TARGETS['ka_opportunity_customers']-ka_opp_cnt,0)}家；说明拜访后还缺少明确立项、预算和采购路径。",
        "plan": f"KA客户按『客户画像-痛点场景-预算节点-内部Coach-合作渠道』补齐作战卡；{'下月' if IS_MONTHLY else '下周'}优先把已拜访但无商机客户转成可跟进项目。"
    },
    {
        "stage": "项目转化",
        "evidence": f"Q2保有{fmt_amt(q2by_total)}万，必签+可控+勾选{fmt_amt(bq_q2)}万；{_TP}有明显进展项目{len(good_proj)}个，金额{fmt_amt(good_proj_amt)}万。",
        "problem": f"≥10万无明显进展项目{len(bad_proj)}个，金额{fmt_amt(bad_proj_amt)}万；超7天未跟进{len(overdue)}个，占{pct(len(overdue),len(active_q2))}，重点包括{bad_proj_top}。",
        "plan": f"建立重点项目红黄绿清单：≥30万项目逐个明确流程、决策链、技术认可、竞争、渠道、商务六要素；无进展项目必须在{'下月' if IS_MONTHLY else '下周'}更新风险消除动作。"
    },
    {
        "stage": "人员执行",
        "evidence": f"进展较好人员：{good_people_names}；缺口较大人员：{slow_people_brief}。",
        "problem": f"部分人员存在动作与结果脱节：{focus_people_brief}；渠道工作中未分类/意图不明{ch_unclear_work}条，占{ch_unclear_rate}。",
        "plan": f"{'月会' if IS_MONTHLY else '周会'}从“报工作量”改成“报转化证据”：每人提交新增商机、推进项目、渠道共建、KA经营四张清单，只看能否支撑目标缺口。"
    }
]

# 1.4 人员维度表：按 Q2 发货完成率降序（同分按姓名稳定排序）
persons_by_ship_rate = sorted(
    persons, key=lambda p: (-pv(p["q2p"], p["tgt"]), p["nm"])
)

# ===== 4. 生成MD报告 =====
lines = []
def L(s=""): lines.append(s)

L(f"# {TEXTS['report_title']}")
L(f"**报告周期**：{WK_START} ~ {WK_END} | **生成时间**：{datetime.now().strftime('%Y-%m-%d %H:%M')}")
L()

L("## 主线工作洞察：目标 → 过程 → 结果")
L()
L("> 原厂销售管理的核心不是单点拜访数量，而是用行业目标牵引渠道共建、客户经营和项目转化，最终解释发货与保有结果。")
L()
L("| 主线 | 数据证据 | 实际问题 | 下一步计划 |")
L("|------|----------|----------|------------|")
for r in mainline_rows:
    L(f"| {r['stage']} | {r['evidence']} | {r['problem']} | {r['plan']} |")
L()

# ========== 维度一：商机新增 ==========
L("## 一、商机新增")
L()
L("### 1.1 总量对比")
L()
L(f"| 指标 | Q2目标 | Q2累计 | 完成率 | {TEXTS['last_period']} |")
L("|------|--------|--------|--------|---------|")
L(f"| 商机金额(万) | {TARGETS['opportunity_total']} | {q2a} | {pct(q2a,TARGETS['opportunity_total'])} | {wka} |")
L(f"| 商机个数 | - | {q2c} | - | {wkc} |")
L()

L("### 1.2 行业维度")
L()
L(f"| 行业 | Q2目标 | Q2累计 | 完成率 | {TEXTS['last_period']} |")
L("|------|--------|--------|--------|---------|")
ind_targets = {"医疗":TARGETS['opportunity_medical'],"高教":TARGETS['opportunity_education']}
for iname in ["医疗","高教","商企","制造业","政府","金融"]:
    q2v=iv(opp_q2,iname); wkv=iv(opp_wk,iname)
    tgt=ind_targets.get(iname)
    rate=pct(q2v,tgt) if tgt else "-"
    L(f"| {iname} | {tgt or '无目标'} | {q2v} | {rate} | {wkv} |")
L(f"| KA客户 | {TARGETS['opportunity_ka']} | {round(ka_opp_amt,1)} | {pct(ka_opp_amt,TARGETS['opportunity_ka'])} | - |")
L()

L("### 1.3 产品线维度")
L()
L(f"| 产品线 | Q2金额(万) | Q2个数 | {_LP}金额 | {_LP}个数 |")
L("|--------|-----------|--------|---------|---------|")
for pl in ["Wlan","Switch","IPSIP"]:
    L(f"| {pl} | {pv2(opp_q2,pl)} | {pv2(opp_q2,pl,'商机个数')} | {pv2(opp_wk,pl)} | {pv2(opp_wk,pl,'商机个数')} |")
L()

L("### 1.4 人员维度")
L()
L(f"| 部门 | 人员 | Q2发货业绩 |  |  | Q2 必签+可控+勾选 | Q2缺口 | Q2保有 | {_TP}商机 |  | {_TP}工作量 |  |")
L("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
L("|  |  | 目标 | 完成 | 完成率 |  |  |  | 新增 | 当季度 | 客户拜访 | 渠道拜访 |")
for p in persons_by_ship_rate:
    L(f"| {p['dept']} | {p['nm']} | {p['tgt']} | {p['q2p']} | {pct(p['q2p'],p['tgt'])} | {p['bq']} | {p['gap']} | {p['q2by']} | {p['wk_new']} | {p['wk_new_q2']} | {p['cc']} | {p['chc']} |")
L()

L(f"### 1.5 {_TP}销售动作 — 行业聚焦度")
L()
L("| 行业 | 工作量 | 占比 |")
L("|------|--------|------|")
for iname in sorted(ind_counts, key=lambda x:-ind_counts[x]):
    L(f"| {iname} | {ind_counts[iname]} | {pct(ind_counts[iname],total_wk)} |")
L(f"| **合计** | **{total_wk}** | 100% |")
L()
L(f"KA客户拜访工作量：**{ka_visit}**次")
L()

L(f"### 1.6 {_TP}新增商机TOP10")
L()
if wk_new_proj:
    L("| 项目简称 | 客户名称 | 行业 | 预签金额(万) | 销售员 | 渠道 | 创建时间 |")
    L("|---------|---------|------|------------|--------|------|---------|")
    for p in wk_new_proj:
        L(f"| {p.get('项目简称','')} | {p['客户名称']} | {p['大行业名称']} | {fv(p['预签金额'])} | {_auto_display(p['销售员名称'])} | {p.get('渠道名称','')} | {str(p['创建时间'])[:10]} |")
else:
    L(f"{_TP}无新增商机项目。")
L()

L("### 1.7 商机复盘与建议")
L()
L(f"- **进展好的方面**：Q2商机累计 {q2a}万，完成率 {pct(q2a,TARGETS['opportunity_total'])}；医疗累计 {iv(opp_q2,'医疗')}万，完成率 {pct(iv(opp_q2,'医疗'),TARGETS['opportunity_medical'])}，高教累计 {iv(opp_q2,'高教')}万，完成率 {pct(iv(opp_q2,'高教'),TARGETS['opportunity_education'])}。")
L(f"- **进展不明显**：KA客户商机按客户接口统计为 {fmt_amt(ka_opp_amt)}万，完成率 {pct(ka_opp_amt,TARGETS['opportunity_ka'])}；{_TP}动作最高行业是{top_ind}，医疗+高教目标行业工作量合计 {target_ind_work}条，占比 {target_ind_work_rate}。")
L("- **建议**：商机工作继续围绕医疗、高教等目标行业做深项目转化；KA客户要从拜访动作转向明确商机立项，拉出客户清单、决策链和下一步动作，避免只有过程没有新增。")
L()

# ========== 维度二：渠道 ==========
L("## 二、渠道工作")
L()
L("### 2.1 渠道核心指标")
L()
L("| 指标 | Q2目标 | Q2累计 | 完成率 |")
L("|------|--------|--------|--------|")
L(f"| 有效触达开口渠道（总池{ch_open_cnt}家） | {TARGETS['channel_open']}家 | {ch_open_visited}家 | {pct(ch_open_visited,TARGETS['channel_open'])} |")
L(f"| 商机渠道 | {TARGETS['channel_opportunity']}家 | {ch_opp_cnt}家 | {pct(ch_opp_cnt,TARGETS['channel_opportunity'])} |")
L(f"| 有产出渠道 | {TARGETS['channel_output']}家 | {ch_out_cnt}家 | {pct(ch_out_cnt,TARGETS['channel_output'])} |")
L(f"| 总代产出(万) | {zd_prod_tgt} | {round(zd_prod_act,1)} | {pct(zd_prod_act,zd_prod_tgt)} |")
L(f"| 总代自产(万) | {zd_self_tgt} | {round(zd_self_act,1)} | {pct(zd_self_act,zd_self_tgt)} |")
L(f"| 50万+产出渠道 | {TARGETS['channel_50w_plus']}家 | {ch50}家 | {pct(ch50,TARGETS['channel_50w_plus'])} |")
L(f"| 20万+产出渠道 | {TARGETS['channel_20w_plus']}家 | {ch20}家 | {pct(ch20,TARGETS['channel_20w_plus'])} |")
L()

L(f"### 2.2 {_TP}渠道销售动作")
L()
L(f"- 渠道工作总量：**{ch_dp_total}**条")
L(f"- 渠道开口工作量：**{ch_open_work}**条，占比 {pct(ch_open_work,ch_dp_total)}")
L(f"- 重点渠道（沙盘）工作量：**{ch_sb_work}**条，占比 {pct(ch_sb_work,ch_dp_total)}")
L()

L("### 2.4 渠道工作量透视")
L()
L("**维度1：全部渠道**")
L()
L("| 日报一级分类 | 数量 | 占比 |")
L("|-------------|------|------|")
for cat in sorted(ch_cats_all, key=lambda x:-ch_cats_all[x]):
    L(f"| {cat} | {ch_cats_all[cat]} | {pct(ch_cats_all[cat],ch_dp_total)} |")
L()

sb_total = sum(ch_cats_sb.values())
L("**维度2：沙盘渠道**")
L()
if ch_cats_sb:
    L("| 日报一级分类 | 数量 | 占比 |")
    L("|-------------|------|------|")
    for cat in sorted(ch_cats_sb, key=lambda x:-ch_cats_sb[x]):
        L(f"| {cat} | {ch_cats_sb[cat]} | {pct(ch_cats_sb[cat],sb_total)} |")
else:
    L(f"{_TP}无沙盘渠道工作记录。")
L()

L("### 2.5 渠道复盘与建议")
L()
L(f"- **进展好的方面**：本季度有效触达开口渠道 {ch_open_visited}家，完成率 {pct(ch_open_visited,TARGETS['channel_open'])}；商机渠道 {ch_opp_cnt}家、有产出渠道 {ch_out_cnt}家，均已超过阶段目标。")
L(f"- **进展不明显**：总代产出 {fmt_amt(zd_prod_act)}万，完成率 {pct(zd_prod_act,zd_prod_tgt)}；总代自产 {fmt_amt(zd_self_act)}万，完成率 {pct(zd_self_act,zd_self_tgt)}；50万+和20万+产出渠道仍偏少。")
L(f"- **建议**：渠道动作要从开口和触达进一步沉到产出，优先抓总代下单渠道、沙盘渠道和已有商机渠道；{_TP}渠道工作最多集中在「{top_ch_cat}」，后续要提高项目工作、客户梳理、渠道合作这类能推动转化的动作占比。")
L()

# ========== 维度三：KA客户 ==========
L("## 三、KA客户")
L()
L("### 3.1 KA核心指标")
L()
L("| 指标 | Q2目标 | Q2累计 | 达标 |")
L("|------|--------|--------|------|")
L(f"| KA客户产出(万) | ≥{TARGETS['ka_output']} | {round(ka_output,1)} | {'是' if ka_output>=TARGETS['ka_output'] else '否'} |")
L(f"| KA产出客户数 | ≥{TARGETS['ka_output_customers']}家 | {ka_out_cnt}家 | {'是' if ka_out_cnt>=TARGETS['ka_output_customers'] else '否'} |")
L(f"| KA有商机客户 | ≥{TARGETS['ka_opportunity_customers']}家 | {ka_opp_cnt}家 | {'是' if ka_opp_cnt>=TARGETS['ka_opportunity_customers'] else '否'} |")
L()

L(f"### 3.2 {_TP}有拜访的KA客户明细")
L()
if ka_visited:
    L("| 客户名称 | 客户等级 | 行业 | Q2产出(万) | Q2商机(万) | 拜访次数 | 客户经理 |")
    L("|---------|---------|------|----------|----------|---------|---------|")
    for c in ka_visited:
        L(f"| {c['客户名称']} | {c['客户等级']} | {c['客户行业']} | {fv(c.get('当前时间内-客户产出业绩',0))} | {fv(c.get('当前时间内-客户商机金额',0))} | {c.get('当前时间内-客户拜访次数',0)} | {c['客户经理']} |")
else:
    L(f"{_TP}无KA客户拜访记录。")
L()

L(f"### 3.3 {_TP}KA客户拜访明细")
L()
if ka_visits_detail:
    L("| 日期 | 客户名称 | 行业 | 工作计划 | 工作结果 | 销售 |")
    L("|------|---------|------|---------|---------|------|")
    for d in sorted(ka_visits_detail, key=lambda x:x.get("日报时间","")):
        L(f"| {d.get('日报时间','')} | {d.get('拜访对象名称','')} | {d.get('拜访对象所属行业','')} | {d.get('工作计划','')[:30]} | {d.get('工作结果','')[:30]} | {d.get('创建人名称','')} |")
else:
    L(f"{_TP}无KA客户拜访明细。")
L()

L("### 3.4 KA客户复盘与建议")
L()
L(f"- **进展好的方面**：KA产出客户数 {ka_out_cnt}家，{'已达到' if ka_out_cnt>=3 else '未达到'}不少于3家的要求；{_TP}有 {ka_visit}次KA客户拜访动作。")
L(f"- **进展不明显**：KA客户产出 {fmt_amt(ka_output)}万，距离{TARGETS['ka_output']}万目标仍有 {fmt_amt(max(TARGETS['ka_output']-ka_output,0))}万差距；有商机客户 {ka_opp_cnt}家，距离{TARGETS['ka_opportunity_customers']}家目标还有 {max(TARGETS['ka_opportunity_customers']-ka_opp_cnt,0)}家。")
L("- **建议**：KA客户侧重点从“是否拜访”升级为“是否形成商机和产出路径”，建议逐客户明确当前商机金额、采购节点、决策人、竞争状态和下一次推进动作。")
L()

# ========== 维度四：项目管理 ==========
L("## 四、项目管理")
L()
L(f"### 4.1 Q2必签+可控+勾选 （Q2累计：{round(bq_q2,1)}万）")
L()
L(f"- {_TP}新增：**{round(bq_wk,1)}万**")
L()

L(f"### 4.2 {_TP}有明显进展的项目")
L()
if good_proj:
    L("| 项目简称 | 客户 | 行业 | 预签金额(万) | 预签日期 | 销售员 | 风险状态 | 项目周进展 |")
    L("|---------|------|------|------------|----------|--------|---------|-----------|")
    for p in good_proj[:15]:
        L(f"| {p.get('项目简称','')} | {p['客户名称']} | {p['大行业名称']} | {fv(p['预签金额'])} | {fmt_date_short(p.get('预签日期'))} | {p['销售员名称']} | {p.get('风险状态名称','')} | 有明显进展 |")
else:
    L(f"{_TP}无明显进展项目。")
L()

L(f"### 4.3 {_TP}无明显进展的重点项目（≥10万）")
L()
if bad_proj:
    L("| 项目简称 | 客户 | 预签金额(万) | 预签日期 | 销售员 | 风险状态 | 综合项目风险 | 下一步建议 |")
    L("|---------|------|------------|----------|--------|---------|------------|-----------|")
    for p in bad_proj[:15]:
        risk = str(p.get("综合项目风险",""))[:40]
        nxt = str(p.get("综合项目下一步建议",""))[:40]
        L(f"| {p.get('项目简称','')} | {p['客户名称']} | {fv(p['预签金额'])} | {fmt_date_short(p.get('预签日期'))} | {p['销售员名称']} | {p.get('风险状态名称','')} | {risk} | {nxt} |")
else:
    L(f"{_TP}无≥10万无进展项目。")
L()

L("### 4.4 项目跟进健康度")
L()
big_no_visit = [p for p in active_q2 if fv(p["预签金额"])>=10 and p.get("拜访客户（1是0否）")=="0"]
big_no_poc = [p for p in active_q2 if fv(p["预签金额"])>=10 and p.get("POC测试（1是0否）")=="0"]
L("| 健康指标 | 数量 | 占比(跟单中) |")
L("|---------|------|------------|")
L(f"| 超7天未跟进 | {len(overdue)} | {pct(len(overdue),len(active_q2))} |")
L(f"| ≥10万未拜访客户 | {len(big_no_visit)} | {pct(len(big_no_visit),len(active_q2))} |")
L(f"| ≥10万未做POC | {len(big_no_poc)} | {pct(len(big_no_poc),len(active_q2))} |")
L()

L("### 4.5 项目复盘与建议")
L()
L(f"- **进展好的方面**：Q2必签+可控+勾选金额 {fmt_amt(bq_q2)}万，{_TP}有明显进展项目 {len(good_proj)}个，涉及金额约 {fmt_amt(good_proj_amt)}万。")
L(f"- **进展不明显**：≥10万且{_TP}无明显进展项目 {len(bad_proj)}个，涉及金额约 {fmt_amt(bad_proj_amt)}万；跟单中项目超7天未跟进 {len(overdue)}个，占比 {pct(len(overdue),len(active_q2))}。")
L(f"- **建议**：项目管理优先盯大额无进展项目，按流程、决策链、技术认可、合作伙伴、竞争和商务六类风险拆解责任人；对超7天未跟进项目设置{TEXTS['next_period']}必须更新的进展动作。")
L()

# ========== 维度五：团队 ==========
L("## 五、团队（人员维度）")
L()
for p in persons_by_ship_rate:
    L(f"### {p['nm']}（{p['dept']}）")
    L()
    L(f"- Q2发货目标：**{p['tgt']}万**，已完成：**{p['q2p']}万**（{pct(p['q2p'],p['tgt'])}）")
    L(f"- 必签+可控+勾选：**{p['bq']}万**，保有率：{pct(p['bq'],p['tgt'])}")
    L(f"- Q2缺口：**{p['gap']}万**，Q2保有：**{p['q2by']}万**")
    L(f"- Q2商机新增：**{p['opp_q2']}万**，{_LP}商机：**{p['opp_wk']}万**")
    L(f"- {_TP}工作量：**{p['total']}**条（客户{p['cc']}，渠道{p['chc']}）")
    L(f"- 行业分布：{fmt_count_dist(p['ind'])}")
    L(f"- 渠道工作透视：{fmt_count_dist(p['ch_cats'])}")
    # 诊断
    diag = _diagnose_person(p, IS_MONTHLY)
    L(f"- **诊断**：{diag}")
    L()

L("### 团队层面复盘与建议")
L()
L(f"- **进展好的人员**：{good_people_names}，主要依据是已完成发货和必签可控勾选金额靠前。")
L(f"- **进展缓慢人员**：{slow_people_names}，主要依据是Q2缺口较大。")
if high_work_low_opp:
    L(f"- **重点关注**：{focus_people_names} {_TP}工作量不低但商机新增不足，需要复盘拜访对象质量和动作有效性。")
else:
    L("- **重点关注**：当前没有明显“工作量高但商机为零”的人员，但仍需逐人检查动作是否对应目标行业、重点渠道和关键项目。")
L(f"- **团队建议**：{'月会' if IS_MONTHLY else '周会'}不要只看拜访数量，应把每个人的动作拆到目标行业、开口渠道、KA客户和重点项目四类，看动作是否能解释商机、保有和发货结果。")
L()

# ========== 月报专属模块 ==========
if IS_MONTHLY:
    # --- 模块A：周度趋势分析 ---
    L("## 六、月度专题分析")
    L()
    L("### 6.1 周度趋势分析")
    L()
    L("> 将本月按周拆分，观察商机新增、工作量、项目推进的节奏变化。")
    L()
    # 按周拆分本月数据
    from datetime import timedelta
    month_start = datetime.strptime(WK_START, "%Y-%m-%d")
    month_end = datetime.strptime(WK_END, "%Y-%m-%d")
    weeks_in_month = []
    ws = month_start
    wk_idx = 1
    while ws <= month_end:
        we = min(ws + timedelta(days=6), month_end)
        weeks_in_month.append((wk_idx, ws, we))
        ws = we + timedelta(days=1)
        wk_idx += 1

    L("| 周次 | 日期范围 | 工作量(条) | 客户拜访 | 渠道拜访 | 新增项目(个) | 新增商机(万) |")
    L("|:---:|:---:|:---:|:---:|:---:|:---:|:---:|")
    for wi, ws_d, we_d in weeks_in_month:
        ws_s, we_s = ws_d.strftime("%m/%d"), we_d.strftime("%m/%d")
        w_dp = [d for d in dp_wk if (dt := safe_parse_date(d.get("创建时间",""))) and ws_d <= dt <= we_d] if dp_wk else []
        w_cust = sum(1 for d in w_dp if "客户" in str(d.get("对象类型名称","")))
        w_ch = sum(1 for d in w_dp if "渠道" in str(d.get("对象类型名称","")))
        w_proj_list = [p for p in proj_q2 if (dt := safe_parse_date(p.get("创建时间",""))) and ws_d <= dt <= we_d] if proj_q2 else []
        w_proj = len(w_proj_list)
        # 商机新增按周暂用项目预签金额近似
        w_opp = round(sum(fv(p.get("预签金额",0)) for p in w_proj_list), 1)
        L(f"| 第{wi}周 | {ws_s}~{we_s} | {len(w_dp)} | {w_cust} | {w_ch} | {w_proj} | {w_opp} |")
    L()

    # --- 模块B：月度里程碑事件 ---
    L("### 6.2 月度里程碑事件")
    L()
    milestones = []
    # 大额新增项目（≥20万）
    big_new = [p for p in proj_q2 if in_week(p.get("创建时间","")) and fv(p.get("预签金额",0)) >= 20]
    for p in sorted(big_new, key=lambda x: -fv(x.get("预签金额",0))):
        milestones.append(f"🟢 新增大额项目：{p.get('项目简称','?')}（{p.get('客户名称','?')}），预签{fv(p['预签金额'])}万")
    # 签约/赢单项目
    won = [p for p in proj_q2 if p.get("项目状态名称") in ("已签约","赢单") and in_week(p.get("预签日期",""))]
    for p in sorted(won, key=lambda x: -fv(x.get("预签金额",0))):
        milestones.append(f"🏆 签约/赢单：{p.get('项目简称','?')}（{p.get('客户名称','?')}），金额{fv(p['预签金额'])}万")
    # 丢单项目
    lost = [p for p in proj_q2 if p.get("项目状态名称") == "输单" and in_week(p.get("预签日期",""))]
    for p in lost:
        milestones.append(f"🔴 丢单：{p.get('项目简称','?')}（{p.get('客户名称','?')}），金额{fv(p['预签金额'])}万")
    if milestones:
        for m in milestones:
            L(f"- {m}")
    else:
        L("- 本月暂无重大里程碑事件记录。")
    L()

    # --- 模块C：人员月度排行榜 ---
    L("### 6.3 人员月度排行榜")
    L()
    # 按Q2发货业绩排序
    p_sorted_perf = sorted(persons, key=lambda x: -x["q2p"])
    L("**Q2发货业绩排行**")
    L()
    L("| 排名 | 人员 | Q2目标(万) | Q2已发货(万) | 完成率 | 必签可控(万) | 缺口(万) |")
    L("|:---:|:---|:---:|:---:|:---:|:---:|:---:|")
    for i, p in enumerate(p_sorted_perf, 1):
        rate = f"{round(p['q2p']/p['tgt']*100)}%" if p['tgt'] > 0 else "—"
        L(f"| {i} | {p['nm']} | {p['tgt']} | {p['q2p']} | {rate} | {p['bq']} | {p['gap']} |")
    L()
    # 按工作量排序
    p_sorted_work = sorted(persons, key=lambda x: -x["total"])
    L("**本月工作量排行**")
    L()
    L("| 排名 | 人员 | 总工作量 | 客户拜访 | 渠道拜访 | 新增商机(万) |")
    L("|:---:|:---|:---:|:---:|:---:|:---:|")
    for i, p in enumerate(p_sorted_work, 1):
        L(f"| {i} | {p['nm']} | {p['total']} | {p['cc']} | {p['chc']} | {fv(p['opp_wk'])} |")
    L()

    # --- 模块D：Q2目标达成预测 ---
    L("### 6.4 Q2目标达成预测")
    L()
    total_tgt = sum(p["tgt"] for p in persons)
    total_q2p = sum(p["q2p"] for p in persons)
    total_bq = sum(p["bq"] for p in persons)
    total_gap = sum(p["gap"] for p in persons)
    covered = total_q2p + total_bq
    cover_rate = round(covered / total_tgt * 100, 1) if total_tgt > 0 else 0
    L(f"| 指标 | 金额(万) |")
    L(f"|:---|:---:|")
    L(f"| Q2团队目标 | {total_tgt} |")
    L(f"| 已发货业绩 | {round(total_q2p, 1)} |")
    L(f"| 必签可控 | {round(total_bq, 1)} |")
    L(f"| 已发货+必签可控 | {round(covered, 1)} |")
    L(f"| 目标覆盖率 | {cover_rate}% |")
    L(f"| 剩余缺口 | {round(total_gap, 1)} |")
    L()
    # 风险评估
    if cover_rate >= 100:
        risk_level = "🟢 低风险"
        risk_msg = "已发货+必签可控已覆盖Q2目标，重点确保必签可控项目按期签约。"
    elif cover_rate >= 80:
        risk_level = "🟡 中风险"
        risk_msg = f"目标覆盖率{cover_rate}%，缺口{round(total_gap,1)}万需从在跟项目和新增商机中补充。"
    else:
        risk_level = "🔴 高风险"
        risk_msg = f"目标覆盖率仅{cover_rate}%，缺口{round(total_gap,1)}万，需加大商机开拓和项目推进力度。"
    L(f"**风险评级**：{risk_level}")
    L()
    L(f"- {risk_msg}")
    L()
    # 人员达成预测
    L("**人员达成预测：**")
    L()
    L("| 姓名 | 目标(万) | 已发货(万) | 必签可控(万) | 覆盖率 | 风险 |")
    L("|:---:|:---:|:---:|:---:|:---:|:---:|")
    for p in sorted(persons, key=lambda x: (x["q2p"]+x["bq"])/x["tgt"] if x["tgt"]>0 else 999):
        cr = round((p["q2p"]+p["bq"])/p["tgt"]*100, 1) if p["tgt"] > 0 else 0
        risk = "🟢" if cr >= 100 else ("🟡" if cr >= 80 else "🔴")
        L(f"| {p['nm']} | {p['tgt']} | {p['q2p']} | {p['bq']} | {cr}% | {risk} |")
    L()

# ========== 写入文件 ==========
md_path = os.path.join(OUT_DIR, "report.md")
with open(md_path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"✅ MD报告已生成：{md_path}")

# ========== 4.5 生成 matplotlib 静态图表 ==========
print("=== 生成静态图表 ===")

# chart1: 行业维度柱形图（目标 vs 完成）
chart1_b64 = make_bar_chart(
    ['医疗', '高教', '商企', '制造业', '政府', '金融'],
    [
        {'label': '目标', 'data': [TARGETS['opportunity_medical'], TARGETS['opportunity_education'], 0, 0, 0, 0], 'color': '#1e9fff'},
        {'label': '完成', 'data': [iv(opp_q2,'医疗'), iv(opp_q2,'高教'), iv(opp_q2,'商企'), iv(opp_q2,'制造业'), iv(opp_q2,'政府'), iv(opp_q2,'金融')], 'color': '#16b777'},
    ],
    width=10, height=4.5
)

# chart2: 产品线水平条形图
chart2_b64 = make_hbar_chart(pie2_l, pie2_v, pie2_bg)

# chart3: 行业聚焦度水平条形图
chart3_b64 = make_hbar_chart(pie3_l, pie3_v, pie3_bg)

# chart4: 全部渠道工作量水平条形图
chart4_b64 = make_hbar_chart(pie4_l, pie4_v, pie4_bg, title='全部渠道')

# chart5: 沙盘渠道工作量水平条形图
chart5_b64 = make_hbar_chart(pie5_l, pie5_v, pie5_bg, title='沙盘渠道')

# chart7: 项目健康度柱形图
chart7_b64 = make_bar_chart(
    ['超7天未跟进', '≥10万未拜访客户', '≥10万未做POC'],
    [{'label': '数量', 'data': [len(overdue), len(big_no_visit), len(big_no_poc)], 'color': '#ef4444'}],
    width=8, height=4
)

# 月报专属图表
chart_week_trend_b64 = None
chart_person_rank_b64 = None
if IS_MONTHLY:
    # 周度趋势数据
    _wk_labels = [f"第{wi}周({ws_d.strftime('%m/%d')}~{we_d.strftime('%m/%d')})" for wi, ws_d, we_d in weeks_in_month]
    _wk_workload, _wk_cust, _wk_ch, _wk_proj = [], [], [], []
    for wi, ws_d, we_d in weeks_in_month:
        w_dp = [d for d in dp_wk if (dt := safe_parse_date(d.get("创建时间",""))) and ws_d <= dt <= we_d] if dp_wk else []
        _wk_workload.append(len(w_dp))
        _wk_cust.append(sum(1 for d in w_dp if "客户" in str(d.get("对象类型名称",""))))
        _wk_ch.append(sum(1 for d in w_dp if "渠道" in str(d.get("对象类型名称",""))))
        _wk_proj.append(len([p for p in proj_q2 if (dt := safe_parse_date(p.get("创建时间",""))) and ws_d <= dt <= we_d]) if proj_q2 else 0)

    chart_week_trend_b64 = make_bar_chart(
        _wk_labels,
        [
            {'label': '工作量', 'data': _wk_workload, 'color': '#2563eb'},
            {'label': '客户拜访', 'data': _wk_cust, 'color': '#16b777'},
            {'label': '渠道拜访', 'data': _wk_ch, 'color': '#f59e0b'},
            {'label': '新增项目', 'data': _wk_proj, 'color': '#7c3aed'},
        ],
        width=10, height=4.5
    )

    # 人员排行
    _p_top5 = sorted(persons, key=lambda x: -x["q2p"])[:5]
    chart_person_rank_b64 = make_bar_chart(
        [p['nm'] for p in _p_top5],
        [
            {'label': '已发货(万)', 'data': [p['q2p'] for p in _p_top5], 'color': '#2563eb'},
            {'label': '必签可控(万)', 'data': [p['bq'] for p in _p_top5], 'color': '#16b777'},
        ],
        width=10, height=4.5
    )

print(f"✅ 静态图表已生成（base64 内嵌）")

# ========== 生成HTML报告 ==========
print("=== 生成HTML报告 ===")

html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{TEXTS['report_title']}</title>
<style>
:root {{
  --bg:#f4f6f8;
  --surface:#ffffff;
  --surface-soft:#f8fafc;
  --ink:#172033;
  --muted:#667085;
  --line:#d9e0ea;
  --blue:#2f6df6;
  --blue-2:#1854d1;
  --navy:#13377a;
  --teal:#13a995;
  --amber:#b7791f;
  --red:#c2410c;
  --green:#16835f;
  /* Layui 2.x 默认正文字体栈（与 layui.css body 一致） */
  --font-text:"Helvetica Neue",Helvetica,"PingFang SC",Tahoma,Arial,sans-serif;
  --text-body:14px;
  --line-body:1.7;
  --text-like-subtitle:18px;
  --text-header: calc(var(--text-like-subtitle) + 8px);
  --w-like-subtitle:700;
}}
* {{ margin:0; padding:0; box-sizing:border-box; font-family:inherit; }}
html {{
  scroll-behavior:smooth;
  font-family:var(--font-text);
  font-size:var(--text-body);
  line-height:var(--line-body);
  font-weight:var(--w-like-subtitle);
}}
b, strong {{ font-weight:700; }}
body {{
  background:var(--bg);
  color:var(--ink);
  line-height:var(--line-body);
  font-size:var(--text-body);
  font-weight:var(--w-like-subtitle);
}}
.container {{ max-width:1180px; margin:0 auto; padding:0 24px 28px; }}
.header {{
  background:linear-gradient(135deg, #173fbb 0%, #2f76ff 100%);
  color:#fff;
  padding:44px 38px 42px;
  border-radius:0 0 8px 8px;
  margin:0 -24px 22px;
  box-shadow:0 12px 30px rgba(24,84,209,0.22);
  position:relative;
  overflow:hidden;
}}
.header:after {{
  content:"";
  position:absolute;
  inset:0;
  background:radial-gradient(circle at 88% 18%, rgba(255,255,255,0.18), transparent 28%),
             linear-gradient(110deg, transparent 0%, transparent 48%, rgba(255,255,255,0.08) 48%, rgba(255,255,255,0.02) 62%, transparent 62%);
  pointer-events:none;
}}
.header h1 {{ position:relative; z-index:1; font-size:var(--text-header); line-height:1.35; margin-bottom:12px; font-weight:var(--w-like-subtitle); letter-spacing:0; color:#fff; }}
.header .subtitle {{ position:relative; z-index:1; font-size:var(--text-header); line-height:1.35; font-weight:var(--w-like-subtitle); opacity:1; margin-bottom:22px; }}
.header .meta {{ position:relative; z-index:1; display:flex; gap:12px; flex-wrap:wrap; font-size:var(--text-body); line-height:var(--line-body); color:#fff; }}
.header .meta span {{ display:inline-block; background:rgba(255,255,255,0.18); border:1px solid rgba(255,255,255,0.24); border-radius:999px; padding:7px 15px; font-weight:var(--w-like-subtitle); }}
.report-nav {{
  display:none;
  position:sticky;
  top:0;
  z-index:20;
  gap:8px;
  flex-wrap:wrap;
  align-items:center;
  padding:10px 0 14px;
  background:rgba(244,246,248,0.94);
  backdrop-filter:blur(8px);
}}
.report-nav a {{
  color:var(--navy);
  text-decoration:none;
  background:var(--surface);
  border:1px solid var(--line);
  border-radius:6px;
  padding:7px 12px;
  font-size:var(--text-body);
  line-height:var(--line-body);
  font-weight:var(--w-like-subtitle);
}}
.report-nav a:hover {{ border-color:var(--blue); color:var(--blue); }}
.kpi-cards {{ display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:14px; margin:18px 0 24px; width:100%; }}
.kpi-cards.kpi-cards-3 {{ grid-template-columns:repeat(3, minmax(0, 1fr)); }}
.kpi-card {{
  background:var(--surface);
  padding:18px 20px;
  border-radius:8px;
  border:1px solid var(--line);
  box-shadow:0 8px 20px rgba(16,24,40,0.05);
  text-align:left;
}}
.kpi-card .label {{ font-size:var(--text-body); line-height:var(--line-body); color:var(--muted); margin-bottom:8px; font-weight:var(--w-like-subtitle); }}
.kpi-card .value {{ font-size:var(--text-like-subtitle); line-height:1.35; font-weight:var(--w-like-subtitle); color:var(--navy); margin:6px 0 10px; }}
.kpi-card .sub {{ font-size:var(--text-body); line-height:var(--line-body); color:var(--muted); margin-top:4px; font-weight:var(--w-like-subtitle); }}
.section {{
  background:var(--surface);
  padding:26px 30px;
  border-radius:8px;
  margin-bottom:22px;
  border:1px solid var(--line);
  box-shadow:0 8px 20px rgba(16,24,40,0.04);
  scroll-margin-top:72px;
  overflow-x:visible;
  min-width:0;
}}
.section h2 {{
  font-size:var(--text-like-subtitle);
  line-height:1.4;
  color:var(--blue-2);
  margin-bottom:18px;
  padding-bottom:12px;
  border-bottom:1px solid var(--line);
  font-weight:var(--w-like-subtitle);
  letter-spacing:0;
}}
.section h3 {{
  font-size:var(--text-like-subtitle);
  line-height:1.4;
  color:#243b6b;
  margin:26px 0 12px;
  font-weight:var(--w-like-subtitle);
  letter-spacing:0;
}}
.section p {{ font-size:var(--text-body); line-height:var(--line-body); font-weight:var(--w-like-subtitle); margin:8px 0; }}
.progress-wrap {{ margin:12px 0; }}
.progress-bar {{ position:relative; background:#e7ebf0; min-height:28px; border-radius:999px; overflow:hidden; margin:0; }}
.progress-fill {{ position:relative; z-index:0; background:linear-gradient(90deg, var(--teal), var(--blue)); height:100%; min-height:28px; transition:width 0.3s; }}
.progress-meta {{ display:flex; justify-content:space-between; align-items:center; gap:12px; margin-top:6px; font-size:var(--text-body); line-height:var(--line-body); font-weight:var(--w-like-subtitle); }}
.progress-pct {{ color:var(--navy); white-space:nowrap; flex-shrink:0; }}
.progress-total {{ margin:0; color:var(--muted); font-size:var(--text-body); line-height:var(--line-body); font-weight:var(--w-like-subtitle); white-space:nowrap; pointer-events:none; flex-shrink:0; text-align:right; }}
.progress-total .amount {{ color:var(--navy); }}
.chart-container {{
  position:relative;
  margin:14px 0 20px;
  padding:10px;
  border:1px solid var(--line);
  border-radius:8px;
  background:#fff;
  text-align:center;
}}
.chart-container img {{
  max-width:100%;
  height:auto;
  display:block;
  margin:0 auto;
}}
.chart-row {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin:14px 0 20px; }}
table {{
  display:table;
  width:100%;
  min-width:100%;
  table-layout:auto;
  border-collapse:separate;
  border-spacing:0;
  margin:12px 0 18px;
  font-size:var(--text-body);
  line-height:var(--line-body);
  font-weight:var(--w-like-subtitle);
  border:1px solid var(--line);
  border-radius:8px;
  background:#fff;
}}
thead {{ display:table-header-group; }}
tbody {{ display:table-row-group; }}
tr {{ display:table-row; }}
th, td {{ display:table-cell; }}
th {{
  position:sticky;
  top:0;
  z-index:2;
  background:linear-gradient(180deg, #2066e8 0%, #1755c7 100%);
  color:#fff;
  padding:11px 10px;
  text-align:left;
  font-weight:var(--w-like-subtitle);
  font-size:var(--text-body);
  line-height:var(--line-body);
  border-bottom:1px solid var(--line);
  white-space:nowrap;
}}
td {{
  padding:11px 10px;
  border-bottom:1px solid #edf1f5;
  vertical-align:top;
  font-size:var(--text-body);
  line-height:var(--line-body);
  min-width:86px;
  max-width:none;
  word-break:break-word;
  overflow-wrap:anywhere;
}}
tbody tr:nth-child(even) {{ background:#fbfcfe; }}
tbody tr:hover {{ background:#f6f9fc; }}
tbody tr:last-child td {{ border-bottom:none; }}
table.person-dim-table {{ width:100%; min-width:0; table-layout:fixed; }}
table.person-dim-table thead th {{ position: static; white-space: normal; line-height: 1.3; text-align: center; vertical-align: middle; padding: 6px 3px; font-size: 11px; }}
table.person-dim-table thead {{ box-shadow: 0 1px 0 #e4e9f0; }}
table.person-dim-table td {{ padding: 6px 3px; font-size: 11px; text-align: center; min-width: auto; white-space: nowrap; overflow: visible; }}
table.person-dim-table col.col-dept {{ width: 7%; }}
table.person-dim-table col.col-name {{ width: 8%; }}
table.person-dim-table col.col-num {{ width: 8%; }}
table.person-dim-table col.col-pct {{ width: 7%; }}
table.person-dim-table col.col-work {{ width: 7%; }}
.badge {{ display:inline-block; padding:4px 10px; border-radius:999px; font-size:var(--text-body); line-height:var(--line-body); font-weight:var(--w-like-subtitle); margin-left:8px; }}
.badge-success {{ background:#dcfce7; color:#166534; }}
.badge-danger {{ background:#fee2e2; color:#991b1b; }}
.person-card {{
  background:var(--surface-soft);
  padding:18px 20px;
  border-radius:8px;
  margin:12px 0;
  border:1px solid var(--line);
  border-left:4px solid var(--teal);
}}
.person-card h4 {{ color:var(--navy); margin-bottom:10px; font-size:var(--text-body); line-height:var(--line-body); font-weight:var(--w-like-subtitle); }}
.person-card p {{ font-size:var(--text-body); line-height:var(--line-body); margin:6px 0; color:#2f3a4a; font-weight:var(--w-like-subtitle); }}
.person-card .diag {{ background:#fff7ed; border:1px solid #fed7aa; padding:10px 12px; border-radius:6px; margin-top:10px; font-weight:var(--w-like-subtitle); color:#9a3412; font-size:var(--text-body); line-height:var(--line-body); }}
.highlight {{ color:var(--red); font-weight:var(--w-like-subtitle); }}
.amount {{ color:var(--navy); font-weight:var(--w-like-subtitle); }}
.rate-good {{ color:var(--green); font-weight:var(--w-like-subtitle); }}
.rate-warn {{ color:var(--amber); font-weight:var(--w-like-subtitle); }}
.rate-bad {{ color:#b42318; font-weight:var(--w-like-subtitle); }}
.summary-box {{
  background:#f4f8ff;
  border:1px solid #c8dafd;
  border-left:5px solid var(--blue);
  padding:16px 18px;
  border-radius:8px;
  margin:14px 0 22px;
}}
.summary-box p {{ margin:6px 0; font-size:var(--text-body); line-height:var(--line-body); color:var(--ink); font-weight:var(--w-like-subtitle); }}
.summary-box strong {{ color:var(--blue-2); }}
div.summary-box span.amount {{ color:var(--navy); font-weight:var(--w-like-subtitle); }}
div.summary-box span.highlight {{ color:var(--red); font-weight:var(--w-like-subtitle); }}
div.summary-box span.rate-good {{ color:var(--green); font-weight:var(--w-like-subtitle); }}
div.summary-box span.rate-warn {{ color:var(--amber); font-weight:var(--w-like-subtitle); }}
div.summary-box span.rate-bad {{ color:#b42318; font-weight:var(--w-like-subtitle); }}
.executive-insight {{ border-top:5px solid var(--blue); }}
.insight-lead {{
  background:#f8fbff;
  border:1px solid #c8dafd;
  border-radius:8px;
  padding:14px 16px;
  margin:8px 0 16px;
  color:#243b6b;
}}
.insight-table th:nth-child(1), .insight-table td:nth-child(1) {{ width:10%; min-width:86px; }}
.insight-table th:nth-child(2), .insight-table td:nth-child(2) {{ width:25%; }}
.insight-table th:nth-child(3), .insight-table td:nth-child(3) {{ width:30%; }}
.insight-table th:nth-child(4), .insight-table td:nth-child(4) {{ width:35%; }}
.insight-stage {{
  display:inline-block;
  color:#fff;
  background:var(--blue-2);
  border-radius:999px;
  padding:4px 10px;
  white-space:nowrap;
}}
.issue-cell {{ color:#9a3412; }}
.plan-cell {{ color:#174ea6; }}
@media (max-width:900px) {{
  .container {{ padding:14px; }}
  .header {{ padding:26px 22px; }}
  .header h1 {{ font-size:var(--text-header); }}
  .kpi-cards {{ grid-template-columns:repeat(2, minmax(0, 1fr)); }}
  .kpi-cards.kpi-cards-3 {{ grid-template-columns:repeat(3, minmax(0, 1fr)); }}
  .section {{ padding:22px 18px; }}
  .chart-row {{ grid-template-columns:1fr; }}
}}
@media (max-width:560px) {{
  .kpi-cards {{ grid-template-columns:1fr; }}
  .report-nav {{ position:static; }}
  .header .meta {{ border-radius:6px; }}
}}
@media print {{
  body {{ background:#fff; -webkit-print-color-adjust:exact; print-color-adjust:exact; }}
  .container {{ max-width:none; padding:0 24px; }}
  .header {{ margin:0 0 14px; border-radius:0; box-shadow:none; }}
  .report-nav {{ display:none; }}
  .kpi-cards {{ grid-template-columns:repeat(4, 1fr); gap:8px; margin:12px 0 14px; }}
  .kpi-cards.kpi-cards-3 {{ grid-template-columns:repeat(3, 1fr); }}
  .kpi-card {{ box-shadow:none; padding:12px; }}
  .kpi-card .value {{ font-size:var(--text-like-subtitle); }}
  .section {{ box-shadow:none; margin-bottom:14px; padding:18px 20px; overflow:visible; }}
  table {{ font-size: 11px; }}
  table.person-dim-table td {{ font-size: 10px; padding: 4px 2px; }}
  th {{ position:static; }}
}}
</style>
</head>
<body>
<div class="container">

<div class="header">
<h1>{TEXTS['report_title']}</h1>
<div class="subtitle">销售过程与经营结果综合检视 · 商机 / 渠道 / KA客户 / 项目管理</div>
<div class="meta">
<span>报告周期：{WK_START} ~ {WK_END}</span>
<span>分析区域：{REGION}</span>
<span>生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}</span>
</div>
</div>

<div class="kpi-cards">
<div class="kpi-card">
<div class="label" style="font-size: 20px">Q2商机金额</div>
<div class="value" style="font-size: 30px">{q2a}万</div>
<div class="sub" style="font-size: 20px">目标<span class="amount">{TARGETS['opportunity_total']}万</span> · <span class="{'rate-good' if pv(q2a,TARGETS['opportunity_total'])>=50 else 'rate-warn' if pv(q2a,TARGETS['opportunity_total'])>=30 else 'rate-bad'}">{pct(q2a,TARGETS['opportunity_total'])}</span></div>
</div>
<div class="kpi-card">
<div class="label" style="font-size: 20px">有效触达开口渠道</div>
<div class="value" style="font-size: 30px">{ch_open_visited}家</div>
<div class="sub" style="font-size: 20px">目标<span class="amount">{TARGETS['channel_open']}家</span> · <span class="{'rate-good' if pv(ch_open_visited,TARGETS['channel_open'])>=50 else 'rate-warn' if pv(ch_open_visited,TARGETS['channel_open'])>=30 else 'rate-bad'}">{pct(ch_open_visited,TARGETS['channel_open'])}</span></div>
</div>
<div class="kpi-card">
<div class="label" style="font-size: 20px">KA客户产出</div>
<div class="value" style="font-size: 30px">{round(ka_output,1)}万</div>
<div class="sub" style="font-size: 20px">目标<span class="amount">≥{TARGETS['ka_output']}万</span> · <span class="{'rate-good' if ka_output>=TARGETS['ka_output'] else 'rate-bad'}">{'达标' if ka_output>=TARGETS['ka_output'] else '未达标'}</span></div>
</div>
<div class="kpi-card">
<div class="label" style="font-size: 20px">Q2必签可控勾选</div>
<div class="value" style="font-size: 30px">{round(bq_q2,1)}万</div>
<div class="sub" style="font-size: 20px">项目保有金额 <span class="amount">{fmt_amt(q2by_total)}万</span></div>
</div>
</div>

<nav class="report-nav" aria-label="报告导航">
<a href="#opportunity">商机新增</a>
<a href="#channel">渠道工作</a>
<a href="#ka">KA客户</a>
<a href="#project">项目管理</a>
<a href="#team">团队人员</a>
</nav>

<div class="section executive-insight" id="mainline">
<h2>主线工作洞察：目标 → 过程 → 结果</h2>
<div class="insight-lead">
原厂销售管理的关键不是单点动作数量，而是围绕行业目标牵引渠道共建、客户经营和项目转化。结合{_TP}数据，{REGION}当前主线问题不是”有没有动作”，而是”动作是否能解释商机、保有、产出和发货结果”。
</div>
<table class="insight-table">
<thead>
<tr><th>主线</th><th>数据证据</th><th>实际问题</th><th>下一步计划</th></tr>
</thead>
<tbody>
"""
for r in mainline_rows:
    html += f"""<tr>
<td><span class="insight-stage">{r['stage']}</span></td>
<td>{r['evidence']}</td>
<td class="issue-cell">{r['problem']}</td>
<td class="plan-cell">{r['plan']}</td>
</tr>
"""
html += f"""</tbody>
</table>
</div>

<div class="section" id="opportunity">
<h2>一、商机新增</h2>
<div class="summary-box">
<p><strong>判断：</strong>商机总量达到 <span class="{rate_cls(pv(q2a,TARGETS['opportunity_total']))}">{pct(q2a,TARGETS['opportunity_total'])}</span>，但距离Q2目标仍有 <span class="highlight">{fmt_amt(opp_gap)}万</span>缺口；医疗、高教贡献 <span class="amount">{fmt_amt(target_ind_opp)}万</span>，说明目标行业打法有效，但需要持续加密。</p>
<p><strong>问题：</strong>{_TP}医疗+高教动作仅 <span class="highlight">{target_ind_work}</span>条，占 <span class="{rate_cls(pv(target_ind_work, total_wk) if total_wk else 0)}">{target_ind_work_rate}</span>；KA客户商机仅 <span class="amount">{fmt_amt(ka_opp_amt)}万</span>，完成 <span class="{rate_cls(pv(ka_opp_amt,TARGETS['opportunity_ka']))}">{pct(ka_opp_amt,TARGETS['opportunity_ka'])}</span>，说明KA拜访还没有充分转化为立项商机。</p>
<p><strong>{TEXTS['next_plan']}：</strong>医疗/高教保留高强度项目扫描，按客户-渠道-项目三个字段补齐新增池；KA客户必须从拜访记录升级为商机卡，逐户明确预算、决策人、合作渠道和预计预签时间。</p>
</div>
<h3>1.1 总量对比</h3>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{pv(q2a,TARGETS['opportunity_total'])}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(q2a,TARGETS['opportunity_total'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['opportunity_total']}万</span></span></div>
</div>
<p>Q2目标：<span class="amount">{TARGETS['opportunity_total']}万</span> | Q2累计：<span class="amount">{q2a}万</span> | {TEXTS['last_period']}：<span class="highlight">{wka}万</span></p>

<h3>1.2 行业维度（目标 vs 完成）</h3>
<div class="chart-container">
<img src="{chart1_b64}" style="width:100%;height:auto;" alt="行业维度柱形图">
</div>

<h3>1.3 产品线维度（金额占比）</h3>
<div class="chart-container">
<img src="{chart2_b64}" style="width:100%;height:auto;" alt="产品线分布">
</div>

<h3>1.4 人员维度</h3>
<table class="person-dim-table">
<colgroup>
<col class="col-dept"><col class="col-name">
<col class="col-num"><col class="col-num"><col class="col-pct">
<col class="col-num"><col class="col-num"><col class="col-num">
<col class="col-num"><col class="col-num">
<col class="col-work"><col class="col-work">
</colgroup>
<thead>
<tr>
<th rowspan="2">部门</th>
<th rowspan="2">人员</th>
<th colspan="3">Q2发货业绩</th>
<th rowspan="2">Q2<br> 必签<br>可控<br>勾选</th>
<th rowspan="2">Q2<br>缺口</th>
<th rowspan="2">Q2<br>保有</th>
<th colspan="2">{_TP}商机</th>
<th colspan="2">{_TP}工作量</th>
</tr>
<tr>
<th>目标</th>
<th>完成</th>
<th>完成率</th>
<th>新增</th>
<th>当季度</th>
<th>客户<br>拜访</th>
<th>渠道<br>拜访</th>
</tr>
</thead>
<tbody>
"""
for p in persons_by_ship_rate:
    _r = pv(p['q2p'],p['tgt'])
    _rc = 'rate-good' if _r>=30 else 'rate-warn' if _r>=15 else 'rate-bad'
    _gc = 'rate-good' if p['gap']<=0 else 'rate-warn' if p['gap']<=30 else 'rate-bad'
    html += f"""<tr>
<td>{p['dept']}</td><td><strong>{p['nm']}</strong></td><td class="amount">{p['tgt']}</td><td class="amount">{p['q2p']}</td><td class="{_rc}">{pct(p['q2p'],p['tgt'])}</td><td class="amount">{p['bq']}</td><td class="{_gc}">{p['gap']}</td><td>{p['q2by']}</td><td>{p['wk_new']}</td><td>{p['wk_new_q2']}</td><td>{p['cc']}</td><td>{p['chc']}</td>
</tr>
"""
html += f"""</tbody>
</table>

<h3>1.5 {_TP}销售动作 — 行业聚焦度</h3>
<div class="chart-container">
<img src="{chart3_b64}" style="width:100%;height:auto;" alt="行业聚焦度">
</div>
<p>KA客户拜访工作量：<span class="highlight">{ka_visit}</span>次</p>

<h3>1.6 {_TP}新增商机TOP10</h3>
"""
if wk_new_proj:
    html += f"""<table>
<thead>
<tr>
<th>项目简称</th><th>客户名称</th><th>行业</th><th>预签金额(万)</th><th>销售员</th><th>渠道</th><th>创建时间</th>
</tr>
</thead>
<tbody>
"""
    for p in wk_new_proj[:10]:
        html += f"""<tr>
<td><strong>{p.get('项目简称','')}</strong></td><td>{p['客户名称']}</td><td>{p['大行业名称']}</td><td class="amount">{fv(p['预签金额'])}</td><td>{_auto_display(p['销售员名称'])}</td><td>{p.get('渠道名称','')}</td><td>{str(p['创建时间'])[:10]}</td>
</tr>
"""
    html += """</tbody>
</table>
"""
else:
    html += f"""<p style="color:var(--muted);text-align:center;padding:24px 0;">{_TP}暂无新增商机项目。</p>
"""
html += f"""</div>

<div class="section" id="channel">
<h2>二、渠道工作</h2>
<div class="summary-box">
<p><strong>判断：</strong>有效触达开口渠道 <span class="amount">{ch_open_visited}家</span>，商机渠道 <span class="amount">{ch_opp_cnt}家</span>，有产出渠道 <span class="amount">{ch_out_cnt}家</span>，渠道漏斗前段已经打开。</p>
<p><strong>问题：</strong>总代产出仅 <span class="amount">{fmt_amt(zd_prod_act)}万</span>，完成 <span class="{rate_cls(pv(zd_prod_act,zd_prod_tgt))}">{pct(zd_prod_act,zd_prod_tgt)}</span>；20万+产出渠道仅 <span class="highlight">{ch20}家</span>，且渠道工作中未分类/意图不明占 <span class="{rate_cls(pv(ch_unclear_work, ch_dp_total) if ch_dp_total else 0)}">{ch_unclear_rate}</span>，说明渠道共建还没有稳定沉到客户和项目。</p>
<p><strong>{TEXTS['next_plan']}：</strong>把渠道按“总代/沙盘/已有商机/有产出”四类分层推进：总代抓下单和自产，沙盘抓联合客户梳理，已有商机渠道抓POC、报价和投标节点，有产出渠道抓复制和增购。</p>
</div>
<h3>2.1 渠道核心指标</h3>
<div class="kpi-cards">
<div class="kpi-card">
<div class="label">有效触达开口渠道（总池{ch_open_cnt}家）</div>
<div class="value">{ch_open_visited}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ch_open_visited,TARGETS['channel_open']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ch_open_visited,TARGETS['channel_open'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['channel_open']}家</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">商机渠道</div>
<div class="value">{ch_opp_cnt}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ch_opp_cnt,TARGETS['channel_opportunity']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ch_opp_cnt,TARGETS['channel_opportunity'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['channel_opportunity']}家</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">有产出渠道</div>
<div class="value">{ch_out_cnt}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ch_out_cnt,TARGETS['channel_output']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ch_out_cnt,TARGETS['channel_output'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['channel_output']}家</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">总代产出</div>
<div class="value">{round(zd_prod_act,1)}万</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(zd_prod_act,zd_prod_tgt))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(zd_prod_act,zd_prod_tgt)}</span><span class="progress-total">目标总值：<span class="amount">{fmt_amt(zd_prod_tgt)}万</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">总代自产</div>
<div class="value">{round(zd_self_act,1)}万</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(zd_self_act,zd_self_tgt))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(zd_self_act,zd_self_tgt)}</span><span class="progress-total">目标总值：<span class="amount">{fmt_amt(zd_self_tgt)}万</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">50万+产出渠道</div>
<div class="value">{ch50}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ch50,TARGETS['channel_50w_plus']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ch50,TARGETS['channel_50w_plus'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['channel_50w_plus']}家</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">20万+产出渠道</div>
<div class="value">{ch20}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ch20,TARGETS['channel_20w_plus']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ch20,TARGETS['channel_20w_plus'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['channel_20w_plus']}家</span></span></div>
</div>
</div>
</div>

<h3>2.2 渠道工作量透视</h3>
<div class="chart-container">
<img src="{chart4_b64}" style="width:100%;height:auto;" alt="全部渠道工作量">
</div>
<div class="chart-container">
<img src="{chart5_b64}" style="width:100%;height:auto;" alt="沙盘渠道工作量">
</div>
</div>

<div class="section" id="ka">
<h2>三、KA客户</h2>
<div class="summary-box">
<p><strong>判断：</strong>KA产出客户数 <span class="amount">{ka_out_cnt}家</span>，{'已达到' if ka_out_cnt>=3 else '未达到'}客户数要求；但KA产出金额仅 <span class="amount">{fmt_amt(ka_output)}万</span>，距80万目标差 <span class="highlight">{fmt_amt(ka_output_gap)}万</span>。</p>
<p><strong>问题：</strong>有商机KA客户只有 <span class=”highlight”>{ka_opp_cnt}家</span>，距离{TARGETS['ka_opportunity_customers']}家目标还差 <span class=”highlight”>{max(TARGETS['ka_opportunity_customers']-ka_opp_cnt,0)}家</span>；这说明KA经营的主要矛盾不是”是否见客户”，而是是否形成明确预算、场景和采购路径。</p>
<p><strong>{TEXTS['next_plan']}：</strong>{_TP}有拜访的KA客户逐户补齐“业务场景、网络痛点、预算节点、内部Coach、合作渠道、下一次客户动作”；无商机KA客户必须给出是否继续投入的判断。</p>
</div>
<div class="kpi-cards kpi-cards-3">
<div class="kpi-card">
<div class="label">KA客户产出</div>
<div class="value">{round(ka_output,1)}万</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ka_output,TARGETS['ka_output']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ka_output,TARGETS['ka_output'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['ka_output']}万</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">KA产出客户数</div>
<div class="value">{ka_out_cnt}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ka_out_cnt,TARGETS['ka_output_customers']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ka_out_cnt,TARGETS['ka_output_customers'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['ka_output_customers']}家</span></span></div>
</div>
</div>
<div class="kpi-card">
<div class="label">KA有商机客户</div>
<div class="value">{ka_opp_cnt}家</div>
<div class="progress-wrap">
<div class="progress-bar">
<div class="progress-fill" style="width:{min(100, pv(ka_opp_cnt,TARGETS['ka_opportunity_customers']))}%"></div>
</div>
<div class="progress-meta"><span class="progress-pct">{pct(ka_opp_cnt,TARGETS['ka_opportunity_customers'])}</span><span class="progress-total">目标总值：<span class="amount">{TARGETS['ka_opportunity_customers']}家</span></span></div>
</div>
</div>
</div>

<h3>3.1 {_TP}有拜访的KA客户明细</h3>
"""
if ka_visited:
    html += f"""<table>
<thead>
<tr>
<th>客户名称</th><th>客户等级</th><th>行业</th><th>Q2产出(万)</th><th>Q2商机(万)</th><th>拜访次数</th><th>客户经理</th>
</tr>
</thead>
<tbody>
"""
    for c in ka_visited:
        html += f"""<tr>
<td><strong>{c['客户名称']}</strong></td><td>{c['客户等级']}</td><td>{c['客户行业']}</td><td class="amount">{fv(c.get('当前时间内-客户产出业绩',0))}</td><td class="amount">{fv(c.get('当前时间内-客户商机金额',0))}</td><td class="highlight">{c.get('当前时间内-客户拜访次数',0)}</td><td>{c['客户经理']}</td>
</tr>
"""
    html += f"""</tbody>
</table>
"""
else:
    html += f"""<p style="color:var(--muted);padding:20px 0;text-align:center;">{_TP}无KA客户拜访记录。</p>
"""
html += f"""
<h3>3.2 {_TP}KA客户拜访明细</h3>
"""
if ka_visits_detail:
    html += f"""<table>
<thead>
<tr>
<th>日期</th><th>客户名称</th><th>行业</th><th>工作计划</th><th>工作结果</th><th>销售</th>
</tr>
</thead>
<tbody>
"""
    for d in sorted(ka_visits_detail, key=lambda x:x.get("日报时间",""))[:20]:
        html += f"""<tr>
<td>{d.get('日报时间','')}</td><td>{d.get('拜访对象名称','')}</td><td>{d.get('拜访对象所属行业','')}</td><td>{d.get('工作计划','')[:30]}</td><td>{d.get('工作结果','')[:30]}</td><td>{d.get('创建人名称','')}</td>
</tr>
"""
    html += f"""</tbody>
</table>
"""
else:
    html += f"""<p style="color:var(--muted);padding:20px 0;text-align:center;">{_TP}无KA客户拜访明细。</p>
"""
html += f"""</div>

<div class="section" id="project">
<h2>四、项目管理</h2>
<div class="summary-box">
<p><strong>判断：</strong>Q2保有 <span class="amount">{fmt_amt(q2by_total)}万</span>，但必签+可控+勾选仅 <span class="amount">{fmt_amt(bq_q2)}万</span>，说明项目池足够大，确定性不足。</p>
<p><strong>问题：</strong>≥10万无明显进展项目 <span class="highlight">{len(bad_proj)}</span>个，金额约 <span class="amount">{fmt_amt(bad_proj_amt)}万</span>；超7天未跟进 <span class="highlight">{len(overdue)}</span>个，占 <span class="{rate_cls(pv(len(overdue), len(active_q2)))}">{pct(len(overdue), len(active_q2))}</span>，重点项目包括 {bad_proj_top}。</p>
<p><strong>{TEXTS['next_plan']}：</strong>≥30万项目进入战役化管理，逐项明确流程、决策链、技术认可、合作伙伴、竞争和商务六要素；无明显进展项目必须给出风险消除动作和责任人。</p>
</div>
<h3>4.1 Q2必签+可控+勾选 （Q2累计：{round(bq_q2,1)}万）</h3>

<h3>4.2 {_TP}有明显进展的项目</h3>
"""
if good_proj:
    html += f"""<table>
<thead>
<tr>
<th>项目简称</th><th>客户</th><th>行业</th><th>预签金额(万)</th><th>预签日期</th><th>销售员</th><th>风险状态</th>
</tr>
</thead>
<tbody>
"""
    for p in good_proj[:15]:
        html += f"""<tr>
<td><strong>{p.get('项目简称','')}</strong></td><td>{p['客户名称']}</td><td>{p['大行业名称']}</td><td class="amount">{fv(p['预签金额'])}</td><td>{fmt_date_short(p.get('预签日期'))}</td><td>{p['销售员名称']}</td><td>{p.get('风险状态名称','')}</td>
</tr>
"""
    html += f"""</tbody>
</table>
"""
else:
    html += f"""<p style="color:var(--muted);padding:20px 0;text-align:center;">{_TP}无明显进展项目。</p>
"""
html += f"""
<h3>4.3 {_TP}无明显进展的重点项目（≥10万）</h3>
"""
if bad_proj:
    html += f"""<table>
<thead>
<tr>
<th>项目简称</th><th>客户</th><th>预签金额(万)</th><th>预签日期</th><th>销售员</th><th>风险状态</th><th>综合项目风险</th><th>下一步建议</th>
</tr>
</thead>
<tbody>
"""
    for p in bad_proj[:15]:
        html += f"""<tr>
<td><strong>{p.get('项目简称','')}</strong></td><td>{p['客户名称']}</td><td class="highlight">{fv(p['预签金额'])}</td><td>{fmt_date_short(p.get('预签日期'))}</td><td>{p['销售员名称']}</td><td>{p.get('风险状态名称','')}</td><td style="color:#666;">{str(p.get('综合项目风险',''))[:80]}</td><td style="color:#1e3a8a;">{str(p.get('综合项目下一步建议',''))[:80]}</td>
</tr>
"""
    html += f"""</tbody>
</table>
"""
else:
    html += f"""<p style="color:var(--muted);padding:20px 0;text-align:center;">{_TP}无≥10万无进展项目。</p>
"""
html += f"""
<h3>4.4 项目跟进健康度</h3>
<div class="chart-container">
<img src="{chart7_b64}" style="width:100%;height:auto;" alt="项目健康度柱形图">
</div>
</div>

<div class="section" id="team">
<h2>五、团队（人员维度）</h2>
<div class="summary-box">
<p><strong>判断：</strong>进展较好人员为 {good_people_names}；缺口较大人员为 {slow_people_brief}。人员管理要从“谁做了多少动作”转向“谁的动作能够解释目标缺口”。</p>
<p><strong>问题：</strong>{focus_people_brief}，存在工作量与商机结果脱节；同时渠道日报未分类/意图不明占比 {ch_unclear_rate}，会影响复盘时判断动作质量。</p>
<p><strong>{TEXTS['next_plan']}：</strong>每人{'月会' if IS_MONTHLY else '周会'}提交四张清单：新增商机、重点项目推进、渠道共建、KA客户经营；每条动作必须对应客户/渠道/项目/下一步时间，不能只报拜访数量。</p>
</div>
"""
for p in persons_by_ship_rate:
    rate = pv(p['q2p'], p['tgt'])
    bq_rate = pv(p['bq'], p['tgt'])
    diag = _diagnose_person(p, IS_MONTHLY)

    _pr = pv(p['q2p'], p['tgt'])
    _prc = 'rate-good' if _pr>=30 else 'rate-warn' if _pr>=15 else 'rate-bad'
    _brc = 'rate-good' if bq_rate>=50 else 'rate-warn' if bq_rate>=30 else 'rate-bad'
    _gpc = 'rate-good' if p['gap']<=0 else 'rate-warn' if p['gap']<=30 else 'highlight'

    _ind_s = fmt_count_dist(p['ind'])
    _ch_s = fmt_count_dist(p['ch_cats'])
    html += f"""<div class="person-card">
<h4>{p['nm']}（{p['dept']}）</h4>
<p>Q2发货目标：<span class="amount">{p['tgt']}万</span>，已完成：<span class="amount">{p['q2p']}万</span>（<span class="{_prc}">{pct(p['q2p'],p['tgt'])}</span>）</p>
<p>必签+可控+勾选：<span class="amount">{p['bq']}万</span>，保有率：<span class="{_brc}">{pct(p['bq'],p['tgt'])}</span></p>
<p>Q2缺口：<span class="{_gpc}">{p['gap']}万</span>，Q2保有：<span class="amount">{p['q2by']}万</span></p>
<p>Q2商机新增：<span class="amount">{p['opp_q2']}万</span>，{_LP}商机：<span class="amount">{p['opp_wk']}万</span></p>
<p>{_TP}工作量：<span class="highlight">{p['total']}</span>条（客户{p['cc']}，渠道{p['chc']}）</p>
<p>行业分布：{_ind_s}</p>
<p>渠道工作透视：{_ch_s}</p>
<div class="diag">诊断：{diag}</div>
</div>
"""
html += """</div>
"""

# ========== 月报专属HTML模块 ==========
if IS_MONTHLY:
    # Q2达成预测数据
    team_tgt = sum(p["tgt"] for p in persons)
    team_q2p = sum(p["q2p"] for p in persons)
    team_bq_val = sum(p["bq"] for p in persons)
    team_gap_val = round(team_tgt - team_q2p - team_bq_val, 1)
    team_cover_val = round((team_q2p + team_bq_val) / team_tgt * 100, 1) if team_tgt > 0 else 0

    # 里程碑事件HTML
    ms_html = ""
    ms_items = []
    big_new_h = [p for p in proj_q2 if in_week(p.get("创建时间","")) and fv(p.get("预签金额",0)) >= 20]
    for p in sorted(big_new_h, key=lambda x: -fv(x.get("预签金额",0))):
        ms_items.append(f'<li>🟢 新增大额项目：<strong>{p.get("项目简称","")}</strong>（{p.get("客户名称","")}），预签{fv(p["预签金额"])}万</li>')
    won_h = [p for p in proj_q2 if p.get("项目状态名称") in ("已签约","赢单") and in_week(p.get("预签日期",""))]
    for p in sorted(won_h, key=lambda x: -fv(x.get("预签金额",0))):
        ms_items.append(f'<li>🏆 签约/赢单：<strong>{p.get("项目简称","")}</strong>（{fv(p.get("预签金额",0))}万）</li>')
    lost_h = [p for p in proj_q2 if p.get("项目状态名称") in ("输单","丢单") and in_week(p.get("预签日期",""))]
    for p in sorted(lost_h, key=lambda x: -fv(x.get("预签金额",0))):
        ms_items.append(f'<li>🔴 丢单/输单：<strong>{p.get("项目简称","")}</strong>（{fv(p.get("预签金额",0))}万）</li>')
    if not ms_items:
        ms_items.append('<li>本月暂无重大里程碑事件记录。</li>')
    ms_html = "\n".join(ms_items)

    # 人员达成预测表
    pred_rows = ""
    for p in sorted(persons, key=lambda x: (x["q2p"]+x["bq"])/x["tgt"] if x["tgt"]>0 else 999):
        cover = round((p["q2p"]+p["bq"])/p["tgt"]*100,1) if p["tgt"]>0 else 0
        pred = "🟢 达标" if cover >= 100 else ("🟡 接近" if cover >= 80 else "🔴 风险")
        pred_rows += f'<tr><td>{p["nm"]}</td><td>{p["tgt"]}</td><td>{p["q2p"]}</td><td>{p["bq"]}</td><td>{cover}%</td><td>{pred}</td></tr>\n'

    html += f"""
<div class="section" id="monthly-special">
<h2>六、月度专题分析</h2>

<h3>6.1 周度趋势分析</h3>
<p style="color:#667085;">将本月按周拆分，观察工作量、客户拜访、渠道拜访、新增项目的节奏变化。</p>
<div class="chart-container">
<img src="{chart_week_trend_b64}" style="width:100%;height:auto;" alt="周度趋势柱形图">
</div>

<h3>6.2 月度里程碑事件</h3>
<ul style="line-height:2;">
{ms_html}
</ul>

<h3>6.3 人员月度排行榜</h3>
<div class="chart-container">
<img src="{chart_person_rank_b64}" style="width:100%;height:auto;" alt="人员排行柱形图">
</div>

<h3>6.4 Q2目标达成预测</h3>
<div class="summary-box">
<p>Q2团队目标：<span class="amount">{team_tgt}万</span>，已发货：<span class="amount">{team_q2p}万</span>，必签可控：<span class="amount">{team_bq_val}万</span></p>
<p>已发货+必签可控覆盖率：<span class="{'rate-good' if team_cover_val>=100 else 'rate-warn' if team_cover_val>=80 else 'highlight'}">{team_cover_val}%</span>，剩余缺口：<span class="highlight">{team_gap_val}万</span></p>
</div>
<table>
<thead><tr><th>姓名</th><th>Q2目标</th><th>已发货</th><th>必签可控</th><th>覆盖率</th><th>预测</th></tr></thead>
<tbody>
{pred_rows}
</tbody>
</table>
</div>
"""
else:
    pass  # 周报不添加月度专题

# end marker 必须在 .container 内部，weasyprint 才能通过 anchor 检测到正确高度
html += """
<div id="__end_marker" style="height:1px;font-size:0;line-height:0;"></div>
</div>
</body>
</html>
"""

html_path = os.path.join(OUT_DIR, "report.html")
with open(html_path, "w", encoding="utf-8") as f:
    f.write(html)
print(f"✅ HTML报告已生成：{html_path}")

# ========== 生成PDF报告 ==========
print("=== 生成PDF报告 ===")
pdf_url = ""
try:
    import traceback as _tb
    from weasyprint import HTML, CSS
    pdf_path = os.path.join(OUT_DIR, "report.pdf")
    try:
        with open(pdf_path, 'ab') as _test: pass
    except PermissionError:
        pdf_path = os.path.join(OUT_DIR, "report_备用.pdf")
        print(f"  原PDF被占用，使用备用路径：{pdf_path}")

    # 单页长 PDF 生成策略：
    # 1. HTML 末尾已注入 <div id="__end_marker">，作为内容底部标记
    # 2. 先用大高度渲染，获取标记位置确定实际内容高度
    # 3. 用精确高度重新渲染，消除底部空白
    # 宽度 = container max-width(1180) + 左右 padding(24*2) = 1228
    PAGE_WIDTH = 1228
    PROBE_HEIGHT = 50000
    PADDING_BOTTOM = 60

    # Step 1: 探测渲染
    probe_css = CSS(string=f'@page {{ size: {PAGE_WIDTH}px {PROBE_HEIGHT}px; margin: 0; }}')
    html_doc = HTML(filename=html_path)
    doc = html_doc.render(stylesheets=[probe_css])

    content_bottom = 0

    # 方法1: 通过 page.anchors 获取 __end_marker 位置（公开 API）
    for page in doc.pages:
        anchors = getattr(page, 'anchors', {}) or {}
        marker = anchors.get('__end_marker')
        if marker:
            print(f"  [debug] __end_marker anchor = {marker}")
            # anchors 格式可能是 (x1, y1, x2, y2) 或 (x, y) 或其他
            if isinstance(marker, (list, tuple)):
                if len(marker) == 4:
                    content_bottom = max(content_bottom, marker[3])  # y2
                elif len(marker) == 2:
                    content_bottom = max(content_bottom, marker[1])  # y
                else:
                    content_bottom = max(content_bottom, marker[-1])  # 取最后一个值
            elif isinstance(marker, (int, float)):
                content_bottom = max(content_bottom, marker)

    # 方法2: 兜底 — 遍历 box tree 获取最大 y+h
    if content_bottom < 500:
        print(f"  [debug] anchors 方式未获取到有效高度，尝试 box tree 遍历")
        for page in doc.pages:
            page_box = getattr(page, '_page_box', None)
            if not page_box:
                continue
            stack = [page_box]
            while stack:
                box = stack.pop()
                y = getattr(box, 'position_y', 0) or 0
                h = getattr(box, 'height', 0) or 0
                bottom = y + h
                if bottom > content_bottom and bottom < PROBE_HEIGHT:
                    content_bottom = bottom
                children = getattr(box, 'children', None)
                if children:
                    try:
                        stack.extend(children)
                    except TypeError:
                        pass

    # 方法3: 最终兜底 — 根据 HTML 文件大小动态估算高度
    if content_bottom < 500:
        html_size_kb = os.path.getsize(html_path) / 1024
        # 经验公式：每 KB HTML 约对应 15px 渲染高度，基础高度 5000px
        estimated = max(15000, int(5000 + html_size_kb * 15))
        print(f"  ⚠️ 内容高度检测失败，根据HTML大小({html_size_kb:.0f}KB)估算为 {estimated}px")
        content_bottom = estimated

    final_height = int(content_bottom + PADDING_BOTTOM)
    print(f"  内容高度: {content_bottom:.0f}px → PDF高度: {final_height}px")

    # Step 2: 用精确高度重新渲染 — 用 render() + write_pdf() 避免额外渲染
    final_css = CSS(string=f'@page {{ size: {PAGE_WIDTH}px {final_height}px; margin: 0; }}')
    final_doc = html_doc.render(stylesheets=[final_css])
    final_doc.write_pdf(pdf_path)

    pdf_size_kb = os.path.getsize(pdf_path) / 1024
    print(f"✅ PDF报告已生成：{pdf_path} ({PAGE_WIDTH}px × {final_height}px, {pdf_size_kb:.1f} KB)")

    # Step 3: 上传 PDF 到 OSS
    try:
        from oss_upload import upload_one
        print(f"=== 上传PDF到OSS ===")
        result = upload_one(pdf_path, folder_root="sales-report")
        pdf_url = result["url"]
        print(f"✅ PDF已上传：{pdf_url}")
    except Exception as ue:
        pdf_url = ""
        print(f"⚠️ PDF上传失败：{ue}")
        _tb.print_exc()

except ImportError as e:
    import traceback as _tb
    _tb.print_exc()
    print(f"❌ 未安装 weasyprint，无法生成 PDF。请先执行: pip install weasyprint")
    print(f"   HTML 报告已生成，可在浏览器中打开：{html_path}")
except Exception as e:
    import traceback as _tb
    _tb.print_exc()
    try:
        err_log = os.path.join(OUT_DIR, "pdf_error.log")
        with open(err_log, "w", encoding="utf-8") as _ef:
            _tb.print_exc(file=_ef)
        print(f"❌ PDF生成失败：{e}（详见 {err_log}）")
    except Exception:
        print(f"❌ PDF生成失败：{e}")

# ========== 完成摘要 ==========
print("")
print("=" * 50)
print(f"✅ 报告生成完成：{REGION} {TEXTS['report_title']}")
# 检查 PDF 本地文件是否存在
_pdf_file = os.path.join(OUT_DIR, "report.pdf")
if not os.path.exists(_pdf_file):
    _pdf_file = os.path.join(OUT_DIR, "report_备用.pdf")
_pdf_ok = os.path.exists(_pdf_file) and os.path.getsize(_pdf_file) > 0
if _pdf_ok:
    print(f"PDF_FILE={_pdf_file} ({os.path.getsize(_pdf_file)/1024:.0f}KB)")
else:
    print("PDF_FILE=FAILED")
if pdf_url:
    print(f"PDF_URL={pdf_url}")
else:
    print("PDF_URL=FAILED")
print("=" * 50)
