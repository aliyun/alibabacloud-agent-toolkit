---
name: 故障诊断
name_en: device-mate-fault-diagnosis
description: 支持向阿里云设备智能管家以自然语言描述设备故障现象，结合大模型与已配置的工单知识库完成故障诊断，快速定位问题根因
description_en: Supports describing device fault symptoms in natural language to Alibaba Cloud Device Mate; large models combined with the configured ticket knowledge base complete fault diagnosis and quickly locate the root cause.
source: alibabacloud-device-mate
---

# 故障诊断

> **任何调用前先按 `基础服务（device-mate-core）` 技能 `references/connectors/mcp.md` 自检「阿里云 OpenAPI MCP」连接器就绪**（连接器已连接、其工具在本会话可调用）；未就绪按该文档引导用户配置，就绪后才进入下方编排步骤。
>
> 公共契约与通用纪律收敛在 `基础服务（device-mate-core）` 技能：API 契约见该技能 `references/apis/<Action>.md`，调用规范见 `references/connectors/mcp.md`，通用能力见 `references/capabilities/`。

一句话定位：把设备故障描述一次性提交给阿里云设备智能管家做根因诊断，异步产出结构化诊断报告。执行形态：task 执行型（一次性异步）。

## 适用判断

根据原始时序 CSV 判定指定异常，或根据历史样本做建模测评时，使用[异常检测](../device-mate-anomaly-detection/SKILL.md)。

- 用户描述设备异常 / 故障现象 / 报警，要根因、排查思路或维修建议，且可一次提交完整描述 → 本流程。
- 需要多轮交互式澄清的诊断对话 → 走 `基础服务（device-mate-core）` 技能 `references/capabilities/chat.md`（`AgentChat`）。
- 与电价预测等业务无重叠。

## 编排步骤

一次性诊断使用「检测诊断」场景下的「设备故障诊断（一次性）」模板，直接调用 `CreateTask`，不传 `ScheduleSpec`。

- `SceneCode` = `DETECTION_DIAGNOSIS`
- `Templates` = `["DIAGNOSE_AUTO"]`
- `Params` = `{"query":"<设备故障描述>"}`（`query` 必填；描述含设备 / 部件 / 现象 / 情境，一次提交无需多轮）
- `BizKey` = 设备编码（可选，供 `ListTasks` 找回）

1. 调用 `CreateTask`，传上述场景与模板参数，并按通用任务能力生成 `IdempotencyKey`。
2. 返回 `TaskId` 后调用 `GetTask`，传同一 `TaskId`，轮询至终态。
3. 在 `GetTask.Data.LastRound.Templates[]` 中按创建时的模板码定位，读取 `Runs[0].RunSeq`。查询指定轮时，在 `GetTaskRound.Data.Templates[]` 中按同样方式定位。
4. 调用 `GetTaskRun`，传 `TaskId` 与 `RunSeq`，读取 `ResultSummary` 和 `BizVerdict`。

轮询间隔、超时找回、幂等键纪律见 `基础服务（device-mate-core）` 技能 `references/capabilities/task.md`。

## 结果解读与交付

- `BizVerdict`：`ROOT_CAUSE_IDENTIFIED`（定位到根因）/ `INCONCLUSIVE`（无法定论）。
- `ResultSummary`：结构化诊断报告（根本原因 / 处理建议 / 知识库引用）。转述给用户时保留「根本原因」结论，命中的具象标识（位号 / 编号）原样复述，不概括为上位词。
- 任务 `Status=SUCCEEDED`、单次执行 `Status=SUCCESS` 表示诊断流程完成，`INCONCLUSIVE` 是可能的业务结论。执行失败时读取该 Run 的 `ErrorMessage`。

## 异常与回退

- `MaaS.Task.NotExists` / `MaaS.Task.StatusInvalid` / 创建超时找回 → 见 `基础服务（device-mate-core）` 技能 `references/capabilities/task.md`。
- 描述不足以一次诊断、需多轮澄清 → 回退 `基础服务（device-mate-core）` 技能 `references/capabilities/chat.md`（`AgentChat`）。
