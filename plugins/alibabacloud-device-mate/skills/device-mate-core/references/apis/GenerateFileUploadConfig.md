# GenerateFileUploadConfig

签发文件直传凭证与 FileKey。支持 `chat_query_attachment`（AgentChat 多模态附件）、`task_params`（CreateTask 大参数文件、任务输入文件）、`user_custom`（业务原始文件）。上传完成后以 `FileKey` 被 `Attachments` / `ParamsUri` / `CreateTask.Params` 中的文件字段引用。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `BizScene` | String | 是 | `chat_query_attachment` / `task_params` / `user_custom` |
| `BizKey` | String | 是 | 业务键：chat_query_attachment 填 SessionId；task_params 由调用方自定（建议与 CreateTask 的 `BizKey` 同值，便于找回）；user_custom 仅作日志锚点，须匹配 `^[A-Za-z0-9_-]{1,128}$` |
| `FileName` | String | 是 | 原始文件名（含扩展名），如 参数包.json；扩展名随 `FileKey` 落定并作为下游判定文件格式的唯一依据，须如实填写 |
| `FileSize` | Long | 是 | 文件字节数；上限以 `GetFileUploadConstraints` 返回为准，超限返回 `MaaS.Chat.FileSizeExceeded` |

## 出参

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `Data.FileKey` | String | 文件键——后续 `Attachments` / `ParamsUri` / `CreateTask.Params.fileKey` 原样回传 |
| `Data.StorageType` | String | 存储类型 |
| `Data.Endpoint` | String | OSS 直传 endpoint |
| `Data.ObjectKey` | String | 对象路径 |
| `Data.Policy` / `Credential` / `ExtraCredential` / `Signature` | String | PostObject 直传签名组 |

## 注意

- 响应保存：优先将完整成功响应直接写入本次私有工作目录，上传脚本从文件读取签名字段。需要转写时的逐项核对与重新签发流程见 [文件上传·上传配置保存与核对](../capabilities/file-upload.md#上传配置保存与核对)。
- 上传流程：以本接口返回的签名组将文件以 form 表单 POST 到 `Endpoint`（OSS PostObject 直传），HTTP 204 为成功；成功后 FileKey 才可被业务接口引用（否则报 `MaaS.Chat.FileNotExists`）。
- 类型 / 大小上限先经 `GetFileUploadConstraints` 查询。
- task_params / user_custom 场景 maxSize 默认 4GB，文件类型不限。
- user_custom 的 `Data.FileKey` 为含场景段的完整相对路径；业务参数原样引用该值，`Data.ObjectKey` 仅用于 OSS 上传表单。

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换，`FileName` / `FileSize` 使用实际文件名（含扩展名）与字节数。

```bash
aliyun ThingMind GenerateFileUploadConfig --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --BizScene '<BizScene>' --BizKey '<BizKey>' --FileName '<FileName>' --FileSize '<FileSize>'
```
