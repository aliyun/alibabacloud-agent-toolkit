# CancelTaskRound

取消指定轮的在途执行和后续步骤。周期任务保留之后的调度。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 是 | 任务 ID |
| `RoundSeq` | Long | 是 | 轮次序号 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data` | Struct | TaskId、RoundSeq、Status、Changed |

重复取消已取消的轮次时 `Changed=false`。其他已结束的轮次会返回状态错误。
