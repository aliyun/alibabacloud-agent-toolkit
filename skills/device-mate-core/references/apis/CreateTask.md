# CreateTask

创建业务任务。执行型 template（WORKFLOW / FC 等）创建后由平台自动分派并回报终态，调用方用 `GetTask` 轮询结果；受理即返回 TaskId，执行在后台进行。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `SceneCode` | String | 是 | 场景码，取业务流程文档给定的固定值（外部集成不以 `ListTaskScenes` 发现为前置） |
| `Templates` | RepeatList(String) | 是 | 有序执行单元数组（JSON 数组字符串），数组顺序即执行顺序；取值见业务流程文档固定值 |
| `Params` | String | 否 | 场景参数 JSON 串（UTF-8 ≤64KB；超限拒 `MaaS.Task.ParamsTooLarge`，改走 `ParamsUri`） |
| `ParamsUri` | String | 否 | params 超 64KB 时的文件引用（与 `Params` 互斥，都传报错）：先调 `GenerateFileUploadConfig`(BizScene=task_params) 上传参数文件，把返回 `FileKey` 填入本参数；平台不校验文件内容 |
| `BizKey` | String | 否 | 业务对象标识（如设备编码），供按业务对象检索与判重（`ListTasks` 过滤键） |
| `IdempotencyKey` | String | 否 | 创建幂等键（≤64 字符）：同键重发返回原 TaskId（`IdempotentHit=true`），不重复执行——**租户级唯一且无时间衰减**，同键永远命中原任务。重跑场景每次生成唯一键（业务基名拼时间戳）；仅同一次业务动作的重试（超时/响应不确定原样重发）复用同键 |
| `ScheduleSpec` | String | 否 | 支持 ONE_SHOT / SCHEDULED 的模板，省略时立即执行，传 cron 表达式时周期执行，传 `{"mode":"ONE_TIME","fireAt":<Unix 毫秒>}` 时在指定未来时刻执行一次。平台将 `fireAt` 向下取整到分钟后校验，取整后的执行时刻须比当前时间至少晚 60 秒、至多晚 365 天 |
| `Title` | String | 否 | 任务标题 |
| `Description` | String | 否 | 任务描述 |
| `OriginRef` | String | 否 | 业务来源引用 |
| `EventSourceRef` | String | 否 | 事件源引用 JSON 串；RESIDENT 专用，ONE_SHOT 场景传了报错 |
| `EndUserId` | String | 否 | 终端用户归属 |

## 出参

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `Data.TaskId` | String | 任务 ID——必须记住并告知用户，供 `GetTask` / `ListTaskRuns` 等后续调用 |
| `Data.Status` | String | 受理后状态（视执行形态而定） |
| `Data.ExecMode` | String | 执行形态 |
| `Data.SceneCode` | String | 场景码 |
| `Data.TemplateCount` | Integer | 执行单元数 |
| `Data.RoundSeq` | Long | 已受理的轮次序号，尚无轮次时为空 |
| `Data.IdempotentHit` | Boolean | true = 命中幂等键返回既有任务，未重复创建 |

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Task.SceneNotExists` / `MaaS.Task.TemplateNotExists` / `MaaS.Task.TemplateOffline` | 场景 / 单元不存在或已下线 | 核对业务流程文档的 `SceneCode` / `Templates` 固定值 |
| `MaaS.Task.ExecModeConflict` | 同次调用各 template 执行形态不一致 | 按 execMode 拆成多个任务 |
| `MaaS.Task.TemplatesEmpty` / `MaaS.Task.TemplatesLimitExceeded` | 单元清单为空 / 超 8 个 | 修正参数 |
| `MaaS.Task.ScheduleSpecRequired` / `MaaS.Task.EventSourceRefRequired` | SCHEDULED / RESIDENT 缺必备配置 | 按执行计划填写 `ScheduleSpec`，或按模板配置填写 `EventSourceRef` |
| `MaaS.Task.ParamsTooLarge` | params 超 64KB | 走 `ParamsUri` 大参数流程 |
| `MaaS.Task.ParamsFileInvalid` | paramsUri 无效或对象不存在 | 重新上传取新 FileKey |
| `MaaS.Task.QuotaExceeded` | 常驻任务配额超限 | 调 `GetSubscriptionOverview` 查配额并告知用户 |

## 注意

- 防重纪律：同键重发安全（幂等返回原任务）；不同业务流程必须换新的幂等键。
- 创建调用超时或响应不确定时，先按 `SceneCode`+`BizKey`（或时间窗）调 `ListTasks` 找回确认是否已受理，禁止盲重发。

## 调用示例

`SceneCode` / `Templates` 使用业务流程契约值；`Params` 整体替换为该场景要求的 JSON，`IdempotencyKey` 按本页防重纪律生成；若模板要求定时表达式或事件源引用，仍须补齐对应参数。

内联参数示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind CreateTask --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SceneCode '<SceneCode>' --Templates '["<TemplateCode>"]' \
  --Params '<场景参数 JSON>' --BizKey '<BizKey>' --IdempotencyKey '<IdempotencyKey>'
```

大参数文件须先完成上传，`ParamsUri` 使用返回的 `FileKey`，与 `Params` 互斥，不得同时传入。

文件引用示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind CreateTask --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SceneCode '<SceneCode>' --Templates '["<TemplateCode>"]' \
  --ParamsUri '<FileKey>' --BizKey '<BizKey>' --IdempotencyKey '<IdempotencyKey>'
```
