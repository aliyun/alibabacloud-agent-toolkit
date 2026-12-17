# GetTaskRound

按任务 ID 和轮次序号查看指定业务轮的状态、各步骤当前执行和结果。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 是 | 任务 ID |
| `RoundSeq` | Long | 是 | 轮次序号 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data` | Struct | TaskId、TaskTitle、SceneCode、ExecMode、RoundSeq、TriggerSource、Status、StartTimestamp、EndTimestamp、Progress、ResultSummary、ErrorMessage、FailureDetail、Templates、UsageSummary |
| `Data.Templates[]` | Array | TemplateSeq、TemplateCode、TemplateDisplayName、Status、Runs |
| `Data.Templates[].Runs[]` | Array | 按从新到旧排列。每项含 RunSeq、RetryOfRunSeq、Status、StartTimestamp、EndTimestamp，首项可含 RunId、BizVerdict、ResultSummary、ResultDetail、FailureDetail、ResultFiles。 |

单次执行状态为 `PENDING`、`RUNNING`、`SUCCESS`、`FAILED`、`TIMEOUT`、`CANCELED`。起止时间为 Unix 毫秒。

同一 Run 的 `ResultSummary` 是公共摘要。详情可另行返回 `ResultDetail`，两个字段均为 JSON 字符串。文件通过该 Run 的 `ResultFiles` 取得。
