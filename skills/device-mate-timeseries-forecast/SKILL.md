---
name: 时序预测
name_en: device-mate-timeseries-forecast
description: 支持通用时序预测。当用户需要基于本地时序 CSV 预测未来数值，或通过滚动回测评估预测准确率时使用。适用于负荷、销量、流量、传感器等序列。不涉及市场出清或交易报量的价格序列也适用。
description_en: Supports general-purpose time-series forecasting from local CSV files and evaluates forecast accuracy with rolling backtests.
source: alibabacloud-device-mate
---

# 时序预测

> **任何调用前先按 `基础服务（device-mate-core）` 技能 `references/connectors/mcp.md` 自检「阿里云 OpenAPI MCP」连接器就绪**（连接器已连接、其工具在本会话可调用）；未就绪按该文档引导用户配置，就绪后才进入下方编排步骤。
>
> 公共契约与通用纪律收敛在 `基础服务（device-mate-core）` 技能：API 契约见该技能 `references/apis/<Action>.md`，调用规范见 `references/connectors/mcp.md`，通用能力见 `references/capabilities/`。

- 预测未来数值时读 [预测](references/forecast.md)。
- 有窗口真实值并要求评估预测准确率时读 [滚动回测](references/backtest.md)。仅有历史数据时可以预测，准确率需等真实值可用后评估。
- 片区电价、电价入库、电力市场查数和报量走电力交易辅助。查询或取回已有任务走基础服务。

本地预检返回 `READY` 后，按[文件直传](../device-mate-core/references/capabilities/file-upload.md)将所需 CSV 上传到 `task_params`。预测与滚动回测均为一次性任务，省略 `ScheduleSpec` 和 `EventSourceRef`。按[业务任务能力](../device-mate-core/references/capabilities/task.md)建单、处理重试和轮询。创建成功表示已受理，以执行终态和实际产物为准。

从 `ResultFiles` 取实际 `RunSeq`、`FileKey`，经 [BatchGetTaskRunDownloadUrls](../device-mate-core/references/apis/BatchGetTaskRunDownloadUrls.md) 每批最多 50 项签发链接，由宿主下载。按任务、执行序号和回测窗口分目录，使用安全的本地文件名并保留产物映射。链接过期时只重签缺失文件。产物缺失时报告缺项与任务 ID，保留原任务。按对应流程校验并交付本地文件。签名上传响应和临时下载链接只用于传输，避免写入报告、长期日志或交付目录。
