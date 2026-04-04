# 📊 SSE 流式架构完整分析

## 1. 系统架构概览

```
User Input
    ↓
Frontend (React/TypeScript)
    ↓ customFetch() 
POST /api/v1/user/chat (with workspace_id, session_id)
    ↓
Backend (FastAPI)
    ↓ chat.py send_message()
POST /api/agents/{agent_id}/console/chat (CoPaw API)
    ↓
CoPaw Runner
    ↓ console/channel.py stream_one()
SSE Stream (text/event-stream)
    ↓ TaskTracker (background queue management)
    ↓
Frontend receives SSE events
    ↓ AgentScopeRuntimeResponseBuilder (JSON parsing)
    ↓
UI Rendering
```

---

## 2. 用户输入接口（frontend → backend）

### 2.1 前端发送消息格式

**文件**: `/root/cowork-sundray/frontend/src/api/modules/user/chat.ts`

```typescript
chatApi.sendMessage = async (workspaceId, sessionId, input) => {
  return fetch('/api/v1/user/chat', {
    method: 'POST',
    headers: buildHeaders('POST'),
    body: JSON.stringify({
      workspace_id: workspaceId,
      session_id: sessionId,
      input: [{ 
        role: 'user', 
        content: [{ type: 'text', text: input }] 
      }],
    }),
  });
}
```

### 2.2 后端请求 Schema

**文件**: `/root/cowork-sundray/backend/app/schemas/chat.py`

```python
class ChatRequest(BaseModel):
    workspace_id: int
    session_id: int
    input: list[dict]  # [{ role, content }]
```

### 2.3 实际前端请求构造（customFetch）

**文件**: `/root/cowork-sundray/frontend/src/pages/user/Chat/index.tsx` 第265行

```typescript
const customFetch = async (data) => {
  const requestBody = {
    workspace_id: workspaceId,      // int
    session_id: platformId,         // int（数字 ID）
    input: rewrittenInput,          // 最后一条消息
    stream: true,
    ...biz_params,
  };

  // 调用平台后端
  const response = await fetch('/api/v1/user/chat', {
    method: 'POST',
    headers,
    body: JSON.stringify(requestBody),
    signal: data.signal,
  });

  // tee 流以支持并行处理
  const [uiStream, cacheStream] = response.body.tee();
  persistStreamSession(uiSessionId, cacheStream);
  
  return new Response(uiStream, {...});
}
```

---

## 3. SSE 事件数据格式

### 3.1 SSE 传输格式（文本协议）

```
data: {JSON object}\n\n
data: {JSON object}\n\n
...
```

**关键处理**:
- `/root/cowork-sundray/CoPaw/src/copaw/app/channels/console/channel.py` 第400-411行

```python
if hasattr(event, "model_dump_json"):
    data = event.model_dump_json()
elif hasattr(event, "json"):
    data = event.json()
else:
    data = json.dumps({"text": str(event)})

yield f"data: {data}\n\n"
```

### 3.2 事件 JSON 结构（AgentScope Runtime格式）

每个事件都是一个完整的 JSON 对象，包含以下关键字段：

```json
{
  "object": "response" | "message",
  "status": "Created" | "Running" | "Completed" | "Failed" | "Canceled",
  "type": "message_delta" | "message_start" | "message_stop",
  "created_at": 1234567890,
  "id": "event-uuid",
  "output": [
    {
      "type": "MESSAGE",
      "role": "assistant",
      "name": "Agent Name",
      "content": [
        {
          "type": "text",
          "text": "输出文本"
        }
      ],
      "id": "msg-uuid",
      "metadata": {}
    }
  ]
}
```

### 3.3 事件类型分类

#### 类型1: Response 事件（Agent 执行进度）

```json
{
  "object": "response",
  "status": "Running",
  "id": "run-123",
  "created_at": 1234567890,
  "output": []
}
```

- `status` 可以是：
  - `"Created"` - 开始前
  - `"Running"` - 执行中
  - `"Completed"` - 成功完成
  - `"Failed"` - 执行失败
  - `"Canceled"` - 用户取消

#### 类型2: Message 事件（实际消息内容）

```json
{
  "object": "message",
  "status": "Completed",
  "type": "message_start" | "message_delta" | "message_stop",
  "id": "msg-456",
  "created_at": 1234567890,
  "content": [
    {
      "type": "text",
      "text": "文本内容"
    },
    {
      "type": "thinking",
      "thinking": "Agent 的思考过程"
    },
    {
      "type": "tool_use",
      "id": "tool-call-123",
      "name": "function_name",
      "input": {"param": "value"}
    }
  ]
}
```

### 3.4 消息内容类型（content parts）

```python
# From console/channel.py 和 base channel 类定义
ContentType = {
    'TEXT': 'text',           # 文本内容
    'IMAGE': 'image',         # 图片 URL
    'VIDEO': 'video',         # 视频 URL
    'AUDIO': 'audio',         # 音频数据
    'FILE': 'file',           # 文件引用
    'REFUSAL': 'refusal',     # LLM 拒绝响应
    'THINKING': 'thinking',   # Agent 思考过程
    'TOOL_USE': 'tool_use',   # 工具调用请求
}
```

#### 文本消息示例
```json
{
  "type": "text",
  "text": "这是 AI 的回复"
}
```

#### 工具调用示例
```json
{
  "type": "tool_use",
  "id": "call_abc123",
  "name": "search_web",
  "input": {
    "query": "Python 最佳实践",
    "max_results": 5
  }
}
```

#### 思考过程示例
```json
{
  "type": "thinking",
  "thinking": "让我分析一下这个问题..."
}
```

---

## 4. 后端处理流程（FastAPI → CoPaw）

### 4.1 聊天接口（/api/v1/user/chat）

**文件**: `/root/cowork-sundray/backend/app/api/v1/user/chat.py` 第22-141行

```python
@router.post("")
async def send_message(
    body: ChatRequest,
    request: Request,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """发送消息（SSE 流式响应）"""
    copaw_client = request.app.state.copaw_client

    # 1. 校验 workspace 和 session 归属
    ws_result = await db.execute(
        select(BusinessWorkspace).where(
            BusinessWorkspace.id == body.workspace_id,
            BusinessWorkspace.user_id == principal.user_id
        )
    )
    workspace = ws_result.scalar_one_or_none()
    if not workspace:
        raise NotFoundException("工作区不存在")

    # 2. 校验 session 归属
    sess_result = await db.execute(
        select(Session).where(
            Session.id == body.session_id,
            Session.workspace_id == body.workspace_id,
            Session.status == 'active'
        )
    )
    session = sess_result.scalar_one_or_none()

    # 3. 构建 CoPaw AgentRequest
    copaw_request = {
        "input": body.input,
        "session_id": session.copaw_session_id,        # UUID
        "user_id": session.copaw_user_id,              # platform_user_id
        "channel": "console",
        "stream": True,
        "reconnect": False,
    }

    # 4. 处理元数据（IM 会话标记、授权等）
    meta = {}
    if session.session_source_type != "web":
        chatid = session.copaw_session_id.replace("wecom:group:", "").replace("wecom:", "")
        meta["wecom_chatid"] = chatid

    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header:
        meta["dc_platform_authorization"] = auth_header
        wrote_dc_auth_file = write_dc_platform_authorization_file(...)

    if meta:
        copaw_request["meta"] = meta

    # 5. 调用 CoPaw 流式接口
    copaw_response = await copaw_client.chat_stream(
        workspace.copaw_agent_id, 
        copaw_request
    )

    # 6. 透传 SSE 流
    async def event_generator():
        try:
            async for chunk in copaw_response.aiter_bytes():
                yield chunk
        except Exception as e:
            logger.error(f"SSE stream error: {e}")
            yield f"data: {{\"error\": \"{str(e)}\"}}\n\n".encode()
        finally:
            await copaw_response.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
```

### 4.2 CoPaw 客户端（stream_request）

**文件**: `/root/cowork-sundray/backend/app/services/copaw_client.py` 第62-76行

```python
async def _stream_request(self, method: str, path: str, **kwargs) -> httpx.Response:
    """流式请求（SSE）— 使用 stream=True 实现真正的增量流式传输"""
    # 合并 headers
    if 'headers' in kwargs:
        merged_headers = {**self._build_default_headers(), **kwargs['headers']}
        kwargs['headers'] = merged_headers

    try:
        request = self._stream_client.build_request(method, path, **kwargs)
        response = await self._stream_client.send(request, stream=True)
        response.raise_for_status()
        return response
    except Exception as e:
        logger.error(f"CoPaw stream error: {str(e)}")
        raise CoPawSyncException(f"CoPaw 流式请求失败: {str(e)}")

async def chat_stream(self, agent_id: str, request_body: dict) -> httpx.Response:
    """POST /api/agents/{agent_id}/console/chat -> SSE stream"""
    return await self._stream_request("POST", f"/api/agents/{agent_id}/console/chat", json=request_body)
```

---

## 5. CoPaw Runner 处理流程

### 5.1 AgentRunner.query_handler（主处理入口）

**文件**: `/root/cowork-sundray/CoPaw/src/copaw/app/runner/runner.py` 第327-520行

```python
async def query_handler(self, msgs, request: AgentRequest = None, **kwargs):
    """Handle agent query"""
    
    # 1. 初始化 Sandbox
    await self._ensure_sandbox()
    
    # 2. 加载会话状态
    await self.session.load_session_state(
        session_id=session_id,
        user_id=user_id,
        agent=agent,
    )
    
    # 3. 重建系统 prompt
    agent.rebuild_sys_prompt()
    
    # 4. 流式执行 Agent
    async for msg, last in stream_printing_messages(
        agents=[agent],
        coroutine_task=agent(msgs),
    ):
        yield msg, last  # 生成流式消息
```

### 5.2 Console Channel stream_one（SSE 生成）

**文件**: `/root/cowork-sundray/CoPaw/src/copaw/app/channels/console/channel.py` 第319-412行

```python
async def stream_one(self, payload: Any) -> AsyncGenerator[str, None]:
    """Process one payload and yield SSE-formatted events"""
    
    # 1. 构建 AgentRequest
    request = self.build_agent_request_from_native(payload)
    
    # 2. 执行 Agent（产生事件流）
    async for event in self._process(request):
        event_count += 1
        obj = getattr(event, "object", None)      # "response" | "message"
        status = getattr(event, "status", None)   # "Running" | "Completed"
        ev_type = getattr(event, "type", None)    # "message_delta" 等
        
        # 3. 提取媒体消息（图片等）
        if (event.object == "response" and event.status == RunStatus.Completed):
            for message in event.output:
                media_message = await self._extract_media_message(message)
                if media_message:
                    event.output.append(media_message)
        
        # 4. 转换为 JSON
        if hasattr(event, "model_dump_json"):
            data = event.model_dump_json()
        elif hasattr(event, "json"):
            data = event.json()
        else:
            data = json.dumps({"text": str(event)})
        
        # 5. 发送 SSE 格式
        yield f"data: {data}\n\n"
        
        # 6. 转发到 WeChat/企微
        if obj == "message" and status == RunStatus.Completed:
            await wecom_channel.send_content_parts(...)
```

### 5.3 TaskTracker（后台队列管理）

**文件**: `/root/cowork-sundray/CoPaw/src/copaw/app/runner/task_tracker.py`

```python
class TaskTracker:
    """Per-workspace tracker: run_key -> RunState
    
    - 每个 run_key（chat_id）有独立的 event buffer 和 subscriber queues
    - Producer 广播 SSE events 到所有 subscriber queues
    - Reconnect 时，新 subscriber 先收到历史 buffer（续接）
    """
    
    async def attach_or_start(
        self,
        run_key: str,              # chat_id
        payload: Any,
        stream_fn: Callable,       # console_channel.stream_one
    ) -> tuple[asyncio.Queue, bool]:
        """Start new run or attach to existing one"""
        
        # 如果 run 已在执行，新 subscriber 获得历史 buffer + 新事件
        # 否则启动新的 producer task
        
        async def _producer() -> None:
            try:
                async for sse in stream_fn(payload):
                    # 同步广播到所有 queues
                    async with tracker.lock:
                        run.buffer.append(sse)
                        for q in run.queues:
                            q.put_nowait(sse)
            finally:
                # 标记完成
                for q in run.queues:
                    q.put_nowait(_SENTINEL)
        
        run.task = asyncio.create_task(_producer())
        return my_queue, True
```

---

## 6. 前端 SSE 解析流程

### 6.1 前端接收 SSE 流

**文件**: `/root/cowork-sundray/frontend/src/pages/user/Chat/index.tsx` 第206-262行

```typescript
const persistStreamSession = useCallback(
  (sessionId: string, readableStream: ReadableStream<Uint8Array>) => {
    // 使用 AgentScope 的响应构建器
    const responseBuilder = new AgentScopeRuntimeResponseBuilder({
      id: '', status: AgentScopeRuntimeRunStatus.Created, created_at: 0,
    });

    void (async () => {
      let cached = [...initialMessages];
      try {
        // 逐个处理 SSE 事件
        for await (const chunk of Stream({ readableStream })) {
          let data: unknown;
          try { 
            data = JSON.parse(chunk.data);  // 解析 JSON
          } catch { 
            continue; 
          }

          // 使用构建器处理事件，累积响应
          const response = responseBuilder.handle(data as never) as any;
          const isFinal = isFinalStatus(response.status);
          const hasOutput = hasRenderableOutput(response);

          // 如果有输出或状态改变，更新 UI
          let nextData: any = null;
          if (hasOutput) {
            nextData = { ...response };
          } else if (isFinal && prevData) {
            nextData = { ...prevData, status: response.status ?? prevData.status };
          }

          if (nextData) {
            const assistantMsg = {
              id: assistantId, 
              role: 'assistant',
              cards: [{ 
                code: 'AgentScopeRuntimeResponseCard', 
                data: nextData 
              }],
              msgStatus: isFinal ? 'finished' : 'generating',
            };
            
            // 更新本地缓存
            cached = [...cached, assistantMsg];
            await persistSessionMessages(sessionId, cached);
          }
          
          if (!isFinal) continue;
        }
      } catch (e) {
        console.error('[persistStreamSession] error:', e);
      }
    })();
  },
  [persistSessionMessages],
);
```

---

## 7. 关键代码位置速查表

| 功能 | 文件 | 行号 |
|------|------|------|
| 前端发送消息 API | `/frontend/src/api/modules/user/chat.ts` | 12-22 |
| 前端 customFetch | `/frontend/src/pages/user/Chat/index.tsx` | 265-356 |
| 后端聊天接口 | `/backend/app/api/v1/user/chat.py` | 22-141 |
| CoPaw 客户端 stream | `/backend/app/services/copaw_client.py` | 62-76, 148-150 |
| CoPaw Runner | `/CoPaw/src/copaw/app/runner/runner.py` | 327-520 |
| Console Channel stream | `/CoPaw/src/copaw/app/channels/console/channel.py` | 319-412 |
| SSE JSON 生成 | `/CoPaw/src/copaw/app/channels/console/channel.py` | 400-411 |
| TaskTracker | `/CoPaw/src/copaw/app/runner/task_tracker.py` | 全文 |
| 前端 SSE 解析 | `/frontend/src/pages/user/Chat/index.tsx` | 206-262 |

---

## 8. 实际 SSE 事件序列示例

```
# 1. 响应开始
data: {
  "object": "response",
  "status": "Created",
  "id": "run-001",
  "created_at": 1712000000,
  "output": []
}

# 2. 消息开始
data: {
  "object": "message",
  "type": "message_start",
  "id": "msg-001",
  "role": "assistant",
  "created_at": 1712000001,
  "content": []
}

# 3. 文本增量
data: {
  "object": "message",
  "type": "message_delta",
  "id": "msg-001",
  "created_at": 1712000002,
  "delta": {
    "content": [
      {
        "type": "text",
        "text": "让我"
      }
    ]
  }
}

# 4. 思考过程
data: {
  "object": "message",
  "type": "message_delta",
  "id": "msg-001",
  "created_at": 1712000003,
  "delta": {
    "content": [
      {
        "type": "thinking",
        "thinking": "分析这个问题..."
      }
    ]
  }
}

# 5. 工具调用
data: {
  "object": "message",
  "type": "message_delta",
  "id": "msg-001",
  "created_at": 1712000004,
  "delta": {
    "content": [
      {
        "type": "tool_use",
        "id": "call-001",
        "name": "search_web",
        "input": {"query": "Python"}
      }
    ]
  }
}

# 6. 消息完成
data: {
  "object": "message",
  "type": "message_stop",
  "id": "msg-001",
  "created_at": 1712000005,
  "status": "Completed"
}

# 7. 响应完成
data: {
  "object": "response",
  "status": "Completed",
  "id": "run-001",
  "created_at": 1712000006,
  "output": [
    {
      "type": "MESSAGE",
      "role": "assistant",
      "content": [
        {"type": "text", "text": "让我分析..."}
      ]
    }
  ]
}
```

---

## 9. 引入"LLM 输出结构化 JSON → 前端识别 → 渲染动态表单"的可行性

### ✅ 完全可行的原因

1. **现有 content 部分机制**：SSE 事件的 `content` 数组已支持多种类型（text, tool_use, thinking 等）
   
2. **可扩展的 content type**：只需定义新的 content 类型（如 `"form_json"` 或 `"structured_data"`）
   
3. **AgentScope 构建器灵活**：前端的 `AgentScopeRuntimeResponseBuilder` 已能处理任意 JSON 对象
   
4. **现有流式处理完整**：从消息生成到 UI 更新的完整链路已建立

### 📋 实施方案

**方案 1：新增 content type**

```json
// SSE 事件中的 message_delta
{
  "object": "message",
  "type": "message_delta",
  "delta": {
    "content": [
      {
        "type": "structured_data",  // 新增类型
        "schema": {
          "type": "object",
          "properties": {
            "name": {"type": "string", "title": "姓名"},
            "age": {"type": "number", "title": "年龄"},
            "email": {"type": "string", "title": "邮箱"}
          }
        },
        "initial_values": {...}
      }
    ]
  }
}
```

**方案 2：Tool-use 增强（现有机制利用）**

```json
{
  "type": "tool_use",
  "id": "form-001",
  "name": "render_form",
  "input": {
    "form_schema": {...},
    "initial_values": {...}
  }
}
```

**方案 3：扩展 Message 类型**

在 CoPaw Runner 中定义新的 MessageType，在 console channel 中生成包含表单定义的消息。

### 🔧 前端集成步骤

1. 注册新的 content card 处理器（在 AgentScopeRuntimeWebUI 中）
2. 定义表单渲染组件
3. 在 `persistStreamSession` 中检测并缓存表单数据
4. 触发 UI 更新时，同步渲染表单

---

## 10. 总结

本架构完整支持引入**结构化 JSON 表单渲染**，只需在现有流程中：
1. 定义新的 content type（或利用 tool_use）
2. 在 Agent 端生成结构化数据
3. 在前端注册对应的 card 渲染器
4. 完整的流式处理链路可直接复用

