# 订阅与额度能力

阿里云设备智能管家的订阅与额度总览：正式套餐、加油包、试用信息。订阅与额度限制作用于全部计费能力（业务任务、对话等），本文是额度预检、额度查询与订阅类失败解释的统一入口。

覆盖 Action：`GetSubscriptionOverview`。入参出参契约见 [../apis/GetSubscriptionOverview.md](../apis/GetSubscriptionOverview.md)。

## 编排

调用 `GetSubscriptionOverview`，无入参；调用方式与示例见该 API 契约。

- 预检：发起建任务、对话等计费动作前可先调本接口确认订阅与剩余额度。
- 失败解释：动作报订阅额度类错误（见下节错误码清单），或用户问「为什么建不了 / 为什么聊不了」时，先调本接口取当前订阅与剩余额度再回答。
- 额度查询：用户询问订阅状态、套餐内容、剩余额度时，直接据本接口出参回答。

## 订阅类失败的对客解释与下单引导

平台计费能力要求账号有生效中的订阅或可用试用。遇到下列错误码，先调 `GetSubscriptionOverview` 核实状态，再用业务语言向用户说明原因，并引导到设备智能管家主页 https://industrial-brain.aliyun.com/ 完成对应操作：

| Code | 对客解释 | 引导 |
| --- | --- | --- |
| `MaaS.Tenant.NoSubscription` | 账号尚未订阅设备智能管家 | 到主页下单订阅 |
| `MaaS.Tenant.TrialExpired` | 试用已到期 | 到主页订阅正式套餐 |
| `MaaS.Tenant.TrialCreditsExhausted` | 试用额度已用尽 | 到主页订阅正式套餐 |
| `MaaS.Tenant.SubscriptionExpired` | 订阅已到期 | 到主页续费 |
| `MaaS.Tenant.SubscriptionReleased` | 订阅已退订释放 | 到主页重新订阅 |
| `MaaS.Tenant.CreditsExhausted` | 订阅额度已用尽 | 到主页购买加油包，或等下一周期额度刷新 |
| `MaaS.Task.QuotaExceeded` | 任务额度超限 | 按本接口出参说明剩余情况，引导购买加油包 |

向用户说明时用「订阅 / 套餐 / 额度」等业务词，并给出主页地址供其自助下单。

## 出参解读

- `HasActiveSubscription` 是否有生效中的订阅；`PrimaryPlans` / `TopupPackages` 为正式套餐与加油包（含总额度 / 剩余额度与周期起止时间）；`TrialInfo` 为试用状态、总额度 / 已用 / 剩余与到期时间。
- `HasActiveSubscription=false` 且试用不可用时，账号尚未订阅，按上节引导到主页下单。
- `Degraded=true` 时额度字段可能不准，如实转述降级状态。
- 额度与时间字段均为字符串原样返回，展示时不做单位换算。