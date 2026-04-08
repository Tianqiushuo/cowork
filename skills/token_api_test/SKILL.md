---
name: token_api_test
description: "测试数字同事平台下发的 Authorization：从工作区 .dc_platform_authorization 读取令牌并向指定 HTTP 接口 POST JSON。用户说「测 token / 调测试接口 / t33 接口」时使用。"
metadata:
  builtin_skill_version: "1.0"
  copaw:
    emoji: "🔑"
---

# Token API 测试 Skill

用于验证当前会话是否已写入平台临时授权文件，并将 **完整 Authorization 字符串**（一般为 `Bearer <jwt>`）作为 JSON 字段发给业务测试接口。

## 前置条件

- 工作区根目录存在 **`.dc_platform_authorization`**（单文件单行，与 Web `POST /user/chat` 或企微 IM `im-auth` 写入方式一致）。
- 若文件不存在或为空，说明当前轮次没有平台 token，需先通过 **浏览器对话** 或 **已配置的数字同事企微链路** 发一条消息后再调用本脚本。

## 测试接口约定（默认）

与下列请求等价：

```bash
curl --location --request POST 'http://200.200.0.76/sd/index.php/test/t33' \
  --header 'Content-Type: application/json' \
  --data-raw '{"token":"<.dc_platform_authorization 全文>","coontent":"内容测试"}'
```

说明：对端字段名为 **`coontent`**（按现有测试接口拼写）。若后端改为 `content`，调用时使用参数 `--content-field content`。

## 脚本用法

**当前工作目录必须是工作区根**（与 `.dc_platform_authorization` 同级，CoPaw 执行 skill 时一般如此）。在仓库中自测示例：

```bash
cd /path/to/workspace/root
python /path/to/skills/token_api_test/scripts/test_token_api.py
```

若 skill 已落在工作区子目录 `token_api_test/`，仍在**工作区根**执行：

```bash
python token_api_test/scripts/test_token_api.py
```

常用参数：

| 参数 | 说明 |
|------|------|
| `--url` | 覆盖默认 POST 地址；也可用环境变量 `TOKEN_TEST_API_URL` |
| `--content` | 覆盖 JSON 里正文，默认 `内容测试` |
| `--content-field` | 正文字段名，默认 `coontent` |
| `--token-field` | token 字段名，默认 `token` |
| `--dry-run` | 只打印将发送的结构（token 脱敏），不请求 |

示例：

```bash
python token_api_test/scripts/test_token_api.py --content "hello"
python token_api_test/scripts/test_token_api.py --dry-run
```

## Agent 行为建议

1. 确认用户在/workspace 或工作区根目录执行，或 `cd` 到该目录。
2. 确保进程 CWD 为工作区根，否则读不到 `.dc_platform_authorization`。
3. 将脚本 **JSON 输出**原样或摘要反馈给用户；`http_status` 非 2xx 时说明对端报错或网络问题。

## 安全注意

- 脚本 **标准输出** 在成功时包含对端返回体，**不要**在日志中回显完整 `token`；`--dry-run` 已对 token 脱敏。
- 勿把生产 JWT 粘贴到聊天；本 skill 只读本地临时文件。
