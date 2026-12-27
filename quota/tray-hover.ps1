# Nonactivating, owner-drawn Type B notification area preview.
Add-Type -ReferencedAssemblies System.Windows.Forms,System.Drawing -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;
using System.Runtime.InteropServices;

public sealed class QuotaPreview : Form {
    [StructLayout(LayoutKind.Sequential)]
    struct IconId { public int size; public IntPtr hwnd; public uint id; public Guid guid; }
    [StructLayout(LayoutKind.Sequential)]
    struct Box { public int left, top, right, bottom; }
    delegate bool EnumCallback(IntPtr hwnd, IntPtr data);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint thread,EnumCallback callback,IntPtr data);
    [DllImport("shell32.dll")] static extern int Shell_NotifyIconGetRect(ref IconId icon,out Box rect);
    static IconId iconId;
    static Rectangle iconRect;
    static DateTime checkAt;
    // This tray host owns a single NotifyIcon. Cache its native identity and
    // periodically recheck the rectangle, including after Explorer restarts.
    public static Rectangle IconBounds() {
        if(DateTime.UtcNow < checkAt) return iconRect;
        checkAt=DateTime.UtcNow.AddSeconds(1);
        Box b;
        if(iconId.hwnd == IntPtr.Zero || Shell_NotifyIconGetRect(ref iconId,out b)!=0) {
            iconId=new IconId();
            EnumThreadWindows(GetCurrentThreadId(),delegate(IntPtr hwnd,IntPtr data) {
                for(uint id=1;id<=4;id++){
                    var candidate=new IconId {size=Marshal.SizeOf(typeof(IconId)),hwnd=hwnd,id=id};
                    Box rect;
                    if(Shell_NotifyIconGetRect(ref candidate,out rect)==0){iconId=candidate;return false;}
                }
                return true;
            },IntPtr.Zero);
            if(iconId.hwnd==IntPtr.Zero || Shell_NotifyIconGetRect(ref iconId,out b)!=0)
                return iconRect=Rectangle.Empty;
        }
        return iconRect=Rectangle.FromLTRB(b.left,b.top,b.right,b.bottom);
    }
    [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] static extern IntPtr MonitorFromPoint(Point p, int flags);
    [DllImport("shcore.dll")] static extern int GetDpiForMonitor(IntPtr m,int kind,out uint x,out uint y);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern IntPtr FindWindow(string cls,string name);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    public static bool PanelVisible() { return IsWindowVisible(FindWindow("TkTopLevel","Quota Pulse")); }
    public static void EnableDpi() {
        try { SetThreadDpiAwarenessContext(new IntPtr(-4)); } catch(EntryPointNotFoundException) {}
    }
    public string[] Labels, Values, Resets;
    public double[] Levels;
    public bool English, Light;
    public bool WeeklyOnly;
    public string Stamp;
    float scale = 1;
    public QuotaPreview() {
        AutoScaleMode=AutoScaleMode.None; StartPosition=FormStartPosition.Manual;
        FormBorderStyle=FormBorderStyle.None;
        ShowInTaskbar=false; TopMost=true; DoubleBuffered=true;
    }
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams { get {
        CreateParams p=base.CreateParams;
        p.ExStyle |= 0x08000000 | 0x80 | 0x20;
        return p;
    }}
    internal static float ScaleAt(Point p) {
        uint x,y;
        try { if(GetDpiForMonitor(MonitorFromPoint(p,2),0,out x,out y)==0) return x/96f; }
        catch(DllNotFoundException) {} catch(EntryPointNotFoundException) {}
        return 1;
    }
    public void Place(Point p) {
        scale=ScaleAt(p);
        var work=Screen.FromPoint(p).WorkingArea;
        int w=(int)Math.Ceiling(280*scale), h=(int)Math.Ceiling((WeeklyOnly?77:100)*scale), gap=(int)(12*scale);
        int left=Math.Max(work.Left, Math.Min(p.X-w/2, work.Right-w));
        int top=p.Y-h-gap>=work.Top ? p.Y-h-gap : p.Y+gap;
        Bounds=new Rectangle(left,Math.Max(work.Top,Math.Min(top,work.Bottom-h)),w,h);
        using(var path=Rounded(w,h,12*scale)) {
            var old=Region; Region=new Region(path); if(old!=null) old.Dispose();
        }
        Show(); Invalidate();
    }
    internal static GraphicsPath Rounded(float w,float h,float r) {
        var path=new GraphicsPath(); float d=2*r;
        path.AddArc(0,0,d,d,180,90); path.AddArc(w-d,0,d,d,270,90);
        path.AddArc(w-d,h-d,d,d,0,90); path.AddArc(0,h-d,d,d,90,90);
        path.CloseFigure(); return path;
    }
    Color Ink(string dark,string light) {return ColorTranslator.FromHtml(Light?light:dark);}
    protected override void OnPaint(PaintEventArgs e) {
        var g=e.Graphics; g.Clear(Ink("#161823","#FFFFFF"));
        g.ScaleTransform(scale,scale); g.SmoothingMode=SmoothingMode.AntiAlias;
        g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        using(var path=Rounded(ClientSize.Width/scale-1,ClientSize.Height/scale-1,12))
        using(var border=new Pen(Ink("#35384B","#D4D7E8"))) g.DrawPath(border,path);
        using(var main=new SolidBrush(Ink("#F6F5FF","#201F2A")))
        using(var muted=new SolidBrush(Ink("#ABB0C9","#545A74")))
        using(var head=new Font("Microsoft YaHei UI",13,FontStyle.Bold,GraphicsUnit.Pixel))
        using(var small=new Font("Microsoft YaHei UI",11,GraphicsUnit.Pixel))
        using(var num=new Font("Segoe UI",16,FontStyle.Bold,GraphicsUnit.Pixel)) {
            g.DrawString(English?"Quota remaining":"剩余额度",head,main,14,9);
            float stampWidth=g.MeasureString(Stamp,small).Width;
            g.DrawString(Stamp,small,muted,266-stampWidth,11);
            for(int i=WeeklyOnly?1:0;i<2;i++) {
                Color accent=i==0?Ink("#92D6F9","#126991"):Ink("#C1B4FF","#6047BD");
                int inset=i==0?7:0, d=WeeklyOnly?30:45-2*inset, y=WeeklyOnly?40:35+29*i;
                int ringX=WeeklyOnly?22:15+inset, ringY=WeeklyOnly?35:41+inset;
                using(var track=new Pen(Ink("#303340","#E2E2EA"),4))
                using(var arc=new Pen(accent,4))
                using(var dot=new SolidBrush(accent)) {
                    g.DrawEllipse(track,ringX,ringY,d,d);
                    arc.StartCap=arc.EndCap=LineCap.Round;
                    if(Levels[i]>0) g.DrawArc(arc,ringX,ringY,d,d,-90,(float)(3.6*Math.Min(100,Levels[i])));
                    g.FillEllipse(dot,75,y+9,5,5);
                }
                g.DrawString(Labels[i],small,muted,85,y+3);
                g.DrawString(Values[i],num,main,132,y-1);
                float rw=g.MeasureString(Resets[i],small).Width;
                g.DrawString(Resets[i],small,muted,266-rw,y+3);
            }
        }
    }
}

// Quota Pulse owns this short-lived card. Never activate it or interrupt typing.
public sealed class PulseNotice : Form {
    [DllImport("shell32.dll")] static extern int SHQueryUserNotificationState(out int state);
    public string Heading, Body, Metric, Usage, Estimate, ActionLabel;
    public bool Light;
    public Image Mark;
    public event EventHandler OpenPanel;
    const int W=360;
    float scale=1;
    DateTime deadline;
    int H { get { return String.IsNullOrEmpty(Metric) ? 124 : 158; } }
    public PulseNotice() {
        AutoScaleMode=AutoScaleMode.None; StartPosition=FormStartPosition.Manual;
        FormBorderStyle=FormBorderStyle.None; ShowInTaskbar=false;
        TopMost=true; DoubleBuffered=true; Cursor=Cursors.Hand;
        AccessibleRole=AccessibleRole.Alert;
    }
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams { get {
        var p=base.CreateParams; p.ExStyle|=0x08000000|0x80; return p;
    }}
    public void Present() {
        int state;
        if(SHQueryUserNotificationState(out state)==0 && state!=5) return;
        var icon=QuotaPreview.IconBounds();
        var work=(icon.IsEmpty?Screen.PrimaryScreen:Screen.FromPoint(icon.Location)).WorkingArea;
        scale=QuotaPreview.ScaleAt(new Point(work.Right-1,work.Bottom-1));
        int gap=(int)(16*scale), w=(int)Math.Ceiling(W*scale), h=(int)Math.Ceiling(H*scale);
        Bounds=new Rectangle(work.Right-gap-w,work.Bottom-gap-h,w,h);
        using(var path=QuotaPreview.Rounded(w,h,14*scale)) {
            var old=Region; Region=new Region(path); if(old!=null)old.Dispose();
        }
        AccessibleName=String.Join(" ",Heading,Body,Metric,Usage,Estimate);
        deadline=DateTime.UtcNow.AddSeconds(10);
        Show(); Invalidate();
    }
    public void CheckExpiry() {
        if(!Visible)return;
        if(Bounds.Contains(MousePosition)) deadline=DateTime.UtcNow.AddSeconds(3);
        else if(DateTime.UtcNow>=deadline) Hide();
    }
    protected override void OnMouseUp(MouseEventArgs e) {
        if(e.Button!=MouseButtons.Left)return;
        Hide();
        if(e.X<(W-40)*scale || e.Y>40*scale) {
            if(OpenPanel!=null)OpenPanel(this,EventArgs.Empty);
        }
    }
    Color Ink(string dark,string light) {return ColorTranslator.FromHtml(Light?light:dark);}
    static void Line(Graphics g,string value,Color ink,float size,int x,int y,int width,bool bold,bool right) {
        using(var font=new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel))
        using(var brush=new SolidBrush(ink))
        using(var fmt=new StringFormat(StringFormatFlags.NoWrap)) {
            fmt.Alignment=right?StringAlignment.Far:StringAlignment.Near;
            fmt.LineAlignment=StringAlignment.Center;
            fmt.Trimming=StringTrimming.EllipsisCharacter;
            g.DrawString(value??"",font,brush,new RectangleF(x,y,width,26),fmt);
        }
    }
    protected override void OnPaint(PaintEventArgs e) { DrawCard(e.Graphics,scale); }
    public void DrawCard(Graphics g,float factor) {
        var saved=g.Save();
        g.Clear(Ink("#161823","#FFFFFF"));
        g.ScaleTransform(factor,factor); g.SmoothingMode=SmoothingMode.AntiAlias;
        g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        var fg=Ink("#F6F5FF","#222336"); var dim=Ink("#A7AFC9","#555E7A");
        var lav=Ink("#C1B4FF","#6047BD"); var accent=Ink("#FFD693","#875610");
        using(var path=QuotaPreview.Rounded(W-1,H-1,14))
        using(var pen=new Pen(Ink("#35384B","#D4D7E8"))) {
            g.DrawPath(pen,path); g.DrawLine(pen,17,H-44,W-17,H-44);
        }
        if(Mark!=null)g.DrawImage(Mark,new Rectangle(16,11,25,25),0,0,64,64,GraphicsUnit.Pixel);
        Line(g,"Quota Pulse",fg,13,46,10,104,true,false);
        Line(g,Heading,lav,12,151,10,165,false,true);
        Line(g,"×",dim,17,320,9,23,false,true);
        bool detailed=!String.IsNullOrEmpty(Metric);
        Line(g,Body,fg,14,16,46,detailed?217:328,true,false);
        if(detailed) {
            Line(g,Metric,accent,16,230,46,114,true,true);
            Line(g,Usage,dim,13,16,76,328,false,false);
        }
        Line(g,Estimate,dim,12,16,H-35,225,false,false);
        Line(g,ActionLabel,lav,12,241,H-35,103,true,true);
        g.Restore(saved);
    }
}
"@
[QuotaPreview]::EnableDpi()
$script:preview = New-Object QuotaPreview
$script:pulseNotice = New-Object PulseNotice
$script:pulseNotice.add_OpenPanel({
    $target = $script:pulseNotice.Tag
    if ($target) {
        try {
            $launch = [Diagnostics.ProcessStartInfo]::new($target)
            $launch.UseShellExecute = $true
            [void][Diagnostics.Process]::Start($launch)
            return
        } catch { Write-Verbose 'Chat unavailable, opening the panel' }
    }
    Show-Meter
})
$tipPath = Join-Path $env:LOCALAPPDATA 'CodexMeter\tray-tip.txt'
function Get-TipMode {
    if ((Get-Content -LiteralPath $tipPath -TotalCount 1 -ErrorAction SilentlyContinue) -eq 'native') { return 'native' }
    return 'custom'
}
$script:tipMode = Get-TipMode
$script:hoverAnchor = $null
function Hide-Preview {
    $script:hoverAnchor = $null
    if ($script:preview.Visible) { $script:preview.Hide() }
}
function Show-Preview {
    if ($menu.Visible -or $modeMenu.DropDown.Visible -or [QuotaPreview]::PanelVisible()) {
        Hide-Preview
        return
    }
    $en = Test-English
    $script:preview.English = $en
    $script:preview.WeeklyOnly = $script:quotaStatus.plan_type -eq 'pro' -and $null -eq $script:quotaStatus.five_hour
    try {
        $pref = Get-Content -LiteralPath (Join-Path $env:LOCALAPPDATA 'CodexMeter\type-b.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
        $script:preview.Light = $pref.theme -eq 'light'
    } catch { $script:preview.Light = $false }
    $script:preview.Labels = if ($en) { '5-hour','Weekly' } else { '5 小时','每周' }
    $levels = @()
    $values = @()
    $resets = @()
    foreach ($field in 'five_hour','weekly') {
        $v = $script:quotaStatus.$field
        $levels += [double]$v
        $values += $(if ($field -eq 'weekly' -and $script:quotaStatus.weekly_unlimited) { '∞' } elseif ($null -eq $v) { '—' } else { "$v%" })
        $epoch = $script:quotaStatus.("${field}_reset")
        $resets += $(if ($epoch) {
            [DateTimeOffset]::FromUnixTimeSeconds([long]$epoch).LocalDateTime.ToString('MM-dd HH:mm')
        } else { '—' })
    }
    $script:preview.Levels = $levels
    $script:preview.Values = $values
    $script:preview.Resets = $resets
    $script:preview.Stamp = if ($en) { 'Resets at' } else { '重置时间' }
    $script:preview.Place($script:hoverAnchor)
}
$icon.add_MouseMove({
    if ($script:tipMode -ne 'custom' -or $menu.Visible -or $modeMenu.DropDown.Visible) { return }
    if ($null -eq $script:hoverAnchor) { $script:hoverSince = [DateTime]::UtcNow }
    $script:hoverAnchor = [Windows.Forms.Cursor]::Position
})
$icon.add_MouseDown({ Hide-Preview })
$menu.add_Opening({ Hide-Preview })
$tipChoice = New-Object Windows.Forms.ToolStripMenuItem('自绘额度提示')
$menu.Items.Insert($menu.Items.IndexOf($modeMenu)+1,$tipChoice)
$menu.add_Opening({
    $tipChoice.Checked = $script:tipMode -eq 'custom'
    $tipChoice.Text = if (Test-English) { 'Custom quota preview' } else { '自绘额度提示' }
})
$tipChoice.add_Click({
    $nextMode = if ($script:tipMode -eq 'custom') { 'native' } else { 'custom' }
    try {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($tipPath))
        [IO.File]::WriteAllText($tipPath,$nextMode)
        $script:tipMode = $nextMode
        Update-TooltipText
    } catch {
        $msg = if (Test-English) { 'Unable to save tooltip preference' } else { '无法保存托盘提示设置' }
        $icon.ShowBalloonTip(3000,'Quota Pulse',$msg,[Windows.Forms.ToolTipIcon]::Warning)
    }
})
$script:nextPrefRead = [DateTime]::UtcNow
function Update-Preview {
    $now = [DateTime]::UtcNow
    if ($now -ge $script:nextPrefRead) {
        $script:nextPrefRead = $now.AddSeconds(2)
        $newTipMode = Get-TipMode
        if ($newTipMode -ne $script:tipMode) {
            $script:tipMode = $newTipMode
            Hide-Preview
            Update-TooltipText
        }
        $newMode = Get-Content -LiteralPath $modePath -TotalCount 1 -ErrorAction SilentlyContinue
        if ($newMode -and $modeLabels.Contains($newMode) -and $newMode -ne $script:displayMode) {
            $script:displayMode = $newMode
            foreach ($choice in $modeMenu.DropDownItems) { $choice.Checked = $choice.Tag -eq $newMode }
            Update-MeterIcon
        }
    }
    if ($script:tipMode -ne 'custom') { return }
    $p = [Windows.Forms.Cursor]::Position
    $rect = [QuotaPreview]::IconBounds()
    $inside = if ($rect.IsEmpty) { $null -ne $script:hoverAnchor -and $p.Equals($script:hoverAnchor) }
              else { $rect.Contains($p) }
    if (-not $inside -or $menu.Visible -or $modeMenu.DropDown.Visible -or ($script:windowProcess -and -not $script:windowProcess.HasExited) -or [QuotaPreview]::PanelVisible()) {
        Hide-Preview
    } elseif ($null -eq $script:hoverAnchor) {
        $script:hoverAnchor = $p
        $script:hoverSince = $now
    } elseif (-not $script:preview.Visible -and ($now-$script:hoverSince).TotalMilliseconds -ge 260) {
        Show-Preview
    }
}
