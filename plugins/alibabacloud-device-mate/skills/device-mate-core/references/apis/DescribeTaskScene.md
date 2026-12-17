# DescribeTaskScene

深看单个场景：返回场景完整信息与执行单元清单，供运行时内省复核单元契约（输入来源 / 输出去向 / 执行形态）。与 `ListTaskScenes` 同为可选内省动作，非外部集成业务发现的前置——`SceneCode` / `Templates` 以业务流程文档固定值为准。

## 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `SceneCode` | String | 是 | 场景码（`ListTaskScenes` 返回的 `SceneCode`） |
| `TemplateCodes` | RepeatList(String) | 否 | 按模板编码筛选，默认返回该场景下所有可见模板 |

## 出参

单场景对象，结构与 `ListTaskScenes` 单项一致：`Data.SceneCode` / `DisplayName` / `Description` / `Icon` 与 `Data.Templates[]`（TemplateCode / DisplayName / Description / SupportedExecModes / SupportedInputModes / RequiresEventSourceRef / HasParamsSchema / ParamsSchema）。传入 `TemplateCodes` 时，返回命中的可见模板，保留场景内的顺序。全部未命中时 `Data` 为空。

## 专属错误码

| Code | 含义 | 处理 |
| --- | --- | --- |
| `MaaS.Task.SceneNotExists` | 场景码不存在 | 核对业务流程文档给定的 `SceneCode` 固定值 |

## 调用示例

以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交，占位值按本页契约替换。

```bash
aliyun ThingMind DescribeTaskScene --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --SceneCode '<SceneCode>'
```
