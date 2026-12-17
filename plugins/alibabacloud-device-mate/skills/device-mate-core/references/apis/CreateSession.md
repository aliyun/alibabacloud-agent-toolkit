# CreateSession

显式新建一个空会话，返回 SessionId。多数场景无需先建会话——`AgentChat` 不传 `SessionId` 时会自动新建。

## 参数

无。

## 出参

`Data` 直接是 SessionId 字符串。

响应仅含 `Code` / `Message` / `Data`，无 `Success` / `RequestId` 字段。

## 调用示例

本 Action 无请求参数，以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交。

```bash
aliyun ThingMind CreateSession --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com
```
