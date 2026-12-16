# UDS 龄期场 + 时变黏度 UDF —— 设计、编译、装载与红线

> 对象：`D:\Ansys\liexi\vof\grout_age_v8.c`（90 行）+ 编译产物 `D:\Ansys\liexi\libudf8\`。
> 这套机制解决一个物理问题：浆液黏度随龄期（时间）增长，而 Fluent 内置 H-B 模型是常数。
> 本文写清「它怎么工作 / 怎么编怎么挂 / 哪些假设未证实」。

## 1 机制：一个 UDS 当龄期输运方程

VOF 的多相流里没有一个现成的「浆液龄期」标量，解法是：

1. 建 **UDS-0**（User-Defined Scalar 0）当龄期载体 φ；
2. `DEFINE_EXECUTE_AT_END(age_tick)` 每步末做 `phi += dt * alpha_grout`
   —— 相当于一阶算子分裂的源项，α 是浆相体积分数；
3. `DEFINE_PROPERTY(grout_mu, c, t)` 读 `C_UDSI(c,t,0)` 当龄期，返回该龄期的表观黏度。

**为什么是 tick 版（算子分裂）而不是源项版**：曾设计过把 `dt·α` 写成 UDS 显式源项
（`DEFINE_SOURCE`），2026-11-13 判定**源项版作废、tick 版为准**——tick 版与求解器
迭代顺序解耦，且能在 `-hidden` 下不依赖 UDF 源项激活状态。

**龄期守恒的口径必须写对**：φ 只在浆相存在处增长，所以累加前要门控

```c
ag = C_VOF(c, tg);
if (ag > VOF_EPS) C_UDSI(c, tm, 0) += dt * ag;   /* VOF_EPS 1e-9 */
```

早期版本用硬截断（只有 VOF=1 才累加），导致界面单元龄期被系统性低估（缺陷 D2/D4）。

**相下标别搞混**：`THREAD_SUB_THREAD(tm, GRT_PHASE)` 里的 `GRT_PHASE = 1`
指的是 **Fluent case 内的 phase-2 = grout**。HDF5 里 grout 叫 `phase-3`，
**不要按 HDF5 的块名把它改成 2**（改了就是读水相，黏度全错）。

## 2 本构与参数

Bingham（n=1）：`tau = tau0 + mu_p * gdot` ⇒ 表观黏度 `mu_app = tau0/gdot + mu_p(age)`。
`GAMC = 0.01` 防除零（`gam < GAMC` 时按 GAMC 算）。

龄期函数来自 Sha F. et al., *Fuel/CBM* **465** (2025) 140172, Table 4，W/C = 2.0，
logistic 形式 `mu(t) = a / (1 + b·exp(-K·t))`：

| 行 | 拟合式 | R² |
|---|---|---|
| V_A/V_B = 14 | `25.50 / (1 + 297·exp(-0.8278 t))` | 0.9983 |
| V_A/V_B = 18 | `17.75 / (1 + 437·exp(-1.057 t))` | — |

- **原文印的 `+1.057` 是符号排版错误**：增长的 logistic 必须 `-K·t`。
- 本项目 V_A/V_B = 15（按体积）⇒ 两行**各算一个 μ(age) 再按权重加权**
  （`W14 = 0.75`、`W18 = 0.25`）：
  `mu_p(age) = 0.75·MU14_A/(1+MU14_B·exp(-MU14_K·age)) + 0.25·MU18_A/(1+MU18_B·exp(-MU18_K·age))`。
  **注意插值的是 μ 值，不是 a/b/K 参数**——直接插参数会得到不同的曲线。
  平台值约 **23.6 Pa·s**。

## 3 CAVEAT（必须随任何由这套库产出的结果同行）

1. Table 4 给的是**固定剪切率下的表观黏度包络**，不是 H-B 塑性黏度。直接当 `mu_p` 用，
   等于保留一条未证实假设（记为 **D3：整条流动曲线随龄期等比缩放**）。
2. Sha 的 Table 4 **完全不含屈服应力**。代码里的 `TAU_C 5.0` 是**占位常数，不是拟合律**，
   正式流变实测前不许把它产出的数字写进论文。
3. 因此这套 UDF 目前只能说"把龄期效应接进了模型"，不能说"流变模型有实验依据"。

## 4 编译：三个静默失败点

| 失败点 | 现象 | 检查 |
|---|---|---|
| **.c 放错目录** | 编译"成功"，`compiled-functions` 返回正常，但黏度没变化 | Fluent 只从 `<libudf>\src\` 找 .c；找不到会编一个空 `udf_names.c`。真正被读的是 `D:\Ansys\liexi\libudf8\src\grout_age_v8.c`——**只查 vof 目录下那份是查错对象**，两份 hash 必须一致 |
| **非 ASCII 字符** | 编译静默失败 | Fluent 的 SConstruct 以 **GBK** 读 .c。注释里写中文/希腊字母会坏掉，**全文件 ASCII only** |
| **编译器没切** | 报找 nmake/MSVC | 先 `s.tui.define.user_defined.use_built_in_compiler("yes")` |

**编译耗时约 183 s**，不要在固定 `sleep` 之后假判完成——轮询 `libudf.dll` 的 mtime。

**src 双份同步守卫（12 月实测拦下一次错编）**：`vof\` 目录那份 .c 只是编辑副本，
Fluent 真正读的是 `<lib>\src\` 那份；换流变参数版（libudf9/叶飞流变）时容易只改
一份。`run_sha.py` 的 `_check_lib_fresh()` 会比对两份 hash，不同步直接 raise——
**不要绕过它手工续跑**。盘上多 lib 并存（libudf6/libudf8/libudf9）时，`--lib`
选错名字 = 带着旧黏度跑完整个算例（结果作废但守卫不报错，因为 hash 一致性只对
"选中"的那对 .c 负责）。

**本机实际的 libudf8 目录结构**（用它来核对"编到哪去了"）：

```
D:\Ansys\liexi\libudf8\
  src\grout_age_v8.c                 ← Fluent 真正读的源码（hash 必须 = vof 目录那份）
  win64\3ddp_host\libudf.dll         ← 编译产物（host 侧）
  win64\3ddp_node\libudf.dll         ← 编译产物（node 侧，并行时用这个）
  win64\3ddp_*\udf_names.c           ← 自动生成；只有函数名，不含你的逻辑
  win64\3ddp_*\SConstruct makefile   ← 2024-11-27 的模板文件，别动
```

两条推论：

- `udf_names.c` **本来就只有几十行**，它是函数名注册表；所以"看到它存在且小"
  不能说明编译失败，要看 `libudf.dll` 的 mtime 和大小（本项目 92–93 KB）。
- `src\` 目录里缺 .c 时，Fluent **照样生成一个能编过的空 `udf_names.c`**，
  于是 `compiled-functions` 返回"成功"而你的黏度函数根本没进去。
  这就是必须比对两份 .c hash 的原因。

**装载与挂载（生产入口的顺序）**：

```python
s.settings.file.read_case(file_name=CASE)          # 1 读 case
s.settings.file.read_case_data(...)                #    （见下：dat 必须读，否则 SIGSEGV）
# 2 装 libudf -> 3 把 grout 相黏度设为 user-defined 函数 grout_mu::libudf8
# 4 read_data 之后再设 dt
# 5 挂 execute-at-end 钩子（TUI：/define/user-defined/function-hooks/execute-at-end）
```

钩子 TUI 的语义实测是**替换而不是追加**，但仍然先回读：`hook list after` 必须
**恰好一条** `('age_tick::libudf8',)`。挂两次会让龄期每步累加两次。

## 5 入口龄期（--inlet-age）

给入口的 UDS 指定一个初值 = 浆液进裂隙时已经陈化的时间。赋值必须整体写：

```python
pi_uds.uds["User Scalar 0"] = {"option": "value", "value": want_age}
```

旧写法 `pi_uds.uds["User Scalar 0"].value = X` 在 PyFluent 里是 dict 取值后赋 `.value`
⇒ `AttributeError`，被 try 吞掉只打一行日志，入口值始终 0，随后守卫把算例杀掉。

物理上要注意：`--inlet-age` **只改新注入浆液的入口指定值**；但**预检是在已有场上跑
t_pf**，场里最老浆液龄期本就是 age+t0（t=0 注入的浆到 t0 已累积 φ=age+t0）。
所以续算时 φ_max 的物理上限是 **`t0 + age`**，不是 `max(t0, age)`——
2026-11-26 源码已按此改回（`run_sha.py:184`，cap=(t0+phi_zero+t_pf)×1.05；
实测反例：C8_in2 从 t=4.0 s 续算、--inlet-age 2.0，合法 φ_max=5.92，
max() 式 cap=4.305 会把合法续算误杀）。**本文件 11 月早版曾写反，已纠正；
详 run-sha-production.md §5.3③。**

## 6 换正式流变数据时的机械动作

1. UDF 升 **v6 系**：`τ0(t)`、`K(t)`、`n(t)` 各自独立龄期函数
   （不再假设 τ0 与 K 同乘一个 f(age)），保留 D1（扩散=0）与 D2/D4（`C_VOF > 1e-9` 门控）；
2. 重新编译 libudf，轮询 dll mtime 判完成；
3. **不动**：几何库（G1–G6）、网格（1 mm / 0.5 mm）、A 类数值无关性结论、
   后处理脚本、守卫链清单（六类）；
4. **必须重跑**：所有 B 类（压力扫描 5/10/20/35 kPa、几何四组、入口龄期组、C10 对照）；
5. 重跑顺序：**先 5 kPa 单点标定（约 3 h）与实验对一次**，量级没跑偏再铺整批。

## 7 常见失败对照

| 现象 | 原因 | 处理 |
|---|---|---|
| 入口 UDS 设了但值仍 0 | dict 子对象赋值抛错被吞 | 整体赋值 + 回读断言 |
| 龄期场比物理慢一倍 / 快一倍 | 钩子挂了两次，或 `dt·α` 里 α 用了主相 | 回读钩子列表条目数；确认 `GRT_PHASE=1` |
| 龄期场有一层很厚的模糊带 | UDS-0 用了一阶迎风 | 改 `second-order-upwind`（守卫链第 3 行）。对照实测：t=0.1 s 一阶拖尾 51 mm vs 二阶 28 mm |
| 编译成功但黏度恒定 | 编的是空 dll（.c 不在 libudf/src） | dll mtime + 两份 src hash + 回读挂载名 |
| 续算后 φ_max 超上界 | 上界写成了 `t0 + age` | 改为 `max(t0, age)` |
| 入口龄期算例 B-1 报 700+ | 判据没减掉 `phi_zero` | `φ_eff = φ_i - inlet_age` |
