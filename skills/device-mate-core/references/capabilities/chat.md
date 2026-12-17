# 对话与会话能力

阿里云设备智能管家的对话式交互能力：用 `AgentChat` 以自然语言驱动 agent 完成设备诊断等操作，配套会话管理与卡死停止。业务流程层编排与意图路由的对话兜底均复用本能力，路由与兜底规则见入口文档。

调用方式见 [../connectors/mcp.md](../connectors/mcp.md)，各 API 的参数契约与调用示例见 [../apis/overview.md](../apis/overview.md) 与 `../apis/<Action>.md`。

覆盖 Action：`AgentChat` / `StopAgentChat` / `CreateSession` / `ListSession` / `QuerySessionDetail` / `ListMessageBySession` / `DeleteSession`。

## 对话（AgentChat）

- 新开会话：调用 `AgentChat`，`Query` 填用户问题。
- 延续上下文：调用 `AgentChat`，传已有 `SessionId` 与本轮 `Query`。
- 携带附件：按 [file-upload.md](file-upload.md) 以 `BizScene=chat_query_attachment` 上传，取得 `FileKey` 后传 `Attachments=[{"FileKey":"<FileKey>"}]`。

回复正文在 `Data.Reply.Content`，本次会话在 `Data.SessionId`。

单次对话服务端最长处理 600 秒，两层调用超时要求见 [../connectors/mcp.md](../connectors/mcp.md) 的「长耗时 API 的超时」一节与 [AgentChat.md](../apis/AgentChat.md) 的调用示例。调用被提前中断、服务端仍在处理时，用 `ListMessageBySession` 按 `SessionId` 取回结果。同一会话同一时刻只允许一次对话，并发发起返回 `MaaS.Session.Busy`。

## 会话管理

| API | 请求参数与用途 |
| --- | --- |
| `CreateSession` | 无参数，新建会话，返回 `Data=SessionId` |
| `ListSession` | `PageNo=1`、`PageSize=20`；可传 `TitleKeyword` 搜索会话 |
| `QuerySessionDetail` | 传 `SessionId`，查询会话详情与产出文件 |
| `ListMessageBySession` | 传 `SessionId`、`Limit=20`、`Direction=BACKWARD`，取最新消息 |
| `DeleteSession` | 传 `SessionId`，删除会话 |

`ListMessageBySession` 翻页：把上一次响应的 `Data.NextSeqId` 传给 `StartSeqId`，`Data.HasMore` 为 false 时停止。

取最终回复：一轮以同一 `ReactId` 的 `react`/`end` 为结束标志，最终回复是紧邻其前的 `reply`/`full`（同 `ReactId` 内 `SeqId` 最大）；`reply` 含中间进度，同轮会有多条。可先看 `QuerySessionDetail` 的 `Status`——`processing` 本轮未结束勿取，`ready` 才可取最终回复，`pending_interaction` 表示在等用户回复 `event`。详见 [../apis/ListMessageBySession.md](../apis/ListMessageBySession.md)。

## 停止卡死的对话（StopAgentChat）

会话长时间停在 `processing` 无响应时，调用 `StopAgentChat`，传 `SessionId` 停止本轮对话。

无响应判定（满足其一）：一轮发起后约 10 分钟未结束；或约 3~5 分钟无新消息（`ListMessageBySession` 取最新一条看 `CreateTimestamp`）。

返回 `Data.StopState`：`stopped` 已彻底停下、`finalizing` 仍在协作式收尾。**停止是否生效以 `QuerySessionDetail.Status` 为准**：`stopped` 后会话应为 `ready`；`finalizing` 时轮询 `QuerySessionDetail.Status` 至 `ready` 才算真正停下。会话非 `processing` 时调用直接返回 `stopped`，可安全重复调用。详见 [../apis/StopAgentChat.md](../apis/StopAgentChat.md)。

## 订阅与额度限制

对话同样受订阅与额度限制；额度预检与订阅类失败解释见 [billing.md](billing.md)。
