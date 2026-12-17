# 一次性时序预测

1. 确认时间列、预测目标和步数 `horizon`。有多个对象时确认对象列，有协变量时确认使用历史段还是已知未来段。历史按对象按时间严格递增、等间隔，时间用 ISO 格式，目标与协变量须为有限数值。未来协变量文件每个对象必须从下一采样点开始并覆盖完整预测窗口，对象集合须与历史一致。多目标加协变量时，按用户选择拆成单目标任务或仅保留目标列。
2. 在上传前运行本地预检（Python 3.10+）。按需加 `--id-column`、`--freq`、`--past-covariates`、`--future <CSV>`、`--future-covariates`、`--context-length`、`--quantiles`。多个列名以逗号隔开。

   ```bash
   python3 scripts/preflight.py --history history.csv --time-column timestamp --targets load --horizon 24 --freq 1h
   ```

3. 仅在 `READY` 后上传，取预检输出的 `spec`。如需插值、去重、截断或改预测步数，先给出拟修改项与影响，经用户确认后另存副本并重新预检。保留原始文件和修改明细，合法停机零值保留。
4. 历史和未来 CSV 分别走 `task_params` 直传。从上传成功的响应取原样 FileKey。调用 `CreateTask`，`SceneCode=FORECAST_ANALYTICS`，`Templates=["GENERAL_TIMESERIES_FORECAST"]`，`Params` 为下列对象的 JSON 字符串。上传未来协变量时同时设置 `futureFileKey` 和 `futureFileBizScene=task_params`，否则省略两者。

   ```json
   {"historyFileKey":"<FileKey>","historyFileBizScene":"task_params","spec":{"time_column":"timestamp","targets":["load"],"horizon":24,"freq":"1h"}}
   ```

5. 执行成功后取回 `request.json`、`response.json`、`forecast.csv`、`forecast.png` 和 `report.md`。运行 `python3 scripts/validate_result.py --request request.json --response response.json`。仅在 `VALIDATED` 后发布预测数值和图表。交付预测曲线、完整 CSV、报告及关键摘要，按实际返回的分位数解释区间。多对象需要宽表时运行 `python3 scripts/assemble_output.py --response response.json --output forecast-wide.csv`，只为用户要求且可相加的指标加 `--total`。
