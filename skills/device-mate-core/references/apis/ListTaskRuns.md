# ListTaskRuns

查看模板执行明细，含同一轮的重试记录。指定任务按执行序号倒序，跨任务按开始时间倒序。轮次概览使用 `ListTaskRounds`。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 否 | 指定任务，省略时跨任务查询 |
| `PageSize` | Integer | 否 | 默认 50，上限 200 |
| `Status` | String | 否 | PENDING / RUNNING / SUCCESS / FAILED / TIMEOUT / CANCELED |
| `ExecModeList` | RepeatList(String) | 否 | ONE_SHOT / SCHEDULED / RESIDENT，可多选 |
| `NextToken` | String | 否 | 首页省略，续页传回上页游标，保持筛选与页大小不变 |
| `RoundSeq` | Long | 否 | 按正数轮次序号筛选，须同时传任务 ID |
| `TemplateCode` | String | 否 | 按模板编码筛选 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data.Runs[]` | Array | 每项含 TaskId、TaskTitle、RunSeq、RunId、TemplateCode、TemplateDisplayName、TemplateSeq、Status、BizVerdict、StartTimestamp、EndTimestamp、ResultSummary、ErrorMessage、TriggerSource、RoundSeq、RetryOfRunSeq |
| `Data.NextToken` | String | 下一页游标，空值表示结束 |

单次执行状态为 `PENDING`、`RUNNING`、`SUCCESS`、`FAILED`、`TIMEOUT`、`CANCELED`。过滤后短页或空页仍可能返回游标。未归轮的历史记录 `RoundSeq` 为空，仍可用 `TaskId` 和 `RunSeq` 查询详情。生命周期操作记录不在本列表中。

同一 Run 的 `ResultSummary` 与详情口径一致。场景补充指标从 `GetTaskRun.ResultDetail` 获取。
