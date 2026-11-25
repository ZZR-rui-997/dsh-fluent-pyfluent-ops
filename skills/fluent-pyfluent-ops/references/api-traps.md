# PyFluent / Fluent v251 API 陷阱清单

每条格式：**现象 → 根因 → 正确写法 → 证据**。均为本地实测（2026-10/11）。
环境：Fluent 2025 R1（v251）+ **PyFluent 0.43.0**（2026-11-10 升级后连接方式变过，见 §1.3）。

> 以下数值来自作者一次具体算例（Fluent v251 / Windows），仅作量级参考，你的算例会不同。

> 占位符：`<prod-script>.py` = 生产入口脚本；`<proto-script>.py` = 原型脚本；
> `<setup-script>.py` = 启动/设置脚本；`<pp-script>.py` = 后处理脚本；
> `<case-dir>` = 算例根目录；`<prod-dir>` = 生产输出目录；`<mesh-repo>` = 自建网格脚本仓库；
> `<libudf>` = 编译出的 UDF 库目录名；`<internal-ip>` = 本机内网地址。

## 目录

本文件三百多行，**不要整篇读**。按当下卡在哪一节去读对应小节：

| 你现在的处境 | 读哪节 |
|---|---|
| 起不来、连不上、报 `WinError 740` / sifile 不出现 / `Insecure gRPC mode` | §1 启动与握手 |
| 设置"写了不生效""字段 inactive""改完值变 0" | §2 设置阶段的状态机 |
| 判 Courant、定 dt、外推耗时、预算机时 | §3 Courant 与 dt |
| 后处理图与 Fluent 对不上、看到的是平面不是薄条 | §4 后处理口径 |
| 建裂隙网格、`--origin` 该给 center 还是 corner | §5 网格生成 |
| **跑 `<prod-script>.py` 生产入口**报错或结果可疑 | §6 生产阶段才暴露的陷阱（**最常查**） |
| 进程杀不掉、长跑被带走、僵尸清不掉 | §7 长跑与进程管理（详见 [env-traps-windows.md](env-traps-windows.md)） |

## 1. 启动与握手

### 1.1 WinError 740

**现象**：`subprocess.Popen([fluent_exe, ...])` 直接报 740（需要提升权限）。
**根因**：`fluent.exe` 的 manifest 要求 elevated。
**做法**：写一个 bat，内容 `cd /d "<WORK>"` + 完整命令行，再用
`subprocess.Popen(["cmd", "/c", bat], cwd=WORK)`。等价于用户双击 bat。

### 1.2 sifile 不生成 / 连不上

**现象**：等 300 s 也没有 `sifile_*.txt`。
**根因**：少了 `-hidden`。无 `-hidden` 时启动器 fork 子进程后父进程立即返回，
sifile 握手不成立。
**做法**：`fluent.exe 3ddp -t<N> -hidden -py -sifile="<path>" -nm
-command="(set-session-idle-timeout 100000)"`。
sifile 出现两段文本即就绪：`<ip:port>` 和 `<password>`。

### 1.3 连接参数（**PyFluent ≥0.43 已改**）

**2026-11-10 重大变更**：升级到 0.43.0 后，对本机连接传
`allow_remote_host=True, insecure_mode=True` 会直接抛

```
Insecure gRPC mode is not allowed when connecting to localhost
```

`is_localhost()` 把内网 IP（如 `<internal-ip>`）也判成本机。0.43 在 Windows 本地走名为
**`wnua`** 的传输，**默认参数即可**。

⇒ 正确顺序：**先走默认本地连接（什么都不传），失败再退回旧写法**。

```python
from ansys.fluent.core import connect_to_fluent

# 0.43+ 首选：不传 allow_remote_host / insecure_mode
s = connect_to_fluent(ip=ip, port=int(port), password=pwd, start_transcript=False)

# 回退（旧版或用例确实跨机时）
# s = connect_to_fluent(ip=ip, port=int(port), password=pwd,
#                       start_transcript=False,
#                       allow_remote_host=True, insecure_mode=True)
```
- `ip` 取 sifile 里的地址（本机可能显示为内网 IP 如 `<internal-ip>`），不要写 localhost。
- `insecure_mode=True` 在旧版会打 InsecureGrpcWarning，正常。
- **`s.exit()` 不会结束 Fluent 进程**，只断连接；同一服务可复用来跑多个 case。
  且 **`s.exit()` 可能长时间不返回** ⇒ 生产脚本放守护线程 `join(45)` 后放弃，
  别让它卡住收尾（否则算例跑完了却永远打不出 EXIT 0）。
- `transcript.stop()` 在部分会话上会挂住（本地实测两个校验会话都卡死，
  "DONE" 永远打不出来）⇒ 一律包 try，不参与成败判定。
- 真正要结束服务：用 WMI 终止（见 references/env-traps-windows.md §三），
  或跑工作目录里的 `cleanup-fluent-win-<pid>.bat`。
  `-hidden` 进程 `taskkill` 常被拒访，不要靠杀进程。
- **代理必须绕开**：gRPC 会读 `http_proxy`，把本地/内网连接也送去代理，表现为连不上或超时。
  启动前清空并显式排除：

  ```python
  os.environ["no_proxy"] = os.environ["NO_PROXY"] = "localhost,127.0.0.1,::1,<fluent_ip>"
  for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
      os.environ.pop(k, None)
  ```
  MCP 客户端配置里 `ansys-fluent` 的 `env` 也是这么配的。

## 2. 设置阶段的状态机

### 2.1 `set_zone_type` 重置 BC

**现象**：先设了 inlet 总压 5000 Pa，再把类型从 velocity-inlet 改成 pressure-inlet，
压力变回 0、相分数也归 0。
**根因**：改类型会重建该 zone 的 BC 结构。
**做法**：所有类型改动集中在最前，之后统一设数值；改完必须回读。

### 2.2 `operating_density`：三层 inactive

这是调试花时间最多的一个字段。实测（v251，VOF 两相）：

| 阶段 | `od.get_state()` | `enable` | `value` | 落盘 |
|---|---|---|---|---|
| 重力关 | 整体 InactiveObjectError | inactive | inactive | `operating-density 1.225` |
| 重力刚开 | `{'method': 'minimum-phase-averaged'}` | inactive | inactive | 仍 `1.225`、`use-operating-density? #f` |
| 设 `method='user-input'`（模型完整） | `{'method':'user-input','value':1.225}` | inactive | **可写** | `method 3`、值可改 |
| build 中途设 `method='user-input'` | 同上（假成功） | inactive | **not active** | — |

**正确做法**（三句）：
1. 先 `oc.gravity.enable = True` + `oc.gravity.components = [0,0,-9.81]`；
2. **在模型搭完整之后**（示例算例放在初始化后、写 case 前）设
   `od.method = "user-input"`；
3. `od.value = <最轻相密度>`，然后回读断言。

```python
od = setup.general.operating_conditions.operating_density
od.method = "user-input"
od.value = 998.2          # 注意：od.value 本身是 Real，直接 setattr
need(od.get_state()["method"] == "user-input"
     and abs(od.value.get_state() - 998.2) < 1e-6, "回读不符")
```

- **不要设 `od.enable`**：user-input 模式下它恒 inactive，设了也没用。
- **不要用 `put_num(od.value, ...)`**：`put_num` 去找 `.value/.constant` 子字段，
  而 `od.value` 已经是 Real，两连失败。直接 `setattr(od, "value", x)`。
- 落盘复核：`(operating-density 998.2)` + `mp/operating-density/method 3`。
- 物理：取最轻相 → 轻相内 ρ−ρ₀=0，压力场不含静水梯度；Fluent 手册 §5.2 明确
  "多个压力型边界时 operating density 设错会给出错误解"（inlet/outlet 都是压力边界时尤其要注意）。

### 2.3 `reference_pressure_location`

- 类型是 `RealList`（3 分量），直接赋 `[x, y, z]`（单位 m）。
- 默认 `(0,0,0)`。若网格原点平移到角点（x 从 0 起），该点落在入口面角点上，
  必须显式移到域中心，如 `[0.125, 0.025, 0.0]`。
- `reference_pressure_method` 只有两个合法值：
  `"Connected fluid zones only"` / `"Connected and disconnected fluid zones"`。

### 2.4 wall motion 枚举失败

**现象**：`InactiveObjectError: ...wall["top_surface"].momentum is currently inactive`。
**根因**：不同版本的 motion 枚举名不同，或该字段在未设壁面条件前不激活。
**做法**：包在 `soft()` 里；默认即静止无滑移，失败无害，不要用 `step()` 卡死流程。

### 2.5 autosave 在 `-hidden` 下彻底失效

**现象**：`file/auto-save/*` 全部报 not active；跑 4800 步一个中间帧都没有。
**根因**：无界面模式下该组对象不激活（初始化后仍不激活）。
**做法**：不要指望 autosave。中间帧用分段存帧：

```python
per = max(1, steps // nseg)
for i in range(nseg):
    n_i = per if i < nseg - 1 else steps - done
    s.settings.solution.run_calculation.dual_time_iterate(
        time_step_count=n_i, max_iter_per_step=maxiter)
    done += n_i
    s.file.write_data(file_name=dat_path.replace(".dat.h5", "_f%02d.dat.h5" % (i+1)))
```

**踩过的坑**：`resume()` 路径里曾把 `_set_autosave` 包在 `step()`（硬失败）里，
build 路径却是 `soft()`；结果 `--resume` 刚读完 case/data 就整段崩
（`api-set-var: the object is not active`），而此时 dat 完好、白等一轮。
**所有 autosave 相关设置一律 `soft()`。**

### 2.6 UDF 编译

- `-hidden` 下 Fluent 默认找 nmake/MSVC，本机没配 → 先切自带编译器：
  `s.tui.define.user_defined.use_built_in_compiler("yes")`。
- `compiled-functions` 的参数顺序在不同小版本间变过，按候选形式逐个试，
  第一个不抛异常的即正确。
- 能用内置模型（如内置 Herschel-Bulkley）就不要写 UDF：编译是这类算例风险最高的一环。

## 3. Courant 与 dt

### 3.1 读数位置

`Global Courant Number [Explicit VOF Criteria]` 打在 Fluent 控制台日志里
（工作目录 `_fluent_<timestamp>`），不是脚本自己的 log。脚本 log 通常只有设置核对表。

### 3.2 启动瞬态比想象的長

- 初值从 1e-14 爬升；200 步（0.012 s）时仍可能只有稳态的一半。
- 示例算例实测（0.2 mm × 8 层，dt=6e-5）：200 步 0.086（仍在爬）→ 500 步 **0.183 稳态**。
- 判据：连续 10 步相对变化 <2% 视为趋稳；余量 <1.5× 就不要放大 dt。

### 3.3 外推公式

```
Courant ∝ u·dt/dx
新Courant ≈ 旧Courant × (dt_new/dt_old) × (dx_old/dx_new)
```
**教训**：曾只按网格尺寸比 0.5/0.2=2.5 外推，得出"0.2 mm 会到 0.56、dt 要压到 5e-5"，
实际漏算了 dt 同时从 5e-4 缩到 6e-5（8.33×），净效应是 0.3×，实测只有 0.183。
两个比值都要算。

### 3.4 单步耗时随流场发展上升（别拿全程平均当稳态）

三种口径必须分开，否则预算会差 2–7 倍：

| 口径 | 数值 | 出处 |
|---|---|---|
| 0.2 mm/nz8 起步 200 步 | **7.31 s/步** | 作者实测记录（未公开）；实测 1462 s ÷ 200 |
| 0.5 mm/nz8 前 300 步 | **6.14 / 6.17 / 6.10 s/步** | `<prod-dir>\caseK_progress.jsonl` 逐块实算 |
| 0.5 mm/nz10 前 300 步 | **9.04 / 8.99 / 9.09 s/步** | `<prod-dir>\caseJ_progress.jsonl` 逐块实算 |
| 中段 Q2（0.5 mm） | **3.72 / 6.79 s/步** | 同上，切点 `steps`=2400/4700/7000 |
| 中段 Q3（0.5 mm） | **1.59 / 2.67 s/步** | 同上 |
| 末段（流场近停、dt 已放大） | **1.06 / 1.32 s/步** | 同上两个 jsonl 的末三个块 |
| 全程平均 | **2.98 / 4.84 s/步** | 28586 s÷9600、46443 s÷9600 |

**规律**：起步最贵（5.7–9.2 s/步），随流场趋稳 + `--dt-schedule` 放大 dt 一路降到 1.1–1.3 s/步。
**起步均 ÷ 末段均 = 5.8×（caseK）/ 6.9×（caseJ）**；**全程平均 ÷ 末段均 = 2.80×（caseK）/ 3.67×（caseJ）**。
后一个比值就是「拿全程平均当稳态」的低估倍数；前一个才是「只按末段价算全程」的低估倍数（更狠）。

预算做法：**按四段估（Q1/Q2/Q3/Q4），不是两段**。只写「起步 + 末段」会把中间两段
（Q2 3.7/6.8、Q3 1.6/2.7 s/步）全按末段价算，照样低估。实测四段法复算：
caseK 得 28 575 s（实际 28 586，误差 0.04%）、caseJ 得 46 405 s（实际 46 443，误差 0.08%）。
⚠ **切点必须是 `steps` = 2400 / 4700 / 7000**（实测反推的，不是 steps 四等分——四等分给
caseK 的 Q2/Q3 = 3.70/1.48、caseJ = 6.74/2.44，对不上上表）。不写切点读者无法复现。
只做粗略估算时才用全程平均，再留 30% 余量。

（另：早期记录里写过"后 300 步 7.75 s/步"——**这句引文在盘上不存在**，作者的实测记录里
grep `7.75` 只命中一处。7.75 的真实来源是 `<case-dir>\_run1_finetest2.log:96`
的 `run 300 steps 用时 2325 s`，`2325 ÷ 300 = 7.75` 是 **300 步实测单步**；
被运行记录引用后**往前外推**成 `10000 步 × 7.75 s ≈ 21.5 h/档`——
**21.5 h 才是推算，7.75 本身是实测**。它是 run1 原型 0.2 mm/nz8、dt=6e-5 的量级，
不是生产网格，**不可与上表的生产实测混比**。）

## 4. 后处理口径

### 4.1 双坐标系

- Fluent 里网格坐标：示例算例 `center` 原点下 x∈[−125,125]、y∈[−25,25] mm。
- 后处理脚本用索引坐标：`x = (i+0.5)*dx`，即**入口为 0**，0~250 mm。
- 两者差 125 mm。图注必须写"坐标以入口为 x=0"。
- 新网格可用 `--origin corner` 把 x/y 平移到 0 起（z 保持对称，见 §5）。

### 4.2 Fluent 默认视角

启动后相机沿 **−z** 看，屏幕平面是 x–y。对 250×50×1.6 mm 的薄板，等于把板摊平，
看起来像"正面图"，容易让人误以为 z 轴向上。旋转视图即可，几何没错。

## 5. 网格生成（示例脚本）

`<mesh-repo>\examples\make_fracture_mesh.py`
（**不在原型目录下**；`<proto-script>.py:91` 的 `MAKE_MESH` 指的就是这个路径）：
- 从网格仓库的 npz 纯索引抽取（每 N 点取 1，**无低通**），所以 σ 保真度高，
  但 λ 小于 2Δx 的成分会混叠。
- `--origin center|corner`：corner 把 x/y 平移到 0 起，**z 不平移**。
  z 若也平移，默认参考压力点会落到下壁最低点（壁面）。
- 输出名带 `_corner` 后缀，避免与 center 版混淆。
- 每单元恰 6 面；面法向必须指向 c0（内部面 高编号→低编号），
  脚本内有 `check_orientation` 自检，报 left-handed 就说明法向反了。

## 6. 生产阶段（`<prod-script>.py`）才暴露的陷阱

搭 case 阶段一切正常、一到生产就崩的几类，全部来自 2026-11-19～11-24 的实际事故。

### 6.1 顺序：read_case → UDF → **read_data** → **再设 dt** → 钩子

**现象**：脚本化跑算例时 SIGSEGV，或"设好的 dt 被改回去了"。
**根因**：两条互相独立的规则叠在一起——

1. **不读 dat 直接跑会 SIGSEGV**（场没初始化）；
2. **dt 存在 dat 里，`read_data` 会覆盖你之前设的 dt**。

**正确顺序**：

```
read_case → 装载 <libudf> → 挂黏度 UDF → read_data → 设 dt / dt-schedule → 挂 execute-at-end 钩子 → 跑
```

### 6.2 跨 case 读 dat 是最难发现的污染源

**现象**：算例能跑、判据也能过，但场是上一个算例的（旧网格、旧 UDS 场）。
**做法**：读 dat 后取 `settings/Case File`，与当前 case 的 basename 比对，
不一致就中止（除非显式传 `--allow-foreign-data`）。这条守卫救过至少一次
"以为在跑新几何、其实读的老数据"。

### 6.3 带 `option` 的 dict 一律整体赋值，不要取子对象改属性

**现象**：入口 UDS 设了但值一直是 0，日志只有一行，随后守卫把算例杀掉了。
**根因**：

```python
pi_uds.uds["User Scalar 0"].value = 2.0     # dict 取值 → dict，再赋 .value → AttributeError
```
异常被上层 try 吞掉，只打一行日志，程序继续。

**正确**：

```python
pi_uds.uds["User Scalar 0"] = {"option": "value", "value": 2.0}
```
同类字段：BC 值、UDFS、硬化参数。**写完必须回读**，且回读要用 `get_state()`。

### 6.4 `get_state()` 才是断言依据，`str(obj)` 不是

**现象**：判据写 `if str(bc) == "Specified Value"`，对任何 case 都判失败。
**根因**：`str(obj)` 是 PyFluent 对象的 repr（形如
`<ansys.fluent.core...>`），永远不等于目标字符串。
**做法**：`bc.get_state()` 拿值再比较。反过来也别用**子串**匹配做正面断言：
库目录名加 Fluent 后缀会形成公共前缀——`'...::<libudf>' in '...::<libudf>x'`
为 **True**，子串匹配会把 `<libudf>x` 放过。挂载的黏度函数名必须**精确等于**
（`<prod-script>.py` 从子串改成 `str(...).strip() != MU_FUNC` 就是这个原因）。
注意 `<libudf>` 与 `<libudf>x` 这类**同前缀、后续字符不同**的名字互不为子串，
别把"公共前缀"这条教训泛化成"任意两个库名互为子串"。

### 6.5 存帧要用 `write_data`，不是 `write_case`

`-hidden` 下 autosave 恒 inactive（§2.5），中间帧只有一条路：
分段 `dual_time_iterate` 后 `s.file.write_data(file_name=...)`。
`write_case` 写的是设置，帧是 data。

### 6.6 分段跑必须按剩余时间夹紧步数

**现象**：`--target-time 0.02` 的算例跑到了 0.25 s。
**根因**：无条件跑满 `steps_per_chunk`，只在块尾查目标。
**做法**：每块开始前
`steps = min(steps_per_chunk, max(1, round(remaining_time / cur_dt)))`。

### 6.7 并发启动必崩（启动器缺陷）

**现象**：第二个 Fluent 一起来就
`PermissionError: [Errno 13] Permission denied: '<case-dir>\\<start-script>.bat'`。
**根因**：`<setup-script>.py:43-44` 用**固定路径** `os.path.join(WORK, "<start-script>.bat")`
写启动 bat，两个进程抢同一个文件。
**做法**：所有 Fluent 启动严格串行；连诊断脚本也要算进队列。
更彻底的修法是给 bat 路径加 pid 后缀，但现有生产流程按串行约束设计，未改。

## 7. 长跑与进程管理

E1–E12 十二条环境坑、E12 孤儿进程判别三步、WMI 清僵尸、schtasks 守护范式，
全部搬到 [env-traps-windows.md](env-traps-windows.md)，本页只留 API 层面的陷阱。