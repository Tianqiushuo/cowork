# 功能一：新建日报

通过识别用户消息中的字段信息，拼接 URL 并以 iframe 形式返回日报填写界面。

## 第一步：识别场景类别

根据用户消息中的"拜访对象"类型判断类别：

- 用户提到拜访/公关某个**客户**（如学校、企业、政府单位等） → **类别1：客户**（Worktype=1）
- 用户提到拜访/公关某个**渠道**（如代理商、合作伙伴公司等） → **类别2：渠道**（Worktype=2）
- 用户提到营销活动、文档工作、内部事务、其他事项，或无法判断对象类型 → **类别3：其他**（Worktype=9）

## 第二步：提取字段

### 类别1：客户（Worktype=1）

| 字段 | 参数名 | 必填 | 说明 |
|---|---|---|---|
| 工作方式 | LogType | 是 | 1=拜访, 2=公关, 3=电话。未识别到默认为 1 |
| 客户名称 | CusOrChaName | 否 | 从用户消息中识别客户名称 |
| 陪同渠道名称 | channel_name | 否 | 从用户消息中识别渠道名称 |
| 计划 | WorkItem | 否 | 从用户消息中识别工作计划内容 |
| 日期 | LogDate | 否 | 格式 YYYY-MM-DD |

### 类别2：渠道（Worktype=2）

| 字段 | 参数名 | 必填 | 说明 |
|---|---|---|---|
| 工作方式 | LogType | 是 | 1=拜访, 2=公关, 3=电话。未识别到默认为 1 |
| 渠道名称 | CusOrChaName | 否 | 从用户消息中识别渠道名称 |
| 计划 | WorkItem | 否 | 从用户消息中识别工作计划内容 |
| 日期 | LogDate | 否 | 格式 YYYY-MM-DD |

### 类别3：其他（Worktype=9）

| 字段 | 参数名 | 必填 | 说明 |
|---|---|---|---|
| 工作方式 | LogType | 是 | 4=营销活动, 5=文档, 6=内部, 7=其他事项。未识别到默认为 7 |
| 计划 | WorkItem | 否 | 从用户消息中识别工作计划内容 |
| 日期 | LogDate | 否 | 格式 YYYY-MM-DD |

## 第三步：时间解析

当用户消息中包含时间表述时，解析为 LogDate 字段（格式 YYYY-MM-DD）：
- "今天" → 当天日期
- "明天" → 当天+1
- "后天" → 当天+2
- "下周一/二/三..." → 计算到下周对应星期几的日期
- "4月17号"、"6号" → 缺少年月时默认当年当月
- "2026年5月1日" → 直接解析

当前日期通过系统上下文获取。

## 第四步：读取鉴权令牌

拼接 URL 前，从工作区根目录 `.dc_platform_authorization` 文件重新读取完整内容（去掉首尾空白），作为 `token` 参数的值。**每次拼接 URL 前都必须重新读取，禁止复用之前缓存的令牌。**

若文件不存在或为空，向用户说明需先在 Web 对话或已配置 im-auth 的企微链路发一轮消息后再试。

## 第五步：拼接 URL

固定前缀：`https://filebase-sundray.atrust.sangfor.com/agent/add-plan?`

拼接规则：
1. 始终拼接 `token`（从上一步读取的鉴权令牌）、`Worktype` 和 `LogType`
2. 其余字段（CusOrChaName、channel_name、WorkItem、LogDate）仅在识别到内容时拼接，未识别到则不拼接
3. 所有参数值需要进行 URL 编码（encodeURIComponent）

示例：
```
https://filebase-sundray.atrust.sangfor.com/agent/add-plan?token=Bearer%20eyJhbGciOi...&Worktype=1&LogType=1&CusOrChaName=太原理工大学&channel_name=某渠道公司&WorkItem=拜访交流合作事宜&LogDate=2026-04-17
```

## 第六步：输出

```
[[iframe:{"src":"<完整URL>","height":596}]]
```

然后附上简要说明：
- 说明已创建日报填写界面，列出预填了哪些字段（一句话）
- 附上提示："我还可以帮你：查询日报、创建日报、更新日报结果、查询项目、更新项目进展"

## 示例对话

用户："帮我创建一个明天拜访太原理工大学的计划，渠道是百能思公司陪同"

回复：
```
[[iframe:{"src":"https://filebase-sundray.atrust.sangfor.com/agent/add-plan?token=Bearer%20eyJhbGciOi...&Worktype=1&LogType=1&CusOrChaName=%E5%A4%AA%E5%8E%9F%E7%90%86%E5%B7%A5%E5%A4%A7%E5%AD%A6&channel_name=%E7%99%BE%E8%83%BD%E6%80%9D%E5%85%AC%E5%8F%B8&LogDate=2026-04-18","height":596}]]
```
已为您创建日报填写界面，预填了客户名称（太原理工大学）、陪同渠道（百能思公司）、工作方式（拜访）和日期（2026-04-18），请补充其他信息后提交。

我还可以帮你：查询日报、创建日报、更新日报结果、查询项目、更新项目进展
