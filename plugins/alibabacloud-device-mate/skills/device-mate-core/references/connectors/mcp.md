# 阿里云 OpenAPI MCP 接入与调用

阿里云设备智能管家（Device Mate）经阿里云 **OpenAPI MCP Server Core** 集成。agent 通过 MCP tool `AlibabaCloud___CallCLI` 提交 aliyun 泛化命令调用阿里云设备智能管家 API；凭证与签名由阿里云 MCP 服务托管（OAuth 授权），agent 不接触明文 AK/SK，本机无需安装 aliyun CLI 或任何脚本运行时。连接器是用户级资产：按下述流程创建完成后，套件各技能经就绪检查直接使用它。

## 就绪检查（任何调用前的第一步）

「阿里云 OpenAPI MCP」连接器即下方接入流程添加的自定义 MCP 连接器（server 名使用 `alibabacloud-device-mate`），以本会话提供 `AlibabaCloud___CallCLI` tool 为识别依据。

执行任何阿里云设备智能管家 API 调用前，先自检该连接器已就绪：连接器状态为已连接，且其工具在本会话可调用（工具名见下方 tool 契约）：

- 已就绪 → 直接调用。
- 未配置 / 不可用 → 进入下方接入流程引导用户完成配置；不要干等，也不要降级成通用思路兜底回答。

## 接入流程

1. **向用户索取 Streamable HTTP Endpoint**。端点必须由用户提供，**严禁猜测或编造地址**——猜测的地址必然连接失败。
   - 用户给出端点 → 进入第 2 步。
   - 用户没有端点 / 不知道从哪获取 → 先走下方「端点获取（管理员）」，拿到端点后再回到第 2 步。
2. **添加自定义 MCP 连接器**（不要去连接器市场寻找），server 名使用 `alibabacloud-device-mate`，端点使用用户提供的地址：

   ```json
   {
     "mcpServers": {
       "alibabacloud-device-mate": {
         "url": "<用户提供的 Streamable HTTP Endpoint>",
         "authType": "oauth"
       }
     }
   }
   ```

3. 使用者先登录其对应的阿里云 RAM 子账号；首次连接触发浏览器 OAuth 授权，授权后连接器状态为 connected，回到业务流程。

### 端点获取（管理员，仅用户无端点时）

建议由主账号，或具备 `AliyunRAMFullAccess` 与 `AliyunOpenAPIMCPServerFullAccess` 权限的 RAM 子账号操作：

1. **安装官方 OAuth 应用**：登录 RAM 控制台 OAuth 应用管理页（https://ram.console.aliyun.com/applications?activeTab=ThirdParty），点「安装官方应用」安装 OpenAPI MCP Server；安装成功后应用列表显示 `official-api-mcp-server`。
2. **分配访问身份**：进入该应用编辑「分配类型」，二选一——
   - **按需分配**：在「允许访问的身份」中选定可使用阿里云 MCP Server 的 RAM 子账号；
   - **允许所有身份访问**：当前阿里云账号下所有 RAM 子账号均可使用。
3. **复制端点**：登录阿里云 MCP 控制台（https://api.aliyun.com/mcp），复制 Core 版 Streamable HTTP Endpoint（`/mcp` 结尾），分发给使用者。

未安装官方应用或未分配身份时，使用者无法完成 OAuth 授权。

## 调用身份授权

MCP 授权使用的身份决定是否需要本步骤：

- **主账号**：天然具备阿里云设备智能管家调用权限，不涉及本步骤。
- 使用**子账号**时，请主账号或具备 `AliyunRAMFullAccess` 的管理员为该子账号授予所需的阿里云设备智能管家操作权限。

OAuth 应用的「按需分配」模式仅约束子账号能否使用 MCP Server；主账号不受该约束，天然有权限。

调用身份缺少对应 Action 权限时，接口返回 `MaaS.Request.Forbidden`。

## tool 契约

- tool 名：`AlibabaCloud___CallCLI`
- 入参：`command`（aliyun 命令字符串，完整可执行形式）
- 返回：命令 stdout 的响应 JSON 原文（含 `Success` / `Code` / `Message` / `Data`）
- 命令在阿里云**远程沙箱**执行，读不到本地文件——文件直传边界见下方「文件直传边界」
- 调用任一 Action 前先读完对应 `../apis/<Action>.md`：入参必填性与值域只在文档中给出，缺参报错不含值域、无法据此纠正

## 泛化命令规范

向用户说明产品时使用「阿里云设备智能管家」。MCP 调用必须使用产品码 `ThingMind` 和对应接入点。该产品码暂未收录于 aliyun CLI 内置产品元数据，须按以下格式构造泛化命令。

```bash
aliyun ThingMind <Action> --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com [--ParamName value ...]
```

关键规则：

1. **`--force` 必须放在 `ThingMind <Action>` 之后**，放前面报 `unsupported leading option`。
2. **四件套缺一不可**：`--force`、`--method POST`、`--version 2026-05-25`、`--endpoint`。
3. 业务参数跟在后面，参数名 **PascalCase**（`--Query` / `--SessionId` / `--PageNo`）；数组/对象参数传 JSON 字符串（如 `--Attachments '[{"FileKey":"fk"}]'`）。

固定要素：

| 要素 | 作用 |
| --- | --- |
| `--force` | 跳过本地元数据校验（产品未录入 CLI，否则报 product not found） |
| `--method POST` | 本产品接口仅收 POST；CLI 默认 GET，漏写报 `UnsupportedHTTPMethod` |
| `--version` | API 版本 `2026-05-25`，泛化调用无内置元数据须显式给 |
| `--endpoint` | 接入点 `thingmind.cn-shanghai.aliyuncs.com`（地域 `cn-shanghai`），泛化调用须显式给 |

业务流程与能力文档给出 API 名和请求参数；调用时读取对应 `../apis/<Action>.md` 的命令示例，按本节规范填入参数，再作为 `AlibabaCloud___CallCLI` 的 `command` 入参提交。结构化请求中的数组 / 对象按 API 参数类型编码为 JSON 字符串，并按 shell 字符串规则引用。时间戳等动态值在提交前生成确定值，远程调用不展开 `$(...)` 等 shell 替换。

## 传输层约束

两条约束 CLI 不会替你处理：

- **URL 长度**：泛化调用把业务参数与签名参数一起拼进 URL 查询串、请求体为空，单次编码后约 6000 字节上限。`Query` 过长会签名/请求失败——缩短后重试。
- **成功判定**：业务失败也返回 HTTP 200，须解析响应 JSON 的 `Success`；false 时读 `Code` / `Message` / `RequestId`。

## 长耗时 API 的超时

对话类 API（典型 `AgentChat`）服务端最长处理 600 秒，两层须同时放大：

- **命令层**：命令加 `--read-timeout 600`（I/O 读超时，单位秒），与服务端 600 秒上限对齐。
- **连接器层**：MCP 连接器的 Request Timeout 须 ≥600 秒，否则连接器先截断、服务端仍在跑。

任一层短于服务端处理时间，调用都会被提前中断，此时用 `ListMessageBySession` 按 `SessionId` 取回结果。快返回的查询类 API（`ListSession` / `QuerySessionDetail` 等）用默认超时即可。

## 文件直传边界

阿里云设备智能管家 API（含 `GenerateFileUploadConfig` 签发凭证）经 `AlibabaCloud___CallCLI` 远程执行；OSS PostObject 文件直传须由宿主本地 HTTP 客户端（如 curl）完成——CallCLI 在远程沙箱运行，读不到本地文件。详见 [file-upload.md](../capabilities/file-upload.md)。

## 排障（阿里云设备智能管家特有）

| 现象 | 处理 |
| --- | --- |
| `unsupported leading option` | `--force` 放到了 `ThingMind <Action>` 前面，移到其后 |
| `product ThingMind not found` | 泛化调用漏了 `--force` |
| `UnsupportedHTTPMethod` | 漏了 `--method POST` |
| URL 过长 / 签名失败 | `Query` 超约 6000 字节余量，缩短后重试 |
| `MaaS.Request.Forbidden` | 身份缺对应 Action 权限，联系账号管理员 |
| `MaaS.Request.AuthError` | 凭证或时间不对（签名依赖时间），重新完成 OAuth 授权 |
| OAuth 无法授权 | 管理员未安装 / 分配「OpenAPI MCP Server」官方 OAuth 应用 |

业务错误码（`MaaS.*`）完整含义见 [../apis/overview.md](../apis/overview.md)。

## 自定义接入点

换地域或私有接入点，改命令里的 `--endpoint`：

```bash
aliyun ThingMind <Action> --force --method POST --version 2026-05-25 --endpoint thingmind.<region>.aliyuncs.com ...
```