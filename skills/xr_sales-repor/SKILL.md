---
name: sales-report
description: |
  区域销售周报/月报自动生成与数据问答技能。当用户提到以下内容时触发：生成周报、月报、主线分析、销售报告、工作主线、区域报告、四川区/深圳/华南/西北等区域名称配合报告需求、Q1/Q2/Q3/Q4季度报告、商机分析、渠道分析、KA客户分析、项目管理分析、人员执行分析、发货业绩、缺口分析。也适用于用户询问已有报告中的数据（如"商机完成了多少"、"渠道产出情况"、"某某人的业绩"等）。即使用户没有明确说"生成报告"，只要涉及区域销售数据查询、分析、汇总、建议，都应使用此技能。
metadata:
  builtin_skill_version: "1.0"
  copaw:
    emoji: "📊"
---

# 区域销售周报/月报生成与数据问答

本技能服务于区域销售管理场景，包含两个核心功能：
1. **报告生成**：从API获取配置和数据，运行分析脚本，生成完整的周报/月报
2. **数据问答**：基于已生成的报告数据，回答用户关于销售数据的各类问题

---

## ⚠️ 首次执行必读（防踩坑）

**本节是 Agent 执行本技能前必须完成的前置步骤，跳过会导致路径错误、依赖缺失等问题。**

### Step 0.1：定位技能根目录（BASE_DIR）

本技能的所有脚本和路径都相对于技能根目录。**必须先定位到正确目录，再执行任何操作。**

```bash
# 方法1：从 SKILL.md 所在路径推导（推荐）
# 如果你正在读这个文件，那么 SKILL.md 所在目录就是 BASE_DIR
SKILL_DIR=$(dirname "$(realpath "$0")")  # 或者用你读到此文件的绝对路径的目录部分

# 方法2：从工作区根目录查找
find /workspace -name "SKILL.md" -path "*/xr_sales-repor/*" 2>/dev/null

# 方法3：直接 ls 确认（别猜路径，先看）
ls /workspace/skills/xr_sales-repor/SKILL.md 2>/dev/null || \
ls /workspace/xr_sales-repor/SKILL.md 2>/dev/null || \
find /workspace -maxdepth 3 -name "gen_report.py" 2>/dev/null
```

**找到后，后续所有命令都在 BASE_DIR 下执行：**
```bash
cd <BASE_DIR>   # 例如: cd /workspace/skills/xr_sales-repor
```

### Step 0.2：环境自检与自动安装

**Agent 执行策略**：首次执行本技能时，必须先运行环境检查，缺失依赖时自动安装并告知用户。

```bash
# 检查 Python 版本（需要 3.8+）
python3 --version || python --version

# 依赖检查脚本（Agent 应执行此段）
python3 << 'EOF'
import sys
missing = []

# 检查 openpyxl
try:
    import openpyxl
    print("✅ openpyxl 已安装")
except ImportError:
    missing.append("openpyxl")
    print("❌ 缺少 openpyxl")

# 检查 matplotlib
try:
    import matplotlib
    print("✅ matplotlib 已安装")
except ImportError:
    missing.append("matplotlib")
    print("❌ 缺少 matplotlib")

# 检查 weasyprint
try:
    from weasyprint import HTML
    print("✅ weasyprint 已安装")
except ImportError:
    missing.append("weasyprint")
    print("❌ 缺少 weasyprint")

if missing:
    print(f"\n需要安装: {', '.join(missing)}")
    sys.exit(1)
else:
    print("\n✅ 所有依赖已就绪")
    sys.exit(0)
EOF
```

**如果检查失败（exit code 1），Agent 应执行以下安装流程：**

```bash
# 1. 安装 Python 包
echo "正在安装必需的 Python 包..."
pip install openpyxl matplotlib weasyprint

# 2. 验证安装
python3 -c "import openpyxl; import matplotlib; from weasyprint import HTML; print('✅ 依赖安装成功')"
```

**安装完成后，Agent 应向用户输出：**

```
📦 首次使用检测到缺失依赖，已自动安装以下包：
- openpyxl（Excel 读写）
- matplotlib（图表生成）
- weasyprint（PDF 生成）

✅ 环境配置完成，可以开始生成报告。
```

**API 连通性检查（可选，建议执行）：**

```bash
# 测试 API 是否可达
curl -s --max-time 5 "http://200.200.0.76/sd/index.php/api/agent/getReportInfo?quarter=Q2&region=%E5%9B%9B%E5%B7%9D%E5%8C%BA" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    if data.get('code') == 0:
        print('✅ API 连接正常')
        sys.exit(0)
    else:
        print(f'⚠️  API 返回异常: {data}')
        sys.exit(1)
except:
    print('❌ API 无法访问或返回非 JSON')
    sys.exit(1)
"
```

如果 API 检查失败，提示用户检查网络或 VPN 连接。

### Step 0.3：快速验证（一条命令跑通全流程）

环境就绪后，用以下命令验证端到端流程：

```bash
cd <BASE_DIR>

# 1. 获取配置（自动写入 configs/ 目录）
python scripts/fetch_config.py --region 四川区 --quarter Q2 --type monthly --start 2026-04-01 --end 2026-04-30

# 2. 查看生成的配置文件路径
ls configs/

# 3. 用配置文件生成报告（注意：传 configs/ 下的相对路径）
python scripts/gen_report.py configs/<上一步生成的文件名>.json

# 4. 查看输出
ls output/
```

### 常见踩坑与解决

| 问题 | 原因 | 解决 |
|------|------|------|
| `No such file or directory` | 路径拼错，没先 `ls` 确认 | **先 `ls` 再操作**，别猜目录结构 |
| `ModuleNotFoundError: openpyxl` | 首次执行未装依赖 | `pip install openpyxl matplotlib weasyprint` |
| `fetch_config.py` 返回 404 | API 端点名写错 | 正确端点是 `getReportInfo`（不是 `getReportConfig`） |
| 配置文件找不到 | 配置在 `configs/` 子目录，不在根目录 | `gen_report.py configs/config_xxx.json`（带 `configs/` 前缀） |
| PDF 生成失败 | weasyprint 未安装或缺系统依赖 | `pip install weasyprint` + 容器里装 `libpango` 等 |
| 脚本无输出或报错 | 没 `cd` 到 BASE_DIR | 所有命令都在技能根目录下执行 |
| `gen_report.py` 不带参数报错 | 必须传配置文件路径 | `python scripts/gen_report.py configs/<文件名>.json` |
| 图表中文显示方块 | 容器缺中文字体 | 安装字体包：`apt install fonts-wqy-microhei` 或 `fonts-noto-cjk` |

---

## 项目结构

```
xr_sales-repor/                   ← 技能根目录（BASE_DIR）
├── SKILL.md                      ← 本文件
├── scripts/
│   ├── gen_report.py             ← 核心报告生成脚本
│   ├── fetch_config.py           ← API配置获取
│   └── find_latest_report.py     ← 报告目录查找
├── references/
│   └── data_dictionary.md        ← 数据字典与口径说明
├── configs/                      ← 配置文件目录（自动生成）
│   └── config_*.json             ← 带时间戳的配置文件
└── output/                       ← 报告输出目录
    └── 工作主线分析-{区域}-{开始}-{结束}-{时间戳}/
        ├── data/
        │   ├── raw/              ← 9个原始API数据JSON
        │   ├── summary/          ← 6个汇总分析JSON
        │   └── config.json       ← 本次运行配置
        ├── report.xlsx           ← Excel报告
        ├── report.md             ← Markdown报告
        ├── report.html           ← HTML报告（含图表）
        └── report.pdf            ← PDF报告
```

**路径约定**：本技能中所有路径均相对于技能根目录（BASE_DIR）。通过 `scripts/gen_report.py` 中的 `BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))` 自动定位。

---

## 功能一：报告生成

### 触发条件

用户表达了生成报告的意图，例如：
- "帮我生成四川区的周报"
- "出一份深圳Q2的月度主线分析"
- "华南区上周的工作主线分析"
- "西北区4月份的月报"

### 执行流程

#### Step 1：从用户对话中提取参数

需要确认以下信息，缺少的主动询问用户：

| 参数 | 说明 | 来源 | 示例 |
|------|------|------|------|
| region | 区域名称 | 用户对话 | 四川、深圳、华南、西北 |
| quarter | 季度 | 用户对话 | Q1、Q2、Q3、Q4 |
| report_type | 报告类型 | 用户确认 | weekly（周报）/ monthly（月报） |
| report_week_start | 周期开始日期 | 用户确认 | 2026-04-20 |
| report_week_end | 周期结束日期 | 用户确认 | 2026-04-26 |

**日期推算规则**：
- 用户说"上周"→ 计算上周一到上周日
- 用户说"这周"→ 计算本周一到本周日
- 用户说"4月"或"4月份"→ start=当年04-01，end=当年04-30，类型自动设为 monthly
- 用户说"第17周"→ 计算该ISO周的周一到周日

#### Step 2：调用API获取区域配置

运行辅助脚本获取配置：

```bash
python scripts/fetch_config.py --region {region} --quarter {quarter}
```

**API端点**：`{api_base}/getReportInfo?quarter={quarter}&region={region}`

**成功返回**（code=0）：
```json
{
  "code": 0,
  "msg": "OK",
  "data": {
    "region": "四川区",
    "quarter": "Q2",
    "year": "2026",
    "quarter_start": "2026-04-01",
    "quarter_end": "2026-06-30",
    "api_base": "http://200.200.0.76/sd/index.php/api/agent",
    "targets": {
      "opportunity_total": 6000,
      "opportunity_medical": 1000,
      "opportunity_education": 600,
      "opportunity_ka": 300,
      "channel_open": 200,
      "channel_opportunity": 60,
      "channel_output": 15,
      "channel_distributor_output": 240,
      "channel_distributor_self": 72,
      "channel_50w_plus": 4,
      "channel_20w_plus": 10,
      "ka_output": 80,
      "ka_output_customers": 3,
      "ka_opportunity_customers": 8
    }
  }
}
```

如果API调用失败，提示用户检查网络连接或API服务状态。

#### Step 3：组装配置JSON并写入文件

将API返回的 `data` 字段与用户确认的参数合并：

```json
{
  "report_type": "{weekly 或 monthly — 用户确认}",
  "region": "{data.region}",
  "quarter": "{data.quarter}",
  "year": "{int(data.year) — 注意转为整数}",
  "quarter_start": "{data.quarter_start}",
  "quarter_end": "{data.quarter_end}",
  "report_week_start": "{用户确认的开始日期}",
  "report_week_end": "{用户确认的结束日期}",
  "api_base": "{data.api_base}",
  "targets": "{data.targets — 完整复制}"
}
```

也可以用一条命令完成 Step 2 + Step 3：

```bash
python scripts/fetch_config.py \
  --region {region} --quarter {quarter} \
  --type {weekly|monthly} \
  --start {YYYY-MM-DD} --end {YYYY-MM-DD}
```

**配置文件自动生成规则**：
- 默认写入 `configs/` 目录（自动创建）
- 文件名格式：`config_{区域}{季度}_{类型}_{开始日期}_{结束日期}_{时间戳}.json`
- 示例：`config_四川区Q2_monthly_20260401_20260430_20260503_2230.json`
- 如需自定义路径，使用 `--output` 参数

#### Step 4：运行报告生成脚本

```bash
cd {BASE_DIR} && python scripts/gen_report.py configs/config_{配置文件名}.json
```

脚本执行过程：
1. 调用9个API端点获取数据（商机、渠道、客户、项目、日报、业绩）
2. 写入Excel（18个Sheet）
3. 存储原始JSON（data/raw/ 9个文件）
4. 计算50+个KPI指标
5. 生成汇总JSON（data/summary/ 6个文件）
6. 生成Markdown报告
7. 生成HTML报告（含matplotlib图表，base64内嵌）
8. 生成PDF报告（weasyprint渲染）

超时设置建议 300 秒，脚本需要调用多个API并渲染PDF。

#### Step 5：输出结果给用户

脚本成功完成后，按以下顺序输出三项内容：

**输出1 — 主线工作洞察表格**

读取生成的 `report.md`，提取 `## 主线工作洞察：目标 → 过程 → 结果` 到下一个 `##` 之间的完整内容（包含引言和5行表格），原样输出。

表格包含5个阶段，每个阶段有3列：

| 主线 | 数据证据 | 实际问题 | 下一步计划 |
|------|----------|----------|------------|
| 目标牵引 | 商机完成情况 | 目标行业差距 | 行业倒排计划 |
| 渠道共建 | 渠道触达转化 | 总代/高产出差距 | 分层作战策略 |
| 客户经营 | KA产出和商机 | 拜访转化不足 | 客户作战卡 |
| 项目转化 | 保有和进展 | 无进展/超期项目 | 红黄绿清单 |
| 人员执行 | 人员进展对比 | 动作结果脱节 | 转化证据汇报 |

**输出2 — PDF报告路径**

```
报告已生成：{BASE_DIR}/output/{输出目录名}/report.pdf
```

同时告知其他格式的位置（Excel、HTML、Markdown 在同一目录下）。

**输出3 — 引导提示**

```
我已经获取了您当前季度的完整数据并生成了分析报告。您可以继续问我任何关于这份报告的问题，比如：
- 某个人的业绩和缺口情况
- 各行业商机完成进度
- 渠道产出排名
- 项目风险分析
- 下一步工作建议
```

---

## 功能二：数据问答

### 触发条件

用户询问销售相关数据但不是要求生成报告，例如：
- "商机完成了多少？"
- "张三的业绩怎么样？"
- "渠道产出TOP10是哪些？"
- "有哪些项目超过7天没跟进？"
- "给我一些改进建议"
- "帮我汇总一下本周的情况"

### 执行流程

#### Step 1：查找已有报告

运行辅助脚本查找报告：

```bash
python scripts/find_latest_report.py --region {区域} --latest
```

或者不指定区域，查找所有报告：

```bash
python scripts/find_latest_report.py
```

脚本会扫描 `output/` 目录，按时间戳降序返回报告列表。

报告目录命名格式：`工作主线分析-{区域}-{YYYYMMDD}-{YYYYMMDD}-{MMDD_HHMM}`
- 日期跨度 ≤ 7天 → 周报
- 日期跨度 > 7天 → 月报

#### Step 2A：找到报告 — 读取数据回答

根据问题类型，读取对应的数据文件：

| 问题类型 | 优先读取文件 | 路径 |
|----------|-------------|------|
| KPI总览、完成率、缺口 | kpi_overview.json | data/summary/kpi_overview.json |
| 商机（行业、产品线、TOP10） | opportunity.json | data/summary/opportunity.json |
| 渠道（开口、产出、排名） | channel.json | data/summary/channel.json |
| KA客户（产出、拜访） | ka_customer.json | data/summary/ka_customer.json |
| 项目（进展、风险、健康度） | project.json | data/summary/project.json |
| 人员（业绩、排名、诊断） | personnel.json | data/summary/personnel.json |
| 综合分析、建议、洞察 | report.md | report.md（读取对应章节） |
| 原始明细数据 | report.xlsx | report.xlsx（通过openpyxl读取） |

**回答原则**：
- 先给结论，再给数据支撑
- 用表格展示对比数据（目标 vs 完成 vs 完成率）
- 涉及多人时用排名展示
- 数据异常（完成率过低、缺口过大）主动提醒
- 问建议时结合数据给出具体可操作的建议，不泛泛而谈

#### Step 2B：未找到报告 — 引导用户生成

按以下流程处理：

1. 告知用户：
```
当前目录下没有找到对应的分析数据，我需要先进行数据获取。
```

2. 确认数据范围：
```
请确认您需要哪个区域、哪一周或哪个月的数据？
例如：四川区上周 / 深圳区4月份
```

3. 用户确认后，执行功能一的完整报告生成流程

4. 生成完成后告知用户：
```
我现在已经有对应的全部数据和报告了，您需要我进行哪些维度的数据分析和确认？
```

---

## 数据字典速查

详细的字段说明和口径定义见 [references/data_dictionary.md](references/data_dictionary.md)。以下是核心概念速查：

### 五大分析维度

| 维度 | 核心KPI | 数据来源API |
|------|---------|------------|
| 商机新增 | Q2目标/累计/完成率、行业分布、产品线 | getObjcetMoneyInfo |
| 渠道工作 | 开口/商机/产出渠道数、总代产出 | getCrmSalesChannelList + getPerformanceInfo |
| KA客户 | 产出金额、产出客户数、有商机客户数 | getCrmCustomerlList + getDayPlanInfo |
| 项目管理 | Q2保有、必签可控、进展、健康度 | getCrmObjectInfo |
| 人员执行 | 发货业绩、缺口、工作量、诊断 | getPerformanceInfo + 各维度聚合 |

### 关键口径

- **开口渠道**：`是否开口渠道 == "是"` 的渠道
- **沙盘渠道**：`是否沙盘渠道 == "是"` 的渠道
- **总代**：`渠道关系名称 == "总代"` 的渠道
- **必签+可控+勾选**：预签日期在Q2 + 项目状态为"跟单中" + 风险状态含"必签/95%/可控/80%"或季度保有=1
- **缺口**：Q2目标 - Q2已发货 - 必签可控金额
- **有明显进展**：项目周进展字段非空且不含"无"
- **超期未跟进**：未跟进天数 > 7天

### 金额单位

所有金额统一为**万元**，保留1位小数。API原始数据中部分字段单位为元，脚本中已做 `/10000` 转换。

---

## 环境依赖

```
Python 3.8+
openpyxl          # Excel读写
matplotlib        # 图表生成（静态 PNG，base64 内嵌 HTML）
weasyprint        # PDF渲染（纯 Python，无需浏览器）
```

首次部署到服务器时：
```bash
pip install openpyxl matplotlib weasyprint
# 如果容器中缺中文字体：
# apt install -y fonts-wqy-microhei  # 或 fonts-noto-cjk
```

---

## 常见问答场景参考

### 场景1：用户问"商机情况怎么样"
→ 读取 `kpi_overview.json` 的 `opportunity` 部分
→ 输出：Q2目标6000万、累计完成{actual}万、完成率{rate}、缺口{gap}万
→ 补充各行业完成情况（医疗、高教重点标注）

### 场景2：用户问"张三业绩如何"
→ 读取 `personnel.json`，在 `persons` 数组中找 `name == "张三"` 的记录
→ 输出：目标{tgt}万、已发货{q2_shipped}万、必签可控{bq}万、缺口{gap}万
→ 补充工作量和行业分布

### 场景3：用户问"有什么风险项目"
→ 读取 `project.json` 的 `bad_projects` 数组
→ 输出：无进展项目列表（名称、金额、销售、未跟进天数）
→ 汇总：共{count}个，金额{amount}万

### 场景4：用户问"下周应该重点做什么"
→ 读取 `report.md` 中各维度的"复盘与建议"段落
→ 综合输出：按优先级排列的行动建议清单

### 场景5：用户问"渠道产出排名"
→ 读取 `channel.json` 的 `top_output_channels` 数组
→ 用表格展示：排名、渠道名、总产出、自产
