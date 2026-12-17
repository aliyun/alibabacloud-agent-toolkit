# QuerySessionDetail

查询单个会话的详情与产出文件。

## 参数

| 参数 | 类型 | 必填 |
| --- | --- | --- |
| `SessionId` | String | 是 |

## 出参

`Data`：`SessionId` / `Title` / `UserId` / `Status` / `CreateTimestamp` / `ModifiedTimestamp` / `ExtConfig` / `OutputAttachments[]`。

`OutputAttachments[]` 元素：`FileName` / `FileKey` / `DownloadUrl`。

`Status` 值域：`ready`（就绪，等待用户输入，本轮已结束）/ `processing`（已接收输入，推理中）/ `pending_interaction`（Agent 发出 `event`，等待用户回复）。`pending_interaction` 时 `ExtConfig` 带 `pendingEventId`。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Session.NotExists` | 会话不存在或不属于当前身份 | 确认 SessionId |

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind QuerySessionDetail --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SessionId '<SessionId>'
```
