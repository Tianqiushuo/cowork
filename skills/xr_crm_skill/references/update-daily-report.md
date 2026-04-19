# 功能三：更新日报结果

先确认要修改的日报条目，再确认修改内容，最后调用 API 更新。

## 第一步：确定目标日报

- 如果当前对话中已有日报列表（功能二的查询结果），让用户选择要修改的序号
- 如果没有日报列表，先执行**功能二：日报查询**（参见 [query-daily-report.md](query-daily-report.md)）获取列表，再让用户选择

## 第二步：确认修改内容

可修改的字段：
- **计划/结果**（Result）：文本内容
- **日报状态**（LogItenType）：只能从"未完成"改为"已完成"（值为 "0" 表示已完成）

每次修改前，必须将修改内容展示给用户确认。可以修改一个字段，也可以一起修改。

确认格式示例：
> 确认将序号1的日报做如下修改：
> - 结果：更新为"拜访交流了ipsip合作方案"
> - 状态：标记为已完成
>
> 请确认是否执行？

## 第三步：调用接口

用户确认后，从工作区根目录 `.dc_platform_authorization` 文件重新读取完整内容（去掉首尾空白），作为 `Authorization` 请求头的值。每次调用前都必须重新读取，禁止复用缓存的令牌。

```bash
AUTH=$(cat .dc_platform_authorization)
curl --location --request POST 'http://200.200.0.76/sd/index.php/api/api/agentRiBaoUpdate' \
--header "Authorization: $AUTH" \
--header 'Content-Type: application/json' \
--data-raw '{
    "ID": "日报ID（从查询结果中获取）",
    "Result": "更新的结果内容",
    "LogItenType": "0"
}'
```

字段说明：
- ID：必填，从日报查询结果中获取的日报ID
- Result：计划/结果内容，可选
- LogItenType：日报状态，"0" 表示已完成，可选

仅传需要修改的字段（ID 始终必传）。

## 第四步：输出结果

- code=0：提示"日报更新成功"，并展示修改后的内容
- code=-1：提示"日报更新失败，请稍后重试"

我还可以帮你：查询日报、创建日报、更新日报结果、查询项目、更新项目进展
