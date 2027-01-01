# Fluent 标准流程详细命令与代码块（SKILL.md 全文）

> 来源：自本 skill `SKILL.md` 外移（2027-01-01 J18 渐进披露瘦身，以下原文逐字完整保留，未删减任何判据/命令）。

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
