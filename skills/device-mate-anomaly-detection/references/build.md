# 批量建模测评

1. 登记各场景的原始 CSV、样本 ID、来源组、场景知识及独立标签。样本按原始文件逐个做[数据预检](detect.md)。汇报场景和样本数、标签分布与切分，并确认语义不明的标签和可能的数据泄漏。按真实来源保留分组，不把场景合并或将多个标签自动归并成二分类。
2. 有显式切分时每个样本都填 `split`（`train` / `validation` / `test`），同来源组不可跨集合。未标注或此前已用于选型的组只可进入训练集。对验证集和测试集，先确认每条标签能唯一映射到布尔值，再写入 `is_anomaly`。无显式切分时由平台按来源组和 seed 推导，组数不足 3 时全用于训练。标签用于测评，选型在验证集完成，测试集用于冻结方案后的评估。
3. 各 CSV 直传 `task_params` 后，将返回的真实键写入 `cases[].dataFileKey`。构造 `buildRequest`，示例如下。每个 case 需要唯一 `id` 与文件键，可加 `scene`、`group`、`split`、`is_anomaly`（布尔或 null）、`prior_exposed`、`knowledge`、`context`、`time_column`、`time_unit`、`units`。保留逐场景知识和逐样本标签。

   ```json
   {"caseFileBizScene":"task_params","knowledge":"正常工况说明","cases":[{"id":"motor-01","scene":"轴承过热","group":"motor-a","is_anomaly":false,"dataFileKey":"<FileKey>"}]}
   ```

4. 把上述对象存为 `manifest.json` 后运行 `python3 scripts/prepare_build_request.py --manifest manifest.json --request-file build-request.json`，按输出通道调用 `CreateTask`，`SceneCode=DETECTION_DIAGNOSIS`，`Templates=["GENERAL_ANOMALY_DETECTION_BUILD"]`。
   - 小批量用 `Params` 传 `{"buildRequest":{...}}` 的 JSON 字符串。
   - 按 UTF-8 计算序列化体积，接近工作流单字段 32 KiB 限制时改用文件引用。将 **buildRequest 对象本身**（上述示例，无外层 `buildRequest`）存为 UTF-8 JSON，直传到 `task_params`。以返回的 FileKey 作为顶层 `ParamsUri`，省略 `Params`。样本键继续使用同一租户直传返回的键。请求文件上限 32 MiB。
5. 这是长任务。记录 TaskId，按公共流程低频查询，必要时返回任务 ID 供后续跟进。优先取回 `result.json`、`report.json` 和已登记的 `report.html`，核对其中的整体及分场景指标、样本分母、切分和失败原因。展示 `failedScenes`、限制及方案 ID、版本、测评状态。无独立测试集时仅报告实际测评范围。逐样本证据和方案包按 `ResultFiles` 的实际登记情况交付。方案已登记但未列出包文件时，交付方案清单。
