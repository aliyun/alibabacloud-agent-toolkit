---
name: 物联网平台助手
name_en: device-mate-iot-assistant
description: 支持通过阿里云设备智能管家检测阿里云物联网平台专属版和公共云版上的设备异常。平台巡检仅支持阿里云物联网平台专属版，可按需将巡检结论推送至钉钉群等指定目标。
description_en: Detects device anomalies on both the dedicated and public cloud editions of Alibaba Cloud IoT Platform via Device Mate. Only Alibaba Cloud IoT Platform Dedicated Edition supports instance health checks. Findings can be sent through a designated connector such as a DingTalk group webhook.
source: alibabacloud-device-mate
---

# 物联网平台助手

> **任何调用前先按 `基础服务（device-mate-core）` 技能 `references/connectors/mcp.md` 自检「阿里云 OpenAPI MCP」连接器就绪**（连接器已连接、其工具在本会话可调用）；未就绪按该文档引导用户配置，就绪后才进入下方编排步骤。
>
> 公共契约与通用纪律收敛在 `基础服务（device-mate-core）` 技能：API 契约见该技能 `references/apis/<Action>.md`，调用规范见 `references/connectors/mcp.md`，通用能力见 `references/capabilities/`。

## 适用判断

- 需要找出异常设备并查看逐台证据时，使用**设备异常检测**，支持阿里云物联网平台专属版（`IOT_STACK`）和公共云版（`IOT_CLOUD`）。
- 需要检查实例整体运行状况时，使用**物联网平台巡检**，仅支持阿里云物联网平台专属版。公共云版实例请直接说明暂不支持平台巡检，不创建巡检任务。

本地 CSV 判异常走[异常检测](../device-mate-anomaly-detection/SKILL.md)，根据故障描述找根因走[故障诊断](../device-mate-fault-diagnosis/SKILL.md)。跟进已有任务走[基础服务](../device-mate-core/SKILL.md)，沿用原 TaskId。

## 编排步骤

1. 确定目标实例的连接器。已明确连接 ID 和类型时直接复用。需要查询或管理连接器时，按[连接器操作说明](../device-mate-core/references/capabilities/connector.md)只通过 `AgentChat` 操作。
2. 查询时用自然语言说明目标，例如「只查询阿里云物联网平台专属版中“上海生产”实例对应的连接器，返回名称、类型和连接 ID，不执行巡检」。从 `Data.Reply.Content` 确认匹配结果。多条匹配时请用户选择，缺少信息时沿用 `Data.SessionId` 追问。不要将实例 ID、ProductKey 或 MCP 地址当作连接 ID。
3. 目标明确后按下表调用 [CreateTask](../device-mate-core/references/apis/CreateTask.md)，两项业务分别建单。`Templates` 传单元素 JSON 数组字符串，`Params` 传下文对应的 JSON 字符串。用 `Title` 写明实例和任务目的，`BizKey` 可用连接 ID，按[业务任务能力](../device-mate-core/references/capabilities/task.md)生成 `IdempotencyKey` 并处理创建超时。

| 业务 | SceneCode | Templates |
| --- | --- | --- |
| 设备异常检测（专用 Task） | `DETECTION_DIAGNOSIS` | `["IOT_DEVICE_ANOMALY_DETECTION"]` |
| 物联网平台巡检（自定义 Task） | `CUSTOM` | `["CUSTOM_TASK"]` |

两项业务各用一个 `NORMAL` 模板。执行时间只影响 `ScheduleSpec`，保持 `SceneCode` 和 `Templates` 不变。

- 立即执行时省略 `ScheduleSpec`。
- 指定未来时刻执行一次时传 `{"mode":"ONE_TIME","fireAt":<Unix 毫秒>}` 的 JSON 字符串。
- 周期执行时传六段 cron，如每天 09:00 为 `0 0 9 * * ?`（调度时区）。滚动时间窗写成「执行前 24 小时」等相对表述。

## 设备异常检测

`Params` 只传 `connectorId` 和 `taskDescription`。后者为 1～2000 字符，写清产品范围、设备筛选条件、证据时间窗和判定标准。保留用户给出的 ProductKey、设备名、阈值和单位。用户指向特定产品但无法确定范围时先澄清，遗漏产品范围会检测整个实例。

```json
{"connectorId":"<连接 ID>","taskDescription":"检测 ProductKey 为 <产品 KEY> 的在线设备，检查最近 24 小时的上报。出现 error 事件或连续 30 分钟未上报温度即记为异常，列出设备名、异常时间和证据。"}
```

- 默认不限设备状态，回看最近 7 天。未给判据时按告警或错误事件、在线设备上报中断、属性突变或长期不变检测。仅在用户明确要求时把离线本身判为异常。业务阈值以用户给出的正常区间为准。
- 服务端自动分片。用户指定批量时写入描述，如「每批 200 台」，范围 10～1000 台，默认 1000 台，单任务最多 1000 片。
- 交付实际检测数、异常数、跳过数和主要异常证据，附正常设备分布 CSV、异常清单 CSV 和总报告 Markdown。说明截断、失败分片和证据缺口。零匹配时明确「未匹配到设备，未执行检测」。

## 物联网平台巡检

自定义 Task 的 `Params` 只传 `query`。写明阿里云物联网平台专属版实例对应的连接 ID 和用户的交付要求，具体流程由 Job Agent 的实例巡检技能执行。

```json
{"query":"巡检连接器 <实例连接 ID> 对应的阿里云物联网平台专属版实例，生成巡检报告。"}
```

用户也可以要求「每天早上 9 点巡检上海生产实例，完成后把结论发到运维钉钉群」。此时 `ScheduleSpec` 传 `0 0 9 * * ?`，将推送要求写入同一个 `query`。

```json
{"query":"使用连接器 <实例连接 ID> 巡检阿里云物联网平台专属版的上海生产实例，生成巡检报告。巡检完成后，通过钉钉 Webhook 连接器 <推送连接 ID> 将巡检结论推送到运维群。"}
```

仅在用户明确要求推送时加入投递指令。推送连接 ID 未知时，通过 `AgentChat` 询问「只查询运维群对应的钉钉 Webhook 连接器，返回名称和连接 ID，不发送消息」。目标不明确时先请用户确认。将推送连接 ID 与实例连接 ID 分开填写，`query` 中不写 Webhook 地址或密钥。

## 结果解读与交付

按[业务任务能力](../device-mate-core/references/capabilities/task.md)告知 TaskId 并查询 `GetTask`。周期任务回报计划、状态和可用的下次触发时间，跟进具体轮次时锁定 RoundSeq。一次性任务轮询至终态或等待预算耗尽。

从目标轮次按模板码定位 `Templates[].Runs[0]`，按需用 `TaskId + RunSeq` 查询 `GetTaskRun`。根据摘要与报告说明结果，按 `ResultFiles` 清单签发下载链接。要求推送时，分别说明巡检结论和实际投递结果。没有投递回执时说明推送状态未确认，不重复发送。
