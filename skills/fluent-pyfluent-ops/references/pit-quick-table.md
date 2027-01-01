# Fluent 坑速查全表（SKILL.md 坑速查表 30 行原文）

> 来源：自本 skill `SKILL.md` 外移（2027-01-01 J18 渐进披露瘦身，以下原文逐字完整保留，未删减任何判据/命令）。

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
