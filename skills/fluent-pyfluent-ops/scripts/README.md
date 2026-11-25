# scripts/ — 可直接跑的脚本

这里放**会被反复用到**、不该每次重写的脚本。约定：脚本自带完整文档字符串与踩坑注释，
不需要配合 reference 就能单独读懂；reference 里只讲"什么时候用它、结果怎么读"。

## 用哪个 python（先看这条，否则一上来就 ImportError）

> 下表是作者机器上的实测结论，仅作参考；你自己的环境请按同样方式自测一次。

| 解释器 | 版本 | numpy | h5py | 用途 |
|---|---|---|---|---|
| `<py>`（装了 numpy + h5py 的解释器） | 3.11.3 | 2.4.6 | **3.16.0** | **读写 `.dat.h5` 必须用这个**（唯一有 numpy+h5py 的） |
| `<py-plain>`（只有标准库的解释器） | 3.11.3 | **无** | **无** | 只有 pip/PyYAML/setuptools/uv，**连 numpy 都没有**，只能跑纯标准库脚本 |
| `<py-docx>`（带 python-docx 的解释器） | 3.12.14 | 2.3.5 | **无** | 处理 docx（python-docx）；数值可，读 h5 不行 |

示例环境里只有 `<py>` 装了 h5py。拿错解释器会得到
`ModuleNotFoundError: No module named 'h5py'` —— 这是环境问题，不是脚本坏了。
`<py-plain>` 连 numpy/scipy/matplotlib 都没有
（2026-11-24 实测 `pip list` 只有 pip 22.3.1 / PyYAML 6.0.3 / setuptools 65.5.0 / uv 0.13.7），
别按"数值计算 python"的老印象用它跑本 skill 的任何脚本。

```powershell
$py = "<py>"   # 换成你自己的解释器路径
& $py scripts\summarize-frames.py <case-dir>\<case-name>.0000.dat.h5
```

## 三个脚本

### `summarize-frames.py` — 批量汇总每帧的指标

一次给多个帧，每帧输出一行：`tag t/s front lead L_eq phiM mu_m alpha_in`。

```powershell
& $py scripts\summarize-frames.py <帧1> <帧2> ... [--grid nz,ny,nx] [--b 开度]
```

- **自动推导网格**（1 mm/nz6、0.5 mm/nz8、0.5 mm/nz10 都认），认不出会报错而不是硬猜——
  猜错会静默得到一条 α=0.5 的平线，看着像数据、其实是垃圾。
- 相识别按"入口 20 列平均 VOF > 0.5"认，不按块名硬取 `phase-3`（HDF5 的 phase 编号与
  界面编号差一位）。
- `L_eq` 是**阈值计数口径**，与 Σα 口径差 0.2–0.45%（示例算例），写报告要注明用的是哪个。

### `subgrid-front.py` — 亚格插值前锋（判"停住没有"用这个）

```powershell
& $py scripts\subgrid-front.py <帧1> <帧2> ... [--grid nz,ny,nx] [--no-plot]
```

为什么不能只看上一个脚本：`summarize-frames.py` 的 `front` 是**整数索引基**，
分辨率就是一个单元（1 mm 网格 ⇒ 1 mm）。判停住要看 0.1 mm 量级的位移，索引基不够用。

实例：某算例末 0.6 s（8.4 → 9.0），整数索引基显示"跳了 1 格（+0.5 mm）"，亚格插值实走
**+0.3036 mm ⇒ 平均 0.5061 mm/s**；若只取末 0.2 s（8.8 → 9.0）单区间则是 0.0882 mm / 0.4412 mm/s。
索引基把 0.3036 显示成 0.5，**差 65%**——这就是"停住判据不能用整数索引"的由来。
（两个数都真，但别把 0.4412 当成 0.6 s 的平均率。以上为示例算例实测值，量级参考。）

速度按**帧间 flow-time 差**算，不假设"帧间隔一定是 0.1 s"——续算/改 dt 之后这个假设会静默错。

### `kill-fluent-orphans.ps1` — 清僵尸进程

```powershell
# 1) 先空跑：只列清单，一个都不杀（-WhatIf 是 PowerShell 的 CommonParameter，脚本自己实现）
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\kill-fluent-orphans.ps1 -WhatIf
# 2) 确认清单上没有该活的算例，再真杀
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\kill-fluent-orphans.ps1
```

- `-WhatIf` 只打印 `[would kill] pid=… name=… ws=… MB` + 命令行，`exit 0`，**不做任何终止动作**。
  真杀时才走 WMI Terminate。**养成先空跑的习惯**，这个脚本分不清"僵尸"和"正在算的那个"。
- `Stop-Process` / `taskkill` 对这些提权进程一律 Access denied，**只有 WMI Terminate 有效**。
- 进程名**必须带 `.exe`**（`Win32_Process.Name` 本来带后缀），写成 `'cx2510'` 匹配不到，
  而且会静默返回 0 个——看着像"已经清干净了"。
- **绝不可杀 `ansyslmd.exe`**（FlexNet 许可证服务）。脚本里有硬拦截：白名单里一旦出现
  `ansyslmd.exe` / `lmgrd.exe` / `flexnet` / `ansysli_server.exe` 就直接 `throw` 中止，
  宁可跑不起来也不赌。`ansyscl.exe` 是 Fluent 附属进程，杀掉无害，两者别混。
- 前后各打一次 commit / 可用内存，用来确认"清僵尸真的把内存还回来了"——
  只看进程数下降不够，僵尸的私有 commit 要等父进程死后才释放。

**这个脚本会真的杀进程，别在有算例跑的时候直接跑**。只想查语法用：

```powershell
$e=$null;$t=$null
[System.Management.Automation.Language.Parser]::ParseFile($f,[ref]$t,[ref]$e)
```

⚠ **写 .ps1 必须存成 UTF-8 with BOM**：PowerShell 5.1 读无 BOM 的 .ps1 会按 GBK(ANSI) 解，
中文注释直接变成 `ParserError: Unexpected token / The string is missing the terminator`，
报错里中文还是乱码（`鈥斺€?鐢ㄦ潵...`），看起来像脚本本身写错了、其实是编码。补 BOM 字节即可：

```powershell
$p="...\kill-fluent-orphans.ps1"
$b=[System.IO.File]::ReadAllBytes($p)
[System.IO.File]::WriteAllBytes($p, ([byte[]](0xEF,0xBB,0xBF)) + $b)
```

（这也是"只做语法解析 PASS"没暴露问题的原因：`Parser::ParseFile` 与真正启动脚本走的
编码判断不是同一条路。）

## 验证记录（示例环境，2026-11-24 当场实测）

| 脚本 | 怎么验的 | 结果 |
|---|---|---|
| `summarize-frames.py` | 1 mm/nz6（`caseI`）三帧，与原脚本 `<old-postproc>.py` 逐列对照 | front 248/249/249、lead 271/271/271、**L_eq 244.1/244.2/244.2 完全一致** |
| `summarize-frames.py` | 0.5 mm/nz8（`caseK`）与 nz10（另一算例）自动推网格 | nz8 front 391.5/391.5/392.0、L_eq 397.2/397.3/397.4；nz10 front 390.0/390.5、L_eq 385.0/385.1（与运行记录的 390.5 / 385.07 一致） |
| `subgrid-front.py` | 示例算例 t=8.8→9.0 | **390.7006 → 390.7888 mm**，与运行记录记载的单元中心基 390.7888 **逐位相同**；Δ=0.0882 mm/0.2 s = 0.4412 mm/s |
| `kill-fluent-orphans.ps1` | **四路验证，2026-11-24 当场跑**（另一算例正在跑，没碰它） | ①`-WhatIf` 空跑：列出 16 个进程（1 cx2510 + 12 fl_mpi2510 + 2 fluent.exe + 1 ansyscl），**一个没杀**，EXIT=0 ②WMI 通路自证：对一个 sacrificial `powershell -Command Start-Sleep 300` 调 `Invoke-CimMethod -MethodName Terminate` ⇒ `ReturnValue=0`、进程消失（证明这条才是能杀提权进程的路，`Stop-Process` 对提权进程 Access denied）③真杀分支：把白名单换成 `ping.exe` 起 3 个靶子跑非 WhatIf 路径 ⇒ `terminated ok=3 fail=0 remaining: 0`，靶子全灭 ④硬拦截：白名单混入 `ansyslmd.exe` ⇒ 当场 `throw` 中止，EXIT=1，未执行任何终止。跑完 `ping.exe` 残留 0、Fluent 16 个进程完好 |

## 已知的坑（改脚本时别踩回去）

1. **L_eq 量纲**：除数两个因子都要换成 mm。原式是 `/(b*1e3*50.0)`，其中 50.0 是**毫米**宽
   度。写成 `WIDTH`（0.05 m）会差 1000 倍——第一版就写错过，靠与原脚本对照才发现。
2. **`decode('latin-1')`**：HDF5 的 `settings/Data Variables` 是固定长度字符串，
   按 utf-8 解会抛异常。
3. **E3 GBK 控制台**：打印中文或箭头（⇒ / → / γ̇）会抛 `UnicodeEncodeError`，
   被上游 try 吞掉后看起来像"脚本自己崩了"。两个 py 脚本入口都 reconfigure 成 utf-8。
4. **`reshape(nz, ny, nx)`**：Fluent HDF5 里**单元 x 最快**。顺序写反会得到假剖面。
5. **.ps1 的 BOM**：无 BOM 的 UTF-8 脚本在 PowerShell 5.1 下按 GBK 解析，中文注释直接
   `ParserError`，而 `Parser::ParseFile` 那条路径却报 PASS —— 两道门不一致，别只信静态解析（见上一节）。
6. **`-WhatIf` 千万别写成 `param([switch]$WhatIf)` 就以为完事**：PowerShell 的 CommonParameter
   机制不会自动跳过你的函数体，脚本里必须自己 `if ($WhatIf) { ...; exit 0 }` 提前返回。
