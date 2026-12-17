# TriggerTaskRound

为允许执行的周期定时任务立即触发一轮。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 是 | 任务 ID |
| `IdempotencyKey` | String | 否 | 最长 64 字符，同一次请求超时后复用 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data` | Struct | TaskId、RoundSeq、Accepted、IdempotentHit |

指定时刻只执行一次的任务与常驻任务不适用。受理后用返回的 `RoundSeq` 查询该轮。
