# 02 — Worker 隔离设计

## 2.1 隔离边界矩阵

| 资源 | 隔离方式 | 代码位置 | 说明 |
|------|----------|----------|------|
| `config.json` (agent 注册表) | **独立** | `CoPaw/src/copaw/config/utils.py` `load_config()` | 每个 worker 的 WORKING_DIR 不同 |
| `copaw.log` | **独立** | `CoPaw/src/copaw/app/_app.py:161` | 写入各自 WORKING_DIR |
| `active_model.json` | **独立** | `SECRET_DIR/providers/active_model.json` | 每个 worker 独立全局模型 |
| asyncio 事件循环 | **独立** | 进程级 | 每个 worker 独立 Python 进程 |
| `LLMRateLimiter` | **独立** | `rate_limiter.py:200` 全局变量 `_global_limiter` | 进程级单例，天然隔离 |
| `_global_sandbox_init_lock` | **独立** | `runner.py:66` `threading.Lock()` | 进程级，天然隔离 |
| `MultiAgentManager._lock` | **独立** | `multi_agent_manager.py:30` `asyncio.Lock()` | 事件循环级，天然隔离 |
| `ProviderManager` | **独立** | `provider_manager.py` `_instance` | 进程级单例，需广播同步配置 |
| `LocalModelManager` | **独立** | 进程级单例 | 各 worker 独立管理本地模型 |
| `ToolGuardEngine` | **独立** | `engine.py` `_engine_instance` | 进程级单例，天然隔离 |
| `/data/workspaces/` 目录 | **共享** | `workspace_service.py:31` `WORKSPACE_ROOT` | 所有 worker 读写同一文件系统 |
| Docker sandbox 容器 | **独立** | 每个 agent 独立容器 | 由所在 worker 管理 |
| ContextVar (workspace_dir 等) | **独立** | `config/context.py` | 协程级，天然隔离 |

## 2.2 COPAW_WORKING_DIR 隔离

每个 worker 通过环境变量 `COPAW_WORKING_DIR` 指定独立工作目录：

```
Worker #0: COPAW_WORKING_DIR=/root/.copaw_instance_0/
  ├── config.json          ← 仅包含该 worker 托管的 agent
  ├── copaw.log
  └── secrets/
      └── providers/
          ├── builtin/     ← Provider 配置（通过广播同步）
          ├── custom/
          └── active_model.json

Worker #1: COPAW_WORKING_DIR=/root/.copaw_instance_1/
  ├── config.json
  ├── copaw.log
  └── secrets/providers/...
```

CoPaw 的 `WORKING_DIR` 常量（`CoPaw/src/copaw/constant.py`）读取 `COPAW_WORKING_DIR` 环境变量。多进程天然隔离，**无需修改 CoPaw 代码**。

### config.json 隔离机制

**问题**：CoPaw 的 `POST /api/agents` 会执行 `load_config() → 添加 entry → save_config()`，这是非原子操作。多实例共享同一 config.json 会导致后写覆盖先写。

**解决**：每个实例独立 WORKING_DIR，各自维护 config.json。agent 通过 `POST /api/agents` 动态注册到目标实例的 config.json，其他实例不感知该 agent。

## 2.3 共享文件系统注意事项

`/data/workspaces/{org_id}/{workspace_id}/` 是所有 worker 共享的。安全性保证：

1. **亲和性保证**：同一个 agent 始终路由到同一个 worker（DB `copaw_instance_url` 记录），不会出现两个 worker 同时操作同一个 workspace 目录
2. **迁移期间**：agent 迁移时，先在新 worker 注册 → 更新 DB → 再从旧 worker 删除。旧 worker 删除 agent 后不再访问该目录
3. **后端直写**：`_sync_workspace_async()` 直接写文件到 workspace 目录（不经过 CoPaw），这部分在后端 BackgroundTasks 中执行，与 CoPaw worker 无关，不受池化影响

### workspace 目录结构（不变）

```
/data/workspaces/{org_id}/{workspace_id}/
  ├── agent.json           ← agent 配置
  ├── PROFILE.md           ← 系统提示词文件
  ├── SOUL.md
  ├── AGENTS.md
  ├── BOOTSTRAP.md
  ├── HEARTBEAT.md
  ├── MEMORY.md
  ├── skill.json           ← skill manifest
  ├── skills/              ← 解压的 skill 包
  ├── docs/                ← 用户文件
  └── sessions/            ← 会话状态 JSON
      └── {user_id}_{session_id}.json
```

### 原子文件写入

对于关键配置文件（agent.json、config.json、skill.json 等），使用原子写入模式避免写入中断导致文件损坏：

```python
import os
import tempfile

def atomic_write(path: Path, content: str):
    """原子写入：先写临时文件，再 os.replace() 替换"""
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=path.parent, suffix=".tmp"
    )
    try:
        with os.fdopen(tmp_fd, "w") as f:
            f.write(content)
        os.replace(tmp_path, path)
    except Exception:
        os.unlink(tmp_path)
        raise
```

适用场景：
- `_sync_workspace_async` 写入 agent.json
- 故障转移时写入目标 worker 的 config.json
- skill.json 更新

## 2.4 Docker Sandbox 隔离

每个 agent 的 sandbox 是独立的 Docker 容器，由所在 worker 的 `AgentRunner._init_sandbox()` 创建。

- **端口分配**：`_global_sandbox_init_lock`（`runner.py:66`）在进程内串行化容器创建。多 worker 进程间不共享此锁，但 Docker 端口分配由 Docker daemon 管理，不会冲突
- **容器命名**：包含 agent_id，全局唯一
- **TTL 管理**：每个 worker 独立管理自己 agent 的 sandbox TTL（`runner.py:167` `_sandbox_ttl_monitor`）

## 2.5 LLM 限流隔离

当前全局限流参数（`CoPaw/src/copaw/constant.py`）：
- `LLM_MAX_CONCURRENT = 10`（可通过 `COPAW_LLM_MAX_CONCURRENT_PER_WORKER` 覆盖）
- `LLM_MAX_QPM = 600`

池化后，每个 worker 通过 `COPAW_LLM_MAX_CONCURRENT_PER_WORKER` 环境变量独立限流。例如设 `COPAW_LLM_MAX_CONCURRENT_PER_WORKER=3`，5 个 worker 总并发上限 = 5 × 3 = 15。

**配置原则**：先确认上游 LLM Provider 的全局 rate limit（如 OpenAI Tier-1 ≈ 500 QPM），再按 worker 数等分。经验公式：`per_worker = floor(总 QPM / 60 / worker 数 / 单次平均耗时)`。如果某个 provider 被所有 worker 共享，需要适当降低 per-worker 值以避免超出上游限制。
