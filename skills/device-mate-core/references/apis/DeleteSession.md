# DeleteSession

删除会话。

## 参数

| 参数 | 类型 | 必填 |
| --- | --- | --- |
| `SessionId` | String | 是 |

## 出参

无 `Data`，仅响应信封。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Session.InProcessing` | 会话处理中，不可删除 | 等结束或先停止 |
| `MaaS.Session.NotExists` | 会话不存在或不属于当前身份 | 确认 SessionId |

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind DeleteSession --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SessionId '<SessionId>'
```
