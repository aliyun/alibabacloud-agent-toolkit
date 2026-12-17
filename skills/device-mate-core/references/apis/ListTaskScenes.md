# ListTaskScenes

列出当前租户可见的业务场景和执行单元（模板）。过滤后没有可用模板的场景不会返回。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `AgentExposableOnly` | Boolean | 否 | Agent 自主选择模板时必须传 `true`，仅返回允许自主发起的模板。传 `false` 或省略时返回当前租户可见的全部模板。 |

## 出参

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `Data[].SceneCode` | String | 场景码 |
| `Data[].DisplayName` | String | 场景展示名 |
| `Data[].Description` | String | 场景描述——判断业务是否落在该场景的唯一依据 |
| `Data[].Icon` | String | 场景图标 |
| `Data[].Templates[].TemplateCode` | String | 执行单元码 |
| `Data[].Templates[].DisplayName` | String | 执行单元展示名 |
| `Data[].Templates[].Description` | String | 输入从哪里来 / 输出到哪里去——选单元与定顺序的唯一依据 |
| `Data[].Templates[].SupportedExecModes` | Array(String) | 支持的执行形态，ONE_SHOT / SCHEDULED / RESIDENT |
| `Data[].Templates[].SupportedInputModes` | Array(String) | 支持的参数提交方式，INLINE / FILE |
| `Data[].Templates[].RequiresEventSourceRef` | Boolean | 是否需要事件源引用 |
| `Data[].Templates[].HasParamsSchema` | Boolean | 是否有参数 schema，有时通过 `DescribeTaskScene` 读取 |

## 注意

- 自主选择模板时，若结果为空，告知用户通过控制台或 OpenAPI 发起，不得改从全量目录中选择。

## 调用示例

以下 agent 自主发起场景的内省示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交。

```bash
aliyun ThingMind ListTaskScenes --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --AgentExposableOnly true
```
