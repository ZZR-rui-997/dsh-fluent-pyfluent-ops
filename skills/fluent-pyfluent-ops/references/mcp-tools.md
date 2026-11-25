# ansys-fluent MCP 用法与边界

> 以下数值来自作者一次具体算例（Fluent v251 / Windows），仅作量级参考，你的算例会不同。
> 占位符：`<mcp-dir>` 该 MCP 服务的安装目录、`<mcp-config>.json` MCP 客户端配置文件、
> `<session-probe>.py` 自写的会话发现脚本、`<proto-script>.py` 建 case 的原型脚本、
> `<prod-script>.py` 生产入口脚本。

## 它是什么

`ansys-fluent-mcp 0.5.0`（Ansys 官方 pip 包，装在 `<mcp-dir>`，占位符指该 MCP 服务的独立安装目录），
在 MCP 客户端的配置文件（`<mcp-config>.json`）里登记，启动命令：

```
<mcp-dir>\.venv\Scripts\ansys-fluent-mcp.exe --transport stdio --log-level INFO
```

它的定位是**交互式探针**：连到一个已经在跑的 Fluent gRPC 会话来查设置、查状态、
跑小段代码。它不负责长算例的编排——建 case 是 `<proto-script>.py` 的活，
生产长跑是 `<prod-script>.py` 的活。

`--help` 只支持 `--transport/--host/--port/--backend/--log-level`，
**没有 sifile 参数**，不能自动发现会话。

## 工具分组（25 个）

| 组 | 工具 | 用途 |
|---|---|---|
| 会话 | `session_status` `connect` `disconnect` `get_active_status` | 连接管理 |
| 只读查询 | `get_state` `list_fields` `list_named_objects` `find_named_object` `select_named_objects` `describe_path` `describe_named_object_template` `get_allowed_values` | 查设置、查枚举合法值 |
| 诊断 | `solver_status` `mesh_quality` `summarize_setup` `simulation_report` `compare_files` `probe_path` | 健康检查 |
| 写入 | `run_code` `validate_code` | 执行 Python（**能改模型**） |
| 图形 | `screenshot` | 截图（**仅 GUI 会话**） |
| 帮助 | `get_help` `find_api` `get_targeted_context` `manage_fluent` | API 发现 |

## 标准连接流程

```bash
# 1) 找会话（MCP 自己不会找）
python <session-probe>.py
#    → 打印存活的 sifile、算例名、ip:port、password

# 2) MCP connect，把上面的 ip/port/password 填进 connect_kwargs
#    backend_kind="pyfluent", allow_remote_host=True, insecure_mode=True

# 3) 连上后先自检身份（endpoint 会返回 null，见缺陷 D2）
#    get_state(paths=["setup.general.operating_conditions"])
#    用操作压力/重力等特征值确认连的是不是目标算例
```

`<session-probe>.py` 是自写的会话发现脚本（只用标准库）：不带参列出 sifile 并 TCP 探活，
`--json` 直接输出可粘的 `connect_kwargs`，`--active` 只输出存活的那个。

## 纪律：长算例运行期间只读

`run_code` 能改模型。一个正在跑 20 小时的算例，误改设置可能让整轮结果作废。
运行中**只用**：`get_state` / `list_named_objects` / `find_named_object` /
`get_allowed_values` / `solver_status` / `mesh_quality` / `summarize_setup`。
`run_code` 只在两种情况用：① 算例没在跑；② 明确知道只读（如 `print(solver.get_fluent_version())`）。

`get_state` 不传 `paths` 会返回全局摘要，大算例上可能几千行；
**永远显式给 paths**，需要单个命名对象时用 `key` 走快速路径。

## 实测缺陷与绕法

| # | 缺陷 | 证据 | 绕法 |
|---|---|---|---|
| D1 | connect 必须手填 ip/port/password，不读 sifile | `--help` 无 sifile 参数 | `<session-probe>.py` |
| D2 | 连上后 `endpoint` 与 `candidates` 仍为 null | connect 返回 `"endpoint":null`，`session_status` 也 null | 连上后立刻 get_state 特征值自检 |
| D3 | 没有"列出本机会话"的工具 | 工具清单无此功能 | `<session-probe>.py`（默认即列出 sifile 并 TCP 探活；`--active` 只看存活） |
| D4 | 无会话时 `session_status` 只报 connected:false，不提示怎么连 | 实测返回 `capabilities:[]` | skill 里的标准流程 |
| D5 | `run_code` 无只读保护 | schema 无 dry-run | 纪律约束（见上） |
| D6 | `screenshot` 对 `-hidden` 会话不可用 | Fluent 无界面 = 无绘制上下文 | 要图就用脚本读 HDF5 自己画，或另开 GUI 会话 |
| D7 | 会话进程退出后 sifile 残留，文件存在 ≠ 可连 | 实测残留多个 dead sifile | TCP 探活；`<session-probe>.py` 已处理 |

## 为什么保留它而不重写

- 25 个工具已覆盖设置读取、枚举合法值查询、网格质量、会话健康、API 发现；
- 实测能 attach 到正在跑的长算例并正确读出嵌套设置
  （`setup.general.operating_conditions` 一次拿到 gravity / operating_pressure /
  operating_density / reference_pressure_location）；
- 缺的只是"会话发现"，已用一个几十行的 `<session-probe>.py` 补齐；
- 重写要自己维护 PyFluent 版本兼容与工具 schema，收益远低于成本。

## 与 PyFluent 脚本的分工

| 场景 | 用哪个 |
|---|---|
| 长算例编排、批量、续算、存帧 | 自写的 PyFluent 入口脚本（`<prod-script>.py`，直连） |
| 查一个正在跑的算例现在什么设置 | MCP `get_state` |
| 查某个字段的合法枚举值 | MCP `get_allowed_values` |
| 搭 case 前的 API 试探 | MCP `find_api` / `describe_path` |
| 出图 | 读 `.dat.h5` 自己画（MCP 截图对 headless 无效） |