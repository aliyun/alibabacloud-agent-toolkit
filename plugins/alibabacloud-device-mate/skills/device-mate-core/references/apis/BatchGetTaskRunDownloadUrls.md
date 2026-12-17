# BatchGetTaskRunDownloadUrls

批量签发同一任务结果文件的临时下载链接。每项坐标取自详情返回的 `ResultFiles`。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `TaskId` | String | 是 | 任务 ID |
| `Files` | RepeatList(Object) | 是 | 1–50 项，每项含 RunSeq（Long）和 FileKey（String） |
| `TtlSeconds` | Long | 否 | 链接有效秒数，默认 600，范围 1–1800 |

## 出参

| 字段 | 类型 | 说明 |
|---|---|---|
| `Data.Files[]` | Array | RunSeq、FileKey、FileName、Success、DownloadUrl、ExpireTimestamp、Code、Message |

逐项检查 `Success`。`ExpireTimestamp` 为 Unix 毫秒，链接过期后用原坐标重新签发。

## 调用示例

```bash
aliyun ThingMind BatchGetTaskRunDownloadUrls --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com \
  --TaskId "<TaskId>" --Files '[{"RunSeq":123,"FileKey":"<ResultFiles 中的 FileKey>"}]'
```
