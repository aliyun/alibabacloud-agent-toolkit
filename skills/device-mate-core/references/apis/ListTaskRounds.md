# ListTaskRounds

每次业务触发对应一轮。按任务或租户查询轮次，查看各步骤及其执行记录。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 否 | 省略时跨任务查询 |
| `SceneCode` | String | 否 | 按场景筛选 |
| `StatusList` | RepeatList(String) | 否 | PENDING / RUNNING / PAUSED / SUCCESS / FAILED / TIMEOUT / CANCELED |
| `ExecModeList` | RepeatList(String) | 否 | ONE_SHOT / SCHEDULED / RESIDENT |
| `TriggerSourceList` | RepeatList(String) | 否 | MANUAL / CRON / EVENT |
| `StartedFrom` | Long | 否 | Unix 毫秒，含起点 |
| `StartedTo` | Long | 否 | Unix 毫秒，不含截止点 |
| `PageSize` | Integer | 否 | 默认 50，范围 1–200 |
| `NextToken` | String | 否 | 首页省略，翻页时保持筛选和页大小不变 |

## 出参

| 字段 | 说明 |
|---|---|
| `Data.Rounds[]` | 每轮含 `TaskId`、`TaskTitle`、`SceneCode`、`ExecMode`、`RoundSeq`、`TriggerSource`、`Status`、`StartTimestamp`、`EndTimestamp`、`Progress`（模板数、完成数、当前模板序号、重试数）、`ResultSummary`、`ErrorMessage` |
| `Data.Rounds[].Templates[]` | 按 `TemplateSeq` 排列，每项含 `TemplateSeq`、`TemplateCode`、`TemplateDisplayName`、`Status`、`Runs` |
| `Data.Rounds[].Templates[].Runs[]` | 同一步骤的执行记录从新到旧，每项含 `RunSeq`、`RetryOfRunSeq`、`Status`、`StartTimestamp`、`EndTimestamp`。单次执行状态为 `PENDING`、`RUNNING`、`SUCCESS`、`FAILED`、`TIMEOUT`、`CANCELED`。尚未执行的步骤返回空数组 |
| `Data.NextToken` | 下一页游标，原样回传，空值表示结束 |

起止时间为 Unix 毫秒，尚未结束时结束时间为空。轮详情使用 `GetTaskRound(TaskId, RoundSeq)`。单次执行的结论、文件和用量使用 `GetTaskRun(TaskId, RunSeq)`。
