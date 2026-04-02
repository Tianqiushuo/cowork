# Workspace 分享机制问题分析与修复方案

## 问题概述

当前用户分享工作区到模板广场的功能存在严重缺陷：提交审核时只保存了基本信息，没有保存配置文件内容和完整的 Agent 配置，导致其他用户收藏模板后得到的是空工作区。

---

## 当前实现分析

### 1. 用户提交审核流程

**API**：`POST /api/v1/reviews/submit`  
**文件**：`backend/app/api/v1/user/reviews.py:16-110`

**当前保存的内容**：

```python
# 第 54-58 行
config_snapshot = {
    "workspace_name": workspace.name,
    "workspace_description": workspace.description,
    "copaw_agent_id": workspace.copaw_agent_id
}

# 第 64-71 行
skill_snapshots = [
    {
        "skill_id": b.skill_id,
        "version": b.installed_version,
        "relation_type": b.relation_type
    }
]

# 第 77-82 行
mcp_snapshots = [
    {
        "mcp_id": b.mcp_id,
        "relation_type": b.relation_type
    }
]
```

**缺失的内容**：

1. **6 个 MD 文件内容**：
   - PROFILE.md（身份和用户资料）
   - SOUL.md（Agent 核心配置）
   - AGENTS.md（Agent 配置和指南）
   - BOOTSTRAP.md（启动文档）
   - HEARTBEAT.md（心跳文件）
   - MEMORY.md（长期记忆文件）

2. **Agent 完整配置**（agent.json 的内容）：
   - `running`：运行配置（max_iters、context_compact 等）
   - `channels`：IM 配置（dingtalk、discord、wecom 等）
   - `mcp.clients`：MCP 客户端完整配置（command、args、env）
   - `tools`：工具启用状态
   - `system_prompt_files`：系统提示文件列表
   - `llm_routing`：LLM 路由配置
   - `heartbeat`：心跳配置
   - `active_model`：当前模型

3. **Skills 配置参数**：
   - 只保存了 skill_id 和 version，没有保存配置参数

---

### 2. 审核通过流程

**API**：`POST /api/v1/admin/reviews/{review_id}/approve`  
**文件**：`backend/app/api/v1/admin/reviews.py:85-174`

**当前行为**：
```python
# 第 133-141 行
version = TemplateVersion(
    template_id=template.id,
    version=1,
    config_snapshot=review.config_snapshot  # 直接拷贝
)
```

**问题**：
- 由于 `review.config_snapshot` 不完整，模板也不完整
- `review.skill_snapshots` 和 `review.mcp_snapshots` **没有被保存到模板**
- 数据库中的 `TemplateSkillBinding` 和 `TemplateMcpBinding` 表是空的

---

### 3. 收藏模板流程

**API**：`POST /api/v1/workspaces/collect/{template_id}`  
**文件**：`backend/app/services/workspace_service.py:115-191`

**当前行为**：
```python
# 第 171-178 行
await self.sync_service.sync_workspace_from_template(workspace, version)
```

**sync_service.py 的实现**（第 14-34 行）：
```python
# 只同步 3 个 MD 文件
for filename, key in [("PROFILE.md", "profile_md"), 
                      ("SOUL.md", "soul_md"), 
                      ("AGENTS.md", "agents_md")]:
    content = config.get(key, "")  # 由于 config 是空的，这里拿不到内容
    if content:
        (workspace_dir / filename).write_text(content)
        await self.copaw.put_agent_file(agent_id, filename, content)

# 只同步 agent_running_config
agent_config = config.get("agent_running_config")
if agent_config:
    await self.copaw.update_agent(agent_id, agent_config)
```

**问题**：
- 由于 `config_snapshot` 是空的，不会写入任何文件
- 没有安装 skills 和 MCPs 到新工作区
- 缺少 BOOTSTRAP.md、HEARTBEAT.md、MEMORY.md
- 缺少 channels、mcp.clients、tools 等配置

---

## 修复方案（4 步全部必须实施）

### Step 1：修改提交审核逻辑

**文件**：`backend/app/api/v1/user/reviews.py:53-58`

**修改内容**：

```python
# 3. 构建完整的 config_snapshot
from pathlib import Path

workspace_dir = Path(f"/data/workspaces/{workspace.org_id}/{workspace.id}")

# 3.1 读取 6 个 MD 文件
config_snapshot = {
    "workspace_name": workspace.name,
    "workspace_description": workspace.description,
    "copaw_agent_id": workspace.copaw_agent_id
}

for filename, key in [
    ("PROFILE.md", "profile_md"),
    ("SOUL.md", "soul_md"),
    ("AGENTS.md", "agents_md"),
    ("BOOTSTRAP.md", "bootstrap_md"),
    ("HEARTBEAT.md", "heartbeat_md"),
    ("MEMORY.md", "memory_md")
]:
    file_path = workspace_dir / filename
    if file_path.exists():
        config_snapshot[key] = file_path.read_text(encoding="utf-8")

# 3.2 读取 Agent 完整配置
copaw_client = request.app.state.copaw_client
agent_config = await copaw_client.get_agent(workspace.copaw_agent_id)

config_snapshot["agent_running_config"] = agent_config.get("running", {})
config_snapshot["agent_channels"] = agent_config.get("channels", {})
config_snapshot["agent_mcp_clients"] = agent_config.get("mcp", {}).get("clients", {})
config_snapshot["agent_tools"] = agent_config.get("tools", {})
config_snapshot["system_prompt_files"] = agent_config.get("system_prompt_files", [])
config_snapshot["llm_routing"] = agent_config.get("llm_routing", {})
config_snapshot["heartbeat_config"] = agent_config.get("heartbeat", {})
config_snapshot["active_model"] = agent_config.get("active_model", "")
```

**注意**：需要在函数签名中添加 `request: Request` 参数以访问 `copaw_client`

---

### Step 2：修改同步逻辑

**文件**：`backend/app/services/sync_service.py:14-34`

**修改内容**：

```python
async def sync_workspace_from_template(self, workspace, template_version):
    agent_id = workspace.copaw_agent_id
    config = template_version.config_snapshot
    
    # 1. 同步 6 个 MD 文件（扩展现有逻辑）
    workspace_dir = Path(f"/data/workspaces/{workspace.org_id}/{workspace.id}")
    workspace_dir.mkdir(parents=True, exist_ok=True)
    
    for filename, key in [
        ("PROFILE.md", "profile_md"),
        ("SOUL.md", "soul_md"),
        ("AGENTS.md", "agents_md"),
        ("BOOTSTRAP.md", "bootstrap_md"),
        ("HEARTBEAT.md", "heartbeat_md"),
        ("MEMORY.md", "memory_md")
    ]:
        content = config.get(key, "")
        if content:
            (workspace_dir / filename).write_text(content, encoding="utf-8")
            await self.copaw.put_agent_file(agent_id, filename, content)
    
    # 2. 同步完整的 Agent 配置
    agent_update = {}
    
    if "agent_running_config" in config:
        agent_update["running"] = config["agent_running_config"]
    if "agent_channels" in config:
        agent_update["channels"] = config["agent_channels"]
    if "agent_mcp_clients" in config:
        agent_update["mcp"] = {"clients": config["agent_mcp_clients"]}
    if "agent_tools" in config:
        agent_update["tools"] = config["agent_tools"]
    if "system_prompt_files" in config:
        agent_update["system_prompt_files"] = config["system_prompt_files"]
    if "llm_routing" in config:
        agent_update["llm_routing"] = config["llm_routing"]
    if "heartbeat_config" in config:
        agent_update["heartbeat"] = config["heartbeat_config"]
    if "active_model" in config:
        agent_update["active_model"] = config["active_model"]
    
    if agent_update:
        await self.copaw.update_agent(agent_id, agent_update)
```

---

### Step 3：处理 Skills/MCP 快照存储

**问题**：`TemplateVersion` 表没有 skill_snapshots 和 mcp_snapshots 字段

**解决方案**：将 skills/MCP 配置放入 `config_snapshot`（不需要修改数据库结构）

```python
# 在 reviews.py 提交审核时（Step 1 中已实现）
config_snapshot["skills"] = skill_snapshots
config_snapshot["mcps"] = mcp_snapshots
```

这样就不需要修改数据库结构，所有配置都在 `config_snapshot` 这一个 JSON 字段中。

---

### Step 4：收藏时安装 Skills/MCP

**文件**：`backend/app/services/workspace_service.py:collect_template()`

**在第 178 行后添加**：

```python
# 6. 安装 skills 和 MCPs
skills_config = version.config_snapshot.get("skills", [])
for skill_snap in skills_config:
    binding = InstanceSkillBinding(
        workspace_id=workspace.id,
        skill_id=skill_snap["skill_id"],
        installed_version=skill_snap["version"],
        relation_type=skill_snap["relation_type"]
    )
    self.db.add(binding)

mcps_config = version.config_snapshot.get("mcps", [])
for mcp_snap in mcps_config:
    binding = InstanceMcpBinding(
        workspace_id=workspace.id,
        mcp_id=mcp_snap["mcp_id"],
        relation_type=mcp_snap["relation_type"]
    )
    self.db.add(binding)
```

---

## 数据流转图（修复后）

```
用户工作区 (/data/workspaces/1/10/)
    ├── PROFILE.md
    ├── SOUL.md
    ├── AGENTS.md
    ├── BOOTSTRAP.md
    ├── HEARTBEAT.md
    ├── MEMORY.md
    ├── agent.json
    └── docs/
         │
         ↓ 提交审核（读取所有内容）
         │
TemplateReview.config_snapshot
    ├── profile_md: "..."
    ├── soul_md: "..."
    ├── agents_md: "..."
    ├── bootstrap_md: "..."
    ├── heartbeat_md: "..."
    ├── memory_md: "..."
    ├── agent_running_config: {...}
    ├── agent_channels: {...}
    ├── agent_mcp_clients: {...}
    ├── agent_tools: {...}
    ├── skills: [...]
    └── mcps: [...]
         │
         ↓ 审核通过（拷贝 JSON）
         │
TemplateVersion.config_snapshot
    └── 同上
         │
         ↓ 收藏模板（硬拷贝）
         │
新工作区 (/data/workspaces/1/20/)
    ├── PROFILE.md  ← 写入
    ├── SOUL.md     ← 写入
    ├── AGENTS.md   ← 写入
    ├── BOOTSTRAP.md ← 写入
    ├── HEARTBEAT.md ← 写入
    ├── MEMORY.md   ← 写入
    ├── agent.json  ← CoPaw 生成
    └── docs/

数据库：
    ├── InstanceSkillBinding ← 创建记录
    └── InstanceMcpBinding   ← 创建记录
```

---

## 修复后的行为

### 场景 1：用户提交审核后修改源工作区

**时间线**：
1. 用户工作区 A 配置了 skill_1 (v1.0)、mcp_1、PROFILE.md 等
2. 用户提交审核 → **快照固化**所有配置
3. 用户修改工作区 A：升级 skill_1 到 v2.0，修改 PROFILE.md
4. 管理员审核通过 → 模板使用**提交时的快照**（skill_1 v1.0 + 旧 PROFILE.md）

**结论**：✅ 提交时固化，后续修改不影响模板

---

### 场景 2：模板发布后，源工作区继续修改

**时间线**：
1. 模板已发布（包含 skill_1 v1.0）
2. 用户修改源工作区 A：升级到 skill_1 v2.0
3. 其他用户收藏模板 → 获得 skill_1 v1.0

**结论**：✅ 模板独立，不受源工作区影响

---

### 场景 3：平台管理员更新 Skill 定义

**时间线**：
1. 模板快照包含 skill_1 v1.0 的配置
2. 管理员在平台上更新 skill_1 到 v2.0（修改了 Skill 表）
3. 用户收藏模板 → 获得 skill_1 v1.0 的配置

**结论**：✅ 快照保存的是配置内容，不是引用，不受 Skill 表更新影响

---

### 场景 4：收藏后的工作区修改

**时间线**：
1. 用户 B 收藏模板 → 创建工作区 B
2. 用户 B 修改工作区 B 的配置
3. 源工作区 A 和模板不受影响

**结论**：✅ 完全独立，互不影响

---

## 核心设计原则

### 1. 快照即隔离

- 提交审核时，所有配置被序列化为 JSON 快照
- 快照保存的是**内容**，不是**引用**
- 后续任何修改都不影响已保存的快照

### 2. 硬拷贝机制

- 配置以 JSON 形式在数据库中流转
- 收藏时从 JSON 反序列化，写入新工作区
- 每个工作区有独立的文件和配置副本

### 3. 不自动更新

- 模板更新不会自动推送到已收藏的工作区
- 用户可以选择是否手动同步（如果平台提供此功能）
- 保证稳定性，避免破坏性更新

---

## 实施步骤

### Step 1：修改提交审核逻辑

**文件**：`backend/app/api/v1/user/reviews.py`

**位置**：第 53-58 行

**改动**：
1. 添加 `request: Request` 参数
2. 读取 6 个 MD 文件内容
3. 调用 CoPaw API 获取完整 agent 配置
4. 将 skill_snapshots 和 mcp_snapshots 放入 config_snapshot

---

### Step 2：修改同步逻辑

**文件**：`backend/app/services/sync_service.py`

**位置**：第 14-34 行

**改动**：
1. 扩展 MD 文件同步（3 个 → 6 个）
2. 同步完整的 agent 配置（running、channels、mcp、tools 等）

---

### Step 3：添加 Skills/MCP 安装逻辑

**文件**：`backend/app/services/workspace_service.py`

**位置**：第 178 行后

**改动**：
1. 从 config_snapshot 读取 skills 和 mcps
2. 创建 `InstanceSkillBinding` 和 `InstanceMcpBinding` 记录

---

## 注意事项

### 1. Skills/MCP 配置的完整性

当前 `skill_snapshots` 只保存了 ID 和版本号，没有保存配置参数。如果 skill 有配置参数，需要：

```python
# 从 agent.json 的 tools.custom_tools 中读取 skill 配置
agent_config = await copaw_client.get_agent(workspace.copaw_agent_id)
custom_tools = agent_config.get("tools", {}).get("custom_tools", {})

skill_snapshots = [
    {
        "skill_id": b.skill_id,
        "version": b.installed_version,
        "relation_type": b.relation_type,
        "config": custom_tools.get(skill_name, {})  # 保存配置参数
    }
]
```

### 2. MCP 配置的完整性

当前 `mcp_snapshots` 只保存了 ID，需要保存完整配置：

```python
# 从 agent.json 的 mcp.clients 中读取完整配置
mcp_clients = agent_config.get("mcp", {}).get("clients", {})

mcp_snapshots = [
    {
        "mcp_id": b.mcp_id,
        "relation_type": b.relation_type,
        "full_config": mcp_clients.get(mcp_name, {})  # command、args、env 等
    }
]
```

### 3. 敏感信息处理

MCP 配置中可能包含敏感信息（API keys、tokens），需要：
- 在快照时脱敏（移除 env 中的敏感字段）
- 或者在审核详情中不显示敏感信息
- 收藏时提示用户需要重新配置敏感信息

---

## 总结

**当前状态**：
- ❌ 提交审核时只保存 3 个基本字段
- ❌ 缺失 6 个 MD 文件内容
- ❌ 缺失完整的 Agent 配置
- ❌ Skills/MCP 没有被正确保存和安装

**修复后**：
- ✅ 提交时保存完整快照
- ✅ 收藏时硬拷贝所有内容
- ✅ 每个工作区完全独立
- ✅ 修改互不影响
