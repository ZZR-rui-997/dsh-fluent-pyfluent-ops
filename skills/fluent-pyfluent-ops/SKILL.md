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
| 查在跑的算例设置、查枚举合法值、API 试探 | **MCP 交互探针** | `ansys-fluent-mcp`。**什么时候读** [mcp-tools.md](references/mcp-tools.md)：要连 MCP、`connect` 报错、或想知道 25 个工具里哪些是只读的 |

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

### 1. 启动与连接

```python
# fluent.exe 的 manifest 要求提权，直接 CreateProcess 报 WinError 740
# → 写 bat，用 cmd /c 启动；-hidden + -py + sifile 是无界面握手的唯一可靠组合
bat = ...  # fluent.exe 3ddp -t12 -hidden -py -sifile=<sifile> -nm
proc = subprocess.Popen(["cmd", "/c", bat], cwd=WORK)
# 轮询 sifile，出现两段文本即就绪：<ip:port> <password>
```

- **连接参数随 PyFluent 版本变**：0.43.0 起对**本机**地址传
  `allow_remote_host=True, insecure_mode=True` 会直接抛
  `Insecure gRPC mode is not allowed when connecting to localhost`
  （它把内网 IP 也判成本机）。0.43 在 Windows 本地走 `wnua` 传输，
  **正确做法是先走默认本地连接，失败再退回旧写法**。
- 连接地址是内网 IP（如 10.162.29.2）+ 动态端口，不是 localhost。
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

**生产入口的顺序另有一套**（与搭 case 不同，别混）：读 case → 装载 libudf →
挂黏度 UDF → **读 dat** → 设 dt → 挂 `age_tick` 钩子 → 预检 → 分段跑。三条硬约束：

- **不读 dat 直接跑会 SIGSEGV**（未初始化场）；
- **dt 会被 dat 里的值覆盖，所以必须在 `read_data` 之后再设 dt**；
- **跨 case 读 dat 会带入旧网格/旧 UDS 场**，是最难发现的污染源——读 dat 后必须核对
  `settings/Case File` 与当前 case 名一致，不一致就中止。

### 3. 计算

- 一次跑完：`dual_time_iterate(time_step_count=N, max_iter_per_step=M)`。
- 要中间帧：把 N 切成 nseg 段，每段跑完 `write_data`——**`-hidden` 下 autosave 恒不生效**
  （铁律 3），分段存帧是唯一办法。现成做法是 `run_sha.py --steps-per-chunk`。
  **生产跑一律带 `--keep-dats 0` 存全程帧**（2026-11-30 用户拍板，只存不算——
  动画/云图需要时再用 `_anim_xz_yz.py` 渲 x-z/y-z 两剖面 GIF；默认 4 会删光历史帧，
  G7M2 与 F01 系列都因此只剩尾段 1-2 帧，全程序列没了）。
  **什么时候读** [run-sha-production.md](references/run-sha-production.md) §6：要在生产入口上
  改 `--steps-per-chunk` / `--dt-schedule` / `--keep-dats`、或要估算这例要跑多久时
  （那里有实测的四段步耗时表与排产公式）。
  **什么时候读** [env-traps-windows.md](references/env-traps-windows.md)：症状是"进程在、
  transcript 不再写"、"杀了还在"、"日志重名报错"、"第二个 Fluent 起不来"——即怀疑环境时。
- **分段跑要在每块开始前按剩余时间夹紧步数**：
  `steps = min(steps_per_chunk, round(remaining_time / cur_dt))`。
  无条件跑满一块、只在块尾查目标，会让短目标严重超跑（0.02 s 目标跑到 0.25 s）。
- 判收敛看四件事，不要只看残差：Courant 稳态、连续性残差、reversed flow 递减、
  出口次相体积分数（穿出前恒 0）。

### 4. 读结果

**什么时候读** [result-hdf5.md](references/result-hdf5.md)：要把 `.dat.h5` 里的场取出来时——
它给 HDF5 索引与相的对应关系（`phase-1` 是 mixture，与界面编号差一位，最容易搞错）、
`flow-time` 的存法、场变量路径，以及读数据的判活自检。
**什么时候读** [postproc-metrics.md](references/postproc-metrics.md)：要报"跑出去多远"时——
停距三个指标的定义与互换、停住判据（连续 ≥3 帧亚格前锋变化 < 0.1 mm/帧）、
跨网格比较的取材规矩与措辞红线。**先读它再写数字，别自己发明口径。**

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
| 单步耗时比预估长 50% 以上 | 起步段最贵（0.5 mm 实测 5.7–9.2 s/步），随流场趋稳+dt 放大降到 1.1–1.3；拿全程平均当稳态会低估 2.8–3.7 倍 | 按四段估（Q1/Q2/Q3/Q4），别只写起步+末段两段——中段 Q2 3.7/6.8、Q3 1.6/2.7 s/步，省掉这两段照样低估（见 api-traps §3.4） |
| 跑着跑着 `Stream removed ... 10054` | 内存提交量耗尽（僵尸进程吃 commit） | 清僵尸后用 `--resume` 续，别重启整例 |
| 第二个 Fluent 起不来 | 启动器写固定路径 bat | 严格串行；诊断脚本也不许并行 |
| 进程杀不掉（Access denied） | 提权进程，`Stop-Process`/`taskkill` 无效 | 只有 WMI `Invoke-CimMethod ... Terminate` 有效 |
| 任务管理器看着在跑、实际不动 | DSH job 树被收走，Fluent 变孤儿 | 判别三步 + 改 schtasks 托管。**什么时候读**：[env-traps-windows.md](references/env-traps-windows.md) 的 E12 一节——症状是"进程在、transcript 不再写、CPU 采样≈0" |
| 后处理图与 Fluent 坐标差 125 mm | 图用入口为 0，Fluent 原点在中心 | 记换算或加 `--origin corner` |
| 打开 Fluent 看到的是平面不是薄条 | 默认相机沿 −z 看 | 旋转视图；不是几何错 |
| 理论估算与实测差几倍 | 假设不成立（流管忽略横向绕流等） | 标"理论下限"，绝对值以实测为准 |
| 想开自适应时间步，`cfl_based_adaptive_time_stepping` 全 inactive | 多相 VOF 下该开关挂在别处 | `transient_controls.type = "Adaptive"` 后再用；Courant 数读 `mp_specific_time_stepping.global_courant_number`（solver 级，不是 parameters） |
| 续算传 `--case _base_v8.cas.h5` 报 dat 来源不匹配 / 拒读 | dat 与 case 骨架对不上（网格/UDF 挂载变了） | 续算一律用**本算例自己产出的** `.cas.h5 + .dat.h5` 成对帧；外来 dat 需 `--allow-foreign-data` 显式放行，且先核对网格不变 |
| PyFluent 连不上、要在 Fluent 界面上确认/演示操作 | Fluent 主进程提权（High integrity）运行，Medium 完整性进程的 UI 注入被 **UIPI 静默丢弃**——不报错、不生效、截图都没变化 | 走 UAC 提权 PowerShell 物理点击 + 截图比对 sha256；只做只读/演示，**不点 Calculate**（[gui-fluent-ops.md](references/gui-fluent-ops.md)） |
| 续算后前锋曲线断头/行数对不上帧数 | `--resume` 段**不写 traj.txt**（12 月 F01 实测） | 汇总一律从 `prod\<tag>\*.dat.h5` 重算前锋，traj.txt 只当冷启动心跳（run-sha-production.md §10） |
| 续算被"phi_max 物理上不可能"误杀 rc=1 | φ 上界写成 max(t0,age) 是错的；物理上限 = **t0+age**（t=0 注入的浆到 t0 已累积 age+t0） | 以源码 `run_sha.py:184` `(t0+age+t_pf)*1.05` 为准（run-sha-production.md §5.3③） |
| 换流变参数版跑出来的浆液黏度没变/结果作废 | 盘上多 lib 并存（libudf6/8/9），`--lib` 选错名 = 旧黏度跑全程；src 双份只改一份也静默编进旧逻辑 | `_check_lib_fresh` 不许绕过；两份 .c hash + dll mtime 是硬门（udf-age-transport.md §4） |
| stdio 起 MCP 后 connect(launch) 报 `KeyError: 'AWP_ROOT251'` | MCP 子进程 env 被白名单净化，ANSYS 环境变量被剥 | `StdioServerParameters(..., env={**os.environ})` 全量透传（mcp-tools.md D8） |

上表里每条现象的完整证据（现象→根因→正确写法→证据四段）、以及本表没列的长尾陷阱见
[references/api-traps.md](references/api-traps.md)——**它三百多行，按 §1–§7 的选择器只读你卡住的那节**。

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

**本 skill 的每条铁律、每个数字都可能是错的**——它记的是"到 2026-11-24 为止我们验证过什么"，
不是"永远正确"。发现 skill 与盘上事实打架时，**信盘上事实，改 skill**，流程：

1. **谁发现的**：任何窗口、任何 agent 在干活时发现 skill 说法与实测不符，当场记下
   （旧说法 / 实测值 / 证据文件:行），别在心里"先按错的继续"。
2. **先核再改**：按 audits.md §七五步闸门自己复算一遍——**别把"审计说"或"我记得"
   当成证据**（本项目 43 mm 这一个数就错过三轮：17 mm→√(6·Dt) 的 43→√(2·Dt) 的 43）。
3. **改 skill 时同步三处**：正文数字、坑速查表、有同样数字的 references（grep 一遍旧值，
   残留 0 才算改完）；台账里如果有同源错误，一并更正并写更正块。
4. **改完在原位置留痕**：写清"2026-xx-xx 由什么改成什么、为什么"，
   让后来的人知道这条判据的历史而只看得到现状。**别静默覆盖**。
5. **反向也成立**：如果 skill 里的经验判据被新算例证明太松或太严（误杀好帧 / 放过坏帧），
   按 §8.1 的规矩改——先改判据适用说明、写明盲区，再动阈值，且必须在真实数据上试过。

- **触发测试集**在 `evals/evals.json`：20 条，10 条该触发 + 10 条难负例。改了 description
  就重看一遍这些 query 还对不对；尤其别让 description 变成只有"是什么"没有"用户会怎么说"。
- **往 `scripts/` 加脚本的判据**：同一段代码你写了第二遍。不是"这代码好不好"。
- 改完任何一处，**别只跑 `git diff`**——按 §七闸门当场验一遍，并把结果写进
  `scripts/README.md` 的验证记录表。

