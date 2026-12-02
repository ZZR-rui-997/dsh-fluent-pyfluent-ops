# dsh-fluent-pyfluent-ops

一个 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) bundle，只带一个技能：
**`fluent-pyfluent-ops`**——在 Windows 上用 PyFluent 驱动 ANSYS Fluent 的现场笔记。

它不是 API 手册，也不是教程。它记的是**真正吃掉过时间的失败模式**：哪种启动握手才稳定、
什么顺序能避开 `the object is not active`、怎么判断算例是在收敛还是悄悄卡住、
代理窗口关掉后 Fluent 变成孤儿进程怎么办，以及十二条 Windows 环境坑与修法。

## 里面有什么

```
skills/fluent-pyfluent-ops/
├── SKILL.md                       入口：何时加载、十条铁律、标准流程、坑速查表
├── references/
│   ├── api-traps.md               启动握手 / 状态机 / Courant 与 dt / 坐标口径（附证据）
│   ├── run-sha-production.md      生产入口：守卫链、预检、判据、续算、分段存帧
│   ├── udf-age-transport.md       UDS 龄期场 + 时变黏度 UDF：编译、挂载、守恒
│   ├── env-traps-windows.md       E1–E12：schtasks 长跑守护、清僵尸、编码、日志
│   ├── postproc-metrics.md        停距指标、"停住没有"判据、跨网格比较取材
│   ├── vof-setup-checklist.md     VOF 设置顺序与自检清单
│   ├── result-hdf5.md             .dat.h5 结构、相索引、常用导出量
│   ├── audits.md                  能抓错的判据、理论-实测对照纪律
│   ├── gui-fluent-ops.md          PyFluent 连不上时用提权脚本点 Fluent 界面：配方与坑
│   └── mcp-tools.md               ansys-fluent MCP 工具分组、只读纪律、已知缺陷
└── scripts/
    ├── summarize-frames.py        逐帧 front / lead / L_eq / φ_max / 黏度，自动推网格
    ├── subgrid-front.py           亚格前锋位置（约 0.05 mm 分辨率），用于判"停住没有"
    └── kill-fluent-orphans.ps1    用 WMI Terminate 清孤儿（有硬拦截，绝不动 ansyslmd.exe）
```

## 安装

**作为 bundle（推荐）**：让 DeepSeek Harness 直接指向这个包目录——`插件 → Add plugin` 选这个文件夹；
等它进了插件市场后也可以从市场装。bundle 的 Host 半用 `ctx.skills.register()` 注册技能，
所以包装在哪里都能用。

**作为普通 skill**：如果你只想要技能本体，把目录复制到 skills 根目录即可，不需要 bundle。

```powershell
Copy-Item -Recurse .\skills\fluent-pyfluent-ops "$env:USERPROFILE\.dsh\skills\fluent-pyfluent-ops"
```

## 什么时候会被读

只要任务沾 Fluent：启动或连接 PyFluent、搭 VOF / 多相 / 非牛顿算例、挂 UDS 或编译 UDF、
长跑与断点续算、判断"算例是不是卡住了""两套网格能不能比"、读 `.cas.h5` / `.dat.h5`，
或报 `WinError 740`、`Stream removed`、`Insecure gRPC mode`、`the object is not active`，
技能就会要求先读它再动手。

## 如实说明的限制

- **冻结快照**：写作时对标 Fluent **v251 / Windows**。PyFluent 的连接参数在小版本之间会变，
  文中关键处会注明"哪一版"，但**没有人持续跟进新版本**。欢迎 issue / PR，也欢迎接手维护。
- **Windows 优先**：环境那一章全是 Windows（schtasks、WMI、GBK 控制台）；Fluent 侧的章节与平台无关。
- **数字都是示例**：文中的秒/步、m/s、Pa、mm、行数都来自**作者一台机器上的一个算例**，
  只用来说明量级与比值，不能当常量引用。要在你自己算例上重测再引用。
- **不含厂商文件**：本仓库不带 Fluent 安装、许可证或算例数据，脚本只读你自己产出的文件。

## 怎么用

先读 `SKILL.md`，再顺着里面的"什么时候读"指针进 `references/`。
`SKILL.md` 的坑速查表是最快的入口：现象 → 原因 → 做法。
如果文档与盘上事实冲突，**信盘上事实**，并按"维护本 skill"那节改它。

## 许可

MIT，见 [LICENSE](LICENSE)。随包附带的第三方材料及其许可证见 [THIRD_PARTY.md](THIRD_PARTY.md)。技能正文是中文（为中文用户写的）；脚本与注释是中英混排。