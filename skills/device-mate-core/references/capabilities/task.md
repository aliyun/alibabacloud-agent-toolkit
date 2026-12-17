# 业务任务能力

阿里云设备智能管家的异步业务任务能力：以「场景 + 执行单元」驱动确定性业务流程，平台自动分派执行并回报终态。业务流程层编排本能力完成场景任务；通用任务管理意图（历史找回、取消 / 停止、续跑、产物取件等）直接走本文。

调用方式见 [../connectors/mcp.md](../connectors/mcp.md)，各 API 的参数契约与调用示例见 [../apis/overview.md](../apis/overview.md) 与 `../apis/<Action>.md`。

覆盖 Action：`ListTaskScenes` / `DescribeTaskScene` / `CreateTask` / `GetTask` / `ListTasks` / `ListTaskRuns` / `GetTaskRun` / `GetTaskRunDownloadUrl` / `CancelTask` / `StopTask` / `ListTaskRounds` / `GetTaskRound` / `TriggerTaskRound` / `CancelTaskRound` / `RetryTaskRound` / `BatchGetTaskRunDownloadUrls` / `GenerateFileUploadConfig` / `GetFileUploadConstraints`。

## 受理

外部集成按业务流程文档给定的 `SceneCode` / `Templates` 直接建单。`ListTaskScenes` 的 `AgentExposableOnly=true` 只返回允许 LLM 自主发起的模板。按业务流程直接调用 `CreateTask` 无需先查询该视图。

- 调用 `CreateTask`，传业务流程指定的 `SceneCode`、有序 `Templates`、场景参数 `Params`、业务对象 `BizKey` 与 `IdempotencyKey`。数组与对象参数的传递格式见该 API 契约。
- 运行时内省 / 展示可调用 `ListTaskScenes`，`AgentExposableOnly=true` 只返回允许 LLM 自主发起的单元；调用 `DescribeTaskScene`，传 `SceneCode` 查看单场景的单元契约。

`IdempotencyKey` 同键重发返回原 TaskId（`IdempotentHit=true`），是超时 / 重试场景防重复创建的唯一手段。**键的租户级唯一索引无时间衰减**——同键无论隔多久重发都命中原任务，不会新建。

键的生成规则（按业务意图二选一）：

- **重跑 / 再次执行同类型业务**：**每次 CreateTask 生成唯一键**——业务基名拼当前时间戳，时间戳格式 `YYYYMMDDHHMMSS`，在调用前生成确定值并填入参数。同一天重跑须使用新的键。
- **同一次业务动作的重试**（网络超时 / 响应不确定后原样重发）：**复用同一键**——命中原 Task 即安全（要么取回已建成功的 TaskId，要么原 Task 仍在跑），不产生重复执行。

判别口诀：**用户或流程是否在发起"新的一次"**——是则新键（带时间戳），仅是"找回/重发刚才那一次"则同键。同一会话内重试同一动作时复用键，跨请求重新发起换新键。

## 轮询与下钻

- 调用 `GetTask`，传 `TaskId`，查询任务状态。
- 调用 `ListTaskRounds` 查看轮次和每个步骤的执行明细，再用 `GetTaskRound` 读取指定轮次的结果。
- 调用 `GetTaskRun`，传 `TaskId` 与 `RunSeq`，读取业务结论 `BizVerdict`、结果摘要与文件清单 `ResultFiles`。

`CreateTask` 返回 `TaskId` 后立即调用一次 `GetTask`。任务仍在运行时，每 10 秒查询同一个 `TaskId`，间隔从上次查询发起时算起。上一次查询尚未返回时跳过本次，同一任务最多一个查询在途。常规轮询每次主动等待最多 10 秒，遇到限流时按接口提示退避。

一次性任务或指定时刻单次执行的任务进入 `SUCCEEDED`、`FAILED`、`CANCELED` 或 `STOPPED` 后结束轮询。周期或常驻任务要跟踪指定轮时，按 `TaskId` 和 `RoundSeq` 查询该轮，轮次结束即停止轮询。等待预算耗尽时告知当前状态与任务 ID。

## 历史找回

调用 `ListTasks`，传 `SceneCode` 与 `BizKey`，用于创建超时后确认是否受理或查询历史记录。

创建调用超时或响应不确定时先按 `SceneCode`+`BizKey`（或 `CreatedFrom`/`CreatedTo` 时间窗）找回：已受理则沿用返回的 TaskId 继续轮询，未受理才新建。禁止盲重发 `CreateTask`。

查询执行历史时默认按轮使用 `ListTaskRounds`，再从 `Templates[].Runs[]` 选择执行记录。列表和详情的同一个 Run 使用同一份 `ResultSummary`。需要场景补充指标时读取详情的 `ResultDetail`。用户要求逐条执行明细时用 `ListTaskRuns`，未归轮的历史记录也可按 `TaskId` 和 `RunSeq` 打开详情。单次执行待执行为 `PENDING`，成功或超时分别为 `SUCCESS`、`TIMEOUT`。任务等待调度或暂时受阻时分别使用 `WAITING`、`BLOCKED` 筛选。跨任务查看自动任务记录时，两种查询均传 `ExecModeList=["SCHEDULED","RESIDENT"]`。

## 大产物取件

单文件使用 `GetTaskRunDownloadUrl`，传 `TaskId`、`RunSeq` 和清单里的 `FileKey`。

从 `GetTask.Data.LastRound.Templates[].Runs[0].ResultFiles`、`GetTaskRound.Data.Templates[].Runs[0].ResultFiles` 或 `GetTaskRun.Data.ResultFiles` 读取文件的 `RunSeq` 和 `FileKey`。单签时只有清单恰好一件产物才可省略 `FileKey`。多份产物使用 `BatchGetTaskRunDownloadUrls`，传 `TaskId` 及 `Files[{RunSeq, FileKey}]`，逐项检查结果并使用 `ExpireTimestamp`。

## 执行与任务控制

| 用户意图 | API 与坐标 |
| --- | --- |
| 立即触发周期任务的一轮 | `TriggerTaskRound`，传 `TaskId` |
| 停止指定轮次 | `CancelTaskRound`，传 `TaskId` 和 `RoundSeq` |
| 从失败步骤继续指定轮次 | `RetryTaskRound`，传 `TaskId` 和 `RoundSeq`，原轮保留成功步骤 |
| 取消一次性任务 | `CancelTask`，传 `TaskId` |
| 停用定时或常驻任务 | `StopTask`，传 `TaskId`，执行前向用户二次确认 |

同一次触发或重试请求超时后复用 `IdempotencyKey`。用户提出新的执行意图时使用新的键。

## 文件引用参数（ParamsUri）

两类场景走 `ParamsUri` 文件引用而非 inline `Params`：① `Params` 超 64KB；② 模板要求以文件承载整份任务参数。按 [file-upload.md](file-upload.md) 三步（`BizScene=task_params`）上传文件取得 `FileKey`，再调用 `CreateTask`，传 `SceneCode`、`Templates` 与 `ParamsUri=<FileKey>`。

`Params` 与 `ParamsUri` 互斥；`ParamsUri` 分支不做 inline params schema 校验（内容由下游业务解释）。直传成功后 FileKey 才可被引用。

模板要求引用单个输入文件时，按模板约定的上传场景取得 `FileKey`，填入内联 `Params` 的指定字段。

## 额度与订阅前置

额度预检与订阅类创建失败解释见 [billing.md](billing.md)。
