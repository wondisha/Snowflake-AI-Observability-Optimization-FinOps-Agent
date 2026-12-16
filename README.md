# ❄️ Snowflake AI Observability, Optimization & FinOps Agent

An open-source assistant that finds what is slowing down your Snowflake account or costing you money, explains why, and fixes it **only after you approve each change**.

Four analyzers read your account's query history, tables and warehouse usage. Claude ranks the findings and writes recommendations with SQL. A chat agent then investigates problems with read-only metadata queries and proposes fixes, which run only after you answer **yes**.

> Savings figures are estimates to help you prioritize. Measure before and after when you apply a change.

---

## What it does

### Analysis

| Analyzer | What it checks |
|---|---|
| **Queries** | Queries slower than 5 seconds, the most expensive queries, rows scanned vs. rows returned, and anti-patterns (`SELECT *`, inefficient joins) |
| **Schema** | Tables over 1 GB that could use a clustering key, oversized `VARCHAR` columns, and data that could be archived |
| **Cost** | Warehouse idle time and sizing, the costliest queries, storage, and estimated weekly and annual savings |
| **Workload** | Heavy users and error rates, usage by database, peak hours, and load across warehouses |

`python main.py analyze` runs all four and sends the summaries to Claude, which returns prioritized recommendations.

### The chat agent

`python main.py chat` runs an analysis first, then opens a conversation that already knows the results. Ask something like *"Why was the nightly load slow?"* and the agent will:

1. **Investigate** with its own read-only queries: query history, spilling, warehouse load, `EXPLAIN` plans, clustering information.
2. **Explain the root cause** with the evidence it found.
3. **Propose a fix** as exact SQL with a reason. The terminal shows it and asks `Run this statement? [y/N]`. The default is **no**.
4. **Verify** the result after an approved fix, or suggest alternatives if you reject it.

### Safety limits on the agent

The checks live in [`agents/sql_guards.py`](agents/sql_guards.py):

- **Investigation can read only metadata:** `SNOWFLAKE.ACCOUNT_USAGE`, `INFORMATION_SCHEMA` views and table functions, and `SHOW` / `DESCRIBE` / `EXPLAIN`. Queries against business tables are rejected, so customer rows never reach the model. `RESULT_SCAN` is blocked too.
- **No hidden side effects.** Only read-only `SYSTEM$` functions are allowed: `SYSTEM$CLUSTERING_INFORMATION`, `SYSTEM$CLUSTERING_DEPTH`, `SYSTEM$ESTIMATE_QUERY_ACCELERATION` and `SYSTEM$EXPLAIN_PLAN_JSON`. Functions such as `SYSTEM$CANCEL_QUERY` and `SYSTEM$ABORT_SESSION` are rejected.
- **Literals are redacted.** Values in query text (`WHERE email = 'jane@company.com'`) become `?` before results are sent to Claude.
- **Fixes come from an allowlist:** warehouse settings, clustering keys and reclustering, search optimization, retention settings, `CREATE MATERIALIZED VIEW`, and resource monitors. `DROP`, `TRUNCATE`, `DELETE`, `GRANT`, `REVOKE` and `CREATE OR REPLACE` are refused before you are asked, regardless of spacing or case.
- **One statement at a time.** Multi-statement SQL is rejected.

---

## Quick start

### Option A: Docker (recommended)

No local Python setup needed:

```bash
git clone https://github.com/wondisha/Snowflake-AI-Observability-Optimization-FinOps-Agent.git
cd Snowflake-AI-Observability-Optimization-FinOps-Agent
cp .env.example .env        # then fill in your values (see Configuration)
docker-compose run -it snowflake-optimizer python main.py health-check
docker-compose run -it snowflake-optimizer python main.py chat
```

See [DOCKER_SETUP.md](DOCKER_SETUP.md) for details.

### Option B: Local Python (3.11 recommended)

Use a virtual environment so packages install into the same Python that runs the app:

```bash
git clone https://github.com/wondisha/Snowflake-AI-Observability-Optimization-FinOps-Agent.git
cd Snowflake-AI-Observability-Optimization-FinOps-Agent

python -m venv .venv
source .venv/Scripts/activate      # Windows (Git Bash)
# .venv\Scripts\activate           # Windows (PowerShell / cmd)
# source .venv/bin/activate        # macOS / Linux

python -m pip install --upgrade pip
python -m pip install -r requirements.txt

cp .env.example .env               # then fill in your values
python main.py health-check
```

Run `source .venv/Scripts/activate` again in every new terminal, or call `.venv/Scripts/python main.py ...` directly.

> **Windows:** avoid the Microsoft Store version of Python. It can block DLLs the Snowflake connector needs. Use Python from python.org, or Docker. Always install with `python -m pip`, not plain `pip`, so packages land in the right interpreter.

---

## Configuration

Copy `.env.example` to `.env` and fill in:

| Variable | Required | Description |
|---|---|---|
| `SNOWFLAKE_ACCOUNT` | Yes | Account identifier, e.g. `myorg-myaccount`. No `https://` and no `.snowflakecomputing.com` |
| `SNOWFLAKE_USER` | Yes | Your Snowflake **login name**. Check with `SELECT CURRENT_USER();` |
| `SNOWFLAKE_PASSWORD` | Yes | Password or a programmatic access token. Wrap it in single quotes if it contains `#`, `$` or spaces |
| `SNOWFLAKE_DATABASE` | Yes | A database your role can use. Needed for `INFORMATION_SCHEMA` checks |
| `SNOWFLAKE_WAREHOUSE` | Yes | Warehouse for the analysis queries |
| `SNOWFLAKE_ROLE` | Recommended | Role to use (see Snowflake permissions). If blank, your user's default role is used |
| `SNOWFLAKE_SCHEMA` | No | Default `PUBLIC` |
| `ANTHROPIC_API_KEY` | Yes | Key from console.anthropic.com |
| `LLM_MODEL` | Yes | A current Claude model, e.g. `claude-opus-5-5` or `claude-sonnet-5-5` |
| `LLM_TEMPERATURE` | No | Default `0.7` |
| `LLM_MAX_TOKENS` | No | Default `2048` |
| `MAX_ANALYSIS_QUERIES` | No | Queries per analysis, default `100` |
| `DEBUG`, `LOG_LEVEL` | No | Set `DEBUG=true`, `LOG_LEVEL=DEBUG` for verbose logs |

`.env` and `.venv/` are in `.gitignore`. Never commit credentials.

### Snowflake permissions

The role in `SNOWFLAKE_ROLE` needs to:

```sql
-- Read ACCOUNT_USAGE (query history, warehouse metering, etc.)
GRANT IMPORTED PRIVILEGES ON DATABASE SNOWFLAKE TO ROLE optimizer_role;

-- Use your database and warehouse
GRANT USAGE ON DATABASE your_database TO ROLE optimizer_role;
GRANT USAGE ON ALL SCHEMAS IN DATABASE your_database TO ROLE optimizer_role;
GRANT USAGE ON WAREHOUSE your_warehouse TO ROLE optimizer_role;
```

A dedicated role is safer than `ACCOUNTADMIN`. To let the agent **apply** approved fixes, the role also needs the matching privileges, such as `MODIFY` on a warehouse or `OWNERSHIP` on a table for clustering keys. Without them, fixes fail safely with a permissions error.

`ACCOUNT_USAGE` views can lag by up to about 45 minutes, so very recent queries may not appear yet.

---

## Commands

```bash
python main.py health-check       # verify the Snowflake connection
python main.py analyze            # full analysis with AI recommendations
python main.py chat               # chat agent: investigate, propose, approve, verify
python main.py query-insights     # slow and expensive queries
python main.py schema-check       # clustering, data types, large tables
python main.py cost-report        # warehouse efficiency and estimated savings
python main.py workload-analysis  # users, databases, peak hours, warehouses
```

Type `exit`, `quit` or `bye` to leave the chat.

---

## Architecture

```
Snowflake account
   ↓
sf_connector/connector.py      ACCOUNT_USAGE query and warehouse history, INFORMATION_SCHEMA tables
   ↓
agents/query_analyzer.py       performance, anti-patterns
agents/schema_analyzer.py      clustering, data types, storage
agents/cost_analyzer.py        warehouse efficiency, query and storage cost
agents/workload_analyzer.py    users, databases, peak hours, warehouses
   ↓
agents/orchestrator.py         Claude: ranked recommendations + chat agent (tools)
agents/sql_guards.py           read-only and fix allowlist checks, literal redaction
   ↓
main.py                        Click CLI, approval prompt for fixes
```

| Path | Purpose |
|---|---|
| `main.py` | CLI entry point and the approval prompt |
| `config.py` | Settings loaded from `.env` |
| `sf_connector/` | Snowflake connection and queries |
| `agents/` | Analyzers, orchestrator, SQL guards |
| `utils/formatting.py` | Report formatting |
| `tests/` | Guard checks and validation |

---

## Testing

```bash
python tests/sql_guards_checks.py   # 35 checks for the agent's SQL guards
python main.py health-check         # live connection check
```

Before relying on the agent, try a few chats against a non-production account, including one that should be refused (for example, asking it to read rows from a business table) and one fix you reject.

---

## Troubleshooting

| Error | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'click'` | Packages were installed into a different Python. Activate `.venv` and use `python -m pip install -r requirements.txt` |
| `Missing required parameter 'account'` | `.env` is missing or not filled in. Copy `.env.example` to `.env` in the project folder |
| `Incorrect username or password was specified` | Check the login name (`SELECT CURRENT_USER();`) and quote passwords with special characters. If your user signs in with SSO or MFA, use a programmatic access token as the password |
| `This session does not have a current database` | `SNOWFLAKE_DATABASE` is blank, wrong, or not usable by `SNOWFLAKE_ROLE`. Grant `USAGE` on the database |
| `401 Invalid bearer token` / `ANTHROPIC_API_KEY is invalid` | Wrong or revoked key, or another `ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_API_KEY` set in your system environment overriding `.env` (check `env \| grep -i anthropic`) |
| Model not found | Set `LLM_MODEL` to a current Claude model |
| `Anthropic credit balance is too low` | Add credits in the Anthropic Console |
| `FutureWarning: enable_server_session_keep_alive_auto_detection` / `failed to load region from IMDS` | Harmless connector notices. Ignore them |

---

## Known limitations

- Savings are **estimates** based on simple assumptions, not measured results.
- Per-query credit cost is limited: `QUERY_HISTORY` has no per-query credits column. `ACCOUNT_USAGE.QUERY_ATTRIBUTION_HISTORY` is the planned source.
- Approved fixes run with the same Snowflake role as the read-only investigation. Use a role with only the privileges you want the agent to be able to apply.
- `cost_tracker.py`, `notifications.py`, `enhanced_dashboard.py` and `QueryAnalyzer.anomaly_detection()` are experimental and not yet connected to the CLI.

## Roadmap

- [ ] Per-query cost from `QUERY_ATTRIBUTION_HISTORY`
- [ ] Separate, more privileged role used only for approved fixes
- [ ] Cost tracking dashboard (wire up `enhanced_dashboard.py`)
- [ ] Slack / Teams notifications (wire up `notifications.py`)
- [ ] Anomaly detection in the analysis (wire up `anomaly_detection()`)
- [ ] Scheduled runs with alerts on performance or cost regressions

---

## Documentation

- [CHANGELOG.md](CHANGELOG.md): release notes
- [SECURITY.md](SECURITY.md): credential management and production deployment
- [DOCKER_SETUP.md](DOCKER_SETUP.md): container setup
- [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md): pre-release checks

## License

MIT. See [LICENSE](LICENSE).
