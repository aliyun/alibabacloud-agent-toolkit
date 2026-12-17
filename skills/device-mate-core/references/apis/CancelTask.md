# CancelTask

取消待执行或运行中的 ONE_SHOT 任务。需要停止指定轮次及其后续步骤时，使用 `CancelTaskRound`。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `TaskId` | String | 是 | 任务 ID |

## 出参

`Data` 含 TaskId、Status、Changed。Changed=false 表示任务已在目标状态。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Task.NotExists` | 任务不存在或不属于当前身份 | 核对 TaskId |
| `MaaS.Task.StatusInvalid` | 已 SUCCEEDED 等终态，不可取消 | 无需取消 |

## 注意

- 取消后该任务名下已产出的文件不回收（审计留档），仅停止后续执行。

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind CancelTask --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --TaskId '<TaskId>'
```
