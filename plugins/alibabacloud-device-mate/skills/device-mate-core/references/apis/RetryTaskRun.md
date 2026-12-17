# RetryTaskRun

当调用方只持有当前尝试的 `RunId` 时可用此接口。常规轮次续跑用 `RetryTaskRound`。未归轮的历史执行记录不能重试。

失败续跑：对一条失败 / 超时 / 取消终态的 run 重新发起执行，产生新 run，原 run 保留审计。用于 run 级止损后的续跑，避免重建整个任务。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `TaskId` | String | 是 | 业务任务 ID |
| `RunId` | String | 是 | 要重跑的原 run ID（`GetTask` 的 `Templates[].RunId` 或 `ListTaskRuns` 的 `RunId`）；仅失败 / 超时 / 取消的终态 run 可重跑，成功 run 与 LIFECYCLE run 不支持 |

## 出参

`Data` 为 String：新 run 的 runId（重跑产生新 run，原 run 保留审计）。后续经 `ListTaskRuns` 按新 runId 定位 `RunSeq` 轮询终态。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Task.NotExists` / `MaaS.Task.RunNotExists` | 任务 / run 不存在 | 核对坐标 |
| `MaaS.Task.StatusInvalid` | 原 run 非可重跑终态 | 经 `GetTaskRun` 核对 run 状态 |

## 注意

- 重跑只针对单个 run；任务级「全部重来」用新 `IdempotencyKey`（带时间戳唯一键，见 [CreateTask.md](CreateTask.md)）重新 `CreateTask`。

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换，`RunId` 使用查询返回的可重跑执行记录标识。

```bash
aliyun ThingMind RetryTaskRun --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --TaskId '<TaskId>' --RunId '<RunId>'
```
