# 预测分析（广东、河北南网）

路由与公共异常见 [SKILL.md](../SKILL.md)。对已有预测做只读分析，每种分析单独建任务。目标日或区间内须有已完成的预测，不触发新预测。广西暂不支持。

## 参数取值

- 指标计算用闭区间，广东跨度上限 92 天。广东指标计算与单日复盘仅在明确指定回放时刻时加 `asOf`（`YYYY-MM-DD HH:MM:SS`），否则取各日最终生效报量。
- 河北不传 `asOf`。计算指标或单日复盘时，如需按发电侧售电主体方向规则模拟收益（无偏差考核），可提供实际功率或负荷文件（XLS、XLSX、CSV，兼容 HTML 表格导出的 XLS）。按[文件直传](../../device-mate-core/references/capabilities/file-upload.md)上传后，附加 `powerFileKey` 和 `powerFileBizScene=user_custom`，已有会话附件则传对应的 `chat_query_attachment`。未提供文件也可做不含收益的分析。
- 仅在用户明确要求历史对照时给预测解释加 `compareHistory=true`。广东对照 D−9 至 D−3，河北 T+2 对照 D−10 至 D−4。
- 年份用户未给时按当前年推断并向用户复述确认后再发起。

## 编排步骤

1. 调用 `CreateTask`，`SceneCode=ELECTRICITY_PRICE_FORECAST`。按省份和分析类型选一个模板，`BizKey` 用 `<省份>#<类型>#<日期或区间>`，每次新建生成带时间戳的唯一 `IdempotencyKey`。

   | 分析类型 | 广东 Templates | 河北 Templates | Params |
   | --- | --- | --- | --- |
   | 指标计算 | `["PRICE_MODEL_METRIC_GD"]` | `["PRICE_MODEL_METRIC_HE"]` | `{"startDate":"<YYYY-MM-DD>","endDate":"<YYYY-MM-DD>"}` |
   | 单日复盘 | `["PRICE_QUALITY_REVIEW_GD"]` | `["PRICE_QUALITY_REVIEW_HE"]` | `{"targetDate":"<YYYY-MM-DD>"}` |
   | 预测解释 | `["PRICE_FORECAST_EXPLAIN_GD"]` | `["PRICE_FORECAST_EXPLAIN_HE"]` | `{"targetDate":"<YYYY-MM-DD>"}` |

   可选参数按上节「参数取值」补入对应 `Params`。

2. 返回 `TaskId` 后调用 `GetTask`，传同一 `TaskId`，轮询至终态。指标计算 / 复盘预算约 5–15 分钟；预测解释预算约 2–5 分钟。

轮询间隔、超时找回、幂等键纪律见 `基础服务（device-mate-core）` 技能 `references/capabilities/task.md`。

## 结果解读与交付

按 `GetTask` 的响应形态读取目标模板的结果，按平台返回的交付档取件。

- 有 `Data.LastRound` 时，读取 `LastRound.Templates[].Runs[0]` 的 `ResultDetail`，缺省时读取 `ResultSummary`。按 `ResultFiles` 的 `FileName` 识别报告与图表。用同一 `TaskId` 和所需文件的 `RunSeq`、`FileKey` 调用 `BatchGetTaskRunDownloadUrls`，逐项检查签名结果、`DownloadUrl` 和 `ExpireTimestamp`。链接过期时按原坐标重新签发。
- 旧版响应读取 `Data.Templates[].ResultSummary` 中的 `summary` 和 `files`。直接使用 `files` 内的短期签名链接，指标报告取 `metricReportUrl`，复盘报告取 `qualityReportUrl`。值为 `null` 表示该产物缺失。链接过期时用原 `TaskId` 重取 `GetTask`，无需批签。

广东先读取结果中的 `summary.profile`（旧版为 `ResultSummary.summary.profile`），以平台按账户历史选择的交付内容为准。

- `public` 公共档只含公共数据。指标计算交付价格与价差汇总、明细文字，跳过占位图 `daily_revenue.png`，不签发、不下载、不展示。复盘没有推荐报量模拟收益表，三张图正常展示。预测解释保留四项依据。不要把缺少私有负荷或报量内容解释为异常。
- `full` 全量档按实际报告展示收益和图表。预测解释保留六项依据，包括用户负荷预测和报量参考。
- 未返回档位时按实际报告和清单交付，不自行推断档位或补写数据。

下列是产物的基础文件名。清单中的实际文件名可能在扩展名前带日期或日期范围以及执行标记。按基础名和扩展名识别，签发时原样使用清单坐标。

- **指标计算**按原报告 `metric_report.md` 交付指标汇总与逐日明细。报告包含收益时，保留收益汇总表并内嵌每日收益柱状图 `daily_revenue.png`。
- **单日复盘**按 `report.md` 展示方向准确率、报告中已有的模拟收益和效果原因复盘。三张图分别为 `01_direction_heatmap.svg` / `.png` 方向概率热力矩阵、`02_system_load.svg` / `.png` 统调负荷图、`03_actual_spread.svg` / `.png` 实际价差图（SVG/PNG 同图双格式）。
- **预测解释**：`explanation.md` 解释报告 Markdown（预测概览与依据）；`chart.svg` / `chart.png` 电价预测曲线图（矢量原件 / PNG 交付副本）、`spread_chart.svg` / `spread_chart.png` 价差方向图（双格式，无独立价差概率时为空态占位——恒产出）；`brief.json` 内部 brief JSON（仅供核对，不向最终用户展示）。

### 预测解释的天气补齐

平台解释任务成功后，下载 `explanation.md`，把报告正文保存为本次运行的临时 Markdown 文本。按同一次任务的 `targetDate` 执行固定脚本，使用脚本的标准输出作为交付正文，再按下节替换图片引用。临时报告文本、脚本日志和天气明细均供宿主内部使用。

```bash
python3 -B "<本技能目录>/scripts/complete_explanation_weather.py" \
  --date "<本次解释任务的 targetDate>" --report "<临时报告 Markdown>" --province "<广东或河北>"
```

- 脚本发现报告已有【天气】时原样输出。报告缺少该段时，由宿主用 Open-Meteo 查询省份代表点（广东为广州，河北为石家庄），按北京时间校验完整逐小时气温和天气码。目标日最多等 6 秒，两个对照日各最多等 3 秒。目标日可用才插入【天气】，紧邻【临近与相似日】之前，保留原有依据顺序。前一天、上周同一天缺哪个就省略哪个。
- 目标日超时、数据校验失败，或宿主缺 Python 3.9+、无法执行脚本时，直接交付平台原报告与图表。不要重跑任务、换网站或手写天气。只呈现一份解释，天气作为市场背景，独立价差方向和预测结论沿用平台结果。用户要求导出最终报告时，保存同一份交付正文。

### 交付协议（对话宿主，逐步严格执行）

终态后按以下固定顺序组装回复，**逐条执行；禁止清单任一项出现即交付不合格**：

1. **读报告正文**：预测解释按上节获取正文，指标计算和复盘用对应签名链接（旧版为 `metricReportUrl` / `qualityReportUrl`）以纯文本方式读取 `metric_report.md` 或 `report.md`（如 `curl -fsS <URL>`）。默认只在回复中展示正文，避免同时交付报告文件或卡片。
2. **图表下载后内嵌正文直接展示——严禁附件 / 文件卡片形态**：图表签名链接可能含 STS 临时凭证，仅供宿主下载。把 PNG（解释的 `chart.png` 和 `spread_chart.png`，复盘的三张 PNG，含收益的指标报告所引用的 `daily_revenue.png`，广东公共档跳过此图）**下载到本地文件，用 Markdown 图片语法把宿主绝对路径直接写进回复正文**——形如 `![图注](/本地目录/chart.png)`（图注沿用报告 md 原引用的 alt 文本即可），图表随正文**内联渲染**在对应章节文字之后（概览文字 → 两图 → 依据列表），每图只出现一次。**不得**把图表经宿主的文件 / 附件输出通道输出——只出一张带文件名的附件卡片、要用户点开才见图的形态**不是"展示图片"，即交付不合格**。
3. **图片引用与落盘文件必须一字不差，使用绝对路径**：报告 md 内的图片引用是**平台容器内部路径或裸文件名**（如复盘的 `/workspace/outputs/01_direction_heatmap.png`、解释的 `chart.png`），**不得原样搬进回复**；落盘文件名**照引用文件名原样取**（`01_` 前缀等一律保留，不截不改），正文图片引用改写为该落盘文件的**宿主绝对路径**。宿主只对"引用路径能解析到沙箱实际文件"的图片做内联渲染——**文件名或目录对不上，宿主取不到图，整次交付退化成附件卡片**（实测失败形态：引用 `01_direction_heatmap.png` 而落盘写成 `direction_heatmap.png`）。下载链接过期时用原文件坐标重新签发，旧版响应重查 `GetTask` 取新链接，再下载图表。
4. **禁止清单**（默认交付形态下，任一出现即不合格）：
   - 任何预签名 URL**直接出现在回复正文或代码块中**；
   - 图表 PNG 以**附件、文件卡片**形态出现在输出中——图表必须经 Markdown 图片语法内联渲染（见第 2 条），附件卡片即不合格；
   - 正文图片引用解析不到实际落盘文件（落盘文件名 / 目录与引用不一致，见第 3 条）——宿主取不到图，只能以附件卡片兜底，同样不合格；
   - 正文图片引用使用相对路径或裸文件名，导致宿主无法加载图片；
   - 报告 Markdown 以**附件、文件卡片、「查看报告」链接**任何形态出现在输出中（用户明确索要报告原件时才可附件交付）；
   - `brief.json` / `result.json` 任何形态对客展示；
   - 概览 / 依据内容在输出中出现两遍（正文转述 + 卡片重复是典型违例）。
5. **矢量原件**：SVG 矢量原件仅用户明确索要时下载后以文件形式交付（同样不贴 URL）。

- **时效与口径**：链接时效以 `ExpireTimestamp` 为准。按最终报告与 `summary` 呈现数值，天气补齐由固定脚本计算。目标日没有统调负荷修正结果时，报告会自动省略该条目。按报告如实转述，分析时不补算。
- **本地终端型宿主**（无对话渲染能力）按档位保存报告和相应 PNG/SVG，保留原文件名。
