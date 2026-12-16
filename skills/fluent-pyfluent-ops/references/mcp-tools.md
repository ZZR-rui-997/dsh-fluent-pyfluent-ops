# ansys-fluent MCP 用法与边界

## 它是什么

`ansys-fluent-mcp 0.5.0`（Ansys 官方 pip 包，装在 `D:\ansys-mcp\`），
配置在用户级 MCP 配置文件，启动命令：

```
D:\ansys-mcp\.venv\Scripts\ansys-fluent-mcp.exe --transport stdio --log-level INFO
```

它的定位是**交互式探针**：连到一个已经在跑的 Fluent gRPC 会话来查设置、查状态、
跑小段代码。它不负责长算例的编排——建 case 是 `vof_R3.py` / `setup_water.py` 的活，
生产长跑是 `run_sha.py` 的活。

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
python D:/Ansys/liexi/vof/fluent_session.py
#    → 打印存活的 sifile、算例名、ip:port、password

# 2) MCP connect，把上面的 ip/port/password 填进 connect_kwargs
#    backend_kind="pyfluent", allow_remote_host=True, insecure_mode=True

# 3) 连上后先自检身份（endpoint 会返回 null，见缺陷 D2）
#    get_state(paths=["setup.general.operating_conditions"])
#    用操作压力/重力等特征值确认连的是不是目标算例
```

`fluent_session.py --json` 直接输出可粘的 `connect_kwargs`；
`--active` 只输出存活的那个。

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
| D1 | connect 必须手填 ip/port/password，不读 sifile | `--help` 无 sifile 参数 | `fluent_session.py` |
| D2 | 连上后 `endpoint` 与 `candidates` 仍为 null | connect 返回 `"endpoint":null`，`session_status` 也 null | 连上后立刻 get_state 特征值自检 |
| D3 | 没有"列出本机会话"的工具 | 工具清单无此功能 | `fluent_session.py`（默认即列出 sifile 并 TCP 探活；`--active` 只看存活） |
| D4 | 无会话时 `session_status` 只报 connected:false，不提示怎么连 | 实测返回 `capabilities:[]` | skill 里的标准流程 |
| D5 | `run_code` 无只读保护 | schema 无 dry-run | 纪律约束（见上） |
| D6 | `screenshot` 对 `-hidden` 会话不可用 | Fluent 无界面 = 无绘制上下文 | 要图就用脚本读 HDF5 自己画，或另开 GUI 会话 |
| D7 | 会话进程退出后 sifile 残留，文件存在 ≠ 可连 | 5 个 dead sifile | TCP 探活；`fluent_session.py` 已处理 |
| D8 | stdio 启动 MCP 时 env 被**白名单净化**，`AWP_ROOT251` 被剥掉 → connect(launch) 报 `KeyError: 'AWP_ROOT251'` | 环境变量明明在，MCP 子进程里没有 | `StdioServerParameters(..., env={**os.environ})` **全量透传**（2026-11-30 实测，这是 stdio MCP + Windows 本机 Fluent 的通用坑） |
| D9 | `ui_mode="headless"` 不合法 | PyFluent UIMode 枚举只有 `no_gui_or_graphics/no_graphics/no_gui/hidden_gui/gui` | 用 `no_gui_or_graphics` |
| D10 | `run_code` 里 `'setup' is deprecated` | 设置树入口换了 | 一律 `solver.settings....`；初始化在 `solution` 下不在 `setup` 下 |

## launch 模式 + 完整闭环（2026-11-30 实测全通）

`connect` 除 attach 已有会话外还支持 **launch 模式**：`connect_kwargs` 不给 ip/port
改给 launch 参数（`product_version="25.1", precision="double", processor_count=2,
ui_mode="no_gui_or_graphics", case_file_name=...`）→ MCP 自己拉起 Fluent 并读 case。
一条工具就能"启动 + 读 case"，**不依赖外部 fluent_session.py**（那是 attach 模式用的）。

完整闭环六步（设置→写 case→初始化→求解→写 dat→重连自验）全部走 MCP 工具：

1. `connect`（launch 模式，env 全量透传，见 D8）；
2. `run_code`：`s = solver.settings; s.setup.general.operating_conditions.operating_pressure = 0`；
3. `run_code`：`s.file.write_case(file_name=..., overwrite=True)` 落盘；
4. `run_code`：`s.solution.initialization.initialize()`（**在 solution 下**，不在 setup 下）；
5. `run_code`：`rc = s.solution.run_calculation; rc.dual_time_iterate(time_step_count=2)`；
   `s.file.write_case_data(file_name=...)`（⚠ 会再补一层后缀：传 `x.cd.h5` 得
   `x.cd.h5.cas.h5` + `x.cd.h5.dat.h5`，file_name 别自带 `.cas.h5`）；
6. **断开重连复读自验**：`get_state` 复读改过的参数确认真落盘——
   print 出来是 0 ≠ 文件里是 0。

坑：未初始化就 `write_data` 报 `currently inactive`；瞬态推步用
`dual_time_iterate(time_step_count=N)`，稳态用 `iterate(iter_count=N)`；
launch 模式改参数只在内存生效，要落盘必须显式 write_case。

## 为什么保留它而不重写

- 25 个工具已覆盖设置读取、枚举合法值查询、网格质量、会话健康、API 发现；
- 实测能 attach 到正在跑的长算例并正确读出嵌套设置
  （`setup.general.operating_conditions` 一次拿到 gravity / operating_pressure /
  operating_density / reference_pressure_location）；
- 缺的只是"会话发现"，已用 `D:\Ansys\liexi\vof\fluent_session.py`（**105 行**）补齐；
- 重写要自己维护 PyFluent 版本兼容与工具 schema，收益远低于成本。

## 与 PyFluent 脚本的分工

| 场景 | 用哪个 |
|---|---|
| 长算例编排、批量、续算、存帧 | `vof_R3.py`（PyFluent 直连） |
| 查一个正在跑的算例现在什么设置 | MCP `get_state` |
| 查某个字段的合法枚举值 | MCP `get_allowed_values` |
| 搭 case 前的 API 试探 | MCP `find_api` / `describe_path` |
| 出图 | 读 `.dat.h5` 自己画（MCP 截图对 headless 无效） |
