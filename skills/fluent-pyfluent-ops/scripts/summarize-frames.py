# -*- coding: utf-8 -*-
"""从存盘帧（.dat.h5）批量汇总一次运行的三个停距指标与判据辅助量。

原脚本是 <case-dir>\\<old-postproc>.py（写死 NZ,NY,NX = 6,50,1000，只对 1 mm 网格的
那批算例有效）。这里改成**自动推导网格尺寸**，1 mm / 0.5 mm / 原型域都能直接用，
避免"拿错维度 reshape 却一声不响"——那会得到一条 α=0.5 的平线，看着像数据、其实是垃圾。

用法：
    python summarize-frames.py <帧1.dat.h5> [帧2 ...]
    python summarize-frames.py --grid 8,100,2000 <case-name>.0000.dat.h5
    python summarize-frames.py --b 1.0e-3 <case-name>.0000.dat.h5   # 覆盖开度

输出：每帧一行
    tag t/s front lead L_eq phiM mu_m alpha_in

三个指标的定义（详见 references/postproc-metrics.md）：
    front  断面平均 α 首次跌破 0.5 的位置（mm，单元中心基）
    lead   α>0.5 的**任何**单元能到达的最远 x（mm）——不是判据，只作参考
    L_eq   体积等效长度：阈值计数口径，见下方公式

注意 **lead − front 可达几十毫米**（示例算例实测 73 mm），三个指标的差别同帧可达 30%，
写报告时必须说明用的是哪一个，不能只写"停距"。
"""
import sys
import os
import re

import h5py
import numpy as np

# E3：Windows 控制台默认 GBK，打印中文/箭头会抛 UnicodeEncodeError，
# 被上游 try 吞掉后看起来像"脚本自己崩了"。统一在入口 reconfigure。
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# 每个几何的名义开度（m）。示例环境里有三种开度：1.0 mm / 2.4 mm / 1.5996 mm。
# 键名对应示例算例的网格族；换你自己的算例时，这张表和 btag() 的正则要一起改。
# 用错了会让 L_eq 整体偏一个常数倍，而且不会报错。
B = {
    'G1': 1.5996e-3, 'G2': 1.5996e-3, 'G3': 1.5996e-3, 'G4': 1.0e-3,
    'G5': 2.4e-3, 'G6': 1.5996e-3, 'M1': 1.5996e-3, 'M2': 1.5996e-3,
}
DEFAULT_B = 1.5996e-3
# 域尺寸（m）：1 m 长 × 50 mm 宽。所有算例共用。
LENGTH = 1.0
WIDTH = 0.05


# btag：从文件名里取 B 表的键。示例算例按 G#/M# 命名；换你的算例时正则要一起改，
# 否则会静默退回 DEFAULT_B（开度错、L_eq 整体偏常数倍）。
def btag(path):
    m = re.search(r'([GM][0-9])_', os.path.basename(path))
    return m.group(1) if m else 'G1'


def detect_grid(f):
    """从单元数自动推导 (NZ, NY, NX)。

    单元 x 方向最快（Fluent 的 HDF5 写出顺序），所以 reshape 是 (nz, ny, nx)。
    三套在用网格：
        1 mm   / nz6   30 万单元   (6, 50, 1000)
        0.5 mm / nz8   160 万单元  (8, 100, 2000)
        0.5 mm / nz10  200 万单元  (10, 100, 2000)
    推导依据是 nz 取哪个值能得到整数 nx、且 nx/ny 比例与域尺寸一致。
    """
    key = None
    for k in f['results/1']:
        if k.startswith('phase-'):
            try:
                n = f['results/1/%s/cells/SV_VOF/1' % k].shape[0]
                key = n
                break
            except KeyError:
                continue
    if key is None:
        raise SystemExit('找不到任何 phase 的 SV_VOF，无法推导网格')
    candidates = [(6, 50, 1000), (8, 100, 2000), (10, 100, 2000),
                  (6, 100, 500), (6, 50, 500), (4, 50, 1000)]
    for nz, ny, nx in candidates:
        if nz * ny * nx == key:
            return nz, ny, nx, key
    raise SystemExit(
        '%d 个单元对不上任何已知网格（%s）。'
        '请用 --grid nz,ny,nx 显式指定，别硬猜——猜错会静默得到 α=0.5 的平线。'
        % (key, ', '.join('%d,%d,%d' % c for c in candidates)))


def read_field(f, key, grid):
    nz, ny, nx = grid
    try:
        return f[key][:].reshape(nz, ny, nx).astype(np.float64)
    except Exception:
        return None


def flow_time(f):
    """flow-time 在 settings/Data Variables 的第一条。

    **必须 decode('latin-1')**：那是 HDF5 的固定长度字符串，按 utf-8 解会抛异常。
    """
    try:
        dv = f['settings/Data Variables'][()][0].decode('latin-1')
        m = re.search(r'\(flow-time ([-0-9.eE+]+)\)', dv)
        return float(m.group(1)) if m else float('nan')
    except Exception:
        return float('nan')


def pick_slurry_phase(f, grid):
    """挑出「浆」那一相的 VOF 场。

    坑：HDF5 里 phase 编号与 Fluent 界面上的编号**差一位**：
        phase-1 = mixture（U/V/W/P/UDS_0，没有 VOF）
        phase-2 = 主相（水，998.2）
        phase-3 = 次相（浆，1258.0）
    所以不能按块名硬取 phase-3，正确做法是**按入口段的 VOF 含量认**：
    入口 20 列平均 > 0.5 的那一相就是被灌进来的浆。
    """
    cands = {}
    for k in f['results/1']:
        if not k.startswith('phase-'):
            continue
        v = read_field(f, 'results/1/%s/cells/SV_VOF/1' % k, grid)
        if v is not None:
            cands[k] = v
    for k, v in cands.items():
        if v[:, :, :20].mean() > 0.5:
            return v, k, cands
    raise SystemExit('NO SLURRY PHASE —— 入口段没有哪一相的 VOF>0.5，'
                     '检查是不是读错了帧或域方向反了；候选：%s' % list(cands))


def metrics(a, grid, b):
    nz, ny, nx = grid
    dx = LENGTH / nx
    dy = WIDTH / ny
    xs = np.arange(nx) * dx * 1e3

    pa = a.mean(axis=(0, 1))          # 断面平均（对 z 与 y 求平均）
    idx = np.where(pa > 0.5)[0]
    front = float(xs[idx.max()]) if idx.size else 0.0

    g = a > 0.5
    lead = 0.0
    for j in range(nx - 1, -1, -1):
        if g[:, :, j].any():
            lead = float(xs[j])
            break

    # L_eq = 浆占据的体积 / (开度 × 宽度)，换算成 mm。
    # 这是「阈值计数口径」：只数 α>0.5 的单元，不做亚格插值。
    # 与 Σα 口径差 0.2–0.45%，写报告时必须注明用的是哪一个。
    #
    # 量纲要顺着走一遍（这里错过一次，差 1000 倍）：
    #   g.sum()                            元       单元个数
    #   × dx × dy × (b/nz)                 m³      每个单元的体积（dz 由开度/层数推出）
    #   × 1e9                              mm³
    #   ÷ (b_mm × W_mm)                    mm      断面面积（**两个都换成 mm**）
    # WIDTH 存的是 m（0.05），所以这里必须 ×1e3 换成 50.0 mm。
    leq = g.sum() * dx * dy * (b / nz) * 1e9 / ((b * 1e3) * (WIDTH * 1e3))

    return front, lead, leq


def main(argv):
    grid_override = None
    b_override = None
    files = []
    i = 0
    while i < len(argv):
        if argv[i] == '--grid':
            grid_override = tuple(int(x) for x in argv[i + 1].split(','))
            i += 2
        elif argv[i] == '--b':
            b_override = float(argv[i + 1])
            i += 2
        elif argv[i] in ('-h', '--help'):
            print(__doc__)
            return
        else:
            files.append(argv[i])
            i += 1

    if not files:
        raise SystemExit('需要至少一个帧文件。用法见 --help')

    print('%-10s %6s %8s %8s %8s %8s %8s %8s'
          % ('tag', 't/s', 'front', 'lead', 'L_eq', 'phiM', 'mu_m', 'alpha_in'))
    for p in files:
        with h5py.File(p, 'r') as f:
            grid = grid_override or detect_grid(f)[:3]
            a, used, _ = pick_slurry_phase(f, grid)
            phi = read_field(f, 'results/1/phase-1/cells/SV_UDS_0/1', grid)
            mu = None
            for k in f['results/1']:
                if not k.startswith('phase-'):
                    continue
                m1 = read_field(f, 'results/1/%s/cells/SV_MU_LAM/1' % k, grid)
                # 浆相的表观黏度被 UDF 覆盖（>1e-3 量级），水相是 1.003e-3。
                if m1 is not None and m1[:, :, :20].mean() > 0.001:
                    mu = m1
                    break
            t = flow_time(f)

        b = b_override if b_override is not None else B.get(btag(p), DEFAULT_B)
        front, lead, leq = metrics(a, grid, b)
        g = a > 0.5
        phi_m = float(phi.max()) if phi is not None else float('nan')
        mu_m = float(mu[g].mean()) if (mu is not None and g.any()) else float('nan')
        print('%-10s %6.2f %8.1f %8.1f %8.1f %8.3f %8.2f %8.3f'
              % (os.path.basename(p).split('_t')[0], t, front, lead, leq,
                 phi_m, mu_m, a[:, :, :20].mean()), flush=True)


if __name__ == '__main__':
    main(sys.argv[1:])
