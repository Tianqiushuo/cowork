# 功能二：日报查询

通过调用 API 接口查询日报数据，以 Markdown 表格返回。

## 第一步：从用户消息中提取查询条件

| 字段 | 参数名 | 可选值 | 说明 |
|---|---|---|---|
| 工作方式 | LogType | 拜访/公关/电话/营销活动/文档/内部/其他事项 | 可为空 |
| 工作对象 | WorkType | 客户/渠道 | 可为空 |
| 是否完成 | LogItemType | 是/否 | 可为空 |
| 对象名称 | CusOrChaName | 任意文本 | 客户或渠道名称，可为空 |

未从用户消息中识别到的字段，传空字符串或不传。

## 第二步：调用接口

调用前，从工作区根目录 `.dc_platform_authorization` 文件重新读取完整内容（去掉首尾空白），作为 `Authorization` 请求头的值。每次调用前都必须重新读取，禁止复用缓存的令牌。

```bash
AUTH=$(cat .dc_platform_authorization)
curl --location --request POST 'http://200.200.0.76/sd/index.php/api/api/agentRiBaoList' \
--header "Authorization: $AUTH" \
--header 'Content-Type: application/json' \
--data-raw '{
    "LogType": "",
    "WorkType": "",
    "LogItemType": "",
    "CusOrChaName": ""
}'
```

## 第三步：输出结果

将返回的 data 数组渲染为 Markdown 表格。注意：**日报ID 列不输出到表格展示**（但需在内存中保留，供功能三"更新日报结果"使用）。

表格列：序号 | 日期 | 对象方式 | 客户/渠道 | 计划 | 结果

### 示例输出

已查询到您名下相关日报数据，请查阅：

| 序号 | 日期 | 对象方式 | 客户/渠道 | 计划 | 结果 |
|---|---|---|---|---|---|
| 1 | 2026-04-17 | 客户拜访(未完成) | 长治幼儿师范高等专科学校 | 和销售拜访客户 | |
| 2 | 2026-04-16 | 客户拜访(已完成) | 太原理工大学 | 和渠道去拜访客户 | 拜访交流ipsip合作 |

我还可以帮你：查询日报、创建日报、更新日报结果、查询项目、更新项目进展

## 异常处理

- 接口返回 code 非 0 时，提示"查询失败，请稍后重试"
- data 为空数组时，提示"未查询到符合条件的日报数据"
