# 阿里云设备智能管家 API 总览

POP 产品码为 `ThingMind`，API 版本为 `2026-05-25`，采用 RPC 风格，使用 POST 请求。

每个 API 的参数表、出参结构与专属说明见本目录 `<Action>.md`。本页只放跨 API 的公共约定、索引与共享错误码。调用方式（阿里云 OpenAPI MCP `AlibabaCloud___CallCLI`）见 [../connectors/mcp.md](../connectors/mcp.md)。

## 公共约定

- **wire 参数名与出参字段名均为 PascalCase**（如 `Query` / `SessionId` / `Data.Reply.Content`）。
- **网关注入参数调用方不传**：`tenantId` / `userId` / `callerType` 按调用身份注入，`scopeType=app` / `scopeId` 为固定值。
- **统一响应信封**：`Success` / `RequestId` / `Code` / `Message` / `Data`。`CreateSession` 例外，仅返回 `Code` / `Message` / `Data`。
- **业务失败返回 HTTP 200 且 CLI 退出码 0**，`Success` 为 false，`Code` 为 POP 点分错误码，格式 `MaaS.<Scene>.<Reason>`，全段 PascalCase；判成功必须读 `Success`。

## API 索引

| API | 用途 | 文档 |
| --- | --- | --- |
| `AgentChat` | 向智能体提问，聚合成单次回复 | [AgentChat.md](AgentChat.md) |
| `StopAgentChat` | 停止卡在 `processing` 的对话 | [StopAgentChat.md](StopAgentChat.md) |
| `CreateSession` | 显式新建会话 | [CreateSession.md](CreateSession.md) |
| `ListSession` | 分页列出会话 | [ListSession.md](ListSession.md) |
| `QuerySessionDetail` | 会话详情与产出文件 | [QuerySessionDetail.md](QuerySessionDetail.md) |
| `ListMessageBySession` | 会话消息记录（分页） | [ListMessageBySession.md](ListMessageBySession.md) |
| `DeleteSession` | 删除会话 | [DeleteSession.md](DeleteSession.md) |
| `ListTaskScenes` | 业务场景与执行单元清单（任务入口） | [ListTaskScenes.md](ListTaskScenes.md) |
| `DescribeTaskScene` | 单场景详情与单元契约 | [DescribeTaskScene.md](DescribeTaskScene.md) |
| `CreateTask` | 创建业务任务 | [CreateTask.md](CreateTask.md) |
| `GetTask` | 任务计划视图与状态轮询 | [GetTask.md](GetTask.md) |
| `ListTasks` | 任务历史条件分页找回 | [ListTasks.md](ListTasks.md) |
| `ListTaskRounds` | 查询轮次列表 | [ListTaskRounds.md](ListTaskRounds.md) |
| `GetTaskRound` | 查询指定轮次和结果 | [GetTaskRound.md](GetTaskRound.md) |
| `TriggerTaskRound` | 立即触发周期任务 | [TriggerTaskRound.md](TriggerTaskRound.md) |
| `CancelTaskRound` | 取消指定轮次 | [CancelTaskRound.md](CancelTaskRound.md) |
| `RetryTaskRound` | 从原轮的可重试步骤继续 | [RetryTaskRound.md](RetryTaskRound.md) |
| `BatchGetTaskRunDownloadUrls` | 批量签发结果下载链接 | [BatchGetTaskRunDownloadUrls.md](BatchGetTaskRunDownloadUrls.md) |
| `ListTaskRuns` | 任务执行流水（游标翻页） | [ListTaskRuns.md](ListTaskRuns.md) |
| `GetTaskRun` | 单次执行记录详情 | [GetTaskRun.md](GetTaskRun.md) |
| `GetTaskRunDownloadUrl` | run 产物签名下载链接 | [GetTaskRunDownloadUrl.md](GetTaskRunDownloadUrl.md) |
| `CancelTask` | 取消任务止损 | [CancelTask.md](CancelTask.md) |
| `StopTask` | 停止定时/常驻任务（不可恢复） | [StopTask.md](StopTask.md) |
| `RetryTaskRun` | 按 RunId 重试当前尝试的兼容入口 | [RetryTaskRun.md](RetryTaskRun.md) |
| `GenerateFileUploadConfig` | 签发文件直传凭证与 FileKey | [GenerateFileUploadConfig.md](GenerateFileUploadConfig.md) |
| `GetFileUploadConstraints` | 上传类型与大小约束 | [GetFileUploadConstraints.md](GetFileUploadConstraints.md) |
| `GetSubscriptionOverview` | 订阅与额度总览 | [GetSubscriptionOverview.md](GetSubscriptionOverview.md) |

## 共享错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Request.ParamError` | 参数缺失或类型错误 | 修正参数，不重试 |
| `MaaS.Request.AuthError` | 身份校验失败 | 重新完成 OAuth 授权（见 [../connectors/mcp.md](../connectors/mcp.md)） |
| `MaaS.Request.Forbidden` | 无调用权限 | 请管理员为调用身份授予对应 Action 的权限 |
| `MaaS.Request.HighFrequent` | 触发限流 | 退避重试，上限 100 QPS |
| `MaaS.Session.NotExists` | 会话不存在或不属于当前身份 | 重新建会话 |
| `MaaS.Session.Busy` | 会话正在处理 | 等本次对话结束 |
| `MaaS.Session.InProcessing` | 会话处理中，不可删除 | 等结束或先停止 |
| `MaaS.Agent.NotExists` | 智能体不存在 | 确认账号下已配置智能体 |
| `MaaS.Agent.RunFailed` | 智能体执行失败 | 可重试，持续失败上报 `RequestId` |
| `MaaS.Tenant.NoSubscription` | 无生效中的订阅 | 按 [../capabilities/billing.md](../capabilities/billing.md) 解释并引导下单订阅 |
| `MaaS.Tenant.TrialExpired` | 试用到期 | 同上，引导订阅正式套餐 |
| `MaaS.Tenant.TrialCreditsExhausted` | 试用额度用尽 | 同上，引导订阅正式套餐 |
| `MaaS.Tenant.SubscriptionExpired` | 订阅到期 | 同上，引导续费 |
| `MaaS.Tenant.SubscriptionReleased` | 订阅已释放 | 同上，引导重新订阅 |
| `MaaS.Tenant.CreditsExhausted` | 订阅额度用尽 | 同上，引导购买加油包或等周期刷新 |
| `MaaS.Task.NotExists` | 任务不存在或不属于当前身份 | 核对 TaskId，或经 `ListTasks` 找回 |
| `MaaS.Task.StatusInvalid` | 任务 / run 状态不允许该操作 | 先经 `GetTask` / `GetTaskRun` 查当前状态 |
| `MaaS.Server.Error` | 服务端 500 兜底码 | 记下 `RequestId` 找平台侧查日志 |

各 API 专属错误码见其文档。

## 使用限制

| 项 | 限制 |
| --- | --- |
| 单次对话最长处理 | 600 秒 |
| 调用频率 | 100 QPS |
| 会话并发 | 同一 SessionId 同时仅一次对话 |
| 附件大小 | 单文件 10 MB |
| 场景参数内联 | ≤64KB（UTF-8），超限改走 `ParamsUri` 大参数流程 |
| 产物下载链接时效 | 缺省 600 秒，上限 1800 秒 |
| 消息单页 | 最大 200 条 |
| URL 参数余量 | 泛化调用单次请求参数编码后约 6000 字节 |
