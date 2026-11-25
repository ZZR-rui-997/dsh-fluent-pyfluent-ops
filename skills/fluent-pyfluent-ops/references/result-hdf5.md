# Fluent 结果文件（.dat.h5）读取口径

> 以下数值来自作者一次具体算例（Fluent v251 / Windows），仅作量级参考，你的算例会不同。

## 顶层结构

```
results/
  <domain_id>/           # 示例算例为 1
    phase-1/             # mixture（混合物）
    phase-2/             # 主相 = 被驱替相（水）
    phase-3/             # 次相 = 注入相（浆）
      cells/
        SV_VOF/1         # 体积分数
        SV_MU_LAM/1      # 层流粘度（浆相的表观粘度）
    phase-1/cells/
        SV_P/1           # 表压 Pa
        SV_U/1 SV_V/1 SV_W/1   # 速度分量
settings/
  Data Variables         # 文本，含 (flow-time X)
meshes/                  # 节点坐标等
```

**相索引容易错**：HDF5 里 `phase-1` 是 mixture，`phase-2` 才是主相（水），
`phase-3` 是次相（浆）。这和 Fluent 界面上的 phase-1/phase-2 编号差一位，
读之前先用 `SV_VOF` 的量级确认——浆相只在前半段为 1。

**实测锚点（用来判自己读对没读对）**：

| 检查 | 期望值 |
|---|---|
| `SV_DENSITY`（phase-2） | 恒 **998.2**（water-liquid） |
| `SV_DENSITY`（phase-3） | 恒 **1258.0**（浆相，这一批生产算例） |
| `α2 + α3` | 恒 = 1.0（实测） |
| 入口（x=0）处 | phase-3 的 VOF = 1、phase-2 的 VOF = 0 |
| α_grout 沿 x 断面平均 | 入口段≈1、出口段≈0、front 落在中间（**允许局部回升**，实测最多 +0.055） |

⚠ `ρ = 1330` 只出现在 **2026-11-10 的早期/探究算例**（小网格对照与 5 kPa 龄期扫描系列），
与 2026-11-21 起的生产系列**不是一批，两批不可混引**。

两个等价写法：`alpha_grout = 1.0 - a2` 或 `= a3`。

UDF 里的相下标与 HDF5 无关：`THREAD_SUB_THREAD(t, 1)` = Fluent 的 phase-2 = grout，
代码里 `GRT_PHASE 1` 是对的，**别按 HDF5 块名改成 2**。

## 读一段就够

```python
import h5py, re, numpy as np

# ⚠ 尺寸只对下面这个示例文件（250 mm 原型域 / 0.5 mm / nz6）成立。
#    生产 1 m 域同为约 30 万单元但尺寸是 1000×50×6，见 §文件体积参考 表。
#    【静默错】误用 (500,100,6) 读 1 m 域不会报错，只会得到 α 平线 0.5。
NX, NY, NZ = 500, 100, 6          # 250 mm/0.5 mm、50 mm/0.5 mm、6 层

f = h5py.File("run1_dxy0.5.dat.h5", "r")
a = f["results/1/phase-3/cells/SV_VOF/1"][:].reshape(NZ, NY, NX)   # (z, y, x)
p = f["results/1/phase-1/cells/SV_P/1"][:].reshape(NZ, NY, NX)     # 表压 Pa（不含 operating 1e6）
u = f["results/1/phase-1/cells/SV_U/1"][:].reshape(NZ, NY, NX)
mu = f["results/1/phase-3/cells/SV_MU_LAM/1"][:].reshape(NZ, NY, NX)  # 表观黏度

dv = f["settings/Data Variables"][()][0].decode("latin-1")   # 注意 latin-1，不是 utf-8
t = float(re.search(r"\(flow-time ([-0-9.eE+]+)\)", dv).group(1))
f.close()

# 龄期场只有生产算例才写（原型 <proto-script>.py 系列没挂 UDS，在示例文件上会 KeyError）
# 0.5 mm / nz8 生产域是 2000(x)×100(y)×8(z)，reshape 成 (8, 100, 2000)
g = h5py.File(r"<case-dir>\prod\caseK_t9.0000.dat.h5", "r")
phi = g["results/1/phase-1/cells/SV_UDS_0/1"][:].reshape(8, 100, 2000)
g.close()
```

**`decode("latin-1")`**：HDF5 里这段文本不是合法 UTF-8，用 `decode()` 默认编码会抛。
同理 `settings/Case File` 可反查产出该 dat 的 case（生产入口用它防串场，
见 [api-traps.md](api-traps.md) §6.2）。

reshape 顺序是 `(NZ, NY, NX)`——HDF5 里按单元编号线性存储，
**z 最快还是 x 最快取决于网格写入顺序**，示例脚本 `make_fracture_mesh.py`
按 (k, j, i) 编号，即 x 变化最快，故 reshape(NZ, NY, NX)。

**读进来必须自检**（三条一起看，别只看一条）：

1. **两端都得覆盖**：入口段 α≈1、出口段 α≈0（`a.max()≈1`、`a.min()≈0`）。
   轴序错时可能得到 0.5 的平线——它也"单调"，拦不住这种静默错。
2. **front 落在中间**：`argmax(α_mean < 0.5)` 应该在 0 与 NX 之间，不是 0 也不是 NX。
3. ⚠ **不要要求逐点严格单调**：实测 0.5 mm 生产帧（`caseK_t9.0000`，nz8）
   的断面平均剖面有 **366 处回升，最大 +0.055**——那是粗糙裂隙里浆液绕行造成的
   真实起伏，不是轴序错。把"必须严格单调"写成硬判据会误杀好帧。
   示例算例曾因 `(2000,100,10)` 得到假剖面（~0.19 平线），那种是第 1 条能拦住的。

## 坐标口径（关键）

- Fluent 里网格坐标：`center` 原点下 x∈[−125,125]、y∈[−25,25] mm。
- 示例算例的后处理图用**索引坐标**：`x = (i + 0.5) * DX`，入口为 0，0~250 mm。
- 两者差 125 mm。图注必须写"坐标以入口为 x=0"。
- 新网格可用 `--origin corner` 让 Fluent 坐标也从 0 起（z 保持对称）。

## 常用导出量

**停距有三个定义，同帧差别可达 30%（caseA：450/544/418.7），报数必须写明用哪个**（详见
[postproc-metrics.md](postproc-metrics.md) §1）：

```python
a_mean = a.mean(axis=(0, 1))                     # 断面平均 α(x)
xs     = np.arange(NX) * DX * 1e3                # 索引坐标 mm

# front：截面平均 α 的 0.5 等值位置（整数索引基）
front = xs[np.where(a_mean > 0.5)[0].max()]

# lead：自出口回溯第一个仍有任一 (z,y) α>0.5 的 x —— 反映指进，不作判据
g = a > 0.5
lead = xs[max(j for j in range(NX) if g[:, :, j].any())]

# L_eq：体积等效长度（示例算例用阈值计数口径）
L_eq = g.sum() * DX * DY * (b / NZ) * 1e9 / (b * 1e3 * 50.0)   # b 查几何表，m

# 亚格插值前锋（判"停住"必须用这个，不能用整数索引）
frac = (a_mean[j] - 0.5) / (a_mean[j] - a_mean[j+1])
x_sub = ((j + frac) + 0.5) * DX * 1e3
```

`b`（开度）是查表给的，不是从网格算的：caseA/caseB/caseC/caseF/caseG/caseH = 1.5996e-3、
caseD = 1.0e-3、caseE = 2.4e-3 m。换几何忘加表项，L_eq 会被静默按 1.5996 mm 算。

另：`SV_MU_LAM` 在 grout 相被 UDF 覆盖 ⇒ 是**表观黏度**，不是塑性黏度；
`SV_P` 是**表压**（已扣除 operating pressure，**不要再减 101325**）。
实测锚点：四个压力档的 `SV_P.max()` 落在 `Δp + 6.15 ~ + 6.34 Pa`（**不恰好是 6**，四档偏差互不相同）——
5 kPa 档 5006.34（`caseP5_t8.0000`）/ 10 kPa 档 10006.15（`caseP10_t8.0000`）/
20 kPa 档 20006.28（`caseP20_t9.0000`）/ 35 kPa 档 35006.15（`caseP35_t9.6400`），
与 1e6 差 50 倍（量级只占 1e6 的 0.5%～3.5%），只能是表压。
⚠ 起步瞬态帧会更低：`caseP20_t0.1750` 的 max 只有 19858.73（比 Δp 低 141），
所以锚点一律取**流场已建立**的晚帧，不要拿第一帧下结论。
（case 里的 `(operating-pressure 1000000.)` 只在求解时参与，不进 `SV_P`。）

## 存帧文件的命名

`--frames N`（**属原型入口 `<proto-script>.py`，生产入口 `<prod-script>.py` 没有这个参数**）
会产出 `vof_<tag>_f01.dat.h5 … _fNN.dat.h5`，最终帧另存
`vof_<tag>.dat.h5`。做动画时按 `f01…fNN` 顺序读，注意最后一帧与最终 dat 重复。

生产入口 `<prod-script>.py` 的命名不一样：`<prod-dir>\<tag>_t<flow-time>.dat.h5`
（如 `caseK_t9.0000.dat.h5`），**文件名里就带时刻**，跨帧比较先按名字对齐。
日志侧还有 `<prod-dir>\<tag>_log.txt`（守卫链在那）与 `<prod-dir>\<tag>_tr.txt`（心跳文件，
mtime 是判活依据）、`<tag>_progress.jsonl`（每块一行：t / steps / dat / wall_s / dt）。

## 文件体积参考（示例算例实测）

| 网格 | 单元数 | 单帧大小 | 实例 |
|---|---|---|---|
| 1 mm / nz6 | 30 万（1000×50×6） | **约 62 MB** | `caseI_t12.0000.dat.h5` 62.4 MB |
| 0.5 mm / nz8 | 160 万（2000×100×8） | **约 329 MB** | `caseK_t9.0000.dat.h5` 329.0 MB |
| 0.5 mm / nz10 | 200 万（2000×100×10） | **约 411 MB** | `caseJ_t9.0000.dat.h5` 410.6 MB |

- 体积基本只由**单元数**决定（0.5 mm 是 1 mm 的 5.3 倍单元、5.3 倍体积）。
- `--keep-dats 4` 就是 4×329 MB ≈ 1.3 GB/例；跑 0.5 mm 批之前先看磁盘余量。
- 网格文件本身也不小：`*_L1000_dxy0.5_nz8.msh` 247 MB、`_dxy1.0_nz6.msh` 44 MB。