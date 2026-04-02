# Workspace 分享机制设计漏洞分析

## 漏洞 1：模板直用（template_direct）也受影响

**发现**：代码中有两种使用模板的方式：
- `personal_instance`（收藏）：创建独立副本，用户可修改
- `template_direct`（直用）：临时使用，不可修改

**问题**：
- 模板直用也调用 `sync_workspace_from_template()`
- 同样受 config_snapshot 不完整的影响
- 直用模式下也会创建本地目录和文件

**代码位置**：`workspace_service.py:30-113`

**影响**：修复方案需要同时覆盖两种模式

---

## 漏洞 2：Skills/MCP 的 ID 引用问题

**问题**：快照保存的是 `skill_id` 和 `mcp_id`，这是引用而非快照。

**风险场景**：
1. 用户分享工作区，快照保存 `skill_id=5`（某个 Python 分析工具）
2. 管理员删除 Skill #5
3. 管理员创建新 Skill #5（完全不同的工具）
4. 用户 B 收藏模板 → 安装了错误的 skill

**根本问题**：
- Skill 定义存在平台的 `skills` 表中
- 快照只保存 ID，不保存 Skill 的实际代码和配置
- 如果 Skill 被删除或修改，快照失效

**可能的解决方案**：
1. **完全快照**：保存 Skill 的代码、配置、依赖（类似 Docker 镜像）
2. **版本锁定**：Skill 表增加版本管理，禁止删除已被引用的版本
3. **内联化**：将 Skill 配置完全展开到 agent.json 的 tools 中

**推荐**：方案 3（内联化），因为：
- 不需要修改 Skill 表结构
- 快照完全自包含
- 不依赖外部引用

---

## 漏洞 3：MCP 敏感信息泄露

**问题**：MCP 配置包含 API keys、tokens 等敏感信息。

**风险场景**：
1. 用户 A 配置 MCP，env 中包含 `OPENAI_API_KEY=sk-xxx`
2. 提交审核，快照保存了完整配置（包括 API key）
3. 管理员审核通过
4. 用户 B 收藏模板 → 获得了用户 A 的 API key
5. 用户 B 可以使用用户 A 的额度

**修复方案**：

### 方案 A：提交时脱敏
```python
# 在 reviews.py 提交审核时
mcp_clients = agent_config.get("mcp", {}).get("clients", {})
for client_name, client_config in mcp_clients.items():
    if "env" in client_config:
        # 脱敏：移除敏感字段
        sensitive_keys = ["API_KEY", "TOKEN", "SECRET", "PASSWORD"]
        client_config["env"] = {
            k: "***REMOVED***" if any(s in k.upper() for s in sensitive_keys) else v
            for k, v in client_config["env"].items()
        }
```

### 方案 B：收藏时提示
- 收藏时检测到脱敏字段，提示用户需要重新配置
- 提供配置向导

**推荐**：方案 A + 方案 B 组合

---

## 漏洞 4：MEMORY.md 隐私泄露

**问题**：MEMORY.md 包含用户的个人记忆和对话历史。

**风险场景**：
1. 用户 A 使用工作区，MEMORY.md 记录了：
   - 个人信息（姓名、公司、项目）
   - 对话历史
   - 工作习惯
2. 用户 A 分享工作区
3. 用户 B 收藏后看到了用户 A 的所有记忆

**修复方案**：

### 方案 A：不快照 MEMORY.md
```python
# 在 reviews.py 提交审核时
for filename, key in [
    ("PROFILE.md", "profile_md"),
    ("SOUL.md", "soul_md"),
    ("AGENTS.md", "agents_md"),
    ("BOOTSTRAP.md", "bootstrap_md"),
    ("HEARTBEAT.md", "heartbeat_md"),
    # 不包含 MEMORY.md
]:
```

### 方案 B：提交前清空
- 提交审核时自动清空 MEMORY.md
- 或提示用户手动清理

**推荐**：方案 A（不快照）

---

## 漏洞 5：docs/ 目录的用户文件

**问题**：`docs/` 目录包含用户上传的文档，可能包含敏感信息。

**风险场景**：
1. 用户 A 在 docs/ 上传了公司内部文档、客户资料
2. 分享工作区
3. 用户 B 收藏后获得了这些文档

**修复方案**：

### 方案 A：不快照 docs/ 目录
- 收藏时创建空的 docs/ 目录

### 方案 B：提交时提示
- 提交审核前，列出 docs/ 中的文件
- 让用户确认是否包含敏感信息

**推荐**：方案 A（不快照）

---

## 漏洞 6：模板升级机制缺失

**问题**：用户收藏模板后，无法升级到新版本。

**场景**：
1. 用户 B 收藏了模板 v1
2. 管理员发布模板 v2（修复了 bug、添加了新功能）
3. 用户 B 想升级到 v2，但没有 API

**当前代码**：没有升级功能

**需要补充的 API**：

```python
# POST /api/v1/workspaces/{workspace_id}/upgrade
async def upgrade_workspace(workspace_id: int, target_version: int = None):
    """
    升级工作区到模板的新版本
    
    策略：
    1. 保留用户的自定义修改（如果有）
    2. 只更新模板部分
    3. 或提供"重置为模板"选项（丢弃用户修改）
    """
```

**升级策略**：
- **保守升级**：只更新 MD 文件和配置，保留用户的 skills/MCPs
- **完全重置**：丢弃所有用户修改，完全同步模板

---

## 漏洞 7：审核通过后无法撤回

**问题**：审核通过后发现问题，无法撤回。

**场景**：
1. 用户 A 提交审核
2. 管理员审核通过
3. 发现快照中包含敏感信息或有 bug
4. 已经有 10 个用户收藏了

**当前代码**：`PlazaTemplate.status` 只有 'draft', 'published', 'offline', 'deleted'

**修复方案**：
- 使用 'offline' 状态下线模板
- 下线后：
  - 新用户无法收藏
  - 已收藏的工作区不受影响
  - 模板仍然可见但标记为"已下线"

**需要补充的 API**：
```python
# POST /api/v1/admin/templates/{template_id}/offline
async def offline_template(template_id: int, reason: str):
    """下线模板"""
```

---

## 漏洞 8：Skills 配置参数缺失

**问题**：当前 skill_snapshots 只保存 ID 和版本，没有保存配置参数。

**场景**：
1. 用户 A 安装了 "代码分析" skill，配置了特定的规则
2. 提交审核，快照只保存了 `skill_id=5, version=1.0`
3. 用户 B 收藏模板，安装了 skill #5，但没有用户 A 的配置

**修复方案**：
从 agent.json 的 `tools.custom_tools` 中读取 skill 的完整配置：

```python
# 在 reviews.py 提交审核时
agent_config = await copaw_client.get_agent(workspace.copaw_agent_id)
custom_tools = agent_config.get("tools", {}).get("custom_tools", {})

skill_snapshots = []
for binding in skill_bindings:
    skill_name = f"skill_{binding.skill_id}"  # 假设命名规则
    skill_config = custom_tools.get(skill_name, {})
    
    skill_snapshots.append({
        "skill_id": binding.skill_id,
        "version": binding.installed_version,
        "relation_type": binding.relation_type,
        "config": skill_config  # 保存完整配置
    })
```

---

## 总结：需要补充的修复

### 高优先级（安全相关）

1. **MCP 敏感信息脱敏**（漏洞 3）
2. **MEMORY.md 不快照**（漏洞 4）
3. **docs/ 目录不快照**（漏洞 5）

### 中优先级（功能完整性）

4. **Skills 配置参数保存**（漏洞 8）
5. **Skills/MCP ID 引用问题**（漏洞 2）- 考虑内联化
6. **模板升级 API**（漏洞 6）

### 低优先级（运营需求）

7. **模板下线功能**（漏洞 7）
8. **模板直用模式验证**（漏洞 1）- 确保修复方案覆盖
