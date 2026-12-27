// Private stdio transport. Only the packaged, self-contained document is allowed.
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

static class UsageHost {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out Rectangle area);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    static IntPtr parent;
    static uint owner;
    static CoreWebView2Controller control;

    static bool Resize() {
        uint pid;
        Rectangle area;
        if (GetWindowThreadProcessId(parent, out pid)==0 || pid!=owner ||
            !GetClientRect(parent, out area)) return false;
        if (control!=null && area.Width>0 && area.Height>0 && control.Bounds!=area)
            control.Bounds=area;
        return true;
    }
    [STAThread] static int Main(string[] args) {
        SetProcessDPIAware();
        if (args.Length!=2) return 2;
        parent=new IntPtr(long.Parse(args[0]));
        owner=uint.Parse(args[1]);
        if (!Resize()) return 2;
        string html=System.Text.Encoding.UTF8.GetString(Convert.FromBase64String(Console.ReadLine()));
        using (var pump=new Form { ShowInTaskbar=false })
        using (var timer=new Timer { Interval=100 }) {
            var handle=pump.Handle;
            pump.BeginInvoke(new Action(async delegate {
                try { await Run(html); }
                catch(Exception e) { Console.Error.WriteLine(e.GetType().Name+" "+e.HResult); }
                finally { Application.ExitThread(); }
            }));
            timer.Tick+=delegate { if (!Resize()) Application.ExitThread(); };
            timer.Start();
            Application.Run();
            timer.Stop();
            if (control!=null) control.Close();
        }
        return 0;
    }

    static async Task Run(string html) {
        var profile=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                 "CodexMeter","UsageWebView");
        var env=await CoreWebView2Environment.CreateAsync(null,profile);
        control=await env.CreateCoreWebView2ControllerAsync(parent);
        control.DefaultBackgroundColor=Color.FromArgb(16,17,26);
        if (!Resize()) return;
        var web=control.CoreWebView2;
        web.Settings.AreDevToolsEnabled=false;
        web.Settings.AreDefaultContextMenusEnabled=false;
        web.Settings.AreHostObjectsAllowed=false;
        web.Settings.AreDefaultScriptDialogsEnabled=false;
        web.Settings.IsPasswordAutosaveEnabled=false;
        web.Settings.IsGeneralAutofillEnabled=false;
        web.Settings.AreBrowserAcceleratorKeysEnabled=false;
        web.Settings.IsZoomControlEnabled=false;
        web.DownloadStarting+=(s,e)=>e.Cancel=true;
        web.NewWindowRequested+=(s,e)=>e.Handled=true;
        web.PermissionRequested+=(s,e)=>e.State=CoreWebView2PermissionState.Deny;
        web.LaunchingExternalUriScheme+=(s,e)=>e.Cancel=true;
        web.ProcessFailed+=(s,e)=>Application.ExitThread();
        var ready=new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        bool initial=true;
        web.NavigationStarting+=(s,e)=>{
            // The initial NavigateToString uses a data URI on some runtimes.
            if (!initial || !(e.Uri=="about:blank" || e.Uri.StartsWith("data:text/html"))) e.Cancel=true;
            initial=false;
        };
        web.NavigationCompleted+=(s,e)=>{
            if (!e.IsSuccess) Console.Error.WriteLine(e.WebErrorStatus);
            ready.TrySetResult(e.IsSuccess);
        };
        web.WebMessageReceived+=(s,e)=>{
            if (e.Source=="about:blank" && e.WebMessageAsJson.Length<1024)
                Console.WriteLine(e.WebMessageAsJson);
        };
        web.NavigateToString(html);
        if (await Task.WhenAny(ready.Task,Task.Delay(9000))!=ready.Task || !await ready.Task) return;
        control.IsVisible=true;
        for (;;) {
            string line=await Task.Run(()=>Console.ReadLine());
            if (line==null || line=="close") return;
            if (line=="move") control.NotifyParentWindowPositionChanged();
            else web.PostWebMessageAsJson(line);
        }
    }
}
