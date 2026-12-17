---
name: 异常检测
name_en: device-mate-anomaly-detection
description: 支持通用时序异常检测。可根据本地设备或业务时序 CSV 判断是否出现用户指定的异常，也可用历史样本和标签做批量建模测评并导出方案。
description_en: Supports general-purpose time-series anomaly detection. Checks local CSV data for a specified anomaly or builds and evaluates detectors in batches using labeled historical data.
source: alibabacloud-device-mate
---

# 异常检测

> **任何调用前先按 `基础服务（device-mate-core）` 技能 `references/connectors/mcp.md` 自检「阿里云 OpenAPI MCP」连接器就绪**（连接器已连接、其工具在本会话可调用）；未就绪按该文档引导用户配置，就绪后才进入下方编排步骤。
>
> 公共契约与通用纪律收敛在 `基础服务（device-mate-core）` 技能：API 契约见该技能 `references/apis/<Action>.md`，调用规范见 `references/connectors/mcp.md`，通用能力见 `references/capabilities/`。

- 直接针对阿里云物联网平台实例开展设备异常检测时，使用[物联网平台助手](../device-mate-iot-assistant/SKILL.md)。
- 给定一段时序和目标异常时读[单样本判定](references/detect.md)。
- 给定多份历史样本，要求测评或沉淀检测方案时读[批量建模测评](references/build.md)。
- 根据故障描述和工单知识库找根因时走故障诊断。查询或取回已有任务走基础服务。

使用原始 CSV 保留现场证据。缺失、重复时间、停机零值等应向用户说明，禁止自行删改后送检。

预检通过后，样本、知识文件和需要单独上传的建模请求按[文件直传](../device-mate-core/references/capabilities/file-upload.md)使用 `task_params`。单样本判定与批量建模测评均为一次性任务，省略 `ScheduleSpec` 和 `EventSourceRef`。按[业务任务能力](../device-mate-core/references/capabilities/task.md)建单、处理重试和轮询。创建成功表示已受理，以执行终态和实际产物为准。

从 `ResultFiles` 取实际 `RunSeq`、`FileKey`，经 [BatchGetTaskRunDownloadUrls](../device-mate-core/references/apis/BatchGetTaskRunDownloadUrls.md) 每批最多 50 项签发链接，由宿主下载。按任务、执行序号分目录，使用安全的本地文件名并保留产物映射。链接过期时只重签缺失文件。产物缺失时报告缺项与任务 ID，保留原任务。按对应流程校验并交付本地文件。签名上传响应和临时下载链接只用于传输，避免写入报告、长期日志或交付目录。
