# StopTask

停止一个 SCHEDULED / RESIDENT 业务任务。任务进入 STOPPED 终态，不可恢复；历史 run 记录保留供查询。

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
| `MaaS.Task.StatusInvalid` | 已 SUCCEEDED / FAILED / CANCELED / STOPPED 等终态 | 无需停止 |

## 注意

- 终态动作，执行前必须向用户二次确认。
- 释放常驻资源涉及外部 RPC，调用耗时较长（约 30 秒），宿主命令执行超时须相应放大。
- 停止后如需重新运行，须重新创建任务（历史配置可从 `GetTask` 读取）。

## 调用示例

停止不可恢复，执行前必须向用户二次确认。

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind StopTask --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --TaskId '<TaskId>'
```
