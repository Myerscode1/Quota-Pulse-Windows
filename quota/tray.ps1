param(
    [switch]$Probe,
    [switch]$TypeB,
    [ValidateRange(1,2147483647)][int]$PetPid,
    [ValidatePattern('^Local\\QuotaPulseStop-[0-9a-fA-F]{32}$')][string]$StopName
)
if ($PSBoundParameters.ContainsKey('PetPid') -ne $PSBoundParameters.ContainsKey('StopName')) {
    throw 'PetPid and StopName must be supplied together.'
}
if (-not $PetPid -and -not $Probe) {
    $launcher = Join-Path (Split-Path -Parent $PSScriptRoot) 'start.cmd'
    Start-Process -FilePath $launcher -WindowStyle Hidden
    return
}
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$parentProcess = $stopEvent = $watchTimer = $timer = $null
$icon = $menu = $singleInstance = $null
$quotaMap = $quotaView = $null
$script:quotaRevision = 0
$script:windowProcess = $script:drawnIcon = $null
try {
if ($PetPid) {
    $stopEvent = [Threading.EventWaitHandle]::OpenExisting($StopName)
    $parentProcess = [Diagnostics.Process]::GetProcessById($PetPid)
    [void]$parentProcess.Handle
    if ($parentProcess.HasExited -or $stopEvent.WaitOne(0)) { return }
}
$createdNew = $false
$singleInstance = New-Object Threading.Mutex($true, 'Local\CodexMeterTray', [ref]$createdNew)
if (-not $createdNew) { return }
if ($TypeB -and $PetPid) {
    $quotaMap = [IO.MemoryMappedFiles.MemoryMappedFile]::CreateOrOpen($StopName + '-Quota', 1024)
    $quotaView = $quotaMap.CreateViewAccessor()
}

$folder = $PSScriptRoot
$pythonFolder = Join-Path $env:USERPROFILE 'AppData\Local\Programs\Python\Python314'
$bundled = Join-Path (Split-Path -Parent $folder) 'runtime'
if ($TypeB -and (Test-Path -LiteralPath (Join-Path $bundled 'pythonw.exe'))) {
    $pythonFolder = $bundled
}
$python = Join-Path $pythonFolder 'pythonw.exe'
$pythonConsole = Join-Path $pythonFolder 'python.exe'
$script = Join-Path $folder 'CodexMeter.pyw'
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Text = 'StellaQuota'
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$show = $menu.Items.Add('显示额度')
$refresh = $menu.Items.Add('刷新托盘额度')
$quit = $menu.Items.Add('退出 StellaQuota')
$icon.ContextMenuStrip = $menu
$script:windowProcess = $null
$script:drawnIcon = $null
$notified = @{}
$modePath = Join-Path $env:LOCALAPPDATA 'CodexMeter\tray-mode.txt'
$modeLabels = [ordered]@{
    dual = '双圆环'
    short = '只显示五小时'
    weekly = '只显示每周'
    auto = '自动显示剩余最少的一项'
}
if ($TypeB) { $modeLabels['logo'] = '三态 Logo' }
$savedMode = Get-Content -LiteralPath $modePath -TotalCount 1 -ErrorAction SilentlyContinue
$script:displayMode = if ($savedMode -and $modeLabels.Contains($savedMode)) { $savedMode } else { 'dual' }
$languagePath = Join-Path $env:LOCALAPPDATA 'CodexMeter\language.txt'
function Test-English {
    (Get-Content -LiteralPath $languagePath -TotalCount 1 -ErrorAction SilentlyContinue) -eq 'en'
}
$englishModeLabels = @{
    dual = 'Dual rings'; short = '5-hour only'; weekly = 'Weekly only'; auto = 'Lowest remaining'; logo = 'Status logo'
}
$menu.add_Opening({
    $english = Test-English
    $show.Text = if ($english) { 'Open panel (single click)' } else { '打开面板（单击托盘图标）' }
    $refresh.Text = if ($english) { 'Refresh tray quota' } else { '刷新托盘额度' }
    $quit.Text = if ($english) { 'Quit StellaQuota' } else { '退出 StellaQuota' }
    $modeMenu.Text = if ($english) { 'Tray display' } else { '托盘显示模式' }
    foreach ($choice in $modeMenu.DropDownItems) {
        $choice.Text = if ($english) { $englishModeLabels[$choice.Tag] } else { $modeLabels[$choice.Tag] }
    }
})
$modeMenu = New-Object System.Windows.Forms.ToolStripMenuItem('托盘显示模式')
$menu.Items.Insert(2, $modeMenu)
foreach ($mode in $modeLabels.Keys) {
    $item = $modeMenu.DropDownItems.Add($modeLabels[$mode])
    $item.Tag = $mode
    $item.Checked = $mode -eq $script:displayMode
    $item.add_Click({
        param($sender, $eventArgs)
        $script:displayMode = $sender.Tag
        foreach ($choice in $modeMenu.DropDownItems) {
            $choice.Checked = $choice.Tag -eq $script:displayMode
        }
        try {
            [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($modePath)) | Out-Null
            [IO.File]::WriteAllText($modePath, $script:displayMode)
        } catch {
            Show-PulseNotice 'StellaQuota' '无法保存托盘显示模式'
        }
        Update-MeterIcon
    })
}

if ($TypeB) {
    $petToggle = New-Object System.Windows.Forms.ToolStripMenuItem('隐藏桌宠')
    $petToggle.Name = 'companion'
    $menu.Items.Insert($menu.Items.IndexOf($quit),$petToggle)
    $menu.add_Opening({
        $hiddenPet = $script:quotaStatus.pet_visible -eq $false
        $petToggle.Tag = if ($hiddenPet) { 1 } else { 2 }
        $petToggle.Enabled = $null -ne $quotaView
        $petToggle.Text = if (Test-English) {
            if ($hiddenPet) { 'Show companion' } else { 'Hide companion' }
        } elseif ($hiddenPet) { '显示桌宠' } else { '隐藏桌宠' }
    })
    $petToggle.add_Click({
        if ($quotaView) { $quotaView.Write(10, [byte]$petToggle.Tag) }
    })
    try {
        . (Join-Path $folder 'tray-menu.ps1')
        $menuSkin = New-Object PulseMenuRenderer
        $quit.Name = 'quit'
        $modeMenu.Name = 'display'
        $refresh.Name = 'refresh'
        $menu.Items.Insert($menu.Items.IndexOf($quit),[Windows.Forms.ToolStripSeparator]::new())
        $menu.add_Opening({
            $light = $false
            try {
                $settings = Get-Content -Raw -LiteralPath (Join-Path $env:LOCALAPPDATA 'CodexMeter\type-b.json') -ErrorAction Stop | ConvertFrom-Json
                $light = $settings.theme -eq 'light'
            } catch {}
            $menuSkin.Apply($menu, $modeMenu.DropDown, $light, (Test-English))
        })
    } catch {
        if ($Probe) { Write-Output "Menu style unavailable: $($_.Exception.Message)" }
    }
    try { . (Join-Path $folder 'tray-hover.ps1') } catch {
        $script:tipMode = 'native'
        if ($Probe) { Write-Output "Preview unavailable: $($_.Exception.Message)" }
    }
}
function Update-TooltipText {
    if ($TypeB -and $script:tipMode -eq 'custom') { $icon.Text = '' }
    else { $icon.Text = $script:nativeText }
}

function Show-PulseNotice($heading, $body, $metric='', $usage='', $estimate='', $target='') {
    $card = $script:pulseNotice
    if ($TypeB -and $card) {
        try {
            $theme = if ($script:quotaStatus.theme -eq 'light') { 'light' } else { 'dark' }
            $card.Light = $theme -eq 'light'
            $card.Heading = $heading
            $card.Body = $body
            $card.Metric = $metric
            $card.Usage = $usage
            $card.Estimate = $estimate
            $card.Tag = $null
            if ($target -is [string] -and $target -cmatch '\Acodex://threads/[a-fA-F0-9]{8}(-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}\z') {
                $card.Tag = $target
                $card.ActionLabel = if (Test-English) { 'Open chat ↗' } else { '打开对话 ↗' }
            } else {
                $card.ActionLabel = if (Test-English) { 'Open panel ↗' } else { '打开面板 ↗' }
            }
            $path = Join-Path $folder "..\type_b\brand\$theme-normal.png"
            $source = [Drawing.Image]::FromFile($path)
            try {
                if ($card.Mark) { $card.Mark.Dispose() }
                $card.Mark = [Drawing.Bitmap]::new($source)
            } finally { $source.Dispose() }
            $card.Present()
            return
        } catch { Write-Verbose 'Using native notification fallback' }
    }
    $icon.ShowBalloonTip(5000, 'StellaQuota', ("$body $metric" + [Environment]::NewLine + "$usage $estimate").Trim(),
                         [System.Windows.Forms.ToolTipIcon]::Info)
}

function Send-LowQuotaNotice($status) {
    if ($TypeB) {
        try {
            $preferences = Get-Content -Raw -LiteralPath (Join-Path $env:LOCALAPPDATA 'CodexMeter\type-b.json') -ErrorAction Stop | ConvertFrom-Json
            if ($preferences.quiet) { return }
        } catch {}
    }
    if (-not $icon.Visible) { return }
    $messages = foreach ($field in @('five_hour', 'weekly')) {
        $remaining = $status.$field
        $reset = $status.("${field}_reset")
        if ($null -eq $remaining -or $remaining -gt 10 -or -not $reset) { continue }
        if ($notified[$field] -eq $reset) { continue }
        $notified[$field] = $reset
        $label = if ($field -eq 'five_hour') { '5-hour' } else { 'Weekly' }
        if ($TypeB -and -not (Test-English)) {
            $label = if ($field -eq 'five_hour') { '5 小时' } else { '每周' }
            "$label 剩余 $remaining%"
        } else { "$label quota: $remaining% remaining" }
    }
    if ($messages) {
        $heading = if (Test-English) { 'Low quota' } else { '额度提醒' }
        Show-PulseNotice $heading ($messages -join ' · ')
    }
}

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class IconHandle {
    [DllImport("user32.dll")]
    public static extern bool DestroyIcon(IntPtr handle);
    [DllImport("user32.dll")]
    public static extern bool ShowWindowAsync(IntPtr handle, int command);
    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr handle);
}
'@

function Format-QuotaTooltip($label, $remaining, $reset) {
    if ($null -eq $remaining) { if (Test-English) { return "$label unavailable" }; return "$label 暂无数据" }
    if (-not $reset) { return "$label $remaining%" }
    $now = [DateTimeOffset]::Now.ToUnixTimeSeconds()
    $minutes = [int][Math]::Ceiling([Math]::Max(0, $reset - $now) / 60)
    $hours = [int][Math]::Floor($minutes / 60)
    if (Test-English) { return ("{0} {1}% · {2}h {3}m to reset" -f $label, $remaining, $hours, ($minutes % 60)) }
    return ("{0} {1}% · {2}小时{3}分后重置" -f $label, $remaining, $hours, ($minutes % 60))
}

function Draw-PulseLogo($graphics, $status) {
    $state = if ($status.logo -in 'active','low') { $status.logo } else { 'normal' }
    $light = Get-ItemPropertyValue -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize' -Name SystemUsesLightTheme -ErrorAction SilentlyContinue
    $theme = if ($light -eq 1 -or ($null -eq $light -and $status.theme -eq 'light')) { 'light' } else { 'dark' }
    $path = Join-Path $folder "..\type_b\brand\$theme-$state.png"
    # The first tile of every strip is the 64px Windows icon.
    $source = [Drawing.Image]::FromFile($path)
    try {
        $graphics.DrawImage($source, [Drawing.Rectangle]::new(0,0,64,64), 0,0,64,64, [Drawing.GraphicsUnit]::Pixel)
    } finally { $source.Dispose() }
}

function Update-MeterIcon {
    $fiveHour = $null
    $weekly = $null
    try {
        if ($TypeB) {
            # Session-local transport shared with type_b/quota_bridge.py.
            $status = [pscustomobject]@{}
            if ($quotaView) {
                $revision = $quotaView.ReadUInt32(0)
                $length = $quotaView.ReadInt32(4)
                if ($revision -gt 0 -and ($revision % 2) -eq 0 -and $length -gt 0 -and $length -le 1012) {
                    $bytes = New-Object byte[] $length
                    [void]$quotaView.ReadArray(12, $bytes, 0, $length)
                    if ($revision -ne $quotaView.ReadUInt32(0)) { return }
                    $status = [Text.Encoding]::ASCII.GetString($bytes) | ConvertFrom-Json
                } elseif ($icon.Visible) { return }
            }
            if (-not $status.observed) { $notified.Clear() }
        } else {
            $startInfo = New-Object System.Diagnostics.ProcessStartInfo
            $startInfo.FileName = $pythonConsole
            $startInfo.Arguments = '"' + $script + '" --status'
            $startInfo.UseShellExecute = $false
            $startInfo.CreateNoWindow = $true
            $startInfo.RedirectStandardOutput = $true
            $reader = [System.Diagnostics.Process]::Start($startInfo)
            try {
                $json = $reader.StandardOutput.ReadToEnd()
                $reader.WaitForExit()
                if ($reader.ExitCode -ne 0) { throw 'Unable to read quota' }
                $status = ConvertFrom-Json -InputObject $json
            } finally {
                $reader.Dispose()
            }
            if ($PetPid) {
                try { [Console]::Out.WriteLine('QUOTA_STATUS ' + $json.Trim()); [Console]::Out.Flush() } catch {}
            }
        }
        $fiveHour = $status.five_hour
        $weekly = $status.weekly
        $script:quotaStatus = $status
        Send-LowQuotaNotice $status
        $notice = $status.context_notice
        if ($TypeB -and $icon.Visible -and $notice.count -gt 0 -and $notice.at -ne $script:lastContextNotice) {
            $script:lastContextNotice = $notice.at
            if ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $notice.at -lt 15) {
                $en = Test-English
                $heading = if ($en) { 'Near compaction' } else { '上下文即将压缩' }
                if ($notice.count -gt 1) { $heading += " · $($notice.count)" }
                $title = if ($notice.chat) { $notice.chat } elseif ($en) { 'Local chat' } else { '本机对话' }
                $metric = if ($en) { "$($notice.left)% left" } else { "剩余 $($notice.left)%" }
                Show-PulseNotice $heading $title $metric $notice.usage $notice.estimate $notice.target
            }
        }
        $shortTip = Format-QuotaTooltip $(if (Test-English) { '5h' } else { '5 小时' }) $fiveHour $status.five_hour_reset
        $weeklyTip = Format-QuotaTooltip $(if (Test-English) { 'Week' } else { '每周' }) $weekly $status.weekly_reset
        $tip = "$shortTip | $weeklyTip"
        if ($TypeB) {
            $parts = foreach ($field in 'five_hour','weekly') {
                if ($field -eq 'five_hour' -and $status.plan_type -eq 'pro') { continue }
                $label = if ($field -eq 'five_hour') { '5h' } elseif (Test-English) { 'Week' } else { '周' }
                $v = $status.$field
                $valueText = if ($field -eq 'weekly' -and $status.weekly_unlimited) { '∞' } elseif ($null -eq $v) { '—' } else { "$v%" }
                $reset = $status.("${field}_reset")
                $timeText = if ($reset) { [DateTimeOffset]::FromUnixTimeSeconds([long]$reset).LocalDateTime.ToString('MM-dd HH:mm') }
                "$label $valueText $timeText".Trim()
            }
            $tip = $parts -join ' · '
        }
        $script:nativeText = $tip.Substring(0, [Math]::Min(63, $tip.Length))
    } catch {
        if ($PetPid -and -not $TypeB) {
            try { [Console]::Out.WriteLine('QUOTA_STATUS {}'); [Console]::Out.Flush() } catch {}
        }
        if ($Probe) { Write-Output "Read error: $($_.Exception.Message)" }
        $script:quotaStatus = $null
        $script:nativeText = if (Test-English) { 'StellaQuota | Waiting for quota data' } else { 'StellaQuota | 等待本地额度记录' }
    }
    Update-TooltipText
    if ($TypeB -and $script:preview -and $script:preview.Visible) { Show-Preview }
    $bitmap = New-Object System.Drawing.Bitmap(64, 64)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $graphics.Clear([System.Drawing.Color]::Transparent)
    $track = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(55, 60, 78)), 6
    $purple = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(168, 137, 250)), 6
    $blue = New-Object System.Drawing.Pen ([System.Drawing.Color]::FromArgb(115, 201, 244)), 6
    if ($TypeB) {
        $purple.Color = [Drawing.Color]::FromArgb(146,214,249)
        $blue.Color = [Drawing.Color]::FromArgb(193,180,255)
    }
    try {
        $mode = $script:displayMode
        if ($TypeB -and $mode -eq 'dual' -and $null -eq $fiveHour -and $null -ne $weekly) {
            $mode = 'weekly'
        }
        if ($TypeB -and $mode -eq 'logo') {
            try { Draw-PulseLogo $graphics $status }
            catch { $mode = 'auto' }
        }
        if ($mode -eq 'auto') {
            $mode = if ($null -eq $weekly -or ($null -ne $fiveHour -and $fiveHour -le $weekly)) { 'short' } else { 'weekly' }
        }
        if ($mode -notin 'dual','logo') {
            $value = if ($mode -eq 'short') { $fiveHour } else { $weekly }
            $pen = if ($mode -eq 'short') { $purple } else { $blue }
            $graphics.DrawArc($track, 9, 9, 46, 46, 0, 360)
            if ($null -ne $value) { $graphics.DrawArc($pen, 9, 9, 46, 46, -90, [single](360 * $value / 100)) }
        } elseif ($mode -eq 'dual') {
        $graphics.DrawArc($track, 17, 17, 30, 30, 0, 360)
        $graphics.DrawArc($track, 7, 7, 50, 50, 0, 360)
        if ($null -ne $fiveHour) { $graphics.DrawArc($purple, 17, 17, 30, 30, -90, [single](360 * $fiveHour / 100)) }
        if ($null -ne $weekly) { $graphics.DrawArc($blue, 7, 7, 50, 50, -90, [single](360 * $weekly / 100)) }
}
        $handle = $bitmap.GetHicon()
        $newIcon = [System.Drawing.Icon]::FromHandle($handle).Clone()
        $icon.Icon = $newIcon
        if ($script:drawnIcon) { $script:drawnIcon.Dispose() }
        $script:drawnIcon = $newIcon
        if ($quotaView -and $revision) {
            $script:quotaRevision = $revision
            # Acknowledge only after the shell has accepted the new icon.
            $quotaView.Write(9, [byte]($revision % 256))
        }
        [IconHandle]::DestroyIcon($handle) | Out-Null
    } finally {
        $track.Dispose(); $purple.Dispose(); $blue.Dispose()
        $graphics.Dispose(); $bitmap.Dispose()
    }
}

function Show-Meter {
    if ($script:pulseNotice) { $script:pulseNotice.Hide() }
    if ($TypeB -and $script:preview) { Hide-Preview }
    if ($script:windowProcess -and -not $script:windowProcess.HasExited) {
        $script:windowProcess.Refresh()
        $handle = $script:windowProcess.MainWindowHandle
        if ($handle -ne [IntPtr]::Zero) {
            [IconHandle]::ShowWindowAsync($handle, 9) | Out-Null
            [IconHandle]::SetForegroundWindow($handle) | Out-Null
        }
        return
    }
    if ($script:windowProcess) { $script:windowProcess.Dispose() }
    $entry = if ($TypeB) { Join-Path $folder '..\type_b\panel.pyw' } else { $script }
    $script:windowProcess = Start-Process -FilePath $python -ArgumentList ('"{0}" --window' -f $entry) -PassThru
}

$icon.add_MouseClick({
    param($sender, $mouse)
    if ($mouse.Button -eq [System.Windows.Forms.MouseButtons]::Left) {
        Show-Meter
    }
})
$show.add_Click({ Show-Meter })
$refresh.add_Click({
    Show-Meter
    if ($quotaView) {
        $quotaView.Write(8, [byte](($quotaView.ReadByte(8) + 1) % 256))
    } else { Update-MeterIcon }
})
$quit.add_Click({
    if ($stopEvent) { [void]$stopEvent.Set() }
    [System.Windows.Forms.Application]::ExitThread()
})

    Update-MeterIcon
    if ($Probe) {
        Write-Output "Icon=$($icon.Icon.Handle) Text=$($icon.Text)"
        Write-Output (($menu.Items | ForEach-Object { $_.Text }) -join ' | ')
        return
    }
    $icon.Visible = $true
    if ($TypeB) {
        # One hint per Windows user. Respect quiet and focus mode.
        $tipFolder = Join-Path $env:LOCALAPPDATA 'CodexMeter'
        $hintFile = Join-Path $tipFolder 'tray-hint-seen'
        try {
            if (-not (Test-Path -LiteralPath $hintFile)) {
                $settingsFile = Join-Path $tipFolder 'type-b.json'
                $prefs = if (Test-Path -LiteralPath $settingsFile) {
                    Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
                }
                if (-not $prefs.quiet -and -not $prefs.focus) {
                    if (Test-English) {
                        Show-PulseNotice 'Quick access' 'Click the tray icon to open the panel' '' '' 'Choose Analytics for details'
                    } else {
                        Show-PulseNotice '快捷入口' '单击托盘图标打开快捷面板' '' '' '选择「详细分析」查看用量'
                    }
                    [void][IO.Directory]::CreateDirectory($tipFolder)
                    [IO.File]::WriteAllText($hintFile, '1')
                }
            }
        } catch { Write-Verbose 'Tray hint unavailable' }
    }
    $timer = New-Object System.Windows.Forms.Timer
    $timer.Interval = 30000
    $timer.add_Tick({ Update-MeterIcon })
    $timer.Start()
    $watchTimer = New-Object System.Windows.Forms.Timer
    $watchTimer.Interval = 150
    $watchTimer.add_Tick({
        if ($quotaView -and $quotaView.ReadUInt32(0) -ne $script:quotaRevision) { Update-MeterIcon }
        if ($TypeB -and $script:preview) { Update-Preview }
        if ($script:pulseNotice) { $script:pulseNotice.CheckExpiry() }
        if ($stopEvent.WaitOne(0) -or $parentProcess.HasExited) {
            [System.Windows.Forms.Application]::ExitThread()
        }
    })
    $watchTimer.Start()
    [System.Windows.Forms.Application]::Run()
} finally {
    foreach ($activeTimer in @($watchTimer, $timer)) {
        if ($activeTimer) {
            $activeTimer.Stop()
            $activeTimer.Dispose()
        }
    }
    if ($script:windowProcess) {
        try {
            if (-not $script:windowProcess.HasExited) {
                [void]$script:windowProcess.CloseMainWindow()
                if (-not $script:windowProcess.WaitForExit(1200)) {
                    $script:windowProcess.Kill()
                    [void]$script:windowProcess.WaitForExit(1200)
                }
            }
        } catch [InvalidOperationException] {
            # The panel already closed.
        } finally { $script:windowProcess.Dispose() }
    }
    if ($script:preview) { $script:preview.Dispose() }
    if ($script:pulseNotice) {
        if ($script:pulseNotice.Mark) { $script:pulseNotice.Mark.Dispose() }
        $script:pulseNotice.Dispose()
    }
    if ($icon) {
        $icon.Visible = $false
        $icon.Dispose()
    }
    if ($script:drawnIcon) { $script:drawnIcon.Dispose() }
    if ($menu) { $menu.Dispose() }
    if ($menuSkin) { $menuSkin.Dispose() }
    if ($quotaView) { $quotaView.Dispose() }
    if ($quotaMap) { $quotaMap.Dispose() }
    if ($parentProcess) { $parentProcess.Dispose() }
    if ($stopEvent) { $stopEvent.Dispose() }
    if ($singleInstance) { $singleInstance.Dispose() }
}
