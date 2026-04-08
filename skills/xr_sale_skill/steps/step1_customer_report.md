# 客户识别、内部查询与基础战报

## Step 1：识别客户并核实全称

1. 从用户问题中提取客户名称。
2. 若是简称、俗称或可能有重名，必须先联网核实工商认证全称。
3. 后续外部检索与内部接口都统一使用工商认证全称。

## Step 2：查询内部接口

`GET http://200.200.0.76/sd/index.php/api/api/openUserInfo?customerName={{工商认证名称}}`

### 请求头（必填）

- **`Authorization`**：**每次调用本接口前**从**工作区根目录** `.dc_platform_authorization` **重新读取**整文件内容并 `strip()`，作为本次请求头的值（通常为 `Bearer <jwt>`）。详见 [SKILL.md](../SKILL.md)「内部 HTTP 鉴权」。

执行要求：

- 对 `customerName` 做 URL 编码。
- 超时时间设为 60 秒。
- **必须**携带请求头 `Authorization`（取值见上文）。
- 建议优先用 `curl` 调用。

**curl 示例**（在**工作区根**执行）：

```bash
# 每次请求前重新读取授权文件（勿复用旧 AUTH）
# Bash：AUTH=$(cat .dc_platform_authorization)
# PowerShell：$AUTH = (Get-Content .dc_platform_authorization -Raw).Trim()
curl -g --max-time 60 -H "Authorization: $AUTH" \
  "http://200.200.0.76/sd/index.php/api/api/openUserInfo?customerName=..."
```

### 提炼字段

- `xr_order.orderMoney`、`xr_order.orderEndTime`、`xr_order.orderEndChannel`、`xr_order.orderEndSale`
- `xr_crm.accountManager`
- `sxf_order.orderMoneyLevel`、`sxf_order.orderEndTime`、`sxf_order.orderEndChannel`
- `sxf_order.crmProjectEndTime`、`sxf_order.crmProjectEndSale`、`sxf_order.orderEndSale`
- `CustomerClueInfo` 是否存在、数量、典型条目
- `CustomerProjectRecord` 是否存在、数量、典型条目

### 归属销售口径

- 客户归属优先看 `xr_crm.accountManager`
- 信锐最近成交销售看 `xr_order.orderEndSale`
- 深信服最近项目销售看 `sxf_order.crmProjectEndSale`
- 深信服最近成交销售看 `sxf_order.orderEndSale`

## ⚠️ 基础战报输出格式（严格执行，禁止自行修改）

第一次回复不要直接输出长篇分析，必须先给「客户基础战报」。

### 版式原则（必须遵守）

- **禁止**使用「维度 | 内容」单列表格承载整份战报（可读性差）。
- **必须**使用下方固定结构：`## 客户基础战报` 为总标题，其下按顺序使用 **三级标题 `###` 分块**；每块内用 **无序列表**，且 **每个列表项只写一条字段**（字段名加粗，后接冒号与内容）。
- 某字段无数据时，值写 **「暂无」**，不得留空也不得臆造。
- **线索 ≥2 条** 或 **需展示的典型项目 ≥2 个** 时，在对应分块内用 **嵌套无序列表**，每条线索/项目单独一行，避免挤在同一段。
- 列表项正文如需多句说明，**优先拆成多条列表项**（同一 `###` 下），仍避免单条过长无换行。

### 固定输出结构（标题名、分块顺序不可改）

```markdown
## 客户基础战报

### 客户身份
- **标准名称**：
- **行业与规模**：

### 信锐最近成交
- **订单金额**：
- **成交时间**：
- **成交渠道**：
- **成交销售**：

### 深信服最近协同
- **订单金额或档位**：（接口为具体金额写金额，仅为档位则写档位，如「低」）
- **最近订单成交时间**：
- **成交渠道**：
- **最近 CRM 项目更新时间**：（`crmProjectEndTime`，无则写暂无）
- **项目销售**：（`crmProjectEndSale`）
- **最近订单成交销售**：（`orderEndSale`，与上一行区分）

### 当前归属销售
- **客户归属**：（`xr_crm.accountManager`）
- **信锐最近成交销售**：
- **深信服最近项目销售**：

### 当前线索
- **待处理线索数量**：
- **条目摘要**：
  - （每条一行：线索名称 · 线索类型 · SXF 触达与 SXF 触达渠道若有则必须写出）

### 当前项目
- **活跃项目数量**：
- **活跃项目摘要**：（无活跃项目时写「暂无」；有则嵌套列表逐条：项目简称 · 项目状态 · 渠道名称）
- **典型历史记录**：（仅当无活跃项目或用户需感知历史时简要列出 2～5 条：名称 · 状态；过多则只列最近若干条并注明「其余略」）

### 建议下一步分析方向
- （1～3 条，短句，可含：线索验证 / 历史项目复盘 / 全维度 / 渠道协同等）
```

回复完基础战报后，再进入追问（追问顺序见 SKILL.md）。

## Step 2.1：活跃线索与活跃项目识别

在进入模式确认前，先识别"当前可分析对象"：

- `CustomerClueInfo`：默认都视为**待处理线索**，可直接进入线索分析范围。
- `CustomerProjectRecord`：需根据 `项目状态` 判断是否属于**活跃项目**。

项目状态判断规则：

- 若 `项目状态` 包含 `已签约`、`已丢单`、`关闭`、`暂停`、`取消`、`终止`，默认不归入活跃项目。
- 若 `项目状态` 未出现上述结束信号，默认归入活跃项目。
- 若 `项目状态` 为空或含义不清，归入"状态待确认项目"，不要直接当作高优先级活跃项目。

追问时的口径：

- 线索侧：基于全部 `CustomerClueInfo` 追问。
- 项目侧：仅基于判定后的活跃项目追问；若只有历史项目而无活跃项目，应明确说明"当前未识别到跟进中的项目，仅有历史项目记录"。

## 数组裁剪规则

（在 Step 2 `openUserInfo` 返回含大数组时执行。）若接口返回 `CustomerVisitRecord`、`CustomerProjectRecord`、`CustomerClueInfo`、`CustomerContactInfo`、`CustomerOrderInfo`，必须先裁剪和摘要，再进入推理。不要把全量原始数组直接带入上下文。

| 数组 | 裁剪规则 | 上限 |
|------|------|------|
| `CustomerVisitRecord` | 优先保留 `拜访结果` 非空的记录，再按顺序补足最近记录 | 100 |
| `CustomerProjectRecord` | 优先保留最近项目；**额外保留 `丢单原因` 或 `项目风险点及下一步工作计划` 非空的所有记录（最多额外50条）** | 100 + 50 |
| `CustomerClueInfo` | 优先保留最近线索；`线索说明` 非空的优先；**含 `SXF触达渠道` 的线索必须优先保留** | 100 |
| `CustomerContactInfo` | 保留最近更新联系人 | 100 |
| `CustomerOrderInfo` | 保留最近订单，保留产品线、型号、数量、关联渠道、下游渠道、最终客户、行业等字段 | 100 |

硬性要求：

- 报告与推理只使用裁剪后的摘要，不要原样带入全量数组。
- 项目分析时，项目渠道必须保留。
- 线索分析时，`SXF触达` 与 `SXF触达渠道` 必须保留。
- 下单明细分析时，必须保留渠道、产品线、行业和时间字段。

如果任一数组超过 100 条，可调用 `scripts/export_crm_arrays_to_excel.py` 导出全量数据。
