# RetryTaskRound

沿用原轮输入，从可重试的步骤继续，保留已成功的步骤。每次重试在原轮新增执行记录。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 是 | 任务 ID |
| `RoundSeq` | Long | 是 | 从轮次查询取得的轮次序号 |
| `IdempotencyKey` | String | 否 | 最长 64 字符，同一次请求超时后复用 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data` | Struct | TaskId、RoundSeq、TemplateSeq、RunSeq、RetryOfRunSeq、Status、IdempotentHit |

轮次须已结束且包含可重试的执行，任务状态也须允许重试。受理后按原 `RoundSeq` 查询进度。
