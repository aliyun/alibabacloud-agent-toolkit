# 单样本目标异常判定

1. 确认检测对象、目标异常和一份完整过程或时间窗口的 CSV。可补充信号含义、正常和异常表现、工况与排除条件。知识缺口应保留为结论的适用限制。
2. 用 `python3 scripts/preflight.py --data sample.csv` 检查原始文件。检查结果包括行数、列名、数值列及缺失计数。确认时间列和可解释的时间单位，检查时间顺序和窗口完整性。CSV 不可解析、没有有效信号或时间非单调时请用户修正源数据或换窗口。保留重复时刻、停机段和信号跌落供判断。
3. CSV 走 `task_params` 直传。调用 `CreateTask`，`SceneCode=DETECTION_DIAGNOSIS`，`Templates=["GENERAL_ANOMALY_DETECTION"]`，`Params` 为下列对象的 JSON 字符串。若使用知识文件，单独直传并同时设置 `knowledgeFileKey` 和 `knowledgeFileBizScene=task_params`。

   ```json
   {"dataFileKey":"<FileKey>","dataFileBizScene":"task_params","target":"电机轴承过热","knowledgeText":"正常运行温度一般低于 60℃"}
   ```

4. 执行成功后取回 `result.json`、`report.html` 和证据图，运行 `python3 scripts/validate_result.py --result result.json`。校验通过后交付 NORMAL 或 ABNORMAL、可核验依据、异常时间段（如有）、知识缺口和报告。执行失败、证据不足或校验失败时，说明原因和任务 ID，避免发布判定结论。
