# GetSubscriptionOverview

查询当前租户的订阅与额度总览：正式套餐、加油包、试用信息。额度 / 订阅前置说明用——计费动作报 `MaaS.Tenant.NoSubscription` / `MaaS.Tenant.TrialExpired` / `MaaS.Tenant.TrialCreditsExhausted` / `MaaS.Tenant.SubscriptionExpired` / `MaaS.Tenant.SubscriptionReleased` / `MaaS.Tenant.CreditsExhausted` / `MaaS.Task.QuotaExceeded`，或用户询问「为什么建不了任务 / 为什么聊不了」时，据本回答当前订阅状态与剩余额度。

## 参数

无。

## 出参

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `Data.HasActiveSubscription` | Boolean | 是否有生效中的订阅 |
| `Data.Degraded` | Boolean | 额度数据是否降级（true 时额度字段可能不准） |
| `Data.PrimaryPlans[]` | Array | 正式套餐：InstanceCode / SpecType / Status / TotalValue / SurplusValue / CycleStartTime / CycleEndTime / StartTime / EndTime |
| `Data.TopupPackages[]` | Array | 加油包，结构同 PrimaryPlans |
| `Data.TrialInfo.State` | String | 试用状态 |
| `Data.TrialInfo.TotalCredits` / `UsedCredits` / `RemainCredits` | String | 试用总额度 / 已用 / 剩余 |
| `Data.TrialInfo.ExpireAt` | String | 试用到期时间 |
| `Data.TrialInfo.TrialApplyStatus` / `Reason` / `ReviewedAt` | String / String / Long | 试用申请进度与审核信息 |

## 注意

- 额度与时间字段均为字符串原样返回，展示时不做单位换算。

## 调用示例

本 Action 无请求参数，以下示例经[阿里云 OpenAPI MCP](../connectors/mcp.md)提交。

```bash
aliyun ThingMind GetSubscriptionOverview --force --method POST --version 2026-05-25 --endpoint thingmind.cn-shanghai.aliyuncs.com
```
