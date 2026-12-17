# StopAgentChat

停止一轮正在进行（`processing`）的对话，向 Agent 发停止信号。用于会话长时间卡在 `processing` 无响应时的兜底干预。

- 网关超时：30 秒

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `SessionId` | String | 是 | 要停止的会话 |

## 出参

`Data.StopState`：

| 值 | 含义 | 后续动作 |
| --- | --- | --- |
| `stopped` | Agent 已彻底停下，平台已同步把会话重置为 `ready`；会话本就非 `processing` 时也直接返回此值 | [QuerySessionDetail](QuerySessionDetail.md) 的 `Status` 应为 `ready`，可直接刷新 |
| `finalizing` | Agent 仍在协作式收尾（写完当前块、落库、关闭流），会话此刻可能仍是 `processing` | 轮询 `QuerySessionDetail.Status` 至 `ready` 才算真正停下 |

`StopState` 是停止信号的即时回执，停止是否最终生效以 `QuerySessionDetail.Status` 为准：`finalizing` 时会话尚未落到 `ready`。

## 使用场景

会话长时间卡在 `processing` 无响应时调用。无响应的判定条件（满足其一即视为卡死）：

1. **整轮超时**：一轮对话发起后长时间未结束，经验阈值约 10 分钟。
2. **无新消息**：一轮对话发起后长时间没有新 message 输出，经验阈值约 3~5 分钟。借助 [ListMessageBySession](ListMessageBySession.md)（`Direction=BACKWARD` + `Limit=1` 取最新一条）看末条 `CreateTimestamp`：会话仍 `processing` 但距最新消息已超过该窗口即命中。

处理流程：

1. `QuerySessionDetail` 确认 `Status=processing`。
2. 命中上面任一卡死条件 → `StopAgentChat --SessionId <SessionId>`。
3. 看 `Data.StopState`：`stopped` 直接完成；`finalizing` 则轮询 `QuerySessionDetail.Status` 至 `ready`（协作式收尾通常很快；持续不落 `ready` 说明 Agent 侧异常，按 `RequestId` 上报）。

会话非 `processing` 时调用直接返回 `stopped`，可安全重复调用。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Session.NotExists` | 会话不存在或不属于当前身份 | 确认 SessionId |
| `MaaS.Agent.RuntimeNotExists` | Agent 运行时配置缺失 | 确认账号下 Agent 运行时已配置 |

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind StopAgentChat --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SessionId '<SessionId>'
```
