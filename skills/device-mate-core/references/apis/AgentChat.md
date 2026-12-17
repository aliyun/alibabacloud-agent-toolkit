# AgentChat

向阿里云设备智能管家提问，以非交互模式执行，聚合成单次回复。

- 服务端最长处理 600 秒。调用须带 `--read-timeout 600`，并把 MCP 连接器 Request Timeout 放大到 600 秒以上，两层缺一调用都会被提前中断，详见 [../connectors/mcp.md](../connectors/mcp.md) 的「长耗时 API 的超时」一节。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `Query` | String | 是 | 用户输入的对话内容 |
| `SessionId` | String | 否 | 不传则自动新建会话 |
| `EndUserId` | String | 否 | 终端用户标识，区分同一身份下不同终端用户（如 OA 工号、员工 ID） |
| `Attachments` | Array | 否 | JSON 数组字符串，元素含 `FileKey`；`FileKey` 由文件上传接口返回 |

## 出参

| 字段 | 说明 |
| --- | --- |
| `Data.SessionId` | 本次对话所属会话 |
| `Data.Reply.ContentType` | 回复内容类型，如 `text/markdown` |
| `Data.Reply.Content` | 回复正文 |
| `Data.Reply.Attachments[]` | `FileKey` / `FileName` / `FileType` / `DownloadUrl` |

`FileType` 取 `image` 或 `document`。`DownloadUrl` 为 OSS 预签名 URL，有时效。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Chat.FileSizeExceeded` | 附件超限 | 单文件上限 10 MB |
| `MaaS.Chat.FileTypeNotSupported` | 附件类型不支持 | 更换类型 |
| `MaaS.Chat.FileKeyInvalid` | `FileKey` 无效或失效 | 重新上传取新 key |

## 说明

- 同一会话同一时刻只允许一次对话在处理中，并发发起返回 `MaaS.Session.Busy`。
- 宿主工具调用超时短于 600 秒时命令会被中断，而服务端仍在处理，可用 `ListMessageBySession` 取回结果。
- `Query` 过长会超出 aliyun CLI 通道的 URL 余量（约 6000 字节），导致签名或请求失败，需缩短后重试。

## 调用示例

基本提问示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind AgentChat --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com --read-timeout 600 \
  --Query '<用户提问>'
```

延续会话示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换，`SessionId` 使用已有会话标识。

```bash
aliyun ThingMind AgentChat --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com --read-timeout 600 \
  --Query '<用户后续提问>' --SessionId '<SessionId>'
```

附件提问示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换，`FileKey` 使用已完成上传的文件键。

```bash
aliyun ThingMind AgentChat --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com --read-timeout 600 \
  --Query '<用户提问>' --Attachments '[{"FileKey":"<FileKey>"}]'
```
