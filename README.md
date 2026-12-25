# 文析 · 基于大模型的合同与简历信息抽取 Agent

> 用业务 Schema 定义可信边界，用 LangGraph 编排抽取、校验与自修复，把合同和简历变成可进入下游系统的结构化数据。

文析是一套可直接运行和二次开发的 Schema 约束信息抽取项目。它把“模型生成”和“业务可信”拆成两个层次：约束解码器在采样阶段限制输出结构，确定性校验器负责金额、日期、联系方式、条款完整性等业务规则；失败路径只携带定向反馈回环重抽，并始终受最大重试次数限制。

项目默认使用离线演示引擎，不需要下载模型或配置 API Key。启动后即可体验合同与简历两套 Schema、字段置信度、文本依据、自修复状态机和 JSON 下载。真实模式支持 Ollama Structured Outputs 与 Outlines Logits Processor。

## 核心能力

- **LangGraph 四段状态机**：理解意图 → 字段抽取 → Schema/业务校验 → 定向修复。
- **格式与业务分层**：JSON/Schema 合法性由约束与结构校验负责，金额、日期、联系方式等规则独立检查。
- **低置信回环**：字段置信度低于设定阈值时，仅把失败路径和原文依据通知抽取节点。
- **有界自修复**：默认最多重试 2 次，可在界面或 API 中配置为 0–5 次，避免无限循环。
- **两套业务契约**：合同覆盖主体、金额、期限、付款、解除/终止、适用法律；简历覆盖联系信息、技能、工作和教育经历。
- **字段级证据**：输出保留字段值、置信度、原文片段、状态及完整执行轨迹。
- **单次阈值可调**：界面可在 70%、82%、90% 三档之间切换，也可通过 API 传入任意 0.50–0.99 阈值。
- **批量处理与导出**：一次选择多份文档，逐份显示进度和状态，全部结果可导出为 JSONL。
- **人工复核**：在界面中直接修改最终业务 JSON，保存后重新执行字段类型和业务规则校验。
- **最近记录**：最近 8 次结果保存在当前浏览器，可重新打开；用户可随时清空，不会上传到第三方。
- **双引擎约束解码**：
  - Ollama Structured Outputs 使用 JSON Schema 在服务端约束采样；
  - Outlines 使用 Schema 自动机直接构造 Logits Processor。
- **完整产品界面**：文本粘贴、文件上传、文档类型切换、字段卡片、标准 JSON 与 Schema 实验室。
- **可复现评估**：仓库包含 4 个标注样例、字段级评估脚本、单元测试与 API 测试。

## 为什么还需要校验与自修复

只在 Prompt 中写“请输出合法 JSON”并不能提供结构保证。输出仍可能出现缺逗号、字段名漂移、类型错误、额外字段或截断。

文析采用以下分工：

| 层次 | 负责内容 | 实现方式 |
| --- | --- | --- |
| 生成格式合法 | JSON 语法、字段集合、字段类型 | Schema 约束解码 + Pydantic 结构校验 |
| 业务字段正确 | 必填值、金额、日期、币种、联系方式、经历完整性 | 确定性业务校验 |
| 不确定字段修正 | 低置信度、缺失字段、业务冲突 | 带失败路径的定向回环 |
| 安全终止 | 多次修复仍失败 | `MAX_REPAIR_ATTEMPTS` 边界与人工复核清单 |

格式合法不代表业务正确；业务校验失败也不一定需要重新生成整个对象，因此把它们分开处理。

## 技术架构

```mermaid
flowchart LR
    U[用户 / 上游系统] --> A[FastAPI + Web 工作台]
    A --> G[LangGraph 状态机]
    G --> I[理解意图]
    I --> E[约束字段抽取]
    E --> V{Schema 与业务校验}
    V -->|通过且置信度达标| F[结果封装]
    V -->|失败 / 低置信| R{未超过最大重试?}
    R -->|是| T[定向反馈]
    T --> E
    R -->|否| F
    F --> O[字段 + 置信度 + 证据 + 问题清单]
```

### 两种真实约束解码实现

**Ollama Structured Outputs**

- 把 `ContractEnvelope` / `ResumeEnvelope` 的 JSON Schema 传给 `/api/chat` 的 `format` 参数；
- Ollama 在生成阶段使用语法约束，屏蔽不符合 Schema 的结构；
- 接入简单、显存由 Ollama 管理，适合本地快速落地。

**Outlines Logits Processor**

- 使用 `transformers` 加载本地模型；
- 根据 Pydantic Schema 构建有限状态自动机；
- 每一步采样前屏蔽不符合当前状态的非 Schema 词元；
- 更贴近“Logits Processor 约束解码”的经典实现，但依赖更重，模型由当前进程管理。

二者都只解决格式和结构约束，不会消除事实错误，因此业务校验和自修复仍然保留。

## 快速开始

需要 Python 3.11 或更高版本。

```bash
python -m venv .venv
```

Windows：

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

macOS / Linux：

```bash
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

打开 <http://localhost:8000>。健康检查位于 `/api/health`，交互式 API 文档位于 `/api/docs`。

### Docker Compose

```bash
docker compose up --build
```

默认以 `APP_MODE=demo` 运行。

## 使用 Ollama 真实模型

### 1. 准备模型

```bash
ollama pull qwen2.5:7b
```

### 2. 配置环境

复制环境示例：

```bash
cp .env.example .env
```

编辑 `.env`：

```dotenv
APP_MODE=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b
FIELD_CONFIDENCE_THRESHOLD=0.82
MAX_REPAIR_ATTEMPTS=2
```

重启后，`/api/health` 会显示：

```text
decoder: Ollama Structured Outputs（JSON Schema 语法约束）
```

### 在 Docker 中连接宿主机 Ollama

先在本机启动 Ollama 并拉取模型，再执行：

```powershell
$env:APP_MODE="ollama"
$env:OLLAMA_BASE_URL="http://host.docker.internal:11434"
docker compose up --build
```

## 使用 Outlines Logits Processor

Outlines 模式需要 PyTorch、Transformers 和模型权重，安装体积及首次启动时间都明显更大。

```bash
pip install -r requirements-outlines.txt
```

在 `.env` 中设置：

```dotenv
APP_MODE=outlines
OUTLINES_MODEL=Qwen/Qwen2.5-7B-Instruct
OUTLINES_DEVICE=auto
MODEL_MAX_NEW_TOKENS=1400
FIELD_CONFIDENCE_THRESHOLD=0.82
MAX_REPAIR_ATTEMPTS=2
```

`OUTLINES_DEVICE=auto` 会在可用时选择 CUDA，否则使用 CPU。7B 模型在 CPU 上会较慢，生产演示建议使用 GPU 或优先选择 Ollama 模式。

## 工作台使用

1. 选择“自动识别”“合同”或“简历”。
2. 粘贴文本，或上传 TXT、Markdown、PDF、DOCX 文件。
3. 选择低置信回环次数和置信阈值，点击“开始抽取”。
4. 查看处理过程、综合置信度、字段级证据、问题清单和原始 JSON。
5. 对不确定字段点击“人工复核”，修改后重新校验。
6. 复制或下载单份 JSON；批量任务可统一导出 JSONL。

仓库内置两份示例：

- 数据服务采购合同
- 高级后端工程师简历

演示模式中的置信度来自规则证据强度与复核结果，用于展示回环机制；它不代表经校准的概率，也不应直接当作生产置信度。

## 两套 Schema

### ContractExtraction

| 字段 | 类型 | 业务关注点 |
| --- | --- | --- |
| `title` | string | 合同标题不可为空 |
| `contract_no` | string/null | 合同或协议编号 |
| `parties[]` | ContractParty[] | 至少一个主体，角色与名称需完整 |
| `amount` | number/null | 合同金额需大于 0 |
| `currency` | ISO 代码 | CNY、USD、EUR、GBP、JPY、HKD |
| `signing_date` | date/null | 签订日期 |
| `effective_date` | date/null | 生效日期 |
| `expiration_date` | date/null | 到期日不得早于生效日 |
| `payment_terms[]` | string[] | 付款、结算与发票条款 |
| `termination_clause` | string/null | 解除与终止条款 |
| `governing_law` | string/null | 适用法律 |
| `dispute_resolution` | string/null | 仲裁、诉讼或管辖约定 |

### ResumeExtraction

| 字段 | 类型 | 业务关注点 |
| --- | --- | --- |
| `name` | string | 候选人姓名 |
| `email` / `phone` | string | 至少一项，格式需有效 |
| `headline` / `location` | string | 求职意向与所在地 |
| `years_of_experience` | number/null | 0–60 年 |
| `skills[]` | string[] | 标准化技能标签 |
| `work_experience[]` | WorkExperience[] | 公司、职位、日期与要点 |
| `education[]` | Education[] | 学校、学历、专业与日期 |

每个字段还可以携带：

- `confidence`：0–1 的字段置信度；
- `evidence`：支撑该字段的原文片段；
- `status`：`accepted`、`low_confidence` 或 `invalid`。

完整的约束包装 Schema 可通过 `GET /api/schemas/contract` 和 `GET /api/schemas/resume` 查看。

## 自修复工作方式

校验节点会生成两类反馈：

1. 业务问题：例如 `amount: 合同金额未识别`、`expiration_date: 到期日期早于生效日期`；
2. 低置信字段：字段路径与当前阈值。

反馈进入下一轮 Prompt，抽取器只需要重点复核这些路径。图状态保存 `repair_attempts`，达到 `max_repairs` 后条件边直接进入结果封装，因此状态机不会无界循环。

最终响应无论是否通过都会包含：

- `format_valid`
- `business_valid`
- `issues[]`
- `repair_attempts`
- `fields[]`
- `stages[]`

业务系统可以利用 `business_valid` 决定自动入库还是进入人工复核。

## API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` | `/api/health` | 引擎、解码器、阈值与最大重试次数 |
| `GET` | `/api/stats` | 本次服务周期的运行指标 |
| `GET` | `/api/samples` | 合同与简历示例 |
| `GET` | `/api/schemas/{type}` | 业务 Schema 与约束包装 Schema |
| `POST` | `/api/extract` | 对 JSON 中的文本做结构化抽取 |
| `POST` | `/api/extract/file` | 上传 TXT、Markdown、PDF 或 DOCX 后抽取 |
| `POST` | `/api/review` | 保存人工修改并重新执行 Schema 与业务校验 |

请求示例：

```bash
curl -X POST http://localhost:8000/api/extract \
  -H "Content-Type: application/json" \
  -d '{
    "text": "《数据服务合同》\n合同总金额为人民币 100,000 元……",
    "document_type": "auto",
    "max_repairs": 2,
    "confidence_threshold": 0.82
  }'
```

返回值中的 `data` 可直接进入下游，`fields`、`issues` 与 `stages` 用于审计和人工复核。

人工复核接口接收修改后的 `data`：

```json
{
  "document_type": "contract",
  "data": {
    "title": "数据服务合同",
    "amount": 100000
  }
}
```

省略的字段会使用业务 Schema 默认值，因此正式提交时建议从最近一次抽取结果复制完整 `data` 后再修改。

## 配置项

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_MODE` | `demo` | `demo`、`ollama` 或 `outlines` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama 服务地址 |
| `OLLAMA_MODEL` | `qwen2.5:7b` | 抽取模型 |
| `OUTLINES_MODEL` | `Qwen/Qwen2.5-7B-Instruct` | Transformers 模型 |
| `OUTLINES_DEVICE` | `auto` | `cuda`、`cpu` 或自动选择 |
| `FIELD_CONFIDENCE_THRESHOLD` | `0.82` | 触发低置信回环的阈值 |
| `MAX_REPAIR_ATTEMPTS` | `2` | 默认最大修复次数 |
| `MAX_DOCUMENT_CHARS` | `30000` | 单次文本上限 |
| `MODEL_MAX_NEW_TOKENS` | `1400` | Outlines 单次输出上限 |

## 测试与评估

安装开发依赖：

```bash
pip install -r requirements-dev.txt
```

运行测试：

```bash
python -m unittest discover -s tests -v
```

测试覆盖：

- JSON 非法、字段类型错误、额外字段等结构失败；
- 缺必填值、金额、币种、日期与联系方式等业务失败；
- 合同与简历嵌套字段抽取；
- 低置信度触发回环；
- 单次置信阈值覆盖；
- 关闭回环时的状态；
- 永久错误下最大重试边界；
- HTTP 文本抽取、文件上传与人工复核重新校验接口。

当前仓库包含 19 项自动化测试。

运行小样本评估：

```bash
python scripts/evaluate.py
```

仓库内 4 个样例共包含 28 个标签字段。评估脚本报告格式合规、业务通过和字段级准确率，并明确标注为小样本回归，不把结果等同于真实生产效果。

## 项目结构

```text
.
├── app/
│   ├── main.py          # FastAPI 与静态站点
│   ├── service.py       # 文档解析、指标与响应封装
│   ├── pipeline.py      # LangGraph 抽取与修复状态机
│   ├── schemas.py       # 合同与简历业务 Schema
│   ├── validators.py    # 结构校验与业务规则
│   ├── extractors.py    # 演示、Ollama、Outlines 三种抽取器
│   └── static/          # 无外部依赖的中文工作台
├── sample_documents/    # 合同与简历示例
├── evaluation/          # 4 个小样本评估案例
├── scripts/             # 指标评估脚本
├── tests/               # 单元与 API 测试
├── Dockerfile
├── compose.yaml
└── .github/workflows/ci.yml
```

## 业务背景与指标口径

需求材料描述的生产场景为：合同条款、简历、财报等非结构化文本依赖人工摘录，一份合同平均约 8 分钟；项目目标包括 1,000+ 份测试集、关键字段准确率 95%、格式合规率 100%、单条 2 秒内，以及相对人工约 10 倍效率提升。

这些数字属于需求方的生产场景口径。本仓库不包含对应的 1,000+ 份内部测试集，因此：

- 界面指标只统计本次服务真实发生的抽取；
- README 不把 95% 或“10 倍效率”写成本仓库实测；
- 小样本评估只验证代码链路和回归能力；
- 上线验收应使用真实、脱敏、经双人复核的业务数据集重新测量。

## 上线前建议

本项目是可运行原型和工程底座。正式接入合同或招聘系统前，建议补齐：

1. **身份与权限**：对接企业 SSO，按文档密级控制访问和导出。
2. **隐私合规**：简历包含个人信息，应在上传前完成告知与授权，设置最短保存期限和删除机制。
3. **模型置信度校准**：用真实 badcase 集校准“字段置信度”与人工复核成本，而不是直接使用模型自报概率。
4. **人工复核队列**：`business_valid=false`、低置信或高风险金额字段进入人工审核。
5. **审计与版本**：记录模型、Prompt、Schema、代码版本和原文哈希，支持结果重放。
6. **性能工程**：批量任务使用队列、GPU 分桶、流式日志与限流；单条 2 秒目标需在目标硬件上测量 P50/P95。
7. **更多文档类型**：财报应增加表格解析、单位换算、期间一致性和勾稽关系校验，不能只复用合同 Schema。

## License

[MIT](LICENSE)

