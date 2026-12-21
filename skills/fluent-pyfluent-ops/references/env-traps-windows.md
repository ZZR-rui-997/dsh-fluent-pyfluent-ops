# Windows 环境坑 E1–E13 + 长跑守护 + 清僵尸

> 来源：2026-11-19～11-24 试跑线的真实事故记录
> （内部台账 E1–E12 与 M2 中断恢复记录，教训已并入下文，此处不引用具体路径）。
> 这一页不是"注意事项"，是**已经损失过机时的事故复盘**。每条给出：现象 → 判别 → 修法。

## 一、十三条坑速查

| # | 坑 | 现象 | 修法 |
|---|---|---|---|
| E1 | 并发 Fluent 榨干内存 | free 降到 13.2 GB、commit 93.7/95.2 GB；构建报 `Stream removed ... 10054`、`MemoryError` | 任何时刻只允许一台 Fluent 干重活；每步前查 free，不够就清进程等 60 s |
| E2 | **detached 子进程继承 stdout 管道 → 父进程永久挂住** | 子脚本已打印 BUILD DONE，调度器仍停在 `run()` 里不动 | 子进程 stdout 一律**重定向到文件**：`stdout=fo, stderr=STDOUT, stdin=DEVNULL`，别用 `capture_output/pipe` |
| E3 | GBK 控制台编码 | 打印 γ̇（`\u0307`）抛 `UnicodeEncodeError: 'gbk' codec can't encode character`，被吞成"设置失败"→ rc=1 | 子进程 `env["PYTHONIOENCODING"]="utf-8"`；脚本内 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` |
| E4 | 层数与网格不匹配 | 默认 `--nz 6` 用在 8 层网格上 | 显式给 `--dxy 0.5 --nz 8`，不依赖默认值 |
| E5 | 日志重名 | 脚本自己写 `_mkc10.log`、shell 又 `>` 到同名文件 → `PermissionError` | 脚本内日志名与 shell 重定向名必须不同 |
| E6 | pwsh 重定向编码 | `*>` 产出 UTF-16，读出来是乱码 | `2>&1 \| Out-File -Encoding utf8` |
| E7 | 已绑 UDF 的 case 不能切回内置 H-B | `ValueError: Key 'yield_stress_threshold' is invalid` | 从干净生成的 case 打补丁，别在已绑 UDF 的 case 上换黏度模型 |
| E8 | 僵尸 Fluent 清不掉 | `Stop-Process` / `taskkill` 全 Access denied（提权进程） | WMI `Invoke-CimMethod -MethodName Terminate`（见 §三） |
| E9 | 杀调度器连带杀死正在跑的 Fluent | `10053 Connection aborted`，已跑段作废 | 要停链就在**每例结束**时切断，不要动正在跑的进程树 |
| E10 | **并发启动 Fluent 必崩** | 第二个一起来就 `PermissionError: [Errno 13] Permission denied: 'D:\Ansys\liexi\_start_server.bat'` | `setup_water.py:43-44` 用**固定路径** `os.path.join(WORK, "_start_server.bat")` 写启动 bat ⇒ 所有 Fluent 启动严格串行，诊断脚本也不能并行 |
| E11 | 杀 DSH 后台 job 的进程树会带走 detached 守护进程 | 用 `Start-Process -WindowStyle Hidden` 脱离启动的 watchdog 仍被一并清掉（日志只有两行 START） | 守护进程也别挂在那条 job 树下；把"下一步"写进队列脚本本身（`_MASTER_STOP` 哨兵那套已验证可靠） |
| E12 | **DSH 重启会带走 job 进程树，但 Fluent 变孤儿空转** | 进程列表齐全、任务管理器看着"有人在跑"，实际末帧与 tr 十几分钟不动 | 见 §二 |
| E13 | **bash 里内联 PowerShell，`$_` 被吞 → 静默空输出假阴性**（2026-12-20，账本 e-20261220-004842） | `powershell -Command "…$_.Name…"` 里 `$_` 先被外层 shell 吃掉，PowerShell 报 CommandNotFoundException；若再接 `2>/dev/null` 就变成"无输出"——极易误判成"没有进程/没有问题"，前两次扫描空结果即此坑 | 进程/服务/注册表扫描一律**写成 .ps1 文件走 `-File` 执行**，输出写 UTF-8 文件后再读；禁止在 bash 内联带 `$` 的 PowerShell |

## 二、E12：最会骗人的一种"在跑"

**现象**：cx2510 / fl_mpi2510 进程都在，任务管理器 CPU 有数，但结果不再增长。
**本质**：母进程（`run_sha.py` / `_trial_master.py`）已死，子 Fluent 被托管给系统，
继续占着内存空转，不产出任何帧。所有"看进程在不在"的判断都会误判为正常。

**判别三步（缺一步不算判死）**：

1. `Get-CimInstance Win32_Process` 里**还有没有** `run_sha` 与 `_trial_master`；
2. 末帧 mtime 与 `prod\<tag>_tr.txt` 的 mtime 是否**停在同一分钟**；
3. 采样 10 s 的 `dCPU`：约 **0.1**（而不是几十）且 `dIO = 0` ⇒ 空转。

**修法**：长跑链交给 **schtasks 计划任务**（不在 DSH 的 job 对象里，重启软件不受影响）；
恢复时 `--resume <最后一个好帧>`，且 `--case`、`--resume` 一律写**绝对路径**——
计划任务的工作目录是 `System32`，Fluent 按自己的 cwd 解析相对路径会报
`File ... not found!`。

## 三、清僵尸：只有 WMI 一条路

```powershell
# Stop-Process / taskkill 对提权进程全部 Access denied（本 shell 是 Medium 完整性）
# 白名单（v251 实测）：一个算例 = 1×cx2510.exe + N×fl_mpi2510.exe
$names = @('cx2510.exe','fl_mpi2510.exe','fluent.exe','ansyscl.exe')
$ps = Get-CimInstance Win32_Process | Where-Object { $names -contains $_.Name }
foreach ($q in $ps) {
  Invoke-CimMethod -InputObject $q -MethodName Terminate -ErrorAction SilentlyContinue | Out-Null
}
```

两条硬规矩：

- **`Win32_Process.Name` 自带 `.exe` 后缀**：`-Filter "Name='cx2510.exe'"` 或
  `$names -contains $_.Name`。少了后缀匹配不到，你会以为"没有进程"。
  另一支现成脚本 `_trial_master.py` 写成不带后缀的
  `@('cx2510','fl_mpi2510','cortex')` + `-Filter "Name='$x.exe'"` 靠拼接补后缀，
  两种写法都对，但**别把"不带后缀的进程名"当通用写法**。
- **绝不可杀 `ansyslmd.exe`**：那是 FlexNet 许可证服务，杀掉之后所有 Fluent 起不来。
  白名单只到 `cx2510.exe` / `fl_mpi2510.exe` / `fluent.exe` / `ansyscl.exe`。
- 顺带一条：`cortex` 在老脚本里出现过，但 **v251 没有 `cortex.exe`**
  （实测 `E:\Program Files\ANSYS Inc251\v251` 全树搜不到），留着无害、杀了也不会命中。

现成脚本：`D:\Ansys\liexi\vof\_kill_orphans.ps1`（前后各读 `Win32_OperatingSystem`
打 commit 与 RAM free，逐进程 `Terminate` 并统计 ok/fail；fail 多数是父进程死后
连带退出，不算异常）。

清之前和清之后各读一次 `Win32_OperatingSystem`，把 commit 与 RAM free 打进日志——
这是事后判断"是不是内存耗尽"的唯一证据。每个 cx2510 约占 **1.8 GB** 私有提交，
本项目曾出现 154 个僵尸占 52 GB、commit 98.67/111.16 GB 的局面。

## 四、schtasks 长跑守护（`_c2_supervisor.ps1` 范式）

本机实际存在的计划任务名是 **`grout_C2_supervisor`**
（注意：台账与收件箱里曾写成 `grout_C2_resume`，注册表里查不到那个名字）。
用 `Get-ScheduledTask | Where-Object {$_.TaskName -like '*grout*'}` 核实实际名。

守护脚本的五个设计点，可直接复用：

1. **单例锁**：`Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'run_sha\.py' }`
   有就 `exit 0`。防两个守护互相踩。
2. **断点取自磁盘**：扫 `prod\<tag>_t*.dat.h5` 按 mtime 取最新一帧当 `--resume` 入口，
   不依赖内存状态。
3. **心跳判活**：每分钟查 `prod\<tag>_tr.txt` 的 mtime，**>25 min 视为心跳停** ⇒
   `KillFluent` + `Stop-Process` 子进程 + 下一轮重启。上限写死 8 次，别无限重启。
4. **终结条件看文件**：末帧 `<tag>_t12.0000.dat.h5` 存在就跳出循环并接下一个队列，
   **不看退出码**（退出码正常但帧没写出来一样要重试）。
5. **cmd 引号嵌套**：`Start-Process` 传 `cmd /c` 时用
   `'/c ""' + $py + '" "' + $script + '" ... >> "' + $out + '" 2>&1"'`，
   输出重定向到文件（对应 E2，绝不用管道）。

**为什么不直接 `Start-Process` 起 python**：DSH 关闭/重启会收走整条 job 进程树（E11/E12），
而计划任务在 Windows 服务侧，不受影响。

## 五、编码与日志

- **控制台中文/希腊字母必炸**：GBK 控制台打印 `γ̇` 会抛 `UnicodeEncodeError`，
  而且常常被外层 try 吞成"某步骤失败"，导向完全错误的诊断方向。
  规矩：**长文本一律写 UTF-8 文件再读**，别直接 print；子进程必须带
  `PYTHONIOENCODING=utf-8`。
- pwsh 的 `*>` 产出 UTF-16，读的时候按 UTF-16 解；要可读就用
  `2>&1 | Out-File -Encoding utf8`。
- 日志文件名唯一：脚本内写一个、shell 重定向又写一个同名文件会 `PermissionError`。

## 六、并发与内存

- **一台机器只跑一个 Fluent**。这是 E1 与 E10 的共同结论，没有例外：
  内存撑不住（0.5 mm / 200 万单元的算例本身就要 ~50 GB 提交量），
  而且启动器写固定路径 bat，第二个进程直接崩。
- 开跑前先自检三件：`_trial_master.log` 末尾有没有 `=== MASTER END ===`、
  `Get-ScheduledTask` 里有没有活的任务、`cx2510` 进程数是不是 0。
- 「诊断脚本也要算 Fluent」这件事要当成启动来处理——它同样会踩 E10。

## 七、退出清理

- Fluent 退出会在工作目录留下 `cleanup-fluent-win-<pid>.bat`，可批量清。
- `s.exit()` 只断连接、**不结束进程**；要在脚本收尾结束服务，得自己起
  `cleanup-fluent-win-<pid>.bat` 或走 §三 的 WMI 终止。
- `s.exit()` 可能长时间不返回 ⇒ 生产脚本用守护线程 `join(45)` 后放弃。
- `transcript.stop()` 在部分会话上会挂住（本项目 A8CHK2/A8CHK3 实测卡死，
  "DONE" 永远打不出来）⇒ 一律包 try，不参与成败判定。
