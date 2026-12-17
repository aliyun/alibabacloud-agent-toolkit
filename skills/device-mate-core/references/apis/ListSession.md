# ListSession

分页列出当前身份下的会话。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `PageNo` | Integer | 否 | 页码，默认 1 |
| `PageSize` | Integer | 否 | 每页大小，默认 20 |
| `TitleKeyword` | String | 否 | 会话标题模糊检索关键字 |
| `StartTimestamp` | Long | 否 | 起始创建时间（毫秒） |
| `EndTimestamp` | Long | 否 | 结束创建时间（毫秒） |

## 出参

`Data`：`PageNo` / `PageSize` / `TotalNum` / `Items[]`。

`Items[]` 元素：`SessionId` / `Title` / `UserId` / `Status` / `CreateTimestamp` / `ModifiedTimestamp`。

## 说明

已知标题关键字或时间范围时带过滤条件查询，避免无条件全量扫描后内存过滤。

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind ListSession --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --PageNo 1 --PageSize 20 --TitleKeyword '<标题关键字>'
```
