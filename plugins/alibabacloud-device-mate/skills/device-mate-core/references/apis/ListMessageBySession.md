# ListMessageBySession

分页拉取会话的历史消息记录。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `SessionId` | String | 是 | |
| `StartSeqId` | Long | 否 | 分页起点（含边界）。`FORWARD` 返回 `SeqId >= StartSeqId`，`BACKWARD` 返回 `SeqId <= StartSeqId`；为空时 `FORWARD` 从最小开始、`BACKWARD` 从最新开始。翻页直接传上一次响应的 `NextSeqId` |
| `Limit` | Integer | 否 | 单页条数，默认 20，最大 200 |
| `Direction` | String | 否 | `FORWARD` 升序 / `BACKWARD` 降序（默认） |

## 出参

`Data`：`MessageList[]` / `NextSeqId` / `HasMore`。

`MessageList[]` 元素：`MessageId` / `SessionId` / `AgentId` / `UserId` / `Type` / `Stage` / `Role` / `ContentType` / `Content` / `CheckpointId` / `ReactId` / `SeqId` / `CreateTimestamp` / `Attachments[]`。

`Attachments[]` 元素：`FileKey` / `FileName` / `FileType` / `DownloadUrl`。

## 对客露出的消息类型

历史查询返回 `react` 消息的 `start` 和 `end` 阶段。其余消息只返回 `full` 阶段，不包含 `AgentChat` 的实时分片。

| `Type` | Role | `Stage` | 含义与对客内容 |
| --- | --- | --- | --- |
| `react` | system | `start` / `end` | 单轮推理起止，同一轮共享一个 `ReactId`；`end` 的 `Content`（JSON）带本轮 `status`：`finish` / `error` / `pending_interaction` / `cancelled` |
| `query` | user | `full` | 用户提问原文 |
| `thinking` | assistant | `full` | 模型思考。默认 `Content` 置空，租户开启详情模式时返回全文 |
| `tool_use` | assistant | `full` | 工具调用。默认 `Content` 只保留 `hint` 字段，详情模式返回完整 JSON |
| `tool_result` | assistant | `full` | 工具结果。默认 `Content` 只保留 `isSuccess` + `hint`，详情模式返回完整 JSON |
| `reply` | assistant | `full` | 模型文本输出，中间进度与最终回答共用（判定见下节） |
| `error` | system | `full` | 执行错误。默认 `Content` 只返回 `hint`，不含 `errorCode` / `errorMessage`，详情模式返回完整内容 |
| `event` | assistant | `full` | Agent→用户的结构化提问/事件（`Content` 为 JSON），出现后会话转 `pending_interaction` |
| `event_result` | user | `full` | 用户对 `event` 的回复 |

## 取一轮最终回复

- 一轮由同一 `ReactId` 的 `react`/`start` 与 `react`/`end` 界定，**出现 `react`/`end` 才代表本轮结束**。
- 最终回复 = 紧邻 `react`/`end` 之前那条 `reply`/`full`（同 `ReactId` 内 `SeqId` 最大的 `reply`/`full`）。`reply` 含中间进度，同一轮会出现多条 `reply`/`full`（ReAct 每次既出文本又调工具都产出一条中间 reply）。
- 联动 `QuerySessionDetail` 的 `Status` 判断本轮是否结束：
  - `processing`：本轮仍在推理，尚无 `react`/`end`，此时的 reply 可能是中间进度；轮询到状态变化再取。
  - `ready`：本轮已 `react`/`end`（`status` 为 `finish` 或 `error`）结束，取最靠近 `react`/`end` 的 `reply`/`full` 为最终回复。
  - `pending_interaction`：Agent 发出 `event` 在等用户回复，本轮未结束，末条是 `event`/`full`，需用户应答后才继续。

## 说明

`HasMore` 为 false 时停止翻页。宿主工具超时中断 `AgentChat` 后，先轮询 `QuerySessionDetail` 的 `Status` 至 `ready`，再用本接口按 `SessionId` 取回最终回复。

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind ListMessageBySession --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SessionId '<SessionId>' --Limit 20 --Direction BACKWARD
```

本例从最新消息开始倒序查询；翻页时增加 `--StartSeqId '<NextSeqId>'`，原样使用上次响应的 `NextSeqId`；`HasMore=false` 时停止。
