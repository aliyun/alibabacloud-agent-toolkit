# GetTask

查询单个业务任务的计划视图：状态、执行单元进度、RunId、结果摘要与执行聚合。用于轮询执行型任务至终态，或查询任务基础信息与历史结论入口。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `TaskId` | String | 是 | 任务 ID（`CreateTask` 返回 / `ListTasks` 查得） |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data.TaskId` / `SceneCode` / `SceneDisplayName` / `Title` / `Description` | String | 任务标识、场景、标题与描述 |
| `Data.TemplatePlan[]` | Array | 有序计划，每项含 TemplateCode、TemplateDisplayName |
| `Data.ScheduleSpec` / `ExecMode` / `Status` / `StatusReason` | String | 调度计划、执行形态、任务状态与状态原因 |
| `Data.Origin` / `OriginRef` / `BizKey` / `ParamsUri` / `Params` | String | 来源、来源引用、业务键、参数文件引用、场景参数 JSON |
| `Data.ConnectorRefs[]` | Array | 数据连接，每项含 Field、DisplayName、ConnectorId、Subscriptions、Presets |
| `Data.CreateTimestamp` / `UpdateTimestamp` | Long | 创建与更新时间，Unix 毫秒 |
| `Data.Stats` | Struct | RoundTotal、SuccessCount、FailedCount、CanceledCount、ActiveCount、NextFireTimestamp |
| `Data.LastRound` | Struct | RoundSeq、TriggerSource、Status、StartTimestamp、EndTimestamp、Progress（TemplateCount、CompletedTemplateCount、CurrentTemplateSeq、RetryCount）、ResultSummary、FailureDetail、Templates |
| `Data.LastRound.Templates[]` | Array | TemplateSeq、TemplateCode、TemplateDisplayName、Status、Runs[]。Run 按最新到最早排列，只有当前有效 Run 附公共摘要 ResultSummary、可选业务详情 ResultDetail、诊断及产物。 |
| `Data.UsageSummary` | Struct | TokenCredits、ResourceCredits |

## 注意

- 尚无执行轮时 `LastRound` 为空。任务状态可为 PENDING / RUNNING / WAITING / PAUSED / BLOCKED / SUCCEEDED / FAILED / CANCELED / STOPPED。
- 一次性任务及指定时刻单次执行到任务终态后结束轮询。周期任务与常驻任务查看 `LastRound.Status` 或按目标 `RoundSeq` 查询轮次。
- 仅活跃的 SCHEDULED 任务存在未来触发时返回 `Stats.NextFireTimestamp`。暂停、阻断、终态、已过计划时刻或指定时刻单次执行已受理时，该字段为空。
- 业务结论和错误详情从目标模板的 `LastRound.Templates[].Runs[0]` 或 `GetTaskRun` 读取。下载坐标取 `ResultFiles` 中的 `RunSeq`、`FileKey`。
- 任务不存在或不属于当前身份时返回 `MaaS.Task.NotExists`，可用 `ListTasks` 核对任务。

同一 Run 的 `ResultSummary` 是公共摘要。详情可另行返回 `ResultDetail`，两个字段均为 JSON 字符串。文件通过该 Run 的 `ResultFiles` 取得。
