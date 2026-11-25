# -*- coding: utf-8 -*-
"""独立复算：从存盘帧重算亚格插值前锋速度，不采信任何文档/脚本自报的数字。

为什么单独有这个脚本（而不是直接用 summarize-frames.py）：
    summarize-frames.py 给的是**整数索引基**的 front（`xs[idx.max()]`），
    分辨率就是一个单元（1 mm 网格 ⇒ 1 mm，0.5 mm 网格 ⇒ 0.5 mm）。
    判"停住了没有"要看 0.1 mm 量级的位移，索引基根本不够用——
    亚格插值把分辨率提到约 0.05 mm，才能分辨"末段还在走 0.3 mm"这种事实。

    实例：某算例最后 0.6 s（t = 8.4 → 9.0），整数索引基显示"跳了 1 格（+0.5 mm）"，
    亚格插值实走 **+0.3036 mm ⇒ 平均 0.5061 mm/s**；末 0.2 s（8.8 → 9.0）单区间
    是 0.0882 mm / 0.4412 mm/s。索引基把 0.3036 显示成 0.5，差 65%。
    （两个速率都真，但别把 0.4412 当 0.6 s 的平均率——脚本自己会按每段 dt 分别算。）

用法：
    python subgrid-front.py <帧1> <帧2> ... [--grid nz,ny,nx] [--no-plot]

输出：逐帧 front 值 + 相邻帧的位移与速度（速度默认按帧间 flow-time 差算，
      不再假设"帧间隔一定是 0.1 s"——续算/改 dt 之后这个假设会静默错）。

亚格公式（单元中心基）：
    j = 断面平均 α 最后一次 > 0.5 的单元下标
    frac = (α_j − 0.5) / (α_j − α_{j+1})
    x = ((j + frac) + 0.5) · Δx

注意 +0.5：这是**单元中心**基。Fluent 的 x 原点在域中心（−500…+500 mm），
索引坐标原点在入口（0…1000 mm），两者差 500 mm（原型域差 125 mm）。
本脚本输出的是**索引基**（入口为 0），与报告里的"推进距离"一致。
"""
import sys
import os
import re

import h5py
import numpy as np

# E3：Windows 控制台默认 GBK，打印中文/箭头（⇒、→、γ̇）会抛
#   UnicodeEncodeError: 'gbk' codec can't encode character '\u21d2'
# 这个错误会被上游 try 吞掉、看起来像"脚本自己崩了"的假失败。
# 统一在入口 reconfigure 掉，比每处 print 加 try 可靠。
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

LENGTH = 1.0
WIDTH = 0.05

GRIDS = [(6, 50, 1000), (8, 100, 2000), (10, 100, 2000),
         (6, 100, 500), (6, 50, 500), (4, 50, 1000)]


def detect_grid(f):
    n = None
    for k in f['results/1']:
        if k.startswith('phase-'):
            try:
                n = f['results/1/%s/cells/SV_VOF/1' % k].shape[0]
                break
            except KeyError:
                continue
    if n is None:
        raise SystemExit('找不到任何 phase 的 SV_VOF')
    for nz, ny, nx in GRIDS:
        if nz * ny * nx == n:
            return nz, ny, nx
    raise SystemExit('%d 个单元对不上已知网格，请用 --grid 显式指定' % n)


def load(path, grid=None):
    nz, ny, nx = grid or (0, 0, 0)
    with h5py.File(path, 'r') as f:
        if not grid:
            nz, ny, nx = detect_grid(f)
        a = None
        for k in f['results/1']:
            if not k.startswith('phase-'):
                continue
            try:
                v = f['results/1/%s/cells/SV_VOF/1' % k][:].reshape(nz, ny, nx)
            except Exception:
                continue
            # 入口 20 列平均 >0.5 ⇒ 这就是被灌进来的浆相
            if v[:, :, :20].mean() > 0.5:
                a = v.astype(np.float64)
                break
        if a is None:
            raise SystemExit('%s: NO SLURRY PHASE' % os.path.basename(path))
        dv = f['settings/Data Variables'][()][0].decode('latin-1')
        m = re.search(r'\(flow-time ([-0-9.eE+]+)\)', dv)
        t = float(m.group(1)) if m else float('nan')
    return a, t, (nz, ny, nx)


def front_sub(a, nx):
    """亚格插值前锋位置（mm，索引基，单元中心）。"""
    dx = LENGTH / nx
    pa = a.mean(axis=(0, 1))
    idx = np.where(pa > 0.5)[0]
    if idx.size == 0:
        return 0.0
    j = int(idx.max())
    if j + 1 >= nx:
        return float(nx * dx * 1e3)
    a1, a2 = pa[j], pa[j + 1]
    frac = 0.0 if a2 == a1 else (a1 - 0.5) / (a1 - a2)
    return float(((j + frac) + 0.5) * dx * 1e3)


def main(argv):
    grid = None
    files = []
    i = 0
    while i < len(argv):
        if argv[i] == '--grid':
            grid = tuple(int(x) for x in argv[i + 1].split(','))
            i += 2
        elif argv[i] in ('-h', '--help'):
            print(__doc__)
            return
        elif argv[i] == '--no-plot':
            i += 1
        else:
            files.append(argv[i])
            i += 1

    if len(files) < 2:
        raise SystemExit('需要至少两个帧才能算速度。用法见 --help')

    xs, ts = [], []
    for p in files:
        a, t, g = load(p, grid)
        x = front_sub(a, g[2])
        xs.append(x)
        ts.append(t)
        print('%-46s t=%7.4f s  front_sub = %9.4f mm'
              % (os.path.basename(p), t, x))

    print()
    print('%-46s %10s %10s %10s' % ('区间', 'dt/s', 'dx/mm', 'v/(mm/s)'))
    for k in range(len(xs) - 1):
        dt = ts[k + 1] - ts[k]
        dx = xs[k + 1] - xs[k]
        v = dx / dt if dt else float('nan')
        label = '%s → %s' % (('%g' % ts[k]), ('%g' % ts[k + 1]))
        print('%-46s %10.4f %10.4f %10.4f' % (label, dt, dx, v))

    if len(xs) >= 2:
        span = ts[-1] - ts[0]
        print()
        print('总位移 %.4f mm / 总时长 %.2f s ⇒ 平均 %.4f mm/s'
              % (xs[-1] - xs[0], span, (xs[-1] - xs[0]) / span if span else float('nan')))
        # 停住判据见 references/postproc-metrics.md：
        # 连续 ≥3 帧（每帧间隔 0.1 s）亚格前锋变化 <0.1 mm ⇒ 判停住。
        print('停住判据：连续 ≥3 帧、每帧亚格前锋变化 < 0.1 mm（≈1 mm/s）')


if __name__ == '__main__':
    main(sys.argv[1:])
