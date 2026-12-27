# Native menu navigation, with the panel palette and per-monitor sizing.
Add-Type -ReferencedAssemblies System.Windows.Forms,System.Drawing -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;
using System.Runtime.InteropServices;

public sealed class PulseMenuRenderer : ToolStripRenderer, IDisposable {
    [DllImport("user32.dll")] static extern IntPtr MonitorFromPoint(Point pt, int flags);
    [DllImport("shcore.dll")] static extern int GetDpiForMonitor(IntPtr monitor, int kind, out uint x, out uint y);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
    float scale;
    Font font;
    Color surface, text, hover, accent, edge, divider, muted, danger;
    int Px(int value) { return (int)Math.Round(value * scale); }
    Color Ink(bool light,string dark,string pale) { return ColorTranslator.FromHtml(light?pale:dark); }

    public void Apply(ContextMenuStrip main, ToolStripDropDown modes, bool light, bool english) {
        uint x, y;
        scale = 1;
        try {
            if (GetDpiForMonitor(MonitorFromPoint(Cursor.Position,2),0,out x,out y)==0)
                scale = Math.Max(1, x/96f);
        } catch (DllNotFoundException) {} catch (EntryPointNotFoundException) {}
        if (SystemInformation.HighContrast) {
            surface = SystemColors.Menu; text = danger = muted = accent = SystemColors.MenuText;
            hover = SystemColors.Highlight; edge = divider = text;
        } else {
            surface = Ink(light,"#161823","#FFFFFF");
            text = Ink(light,"#F6F5FF","#222336");
            hover = Ink(light,"#292C40","#EAECF8");
            accent = Ink(light,"#C1B4FF","#6047BD");
            edge = Ink(light,"#35384B","#D4D7E8");
            divider = Ink(light,"#292C3B","#E2E4F0");
            muted = Ink(light,"#9299B5","#626989");
            danger = Ink(light,"#FF97AA","#B72C50");
        }
        Font previous = font;
        string family = english ? "Segoe UI" : "Microsoft YaHei UI";
        using (Font probe = new Font(family,10f)) {
            int line = TextRenderer.MeasureText("Ag",probe).Height;
            font = new Font(family,10f*Px(18)/line);
        }
        main.Opened -= PositionMain;
        main.Opened += PositionMain;
        modes.Opened -= PositionSub;
        modes.Opened += PositionSub;
        LayoutMenu(main,248);
        LayoutMenu((ToolStripDropDownMenu)modes,276);
        if (previous != null) previous.Dispose();
    }

    // The native opening calculation precedes our DPI-dependent measurement.
    static void Place(ToolStrip menu, Rectangle work, int x, int y) {
        SetWindowPos(menu.Handle,IntPtr.Zero,
            Math.Max(work.Left,Math.Min(work.Right-menu.Width,x)),
            Math.Max(work.Top,Math.Min(work.Bottom-menu.Height,y)),0,0,0x15);
    }
    void PositionMain(object sender, EventArgs args) {
        ToolStrip menu=(ToolStrip)sender;
        Point pt=Cursor.Position;
        Rectangle work=Screen.FromPoint(pt).WorkingArea;
        Place(menu,work,pt.X-menu.Width,pt.Y-menu.Height-Px(6));
    }
    void PositionSub(object sender, EventArgs args) {
        ToolStripDropDown sub=(ToolStripDropDown)sender;
        sub.BeginInvoke((MethodInvoker)delegate {
            if (!sub.IsDisposed && sub.Visible) AlignSub(sub);
        });
    }
    void AlignSub(ToolStripDropDown sub) {
        Rectangle parent=sub.OwnerItem.Owner.Bounds;
        Rectangle work=Screen.FromRectangle(parent).WorkingArea;
        int x=parent.Left-sub.Width-Px(4);
        if (x<work.Left) x=parent.Right+Px(4);
        Place(sub,work,x,parent.Bottom-sub.Height);
    }

    void LayoutMenu(ToolStripDropDownMenu menu,int minimum) {
        menu.SuspendLayout();
        menu.ShowImageMargin = menu.ShowCheckMargin = false;
        menu.AutoSize = false;
        menu.Font = font;
        menu.Renderer = this;
        menu.BackColor = surface;
        menu.ForeColor = text;
        menu.Padding = Padding.Empty;
        int width = Px(minimum), height = 2*Px(7);
        foreach (ToolStripItem item in menu.Items) {
            width = Math.Max(width,TextRenderer.MeasureText(item.Text,font).Width+Px(88));
        }
        foreach (ToolStripItem item in menu.Items) {
            item.AutoSize = false;
            item.Padding = Padding.Empty;
            item.Margin = new Padding(Px(7),item==menu.Items[0] ? Px(7)-2 : 0,
                Px(7),item==menu.Items[menu.Items.Count-1] ? Px(7)-2 : 0);
            item.Font = font;
            int row = Px(item is ToolStripSeparator ? 11 : 36);
            item.Size = new Size(width-2*Px(7),row);
            if (item.Name=="display")
                ((ToolStripMenuItem)item).DropDownDirection = ToolStripDropDownDirection.Left;
            height += row;
        }
        menu.Size = new Size(width,height);
        menu.ResumeLayout(true);
        using (GraphicsPath path = Box(width,height,Px(8))) menu.Region = new Region(path);
    }

    static GraphicsPath Box(int w,int h,int r) {
        GraphicsPath path = new GraphicsPath();
        int d = r*2;
        path.AddArc(0,0,d,d,180,90); path.AddArc(w-d-1,0,d,d,270,90);
        path.AddArc(w-d-1,h-d-1,d,d,0,90); path.AddArc(0,h-d-1,d,d,90,90);
        path.CloseFigure();
        return path;
    }
    protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e) {
        e.Graphics.Clear(surface);
    }
    protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e) {
        e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
        using (Pen p = new Pen(edge,scale))
        using (GraphicsPath path = Box(e.ToolStrip.Width,e.ToolStrip.Height,Px(8)))
            e.Graphics.DrawPath(p,path);
    }
    protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e) {
        using (Pen p = new Pen(divider,scale))
            e.Graphics.DrawLine(p,Px(14),e.Item.Height/2,e.Item.Width-Px(14),e.Item.Height/2);
    }
    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e) {
        ToolStripMenuItem item = (ToolStripMenuItem)e.Item;
        Graphics g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        int w=item.Width, h=item.Height;
        using (Brush b = new SolidBrush(surface)) g.FillRectangle(b,0,0,w,h);
        if (item.Selected) {
            using (Brush b = new SolidBrush(hover))
            using (GraphicsPath path = Box(w,h,Px(6))) g.FillPath(b,path);
        }
        bool contrast = SystemInformation.HighContrast && item.Selected;
        Color fg = contrast ? SystemColors.HighlightText : item.Name=="quit" ? danger : text;
        TextRenderer.DrawText(g,item.Text,font,new Rectangle(Px(38),0,w-Px(74),h),fg,
            TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding | TextFormatFlags.SingleLine);
        GraphicsState state = g.Save();
        g.TranslateTransform(Px(20),h/2);
        g.ScaleTransform(scale,scale);
        using (Pen pen = new Pen(contrast ? fg : accent,1.5f)) {
            pen.StartCap = pen.EndCap = LineCap.Round;
            if (item.Checked)
                g.DrawLines(pen,new Point[]{new Point(-5,0),new Point(-1,4),new Point(6,-4)});
            if (item.Name=="refresh") {
                g.DrawArc(pen,-5,-5,10,10,0,310);
                g.DrawLines(pen,new Point[]{new Point(4,-7),new Point(4,-3),new Point(0,-3)});
            }
            if (item.Name=="companion") {
                g.DrawBezier(pen,-7,0,-3,-7,3,-7,7,0);
                g.DrawBezier(pen,-7,0,-3,7,3,7,7,0);
                g.DrawEllipse(pen,-2,-2,4,4);
            }
            if (item.Name=="display") {
                g.DrawEllipse(pen,-6,-6,12,12); g.DrawEllipse(pen,-2,-2,4,4);
                g.TranslateTransform(w/scale-39,0);
                pen.Color = contrast ? fg : muted;
                g.DrawLines(pen,new Point[]{new Point(-2,-4),new Point(2,0),new Point(-2,4)});
            }
            if (item.Name=="quit") {
                g.DrawArc(pen,-5,-5,10,10,-55,290); g.DrawLine(pen,0,-7,0,0);
            }
        }
        g.Restore(state);
    }
    protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e) {}
    protected override void OnRenderArrow(ToolStripArrowRenderEventArgs e) {}
    protected override void OnRenderItemCheck(ToolStripItemImageRenderEventArgs e) {}
    public void Dispose() { if (font != null) font.Dispose(); }
}
"@
