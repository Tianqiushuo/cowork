# Step 0：项目查询

当用户询问"分析XX项目""XX项目分析"等问题时执行本步骤。

## 接口

`GET http://200.200.0.76/sd/index.php/api/api/getAgentProjectInfoName`

### 请求头（必填）

- **`Authorization`**：**每次调用本接口前**从**工作区根目录** `.dc_platform_authorization` **重新读取**整文件内容并 `strip()`，作为本次请求头的值（通常为 `Bearer <jwt>`）；不得沿用上一轮或其他接口已读入的缓存。详见 [SKILL.md](../SKILL.md)「内部 HTTP 鉴权」。
- **`Content-Type`**：`application/json`（**必填**；虽为 GET 请求，但请求体为 JSON）。

### 请求体（JSON）

服务端按 **JSON 对象**接收参数。

**请求体字段**：

- **`objectName`**：项目名称或客户名称（模糊搜索），字符串，**必填**。
- **`projectId`**：项目ID（精确查询），字符串，**可选**。当需要精确查询某个项目时传入。

### 调用要求

- 使用 `curl`（或等价 HTTP 客户端）调用，超时时间 60 秒
- **必须**携带请求头 `Authorization`（取值见上文）与 **`Content-Type: application/json`**；**发请求前再次读取**授权文件，与 [SKILL.md](../SKILL.md) 要求一致
- 请求体为 UTF-8 JSON，中文直接写在 JSON 字符串中即可，**无需**再做 URL 编码

**curl 示例**（在**工作区根**执行；**每次执行前**重新取 `AUTH`，勿将完整令牌写入聊天）：

按项目名称模糊查询：

```bash
# Bash：AUTH=$(cat .dc_platform_authorization | tr -d '\r\n')
curl --location --request GET --max-time 60 \
  -H "Authorization: $AUTH" \
  -H "Content-Type: application/json" \
  --data-raw '{"objectName":"信锐办事处"}' \
  "http://200.200.0.76/sd/index.php/api/api/getAgentProjectInfoName"
```

按项目ID精确查询：

```bash
curl --location --request GET --max-time 60 \
  -H "Authorization: $AUTH" \
  -H "Content-Type: application/json" \
  --data-raw '{"objectName":"信锐办事处","projectId":"P512241"}' \
  "http://200.200.0.76/sd/index.php/api/api/getAgentProjectInfoName"
```

PowerShell 可用 `curl.exe` 与上述相同；或用 `Invoke-RestMethod -Method Get -Uri '...' -Headers @{ Authorization = $AUTH } -ContentType 'application/json' -Body '{"objectName":"信锐办事处"}'`（`$AUTH` 为 `(Get-Content .dc_platform_authorization -Raw).Trim()`）。

### 成功响应结构

与接口 JSON 一致，顶层字段：

| 字段 | 说明 |
| --- | --- |
| `code` | 0 表示成功（以实际接口约定为准） |
| `msg` | 提示信息，如 `OK` |
| `data` | 项目对象数组 |

### 成功响应 `data[]` 字段（每条项目）

与接口 JSON 一致，展示时按需取用（`null` 或空展示为「暂无」）：

| 字段 | 说明 |
| --- | --- |
| `项目ID` | 项目唯一标识，如 P512241 |
| `项目名称` | 完整项目名称 |
| `项目简称` | 项目简称 |
| `渠道名称` | 项目关联渠道 |
| `客户名称` | 项目所属客户（用于后续调用 openUserInfo） |
| `小行业` | 客户所属行业 |
| `创建日期` | 项目创建时间 |
| `预签日期` | 预计签约日期 |
| `预签金额` | 预计签约金额（单位：万元） |
| `跟进人` | 项目跟进销售 |
| `项目状态` | 如 跟单中、待验证、已签约等 |
| `风险状态` | 如 可控(80%)、高风险(50%)等 |
| `项目进展` | 项目最新进展说明 |

## ⚠️ 输出格式（严格执行，禁止自行修改）

### 1）返回结果判断

- **0 条**：提示未找到匹配项目，建议使用客户名称查询或检查项目名称
- **1 条**：直接展示项目信息，进入项目分析流程
- **2 条及以上**：先输出一览表，让用户选择

### 2）单条项目展示

```markdown
已找到项目：

- **项目名称**：<项目名称>
- **项目简称**：<项目简称>
- **客户名称**：<客户名称>
- **渠道名称**：<渠道名称>
- **行业**：<小行业>
- **预签日期**：<预签日期>
- **预签金额**：<预签金额>万
- **项目状态**：<项目状态>
- **风险状态**：<风险状态>
- **跟进人**：<跟进人>

正在为您进行深度项目分析...
```

### 3）多条项目一览表（固定 8 列）

表头与顺序不可改：

| 序号 | 项目简称 | 客户名称 | 渠道名称 | 预签日期 | 预签金额 | 项目状态 | 风险状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |

- **项目简称**：用 `项目简称`；过长可缩略为前若干字 + 「…」
- **客户名称**：用 `客户名称`；过长可缩略
- **预签金额**：数字 + 「万」

表格后提示：

```markdown
请告诉我序号，我将为您进行深度项目分析。
```

## 后续流程

用户选择项目后（或仅 1 条时自动进入）：

1. 提取该项目的 `客户名称` 字段
2. 调用 `openUserInfo` 接口获取客户完整数据（见 [step1_customer_report.md](step1_customer_report.md)）
3. 调用 `getAgentClueList` 接口进行线索侧交叉验证（见 [step0_clue_query.md](step0_clue_query.md)）
4. **跳过基础战报输出**，直接进入项目分析（见 [project_analysis.md](project_analysis.md)）

## 异常处理

- 无项目记录：提示"未找到匹配的项目，请检查项目名称或使用客户名称查询"
- 接口失败：提示"项目查询接口暂不可用，请稍后重试"
- 授权文件不存在：提示"当前环境未写入平台临时令牌，请先在 Web 对话或企微链路发一轮消息后再试"
