---
name: fluent-pyfluent-ops
description: "用 PyFluent 在本机跑 ANSYS Fluent 算例（尤其 VOF 多相、H-B 非牛顿、UDF 龄期场、粗糙裂隙薄层）的实操规程：启动握手、设置顺序、状态机陷阱、dt 判定、生产长跑与断点续算、Windows 环境坑、结果读取与后处理口径。凡涉及 Fluent/PyFluent 运行、run_sha.py、.cas.h5/.dat.h5、UDS/UDF 编译、schtasks 长跑守护、判『算例停住没有』『两套网格能不能比』『进程是不是空转』、或报 WinError 740 / Stream removed / Insecure gRPC mode / the object is not active，都先读它——即使任务看起来只是读个结果文件或查个报错，也先加载再动手。触发词：跑 Fluent / 开 Fluent / PyFluent / 启动算例 / 跑算例 / VOF / 两相流 / 非牛顿 / UDF / 龄期场 / 断点续算 / 算例停住 / schtasks 长跑 / Fluent 报错 / Fluent 结果 / case.dat / run_sha。"
license: MIT
metadata:
  author: ZZR-rui-997
  tags: [fluent, pyfluent, cfd, vof, ansys, grouting, udf, long-run]
---

# fluent-pyfluent-ops — Fluent / PyFluent 实操规程

> 版本 2026-11-24（v2）。v1 停更于 2026-11-04；此后 11-19～11-24 的试跑线上出现了
> 生产入口重构、UDF 龄期场、预检判据四轮整改、schtasks 长跑守护、E1–E12 十二条环境坑。
> 本版把这些全部并入，并按「原型 / 生产 / 探针」三条路径重新组织。

## 何时加载

出现下列任一情况时先读本 skill，再动手：

- 用 PyFluent 启动、连接、设置或驱动 Fluent 算例；
- 搭 VOF / 多相 / 非牛顿（Herschel-Bulkley）算例，或挂 UDS + 编译 UDF；
- **长跑、断点续算（`--resume`）、分段存帧、判 Courant 与 dt、预算机时**；
- **判「算例是否正常」「是否已停住」「两套网格能不能比」这类口径问题**；
- 读 `.cas.h5` / `.dat.h5` 做后处理；
- 排查 "the object is not active"、"InactiveObjectError"、"WinError 740"、
  `Stream removed`、`Permission denied`、进程杀不掉、任务管理器看着在跑其实空转。

本项目基准算例：`D:/Ansys/liexi/vof/vof_R3.py`（250×50×1.6 mm 粗糙裂隙、浆推水 VOF）。
配套：`D:/Ansys/liexi/setup_water.py`（start_server / connect）、
**网格生成脚本**（如随案例包提供的 `make_fracture_mesh.py`，不一定在 vof 目录下，
`vof_R3.py:91` 的 `MAKE_MESH` 指的就是它）、
`analysis_full.py` / `plot_conclusions.py`（后处理）。

## 三条操作路径，别混

| 场景 | 路径 | 入口 |
|---|---|---|
| 搭新算例、试参数、单次跑到几秒 | **原型脚本** | `vof_R3.py` / `setup_water.py` |
| 生产长跑、续算、批量矩阵、无人值守 | **生产入口 + 计划任务** | `vof/run_sha.py` + `_c2_supervisor.ps1`（schtasks） |
| 查在跑的算例设置、查枚举合法值、API 试探 | **MCP 交互探针** | 已接入 DSH 的 `fluent` MCP（工具前缀 `mcp__fluent__*`，on-demand 加载）。**什么时候读** [mcp-tools.md](references/mcp-tools.md)：要连 MCP、`connect` 报错、或想知道 25 个工具里哪些是只读的 |

**MCP 自动触发（不用用户开口，2027-01-01 接入后生效）**：遇到「查当前设置/查某参数允许值/
找 API 路径/验一小段设置代码」这类交互式小问题，直接按 [mcp-tools.md](references/mcp-tools.md)
调 `mcp__fluent__load_tools` 加载对应工具再查，**不用等用户说「用 MCP」，也不用再临时写
stdio 客户端脚本**。长跑编排、批量矩阵、读 `.dat.h5` 后处理仍走 Python 脚本链。
长算例运行期 MCP 只用只读工具，禁止 `run_code` 写操作；attach 生产会话后必须先查特征值
核对算例身份。

**三条路径不许交叉施工**：原型脚本改的是 case 结构，生产入口只改 dt / 入口压力 /
运行时长；长算例运行期 MCP 只用只读工具，禁止 `run_code` 写操作。

**边界（防误导）**：本 skill 只管 **Fluent（有限体积）** 这条路。Python 伪谱类求解器
（FluidSim 0.9.0，K-Dense 的 fluidsim 技能）是另一条技术路线——周期域、谱方法、
与 Fluent 的网格/UDF/VOF 完全不同路，本课题不用它；真遇到适合伪谱的问题（均匀
周期湍流、理想剪切流）再去装那个 skill，不要混用两套口径。CFD 结果**画图**也不在
本 skill（归 thesis-figure-ops），本 skill 只管"把算例跑对"。

## 铁律（每条都踩过）

1. **输出文件名必须带网格规格后缀**。通用名 `vof_R1.cas.h5` 已被覆盖过两次
   （一次 0.5 mm 正式结果被加密测试覆盖，一次被 0.2 mm 诊断覆盖）。
   用 `out_names(rough, dxy, nz)` 统一生成，帧文件从 dat_path 推导。
2. **改边界类型必须在设 BC 值之前**。`set_zone_type` 会把该 zone 所有 BC 重置
   （gauge 归 0、各相 VF 归 0），顺序反了就白设。
3. **`-hidden` 下没有界面，也没有 autosave**。中间帧只能靠分段
   `dual_time_iterate` + `write_data`；任何"设 autosave 频率"的代码都会 inactive。
4. **不能凭 API 名猜状态**。字段是否 active 取决于模型是否搭完整、重力是否已开。
   每个关键设置都要"写入→回读→（必要时）落盘复核"三连。
   **回读要用 `get_state()` 判，不要 `str(obj)`**——`str()` 出来的是对象 repr，
   恒不等于目标串，会把任何 case 都误判成失败（本项目真踩过）。
5. **dt 不能只按网格尺寸外推**。Courant ∝ dt/dx，网格加密时 dt 往往同时缩小，
   净效应是两个比值的乘积。必须实跑看稳态。
6. **理论估算必须与实测对一次**。差异超过 2 倍先查假设，不要改数字凑结果。
   实例：平行流管模型估 u_bulk=0.0356 m/s，实测 0.26 m/s（差 7.3 倍），
   根因是流管假设各列独立、无横向绕流——是模型不成立，不是算错。
   这类差异要保留原估算并标注"理论下限，绝对值以实测为准"，不能直接删掉。
7. **任何时刻只允许一台 Fluent 干重活**。并发启动必崩
   （`PermissionError: [Errno 13] ... _start_server.bat`，因为启动器写固定路径 bat），
   并发跑还会把内存提交量榨干（`Stream removed ... 10054`、`RuntimeError: ()`）。
   开跑前先看 `_trial_master.log` 末尾、`Get-ScheduledTask`、`cx2510` 进程数。
8. **长跑链绝不挂在 DSH 的后台 job 树下**。DSH 关闭/重启会把整条 job 进程树带走，
   而 Fluent 会**变成孤儿继续占内存空转**（进程列表齐全、dCPU≈0.1、tr 不再写，极具欺骗性）。
   长跑交给 **schtasks 计划任务**；恢复时 `--case` / `--resume` 一律写**绝对路径**
   （计划任务的 cwd 是 System32）。
   **什么时候读 [env-traps-windows.md](references/env-traps-windows.md)**：症状是
   "进程在、却不推进"、"杀了还在"、"日志重名报错"、"控制台乱码/报编码错"、
   "第二个 Fluent 起不来"——即**怀疑环境而非算例**时。
9. **判据本身要自审，别拿"和上一版一致"当证据**。经验判据（阈值、经验带）
   往往带系统性偏置：本项目 B-1 判据用 `mean(φ)·mean(u)/dx` 时对网格层数敏感，
   同一物理状态在 6/10 层上给 0.98/1.14，三个 0.5 mm 算例被误杀（1.693/1.913/1.736）；
   改成**逐单元中位数**后两套网格都是 0.83。判据改过就要写清"哪一版、为什么改、
   旧版会错判成什么"。
   **什么时候读 [run-sha-production.md](references/run-sha-production.md)**：要跑或要改
   `run_sha.py`、要读懂守卫链/预检/B-1 判据、要决定 `--dt-schedule` 或 `--steps-per-chunk`、
   要估机时——即**碰生产入口时**。
10. **UDF 编译会静默失败**。Fluent 只认 `<libudf>\src\` 下的 `.c`，放错目录时
    它会编一个空的 `udf_names.c` 出来，而 `compiled-functions` 照样"成功"返回。
    验证方式只有三条一起看：dll mtime 比源码新 + src 目录里两份 .c 的 hash 一致 +
    回读挂载名精确等于 `grout_mu::<lib>`。
    **什么时候读 [udf-age-transport.md](references/udf-age-transport.md)**：要挂 UDS、
    改 `grout_age.c`、换流变数据、或龄期场的数量级看着不对——即**碰 UDF 或龄期场时**。
11. **长跑链上线前三道自检，一道都不能省**（2026-12-20 两次停摆白丢 10.7 h 固化，
    账本 e-20261220-003041 / e-20261220-051129，均 high）：
    ① **COMMON 参数逐项 diff 最近一次实测通过的链脚本**，不许凭方案文档的命令块重建
    （chain_matrix2.py 照抄 v3.2 §11 漏了 `--preflight-steps 500`，fresh 例预检只跑 200 步，
    入口 α_g=0.845<0.9 触发 B-1 闸门，首例两次重试失败整链停摆）；
    ② **解析器自测：拿上游工具的真实输出样本喂检查函数**，不许凭记忆假设 JSON 结构
    （check_item 把 metrics_verify.py 输出当 list 迭代，实际是 dict 且行在 `rows` 字段，
    AttributeError 被 except 吞掉→算完 2.4 h 的例被误判「缺 t=15 行」再停 2.2 h）；
    ③ **首例盯到过闸门再离开**：链启动后守到第一例过 B-1/预检/复现闸门，别启动即走——
    上面的坑都是首例就炸，守 10 分钟能省 8 小时。
    通用判据：**长跑链的检查函数在上线前必须被真实产物喂过一遍**；「能编译/能 import」
    不算验证。

## 标准流程

启动连接 → 搭 case 顺序 → 生产计算 → 读结果四步的完整命令、bat 模板与存帧细节已原样移至 `references/standard-workflow-detail.md`（启动/连接陷阱另见 `references/api-traps.md` §1，生产长跑见 `references/run-sha-production.md`）。四步骨架：①按指定解释器与 sifile 起会话 ②按状态机顺序设模型/材料/边界与 UDF ③dt 判定与守卫链核验后跑算并监控 marker ④读 `.dat.h5` 按统一口径后处理。

## 开跑前的守卫链（每例必核，缺一类不认）

从 `prod/<tag>_log.txt` 头部逐行确认（**`preflight` 行之前，实测 13–15 行，
行数随算例而变**——13 行是老算例、15 行是 2026-11-22 C8/C9 修复后新跑的算例，
多的是 `case guard: inlet uds value` 与 `inlet uds VERIFIED` 两行；**别归因成
"带 `--inlet-age` 时多一行"**，`--inlet-age 0` 的算例也是 15 行），
全部对上才算这一例有效——这些行是 `run_sha.py` 主动打出来的，
缺任何一类都说明设置没落地。**六类**守卫：

1. `case guard: uds-0 diffusivity = {... 0.0 ...}` —— 扩散项已归零
2. `case guard: ... inlet uds bc = Specified Value` —— 入口龄期 BC 类型对
3. `case guard: uds-0 discretization = second-order-upwind` —— 一阶迎风会给龄期场灌进
   大量数值扩散（**可独立复核的对照实验**：t=0.1 s 同一时窗内一阶拖尾 51 mm、
   二阶 28 mm，只换格式就 −45%；`D_num ≈ uΔx/2 ≈ 1.5e-4 m²/s`，按此在 t=6.2 s
   的扩散长度约 **43 mm**）
4. `viscosity: grout_mu::libudf8` —— 时变黏度真正挂上（**必须精确比，别用子串**：
   `libudf60` 里的 `libudf6` 是公共前缀，子串匹配会把它误过）
5. `inlet total pressure -> <Δp>` —— 入口压差回读一致（差 >1 Pa 就该中止）
6. `hook list after: ('age_tick::libudf8',)` —— 龄期钩子**恰好一条**
   （挂两次会让龄期每步累加两次）

另：`flow-time at start` 必须与预期续算点一致（新算例为 0）——
这是唯一能发现"接错帧"的行。`inlet uds before/after/VERIFIED` 是日志不是断言。
**什么时候读 [run-sha-production.md](references/run-sha-production.md) 的 §4–§6**：
要改预检断言链（§4）、想知道 B-1 判据为什么是这个数（§5）、
要决定 `--dt-schedule` / `--steps-per-chunk` / `--keep-dats` 怎么填（§6）——即
**看见守卫全过、却要判断"这个算例到底能不能信"时**。守卫链本身上面已写完，那份文件是它的深化。

## 坑速查表

**完整坑表（30 行逐条症状→根因→解法）已原样移至 `references/pit-quick-table.md`，遇到具体报错先查该表（并与 `references/api-traps.md`、`references/env-traps-windows.md` 对照）**。高频五条速记：
- WinError 740 / Stream removed / Insecure gRPC mode / object is not active → 先查启动与 sifile 参数，不盲目重连；
- 新算例一律 `-hidden -py -sifile=<path>`，不用交互式启动脚本；
- `set_zone_type` 会重置边界条件，必须先改 zone 类型再写值；
- 本机代理/环境变量干扰：检查 `no_proxy` 与 PyFluent 0.43 参数写法；
- 长跑守护与生产入口走 `run_sha.py` + schtasks，不拿原型脚本替代。

## 现成脚本（`scripts/`，别重写）

| 要做什么 | 用哪个 | 一句话 |
|---|---|---|
| 批量看每帧的 front / lead / L_eq / φ_max / 黏度 | `scripts/summarize-frames.py` | **自动推网格**（1mm/nz6、0.5mm/nz8、nz10 都认），认不出会报错而不是硬猜 |
| 判「停住没有」要看 0.1 mm 量级位移 | `scripts/subgrid-front.py` | **亚格插值**，分辨率约 0.05 mm；索引基只有 1 mm，差 65% |
| 进程杀不掉 / 清僵尸 / 确认内存还回来了 | `scripts/kill-fluent-orphans.ps1` | **先 `-WhatIf` 空跑看清单再真杀**；只有 **WMI Terminate** 有效；**绝不可杀 `ansyslmd.exe`**（脚本有硬拦截） |

**解释器**：读 `.dat.h5` 必须用带 h5py 的 venv 解释器（本机见 AGENTS「数值解释器」条目）
（本机只有这个环境装了 h5py：3.16.0）。用 `D:\ruanjian\Python-3.11.3\python.exe` 会
`ModuleNotFoundError: No module named 'h5py'`——是环境问题，不是脚本坏了。

```powershell
$py = "<带 h5py 的 venv 解释器路径>"
& $py <skill>\scripts\summarize-frames.py D:\Ansys\liexi\vof\prod\G4_dp20k_t9.0000.dat.h5
```

三个脚本都是**当场用真实帧验过**的（对照原脚本逐列一致、与台账数字逐位相同），
验证记录与已知坑（L_eq 量纲差 1000 倍、GBK 控制台、`reshape` 轴序）在
[scripts/README.md](scripts/README.md)。

**什么时候该往这里加脚本**：同一段代码你写了第二遍，就把它收进来。判断标准不是"这代码好不好"，
而是"下个窗口是不是还得重新拼一次"。目前散在 `D:\Ansys\liexi\vof\` 还有几个候选
（`_pp_b.py` 0.5 mm 版、`_c2_supervisor.ps1` 守护、`_mk_gseries.py` 建 base），
等它们被复用第二遍再收。

- **契约自检**（搭新算例前）：`python -B scripts/validate_case_contract.py <契约.json>` —— 离线校验算例必填字段、正数与非 NaN 检查，不启动 Fluent（吸收自 cavoiie/fluent-cfd-skill，MIT）

## 相关文件

| 文件 | 内容 |
|---|---|
| [references/api-traps.md](references/api-traps.md) | 启动握手 / 设置状态机 / Courant 与 dt / 坐标口径逐条证据 |
| [references/run-sha-production.md](references/run-sha-production.md) | **生产入口 run_sha.py**：参数、守卫链、预检、B-1 判据、续算与存帧 |
| [references/udf-age-transport.md](references/udf-age-transport.md) | **UDS 龄期场 + 时变黏度 UDF**：编译装载、龄期守恒、文献参数与红线 |
| absorbed/pyfluent-official/ | **2026-12-02 官方资产吸收**（ansys/pyfluent ★552 MIT，登记表 absorbed-registry.yaml）：官方 cheat_sheet.qmd（API 速查，升级版本时对照更新本 skill 口径）、resilient mode 三例（官方容错/断线恢复标准用法，并入生产路径参照）、parametric_static_mixer（参数化研究口径，DOE 需求时扩展）、field_data 官方实现（后处理口径对表）|
| [references/env-traps-windows.md](references/env-traps-windows.md) | **E1–E12 环境坑**、schtasks 长跑守护、清僵尸、编码与日志 |
| [references/postproc-metrics.md](references/postproc-metrics.md) | **三个停距指标、停住判据、同刻对齐、网格无关性取材** |
| [references/vof-setup-checklist.md](references/vof-setup-checklist.md) | VOF 算例设置与自检清单 |
| [references/result-hdf5.md](references/result-hdf5.md) | 结果文件结构、相索引、常用导出量 |
| [references/audits.md](references/audits.md) | 能抓错的判据、待建的三个审计、理论-实测对照原则 |
| [references/mcp-tools.md](references/mcp-tools.md) | ansys-fluent MCP 的工具分组、只读纪律、实测缺陷 |
| [references/gui-fluent-ops.md](references/gui-fluent-ops.md) | **GUI 直接操作 Fluent**：UAC 提权注入链路（UIPI）、DPI 与坐标表、对话框三坑（autocomplete / CFF 强制 `.h5` / TUI console 拒绝注入）、只做演示不点 Calculate |

## 一句话自检

动手前问四句：**这台机器上还有没有 Fluent 在跑？**（铁律 7）
**这条长跑链会不会被 DSH 重启带走？**（铁律 8）
**我要拿什么当"对了"的证据，这个基准本身核过吗？**（铁律 9）
**skill 说的和盘上事实打架了，我信哪个？**——信盘上事实，然后按「维护本 skill」那节把它改掉。

说"完成 / 通过 / 修好"之前再过一遍 [audits.md](references/audits.md) §七的五步闸门，
以及 §八那张「借口 → 真相」表——**跳任何一步都不叫验证**。

## 维护本 skill 时

修改本 skill 的同步、脱敏与测试纪律已原样移至 `references/skill-maintenance.md`；改动 SKILL.md 或 `references/` 前先读该文件（发布同步走 `skill_sync.py`，脱敏映射见 `skill_sync.config.json` 的 fluent `rename`）。
