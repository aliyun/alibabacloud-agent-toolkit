# GetTaskRun

按任务 ID 和执行序号查询一次模板执行的详情。执行序号可从轮次列表、轮次详情或执行明细取回。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 是 | 任务 ID |
| `RunSeq` | Long | 是 | 执行序号 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data` | Struct | TaskId、TaskTitle、RunSeq、RunId、TemplateCode、TemplateDisplayName、TemplateSeq、RoundSeq、RetryOfRunSeq、Status、TriggerSource、BizVerdict、StartTimestamp、EndTimestamp、ResultSummary、ResultDetail、ErrorMessage、FailureDetail、UsageSummary、DispatchSummary、ResultFiles |
| `Data.ResultFiles[]` | Array | RunSeq、FileKey、FileName、Purpose、SizeBytes、ContentType |

单次执行状态为 `PENDING`、`RUNNING`、`SUCCESS`、`FAILED`、`TIMEOUT`、`CANCELED`。起止时间为 Unix 毫秒，尚未结束时结束时间为空。用起止时间差计算运行耗时。按 `ResultFiles` 的 `RunSeq` 和 `FileKey` 签发下载地址。任务不存在或归属不符返回 3700，执行记录不存在返回 3714。

同一 Run 的 `ResultSummary` 是公共摘要。详情可另行返回 `ResultDetail`，两个字段均为 JSON 字符串。文件通过该 Run 的 `ResultFiles` 取得。
