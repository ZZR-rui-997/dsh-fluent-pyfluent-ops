---
name: fluent-pyfluent-ops
description: "用 PyFluent 驱动 ANSYS Fluent 跑 CFD 算例的实操规程（Windows 为主）：启动握手、设置顺序、状态机陷阱、Courant 与 dt 判定、生产长跑与断点续算、VOF/多相/非牛顿与 UDS+UDF、结果读取与后处理口径、以及 E1–E12 十二条环境坑。凡涉及 Fluent/PyFluent 启动或连接、.cas.h5/.dat.h5 读写、UDF 编译装载、schtasks 长跑守护、判断『算例停住没有』『两套网格能不能比』『进程是不是空转』，或报 WinError 740 / Stream removed / Insecure gRPC mode / the object is not active，都先读它——即使任务看起来只是读个结果文件或查个报错，也先加载再动手。"
license: MIT
metadata:
  author: ZZR-rui-997
  version: 1.1.0
  tags: [fluent, pyfluent, cfd, vof, ansys, udf, long-run, windows]
---

# fluent-pyfluent-ops — Fluent / PyFluent 实操规程（公开版）

> 这份文档记录的是**踩过的坑**与**判据的来历**，不是 API 手册。
> 结论都带着"为什么会错"，因为只知道正确写法、不知道失败模式的人，换个算例照样会踩。
>
> 版本 **1.1.0**（2026-12-02）：并入官方 PyFluent 资产吸收（`absorbed/`，见「官方资产吸收」一节）；
> 正文判据与示例未改。

## 两条阅读约定

**1）占位符**——文中的路径与脚本名是占位符，换成你自己的：

| 占位符 | 含义 |
|---|---|
| `<case-dir>` | 算例根目录（case/dat、日志、脚本都在这儿） |
| `<work-dir>` | Fluent 进程的工作目录（sifile、cleanup bat 落在这里） |
| `<py>` | 装了 `numpy` + `h5py` 的 Python 解释器 |
| `<py-plain>` | 只有标准库的 Python（反例，用来解释"为什么报 ModuleNotFoundError"） |
| `<proto-script>.py` | 原型脚本：搭算例、试参数、单次短跑 |
| `<prod-script>.py` | 生产入口：长跑、续算、批量、无人值守 |
| `<start-script>.bat` | 启动 Fluent 的 bat（提权与参数都写在这里） |
| `<viscosity-udf>` / `<age-udf>` | 你自己的 UDF 库名与源文件名 |
| `<libudf>` | 编译产物目录 |
| `<ANSYS_HOME>` / `<mcp-dir>` | ANSYS 安装目录 / MCP 服务安装目录 |
| `<session-probe>.py` / `<mcp-config>.json` | MCP 会话发现脚本 / MCP 客户端配置文件 |
| `<gui-script>.ps1` / `<transcript>.txt` | 提权注入式 GUI 点击脚本 / Fluent 的 transcript 文件名 |

**2）示例数值**——文中出现的秒/步、m/s、Pa、mm、行数等都是**作者一次具体算例（Fluent v251 / Windows）上的实测**，只用来说明**量级与比值**，不是普适常量。你自己的算例会不同，请按同样的方法自测一次再引用。

## 何时加载

出现下列任一情况时先读本 skill，再动手：

- 用 PyFluent 启动、连接、设置或驱动 Fluent 算例；
- 搭 VOF / 多相 / 非牛顿（Herschel-Bulkley）算例，或挂 UDS + 编译 UDF；
- **长跑、断点续算、分段存帧、判 Courant 与 dt、预算机时**；
- **判「算例是否正常」「是否已停住」「两套网格能不能比」这类口径问题**；
- 读 `.cas.h5` / `.dat.h5` 做后处理；
- 排查 `the object is not active`、`InactiveObjectError`、`WinError 740`、
  `Stream removed`、`Permission denied`、进程杀不掉、任务管理器看着在跑其实空转。

## 三条操作路径，别混

| 场景 | 路径 | 入口 |
|---|---|---|
| 搭新算例、试参数、单次跑到几秒 | **原型脚本** | `<proto-script>.py` + 启动/连接脚本 |
| 生产长跑、续算、批量矩阵、无人值守 | **生产入口 + 计划任务** | `<prod-script>.py` + schtasks（见 [env-traps-windows.md](references/env-traps-windows.md)） |
| 查在跑的算例设置、查枚举合法值、API 试探 | **MCP 交互探针** | `ansys-fluent-mcp`；工具分组与只读纪律见 [mcp-tools.md](references/mcp-tools.md) |

**三条路径不许交叉施工**：原型脚本改 case 结构，生产入口只改 dt / 入口压力 / 运行时长；
长算例运行期 MCP 只用只读工具，禁止 `run_code` 这类写操作。

**边界（防误导）**：本 skill 只管 **Fluent（有限体积）** 这条路。Python 伪谱类求解器
（如 fluidsim）是另一条技术路线——周期域、谱方法，与 Fluent 的网格/UDF/VOF 完全不同路；
真遇到适合伪谱的问题（均匀周期湍流、理想剪切流）再去装对应工具，不要混用两套口径。
CFD 结果**画图**也不在本 skill：本 skill 只管"把算例跑对"。

## 铁律（每条都踩过）

1. **输出文件名必须带网格规格后缀**。通用名 `<case>.cas.h5` 会被自己后来的一次次试跑覆盖
   （真实事故：正式结果被加密测试覆盖、被诊断算例覆盖）。
   用 `out_names(geom, dxy, nz)` 统一生成，帧文件从 dat_path 推导。
2. **改边界类型必须在设 BC 值之前**。`set_zone_type` 会把该 zone 所有 BC 重置
   （gauge 归 0、各相 VF 归 0），顺序反了就白设。
3. **`-hidden` 下没有界面，也没有 autosave**。中间帧只能靠分段
   `dual_time_iterate` + `write_data`；任何"设 autosave 频率"的代码都会 inactive。
4. **不能凭 API 名猜状态**。字段是否 active 取决于模型是否搭完整、重力是否已开。
   每个关键设置都要"写入→回读→（必要时）落盘复核"三连。
   **回读要用 `get_state()` 判，不要 `str(obj)`**——`str()` 出来的是对象 repr，
   恒不等于目标串，会把任何 case 都误判成失败（真踩过）。
5. **dt 不能只按网格尺寸外推**。Courant ∝ dt/dx，网格加密时 dt 往往同时缩小，
   净效应是两个比值的乘积。必须实跑看稳态。
6. **理论估算必须与实测对一次**。差异超过 2 倍先查假设，不要改数字凑结果。
   示例：平行流管模型估 `u_bulk ≈ 0.036 m/s`，实测 ≈ 0.26 m/s（差 7 倍），
   根因是流管假设各列独立、无横向绕流——是模型不成立，不是算错。
   这类差异要保留原估算并标注"理论下限，绝对值以实测为准"，不能直接删掉。
7. **任何时刻只允许一台 Fluent 干重活**。并发启动必崩
   （`PermissionError: [Errno 13] ... <start-script>.bat`，因为启动器写固定路径 bat），
   并发跑还会把内存提交量榨干（`Stream removed ... 10054`、`RuntimeError: ()`）。
   开跑前先看主日志末尾、`Get-ScheduledTask`、`cx<version>` 进程数。
8. **长跑链绝不挂在 AI 编码代理的后台任务树下**。代理关闭/重启会把整条 job 进程树带走，
   而 Fluent 会**变成孤儿继续占内存空转**（进程列表齐全、dCPU≈0.1、transcript 不再写，极具欺骗性）。
   长跑交给 **schtasks 计划任务**；恢复时 `--case` / `--resume` 一律写**绝对路径**
   （计划任务的 cwd 是 System32）。
   症状是"进程在、却不推进"、"杀了还在"、"日志重名报错"、"控制台乱码/报编码错"、
   "第二个 Fluent 起不来"——即**怀疑环境而非算例**时，读 [env-traps-windows.md](references/env-traps-windows.md)。
9. **判据本身要自审，别拿"和上一版一致"当证据**。经验判据（阈值、经验带）
   往往带系统性偏置：示例里某"推进是否合格"的判据用 `mean(φ)·mean(u)/dx` 时对网格层数敏感，
   同一物理状态在 6/10 层上给出 0.98/1.14，三个 0.5 mm 算例被误杀（1.693/1.913/1.736）；
   改成**逐单元中位数**后两套网格都是 0.83。判据改过就要写清"哪一版、为什么改、
   旧版会错判成什么"。
   生产入口的守卫链、预检、判据与排产（`--dt-schedule` / `--steps-per-chunk` /
   `--keep-dats` 怎么填）见 [run-sha-production.md](references/run-sha-production.md)。
10. **UDF 编译会静默失败**。Fluent 只认 `<libudf>\src\` 下的 `.c`，放错目录时
    它会编一个空的 `udf_names.c` 出来，而 `compiled-functions` 照样"成功"返回。
    验证方式只有三条一起看：dll mtime 比源码新 + src 目录里两份 .c 的 hash 一致 +
    回读挂载名精确等于 `<viscosity-udf>::<lib>`。
    挂 UDS、改龄期/输运类 UDF、换流变数据、龄期场数量级看着不对时，读
    [udf-age-transport.md](references/udf-age-transport.md)。

## 标准流程

### 1. 启动与连接

```python
# fluent.exe 的 manifest 要求提权，直接 CreateProcess 报 WinError 740
# → 写 bat，用 cmd /c 启动；-hidden + -py + sifile 是无界面握手的唯一可靠组合
bat = ...  # <start-script>.bat: fluent.exe 3ddp -t12 -hidden -py -sifile=<sifile> -nm
proc = subprocess.Popen(["cmd", "/c", bat], cwd=<work-dir>)
# 轮询 sifile，出现两段文本即就绪：<ip:port> <password>
```

- **连接参数随 PyFluent 版本变**：0.43.0 起对**本机**地址传
  `allow_remote_host=True, insecure_mode=True` 会直接抛
  `Insecure gRPC mode is not allowed when connecting to localhost`
  （它把内网 IP 也判成本机）。0.43 在 Windows 本地走 `wnua` 传输，
  **正确做法是先走默认本地连接，失败再退回旧写法**。
- 连接地址是内网 IP + 动态端口，不是 localhost。
- 代理必须绕开，否则 gRPC 会把本地连接送代理：
  `os.environ["no_proxy"] = "localhost,127.0.0.1,::1,<fluent_ip>"`，
  并 pop 掉 `http_proxy/https_proxy/HTTP_PROXY/HTTPS_PROXY`。
- `s.exit()` **不会结束 Fluent 进程**，只是断开；同一服务可复用来跑多个 case。
  `s.exit()` 还可能**长时间不返回**——生产脚本里要放守护线程 `join(45)`，
  超时放弃，别让收尾卡住整个 EXIT 0。
- Fluent 退出会在工作目录留下 `cleanup-fluent-win-<pid>.bat`，可批量清。

### 2. 搭 case 的顺序

```
读网格 → 时间/湍流/多相模型 → 材料 → 相 → 相间作用 → 操作条件
→ 边界条件（先类型后数值）→ 求解方法/松弛 → 报告定义
→ 初始化 → patch → autosave(soft) → operating density(若开重力)
→ 写 case/data
```

`operating density` **必须放在最后**：模型没搭完整时 `value` 报 not active。

**生产入口的顺序另有一套**（与搭 case 不同，别混）：读 case → 装载 `<libudf>` →
挂黏度 UDF → **读 dat** → 设 dt → 挂龄期钩子 → 预检 → 分段跑。三条硬约束：

- **不读 dat 直接跑会 SIGSEGV**（未初始化场）；
- **dt 会被 dat 里的值覆盖，所以必须在 `read_data` 之后再设 dt**；
- **跨 case 读 dat 会带入旧网格/旧 UDS 场**，是最难发现的污染源——读 dat 后必须核对
  `settings/Case File` 与当前 case 名一致，不一致就中止。

### 3. 计算

- 一次跑完：`dual_time_iterate(time_step_count=N, max_iter_per_step=M)`。
- 要中间帧：把 N 切成 nseg 段，每段跑完 `write_data`——**`-hidden` 下 autosave 恒不生效**
  （铁律 3），分段存帧是唯一办法。生产入口用 `--steps-per-chunk` 这类开关实现，
  排产与四段步耗时的估法见 [run-sha-production.md](references/run-sha-production.md)。
  **生产跑一律带 `--keep-dats 0` 存全程帧**（2026-11-30 拍板的硬纪律，只存不算——
  动画/云图需要时再用渲染脚本出 x-z/y-z 两剖面 GIF；默认 4 会删光历史帧，
  已有两批共五个算例因此只剩尾段 1-2 帧，间隔两周二次复发）。
- **分段跑要在每块开始前按剩余时间夹紧步数**：
  `steps = min(steps_per_chunk, round(remaining_time / cur_dt))`。
  无条件跑满一块、只在块尾查目标，会让短目标严重超跑（示例：0.02 s 目标跑到 0.25 s）。
- 判收敛看四件事，不要只看残差：Courant 稳态、连续性残差、reversed flow 递减、
  出口次相体积分数（穿出前恒 0）。

### 4. 读结果

- 把 `.dat.h5` 里的场取出来：见 [result-hdf5.md](references/result-hdf5.md)——
  HDF5 索引与相的对应关系（`phase-1` 是 mixture，与界面编号差一位，最容易搞错）、
  `flow-time` 的存法、场变量路径，以及读数据的判活自检。
- 报"跑出去多远"：见 [postproc-metrics.md](references/postproc-metrics.md)——
  停距指标的定义与互换、停住判据（连续 ≥3 帧亚格前锋变化 < 0.1 mm/帧，索引基 1 mm
  量不出来）、跨网格比较的取材规矩与措辞红线。
  **先读它再写数字，别自己发明口径。**

## 开跑前的守卫链（以带 UDS 龄期场的算例为例）

生产入口应在进入主循环之前，把"设置到底有没有落地"逐条打印成断言（示例里是
`preflight` 行之前的一批 `case guard:` 行，**实测 13–15 行，行数随算例而变**——
老算例 13 行、修复后新跑的算例 15 行，多的是 `case guard: inlet uds value` 与
`inlet uds VERIFIED` 两行。**别把它归因成"带 `--inlet-age` 时多一行"**：实测
`--inlet-age 0` 的算例也是 15 行，那两行在 `if not a.no_uds:` 块里，与 `inlet_age`
取值无关）。做法比内容重要：**每类设置一条守卫，缺任何一类都不认这一例有效**。

1. `case guard: uds-0 diffusivity = {... 0.0 ...}` —— 扩散项已归零
2. `case guard: ... inlet uds bc = Specified Value` —— 入口龄期 BC 类型对
3. `case guard: uds-0 discretization = second-order-upwind` —— 一阶迎风会给龄期场灌进
   大量数值扩散（**可独立复核的对照实验**：t=0.1 s 同一时窗内一阶拖尾 51 mm、
   二阶 28 mm，只换格式就 −45%；按 `D_num ≈ uΔx/2 ≈ 1.5e-4 m²/s` 折算，t=6.2 s
   的扩散长度约 **43 mm**。这个数曾把 t 当 1 s 算成 17 mm、又两次套错 √ 系数，
   见 [audits.md](references/audits.md) §7.3 案例 2）
4. `viscosity: <viscosity-udf>::<lib>` —— 时变黏度真正挂上（**必须精确比，别用子串**：
   `<libudf>6` 里的 `<libudf>` 是公共前缀，子串匹配会把它误过）
5. `inlet total pressure -> <Δp>` —— 入口压差回读一致（差 >1 Pa 就该中止）
6. `hook list after: ('<<age-udf>>::<lib>',)` —— 龄期钩子**恰好一条**
   （挂两次会让龄期每步累加两次）

另：`flow-time at start` 必须与预期续算点一致（新算例为 0）——这是唯一能发现"接错帧"的行；
`inlet uds before/after/VERIFIED` 是**日志行不是断言**，别把它们当守卫计数。

**没有 UDS/UDF 的算例**：第 1–3、6 类可以没有，但第 4–5 类（物性挂载、入口压差回读）
仍然必须有——它们防的是"设置看起来设了、其实没生效"这一类最贵的错。

## 坑速查表

| 现象 | 原因 | 做法 |
|---|---|---|
| `WinError 740` | fluent.exe 要提权 | 写 bat + `cmd /c` |
| sifile 一直不出现 | 少了 `-hidden` | 必须 `-hidden -py -sifile=` |
| `Insecure gRPC mode ... localhost` | PyFluent ≥0.43 对本机地址拒绝该参数组合 | 先走默认本地连接，失败再退回 |
| 连不上 / 超时但进程正常 | gRPC 走了 http_proxy | 设 `no_proxy` + pop proxy 变量 |
| `the object is not active`（auto-save） | `-hidden` 下 autosave 恒 inactive | 改分段存帧；resume 里用 soft 不用 step |
| `operating_density` 全字段 inactive | 重力未开 | 先开 gravity，再设 |
| `operating_density.value` inactive | 模型未搭完整 | 挪到 build 末尾 |
| `operating_density` 落盘仍 1.225 | 默认 `minimum-phase-averaged` | `method='user-input'` 再写 value |
| `od.enable` 永远 inactive | user-input 模式下该字段不适用 | 不设，只设 method+value |
| 改完 BC 值全变 0 | `set_zone_type` 重置 | 类型改动放最前 |
| 入口 UDS 设了但值仍是 0 | `uds["User Scalar 0"].value = X` 抛 AttributeError 被吞掉 | 整体赋值 `uds["User Scalar 0"] = {"option":"value","value":X}` |
| `put_num` 报"写不进常数" | 目标是 Real 不是 Group | `setattr(obj, "value", x)` |
| 编译"成功"但黏度没变 | .c 不在 `<libudf>\src\`，编出空 dll | dll mtime + src hash + 回读挂载名三连 |
| 只读 dat 就跑 → SIGSEGV | 未初始化场 | 先 `read_data` 再跑 |
| 设的 dt 被改回去 | dat 里的 dt 覆盖了 | `read_data` **之后**再设 dt |
| Courant 200 步才 0.08 就以为安全 | 启动瞬态未结束 | 跑到 500 步看是否趋稳 |
| 单步耗时比预估长 50% 以上 | 起步段最贵（示例 0.5 mm 起步 5.7–9.2 s/步），随流场趋稳 + dt 放大降到 1.1–1.3 s/步；拿全程平均当稳态会低估 2.8–3.7 倍 | 按四段估（Q1 起步 / Q2 / Q3 / Q4 末段），别只写起步+末段两段——中段 Q2 3.7–6.8、Q3 1.6–2.7 s/步，省掉这两段照样低估（见 [api-traps.md](references/api-traps.md) §3.4） |
| 跑着跑着 `Stream removed ... 10054` | 内存提交量耗尽（僵尸进程吃 commit） | 清僵尸后用 `--resume` 续，别重启整例 |
| 第二个 Fluent 起不来 | 启动器写固定路径 bat | 严格串行；诊断脚本也不许并行 |
| 进程杀不掉（Access denied） | 提权进程，`Stop-Process`/`taskkill` 无效 | 只有 WMI `Invoke-CimMethod ... Terminate` 有效 |
| 任务管理器看着在跑、实际不动 | 后台 job 树被收走，Fluent 变孤儿 | 判别三步 + 改 schtasks 托管（[env-traps-windows.md](references/env-traps-windows.md) E12） |
| 后处理图与 Fluent 坐标差一个板长 | 图用入口为 0，Fluent 原点在中心 | 记换算或加 `--origin corner` |
| 打开 Fluent 看到的是平面不是薄条 | 默认相机沿 −z 看 | 旋转视图；不是几何错 |
| 理论估算与实测差几倍 | 假设不成立（流管忽略横向绕流等） | 标"理论下限"，绝对值以实测为准 |
| 想开自适应时间步，`cfl_based_adaptive_time_stepping` 全 inactive | 多相 VOF 下该开关挂在别处 | `transient_controls.type = "Adaptive"` 后再用；Courant 数读 `mp_specific_time_stepping.global_courant_number`（solver 级，不是 parameters） |
| 续算传 `<base>.cas.h5` 报 dat 来源不匹配 / 拒读 | dat 与 case 骨架对不上（网格/UDF 挂载变了） | 续算一律用**本算例自己产出的** `.cas.h5 + .dat.h5` 成对帧；外来 dat 需显式放行开关（`--allow-foreign-data`），且先核对网格不变 |
| PyFluent 连不上、要在 Fluent 界面上确认/演示操作 | Fluent 主进程提权（High integrity）运行，Medium 完整性进程的 UI 注入被 **UIPI 静默丢弃**——不报错、不生效、截图都没变化 | 走 UAC 提权 PowerShell 物理点击 + 截图比对 sha256；只做只读/演示，**不点 Calculate**（[gui-fluent-ops.md](references/gui-fluent-ops.md)） |

上表每条现象的完整证据（现象→根因→正确写法→证据四段），以及本表没列的长尾陷阱见
[references/api-traps.md](references/api-traps.md)——**它按 §1–§7 分段，只读你卡住的那节**。

## 现成脚本（`scripts/`，别重写）

| 要做什么 | 用哪个 | 一句话 |
|---|---|---|
| 批量看每帧的 front / lead / L_eq / φ_max / 黏度 | `scripts/summarize-frames.py` | **自动推网格**（1 mm/nz6、0.5 mm/nz8、nz10 都认），认不出会报错而不是硬猜 |
| 判「停住没有」要看 0.1 mm 量级位移 | `scripts/subgrid-front.py` | **亚格插值**，分辨率约 0.05 mm；索引基只有 1 mm，差 65% |
| 进程杀不掉 / 清僵尸 / 确认内存还回来了 | `scripts/kill-fluent-orphans.ps1` | **先 `-WhatIf` 空跑看清单再真杀**；只有 **WMI Terminate** 有效；**绝不可杀 `ansyslmd.exe`**（脚本有硬拦截） |

**解释器**：读 `.dat.h5` 必须用 **装了 `h5py` 的那个解释器**（`<py>`）。
用只有标准库的 `<py-plain>` 会 `ModuleNotFoundError: No module named 'h5py'`——
是环境问题，不是脚本坏了。三个解释器的对照见 [scripts/README.md](scripts/README.md)。

```powershell
$py = "<py>"
& $py <skill>\scripts\summarize-frames.py <case-dir>\prod\<case-name>_t9.0000.dat.h5
```

三个脚本都是**当场用真实帧验过**的（对照原脚本逐列一致），
验证记录与已知坑（L_eq 量纲差 1000 倍、GBK 控制台、`reshape` 轴序）在
[scripts/README.md](scripts/README.md)。

**什么时候该往这里加脚本**：同一段代码你写了第二遍，就把它收进来。判断标准不是"这代码好不好"，
而是"下个窗口是不是还得重新拼一次"。

## 官方资产吸收（`absorbed/`，MIT 原文，一个字节不改）

`absorbed/` 下是从 **`ansys/pyfluent`**（GitHub，MIT）取回的一份**原文快照**：
不是转述、不是改写，是能直接打开运行的官方实现。每条吸收的来源仓库、许可证、
文件清单与用途登记在 [absorbed-registry.yaml](absorbed-registry.yaml)——**以后每吸收一次必须追加一行**，
否则不算完成。改本 skill 自己的判据时，别去动 `absorbed/`（连 LICENSE 都保持原样）。

| 资产 | 位置 | 什么时候用 |
|---|---|---|
| 官方 cheat sheet（`.qmd` 源） | `absorbed/pyfluent-official/doc/source/cheatsheet/cheat_sheet.qmd` | 升级 PyFluent 版本时对照 launch / 状态设置 / TUI 速查口径，核对本 skill 的 API 说法有没有过时 |
| resilient mode 三例 | `absorbed/pyfluent-official/examples/00-fluent/`：`demo_resilient_mode.py` / `mixing_elbow_resilient.py` / `modeling_solidification_workflow_resilient.py` | 生产路径要加**断线恢复 / 容错重连**时，先看官方的 try/except + reconnect 标准用法，别自己发明重试语义 |
| 参数化算例 | 同上目录的 `parametric_static_mixer_1.py` | 出现 DOE / 参数扫描需求时的官方组织方式（本 skill 目前没有参数化专章，别硬套生产入口） |
| `field_data` 官方实现 | `absorbed/pyfluent-official/src/ansys/fluent/core/`（`_grpc_services/field_data*.py`、`fields/field_data/__init__.py`、`_grpc_services/batch_ops_service_v0.py`） | 后处理口径对表：官方怎么从 field data 提场、怎么走 gRPC 服务 |

**边界**：这份快照是"参考实现"，不是本 skill 的判据。它和本机实测冲突时，以**本机实测**为准，
再按「维护本 skill 时」的流程改正——别拿官方示例当"这个算例一定跑得通"的证据。

## 相关文件

| 文件 | 内容 |
|---|---|
| [references/api-traps.md](references/api-traps.md) | 启动握手 / 设置状态机 / Courant 与 dt / 坐标口径逐条证据 |
| [references/run-sha-production.md](references/run-sha-production.md) | **生产入口**：参数、守卫链、预检、判据、续算与存帧 |
| [references/udf-age-transport.md](references/udf-age-transport.md) | **UDS 龄期场 + 时变黏度 UDF**：编译装载、龄期守恒、参数与红线 |
| [references/env-traps-windows.md](references/env-traps-windows.md) | **E1–E12 环境坑**、schtasks 长跑守护、清僵尸、编码与日志 |
| [references/postproc-metrics.md](references/postproc-metrics.md) | **停距指标、停住判据、同刻对齐、网格无关性取材** |
| [references/vof-setup-checklist.md](references/vof-setup-checklist.md) | VOF 算例设置与自检清单 |
| [references/result-hdf5.md](references/result-hdf5.md) | 结果文件结构、相索引、常用导出量 |
| [references/audits.md](references/audits.md) | 能抓错的判据、待建的审计、理论-实测对照原则 |
| [references/mcp-tools.md](references/mcp-tools.md) | ansys-fluent MCP 的工具分组、只读纪律、launch 模式与实测缺陷 D1–D10 |
| [references/gui-fluent-ops.md](references/gui-fluent-ops.md) | **GUI 直接操作 Fluent**：UAC 提权注入链路（UIPI）、DPI 与坐标表、对话框三坑（autocomplete / CFF 强制 `.h5` / TUI console 拒绝注入）、只做演示不点 Calculate |
| [absorbed-registry.yaml](absorbed-registry.yaml) | **能力吸收登记表**：每条吸收的来源仓库 / 许可证 / 文件清单 / 用途（新吸收必须追加一行） |
| `absorbed/pyfluent-official/` | 官方 PyFluent 原文快照（MIT，含 LICENSE）：cheat sheet、resilient mode 三例、参数化算例、`field_data` 实现；用法见「官方资产吸收」一节 |

## 一句话自检

动手前问四句：**这台机器上还有没有 Fluent 在跑？**（铁律 7）
**这条长跑链会不会被代理重启带走？**（铁律 8）
**我要拿什么当"对了"的证据，这个基准本身核过吗？**（铁律 9）
**skill 说的和盘上事实打架了，我信哪个？**——信盘上事实，然后按「维护本 skill」那节把它改掉。

说"完成 / 通过 / 修好"之前再过一遍 [audits.md](references/audits.md) 的五步闸门，
以及那张「借口 → 真相」表——**跳任何一步都不叫验证**。

## 维护本 skill 时

**本 skill 的每条铁律、每个数字都可能是错的**——它记的是"到写作时为止验证过什么"，
不是"永远正确"。发现 skill 与盘上事实打架时，**信盘上事实，改 skill**，流程：

1. **谁发现的**：任何人干活时发现说法与实测不符，当场记下（旧说法 / 实测值 / 证据文件:行），
   别在心里"先按错的继续"。
2. **先核再改**：按 [audits.md](references/audits.md) 的五步闸门自己复算一遍——
   **别把"审计说"或"我记得"当成证据**。示例：同一个 43 mm 的数曾错过三轮
   （17 mm 把 t 当 1 s → 套错 √ 系数、数值凑出 43 → 最后确认 √(2Dt) 才对），
   **"数值对上了"不等于"公式对了"**。
3. **改的时候同步三处**：正文数字、坑速查表、有同样数字的 references（grep 一遍旧值，
   残留 0 才算改完）。
4. **改完在原位置留痕**：写清"由什么改成什么、为什么"，让后来的人知道这条判据的历史。
   **别静默覆盖。**
5. **反向也成立**：如果经验判据被新算例证明太松或太严（误杀好帧 / 放过坏帧），
   先改判据适用说明、写明盲区，再动阈值，且必须在真实数据上试过。

- **触发测试集**在 `evals/evals.json`：20 条，10 条该触发 + 10 条难负例。
  改了 description 就重看一遍这些 query 还对不对；尤其别让 description 只剩"是什么"、
  没有"用户会怎么说"。
- **往 `scripts/` 加脚本的判据**：同一段代码你写了第二遍。不是"这代码好不好"。
- 改完任何一处，**别只跑 `git diff`**——按五步闸门当场验一遍，并把结果写进
  `scripts/README.md` 的验证记录表。

## 许可与状态

MIT。这是一份**冻结快照**（写作时 Fluent v251 / Windows）：作者不承诺持续跟进新版本；
发现哪条对新版本不成立，欢迎提 issue / PR，维护者角色对任何人开放。