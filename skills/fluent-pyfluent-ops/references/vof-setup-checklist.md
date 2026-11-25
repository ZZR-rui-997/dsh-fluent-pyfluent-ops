# VOF 算例设置与自检清单

针对"薄层裂隙 + 浆推水 + 非牛顿浆"这一类算例（示例算例 250×50×1.6 mm）。

> 以下数值来自作者一次具体算例（Fluent v251 / Windows），仅作量级参考，你的算例会不同。

> **两种流变路线，别混**：
> - **常数流变**（试参数、对照算例）→ 用 Fluent **内置 Herschel-Bulkley 模型**，
>   不写 UDF。内置模型最省事，也最不容易出错。
> - **时变流变**（正式生产）→ 必须走 **UDS 龄期场 + UDF**，因为内置 H-B 是常数。
>   见 §九与 [udf-age-transport.md](udf-age-transport.md)。
>
> ⚠ **不要在已绑 UDF 的 case 上直接切回内置 H-B**：
> `ValueError: Key 'yield_stress_threshold' is invalid`。
> 要对照就从一个干净生成的 case 重新打补丁。

## 一、求解器与模型

| 项 | 值 | API 路径 | 坑 |
|---|---|---|---|
| Solver | Pressure-Based, 3D | 网格自动判定 | 只回读确认 |
| Time | `unsteady-1st-order` | `setup.general.solver.time` | VOF explicit 必须瞬态 |
| Viscous | `laminar` | `setup.models.viscous.model` | Re ≪ 1，不要开湍流 |
| Multiphase | `vof` | `setup.models.multiphase.models` | 设完会自动切 VOF 相关默认 |
| 相数 | 2 | — | 主相=被驱替相，次相=注入相 |

## 二、VOF 细节

| 项 | 值 | 说明 |
|---|---|---|
| Formulation | Explicit | 隐式看不出锐利界面 |
| Interface Modeling | Sharp | |
| Courant Number | 0.25（默认） | 别随手放大 |
| Volume Fraction 离散 | Geo-Reconstruct | Fluent 设完 VOF 自动切，脚本只回读断言 |
| Pressure 离散 | PRESTO! | 同上，自动切 |
| 表面张力 | 显式关闭并回读确认 | `phase_interaction.forces.surface_tension_model` 是 Boolean |

## 三、材料与相

| 相 | 角色 | 物性 |
|---|---|---|
| phase-1 | primary（被驱替水） | `water-liquid`：ρ=998.2、μ=1.003e-3 |
| phase-2 | secondary（注入浆） | 自定义：ρ、H-B 三参数 |

**Herschel-Bulkley 用 Fluent 内置模型**（`grout > Viscosity > Herschel-Bulkley`）：
τ₀、K、n + Critical Shear Rate。不要在 `-hidden` 下编 UDF——编译是这类算例最高风险环节。

## 四、操作条件

| 项 | 值 | 坑 |
|---|---|---|
| operating pressure | 1.0e6 Pa | 只作物理背景（不可压时不影响流场） |
| gravity | 关（默认）/ `--gravity` 开 | 必须是 Z 分量，见下 |
| operating density | 开重力时必须显式设最轻相 | 见 api-traps §2.2，**放在 build 末尾** |
| reference pressure location | `[0,0,0]`（center 原点）/ 域中心（corner 原点） | RealList，单位 m |

**重力方向**：z 是开度方向（水平裂隙），`components=[0,0,-9.81]`。
误填 Y 等于把 50 mm 宽度当竖直：单相水头就有 `ρgW ≈ 998×9.81×0.05 ≈ **490 Pa**`
（按两相密度差也只降到 `Δρ·g·W ≈ 259.8×9.81×0.05 ≈ 127 Pa`）。
z 向的正确量级只有**几帕**：按现行密度口径（grout 1258.0，见
[result-hdf5.md](result-hdf5.md) 锚点表）是 `(1258−998.2)×9.81×1.6e-3 ≈ **4.08 Pa**`；
早期运行记录里流传的 **5.21 Pa**（作者实测记录，未公开）用的是
**旧密度 1330**（`331.8 = 1330−998.2`），与现在 1258 的口径不同批，**不可混引**。
490 Pa 与 4 Pa 差两个量级，结论：误填 Y 会让重力盖过入口压差的量级。

## 五、边界条件

| zone | 类型 | 设置 | 坑 |
|---|---|---|---|
| inlet | **pressure-inlet** | mixture **Gauge Total Pressure** = Δp | 面板写的是总压不是静压；动压占比小时二者不可区分 |
| inlet | | phase-2 VF = 1 | |
| outlet | pressure-outlet | mixture Gauge Pressure = 0 | |
| outlet | | backflow phase-1 VF = 1、phase-2 VF = 0 | **必须显式设**，否则回流带浆，推进距离算多 |
| 四个壁面 | wall | 无滑移、静止 | motion 枚举可能 inactive，用 soft |

**顺序铁律**：网格里的 inlet 常是 velocity-inlet，要先 `set_zone_type` 改类型，
**改完所有 BC 值会被重置**，所以类型改动必须放在设值之前。

## 六、初始化与 patch

- `standard` 初始化即可；初始化后 phase-1（水）VF=1、phase-2 VF=0，本来就是全场充水。
- `/solve/patch` 是冗余保险，VOF 下变量名未完全验证，包在 soft 里。

## 七、运行前的四条自检

对着 Fluent 控制台日志核，不要只看残差：

1. `Global Courant Number [Explicit VOF Criteria]` 从 1e-14 升上来并**趋稳**；
   稳态 >0.25 就减 dt。注意启动瞬态可能持续 500 步（约 0.03 s）。
2. 连续性残差从 1.0 降到 1e-3 以下，每步 10~15 次内迭代后出现 `solution is converged`。
3. 启动头几步有 `Reversed flow on N faces of pressure-inlet`，N 从 ~250 递减到个位数
   （入口压力突加的启动瞬态，正常）。
4. 出口面 phase-2 体积分数面积平均在浆液穿出前应**恒为 0**；
   入口面速度面积平均应往 u_bulk 爬。

## 八、常见失败

| 现象 | 原因 | 处理 |
|---|---|---|
| 推进距离比预期大很多 | outlet 回流带浆 | 显式设 backflow 相分数 |
| 界面糊成一片 | 用了 implicit 或一阶格式 | explicit + geo-reconstruct |
| 压降几乎全在水段 | 浆相 VF 或粘度没设对 | 回读材料与相设置 |
| Courant 超 0.25 | dt 太大 | 减 dt，按 §3 外推 |
| 算到一半 `object is not active` | 中途设了 inactive 字段 | 该字段挪到模型完整后再设 |

## 九、时变流变叠加项（生产 case 才有）

只在前面的基础设置**全部核过**之后才加这一层，否则排查时会分不清是哪一层错。
四步，顺序不能变：

1. **建 UDS-0**：`n-uds == 0` 时先
   `(ti-menu-load-string "/define/user-defined/user-defined-scalars 1")`，
   再 `(solve/set/equations/uds-0 yes)`。
2. **扩散归零**：三材料的 `uds_diffusivities["uds-0"] = {"option":"constant","value":0.0}`。
   （`air` 材料可能不存在，**别硬编码材料名**。）
3. **入口 UDS BC**：`uds_bc["User Scalar 0"] = "Specified Value"` +
   `uds["User Scalar 0"] = {"option":"value","value":0}` —— **整体赋值**，
   不要取出子对象改 `.value`（会抛 AttributeError 并被吞掉）。
4. **离散格式**：UDS-0 改 `second-order-upwind`。一阶迎风会给龄期场灌进大量数值扩散
   （示例算例对照实测：t=0.1 s 同一时窗内一阶拖尾 51 mm、二阶 28 mm，只换格式就 −45%；
   按 `D_num ≈ uΔx/2` 推算 t=6.2 s 约 43 mm）。

外加：grout 密度 **1258.0**（不是 1330）、挂黏度 UDF、挂 `execute-at-end` 龄期钩子。
改完 `write_case` 后**重新 `read_case` 再逐项 VERIFY**——这是唯一能证明写进文件的方式。

## 十、开跑前守卫链（生产 case 的最终自检）

从 `<prod-dir>/<tag>_log.txt` 头部（`preflight` 行之前，**实测 13–15 行**）逐行核，
**六类**守卫缺一类不认：
UDS 扩散=0 → 入口 UDS BC 类型 → UDS-0 二阶迎风 → 黏度挂载名**精确匹配**（别用子串）→
入口总压回读 → 龄期钩子**恰好一条**；另核 `flow-time at start` 是否为预期续算点。
（13 行是早期算例、15 行是 2026-11-22 修复后新跑的算例（run2）；**别归因成"带 `--inlet-age`
时多一行"**，`--inlet-age 0` 的算例也是 15 行。）
**什么时候读** [run-sha-production.md](run-sha-production.md) §2：要逐行对着守卫表核、
或想知道某一类守卫为什么必须存在时。