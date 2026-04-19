# 功能四：项目查询

通过调用 API 接口查询项目数据，以 Markdown 表格返回。

## 第一步：从用户消息中提取查询条件

| 字段 | 参数名 | 说明 |
|---|---|---|
| 项目名称 | projectName | 线索名称，可为空 |
| 客户名称 | projectCustomer | 线索对应的客户名称，可为空 |
| 渠道名称 | projectChannel | 线索对应的渠道名称，可为空 |
| 行业名称 | TradeName | 线索对应的行业名称，可为空 |

未从用户消息中识别到的字段传空字符串或不传。

## 第二步：调用接口

调用前，从工作区根目录 `.dc_platform_authorization` 文件重新读取完整内容（去掉首尾空白），作为 `Authorization` 请求头的值。每次调用前都必须重新读取，禁止复用缓存的令牌。

```bash
AUTH=$(cat .dc_platform_authorization)
curl --location --request POST 'http://200.200.0.76/sd/index.php/api/api/agentProjectList' \
--header "Authorization: $AUTH" \
--header 'Content-Type: application/json' \
--data-raw '{
    "projectName": "",
    "projectCustomer": "",
    "projectChannel": "",
    "TradeName": ""
}'
```

## 第三步：输出结果

将返回的 data 数组渲染为 Markdown 表格，所有字段均输出。

表格列：序号 | 项目ID | 预签日期 | 项目名称 | 渠道名称 | 行业 | 预签金额 | 项目状态 | 风险状态 | 下一步工作计划 | 项目来源和背景

### 示例输出

已查询到您名下相关项目数据，请查阅：

| 序号 | 项目ID | 预签日期 | 项目名称 | 渠道名称 | 行业 | 预签金额 | 项目状态 | 风险状态 | 下一步工作计划 | 项目来源和背景 |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | P438527 | 2031-01-30 | 盘州市官山机场... | 贵州百能思... | 其他-商企 | 20 | 跟单中 | 其他(30%) | 资金没到位，暂无进展 | 机场新建，弱电智能化建设 |

我还可以帮你：查询日报、创建日报、更新日报结果、查询项目、更新项目进展

## 异常处理

- 接口返回 code 非 0 时，提示"查询失败，请稍后重试"
- data 为空数组时，提示"未查询到符合条件的项目数据"
