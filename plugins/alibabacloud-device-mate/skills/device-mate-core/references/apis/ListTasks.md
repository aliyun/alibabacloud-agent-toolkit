# ListTasks

按条件分页列出当前租户的业务任务。用于历史找回（「我之前的诊断 / 预测记录」），以及创建调用超时后确认任务是否已受理。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `SceneCode` | String | 否 | 按业务场景筛选 |
| `TemplateCode` | String | 否 | 任务计划含该模板编码时命中 |
| `ExecModeList` | RepeatList(String) | 否 | ONE_SHOT / SCHEDULED / RESIDENT，可多选 |
| `StatusList` | RepeatList(String) | 否 | PENDING / RUNNING / WAITING / PAUSED / BLOCKED / SUCCEEDED / FAILED / CANCELED / STOPPED |
| `BizKey` | String | 否 | 按业务对象标识筛选 |
| `Origin` | String | 否 | CHAT / CONSOLE / OPENAPI / WEBHOOK / SYSTEM |
| `CreatorId` | String | 否 | 按创建人筛选 |
| `CreatedFrom` | Long | 否 | 创建时间起点，Unix 毫秒，含起点 |
| `CreatedTo` | Long | 否 | 创建时间截止点，Unix 毫秒，不含截止点 |
| `PageNo` | Integer | 否 | 默认 1 |
| `PageSize` | Integer | 否 | 默认 20，上限 100 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data.Tasks[].TaskId` / `SceneCode` / `SceneDisplayName` / `Title` / `Description` | String | 任务标识、场景、标题与描述 |
| `Data.Tasks[].TemplatePlan[]` | Array | 有序计划，每项含 TemplateCode、TemplateDisplayName |
| `Data.Tasks[].ScheduleSpec` / `ExecMode` / `Status` / `StatusReason` | String | 调度计划、执行形态、任务状态与状态原因 |
| `Data.Tasks[].BizKey` / `Origin` | String | 业务对象标识与任务来源 |
| `Data.Tasks[].CreateTimestamp` / `UpdateTimestamp` | Long | 创建与更新时间，Unix 毫秒 |
| `Data.Tasks[].LastRound` | Struct | RoundSeq、Status、StartTimestamp、EndTimestamp |
| `Data.Tasks[].Stats` | Struct | RoundTotal、SuccessCount、FailedCount、CanceledCount、ActiveCount、NextFireTimestamp |
| `Data.Tasks[].ConnectorRefs[]` | Array | 数据连接，每项含 Field、DisplayName、ConnectorId、Subscriptions、Presets |
| `Data.PageNo` / `PageSize` / `TotalNum` | Integer / Integer / Long | 分页信息 |

## 注意

- 列表返回计划和最近一轮的概览。详细结果分别通过 `GetTask`、`GetTaskRound` 或 `GetTaskRun` 查询。
- 仅活跃的 SCHEDULED 任务存在未来触发时返回 `Stats.NextFireTimestamp`。暂停、阻断、终态、已过计划时刻或指定时刻单次执行已受理时，该字段为空。
- 创建调用超时或响应不确定时，先按场景、业务对象或时间范围核对是否已受理。查到原任务时沿用其任务 ID。
