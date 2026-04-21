# 定时任务配置页面改造计划

## Context

当前定时任务配置使用 Radio 按钮切换 3 种调度类型（单次/每天/按间隔），用户反馈容易误解。需要改为 Tab 页形式，并新增"每周"和"每月"两种调度类型。同时修复两个已发现的 bug：默认星期不生效、编辑模式不回填表单。

## 需要执行的 SQL（用户手动执行）

```sql
ALTER TABLE scheduled_task
  MODIFY COLUMN schedule_type ENUM('once', 'daily', 'interval', 'weekly', 'monthly') NOT NULL;
```

验证：`SHOW COLUMNS FROM scheduled_task LIKE 'schedule_type';`

## 改动文件清单

| 文件 | 改动 |
|---|---|
| `backend/app/models/scheduled_task.py:14` | Enum 加 `'weekly'`, `'monthly'` |
| `backend/app/schemas/scheduled_task.py` | 新增 WeeklyScheduleConfig/MonthlyScheduleConfig，更新正则 |
| `backend/app/services/cron_service.py` | generate_cron_expr + calculate_next_run 新增 weekly/monthly 分支，sync_host_crontab 处理"每月最后一天" |
| `frontend/src/api/types/scheduledTask.ts` | schedule_type 和 ScheduleConfig 联合类型扩展 |
| `frontend/src/pages/user/WorkspaceDetail/CronsPage.tsx` | Radio→Tabs、新增两个 tab 内容、bug 修复、编辑回填、tab 切换默认值 |

---

## 1. Backend Model — `backend/app/models/scheduled_task.py`

第 14 行：
```python
# before
schedule_type = Column(Enum('once', 'daily', 'interval'), nullable=False)
# after
schedule_type = Column(Enum('once', 'daily', 'interval', 'weekly', 'monthly'), nullable=False)
```

## 2. Backend Schema — `backend/app/schemas/scheduled_task.py`

新增两个 config model（在 IntervalScheduleConfig 之后）：
```python
class WeeklyScheduleConfig(BaseModel):
    weekday: int   # 1=周一 ... 7=周日
    time: str      # "HH:mm"

class MonthlyScheduleConfig(BaseModel):
    day_option: str  # "first" | "last" | "mid"
    time: str        # "HH:mm"
```

三处正则更新（第 29、37、84 行）：
```python
pattern="^(once|daily|interval|weekly|monthly)$"
```

## 3. Backend Service — `backend/app/services/cron_service.py`

### 3a. generate_cron_expr() 新增分支

```python
elif schedule_type == 'weekly':
    time_str = schedule_config['time']
    hour, minute = time_str.split(':')
    weekday = schedule_config['weekday']  # 1-7 ISO
    return f"{minute} {hour} * * {weekday}"

elif schedule_type == 'monthly':
    time_str = schedule_config['time']
    hour, minute = time_str.split(':')
    day_option = schedule_config['day_option']
    if day_option == 'first':
        return f"{minute} {hour} 1 * *"
    elif day_option == 'mid':
        return f"{minute} {hour} 15 * *"
    elif day_option == 'last':
        return f"{minute} {hour} 28-31 * *"
    raise ValueError(f"Unknown day_option: {day_option}")
```

### 3b. calculate_next_run() 新增分支

```python
elif schedule_type == 'weekly':
    time_str = schedule_config['time']
    hour, minute = map(int, time_str.split(':'))
    target_weekday = schedule_config['weekday']
    for i in range(8):
        candidate = now + timedelta(days=i)
        if candidate.isoweekday() == target_weekday:
            next_dt = candidate.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if next_dt > now:
                return next_dt
    return None

elif schedule_type == 'monthly':
    import calendar
    time_str = schedule_config['time']
    hour, minute = map(int, time_str.split(':'))
    day_option = schedule_config['day_option']
    for month_offset in range(2):
        year = now.year + (now.month + month_offset - 1) // 12
        month = (now.month + month_offset - 1) % 12 + 1
        if day_option == 'first':
            day = 1
        elif day_option == 'mid':
            day = 15
        elif day_option == 'last':
            day = calendar.monthrange(year, month)[1]
        else:
            return None
        candidate = datetime(year, month, day, hour, minute)
        if candidate > now:
            return candidate
    return None
```

### 3c. sync_host_crontab() — "每月最后一天"特殊处理

当前 sync_host_crontab() 第 102-103 行直接用 `task.cron_expr` 拼接 curl：
```python
curl_cmd = f"curl -s -X POST http://127.0.0.1:{backend_port}/api/v1/internal/cron/trigger/{task.id} -H \"X-Trigger-Token: {task.trigger_token}\" > /dev/null 2>&1"
lines.append(f"{task.cron_expr} {curl_cmd}")
```

需要对 monthly+last 任务做特殊处理，在 curl 前加 shell 日期判断：
```python
# 判断是否为 monthly+last 任务
is_monthly_last = (
    task.schedule_type == 'monthly'
    and isinstance(task.schedule_config, dict)
    and task.schedule_config.get('day_option') == 'last'
)
if is_monthly_last:
    lines.append(f'{task.cron_expr} [ "$(date -d tomorrow +\\%d)" = "01" ] && {curl_cmd}')
else:
    lines.append(f"{task.cron_expr} {curl_cmd}")
```

这是标准 cron "last day of month" 惯用写法：28-31 号每天都触发 cron，但 shell 判断只有明天是 1 号（即今天是月末）才真正执行 curl。

## 4. Frontend Types — `frontend/src/api/types/scheduledTask.ts`

schedule_type 联合类型（3 处）加 `| 'weekly' | 'monthly'`。

ScheduleConfig 扩展：
```typescript
export type ScheduleConfig =
  | { datetime: string }
  | { time: string; weekdays: number[] }
  | { interval_hours: number; weekdays: number[] }
  | { weekday: number; time: string }                       // weekly
  | { day_option: 'first' | 'last' | 'mid'; time: string } // monthly
```

## 5. Frontend CronsPage — `CronsPage.tsx`

### 5a. Bug 修复：默认星期不生效

handleCreate() 第 102 行：
```typescript
// before（bug：嵌套路径 schedule_config.weekdays 不匹配表单的平铺字段 weekdays）
form.setFieldsValue({ schedule_type: 'daily', schedule_config: { weekdays: [1, 2, 3, 4, 5] } });
// after
form.setFieldsValue({ schedule_type: 'daily', weekdays: [1, 2, 3, 4, 5] });
```

### 5b. Bug 修复：编辑模式回填 + 增加编辑按钮

当前问题：
- 表格操作列和移动端卡片都没有"编辑"按钮
- 虽然有 `editingTask` 状态，但没有 useEffect 或 handleEdit 函数来回填表单

修复方案：
1. 新增 `handleEdit(task)` 函数：
   - 设置 `editingTask`
   - 打开 Drawer
   - 根据 `task.schedule_type` 从 `task.schedule_config` 解构字段
   - 调用 `form.setFieldsValue()` 回填所有字段
   - 时间字段用 `dayjs()` 转换（once 的 datetime、daily/weekly/monthly 的 time）
2. 在桌面端表格操作列增加"编辑"按钮
3. 在移动端卡片操作区增加"编辑"按钮

### 5c. Radio → Tabs

- 移除 schedule_type 的 `<Radio.Group>` Form.Item
- 添加隐藏的 `<Form.Item name="schedule_type" hidden><Input /></Form.Item>` 保持表单值
- 使用 `<Tabs activeKey={scheduleType} onChange={handleTabChange} />` 驱动切换
- Tab 顺序：单次、每天、每周、每月、按间隔

### 5d. Tab 切换默认值

handleTabChange 函数：
1. 读取当前公共字段值（task_name、target_session_id、task_description）
2. `form.resetFields()` 清空所有字段
3. 回填公共字段 + 设置新 schedule_type
4. 根据目标 tab 设置默认值：
   - once → 无额外默认值
   - daily → weekdays: [1,2,3,4,5]
   - weekly → weekday: 1（周一）
   - monthly → day_option: 'first'
   - interval → weekdays: [1,2,3,4,5]

### 5e. 各 Tab 表单内容

| Tab | 表单字段 |
|---|---|
| 单次 | DatePicker（label: "单次执行时间"） |
| 每天 | TimePicker（label: "每天执行时间"）+ Checkbox.Group 星期 |
| 每周 | Radio.Group 星期（单选，周一到周日）+ TimePicker（label: "执行时间"） |
| 每月 | Radio.Group 日期（每月第一天/每月15日/每月最后一天）+ TimePicker（label: "执行时间"） |
| 按间隔 | InputNumber 间隔小时 + Checkbox.Group 星期 |

### 5f. handleSave 扩展

新增 weekly 和 monthly 的 config 组装：
```typescript
} else if (scheduleType === 'weekly') {
  scheduleConfig = { weekday: values.weekday, time: values.time.format('HH:mm') };
} else if (scheduleType === 'monthly') {
  scheduleConfig = { day_option: values.day_option, time: values.time.format('HH:mm') };
}
```

### 5g. renderScheduleType 更新

map 增加 `weekly: '每周'`, `monthly: '每月'`。

---

## 审查发现的问题及处理

### 问题 1：sync_host_crontab 中 "每月最后一天" 需要条件包裹

**风险**：如果不加 shell 日期判断，cron `28-31 * *` 会在 28、29、30、31 号都触发，导致月末重复执行。
**处理**：已在 3c 节详细说明，对 monthly+last 任务在 crontab 行中加 `[ "$(date -d tomorrow +\%d)" = "01" ] &&` 前缀。

### 问题 2：trigger_task_execution 中 "once" 类型标记 completed

**现状**：`cron_service.py:244-247` 中，once 类型执行后标记 `status='completed'`，其他类型重新计算 `next_run_at`。
**影响**：weekly 和 monthly 走 else 分支，调用 `calculate_next_run()` 重新计算——只要 calculate_next_run 正确实现，无需额外修改。
**结论**：无问题，不需要改动 trigger_task_execution。

### 问题 3：update 端点的 schedule_type + schedule_config 联动

**现状**：`workspace_crons.py:106-110` 只在 `schedule_type is not None and schedule_config is not None` 时才重新计算。
**影响**：如果用户只改了 task_name 不改调度配置，不会触发重新计算——这是正确行为。如果用户从 daily 改成 weekly，前端会同时发送新的 schedule_type 和 schedule_config——也正确。
**结论**：无问题。

### 问题 4：internal_scheduled_tasks.py 也需要更新正则

**现状**：`internal_scheduled_tasks.py` 使用 `InternalScheduledTaskCreate` schema（第 84 行），其中也有 `pattern="^(once|daily|interval)$"`。
**影响**：如果 CoPaw 通过内部 API 创建 weekly/monthly 任务会被拒绝。
**处理**：已包含在 schema 更新中（第 84 行正则一并修改）。

### 问题 5：前端编辑功能缺失（原有 bug）

**现状**：`editingTask` 状态存在但从未被使用——没有编辑按钮，没有表单回填逻辑。
**影响**：用户无法编辑已创建的任务，只能删除重建。
**处理**：已在 5b 节详细说明修复方案。

### 问题 6：前端 interval_hours 使用 `<Input type="number">` 而非 `<InputNumber>`

**现状**：第 382 行用的是 `<Input type="number" min={1}>`，HTML 的 min 属性不会被 Ant Design Form 验证。
**影响**：用户可能输入 0 或负数，后端 cron 表达式会生成 `*/0` 或 `*/-1`。
**处理**：改为 `<InputNumber min={1} style={{ width: '100%' }} />`，配合 Form.Item rules 验证。

### 问题 7：WorkspaceDetail/index.tsx 和 ChatLayout/index.tsx 中的展示

**现状**：这两个文件只展示 `cron_expr` 和任务名称/状态，不涉及 schedule_type 的渲染。
**影响**：无需修改，新类型的 cron_expr 会正常显示。
**结论**：无问题。

### 问题 8：sync_host_crontab 的 backend_port 默认值

**现状**：`sync_host_crontab(db, backend_port=8001)` 默认端口是 8001，但 backend 实际运行在 8000。
**影响**：这是一个已有问题，不在本次改造范围内，但需要注意。如果 `.env` 中 `PORT_BACKEND` 配置正确则无影响（调用方会传入正确端口）。
**结论**：不在本次改动范围，但标记为已知问题。

---

## 验证步骤

1. 执行 SQL，确认 `SHOW COLUMNS` 显示 5 个枚举值
2. 重启 backend，无报错
3. 前端创建"每天"任务 → 确认默认勾选周一到周五（bug 修复验证）
4. 创建"每周"任务（如周三 10:00）→ 确认 cron_expr = `0 10 * * 3`，next_run_at 指向下个周三
5. 创建"每月第一天"任务 → 确认 cron_expr = `0 9 1 * *`
6. 创建"每月最后一天"任务 → 确认 cron_expr = `0 9 28-31 * *`，crontab 中有 date 判断包裹
7. 编辑已有任务 → 确认表单回填正确，修改后保存成功
8. Tab 切换 → 确认默认值正确设置、前一个 tab 的字段被清除
9. 手动触发（任务测试）weekly/monthly 任务 → 确认执行成功，run_count +1，next_run_at 更新
10. 检查宿主机 `crontab -l`，确认新任务行格式正确
