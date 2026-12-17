# 电价预测与报量

路由与公共异常见 [SKILL.md](../SKILL.md)。广东公共价格预测与私有负荷报量分别建单。未提供市场数据而要获取广东电价预测时，走[市场查数](query.md)。

## 参数取值

- `province`：`广西` / `广东` / `河北`，必须与所选模板同省。
- `unit`：广西必填，5 选 1 —— `4513212T1`、`4513211T1`、`4509231T1`、`4509232T1`、`4507021T2`。广东为省级预测，导入和披露包任务不传 `unit`，单独预测时显式传 `gd-province`。河北同为省级预测：预测 task 显式传 `he-province`，一键链 `Params` 不传 `unit`。
- `targetDate`：`YYYY-MM-DD`，预测目标日，单独预测和广东负荷报量两模板任务显式传入。披露包、负荷文件三模板任务和河北原始曲线由平台推导。

## 文件上传与引用

有文件输入时，按[通用文件上传流程](../../device-mate-core/references/capabilities/file-upload.md)完成直传。把 `Data.FileKey` 原样填入内联 `Params` 的指定字段，并将 `fileBizScene` 设为上传时的 `BizScene`。不传 `ParamsUri` 或 `Data.ObjectKey`。

| 输入文件 | `BizScene` | `Params` 中的文件字段 |
| --- | --- | --- |
| 广西、广东规整市场数据或广东用户负荷文件 | `task_params` | `fileKey`（≤256 字符），如 `params_{16位随机}.csv` |
| 广东披露包或河北原始曲线 | `user_custom` | `rawFileKey`（≤512 字符），保留完整相对路径，如 `ele_price_forcast/origin_file/2026-12-02/xxx.xls` |

历史导入模板 `PRICE_DATA_IMPORT`、`PRICE_DATA_IMPORT_GD` 根据 `fileBizScene` 定位文件，执行时将文件归档到 `runtime/{RunId}/input/`。

广东披露包、广东负荷文件和河北原始曲线共用 `upload_gd_disclosure.py`。由 Agent 调用 MCP 获取上传配置，优先将完整成功响应直接保存为私有工作目录下的 `upload-config.json`。需要转写时，按[上传配置保存与核对](../../device-mate-core/references/capabilities/file-upload.md#上传配置保存与核对)回读并逐项比对原响应。脚本读取已保存的配置，向返回的 `Endpoint` 直传文件。格式校验无法发现所有转写错误。

| 脚本结果 | 后续操作 |
| --- | --- |
| `success=true` 且 `upload_status=204` | 将脚本返回的 `file_key` 原样填入对应字段，继续建单。 |
| `next_action=reload_raw_config` | 回读配置并核对原响应，修正转写错误后重试。仍无法核实字段或核对一致后令牌仍被拒时，按通用流程重新签发一次。 |
| `next_action=refresh_upload_config` | 先核对签名字段，确需换签时为同一文件重新签发一次，整套使用新配置。 |

新配置仍无法准确保存、重试仍失败或出现其他上传错误时，说明上传未完成，不创建任务。

## 前置：数据文件与历史窗口

以下要求适用于广西、广东规整市场数据。原始披露包、私有负荷文件和河北宽表分别按下文对应流程处理。

- 文件为原始 **CSV / XLS / XLSX**，直接上传，不做格式转换；扩展名是下游判定文件格式的唯一依据，不得改名换后缀。
- 列结构以集成方手上的电价数据契约（CSV 列名契约）为准：广西 15 分钟粒度、每天 96 点，时间键为 `date_time` 或 `date` + `time_order` 合成（三列并存时链路逐行一致性校验，不一致直接失败），35 个业务指标列——价差列由入库链路自动计算，无需在文件中提供；广东为 `unit` + `timestamp` + 30 个 `DATA_TYPE` 列的 96 点/日网格。字段级清单本技能不内嵌，也不经 `AgentChat` 等对话动作向平台查询——以手上的契约文件与实际 CSV 表头为准。
- 广西历史数据所有业务列必须有值、日期连续不留空天；一份文件含多个合法 `unit` 时按片区拆分导入，不依赖链路静默筛选。广东 30 列可空，缺列如实透传。
- 预测需目标日前 7 天历史已入库（7 天 × 96 点）。首次集成或历史有缺口时先走导入补齐，再发起预测。
- 一次可导入 1 个月至半年历史数据；协议支持的单文件上限为 250 天/单元。

## 编排步骤

1. 按 `基础服务（device-mate-core）` 技能 `references/capabilities/file-upload.md` 上传历史文件，`BizScene=task_params`。调用 `GenerateFileUploadConfig` 时传 `BizKey=<省份或片区#日期范围>`、`FileName=<原文件名>`、`FileSize=<字节数>`；上传成功后取 `Data.FileKey`。
2. 调用 `CreateTask` 建导入任务：`SceneCode=ELECTRICITY_PRICE_FORECAST`、`Templates=["PRICE_DATA_IMPORT"]`、`Params={"province":"广西","unit":"4513212T1","fileKey":"<FileKey>","fileBizScene":"task_params"}`。`BizKey` 用 `<省份或片区#日期范围>`，`IdempotencyKey` 用 `导入#广西#4513212T1#<时间戳>`，每次业务动作生成唯一键。
3. 返回 `TaskId` 后调用 `GetTask`，传同一 `TaskId`，轮询导入任务至终态。
4. 导入成功后另调 `CreateTask` 建预测任务：`SceneCode=ELECTRICITY_PRICE_FORECAST`、`Templates=["PRICE_FORECAST"]`、`Params={"province":"广西","unit":"4513212T1","targetDate":"<YYYY-MM-DD>"}`。`BizKey` 用 `<省份或片区#targetDate>`，`IdempotencyKey` 用 `预测#广西#4513212T1#<targetDate>#<时间戳>`。
5. 返回新的 `TaskId` 后调用 `GetTask`，传该预测任务的 `TaskId`，轮询至终态。

广东导入用 `["PRICE_DATA_IMPORT_GD"]`、`Params` 只填 `{"province":"广东","fileKey":"<FileKey>","fileBizScene":"task_params"}`（不传 `unit`，平台按省级 `gd-province` 处理）；预测用 `["PRICE_FORECAST_GD"]`、`Params` 的 `unit` 固定 `gd-province`。

轮询间隔、超时找回、幂等键纪律见 `基础服务（device-mate-core）` 技能 `references/capabilities/task.md`。同一份文件重试导入复用同一 `FileKey`，不必重复上传；文件本身有问题须修正后重新上传取新 `FileKey`。**每次发起导入 / 预测（含同一天重跑）都生成新的带时间戳 `IdempotencyKey`；仅同一次动作的 CreateTimeout 重试复用同一键。**

## 结果解读与交付

- 导入步骤的 `ResultSummary` 提供处理范围和行数。`overwriteRows` 与 `backfillRows` 是本次尝试的处理量，`priorWatermarks` 是处理前的水位，均不能作为新增行数。
- 有 `GetTask.Data.LastRound` 时，从 `LastRound.Templates[]` 选择目标步骤，读取 `Runs[0].ResultDetail`，缺省时读取 `ResultSummary`。按 `ResultFiles` 清单批签，链接到期后用原坐标重新签发。旧版响应从 `Data.Templates[]` 选择目标步骤，读取 `ResultSummary` 及其 `files` 内的短期签名链接，过期时用原 `TaskId` 重取 `GetTask`。
- 广西按原文件名交付曲线图、日前与实时增强 CSV、价差方向 CSV，缺件如实说明。广东单独预测按[广东主链结果取件与交付](#广东主链结果取件与交付)中的公共价格清单取件。

## 预测复用已入库历史

广东仅在用户明确确认当前连接是公共数据上报源、且明确要求重跑指定历史目标日时走本节。其余广东价格请求走[市场查数](query.md)。广西和河北不受此限制。

历史已入库、只需重跑某目标日预测时不上传文件：`Templates` 用单模板 `["PRICE_FORECAST"]`（广东 `["PRICE_FORECAST_GD"]`，河北 `["PRICE_FORECAST_HE"]`）+ inline `Params` `{"province":"<广西|广东|河北>","unit":"<片区>","targetDate":"<YYYY-MM-DD>"}`（三字段均必填，`unit` 取值见「参数取值」：广西片区码、广东 `gd-province`、河北 `he-province`）直接受理——`PRICE_FORECAST` 作链首时从 `task.params` 读取三要素。`IdempotencyKey` 每次生成唯一键（`预测#<省份>#<unit>#<targetDate>#<时间戳>`）——重跑同目标日是新的业务动作，必须能新建 Task。河北单独预测要求目标日前 7 天历史已入库（按 `trade_date` 运行日口径，需先走过河北解析入库链补齐），失败处置同 [公共异常与回退](../SKILL.md#公共异常与回退)。轮询、结果解读与异常回退同上。

## 广东原始披露包一键链

一次接受一个广东电力交易中心的**原始披露 ZIP 或文件夹**，可含多个数据日的信息披露查询预测/实际信息、日前/实时节点电价查询、现货分时分类型出清电量、售电公司分时电量列表等原始表。本节只为公共数据上报源创建价格任务（任务 1），解析、入库后生成公共价格预测。需要报量时再建独立的负荷报量任务（任务 2）。

### 广东准备输入

主 Agent 直接按本节顺序执行。只做一次输入准备，不派子 Agent 核验，不提前读取或运行取件脚本。同一次准备命令完成格式识别、标准化和打包。输入准备和上传脚本使用 Python 3.9+ 标准库。

优先使用用户指定的工作目录。用户未指定时，优先使用本次上传的 ZIP 或披露文件夹的父目录。若该父目录不可写，改用宿主提供的可写临时目录。在选定目录下为本任务创建私有子目录，将子目录路径传给 `--work-dir`，并在同一次宿主工具调用中运行准备脚本。

```bash
python3 -B "<本技能目录>/scripts/prepare_gd_disclosure_input.py" \
  --input "<原始 ZIP 或披露文件夹路径>" --work-dir "<本任务的私有工作目录>" --profile daily
```

- **ZIP 或文件夹**均按标准规则识别预测披露、实际披露、日前价、实时价、出清电量和分时电量。日常预测使用 `--profile daily`，明确历史补录时使用 `--profile history`。
- 准备命令生成标准化 ZIP，包含标准入库报文和原始披露 ZIP。文件名、工作表、列和时点可按规则匹配。用户原件保持原样。格式无法唯一确认时，转述脚本指出的来源和原因。
- 用户**明确给出且可从原话和上下文确定预测日**时，在同一命令末尾加 `--target-date YYYY-MM-DD`。脚本只检查工作簿文件名中「预测信息(YYYY-MM-DD)」这一日期线索。唯一候选日与用户日期冲突（`date_check=conflict`）时，报出两个日期，请用户确认交哪份包后再继续。其他表名、包名和目录名均不用于判断目标日。无唯一日期线索时，格式校验通过即可继续上传；如用户要求核实但文件名无法识别，可告诉用户由其核对原包。
- 仅在脚本返回 `success=true` 后继续。直接使用返回的 `path`、`filename` 和 `file_size`。
- `format_status=blocked` 时告知脚本指出的文件、工作表与原因。已确认目标环境尚未支持标准化上传包时，在准备命令加 `--legacy-price-sheet-names`，使用脚本生成的临时兼容包上传。

### 广东上传并立即建任务

1. 调用 `GenerateFileUploadConfig` 签发上传配置，传 `BizScene=user_custom`、`BizKey=gd_<上传日YYYYMMDD>`、`FileName=<filename>`、`FileSize=<file_size>`。`BizKey` 用北京时间上传日，文件名与大小取输入准备脚本输出。常规路径直接签发上传配置。

2. 按[文件上传与引用](#文件上传与引用)保存配置，上传准备脚本生成的 ZIP。

   ```bash
   python3 -B "<本技能目录>/scripts/upload_gd_disclosure.py" \
     --zip "<path>" --file-size <file_size> --config-json "<私有工作目录>/upload-config.json"
   ```

3. 收到 `success=true` 且 `upload_status=204` 后，**下一次调用立即执行 `CreateTask`**，请求参数如下。脚本返回的 `file_key` 原样填入 `rawFileKey`。每次业务动作生成唯一 `IdempotencyKey`，同一次调用超时重试用同一个键。

   ```json
   {
     "SceneCode": "ELECTRICITY_PRICE_FORECAST",
     "Templates": ["PRICE_DOC_PARSE_GD", "PRICE_PARSE_INGEST_GD", "PRICE_FORECAST_GD"],
     "Params": {"province": "广东", "rawFileKey": "<file_key>", "fileBizScene": "user_custom"},
     "BizKey": "广东#<上传日>",
     "IdempotencyKey": "公共链#广东#<上传日>#<时间戳>"
   }
   ```

4. 收到 `TaskId` 后立即调用 `GetTask`，传同一 `TaskId`，随后每 10 秒查询至终态。

   排查启动耗时时，使用脚本返回的 UTC 时间 `ready_at`、`config_saved_at`、`upload_started_at`、`upload_completed_at` 以及正常轮询响应中的 `Data.CreateTimestamp`。无需为计时增加工具调用。终态交付时一并清理私有工作目录中的上传配置和临时 ZIP。

公共价格任务预计 **5–8 分钟**。从 `Data.LastRound.Templates[]`（旧版为 `Data.Templates[]`）查看各阶段进度。解析环因缺少披露文件或存在契约外列而失败时，修正文件后重新上传建单。

超过 8 分钟仍在运行时，向用户提示一次任务仍在处理，并继续查询原 `TaskId`。达到宿主本轮等待预算时，返回当前阶段和 `TaskId` 供续查。

要点与口径：

- **一个 zip = 一个 task**；一次只传一个包。同一天重传同名 zip 落同一 ObjectKey（OSS 覆盖更新）；数据本体按「出现字段列组合并」upsert，同数据日重传即覆盖。
- **目标日由平台解析披露包推导**。用户指定的日期用于本地轻量检查，`CreateTask.Params` 不传 `targetDate`。后台返回交易日后，用任务摘要确认实际执行日期。
- 披露包中的市场序列入公共区，分时电量负荷表入当前租户私有负荷表。平台解析产物按执行分别留档。价格预测需要目标日前 7 天历史，缺失时先补数据。
- 按[结果解读与交付](#结果解读与交付)读取 `PRICE_FORECAST_GD` 的价格与价差摘要，数值直接转述平台结果。仅需价格时交付曲线图、日前和实时增强 CSV、价差方向 CSV、多日日前预测 CSV。该步骤不产生用户负荷文件。
- 若还需报量，等任务 1 成功后从 `PRICE_PARSE_INGEST_GD` 的结果读取 `targetDate` 作为任务 2 的目标日。不要根据上传日或本地文件名推算。缺失时先查 `GetTaskRun` 核对。
- 入库报「公共序列仅限上报源写入」时，说明当前租户不能写入公共区。获取价格走[市场查数](query.md)，用户要报量则走下节，不重试公共入库。
- **`PRICE_DOC_PARSE_GD` 视图 FAILED 且错误为 `返回字段不符合预期: code`** 时，优先核对上传件与引用键是否匹配。`CreateTask` 受理成功也可能出现此错误。逐项核对后，修正问题并重新上传，用新的 `FileKey` 创建新任务，不在原任务上重试。
  1. 文件直传是否返回 HTTP 204。上传失败时不得继续创建任务。
  2. `rawFileKey` 是否原样使用**本次上传**返回的 `Data.FileKey`。不得使用 `Data.ObjectKey`、历史键或自行拼接的键。
  3. 上传 `BizKey` 是否符合 ASCII 字符限制。
- 上传路径规范与覆盖规则详见 `基础服务（device-mate-core）` 技能 `references/capabilities/file-upload.md`「用户自定义空间直传（`user_custom`）」一节。


## 广东负荷预测与报量

所有租户都可使用自己的负荷历史。报量使用同一目标日的公共价格预测。根据是否有新负荷文件选择下列路径，均使用 `SceneCode=ELECTRICITY_PRICE_FORECAST`。

### 已有负荷历史或披露包中已含分时电量

直接建负荷预测和报量任务。接续任务 1 时复用入库目标日和已入库的私有负荷，不再上传。独立执行时使用用户指定的目标日。

```json
{
  "Templates": ["PRICE_USER_LOAD_FORECAST_GD", "PRICE_BIDDING_GD"],
  "Params": {"province":"广东","unit":"gd-province","targetDate":"<T>"},
  "BizKey": "广东#<T>#负荷报量",
  "IdempotencyKey": "负荷报量#广东#<T>#<时间戳>"
}
```

预计 3–5 分钟。两任务间中断时，先用 `ListTasks` 按场景和 `广东#<上传日>` 找回任务 1，核对文件和目标日，再按 `广东#<T>#负荷报量` 找回任务 2。已建则沿用，避免重复提交。仅重跑报量时只重建任务 2，公共数据修正时才重新提交价格任务。

### 另有用户负荷文件

负荷文件可为 CSV、XLS 或 XLSX，包含时间列和可识别的负荷列（如 `user_loads`）。支持每日 24 整点或 96 点稀疏网格，非整点留空，缺数不补零。**多日文件整份直传一次，不拆日、不转报文。**

1. 调用 `GenerateFileUploadConfig`，传 `BizScene=task_params`、`BizKey=gd_load_<上传日YYYYMMDD>`、原文件名和字节数。按[文件上传与引用](#文件上传与引用)保存配置，执行下列命令。

   ```bash
   python3 -B "<本技能目录>/scripts/upload_gd_disclosure.py" \
     --file "<负荷文件路径>" --file-size <字节数> --config-json "<私有工作目录>/upload-config.json"
   ```

2. 收到 HTTP 204 后，**用户未指定目标日时**用返回的 `file_key` 一次建单。平台按文件最后负荷日加租户配置的滞后天数 `user_load_lag_days` 推导目标日，缺少文件日期时按数据水位推导。`Params` 不传 `targetDate`、`lastLoadDate` 或 `unit`。

   ```json
   {
     "Templates": ["PRICE_USER_LOAD_IMPORT_GD", "PRICE_USER_LOAD_FORECAST_GD", "PRICE_BIDDING_GD"],
     "Params": {"province":"广东","fileKey":"<file_key>","fileBizScene":"task_params"},
     "BizKey": "广东#user-load-chain#auto",
     "IdempotencyKey": "负荷报量#广东#<时间戳>"
   }
   ```

   **用户指定目标日时**，跳过上面的三模板任务。先按[编排步骤](#编排步骤)单独执行 `PRICE_DATA_IMPORT_GD` 导入负荷，成功后用该目标日创建上节的两模板任务。不要把单独导入模板串进负荷任务。
3. 三模板任务预计 3–8 分钟。所有任务受理后立即查 `GetTask`，后续每 10 秒一次。汇报导入结果的 `totalRows`、`dateRange` 和 `PRICE_USER_LOAD_FORECAST_GD` 返回的实际目标日。

### 结果与失败处理

- `PRICE_BIDDING_GD` 提供保守、均衡、激进三档。顶层总量和多报、少报、平报小时数对应均衡档。取件包括策略 JSON、负荷与申报对比图、概率图、报告、诊断和历史标定质量。标定使用 T−91 至 T−2 的历史预测与真值，个别缺日按质量文件说明。
- 导入失败时按错误修正原文件并重新上传。出现「公共序列仅限上报源写入」时去掉混入的市场序列，只提交私有负荷。`NO_LOAD_HISTORY` 或 `INSUFFICIENT_HISTORY` 出现在负荷预测时，按缺失清单补租户私有负荷历史。
- 报量返回 `NO_PREDICTION` 时，先核对公共价格是否就绪，不为普通租户触发价格推理。`MISSING_FORECAST_ARTIFACT` 提示缺少负荷预测时，核对负荷预测留痕，重建负荷报量任务。报量失败仍交付已成功的预测。

## 广东主链结果取件与交付

仅需公共价格时，直接按 `PRICE_FORECAST_GD` 的清单取件。轮次响应按[大产物取件](../../device-mate-core/references/capabilities/task.md#大产物取件)签发并下载，旧版响应读取 `ResultSummary.files` 中的 `curveSvgUrl`、`enhancedDayaheadCsvUrl`、`enhancedRealtimeCsvUrl`、`spreadDirectionCsvUrl` 和 `multiday_dayahead_prediction_csv`。缺件按实际清单或空值说明。该任务不产出用户负荷，不运行下列负荷合并命令。

含负荷预测时，按以下步骤交付。

1. **沿用最后一次成功取到的终态响应。** 通过宿主文件工具原样保存每个 `TaskId` 的完整 `GetTask` JSON 原文或 MCP JSON 响应封装，放入本任务的私有工作目录。签名响应仅供宿主下载。已有完整终态响应就直接用。只有完整响应缺失、被截断或链接失效时，才用同一 `TaskId` 重取。轮次响应从 `Data.LastRound.Templates[].Runs[0]` 取 `RunSeq` 和 `ResultFiles` 中的 `FileKey`，按 `TaskId` 分别调用 `BatchGetTaskRunDownloadUrls` 并保存完整批签响应，旧版响应从 `ResultSummary.files` 取件，省略对应的批签参数。
2. **在宿主执行一次固定命令。** 取件和导表使用 Python 3.9+ 标准库。汇总图使用宿主已有的 Matplotlib、Pillow 和可显示简体中文的字体。需要指定宿主已有字体时，追加 `--font-file "<字体路径>"`。指定本任务独立的交付目录，续传复用原工作目录。

   **历史单任务同时产出价格与负荷**时使用基础命令。

   ```bash
   python3 -B "<本技能目录>/scripts/deliver_forecast_result.py" \
     --task-json "<完整 GetTask 响应 JSON>" --task-id "<本次 TaskId>" \
     --download-json "<完整批签响应 JSON>" \
     --work-dir "<本任务私有工作目录>" --output-dir "<本任务交付目录>"
   ```

   **公共价格与负荷报量两项任务**，核对目标日一致后合并交付。两个任务分别传入各自的终态与批签响应。

   ```bash
   python3 -B "<本技能目录>/scripts/deliver_forecast_result.py" \
     --task-json "<任务 1 终态 JSON>" --task-id "<任务 1 ID>" --download-json "<任务 1 批签 JSON>" \
     --load-task-json "<任务 2 终态 JSON>" --load-task-id "<任务 2 ID>" --load-download-json "<任务 2 批签 JSON>" \
     --work-dir "<私有工作目录>" --output-dir "<交付目录>"
   ```

   **单独交付负荷预测与报量**，含两模板或三模板任务。

   ```bash
   python3 -B "<本技能目录>/scripts/deliver_forecast_result.py" \
     --task-json "<负荷任务终态 JSON>" --task-id "<负荷任务 ID>" --mode load-only \
     --download-json "<负荷任务批签 JSON>" --work-dir "<私有工作目录>" --output-dir "<交付目录>"
   ```

   脚本识别任务总状态 `SUCCEEDED` 和子环节成功状态 `SUCCESS` / `SUCCEEDED`，按响应形态取件——轮次契约形态（含 `LastRound`）按轮次文件清单匹配批量签名响应（双任务形态两份批签、每任务一签），legacy 形态从 `ResultSummary.files` 读取结果。标准阿里云公网 OSS 旧链接只将 HTTP 切换为 HTTPS，保留签名对应的域名、编码路径和查询参数。解码仅用于提取落盘文件名。每次最多并发 4 件，下载价格 CSV（基础形/双任务形）、负荷预测 CSV 与成功时的 `biddingStrategyJsonUrl`。如果响应和文件名都缺交易日，才用 `--date` 传平台已核实的交易日。
3. **按脚本结果处理。** `next_action=refresh_get_task` 时，轮次契约形态按原 `RunSeq` 和 `FileKey` 重新签发一次（按任务重新签发完整清单；缺少文件坐标时先用 `GetTask` 或 `GetTaskRun` 核对对应执行的清单），legacy 形态用同一 `TaskId` 重新调用 `GetTask` 一次；原样保存新响应 / 新签名响应，复用原工作目录和交付目录再次执行。相同 run 已下载的有效文件会被复用；不要重建预测任务，也不要手改签名。网络瞬时错误默认每件重试一次。换链或重试仍失败时，说明哪些产物未取到并提供原 `TaskId`；如已有权威 run 序号和文件坐标，可按 [大产物取件](../../device-mate-core/references/capabilities/task.md#大产物取件)处理该件。遇到无法读取的响应或脚本兼容错误时报告取件失败，禁止修改技能脚本或变更其权限后重试。
4. **直接交付四张 CSV 和一张汇总图。** 固定脚本校验并按北京时间整点对齐数据，在 `forecast_result_{目标日}/` 直接写出以下文件。按输出 JSON 的 `files` 逐件附上 CSV，将 `forecast_summary` 指向的 PNG 以 Markdown 图片语法引用**宿主绝对路径**内嵌展示（输出 JSON 的 `files.forecast_summary` 已是 resolve 后的绝对路径，原样引用即可——**相对路径 / 裸文件名渲染端解析不到**，渲染成「图片加载失败」占位）。脚本生成的图包含固定标题、价格摘要与 24 行逐时总表，直接使用其内容。

   | 文件 | 内容 |
   | --- | --- |
   | `forecast_decision_{目标日}.csv` | 24 行。北京时间、日前／实时预测价、独立正价差概率和方向、三档报量和倍率。 |
   | `price_prediction_info.csv` | 1 行。日前／实时预测均价、谷值、峰值，及共用预测依据。 |
   | `multiday_dayahead_{目标日}.csv` | 120 行。北京时间、多日日前预测价。 |
   | `load_forecast_{目标日}.csv` | 24 行。北京时间、用户负荷预测。 |
   | `forecast_summary_{目标日}.png` | 时间、价差方向、保守倍率、均衡倍率、激进倍率、实时价格、日前价格、用户负荷。 |

   `price_source=public_forecast` 表示价格、价差、多日日前和摘要来自同一公共预测。`price_source=public_area` 表示公共价格随件不全或下载失败，保留私有负荷和可用报量，价格与价差列留空，提示可通过广东市场查数获取。报量失败时，合并表的报量和倍率列为空，汇总图的倍率列显示“—”。返回 `bidding_failed_forecast_delivered` 时说明报量未成功。返回 `summary_status=unavailable` 时直接交付四张 CSV，并说明 `summary_error` 给出的绘图原因。宿主补齐绘图依赖或字体后，可以用 `render_forecast_summary.py --result-dir "<已交付结果目录>" --date YYYY-MM-DD` 从同一批 CSV 补图。完整响应和下载原料只供宿主核对，交付后清理本次私有工作目录，保留四张 CSV 和汇总图供用户查阅。

## 河北原始曲线一键链

一次接受**一个**河北南网 `public_curve` 平铺宽表文件（.xls / .xlsx / .csv，26 列，一个文件可横跨多个数据日）。真 CSV 文本与「扩展名 .csv 内容实为 Excel 二进制」均可——平台按文件内容魔数识别格式。解析、入库与预测在同一任务内串行执行；**河北无报量**，报量与报量策略查询场景如实说明暂不支持；河北南网支持[预测分析](analysis.md)和[市场查数](query.md)。

### 河北准备输入

主 Agent 直接按本节顺序执行，不派子 Agent 核验，不解包检查内容。输入准备和上传脚本使用 Python 3.9+ 标准库。

```bash
python3 -B "<本技能目录>/scripts/prepare_he_curve_input.py" \
  --input "<河北原始宽表文件路径>"
```

- 脚本只校验单个文件存在、后缀为 .xls / .xlsx / .csv 且非空；**不读取内容、不核对列结构**——解析全部由平台侧完成。
- 用户给到文件夹、压缩包或一次多个文件时停止，请用户一次发一个原始宽表文件；不得让用户拆分或转换格式。
- 仅在脚本返回 `success=true` 后继续，直接使用返回的 `path`、`filename`、`file_size`。

### 河北上传并立即建任务

1. 调用 `GenerateFileUploadConfig` 签发上传配置，传 `BizScene=user_custom`、`BizKey=he_<上传日YYYYMMDD>`、`FileName=<filename>`、`FileSize=<file_size>`。`BizKey` 用北京时间上传日且须 ASCII，文件名与大小取准备脚本输出。常规路径直接签发上传配置。

2. 按[文件上传与引用](#文件上传与引用)保存配置，直接上传原始宽表。

   ```bash
   python3 -B "<本技能目录>/scripts/upload_gd_disclosure.py" \
     --file "<path>" --file-size <file_size> --config-json "<私有工作目录>/upload-config.json"
   ```

3. 收到 `success=true` 且 `upload_status=204` 后，**下一次调用立即执行 `CreateTask`**，请求参数如下。脚本返回的 `file_key` 原样填入 `rawFileKey`。解析入库并预测走三码链。用户明确「先入库 / 补历史 / 暂不预测」时走两码链，去掉链尾 `PRICE_FORECAST_HE`。

   ```json
   {
     "SceneCode": "ELECTRICITY_PRICE_FORECAST",
     "Templates": ["PRICE_DOC_PARSE_HE", "PRICE_PARSE_INGEST_HE", "PRICE_FORECAST_HE"],
     "Params": {"province": "河北", "rawFileKey": "<file_key>", "fileBizScene": "user_custom"},
     "BizKey": "河北#<上传日>",
     "IdempotencyKey": "河北链#<上传日>#<时间戳>"
   }
   ```

   仅入库（两码链）：`Templates=["PRICE_DOC_PARSE_HE","PRICE_PARSE_INGEST_HE"]`，`IdempotencyKey` 基名换 `河北导入`。

4. 收到 `TaskId` 后立即调用 `GetTask`，传同一 `TaskId`，随后每 10 秒查询至终态（轮询纪律、计时字段与私有目录清理同广东链）。

河北三码链预计 **3–6 分钟**（33 万格大文件解析约 1 分钟内；两码链约 1–2 分钟）。超过 6 分钟仍在运行时，向用户提示一次任务仍在处理并继续查询原 `TaskId`；达到宿主本轮等待预算时返回当前阶段与 `TaskId` 供续查。

要点与口径：

- **一个文件 = 一个 task**；同一份文件重跑复用同一 `fileKey`，不必重复上传。同一天重传同名文件落同一 ObjectKey（OSS 覆盖更新）；数据本体按「出现字段列组合并」upsert，**同数据日重传即覆盖更新**，未出现字段不触碰。
- **河北做两日提前量预测**。链内取最新次日披露运行日前一天为数据快照日，目标日为快照日加两天。没有次日披露时使用最新日前价运行日作为快照日。只有实际历史且无法确定快照日时只走入库链。`CreateTask.Params` 沿用原字段，目标日以任务摘要为准。例如 12 月 8 日快照包含 9 日次日披露，目标日为 12 月 10 日。
- 河北运行日语义：`ts=00:00` 的行归属**前一运行日**（`trade_date` 列，恒等式 `trade_date == (ts-15min)::date`）；历史覆盖与失败信息中的日期口径均为运行日。
- 预测目标默认 **rt_price 实时出清价**。以目标日 T 计，快照日为 T−2，最新次日披露运行日为 T−1，日前价最晚到 T−2，实时价与实际披露最晚到 T−4。历史检查按运行日核对截至 T−4 的连续 7 天实时价。
- 失败定位看 `Data.LastRound.Templates[]` 各视图状态：解析环 FAILED 多为文件内容问题（缺列 / 契约外列 / 非 96 点网格 / trade_date 不一致），请用户检查文件后重新上传建新 task；入库环失败不回滚已写日期（upsert 幂等），修正后重发即收敛；预测环 `INSUFFICIENT_HISTORY` 时转述缺失日期清单（按 trade_date 运行日窗口），先补数据再重建链或单独发起预测。
- `PRICE_DOC_PARSE_HE` 视图 FAILED 且错误为 `返回字段不符合预期: code`：同广东链上传三步自检——① 上传三步真正走完（OSS form POST 返回 HTTP 204）；② `rawFileKey` 用**本次上传**返回的 `Data.FileKey`（非 `Data.ObjectKey`、非历史键）；③ 上传 `BizKey` 为 ASCII。修正后重新上传取新 `FileKey` 建新 task，不在原 task 上重试。
- 上传路径规范与覆盖规则详见 `基础服务（device-mate-core）` 技能 `references/capabilities/file-upload.md`「用户自定义空间直传（`user_custom`）」一节。

## 河北主链结果取件与交付

1. **沿用最后一次成功取到的终态响应。** 保存同一 `TaskId` 的完整 `GetTask` JSON 原文或 MCP JSON 封装到私有工作目录。按[广东取件流程](#广东主链结果取件与交付)对本任务的 `ResultFiles` 批签，旧版响应省略 `--download-json`。
2. **在宿主执行一次固定命令**——取件命令与广东链**完全一致**，脚本按 `PRICE_FORECAST_HE` 视图自动识别河北任务，无需额外参数：

   ```bash
   python3 -B "<本技能目录>/scripts/deliver_forecast_result.py" \
     --task-json "<完整 GetTask 响应 JSON>" --task-id "<本次 TaskId>" \
     --download-json "<完整批签响应 JSON>" \
     --work-dir "<本任务私有工作目录>" --output-dir "<本任务交付目录>"
   ```

   河北用户如果明确指定目标日，取件命令加 `--date YYYY-MM-DD` 核对任务和产物日期。不一致时说明任务摘要的日期和用户要求的日期。

   `next_action=refresh_get_task`、下载并发 / 重试、缓存复用纪律同广东链。
3. **直接交付曲线图、三件增强 CSV 和客户版合并单文件**，在 `forecast_result_{目标日}/` 落盘。河北无报量、无用户侧负荷、无多日日前交付件：

   | 文件 | 内容 |
   | --- | --- |
   | `curve_{目标日}_*.svg` | 预测曲线图（日前 / 实时 / 价差方向三子图，任务原产物）。 |
   | `enhanced_dayahead_{目标日}_*.csv` | 日前增强 CSV（96 行稀疏网格，24 整点有值）。 |
   | `enhanced_realtime_{目标日}_*.csv` | 实时增强 CSV（96 行稀疏网格，24 整点有值）。 |
   | `spread_direction_{目标日}_*.csv` | 独立价差方向 CSV（24 整点：三态正/负/中性 + 正价差概率）。 |
   | `{M}月{D}日预测结果.csv` | **客户主交付件**：上表三件 CSV 按整点合并的单文件，列为时间戳、正价差概率、价差方向、日前预测价（元/MWh）、实时预测价（元/MWh），24 行。 |

   `PRICE_FORECAST_HE` 视图 `files` 六键中 `user_consumption_prediction_csv` 与 `multiday_dayahead_prediction_csv` 对河北恒为 null（无用户侧负荷），取件脚本不索取这两件，如实向用户说明。合并单文件由取件命令一并生成，无需额外步骤；`summary` 数值摘要（日前 / 实时峰谷均值、价差方向统计）取自 GetTask 响应原文转述。交付后清理本次私有工作目录，保留上述五件供用户查阅。

## 广东预测结果手动调整

> **仅广东**：手调依赖三档报量与用户负荷列；河北无报量、无用户负荷，不支持手调入口，需要修正时重新发起预测任务。

1. **定位原结果。** 优先用用户指定的结果目录或历史 ZIP，否则使用本对话中明确对应的结果目录。新版交易日取自合并表文件名并用 `runTime` 校验，历史结果以原清单的交易日为准。有多个可能来源、日期不符或本地取不到结果时，只确认结果版本或请用户提供文件。用户说“再改”“接着改”时使用本对话最后一次成功的手调目录作为 `--base-dir`，同时传同一份原结果。用户说“从原结果开始”时省略 `--base-dir`。手调使用本地文件，禁止发起新任务或把修改上传平台。
2. **把用户指令写成修改单。** 日期可省略，填了则用于核对。小时用北京时间整数 `0–23`；“8点、14–16点”固定为 `[8,14,15,16]`，含区间两端。只有方向判断而没有要求设成多少概率时，询问概率。出现跨日、非整点或冲突指令时，只确认有歧义的部分。参数齐全直接执行。
   - `probability` 是用户指定的**正价差概率**，范围 0–1。用户也明确说正或负时，传 `direction: 1` 或 `direction: 0` 校验。脚本按交付表口径写入二元标签，概率小于 0.5 写 0，其余写 1。只改概率时，保留当前报量。价差修改只使用用户给定的独立正价差概率。
   - “报量改成 0.8 倍”固定用 `basis: "p50"`。每档报量等于该小时负荷预测乘倍率，`adjust_pct` 写倍率。“原报量乘 0.8”用 `basis: "current_quantity"`。每档当前报量单独乘倍率，`adjust_pct` 按新报量除以负荷预测更新。缺省档位为三档，明确指定档位时传保守 `conservative`、均衡 `normal`、激进 `aggressive` 中对应的项。只改报量时保留当前概率。本地手调只写指定时段和档位，禁止重跑报量算法。

   ```json
   {
     "edits": [
       {
         "hours": [8, 14, 15, 16],
         "probability": "0.4",
         "direction": 0,
         "bid": {"basis": "p50", "factor": "0.8"}
       }
     ]
   }
   ```

3. **执行固定脚本。** 使用 Python 3.9+，输出目录为本次会话可展示的新目录。不同小时的参数可用多组 `edits`，同一小时的概率或同一档报量各只能指定一次。脚本直接读取结果目录或历史 ZIP 内的表，整批验证后一次产出。

   ```bash
   python3 "<本技能目录>/scripts/apply_manual_overrides.py" \
     --input-dir "<原预测结果目录>" --spec "<本次修改单 JSON>" \
     --output-dir "<本版手调新目录>"
   ```

   历史结果仍为 ZIP 时，用 `--input-zip "<原预测结果 ZIP>"` 替换 `--input-dir`。接续修改时追加 `--base-dir "<上一版手调目录>"`。命令失败时按输出 JSON 的 `error` 说明缺少的文件、时点或冲突；禁止改用临时代码手算或交付部分结果。宿主缺 Python 或本地执行能力时如实说明。
4. **交付。** 用脚本输出的 `changes` 填写一张表，列名固定为「时段｜正价差概率（前→后）｜调整后方向｜保守（MWh，前→后）｜均衡（MWh，前→后）｜激进（MWh，前→后）」。未指定的项目填「—」，表后说明报量倍率基准。按脚本返回的 `files` 交付完整 24 小时表，标为“手动调整版”。新版给出 `forecast_decision_{日期}_manual.csv`，历史格式给出价差和报量两张 CSV。保留原预测结果和最新手调目录供接续修改。
