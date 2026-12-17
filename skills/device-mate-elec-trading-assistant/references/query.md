# 市场查数（广东、河北南网）

路由见 [SKILL.md](../SKILL.md)。[预测与报量](forecast.md)和[预测分析](analysis.md)分别执行。查数读取实际行情、已有预测和广东已留痕的推荐报量，可与天气对比。

- 广东默认使用 `PRICE_MARKET_QUERY_GD`。用户未给市场数据而要获取、测试或更新广东电价预测时，查询公共区已有预测。推荐报量查询使用 `PRICE_STRATEGY_QUERY_GD`。时段按起点计，15 分钟点为 00:00–23:45，小时点为 00:00–23:00。
- 河北南网使用 `PRICE_MARKET_QUERY_HE`。时段按终点计，运行日为 00:15 至次日 00:00，小时点为 01:00–24:00。河北不支持推荐报量查询。

## 启动

### 先用词表生成计划

把用户原句交给宿主脚本。首次启动直接运行命令。词表由脚本加载。可用 `--province 河北` 显式指定省份，省略时按问句中的省份或地市识别，默认广东。结构化意图须保留省份，河北可用 `"province":"河北"`。

```bash
python3 -B "<本技能目录>/scripts/plan_market_query.py" \
  --query "<用户原句>" --work-dir "<本次私有工作目录>"
```

按 shell 字符串规则引用原句，也可用 `--query-file` 指向宿主保存的原文。日期以北京时间当日为基准，宿主已有明确基准日时用 `--reference-date YYYY-MM-DD`。脚本输出 `ready` 时，直接使用 `jobs[].action`、`jobs[].request` 和 `plan`。`action` 为 API 名，`request` 为请求参数对象。后续按同一计划执行。

词表包含常用别名、平台 `metric`／`field`、实际或预测的列名及粒度。

| 问法 | 脚本行为 |
| --- | --- |
| 昨天统调负荷／昨天实际统调负荷 | 走 `system-load`，按问法选择预测与实际两条线或只画实际。广东行情语境下的「负荷」默认统调负荷。 |
| 本周二和上周二负荷对比 | 两笔单日查询，同一张图按北京时间日内时刻叠加。 |
| 最近 7 天风电出力走势 | 连续区间合成一个任务，画完整时间轴。 |
| 昨天实时正备用／实际日前价／用户用电量预测 | 按词表选择服务参数和绘图列。明确的字段名也可直接识别。 |
| 比较上周二和上上周二的真实价差 | 两笔单日查询，对比实际小时价差。 |
| 最近一周价差方向 | 读取独立正价差概率，画日期×小时热力图。 |
| 昨天三档报量／昨天 12 点时的均衡档 | 查询推荐策略，明确定义回放时刻才传 `asOf`。 |
| 上周二、上上周二相比今天的天气如何，那两天真实价差呢 | 本地查询三个日期的天气，市场任务只查两个历史交易日。在同一批触发。 |

仅在 `status=needs_intent` 时做一次补充理解，结合当前对话确认日期、指标或指代。可查看 [固定词表](../resources/query_intents.json) 选用已有字段和指标。参数齐全时写一个结构化 JSON，使用同一脚本的 `--intent "<文件>"` 代替 `--query`。由脚本生成统一的任务计划与请求参数。

```json
{
  "queries": [{"metric": "system-load", "dates": ["2026-11-17", "2026-11-24"], "view": "actual", "compare": true}],
  "weather": {"dates": ["2026-11-17", "2026-11-24", "2026-11-26"], "location": "广州", "compare": true}
}
```

`queries` 每项在 `metric`、`field`、`strategy: true` 中选一项，`dates` 写明确日期。`view` 可为 `all`、`actual`、`forecast`。`time_window` 可传 `["14:00", "18:00"]`，只筛绘图。策略可带 `tiers` 与北京时间 `as_of`。天气和市场按需要保留，天气地点未指定时广东用广州、河北用石家庄。确实缺少日期、口径或地点时才向用户确认。超出既有查询和绘图模板的要求，如实际申报、评估、因果解释，按原业务路由处理。

### 发齐任务再等待

- 对每个 `jobs[]`，调用 `action` 指定的 `CreateTask` API，请求参数取 `request`，包含 `SceneCode`、`Templates`、`Params`、`BizKey`、`IdempotencyKey`；调用方式按 `基础服务（device-mate-core）` 技能的 API 契约处理。多个任务优先并行提交。宿主仅支持逐次调用时，先发齐 `CreateTask`，再轮询各 `TaskId`。关联 `jobs[].id`、`biz_key` 和返回的 `TaskId`。同一创建动作超时先按 `biz_key` 找回，再决定是否用原 `idempotency_key` 续发。
- `weather=true` 时，同时在宿主运行 `python3 -B "<本技能目录>/scripts/fetch_query_weather.py" --plan "<plan>"`。该脚本只发起本地天气查询，并记录天气日期、代表点和数据来源。历史再分析和预报接口来源在 CSV 中分别标注。天气超时继续市场支路。
- 各 `TaskId` 受理后立即查询，仍执行时按 `基础服务（device-mate-core）` 技能 `references/capabilities/task.md`「轮询与下钻」每 10 秒查一次，同一任务最多一个请求在途。已到终态的日期不继续轮询。用宿主文件工具保存每个终态 `GetTask` 的完整 JSON 或 MCP JSON 封装。

## 取件并展示

旧版响应从 `Data.Templates[]` 对应模板的 `ResultSummary.files` 读取 `marketDataUrl`、`strategyDataUrl` 或 `csvUrl`，无需批签。轮次响应成功后，核对查询范围时优先读取目标 Run 的 `ResultDetail`，缺省时读取 `ResultSummary`。从目标模板的 `Data.LastRound.Templates[].Runs[0].ResultFiles` 取 CSV 的 `RunSeq` 与 `FileKey`，用该任务的 `TaskId` 调用 `BatchGetTaskRunDownloadUrls` 并保存完整签名响应，再运行固定交付命令。同一轮收齐的响应一起传。某日已完成且其余日期仍在跑时，追加 `--fetch-only` 先缓存 CSV，最后调用时沿用同一计划。已缓存的响应可省略。

```bash
python3 -B "<本技能目录>/scripts/deliver_market_query.py" \
  --plan "<plan>" --output-dir "<宿主可展示的新目录>" \
  --response "<job_id>" "<TaskId>" "<完整 GetTask JSON>" \
  --download-response "<job_id>" "<完整批签响应 JSON>"
```

每笔终态对应一次 `--response`。每份签名响应以同一个 `job_id` 传给 `--download-response`，两项均可重复。处理 `refresh` 时仅重取回执列出的查询。轮次响应按原坐标重新签发一次，缺少坐标时用 `GetTask` 或 `GetTaskRun` 核对清单。旧版响应用原 `TaskId` 重取一次 `GetTask`，省略 `--download-response`。宿主等待预算用尽或部分任务无法取回时，追加 `--allow-partial` 交付可用结果。具体缺数或失败日期以脚本 JSON 为准。

- 交付脚本按执行序号和文件键匹配本次查询的 CSV。CSV 按下载的原始字节交付，每日文件放在独立目录，避免同名冲突。图表模板由脚本确定，跨日对比只画一张市场图。最终按 `files.charts` 的宿主绝对路径原样内嵌 PNG，并按 `files.csv` 附文件。
- 广东日前、实时预测价格及其单列查询按整点交付，保留 `spread_probability`（正价差概率，0–1）与 `spread_probability_direction`（1 正、0 负）。其他逐时指标按整点交付，负荷和新能源等 15 分钟指标保留原粒度。
- 市场查数从结果的 `files.multidayDataUrl` 获取多日日前预测，按查询区间内最新目标日锚定，与主 CSV 一起交付。键值为 `null` 或文件仅有表头时说明该区间无公共多日预测。轮次清单按唯一 CSV 坐标获取主表，未提供随件链接时只交付主表，不按文件名猜测随件。策略查询无多日随件。
- 实际价差优先用同批原始日前及实时实际价分别求各小时非空均值，再用实时均价减日前均价。已有规范小时价差列时直接读取。任一侧全空时断线。独立方向只使用独立预测字段，价格预测仅用于展示。策略图和文件都表示推荐报量，倍率保留原值。
- 绘图用宿主 Python 3.9+ 和 Matplotlib 3.6+。脚本自动检查宿主中文字体，可用 `--font-file "<宿主字体路径>"` 指定已有字体。绘图失败时先交付已下载的原始 CSV，说明脚本返回的原因。补齐字体或环境后，复用同一计划和缓存重新运行交付命令。
- 联调时记录收到问句、首批建单发出、最后一笔终态及本地展示完成的时间。脚本回执的 `plan_ms` 记录计划生成耗时，`fetch_ms` 和 `render_ms` 分别记录取件和生成本地文件的耗时。
