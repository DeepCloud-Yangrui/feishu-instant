# 飞书即时查询助手 · Mac 首条销量查询 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 授权人员在一个隔离测试群里 @新机器人发送 `/查销量 A店 昨天`，只读取已发布数据，得到可独立核算、可追溯到原消息的结果。

**Architecture:** 在目标 Mac 上运行一个独立 Python 进程。飞书长连接收消息，程序验证身份、解析固定命令、查技能注册表，后台读取授权成果。SQLite 管理即时任务与回执。WorkBuddy 和影刀保持既有运行方式。

**Tech Stack:** Python 3.13、lark-oapi 1.9.0、标准库 sqlite3、concurrent.futures、tomllib、unittest。数据源适配器按业务确认结果选择。第一版不依赖模型、LangChain、LangGraph 或额外的智能体运行环境。

**Spec:** [V2.1 R2 施工方案](../../reference/飞书群聊业务助手V2.1-飞书直连版施工方案与技术路线.md) · [现场 30 项验收](../../reference/联调验收记录.md) · [本轮验收卡](../../验收卡.md) · [先做 Mac 起步步骤](../../../README.md)

## Global Constraints

- 仅新应用、隔离测试群和获准用户。Windows 可编辑和做准备性自检。现场一律在 Mac 复验，Windows 不同时监听这个应用。
- 只处理用户主动发起的即时请求。原 08:00 同步、12:00 和 18:00 采购、周一 09:00 周报按原计划运行。新进程不持有其凭证、工作目录、触发接口或调度权限。
- 未授权不取数。业务数据保留在获准来源。日志、备份和本地库禁止记录凭证、群聊原文、销量明细、完整回复或原始图片。只保留必要调度元数据与受控引用。
- 真实数据只在允许全群可见的范围回数字。否则只回有独立权限校验的链接或无敏感信息提示。没有合法读取路径就停在模拟阶段。
- 只在开发测试分支或独立目录构建。保持 `lab/r2` 和 `docs/reference` 作为参照。每一步验证后记录代码与配置版本、测试结论和证据编号。若已启用版本控制，按独立阶段提交通过测试的文件，排除本地配置和运行数据。

## Review Focus

| 最容易出错的地方 | 用哪项测试发现 |
|---|---|
| 直接沿用示例角色，或者把手打 @ 当成机器人提及 | 2A　伪造身份、非本应用提及与缺字段测试 |
| 队列跨午夜，把昨天算成执行时的昨天 | 2B　北京时间午夜边界和重启后日期测试 |
| 把未发布、重复页、无权读取当成真实零销量 | 3　数据样本矩阵和同版本对账 |
| 重投、租约超时或发信后崩溃，造成重复任务或串群 | 4　事务竞争、乱序回复和未知投递测试 |
| 共享 Mac 资源拖慢旧作业，或查询夹带补跑 | 2B 与 5　混合指令拦截、压力演练和旧任务自然窗口对照 |

---

## 先分清哪些文件能直接运行

| 路径 | 用途与当前状态 |
|---|---|
| `prepare.py`、`requirements.txt` | 已提供。创建本项目虚拟环境，完成五组检查 |
| `lab/verify_sales.py`、`lab/r2/` | 已提供。使用模拟日期、角色、快照与临时数据库 |
| `lab/feishu_probe.py` | 已提供。默认离线。显式使用 `--listen` 或 `--reply-once` 才能联通飞书 |
| `docs/reference/settings.example.toml` | 原配置样例。当前示例不会加载里面的开关和名单 |
| `app/`、`tests/`、`config/`、`ops/` | **从阶段 2 开始新建。下面的业务命令和测试命令属于待开发项目** |

工程测试命令均从 Mac 项目根目录执行。每个开发小节先写测试，首次运行确认因目标功能缺失而失败，再实现并用同一命令复测。准备好的自检可随时用 `.venv/bin/python -B prepare.py --check` 复跑。现场失败时回到该小节修正，避免把后续功能同时打开。

## 阶段 0　目标 Mac 能独立运行

- [ ] 在 Mac 的「下载」目录解压，按[起步指南](../../../README.md)确认 Python 后运行 `python3.13 -B prepare.py`。确认首行主机类型为 `Darwin`，记录架构和版本。
- [ ] 核对 30 条路由、调度保护、60 轮竞争、8 个昨日销量案例和 SDK 请求构造均通过。原测试中出现的周报、对比数值只属于回归测试。
- [ ] 依次看 `lab/verify_sales.py` 的 `d.submit` 和 `d.work_once`，再看 `lab/r2/dispatcher.py` 的 `REGISTRY` 与 `sales`。应看到固定命令映射到 `sales → read → sales`，成功、零值、缺数各产生一个任务，真实发送为零。

**完成证据**　只记录 Mac 的最终 PASS 和版本。此时没有飞书收发、业务数据源和现场并发结论。

## 阶段 1　接通新机器人，隔离旧任务

- [ ] 业务人员与原维护人先填[验收卡](../../验收卡.md)中的需求、测试群和旧任务基线。原定时任务均从现有运行记录取证。
- [ ] 按[起步指南](../../../README.md)创建企业自建应用、加机器人、申请群提及和回复权限。保持 Mac 上 `--listen` 运行，配置长连接与 `im.message.receive_v1`，提交版本，待生效后加群。
- [ ] 验证真实 @ 加一次性口令只收不回。停止后再启动 `--reply-once`，核对不 @ 无回复，正确口令仅原消息下一条。完成后按 Control+C 停止，后续应用进程独占连接。

**完成证据**　记录测试版本、接收一次、回复一次、额外回复零次。这里只完成 M0-03 的收发部分。单实例防护、实际授权与只读取数在后续补验。

## 阶段 2　同一句话在测试群查到模拟销量

### 2A　把真实事件变成可信输入

**新增文件**　`app/__init__.py`、`app/config.py`、`app/receiver.py`、`app/policy.py`、`app/instance.py`、`config/settings.example.toml`、`tests/__init__.py`、`tests/test_receiver.py`。

- [ ] 写 `test_wrong_identity_never_dispatches` 和 `test_single_instance`。用 SDK 合成事件，逐次改租户、应用、群、发送人类型、用户、提及对象、消息类型和时间。缺字段、手打机器人名字、私聊、机器人自发、重复提及均不得创建查询。第二进程不得连飞书。
- [ ] 运行 `.venv/bin/python -m unittest tests.test_receiver -v`。失败应指向待实现的身份校验或锁，不能依赖真实飞书。
- [ ] 按[原配置草案](../../reference/settings.example.toml)建立最小配置。默认禁用收件、真实取数、模型、周报和对比。用管理员确认的本应用身份映射建立租户、应用、可信 bot_open_id、chat_id、open_id 与店铺名单。本机私有映射放在忽略提交的 `config/settings.local.toml`。密钥只进受控运行环境。不得从第一次 @ 自动授予权限。
- [ ] 实现 `normalize(event, config) -> Envelope | None`。仅取 [接收消息事件](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive) 中平台给出的身份与消息时间。严格比对 `mentions[].id.open_id` 和本机器人的 open_id，移除对应的一个提及标记。姓名与正文声明没有授权效力。缺少可信标识时拒绝，不能回退到演练里的 ops。
- [ ] Mac 上通过 `fcntl.flock` 非阻塞锁保护同一应用的本机实例。保持文件描述符到进程退出。第二进程拿不到锁就退出。部署清单另核对无人从其他主机同时监听。
- [ ] 复跑测试，要求有效消息只生成一个标准输入，反例取数次数、模型调用次数、业务派发次数均为零。覆盖 M0-03 剩余部分与 M0-04。

### 2B　让固定命令选中一个函数

**新增文件**　`app/router.py`、`app/registry.py`、`app/skills/__init__.py`、`app/skills/sales.py`、`app/sample_reader.py`、`app/reply.py`、`app/main.py`、`tests/test_sales.py`。

- [ ] 写 `test_exact_command`、`test_midnight_anchor`、`test_missing_and_mixed`。样本用 2026-12-18 15:59 UTC 和 16:01 UTC，预期查询日分别为 12-17、12-18。另加缺参数、B 店、越权、夹带同步、自然语言补跑、重扫采购、重发周报和改计划反例。
- [ ] 首次运行 `.venv/bin/python -m unittest tests.test_sales -v`，再按下列约定实现固定路由。将飞书毫秒时间转换为整数，显式使用北京时间。不要用 Mac 当前日期。

```python
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

def yesterday(create_time_ms: int):
    sent = datetime.fromtimestamp(create_time_ms / 1000, ZoneInfo("Asia/Shanghai"))
    return sent.date() - timedelta(days=1)

def parse_sales(text: str):
    if text.split() == ["/查销量", "A店", "昨天"]:
        return ("sales", "store_a", "yesterday")
    return None
```

- [ ] 入口先验人，再解析。未命中只给用法或拒绝。命中后做店铺授权，保存原消息日期。注册表仅开放 `sales`，绑定 `read` 队列与 `sales(job, reader)` 函数对象。后台调用 `spec.handler(job, reader)`。所有处理方式事先写定，文本不能指定函数、表或收件人。
- [ ] 先使用有界内存队列、一个后台线程、当前进程内按消息号去重。`SampleReader` 按目标日生成虚构 120 件。回复前再检查授权，只按原 message_id 回复，文字必须带「模拟」。这个版本只在测试群短时演练，没有持久恢复承诺。
- [ ] 复跑两组测试后再启动计划中的 `.venv/bin/python -m app.main --mode sample`。获准用户真实 @ 后显示「【模拟】A店 YYYY-MM-DD 销量 120 件」及样例版本和截止日。换未授权用户或 B 店，读数计数为 0。固定命令全程模型调用数为 0。
- [ ] 用[验收卡](../../验收卡.md)逐项试。若原消息回复、日期或授权有误，停止样例进程，暂缓接真实来源。记录 M1-04、M1-05 的实际结果。

## 阶段 3　对接已发布数据，做一次独立对账

**新增文件**　`app/readers/__init__.py`、`app/readers/published.py`、`app/readers/feishu_table.py`（来源适用时）、`tests/test_published.py`、`tests/fixtures/sales.json`。

- [ ] 先由业务人员填写[验收卡的数据口径](../../验收卡.md)。确认 A 店唯一标识、单位、退款、业务日、发布版本、最后完整日期、允许显示的群。若当前成果存放在别的系统，先确认可读的已发布接口或副本，再写对应适配器。不要默认有一张现成的飞书销量表。
- [ ] 写 `test_published_matrix` 和 `test_all_pages_same_version`，让测试数据覆盖下表。先跑 `.venv/bin/python -m unittest tests.test_published -v`。虚构数据不要写进旧表。

| 独立样本 | 预期结果 |
|---|---|
| 店日汇总，目标日已发布完整，120 件 / 0 件 | 两个成功样本分别显示 120 和 0 |
| 同日还在更新，最后完整日期为前一天 | 提示尚未更新完成，不展示暂存量 |
| 缺目标记录 / 数量为空 / 两条互斥的日汇总 | 分别提示缺失或待核对，无销量数字 |
| 明细模式下两页分别有行 a=70、b=50 和重复的 a=70 | 仅当三行同版本且 a 是同一稳定记录时，合计 120 |
| 两页版本不同或出现循环分页标记 | 本次结果不可用，不报部分合计 |
| 无权限 / 超时 | 提示受限或稍后再试，不能映射为 0 或自动补跑 |

- [ ] 声明 `read_day(scope, day, version=None) -> PublishedDay`，输出状态、单位、数量、完整日和受控版本引用。店日汇总与明细汇总只选业务确认的一种。不要把汇总和明细相加。
- [ ] 若数据在飞书多维表格，核对[查询记录接口](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/bitable-v1/app-table-record/search)可用的最小只读权限，例如 `base:record:retrieve`，还需核对具体数据资源的可访问范围。先读一个独立授权的模拟数据源，再试一个无权限测试源。避免给新应用旧表写权限，不在旧表试写。
- [ ] 实现服务端店铺、表和字段映射，仅取核准字段。按店铺、业务日、发布条件筛选，根据 `has_more` 和 `page_token` 遍历全部结果。先锁定同一发布版本再按稳定键去重，结束时核查完整性和版本未变。无法判断完整性就给受限提示并记录缺口。
- [ ] 复跑测试。选已完成的昨天，由业务人员从已有发布成果独立查出同一版本结果。开发在受控范围内试查，核对日期、数量、单位和数据截止日。未到发布窗口时先验“尚未发布”，等自然发布后重新提问。不得人为触发同步。
- [ ] 对账一致后登记 M0-01、M0-05、M1-01 和 M1-03。若群无权展示实数，只验证受控入口，在授权页面完成对账。若版本不可复现，阶段 4 必须将无法复原的回执转人工核对，禁止用新的销量替代。

**本阶段只做单次受控联调。** 先停样例进程，真实适配器须显式启用。对账有差异时关闭实查，逐项比对日期、退款口径、粒度、发布版本和分页，再复测。

## 阶段 4　把临时查询做成可靠的即时调度

### 4A　登记、领取和取消

**新增文件**　`app/schema.sql`、`app/jobs.py`、`app/worker.py`、`app/control.py`、`tests/test_jobs.py`。**修改**　`app/main.py`、`app/receiver.py`、`app/registry.py`。

- [ ] 写 `test_same_mid_triple_delivery`、`test_queue_full`、`test_cancel_races_claim`、`test_stale_lease_cannot_finish`。先跑 `.venv/bin/python -m unittest tests.test_jobs -v`。
- [ ] 参照 [R2 三表结构](../../../lab/r2/schema.sql)在**新的空库**初始化 messages、jobs、outbox。限定本期技能和队列。每线程独立连接并开外键，数据库放在 Mac 本机受限目录，不与 WorkBuddy 共用。用短事务串联去重、容量校验、建任务、登记受理回执，事务中不联网。
- [ ] 按 `(tenant, app, message_id)` 唯一约束。相同消息投递三次只产生一个任务，相同内容的新消息另建任务。登记失败或队列满不发已受理。回调只做必要校验和快速登记，按[飞书要求](https://open.feishu.cn/document/server-side-sdk/python--sdk/handle-events)在 3 秒内结束。SDK 超时重投不能成为重复执行的原因。
- [ ] 建议初值沿用 R2，控制处理预留 1 个名额，读取 2 个线程，回复 1 个线程，每队列最多等待 50 项。分析与模型线程关闭。控制指令走独立处理路径，发信端也预留控制回复机会。把线程数作为 Mac 实测调优项。
- [ ] 领取时原子地从 QUEUED 改 RUNNING，增加 attempt，设置租约。结果提交时核对当前状态、代次和租约。超时后仅允许有界只读重试，过期执行者不得覆盖结果。
- [ ] `/帮助` 仅列获准的能力。`/进度 J…` 和 `/取消 J…` 同时检查租户、应用、群、发起人、任务号。只取消 QUEUED，和领取竞争只能一方成功。对跨人、跨群和不存在的任务给同样提示。
- [ ] 复跑测试并进行双人现场验证。断言一个任务最多一份最终回执，取消后没有执行，排队满没有虚假承诺。保存 M2-01、02、04、05 和 M4-02 的证据。

### 4B　原消息回复和故障恢复

**新增文件**　`app/outbox.py`、`tests/test_delivery.py`。**修改**　`app/reply.py`、`app/jobs.py`、`app/main.py`。

- [ ] 写 `test_two_users_finish_reversed`、`test_revoked_before_send`、`test_unknown_send_after_restart`、`test_changed_snapshot`。运行 `.venv/bin/python -m unittest tests.test_delivery -v`。
- [ ] 任务终态和 FINAL 通知在同一事务内登记。最终业务结果只存受控引用。发信程序按原消息号和通知类型取固定 UUID。回复前重新校验用户权限、群可见性和引用状态。可恢复时从同一不可变版本重建摘要。
- [ ] 检查身份、数据源、原消息或引用失效的路径。撤权立即停止交付。无法安全恢复则标示需复核或请本人重新提交。若确需回读消息单独核准权限，不能为恢复默认扩大群消息访问范围。
- [ ] 按[回复消息接口](https://open.feishu.cn/document/server-docs/im-v1/message/reply)只回原消息。已知成功记 SENT。发送中断且结果未知记 REVIEW，核对后再处理。平台 UUID 去重有时间窗口，本地账本持续保留已知投递状态，防止超时后盲目重发。
- [ ] 复跑并实际交错发两人请求，强制后发先完成。再模拟“已发送但写状态前退出”，重启后不得再次执行查询或自动重复发信。核对 M2-03、M4-03、M4-04。

## 阶段 5　验证并发、断网和同机隔离

**新增文件**　`tests/test_recovery.py`、`tests/test_load.py`、`ops/runbook.md`。

- [ ] 构造可控慢读取、断网、超时、重启和撤权。先跑 `.venv/bin/python -m unittest tests.test_load tests.test_recovery -v`。确保控制指令不会等待慢读取完成，发信故障不会引起重新取数。
- [ ] 在隔离测试群使用批准的模拟数据做三轮，每轮同时发起 20 个慢查询，随后发 20 条有权执行的控制指令。用[验收卡](../../验收卡.md)单独记录每轮端到端耗时和回调耗时。每轮至少 19/20 条控制指令在 3 秒内收到回复，未回复计入分母，错发与越权均为 0。模拟竞争检查不可替代群内测量。
- [ ] 在不干扰旧任务的时间窗口仅对**新进程**模拟断线与重连，不能为测试直接关闭共用 Mac 的网络或重启整机。检查未登记不承诺、已登记可恢复、已发送不重复、撤权后不泄露。
- [ ] 对照阶段 1 基线观察四个自然窗口。新服务不得增加旧任务执行、写表、截图或通知。检查 CPU、内存、旧作业耗时和排队时间。有干扰时先停止新服务，减小并行度后重测。没覆盖的自然窗口单列待验。
- [ ] 完成 M0-02、M4-01 至 M4-05 及 M5-03。记录现场数字。未达到目标时分别查看接收、排队、数据读取和回复耗时，针对瓶颈复测。

## 阶段 6　仅开放一个群，演练停用与恢复

**新增文件**　`ops/release-checklist.md`。**修改**　`ops/runbook.md`、`app/main.py`。

- [ ] 运行 `.venv/bin/python -m unittest discover -s tests -v` 与 `.venv/bin/python -B prepare.py --check`。按本轮范围复核 M0、M1、M2、M4 和 M5。M1-02 与 M3 本轮暂不启用，在记录中由复核人注明不适用原因。没有实测的必选项保持待验。
- [ ] 限制为一个获准群和少量成员。核查配置、日志、备份及本机任务库。真实服务迁至独立稳定目录，重建环境，使用受控凭证。只有需要长期运行时才单独配置 Mac 用户级常驻方式，例如独立 LaunchAgent。不得接管 WorkBuddy，也不对睡眠、登出或断网期间承诺在线。
- [ ] 演练暂停新服务收件、停止领取和暂停发信，逐项核对未结任务与 REVIEW 通知。出现越权、错发或旧任务受影响时保持停用，按受影响范围核查。回退只恢复新服务的已知可用版本和配置。首次试点没有上一版本时维持停用。
- [ ] 恢复时先核对单实例和权限，再检查在途任务、过期租约与回执，最后开启收件。用一条获准 A 店查询和一条越权请求复测。确认旧程序无须改动，完成 M5 五项与本轮签字记录。

## 阶段 7　按需增加自然语言或第二个技能

**启动条件**　业务人员确实需要口语提问，或明确批准第二个只读需求。保持关闭也能完成首轮试点。

- [ ] 如需口语，先新增 `tests/test_intent.py`，运行 `.venv/bin/python -m unittest tests.test_intent -v`。测试同义请求、越权店铺、伪造收件人、附加写操作、非法输出、超时与关闭开关。
- [ ] 新增 `app/intent.py`。固定命令优先，模型仅在授权后给出候选技能、范围和日期。程序白名单校验与重新授权后查原注册表。针对同一条已登记消息原子关联任务，不二次提交原消息。模型不可用时提示固定用法，控制指令照常运行。验 M3-03 至 M3-05。
- [ ] 若新增对比查询，单独创建 `app/skills/compare.py` 与 `tests/test_compare.py`。先验两周 700 → 840 件、增加 140 件、增长 20%，再验缺日、未发布、基数为零。升级数据库约束并独立放行，验 M3-01 和 M3-02。周报查询另验 M1-02，只看已发布内容。

**本轮到阶段 6 即可收尾。** 以后每多开放一个技能，都要重新核对可读来源、群内可见范围、失败提示和旧任务隔离。

