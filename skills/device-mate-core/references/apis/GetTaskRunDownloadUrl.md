# GetTaskRunDownloadUrl

为某条执行记录（run）的产出文件换取短时效签名下载 URL（GET 语义）。run 产物是私有对象不能直接读——需要把大产出（预测序列、报告文件）交付给用户时，用本 Action 换临时链接。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `TaskId` | String | 是 | 任务 ID |
| `RunSeq` | Long | 是 | 执行序号（`ListTaskRuns` / `GetTaskRun` 返回的 RunSeq） |
| `FileKey` | String | 否 | 取该 Run 的 ResultFiles[].FileKey。清单恰好有一个文件时可省略。多文件须指定目标键，空清单返回结果未就绪。 |
| `TtlSeconds` | Long | 否 | 签名有效秒数，缺省 600，服务端上限 1800 |

## 出参

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `Data.DownloadUrl` | String | 临时签名下载 URL（时效内可直接 GET） |
| `Data.FileName` | String | 文件展示名 |
| `Data.ExpireTimestamp` | Long | 下载链接过期时间（Unix 毫秒） |

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Task.ResultNotReady` | run 未进成功终态或无可下载产物 | 先轮询 `GetTask` / `GetTaskRun` 至终态 |
| `MaaS.Task.ResultRefNotInWorkspace` | fileKey 越出该 run 产物坐标 | 核对本 run 的 `ResultFiles` 中的 `RunSeq` 与 `FileKey`，禁止手拼路径 |

## 注意

- 链接短时效，交付用户时一并告知有效期（`ExpireTimestamp`）；过期重新换取。

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换，`TaskId` / `RunSeq` 使用查询返回的任务与执行序号。

```bash
aliyun ThingMind GetTaskRunDownloadUrl --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --TaskId '<TaskId>' --RunSeq '<RunSeq>' --FileKey '<FileKey>'
```

`FileKey` 从该 Run 的 `ResultFiles` 清单取原值。只有一个文件时可省略。
