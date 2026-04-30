# SQL 数据查询：执行步骤

## 第一步：理解用户意图并消歧

从用户消息中识别：

1. **查询目标**：想查什么数据（项目、客户、渠道、日报）
2. **筛选条件**：区域、时间范围、状态、行业、人员等
3. **输出需求**：明细列表还是统计汇总
4. **数量预期**：需要多少条数据

### 关键词消歧

用户提到的名称可能指代不同实体。当一个关键词无法确定归属时，必须先追问再生成 SQL，不要猜测。

**可以直接判断的情况**（不需要追问）：
- 带有明确后缀的词：`XX办`→办事处、`XX区`→大区、`XX组`→小组
- 带有明确业务语境的词：`跟单中/已签约/已丢单`→项目状态、`教育/医疗`→行业

**需要追问的情况**：
- 一个公司/组织名称，无法判断是客户还是渠道还是人员。例如用户说"帮我查一下周大福的项目"，应该追问：

```
"周大福"是指客户名称、渠道名称，还是销售经理？
```

等用户明确后再生成对应的 WHERE 条件。

如果用户意图完全不明确（比如只说"帮我查一下数据"），主动询问想查哪方面的数据。

## 第二步：生成 SQL

根据用户意图，参考 [table-schema.md](table-schema.md) 中的表结构，生成 MySQL 查询语句。

### SQL 编写要点

1. **字段选择**：简单查询可以用 `SELECT *`；统计汇总或用户明确指定字段时，只 SELECT 需要的字段
2. **精确匹配 vs 模糊匹配**：
   - 带有明确后缀、能确定完整名称的用 `=`，如 `office_name = '深圳办'`
   - 用户给出的是部分关键词或不确定完整名称时用 `LIKE '%关键词%'`，如 `channel_name like '%周大福%'`
3. **日期处理**：计算出具体日期值，不要用 MySQL 函数
   - "本周" → 计算出本周一的日期，如 `create_date >= '2026-04-20'`
   - "本月" → 计算出本月1号，如 `create_date >= '2026-04-01'`
   - "最近N天" → 计算出具体日期，如 `create_date >= '2026-04-13'`（最近10天）
   - "今年" → `create_date >= '2026-01-01'`
   - 具体日期范围 → `字段 BETWEEN '2026-01-01' AND '2026-03-31'`
4. **聚合统计**：COUNT、SUM、AVG、GROUP BY 按需使用
5. **排序**：根据业务语义选择合理的排序字段和方向
6. **LIMIT**：必须加，默认 50，用户要求更多时最大 200。聚合统计类查询（如 `SELECT count(*) as num`）也需要加 LIMIT
7. **多表关联**：通过 customer_id、channel_id、project_id（日报表中为 product_id）JOIN

### 常见查询模式

**按办事处查明细**（用户说"帮我查看下深圳办的项目"）：
```sql
select * from crm_project_info_t where office_name = '深圳办' limit 50
```
"深圳办"是完整的办事处名称，用 `=` 精确匹配。

**按渠道名模糊查询**（用户说"帮我查看下周大福的项目"，确认周大福是渠道后）：
```sql
select * from crm_project_info_t where channel_name like '%周大福%' limit 50
```
"周大福"不确定是否完整名称，用 `LIKE` 模糊匹配。

**多条件组合**（用户说"帮我查看下佛山跟进中的项目"）：
```sql
select * from crm_project_info_t where project_status_name like '%跟进中%' and office_name like '%佛山%' limit 50
```
佛山→办事处，跟进中→项目状态，两个条件 AND 组合。

**统计计数+时间条件**（用户说"帮我查看下佛山本周创建了多少个项目"）：
```sql
select count(*) as num from crm_project_info_t where office_name like '%佛山%' and create_date >= '2026-04-20' limit 50
```
"本周"需要计算出本周一的具体日期。

**统计汇总**：
```sql
select region_name, count(*) as project_count, sum(advance_amount) as total_amount
from crm_project_info_t
where project_status_code = '0'
group by region_name
order by total_amount desc
limit 50
```

**多表关联**：
```sql
select p.project_name, p.advance_amount, c.customer_level_name, c.province_name
from crm_project_info_t p
join crm_customer_info_t c on p.customer_id = c.customer_id
where p.project_status_code = '1'
order by p.advance_amount desc
limit 50
```

## 第三步：调用接口

### 3.1 读取令牌

从工作区根目录 `.dc_platform_authorization` 文件重新读取完整内容（去掉首尾空白），作为 `Authorization` 请求头的值。每次调用前都必须重新读取，禁止复用缓存的令牌。

### 3.2 Base64 编码 SQL 并调用

```bash
AUTH=$(cat .dc_platform_authorization | tr -d '\n\r ')
SQL="SELECT project_name, customer_name FROM crm_project_info_t LIMIT 10"
SQL_BASE64=$(echo -n "$SQL" | base64 -w 0)
curl --location --request POST 'http://200.200.0.76/sd/index.php/api/agent/getMysqlInfo' \
--header "Authorization: $AUTH" \
--header 'Content-Type: application/json' \
--data-raw "{\"sql\":\"$SQL_BASE64\"}"
```

### 3.3 响应处理

接口返回格式：
```json
{
    "code": 0,
    "msg": "OK",
    "data": [
        {"field1": "value1", "field2": "value2"}
    ]
}
```

- `code` 为 0 表示成功，-1 表示失败
- `msg` 为成功或失败的说明
- `data` 为查询结果数组

## 第四步：格式化输出

### 4.1 明细数据

将 data 数组渲染为 Markdown 表格，列名使用中文业务名称：

```
查询到以下数据：

| 项目名称 | 客户名称 | 预签金额(万) | 项目状态 |
|---|---|---|---|
| XX项目 | XX公司 | 50.00 | 跟单中 |
| ... | ... | ... | ... |

共 N 条记录。
```

### 4.2 统计数据

统计结果同样用表格呈现，并在表格下方给出关键洞察：

```
按大区统计项目数据：

| 大区 | 项目数 | 预签总金额(万) |
|---|---|---|
| 江苏区 | 120 | 5800.00 |
| ... | ... | ... |

共 N 个大区。江苏区项目数最多（120个），预签总金额最高（5800万）。
```

### 4.3 结果为空

```
未查询到符合条件的数据。您可以尝试：
1. 放宽筛选条件
2. 检查关键词是否正确
3. 换个角度描述您的需求
```

### 4.4 查询失败

```
查询失败：{msg 内容}。请检查查询条件后重试。
```

## 第五步：回复末尾提示

每次回复末尾附上功能提示：

```
小提示：
1. 您可以继续追问，比如"按行业再细分一下"、"只看预签金额大于100万的"
2. 支持的数据范围：项目、客户、渠道、跟进日报
3. 支持统计汇总、排名排序、多条件筛选、多表关联查询
```
