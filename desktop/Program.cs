using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.Storage.Pickers;

namespace Kaizen.Desktop;
public sealed partial class App : Application {
    Window? window;
    public App() { UnhandledException += (_, e) => File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "startup-error.txt"), e.Exception.ToString()); InitializeComponent(); }
    protected override void OnLaunched(LaunchActivatedEventArgs args) { try { window = new MainWindow(); window.Activate(); } catch (Exception ex) { File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "startup-error.txt"), ex.ToString()); throw; } }
}
sealed class MainWindow : Window {
    readonly string root = FindRoot();
    readonly List<string> sources = new();
    readonly ListView files = new();
    readonly TextBox output = new() { Header = "Output folder", Text = "encoded" };
    readonly TextBlock status = new() { Text = "Ready. CPU and GPU take separate videos from one shared queue.", TextWrapping = TextWrapping.Wrap };
    readonly TextBox log = new() { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 240 };
    readonly TextBlock cpu = new() { Text = "CPU · Idle", TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true };
    readonly TextBlock gpu = new() { Text = "GPU · Idle", TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true };
    readonly Button start = new() { Content = "Start encoding" }, stop = new() { Content = "Finish active jobs and stop", IsEnabled = false };
    readonly StackPanel settings = new() { Spacing = 16 };
    readonly Dictionary<string, FrameworkElement> controls = new();
    readonly Dictionary<string, double> durations = new();
    readonly JsonObject config;
    Process? worker;
    bool busy;
    string diagnostics = "";
    static string FindRoot() {
        for (var dir = new DirectoryInfo(AppContext.BaseDirectory); dir != null; dir = dir.Parent)
            if (Directory.Exists(Path.Combine(dir.FullName, "kaizen"))) return dir.FullName;
        return Environment.CurrentDirectory;
    }
    public MainWindow() {
        Title = "Kaizen";
        AppWindow.Resize(new Windows.Graphics.SizeInt32(1120, 800));
        try { SystemBackdrop = new MicaBackdrop(); } catch { }
        var path = Path.Combine(root, "kaizen-desktop.json");
        config = File.Exists(path) ? JsonNode.Parse(File.ReadAllText(path))!.AsObject() : JsonNode.Parse("""
        {"inputs":[],"output_dir":"encoded","manifest":"kaizen_manifest.jsonl","lanes":["cpu","gpu"],"cpu_encoder":"libx265","cpu_preset":"medium","cpu_crf":28,"gpu_encoder":"auto","gpu_preset":"auto","gpu_quality":28,"audio_bitrate":"128k","sample_seconds":8.0,"target_vmaf":93.0,"max_adjustments":2,"dry_run":false,"resume":true,"ffmpeg":"ffmpeg","ffprobe":"ffprobe"}
        """)!.AsObject();
        output.Text = config["output_dir"]?.ToString() ?? "encoded";
        if (config["inputs"] is JsonArray inputs) foreach (var input in inputs) if (input != null) sources.Add(input.ToString());
        var nav = new NavigationView { PaneDisplayMode = NavigationViewPaneDisplayMode.Left, IsBackButtonVisible = NavigationViewBackButtonVisible.Collapsed, IsSettingsVisible = false, PaneTitle = "Kaizen" };
        var queuePage = Page("Video queue");
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        var add = new Button { Content = "Add videos" }; add.Click += async (_, _) => {
            if (busy) return;
            try {
                var picker = new FileOpenPicker();
                WinRT.Interop.InitializeWithWindow.Initialize(picker, WinRT.Interop.WindowNative.GetWindowHandle(this));
                foreach (var ext in new[] { ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts" }) picker.FileTypeFilter.Add(ext);
                foreach (var file in await picker.PickMultipleFilesAsync()) if (!sources.Contains(file.Path)) sources.Add(file.Path);
                Refresh();
            } catch (Exception ex) { status.Text = ex.Message; }
        };
        var clear = new Button { Content = "Clear queue" }; clear.Click += (_, _) => { if (!busy) { sources.Clear(); Refresh(); } };
        buttons.Children.Add(add); buttons.Children.Add(clear); queuePage.Children.Add(buttons);
        files.MaxHeight = 300; queuePage.Children.Add(files); queuePage.Children.Add(output);
        var reveal = new Button { Content = "Open output folder" }; reveal.Click += (_, _) => {
            try { var folder = Path.GetFullPath(output.Text, root); Directory.CreateDirectory(folder); Process.Start(new ProcessStartInfo(folder) { UseShellExecute = true }); }
            catch (Exception ex) { status.Text = ex.Message; }
        }; queuePage.Children.Add(reveal);
        queuePage.Children.Add(status); queuePage.Children.Add(start); queuePage.Children.Add(stop);
        var live = Page("Live encoding"); live.Children.Add(cpu); live.Children.Add(gpu); live.Children.Add(log);
        settings.Children.Add(new TextBlock { Text = "Encoding settings", FontSize = 28 });
        foreach (var entry in config) {
            if (entry.Key is "inputs" or "output_dir") continue;
            FrameworkElement control;
            var value = entry.Value;
            if (value is JsonValue v && v.TryGetValue<bool>(out var flag)) control = new ToggleSwitch { Header = entry.Key.Replace('_', ' '), IsOn = flag };
            else control = new TextBox { Header = entry.Key.Replace('_', ' '), Text = value is JsonArray array ? string.Join(",", array.Select(x => x!.ToString())) : value?.ToString() ?? "" };
            controls[entry.Key] = control; settings.Children.Add(control);
        }
        var save = new Button { Content = "Save settings" }; save.Click += (_, _) => { try { SaveConfig(); status.Text = "Settings saved."; } catch (Exception ex) { status.Text = ex.Message; } }; settings.Children.Add(save);
        var pages = new Dictionary<string, UIElement> { ["Queue"] = queuePage, ["Live encoding"] = live, ["Settings"] = settings };
        var pageViews = pages.ToDictionary(pair => pair.Key, pair => new ScrollViewer { Content = pair.Value, Padding = new Thickness(28) });
        foreach (var name in pages.Keys) nav.MenuItems.Add(new NavigationViewItem { Content = name, Tag = name });
        nav.SelectionChanged += (_, e) => { if (e.SelectedItem is NavigationViewItem item) nav.Content = pageViews[(string)item.Tag]; };
        nav.SelectedItem = nav.MenuItems[0]; Content = nav;
        start.Click += async (_, _) => await Start();
        stop.Click += async (_, _) => { if (worker != null && !worker.HasExited) { await worker.StandardInput.WriteLineAsync("stop"); await worker.StandardInput.FlushAsync(); status.Text = "Stopping after active jobs finish."; stop.IsEnabled = false; } };
        AppWindow.Closing += (_, e) => { if (busy) { e.Cancel = true; status.Text = "Finish active jobs before closing this window."; } };
        Refresh();
    }
    static StackPanel Page(string title) { var page = new StackPanel { Spacing = 18 }; page.Children.Add(new TextBlock { Text = title, FontSize = 28 }); return page; }
    void Refresh() { files.ItemsSource = sources.ToArray(); start.IsEnabled = sources.Count > 0 && !busy; }
    string SaveConfig() {
        foreach (var entry in controls) {
            if (entry.Value is ToggleSwitch toggle) config[entry.Key] = toggle.IsOn;
            else if (entry.Value is TextBox box) {
                if (entry.Key == "lanes") config[entry.Key] = new JsonArray(box.Text.Split(',').Select(x => (JsonNode?)JsonValue.Create(x.Trim())).ToArray());
                else if (entry.Key is "cpu_crf" or "gpu_quality" or "max_adjustments" or "cpu_bframes" or "gpu_bframes" or "cpu_lookahead" or "gpu_lookahead" or "cpu_aq_mode" or "nvenc_aq_strength" or "gop_size") config[entry.Key] = int.Parse(box.Text);
                else if (entry.Key is "sample_seconds" or "target_vmaf" or "cpu_aq_strength") config[entry.Key] = double.Parse(box.Text, System.Globalization.CultureInfo.InvariantCulture);
                else config[entry.Key] = box.Text;
            }
        }
        config["output_dir"] = output.Text; config["inputs"] = new JsonArray(sources.Select(x => (JsonNode?)JsonValue.Create(x)).ToArray());
        var json = config.ToJsonString(); var path = Path.Combine(root, "kaizen-desktop.json"); File.WriteAllText(path + ".tmp", json); File.Move(path + ".tmp", path, true); return json;
    }
    async Task Start() {
        if (busy) return;
        try {
            var json = SaveConfig(); busy = true; Refresh(); foreach (var control in controls.Values.OfType<Control>()) control.IsEnabled = false; output.IsEnabled = false; stop.IsEnabled = true; log.Text = ""; durations.Clear(); diagnostics = "";
            status.Text = "Checking available encoders…";
            var info = new ProcessStartInfo(Environment.GetEnvironmentVariable("KAIZEN_PYTHON") ?? "python") { WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true };
            info.ArgumentList.Add("-u"); info.ArgumentList.Add("-m"); info.ArgumentList.Add("kaizen.desktop_bridge");
            worker = Process.Start(info) ?? throw new Exception("Could not start the encoding engine.");
            await worker.StandardInput.WriteLineAsync(json); await worker.StandardInput.FlushAsync();
            var errorTask = Task.Run(async () => { while (await worker.StandardError.ReadLineAsync() is { } line) { diagnostics = (diagnostics + line + "\n"); if (diagnostics.Length > 6000) diagnostics = diagnostics[^6000..]; } });
            await Task.Run(async () => { while (await worker.StandardOutput.ReadLineAsync() is { } line) {
                try { var ev = JsonNode.Parse(line)!.AsObject(); DispatcherQueue.TryEnqueue(() => Handle(ev)); } catch (JsonException) { }
            } });
            await worker.WaitForExitAsync(); await errorTask;
            if (worker.ExitCode != 0) status.Text = "Encoding engine stopped: " + diagnostics;
        } catch (Exception ex) { status.Text = "Could not encode: " + ex.Message; }
        finally { busy = false; foreach (var control in controls.Values.OfType<Control>()) control.IsEnabled = true; output.IsEnabled = true; stop.IsEnabled = false; worker?.Dispose(); worker = null; Refresh(); }
    }
    void Handle(JsonObject ev) {
        string Get(string key) => ev[key]?.ToString() ?? "—";
        var kind = Get("type"); var lane = Get("lane"); var label = lane == "gpu" ? gpu : cpu;
        if (kind == "metadata" && double.TryParse(Get("duration"), out var duration)) durations[lane] = duration;
        if (kind == "started") { durations.Remove(lane); label.Text = $"{lane.ToUpper()} · {Path.GetFileName(Get("input"))}\nProbing / quality sampling"; }
        if (kind == "progress") {
            double.TryParse(Get("out_time_us"), out var microseconds); durations.TryGetValue(lane, out var length);
            double.TryParse(Get("speed").TrimEnd('x'), out var speed);
            var percent = length > 0 ? $"{Math.Min(100, microseconds / 10000 / length):F1}%" : "Unknown progress";
            var eta = length > 0 && speed > 0 ? $"{Math.Max(0, length - microseconds / 1000000) / speed:F0}s" : "—";
            label.Text = $"{lane.ToUpper()} · {Path.GetFileName(Get("input"))} · {percent}\nFrames {Get("frame")} · FPS {Get("fps")} · Speed {Get("speed")} · ETA {eta}\nBitrate {Get("bitrate")} · Bytes {Get("total_size")} · Elapsed {Get("elapsed")}s\nDropped {Get("drop_frames")} · Duplicated {Get("dup_frames")}";
        }
        if (kind == "finished") label.Text = $"{lane.ToUpper()} · {Path.GetFileName(Get("input"))} · Exit {Get("returncode")}\nVMAF {Get("vmaf")} · Size ratio {Get("size_ratio")} · {Get("seconds")}s";
        if (kind == "complete") status.Text = $"Finished: {Get("count")} attempts, {Get("failures")} failed. Stopped early: {Get("stopped")}.";
        if (kind == "fatal") status.Text = Get("text");
        if (kind != "progress") { log.Text += (kind is "log" or "command" ? Get("text") : ev.ToJsonString()) + "\n"; if (log.Text.Length > 60000) log.Text = log.Text[^40000..]; }
    }
}
