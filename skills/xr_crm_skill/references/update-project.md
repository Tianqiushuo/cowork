# 功能五：项目更新

先确认要更新的项目，然后拼接 URL 以 iframe 形式返回项目更新界面。

## 第一步：确定目标项目

- 如果当前对话中已有项目列表（功能四的查询结果），让用户选择要更新的项目序号
- 如果没有项目列表，先执行**功能四：项目查询**（参见 [query-project.md](query-project.md)）获取列表，再让用户选择

## 第二步：拼接 URL

固定前缀：`https://filebase-sundray.atrust.sangfor.com/upd-project?`

拼接规则：`projectId={项目列表中对应的项目ID}`

示例：
```
https://filebase-sundray.atrust.sangfor.com/upd-project?projectId=P438527
```

## 第三步：输出

```
[[iframe:{"src":"https://filebase-sundray.atrust.sangfor.com/upd-project?projectId=P438527","height":596}]]
```

然后附上简要说明：
- 说明已创建项目更新界面，预填了项目ID
- 附上提示："我还可以帮你：查询日报、创建日报、更新日报结果、查询项目、更新项目进展"
