# kill-fluent-orphans.ps1 -- 清理残留 Fluent 进程
#
# 为什么需要这个脚本：
#   Stop-Process / taskkill 对这些进程一律 Access denied —— Fluent 由 fluent.exe 的
#   manifest 提权启动，而本 shell 通常是 Medium 完整性，杀不动。唯一有效的是
#   WMI Invoke-CimMethod -MethodName Terminate（它走的是 WMI 服务，不受完整性限制）。
#
# 用法：
#   # 1) 先空跑，看清会杀谁（不杀任何进程）
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\kill-fluent-orphans.ps1 -WhatIf
#   # 2) 确认清单没问题再真杀
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\kill-fluent-orphans.ps1
#
# 参数：
#   -WhatIf   只列出将被终止的进程（含 pid / 命令行 / 提交内存），一个都不杀。
#              2026-11-24 起默认行为不变（不给 -WhatIf 就是真杀），但请养成先空跑的习惯。
#
# 三条硬规矩（踩过）：
#   1. 进程名**必须带 .exe** —— Win32_Process.Name 本来就带后缀，写成 'cx2510'
#      匹配不到任何东西，而且会静默返回 0 个（看着像"已经清干净了"）。
#   2. **绝不可杀 ansyslmd.exe** —— 那是 FlexNet 许可证服务，
#      杀掉之后所有 Fluent 都起不来（报 license 错误），要重启服务才能恢复。
#      本脚本的白名单里没有它，且下面有一道硬拦截。
#   3. 别在算例正在跑的时候跑这个脚本 —— 它会连正在用的 cx2510 一起杀。
#      先判断"这台机器上到底该不该有一个 Fluent"，再决定要不要执行。
#   注：cortex.exe 在 v251 里不存在（全树搜不到），留着无害；实跑进程是
#       1 × cx2510.exe + N × fl_mpi2510.exe。

param(
    [switch]$WhatIf
)

$names = @('cx2510.exe', 'fl_mpi2510.exe', 'fluent.exe', 'ansyscl.exe')

# 硬拦截：这些名字出现在白名单里就是写错了，宁可中止也不能杀。
$never = @('ansyslmd.exe', 'lmgrd.exe', 'flexnet', 'ansysli_server.exe')
foreach ($n in $names) {
    if ($never -contains $n) {
        throw "白名单里出现 $n —— 这是许可证服务，杀它会废掉整机 Fluent。中止。"
    }
}

# 杀之前先记 commit / 可用内存，杀完再记一次 —— 用来确认"清僵尸真的把内存还回来了"。
# 只看进程数下降是不够的：僵尸的私有 commit 要等父进程死后才释放。
$o = Get-CimInstance Win32_OperatingSystem
"commit before: {0:N2} GB" -f (($o.TotalVirtualMemorySize - $o.FreeVirtualMemory) / 1MB)

$procs = @(Get-CimInstance Win32_Process | Where-Object { $names -contains $_.Name })
"found {0}" -f $procs.Count

if ($WhatIf) {
    # 空跑：只报清单，不做任何终止动作。
    foreach ($p in $procs) {
        $mb = if ($p.WorkingSetSize) { [math]::Round($p.WorkingSetSize / 1MB, 1) } else { 0 }
        $cmd = if ($p.CommandLine) { $p.CommandLine } else { '<no cmdline: 提权进程，Medium 完整性读不到>' }
        if ($cmd.Length -gt 150) { $cmd = $cmd.Substring(0, 150) + ' ...' }
        "  [would kill] pid={0,-6} name={1,-16} ws={2,7} MB" -f $p.ProcessId, $p.Name, $mb
        "               cmd: {0}" -f $cmd
    }
    ""
    "** WhatIf 模式：上面 {0} 个进程一个都没动。去掉 -WhatIf 才会真杀。 **" -f $procs.Count
    exit 0
}

$ok = 0; $fail = 0
foreach ($p in $procs) {
    try {
        $r = Invoke-CimMethod -InputObject $p -MethodName Terminate -ErrorAction Stop
        if ($r.ReturnValue -eq 0) { $ok++ } else { $fail++ }
    } catch { $fail++ }
}

Start-Sleep -Seconds 4
# fail 多为父进程死后连带退出（进程已不存在，Terminate 返回非 0），一般不是真问题。
"terminated ok={0} fail(fail 多为父进程死后连带退出)={1}" -f $ok, $fail
"remaining: " + @(Get-CimInstance Win32_Process | Where-Object { $names -contains $_.Name }).Count

$o2 = Get-CimInstance Win32_OperatingSystem
"commit after: {0:N2} GB ; RAM free: {1:N2} GB" -f (($o2.TotalVirtualMemorySize - $o2.FreeVirtualMemory) / 1MB), ($o2.FreePhysicalMemory / 1MB)
