# 单窗口留出与滚动回测

1. 回测需要包含历史和窗口真实值的完整时间线 CSV。单窗口可把历史和真实值文件按时间拼成副本，校验列一致、真实值紧接历史且覆盖完整 `horizon`。滚动回测按用户指定的起点或步长确定 `origins`。每个起点须在时间网格内，有起点前的历史和从起点开始的完整真实值窗口。核对时间唯一、等间隔及目标值有限。禁止把窗口真实值用于起点前的历史。
2. 当前回测支持单序列和每个时刻一行的宽表，使用无协变量的 `spec`。多对象长表可经用户选择拆成逐对象任务或重排为宽表，保留原始数值。如果数据缺口、重复或窗口不完整，先说明问题和处理方案再执行。
   上传前运行 `python3 scripts/preflight_backtest.py --timeline timeline.csv --time-column timestamp --targets load --horizon 24 --origins 2026-06-02T00:00:00`，仅在 `READY` 后用输出的 `origins` 和 `spec` 建单。
3. 直传原始或拼接后的完整时间线，使用 `task_params`。调用 `CreateTask`，`SceneCode=FORECAST_ANALYTICS`，`Templates=["GENERAL_TIMESERIES_FORECAST_BACKTEST"]`。注意时间线键对应的来源字段名仍是 `historyFileBizScene`。将下列对象序列化为 `Params`。

   ```json
   {"timelineFileKey":"<FileKey>","historyFileBizScene":"task_params","origins":["2026-06-02T00:00:00"],"spec":{"time_column":"timestamp","targets":["load"],"horizon":24,"freq":"1h"}}
   ```

4. 取回平台登记的 `metrics_overall.json`、`result_summary.json` 和各窗口的 `metrics.json`、`evaluation_rows.csv` 及可用图表。保留窗口目录，同名文件按返回的 `FileKey` 区分。核对产物可解析、窗口与请求相符，并逐窗汇报实际指标、样本与失败情况；缺少结果或指标时如实标注。整体与分窗的 MAE、RMSE、wMAPE 等以平台结果为准，禁止用本地计算或历史值替代模型预测。回顾性窗口结果须说明时间范围与窗口选择局限。
