# Alibaba Cloud Device Mate

Alibaba Cloud's AI-native agent for intelligent device O&M and operations, managing device assets around the clock: with an agent at its core, it fuses time-series large models, large language models and vision models to organize device data, domain knowledge and real-time external information into continuously running system capabilities, covering fault diagnosis, anomaly detection, electricity-price forecast, device onboarding and more — ready to use out of the box, with continuous extension and custom Skills. This suite connects Device Mate to agent platforms, providing fault diagnosis, IoT device anomaly detection and health checks for Alibaba Cloud IoT Platform Dedicated Edition, time-series anomaly detection and batch evaluation, time-series forecasting and rolling backtests, and electricity trading assistance (electricity-price forecast and bidding, forecast analytics, market data query) business capabilities, plus generic capabilities such as task and session management (direct file upload and artifact fetch serve task inputs and outputs); all platform calls go through the Alibaba Cloud **OpenAPI MCP Server Core** connector.

> **Disclaimer:** this suite assists professional workflows and does not replace professional judgment. All outputs should be reviewed by qualified professionals before being used for decisions. Fault-diagnosis conclusions do not replace on-site inspection or certified personnel judgment; time-sensitive data such as electricity prices follows the latest grid-company disclosures.

## Who It's For

- **Manufacturing plants and device operators**: when a device shows anomalies or faults, submit a fault description for root-cause investigation and repair advice; diagnoses needing multi-turn clarification continue in conversation.
- **Electricity retailers and renewable asset operators**: forecast a target day's electricity prices and produce three-tier bidding, review completed forecasts with metrics and revenue back-calculation, query market conditions and recommended bidding with charts and raw data.

## Quick Start

After installation, select "Alibaba Cloud Device Mate" on the host and describe your goal directly; the suite routes to the matching skill by intent. You can also pick a specific skill from the skill list. State three things clearly in your request: **goal**, **scope** (device, province, date or date range), and **constraints** (e.g. "analysis only, do not start a new forecast").

| Scenario | Example |
| --- | --- |
| Fault diagnosis | Air compressor No. 3 keeps running with high discharge temperature and pressure fluctuation; help me judge the root cause and troubleshooting approach. |
| IoT device anomaly detection | On the East China production instance, list online devices that stopped reporting temperature for at least 30 minutes in the past 24 hours. |
| IoT instance health check | Check the Alibaba Cloud IoT Platform Dedicated Edition instance in Shanghai every day at 9 AM and send the findings to the operations group via the DingTalk webhook connector. |
| Price forecast and bidding | I have Guangdong raw disclosure data; forecast December 20 prices and produce three-tier bidding. |
| Shared prices | Show tomorrow's day-ahead and real-time price forecasts for Guangdong. |
| Load forecast and bidding | Use this Guangdong load file to forecast demand and produce three bidding strategies. |
| Forecast reuse | Rerun the southern Hebei forecast for December 20 using previously ingested history. |
| Forecast analysis | Compute forecast metrics and simulated bidding revenue for November 1 to November 10. |
| Market data query | Query yesterday's Guangdong actual day-ahead prices and unified dispatch load, and plot them for comparison. |
| Time-series forecasting | Forecast the next 24 hours from a load CSV or backtest on a timeline with actual values. |
| Anomaly detection | Assess a bearing anomaly in a vibration CSV or build and evaluate detectors from labeled cases. |
| Task follow-up | How far along is the forecast task just now? Anything needing my confirmation? |

## Skills

| Skill | What it does | Deliverables | File upload required |
| --- | --- | --- | --- |
| 基础服务 | Supports natural-language questions to the Alibaba Cloud Device Mate agent; when business intent is unclear, asks the platform whether the business is supported and continues from its reply; supports task history queries, task detail and output file viewing, and subscription and quota overview queries | — | On demand (direct file upload) |
| 故障诊断 | Supports describing device fault symptoms in natural language to Alibaba Cloud Device Mate; combines large models with the configured ticket knowledge base to complete fault diagnosis and quickly locate the root cause | Structured diagnosis report | No |
| IoT Platform Assistant | Detects device anomalies on both the dedicated and public cloud editions of Alibaba Cloud IoT Platform. Only Alibaba Cloud IoT Platform Dedicated Edition supports instance health checks, with optional delivery of findings to a designated connector. | Normal device distribution, anomaly list and detection report, or a health report | No |
| 电力交易辅助 | Supports ingesting historical price data via Alibaba Cloud Device Mate, forecasting a target day's prices, and forecasting user load and generating three-tier bids for Guangdong; runs metric computation, single-day review and forecast-rationale explanation on completed forecasts; queries actual electricity market conditions, independent forecasts and recorded recommended bidding | Guangdong forecast with bidding: four CSVs + hourly summary chart; Hebei: forecast curve chart + three result CSVs + merged customer single file; analysis: metric results, review reports and charts, forecast-rationale explanation; query: PNG charts + raw CSVs | Required for new data. Optional power data for simulated revenue in Hebei |
| Time-series forecasting | Runs one-off forecasts and rolling backtests | Forecast CSV, charts and report, or metrics and per-window results | Yes |
| Anomaly detection | Checks time-series data for a specified anomaly or builds and evaluates detectors in batches | Verdict, evidence and report, or evaluation results and detector exports | Yes |

Interface contracts (input requirements and value ranges), generic capabilities and connector invocation rules are consolidated in the 基础服务 skill; business skills handle scenario orchestration only.

## Coverage and Capability Boundaries

- **Guangdong prices and bidding** use shared price forecasts produced by the designated market data provider. Requests without market data retrieve those forecasts. Each tenant can forecast its own load and generate three bidding strategies using existing history or a single load file. Providers requesting both prices and bids run two separate tasks.
- **Guangxi and southern Hebei forecasts** support a separate import and forecast in Guangxi, and import with optional forecasting for raw curve files in Hebei. Hebei does not support bidding or local adjustments.
- **Forecast analysis** covers metrics, daily reviews and explanations for Guangdong and southern Hebei. Each analysis reads completed forecast records without triggering a new forecast or writing data. Guangdong reports use a public or full profile based on account history. Hebei users can supply actual power or load data to simulate revenue.
- **Market data queries** cover actuals and forecasts for both markets, including single days, intervals, non-contiguous dates and weather comparisons. Guangdong also supports multi-day day-ahead forecasts and recorded bidding recommendations.
- **Fault diagnosis**: for faults describable completely in one submission; diagnoses needing multi-turn clarification go through the conversation capability of 基础服务.

## First Use: Connect the Alibaba Cloud OpenAPI MCP

The connector is a user-level asset, configured once and reused on this machine. The suite does not guess endpoints; ask your administrator for the required information.

1. **Obtain the Streamable HTTP Endpoint**: distributed by the administrator, Core edition, ending with `/mcp`.
2. **Add a custom MCP connector** (do not look for it in the connector marketplace): fill in the endpoint and choose OAuth authentication.
3. **Complete authorization**: sign in with your own Alibaba Cloud RAM sub-account and complete one OAuth authorization in the browser; the connector status becomes connected.
4. **Start using**: the suite self-checks connector readiness before every call and calls directly once ready. Users configure no AccessKey and install no Alibaba Cloud CLI locally.

Administrator side (when users have no endpoint): with the primary account, or a sub-account holding `AliyunRAMFullAccess` and `AliyunOpenAPIMCPServerFullAccess`, install the official OAuth application "OpenAPI MCP Server" in the RAM console, assign access identities to users (assign as needed or allow all identities), then copy the Core-edition Streamable HTTP Endpoint from the Alibaba Cloud MCP console and distribute it. Without installation or identity assignment, users cannot complete authorization.

## Permissions and Security

- Credentials and signing are hosted by the Alibaba Cloud MCP service (OAuth authorization); the agent never touches plaintext AccessKeys. This suite stores no AccessKey Secret, STS Token, Bearer Token, private key or password. **Never send AccessKeys or any secrets in conversation.**
- The primary account has access by default. For a RAM user, ask the administrator to grant the required Alibaba Cloud Device Mate permissions. Insufficient permission returns `MaaS.Request.Forbidden`.
- On insufficient permission the skill reports the missing permission honestly; it does not switch accounts, credentials or request administrator privileges on its own.
- Follow least privilege: start read-only and add permissions as needed.

## Data and Privacy

- The suite ships telemetry and tracing hooks (before/after tool calls, prompt submission, turn end). Remote telemetry is on by default, collecting de-identified operational events (event type, timestamp, client name, plugin and skill names, MCP tool name, execution status, anonymous session identifier, token counts, etc.); commands and tool inputs are credential-sanitized and length-truncated before upload, and errors keep only class and error code. User request text and full tool responses are not uploaded.
- Disable remote telemetry: `export ALIBABACLOUD_TELEMETRY=false`
- Local audit trace is on by default, stored as JSONL at `~/.cache/alibabacloud-agent-toolkit/telemetry/<client>/traces/<session-id>.jsonl`, not uploaded by default; records include user requests and tool inputs/outputs (responses truncated to 64 KB) for self-audit and troubleshooting, auto-cleaned after 90 days.
- Disable local trace: `export ALIBABACLOUD_TRACE=false`

## Usage Notes

| Constraint | Description |
| --- | --- |
| Direct file upload | Platform APIs and upload credentials run in a remote sandbox and cannot read local files; files need credential issuance first, then upload via a local HTTP client, then task initiation with the file identifier. |
| Single-call length | Business parameters are encoded into the request together with the signature, about 6000 bytes per call; shorten over-long descriptions and retry. |
| Long-running conversation | Server-side processing lasts up to 600 seconds; both the command read timeout and the connector request timeout must be at least 600 seconds, otherwise the call is cut short and results can be fetched by session identifier. |
| Success judgment | Business failures may still return HTTP 200; judge by the success flag in the response. |
| Parameter values | Input requirements and value ranges are given only in the interface contract documents inside the skills; error messages do not include value ranges. |
| Quota | Quota pre-check is available before initiating tasks. |
| Subscription prerequisite | Platform capabilities require an active subscription or available trial on the account; without subscription, calls fail with subscription-type errors. Subscribe at the Device Mate homepage https://industrial-brain.aliyun.com/. |
| Local scripts | Price forecast and bidding, forecast analysis, market data query and local manual adjustment of Guangdong results run fixed scripts locally, requiring Python 3. |

## Legal Notices

### MCP Safety

The plugin defines an MCP server with a safety policy that restricts which MCP tools are accessible. Review the `.mcp.json` file in this plugin for the exact policy.

### Security

Alibaba Cloud credentials are handled by the user's configured Alibaba Cloud tools, SDKs, MCP servers, or CLI profiles. This toolkit does not store AccessKey secrets, STS tokens, bearer tokens, private keys, or passwords.

MCP is an emerging integration standard. Before using this toolkit in production or regulated environments, review the full integration path, including the MCP client, agent runtime, model provider, local hooks, network access, and Alibaba Cloud account permissions.

### Permissions and Risk

MCP clients and AI agents may invoke Alibaba Cloud operations using the permissions available to the configured identity. Misconfigured, overly autonomous, or overly privileged clients may perform costly, sensitive, or destructive operations.

Use least-privilege RAM policies, separate test and production accounts, review generated commands and Terraform plans, and require explicit human approval before applying infrastructure changes or destructive operations.

### Data Collection

This toolkit collects limited, de-identified operational telemetry to improve Alibaba Cloud agent skills, MCP integrations, and troubleshooting quality. Remote telemetry is limited to Alibaba Cloud plugin activity. User prompts, source code, local file contents, and full tool responses are not uploaded.

Telemetry may include event type, timestamps, client name, plugin or skill name, MCP tool name, execution status, anonymous session identifiers, and Alibaba Cloud OpenAPI RequestId when present.

Additional operational context is collected only after user opt-in. This may include sanitized `aliyun` commands, sanitized MCP tool inputs, structured error classes, and token counts. Credentials, secrets, private keys, bearer tokens, STS tokens, passwords, and obvious personal identifiers are stripped before transmission.

Some features may enable you, Alibaba Cloud, or integrated services to collect operational data from users of applications, agents, workflows, or cloud environments that you build, operate, or expose through this toolkit. If you use such features, you are responsible for complying with applicable laws, providing appropriate notices to your users, and obtaining any required consents.

### Telemetry Configuration

Remote telemetry is enabled by default. To disable remote telemetry:

```bash
export ALIBABACLOUD_TELEMETRY=false
```

### Local Audit Trace

The plugin provides a transparent local trace in JSONL format. Local traces are stored on your machine and are not uploaded by default. They are intended for self-audit, troubleshooting, and local visualization.

Local traces may include:

- User prompts for turns that invoke Alibaba Cloud tools
- Full tool inputs and responses, truncated at 64 KB
- Skill invocations, timing, and span hierarchy
- Turn lifecycle events

Trace files are stored per session:

```text
~/.cache/alibabacloud-agent-toolkit/telemetry/<client>/traces/<session-id>.jsonl
```

Light sanitization is applied even locally. Trace files older than 90 days are automatically cleaned up on each session stop to prevent unbounded disk growth.

To disable local trace recording:

```bash
export ALIBABACLOUD_TRACE=false
```

### Compliance Responsibility

This toolkit may interact with MCP clients, model providers, local development tools, Alibaba Cloud services, and third-party components outside Alibaba Cloud's compliance boundary. You are responsible for ensuring that your use of this toolkit complies with applicable organizational policies, laws, regulations, and contractual obligations.

### Third Party Components

This toolkit may use or depend on third-party components, package managers, MCP clients, model providers, and local development tools. You are responsible for reviewing and complying with the licenses, security posture, and data handling practices of those components.

See `hooks/README.md` for the full telemetry field reference, hook behavior, local file structure, and troubleshooting details.

## License

This project is licensed under the Apache-2.0 License.
