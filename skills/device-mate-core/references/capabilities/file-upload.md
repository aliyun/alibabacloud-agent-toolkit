# 文件上传（直传 OSS）

阿里云设备智能管家的文件直传通道：三步取得 `FileKey`，再按场景引用。适用于`AgentChat` 多模态附件、`CreateTask` 的 `ParamsUri` 大参数引用，以及任务输入文件。契约细节见 [../apis/GetFileUploadConstraints.md](../apis/GetFileUploadConstraints.md)、[../apis/GenerateFileUploadConfig.md](../apis/GenerateFileUploadConfig.md)。

> 步骤 1–2 按 [API 调用规范](../connectors/mcp.md) 执行。步骤 3 的 OSS PostObject 由宿主本地 HTTP 客户端（如 curl）读取本地文件完成直传。

> **上传配置优先直接保存到文件。** `Policy` / `Signature` / `ExtraCredential` 等字段包含较长、难以辨认的字符串，Agent 转写时容易丢失或替换字符，导致签名校验失败。按下节「上传配置保存与核对」保留完整响应，由本地上传脚本读取字段并组装表单。

## 三步上传

1. 可选调用 `GetFileUploadConstraints`，传 `BizScene` 查类型与大小上限。网关暂未注册该 Action 时返回 `InvalidAction.NotFound`，按已知约束继续：类型见各场景，`task_params` / `user_custom` 单文件 ≤4GB。
2. 调用 `GenerateFileUploadConfig`，传 `BizScene`、`BizKey`、`FileName=<原文件名含扩展名>`、`FileSize=<字节数>`，取得 `FileKey` 与 OSS PostObject 签名组；按下节将完整成功响应保存并核对后再上传。

3. 以返回签名组把文件 form POST 到 `Data.Endpoint`（OSS PostObject），`HTTP 204` 为成功。FormData 字段映射：

| FormData 字段 | 取值来源 |
| --- | --- |
| `key` | `Data.ObjectKey` |
| `policy` | `Data.Policy` |
| `OSSAccessKeyId` | `Data.Credential` |
| `Signature` | `Data.Signature` |
| `x-oss-security-token` | `Data.ExtraCredential`（STS 凭证时必填，长期 AK 无此字段） |
| `file` | 文件二进制，必须为最后一个字段 |

```bash
# 从已保存并核对的响应文件读取字段直传
curl -s -o /dev/null -w '%{http_code}' -X POST "$(jq -r .Data.Endpoint /tmp/upload.json)" \
  -F "key=$(jq -r .Data.ObjectKey /tmp/upload.json)" \
  -F "policy=$(jq -r .Data.Policy /tmp/upload.json)" \
  -F "OSSAccessKeyId=$(jq -r .Data.Credential /tmp/upload.json)" \
  -F "Signature=$(jq -r .Data.Signature /tmp/upload.json)" \
  -F "x-oss-security-token=$(jq -r .Data.ExtraCredential /tmp/upload.json)" \
  -F "file=@<本地文件绝对路径>"   # 输出 204 为成功
```

上传成功后 `Data.FileKey` 方可被业务接口引用；未上传成功即引用报 `MaaS.Chat.FileNotExists`。

## 上传配置保存与核对

1. **优先直接保存响应。** 调用工具支持响应落盘时，将 `GenerateFileUploadConfig` 的完整成功响应直接保存到本次私有工作目录；已有原始响应文件时直接使用该文件。本地上传脚本从文件解析 JSON 并读取字段。
2. **转写后逐项核对。** 只能通过文件写入工具转写时，保留完整 JSON 原文或完整 MCP JSON 封装，写完后重新读取文件。确认 JSON 可解析，并将解析后的 `Endpoint`、`ObjectKey`、`FileKey`、`Policy`、`Credential`、`Signature`、`ExtraCredential` 与原响应逐项比较：字符内容、大小写和长度一致，JSON 转义还原后的值一致，全部字段来自同一次签发。JSON 格式检查与字段值比对均通过后再上传。
3. **无法核实准确性时重新签发。** 转写纠正后仍有字段无法与原响应核实一致，视为当前配置无法可靠传递。为同一文件按原请求参数重新调用 `GenerateFileUploadConfig` 一次，优先直接保存新响应，整套使用新配置。后续业务引用取本次成功上传对应的 `FileKey`。
4. **上传失败按结果处置。** 签名校验失败时先核对配置文件与原响应的一致性；需要重新签发时按上一步处理。新配置仍无法准确保存或上传仍失败时，说明上传未完成并暂停后续任务创建。

## 场景与 FileKey 引用

| BizScene | BizKey | FileKey 引用处 | 上限 |
| --- | --- | --- | --- |
| `chat_query_attachment` | SessionId | `AgentChat` 的 `Attachments`（`[{"FileKey":"<FileKey>"}]`） | 单文件 10 MB（zip 随文档类型放行） |
| `task_params` | 调用方自选（建议同 `CreateTask` 的 `BizKey`，便于找回） | `CreateTask` 的 `ParamsUri`（大参数），或 `Params` 中由模板指定的文件字段 | 4 GB，类型不限 |
| `user_custom` | 调用方自选（仅日志锚点） | 接收方指定的自定义空间文件字段 | 4 GB，类型不限 |

## 用户自定义空间直传（`user_custom`）

- 调用 `GenerateFileUploadConfig`，传 `BizScene=user_custom`、`BizKey=<业务锚点>`、`FileName=<原文件名>`、`FileSize=<字节数>`。**BizKey 仅允许 ASCII**（`^[A-Za-z0-9_-]{1,128}$`：字母/数字/下划线/中划线，**中文与 `#` 返回 `MaaS.Request.ParamError`**，与 task_params 的宽松口径不同）；它只是日志锚点不进路径。
- 服务端按北京时间生成日期目录。同一租户、同一场景、同一天重传同名文件会覆盖原对象，不同文件名可共存。
- `Data.FileKey` 是包含场景目录的完整相对路径，业务参数须原样引用服务端返回的值。`Data.ObjectKey` 仅用于直传表单。

## 边界

本通道的 `FileKey` 按 `BizScene` 分区存放，只能被同一 `BizScene` 对应的业务入口引用；跨场景引用会在受理期或归档期失败。上传成功后 `FileKey` 才可被引用。
