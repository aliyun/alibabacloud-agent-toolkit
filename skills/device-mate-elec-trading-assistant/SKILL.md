---
name: 电力交易辅助
name_en: device-mate-elec-trading-assistant
description: 支持广东、广西、河北南网电价预测，广东用户负荷预测与三档报量，以及广东和河北南网的市场查数、预测分析。未提供广东市场数据而要获取电价预测时，查询公共区已有结果。
description_en: Forecasts electricity prices for Guangdong, Guangxi and southern Hebei. Supports private load forecasting and three-tier bidding for Guangdong, and market queries and forecast analysis for Guangdong and southern Hebei. Retrieves shared Guangdong price forecasts when no market data is supplied.
source: alibabacloud-device-mate
---

# 电力交易辅助

用本地价格序列预测未来数值或做滚动回测，且没有片区电价、电价入库、市场查数或报量需求时，使用[时序预测](../device-mate-timeseries-forecast/SKILL.md)。

> **任何调用前先按 `基础服务（device-mate-core）` 技能 `references/connectors/mcp.md` 自检「阿里云 OpenAPI MCP」连接器就绪**（连接器已连接、其工具在本会话可调用）；未就绪按该文档引导用户配置，就绪后才进入下方编排步骤。
>
> 公共契约与通用纪律收敛在 `基础服务（device-mate-core）` 技能：API 契约见该技能 `references/apis/<Action>.md`，调用规范见 `references/connectors/mcp.md`，通用能力见 `references/capabilities/`。
>
> 已有预测结果的[本地手调](references/forecast.md#广东预测结果手动调整)只需宿主文件和 Python。

## 省份覆盖

| 业务流程 | 支持省份 | 说明 |
| --- | --- | --- |
| 电价预测 | 广西、广东、河北南网 | 广东公共价格由公共数据上报源统一预测 |
| 用户负荷预测与三档报量 | 广东 | 各租户使用自己的负荷数据和公共价格预测 |
| 指标计算、单日复盘、预测解释 | 广东、河北南网 | 只分析已有预测，河北可附实际功率文件计算模拟收益 |
| 市场查数与天气对比 | 广东、河北南网 | 推荐报量查询仅广东支持 |

## 流程路由

**广东先区分市场数据和用户负荷。** 用户没有提供市场数据时，即使说「跑一下明天的电价预测」「新建任务获取最新预测」「测试预测能力」，也通过市场查数获取公共区预测，向用户说明数据来源。只有公共数据上报源可以运行广东价格预测。用户已提供市场数据时直接按文件类型进入相应流程，由平台校验写入权限。复用历史重跑的例外见下表。广西和河北不受此限制。

| 用户意图 | 流程细则 |
| --- | --- |
| 获取广东已有价格预测、实际行情、多日日前价，或查询已留痕的推荐报量 | [市场查数](references/query.md)，不发起价格推理 |
| 提供广东市场披露 ZIP 或同类原始表文件夹 | [公共价格任务](references/forecast.md#广东原始披露包一键链)，还要报量时继续[负荷预测与报量](references/forecast.md#广东负荷预测与报量) |
| 提供广东用户负荷文件或已有私有负荷历史，要预测负荷或报量 | [广东负荷预测与报量](references/forecast.md#广东负荷预测与报量)，无需重新预测公共价格 |
| 提供广西或广东规整市场 CSV/XLS/XLSX 并要预测 | [导入后另建预测任务](references/forecast.md#编排步骤) |
| 提供河北南网 public_curve 宽表（单个 XLS/XLSX/CSV） | [河北原始曲线一键链](references/forecast.md#河北原始曲线一键链)，可仅入库 |
| 历史已入库，明确要求重跑目标日 | [复用已入库历史](references/forecast.md#预测复用已入库历史)，广东仅限用户明确确认当前连接为公共数据上报源并指定重跑目标日 |
| 修改已交付广东结果中指定小时的正价差概率或推荐报量 | [广东预测结果手动调整](references/forecast.md#广东预测结果手动调整) |
| 对已有预测算区间指标（MAE、WMAPE、方向准确率）、模拟收益、单日复盘或解释依据 | [预测分析](references/analysis.md) |
| 查河北南网行情或已有预测，或与天气对比 | [市场查数](references/query.md) |

## 场景与模板（固定值，直接取用）

`SceneCode` 统一为 `ELECTRICITY_PRICE_FORECAST`。每行是一项独立任务，按所列顺序传 `Templates`，参数使用内联 `Params`。不要跨省混用或把广东公共价格与私有负荷合并到同一任务。

| 流程 | Templates | 省份 |
| --- | --- | --- |
| 规整文件导入 | `["PRICE_DATA_IMPORT"]` 或 `["PRICE_DATA_IMPORT_GD"]` | 广西或广东，单独建单 |
| 单独预测 | `["PRICE_FORECAST"]`、`["PRICE_FORECAST_GD"]` 或 `["PRICE_FORECAST_HE"]` | 广西、广东或河北 |
| 披露包解析、入库与公共价格预测 | `["PRICE_DOC_PARSE_GD","PRICE_PARSE_INGEST_GD","PRICE_FORECAST_GD"]` | 广东 |
| 已有负荷历史，预测负荷并报量 | `["PRICE_USER_LOAD_FORECAST_GD","PRICE_BIDDING_GD"]` | 广东 |
| 整份负荷文件导入、预测负荷并报量 | `["PRICE_USER_LOAD_IMPORT_GD","PRICE_USER_LOAD_FORECAST_GD","PRICE_BIDDING_GD"]` | 广东 |
| 解析、入库与预测 | `["PRICE_DOC_PARSE_HE","PRICE_PARSE_INGEST_HE","PRICE_FORECAST_HE"]`，仅入库时去掉末项 | 河北 |
| 分析 | 按[分析模板表](references/analysis.md#编排步骤)选单模板 | 广东、河北 |
| 查数 | 由 `scripts/plan_market_query.py` 生成每项任务 | 广东、河北 |

河北仅通过原始曲线解析链入库。机器直报通道 `PRICE_DATA_INGEST_HE` 不经本套件。

## 公共异常与回退

- 每次新建任务（含同日、同区间重跑）都使用新的 `IdempotencyKey`。查数原样使用本次计划生成的键，导入、预测与分析按各自的规则生成带时间戳的键。仅同一次创建超时后重试才复用原键。
- 导入 run `FAILED` → 复述 `errorMessage` 的业务语义（缺列 / 别名未识别 / 日期不连续），请用户修正文件后重新上传取新 `FileKey` 建新 task；失败可能发生在分批入库之后，不承诺数据库完全未写入。
- `errorMessage` 含 `INSUFFICIENT_HISTORY`（历史不足）→ 该错误附带缺失或不完整的日期清单，转述清单后先走导入补齐这些日期，再重新发起预测，不在原预测 task 上重试。
- `CreateTask` 校验失败（`province` / `unit` / `fileKey` / `fileBizScene` 不合法，日期格式 / 跨度超限 / endDate 早于 startDate）→ 按提示修正参数重试或重建 task；不用 `ParamsUri` 绕过。
- 省份与模板不匹配、混用广西 / 广东 / 河北模板 → 改用同省模板重建 task。
- 上传对象不存在（`MaaS.Chat.FileNotExists` 或归档期报源文件不存在）→ 重新上传取新 `FileKey`，不在原 task 上重试。
- 创建超时 → 调用 `ListTasks`，传 `SceneCode=ELECTRICITY_PRICE_FORECAST` 与原 `BizKey` 找回任务。
- 分析 `FAILED` 且错误提示区间无已完成预测记录 → 转述"该日期范围没有已完成的预测"，请用户确认日期或预测记录是否已就绪，不在原 task 重试。
- 广东全量档指标计算中报量缺失不失败：报告收益列按平台报量留痕如实缺省，不编造收益值。
- 省份特有的回退（广东 / 河北链首归档节点自检、轮询预算与提示节点）见 [references/forecast.md](references/forecast.md) 对应章节。
