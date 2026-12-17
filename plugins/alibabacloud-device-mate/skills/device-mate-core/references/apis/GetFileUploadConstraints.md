# GetFileUploadConstraints

查询给定 bizScene 的上传约束（文件类型与大小上限）。签发直传凭证前核对，避免直传失败或受理期被拒。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `BizScene` | String | 是 | 取值同 `GenerateFileUploadConfig`：`chat_query_attachment` / `task_params` / `user_custom` |

## 出参

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `Data.Rules[].FileType` / `FileTypeName` | String | 类型标识与展示名 |
| `Data.Rules[].Extensions[]` | String[] | 允许的扩展名 |
| `Data.Rules[].MaxFileSize` | Long | 该类型大小上限（字节） |

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind GetFileUploadConstraints --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --BizScene '<BizScene>'
```
