---
name: 基础服务
name_en: device-mate-core
description: 支持用自然语言向阿里云设备智能管家智能体提问，业务意图不明确时询问平台是否支持并从回复继续推进，支持通过对话查询、管理和使用外部系统连接器，支持查询历史任务、查看任务详情与产出文件，支持订阅与额度总览查询
description_en: Supports natural-language questions to the Alibaba Cloud Device Mate agent; when business intent is unclear, asks the platform whether the business is supported and continues from its reply; supports task history queries, task detail and output file viewing, and subscription and quota overview queries. Users can also find, manage and use external system connectors through chat.
source: alibabacloud-device-mate
---

# 基础服务

本技能是阿里云设备智能管家的通用入口与公共契约库，提供自然语言对话、任务与会话管理、订阅与额度查询，以及任务文件直传与取件。API 契约、调用规范与连接器接入统一收敛在本技能的 references 中，供业务技能引用。

## 任务执行模型

任务执行记录按 **Task → Round → Template → Run** 组织。任务持有执行计划，每次受理触发产生一轮，每轮按顺序执行计划中的模板，每个模板可有多次执行尝试。轮内重试保留原轮和历史执行记录。

| 层级 | 含义与查询 |
| --- | --- |
| Task（业务任务） | 用 `TaskId` 调用 `GetTask`，查看任务状态、执行计划和最近一轮。 |
| Round（业务轮次） | 用 `ListTaskRounds` 查询历史，再用 `TaskId` 和 `RoundSeq` 调用 `GetTaskRound`。 |
| Template（轮内模板步骤） | 从轮次的 `Templates[]` 读取。`TemplateSeq` 表示步骤顺序，`TemplateCode` 标识模板，`TemplateDisplayName` 用于展示。 |
| Run（模板执行记录） | 用 `TaskId` 和 `RunSeq` 调用 `GetTaskRun`，查看该次执行的状态、时间、结论和文件。 |

查询指定轮时固定使用 `RoundSeq`。周期或常驻任务的一轮执行结束后，后续触发仍可继续。旧记录没有轮次序号时，仍可查询单次执行详情。调用参数和取件流程见 [业务任务能力](references/capabilities/task.md)。

## 通用管理处理路径

1. **通用能力**：通用任务/会话管理（轮次历史、执行明细、按轮取消与重试、会话与消息管理等）与任务文件直传/取件读本技能 `references/capabilities/` 对应文档：

   | 能力 | 覆盖 | 文档 |
   | --- | --- | --- |
   | 对话与会话 | AgentChat 对话、会话与消息管理、停止卡死对话 | [chat.md](references/capabilities/chat.md) |
   | 连接器 | 仅通过 `AgentChat` 查询和管理连接器、测试连通性、调用外部系统 | [connector.md](references/capabilities/connector.md) |
   | 业务任务 | 受理、轮询、轮次查询与控制、执行详情、产物取件、文件引用入参、场景 introspection | [task.md](references/capabilities/task.md) |
   | 订阅与额度 | 订阅总览、额度预检与订阅类失败解释 | [billing.md](references/capabilities/billing.md) |
   | 文件直传 | 查约束 / 签发凭证 / POST 上传三步 + FileKey 引用 | [file-upload.md](references/capabilities/file-upload.md) |

2. **对话兜底**：业务意图超出通用能力、或不确定是否属设备智能管家职责时，按 [chat.md](references/capabilities/chat.md) 用 `AgentChat` 询问是否支持该业务，或直接以自然语言驱动并从其回复继续。

## 调用前置

任何平台调用前按 [连接器接入与调用规范](references/connectors/mcp.md) 自检「阿里云 OpenAPI MCP」连接器就绪（连接器已连接、其工具在本会话可调用）；未就绪按该文档引导用户完成配置，就绪后才调用。调用任何 Action 前读本技能 [API 总览](references/apis/overview.md) 与对应 `<Action>.md`：入参要求、值域与编排步骤只在那里给出，缺参报错不含值域、无法仅凭报错纠正。

## 共享参考（分层）

- **契约层 `references/apis/`**：overview（公共约定、共享错误码、Action 索引）+ 逐 Action `<Action>.md`（入参必填性/值域、出参、专属错误码、调用示例）。调用任何 Action 前必读对应契约——缺参报错不含值域，无法仅凭报错纠正。
- **能力层 `references/capabilities/`**：通用控制面编排——chat.md（对话与会话）、connector.md（通过对话管理和使用连接器）、task.md（任务受理/轮询/下钻/产物取件/止损）、billing.md（订阅与额度）、file-upload.md（文件直传三步）。通用管理意图命中时读对应文档；业务流程复用通用步骤（轮询、取件、直传）时也读此处，业务技能只写场景特有编排。
- **连接层 `references/connectors/`**：mcp.md（就绪检查、接入流程、身份授权、API 调用规范、传输约束、排障）。就绪检查失败时读接入流程引导用户；调用 API 前读调用规范。
