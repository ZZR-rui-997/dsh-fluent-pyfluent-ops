# GUI 直接操作 Fluent（提权注入路线）——什么时候用、坑在哪

**适用**：PyFluent 会话连不上 / MCP 探针够不着、但需要在 Fluent 界面上确认状态或演示操作时，
走「提权 PowerShell 物理点击 + 截图验证」路线。**本路线只做只读/演示动作，绝不点 Calculate**——
生产算例在跑时连窗口都别抢焦点（先查 `<transcript>.txt` 的 mtime 确认算例活着，做完再查一次）。

**为什么 PyFluent 连不上时才用它**：Fluent 主进程是**提权（High integrity）**运行的，
Medium 完整性的 shell/Python 对它做 UI 注入会被 **UIPI 静默丢弃**——不报错、不生效，
截图都没变化。所以整条链路必须在提权进程里跑。

> 占位符：`<gui-script>.ps1` 注入式点击脚本、`<gui-log-dir>` 日志与截图目录、
> `<base-case>.cas.h5` 基础 case、`<transcript>.txt` Fluent 的 transcript 文件名。
> 以下坐标为示例机器（1920×1080 物理像素）实测，仅作量级参考，你的窗口会不同。

## 链路配方（2026-11-28 实战打通，`<gui-log-dir>` 系列日志）

1. **提权启动**：`Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile',
   '-ExecutionPolicy','Bypass','-WindowStyle','Hidden','-File',<gui-script>.ps1 -Wait`（用户点 UAC）。
   ⚠ 提权 + Hidden 意味着 **stdout 看不见**——诊断输出必须在脚本里**写文件**（`Tee`/`Out-File`），
   否则失败时什么都拿不到。
2. **DPI**：提权进程默认 DPI-unaware，注入坐标被缩放 1.25²≈1.56 倍，点哪儿都偏。
   脚本开头 `SetProcessDpiAwareness(2)`，之后**全用物理像素**（示例机 1920×1080 物理；
   截图裁剪窗口 rect 也是物理 px）。
3. **点击**：`SetCursorPos` + `mouse_event(0x0002/0x0004)`，按下/抬起间隔 60 ms。
   截图 `CopyFromScreen` 落盘后 **比对 sha256** 判断有没有生效——「点击执行了 EXIT=0」
   不等于「界面变了」（Ribbon 切 tab 曾连点 5 次截图哈希纹丝不动）。
4. **键盘**：`VkKeyScan` + `keybd_event` 逐字符（12–15 ms 间隔），`\` `:` 走 shift 组合键；
   重打前 `Ctrl+A` 全选；`Enter` 0x0D；`Esc` 0x1B。

## 对话框三坑（Select File / File→Read→Case）

- **autocomplete 下拉会挡确认**：键入路径后弹出建议下拉，直接**点建议行本身 = 选定并确认一步到位**；
  先 Esc 再点 OK 反而把输入框清空（Esc 清掉的不止下拉，还有输入内容）。
- **Read→Case 强制 CFF**：legacy `.msh` 键进去会报
  `File "...msh.h5" not found!`——对话框把文件名**追加 .h5** 后再找。要读 legacy 网格
  走 TUI `read-mesh`（但见下一条）或先在 PyFluent 里转 CFF。
- **TUI console 不接受注入**：点 console 区再逐字符键入 `/file/read-mesh ...` + Enter，
  **零输出零变化**（console 输入行吃不到合成按键，也不支持 Ctrl+V 粘贴）。
  GUI 路线读网格此路不通，读 case 没问题。

## 成功案例（可复跑）

读真 case `<base-case>.cas.h5`（示例 12,784,410 B）：
`File (55,61) → Read (90,100) → Case (300,131) → Ctrl+A 重打路径 → 点 autocomplete 建议行 (730,610) → OK (1237,583)`。
标题栏变为 `<base-case> ... [3d, dp, pbns, vof, lam, transient, 2-processes]`，
Outline View 出现完整树，Console 列出全部相边界。

**坐标表（1920×1080 物理，Fluent 主窗 rect (0,0)-(1746,965)）**：

| 目标 | 物理坐标 |
|---|---|
| File 菜单 | (55,61) |
| Read | (90,100) |
| Read 子菜单 Mesh… / Case… | (300,105) / (300,131) |
| Select File 输入框 / OK / Cancel | (899,583) / (1237,583) / (1235,655) |
| Error 弹窗 OK | (1106,527) 或 (1073,527) |
| autocomplete 建议首行 | (730,610) |
| Console tab | ≈(1120,938) |

⚠ 坐标会随窗口位置/缩放/版本漂移——**每次先截全屏核对再点**，别拿这张表当永久值；
OK 按钮几何中心要按截图现算（曾有点在按钮下方 11px 空隙上扑空的案例）。

## 现成脚本（`<gui-log-dir>` 同目录，可复制改参数）

一组 `<gui-script>.ps1` 分工：单点点击 / 菜单+对话框+键入全流程 / **成功读 case 版（首选模板）** /
Ctrl+A 重打 / Esc+OK / 关 Error 弹窗 / TUI 键入（**验证无效**）。
日志与截图同目录，按批次编号命名，便于"哪一步没变"回溯。

## 纪律

- 生产算例运行期**不抢焦点、不点 Calculate**；开始前/结束后各查一次 `<transcript>.txt` mtime。
- 每步动作后截图比对哈希，**没变化就别信"执行了"**。
- 注入路线是演示/救急用的旁路；正经设置算例仍走 PyFluent（原型脚本）或 MCP 探针——
  GUI 点击没有守卫链，点错就是真点。