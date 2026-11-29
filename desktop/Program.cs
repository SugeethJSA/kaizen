using System.Diagnostics;
using System.Collections.Concurrent;
using System.Text;
using System.Threading.Channels;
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
    readonly string configurationPath;
    readonly List<string> sources = new();
    readonly ListView files = new() { SelectionMode = ListViewSelectionMode.None };
    readonly TextBox output = new() { Header = "Output folder", Text = "encoded" };
    readonly TextBlock settingsStatus = new() { TextWrapping = TextWrapping.Wrap };
    readonly TextBlock status = new() { Text = "Ready. CPU and GPU take separate videos from one shared queue.", TextWrapping = TextWrapping.Wrap };
    readonly TextBox log = new() { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 240 };
    readonly TextBlock cpu = new() { Text = "CPU · Idle", TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true };
    readonly TextBlock gpu = new() { Text = "GPU · Idle", TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true };
    readonly Button start = new() { Content = "Start encoding" }, stop = new() { Content = "Finish active jobs and stop", IsEnabled = false };
    readonly StackPanel settings = new() { Spacing = 16 };
    readonly Dictionary<string, FrameworkElement> controls = new();
    readonly Dictionary<string, double> durations = new();
    readonly HashSet<string> encodingLanes = new();
    readonly TextBlock liveSummary = new() { Text = "Ready", TextWrapping = TextWrapping.Wrap };
    readonly Button liveStop = new() { Content = "Finish active jobs and stop", IsEnabled = false };
    readonly ProgressBar cpuProgress = new() { Minimum = 0, Maximum = 100 };
    readonly ProgressBar gpuProgress = new() { Minimum = 0, Maximum = 100 };
    readonly JsonObject config;
    readonly Channel<JsonObject> pendingEvents = Channel.CreateBounded<JsonObject>(new BoundedChannelOptions(512) { SingleReader = true, SingleWriter = true, FullMode = BoundedChannelFullMode.Wait });
    readonly ConcurrentDictionary<string,JsonObject> latestProgress = new();
    readonly StringBuilder logUpdates = new();
    Microsoft.UI.Dispatching.DispatcherQueueTimer? eventTimer;
    Process? worker;
    bool busy;
    string diagnostics = "";
    static string FindRoot() {
        if (File.Exists(Path.Combine(AppContext.BaseDirectory, "engine", "kaizen-engine.exe"))) return AppContext.BaseDirectory;
        for (var dir = new DirectoryInfo(AppContext.BaseDirectory); dir != null; dir = dir.Parent)
            if (Directory.Exists(Path.Combine(dir.FullName, "kaizen"))) return dir.FullName;
        return Environment.CurrentDirectory;
    }
    public MainWindow() {
        Title = "Kaizen";
        AppWindow.Resize(new Windows.Graphics.SizeInt32(1120, 800));
        try { SystemBackdrop = new MicaBackdrop(); } catch { }
        var packaged = File.Exists(Path.Combine(AppContext.BaseDirectory, "engine", "kaizen-engine.exe"));
        var userData = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Kaizen");
        if (packaged) Directory.CreateDirectory(userData);
        var path = configurationPath = Environment.GetEnvironmentVariable("KAIZEN_CONFIG") ?? (packaged ? Path.Combine(userData, "settings.json") : Path.Combine(root, "kaizen-desktop.json"));
        config = JsonNode.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "default-config.json")))!.AsObject();
        if (packaged) {
            config["output_dir"] = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyVideos), "Kaizen");
            config["manifest"] = Path.Combine(userData, "history.jsonl");
        }
        if (File.Exists(path)) {
            try {
                var saved = JsonNode.Parse(File.ReadAllText(path))!.AsObject();
                foreach (var entry in saved) config[entry.Key] = entry.Value?.DeepClone();
            } catch (Exception ex) { status.Text = liveSummary.Text = "Saved settings could not be loaded. Defaults are shown: " + ex.Message; }
        }
        output.Text = config["output_dir"]?.ToString() ?? "encoded";
        if (config["inputs"] is JsonArray inputs) foreach (var input in inputs) if (input != null) sources.Add(input.ToString());
        var nav = new NavigationView { PaneDisplayMode = NavigationViewPaneDisplayMode.Left, IsBackButtonVisible = NavigationViewBackButtonVisible.Collapsed, IsSettingsVisible = false, PaneTitle = "Kaizen" };
        var queuePage = Page("Video queue");
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        var add = new Button { Content = "Add videos" }; add.Click += async (_, _) => {
            if (busy) { status.Text = liveSummary.Text = "Finish active jobs before changing the queue or destination."; return; }
            try {
                var picker = new FileOpenPicker();
                WinRT.Interop.InitializeWithWindow.Initialize(picker, WinRT.Interop.WindowNative.GetWindowHandle(this));
                foreach (var ext in new[] { ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts" }) picker.FileTypeFilter.Add(ext);
                foreach (var file in await picker.PickMultipleFilesAsync()) if (!sources.Contains(file.Path)) sources.Add(file.Path);
                Refresh();
            } catch (Exception ex) { status.Text = liveSummary.Text = ex.Message; }
        };
        var clear = new Button { Content = "Clear queue" }; clear.Click += (_, _) => { if (!busy) { sources.Clear(); Refresh(); } else status.Text = liveSummary.Text = "Finish active jobs before clearing the queue."; };
        buttons.Children.Add(add); buttons.Children.Add(clear); queuePage.Children.Add(buttons);
        queuePage.Children.Add(new TextBlock { Text = "Add your videos, choose a destination, and start. Originals stay in place.", TextWrapping = TextWrapping.Wrap });
        files.MaxHeight = 300; queuePage.Children.Add(files); queuePage.Children.Add(output);
        var browse = new Button { Content = "Choose output folder…" };
        browse.Click += async (_, _) => {
            if (busy) { status.Text = liveSummary.Text = "Finish active jobs before changing the queue or destination."; return; }
            try { var picker = new FolderPicker(); picker.FileTypeFilter.Add("*");
                WinRT.Interop.InitializeWithWindow.Initialize(picker, WinRT.Interop.WindowNative.GetWindowHandle(this));
                var folder = await picker.PickSingleFolderAsync(); if (folder != null) output.Text = folder.Path;
            } catch (Exception ex) { status.Text = liveSummary.Text = ex.Message; }
        };
        queuePage.Children.Add(browse);
        var reveal = new Button { Content = "Open output folder" }; reveal.Click += (_, _) => {
            try { var folder = Path.GetFullPath(output.Text, root); Directory.CreateDirectory(folder); Process.Start(new ProcessStartInfo(folder) { UseShellExecute = true }); }
            catch (Exception ex) { status.Text = liveSummary.Text = ex.Message; }
        }; queuePage.Children.Add(reveal);
        queuePage.Children.Add(status); queuePage.Children.Add(start); queuePage.Children.Add(stop);
        var live = Page("Live encoding"); live.Children.Add(new TextBlock { Text = "CPU · Software encoding", FontSize = 18 }); live.Children.Add(cpu); live.Children.Add(cpuProgress);
        live.Children.Add(new TextBlock { Text = "GPU · Hardware encoding", FontSize = 18 }); live.Children.Add(gpu); live.Children.Add(gpuProgress);
        live.Children.Add(liveSummary); live.Children.Add(liveStop);
        live.Children.Add(new Expander { Header = "Commands and diagnostics", Content = log, HorizontalAlignment = HorizontalAlignment.Stretch });
        settings.Children.Add(new TextBlock { Text = "Encoding settings", FontSize = 28 });
        var settingGroups = new Dictionary<string,StackPanel>();
        foreach (var name in new[] { "CPU encoding", "GPU encoding", "Quality checks", "NVIDIA advanced", "Intel advanced", "Files and execution" }) {
            var group = new StackPanel { Spacing = 16, Margin = new Thickness(16) };
            settingGroups[name] = group;
            settings.Children.Add(new Expander { Header = name, Content = group, IsExpanded = name == "CPU encoding", HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch });
        }
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(cpuProgress, "CPU encoding progress");
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(gpuProgress, "GPU encoding progress");
        foreach (var entry in config) {
            if (entry.Key is "inputs" or "output_dir") continue;
            FrameworkElement control;
            var value = entry.Value;
            if (value is JsonValue v && v.TryGetValue<bool>(out var flag)) control = new ToggleSwitch { Header = entry.Key.Replace('_', ' '), IsOn = flag };
            else control = new TextBox { Header = entry.Key.Replace('_', ' '), Text = value is JsonArray array ? string.Join(",", array.Select(x => x!.ToString())) : value?.ToString() ?? "" };
            if (entry.Key is "cpu_preset" or "gpu_encoder" or "audio_mode" or "cpu_tune") {
                string[] choices = entry.Key switch {
                    "cpu_preset" => ["ultrafast","superfast","veryfast","faster","fast","medium","slow","slower","veryslow","placebo"],
                    "gpu_encoder" => ["auto","hevc_qsv","hevc_nvenc","hevc_videotoolbox"],
                    "audio_mode" => ["aac","copy","none"],
                    _ => ["none","grain","animation","fastdecode","zerolatency","psnr","ssim"]
                };
                var combo = new ComboBox { Header = entry.Key.Replace('_',' '), HorizontalAlignment = HorizontalAlignment.Stretch };
                foreach (var choice in choices) combo.Items.Add(choice);
                if (value != null && !choices.Contains(value.ToString())) combo.Items.Add(value.ToString());
                combo.SelectedItem = value?.ToString(); control = combo;
            }
            var ranges = new Dictionary<string,(double Min,double Max)> {
                ["cpu_crf"]=(0,51),["gpu_quality"]=(0,51),["cpu_bframes"]=(-1,16),["gpu_bframes"]=(-1,16),
                ["cpu_lookahead"]=(-1,250),["gpu_lookahead"]=(-1,250),["cpu_aq_mode"]=(-1,4),
                ["cpu_aq_strength"]=(-1,3),["nvenc_aq_strength"]=(1,15),["gop_size"]=(-1,10000),
                ["target_vmaf"]=(0,100),["sample_seconds"]=(0,600),["max_adjustments"]=(0,20)
            };
            if (ranges.TryGetValue(entry.Key,out var range)) {
                control = new NumberBox { Header = entry.Key.Replace('_',' '), Minimum = range.Min, Maximum = range.Max,
                    Value = double.TryParse(value?.ToString(),System.Globalization.NumberStyles.Float,System.Globalization.CultureInfo.InvariantCulture,out var parsed) ? parsed : double.NaN,
                    SpinButtonPlacementMode = NumberBoxSpinButtonPlacementMode.Compact };
            }
            var section = entry.Key.StartsWith("cpu_") ? "CPU encoding" : entry.Key.StartsWith("gpu_") ? "GPU encoding" : entry.Key.StartsWith("nvenc_") ? "NVIDIA advanced" : entry.Key.StartsWith("qsv_") ? "Intel advanced" : entry.Key is "target_vmaf" or "sample_seconds" or "max_adjustments" ? "Quality checks" : "Files and execution";
            ToolTipService.SetToolTip(control, entry.Key.Contains("bframes") || entry.Key.Contains("lookahead") || entry.Key.Contains("aq_mode") ? "-1 keeps the encoder default. Hardware limits depend on the selected device." : entry.Key.Replace('_',' '));
            controls[entry.Key] = control; settingGroups[section].Children.Add(control);
        }
        var save = new Button { Content = "Save settings" }; save.Click += async (_, _) => { try { if (busy) { settingsStatus.Text = "Finish active jobs before saving settings."; return; } await SaveConfig(); settingsStatus.Text = "Settings saved."; } catch (Exception ex) { settingsStatus.Text = "Check settings: " + ex.Message; } }; settings.Children.Add(save); settings.Children.Add(settingsStatus);
        var pages = new Dictionary<string, UIElement> { ["Queue"] = queuePage, ["Live encoding"] = live, ["Settings"] = settings };
        var pageViews = pages.ToDictionary(pair => pair.Key, pair => new ScrollViewer { Content = pair.Value, Padding = new Thickness(28) });
        foreach (var name in pages.Keys) nav.MenuItems.Add(new NavigationViewItem { Content = name, Tag = name });
        nav.SelectionChanged += (_, e) => { if (e.SelectedItem is NavigationViewItem item) nav.Content = pageViews[(string)item.Tag]; };
        nav.SelectedItem = nav.MenuItems[0]; Content = nav;
        start.Click += async (_, _) => await Start();
        stop.Click += async (_, _) => await StopJobs();
        liveStop.Click += async (_, _) => await StopJobs();
        AppWindow.Closing += (_, e) => { if (busy) { e.Cancel = true; status.Text = liveSummary.Text = "Finish active jobs before closing this window."; } };
        eventTimer = DispatcherQueue.CreateTimer(); eventTimer.Interval = TimeSpan.FromMilliseconds(100);
        eventTimer.Tick += (_, _) => DrainEvents(); eventTimer.Start();
        Closed += (_, _) => eventTimer.Stop();
        Refresh();
    }
    void DrainEvents() {
        for (int i = 0; i < 200 && pendingEvents.Reader.TryRead(out var ev); i++) Handle(ev);
        if (!pendingEvents.Reader.TryPeek(out _)) {
            foreach (var key in latestProgress.Keys) if (latestProgress.TryRemove(key, out var progress)) Handle(progress);
        }
        if (logUpdates.Length > 0) {
            var text = log.Text + logUpdates.ToString();
            log.Text = text.Length > 60000 ? text[^40000..] : text; logUpdates.Clear();
        }
    }
    async Task StopJobs() {
        try {
            if (worker != null && !worker.HasExited) {
                await worker.StandardInput.WriteLineAsync("stop"); await worker.StandardInput.FlushAsync();
                status.Text = liveSummary.Text = "Stopping after active videos finish.";
                stop.IsEnabled = liveStop.IsEnabled = false;
            }
        } catch (Exception ex) { status.Text = liveSummary.Text = "Could not request stop: " + ex.Message; }
    }
    static StackPanel Page(string title) { var page = new StackPanel { Spacing = 18 }; page.Children.Add(new TextBlock { Text = title, FontSize = 28 }); return page; }
    void Refresh() {
        files.ItemsSource = sources.Select(path => {
            var row = new StackPanel { Spacing = 4, Margin = new Thickness(0, 8, 0, 8) };
            row.Children.Add(new TextBlock { Text = Path.GetFileName(path), TextTrimming = TextTrimming.CharacterEllipsis });
            row.Children.Add(new TextBlock { Text = path, FontSize = 12, TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true });
            var remove = new Button { Content = "Remove", IsEnabled = !busy, HorizontalAlignment = HorizontalAlignment.Left };
            remove.Click += (_, _) => { if (!busy) { sources.Remove(path); Refresh(); } };
            row.Children.Add(remove);
            return row;
        }).ToArray(); start.IsEnabled = sources.Count > 0 && !busy; }
    async Task<string> SaveConfig() {
        foreach (var entry in controls) {
            if (entry.Value is NumberBox number) {
                if (!double.IsFinite(number.Value)) throw new ArgumentException($"Enter a valid {entry.Key.Replace('_',' ')} value.");
                bool fractional = entry.Key is "sample_seconds" or "target_vmaf" or "cpu_aq_strength";
                if (!fractional && number.Value != Math.Truncate(number.Value)) throw new ArgumentException($"{entry.Key} must be a whole number.");
                config[entry.Key] = fractional ? JsonValue.Create(number.Value) : JsonValue.Create((int)number.Value);
            }
            else if (entry.Value is ComboBox combo) config[entry.Key] = combo.SelectedItem?.ToString() ?? "auto";
            else if (entry.Value is ToggleSwitch toggle) config[entry.Key] = toggle.IsOn;
            else if (entry.Value is TextBox box) {
                if (entry.Key == "lanes") config[entry.Key] = new JsonArray(box.Text.Split(',').Select(x => (JsonNode?)JsonValue.Create(x.Trim())).ToArray());
                else if (entry.Key is "cpu_crf" or "gpu_quality" or "max_adjustments" or "cpu_bframes" or "gpu_bframes" or "cpu_lookahead" or "gpu_lookahead" or "cpu_aq_mode" or "nvenc_aq_strength" or "gop_size") config[entry.Key] = int.Parse(box.Text);
                else if (entry.Key is "sample_seconds" or "target_vmaf" or "cpu_aq_strength") config[entry.Key] = double.Parse(box.Text, System.Globalization.CultureInfo.InvariantCulture);
                else config[entry.Key] = box.Text;
            }
        }
        foreach (var name in new[] { "nvenc_spatial_aq", "nvenc_temporal_aq", "qsv_adaptive_i", "qsv_adaptive_b", "qsv_rdo" }) {
            if (config[name]?.ToString() is not ("auto" or "on" or "off")) throw new ArgumentException(name + " must be auto, on, or off.");
        }
        if (config["nvenc_multipass"]?.ToString() is not ("disabled" or "qres" or "fullres")) throw new ArgumentException("NVENC multipass must be disabled, qres, or fullres.");
        if (config["nvenc_b_ref_mode"]?.ToString() is not ("auto" or "disabled" or "each" or "middle")) throw new ArgumentException("Invalid NVENC reference mode.");
        if (string.IsNullOrWhiteSpace(output.Text)) throw new ArgumentException("Choose an output folder.");
        config["output_dir"] = output.Text; config["inputs"] = new JsonArray(sources.Select(x => (JsonNode?)JsonValue.Create(x)).ToArray());
        var json = config.ToJsonString(); await ValidateConfiguration(json); var path = configurationPath; var temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp"; await File.WriteAllTextAsync(temporary, json); File.Move(temporary, path, true); return json;
    }
    ProcessStartInfo EngineProcess(bool validate = false) {
        var bundled = Path.Combine(AppContext.BaseDirectory, "engine", "kaizen-engine.exe");
        bool frozen = File.Exists(bundled);
        var info = new ProcessStartInfo(frozen ? bundled : Environment.GetEnvironmentVariable("KAIZEN_PYTHON") ?? "python") {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true
        };
        if (!frozen) foreach (var arg in new[] { "-u", "-m", "kaizen.desktop_bridge" }) info.ArgumentList.Add(arg);
        if (validate) info.ArgumentList.Add("--validate");
        return info;
    }
    async Task ValidateConfiguration(string json) {
        var info = EngineProcess(validate: true);
        using var validation = Process.Start(info) ?? throw new InvalidOperationException("Could not validate settings.");
        await validation.StandardInput.WriteLineAsync(json); validation.StandardInput.Close();
        var outputTask = validation.StandardOutput.ReadToEndAsync(); var errorTask = validation.StandardError.ReadToEndAsync();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(15));
        try { await validation.WaitForExitAsync(timeout.Token); }
        catch (OperationCanceledException) { validation.Kill(true); throw new InvalidOperationException("Settings validation timed out."); }
        var output = await outputTask; var errors = await errorTask;
        if (validation.ExitCode != 0) {
            try { throw new ArgumentException(JsonNode.Parse(output)?["text"]?.ToString() ?? errors); }
            catch (JsonException) { throw new ArgumentException("Settings validation failed: " + errors); }
        }
    }
    async Task Start() {
        if (busy) return;
        try {
            busy = true; Refresh(); var json = await SaveConfig(); encodingLanes.Clear(); busy = true; Refresh(); foreach (var control in controls.Values.OfType<Control>()) control.IsEnabled = false; output.IsEnabled = false; stop.IsEnabled = liveStop.IsEnabled = true; log.Text = ""; durations.Clear(); diagnostics = "";
            status.Text = liveSummary.Text = "Checking available encoders…";
            var info = EngineProcess();
            worker = Process.Start(info) ?? throw new Exception("Could not start the encoding engine.");
            await worker.StandardInput.WriteLineAsync(json); await worker.StandardInput.FlushAsync();
            var errorTask = Task.Run(async () => { while (await worker.StandardError.ReadLineAsync() is { } line) { diagnostics = (diagnostics + line + "\n"); if (diagnostics.Length > 6000) diagnostics = diagnostics[^6000..]; } });
            await Task.Run(async () => { while (await worker.StandardOutput.ReadLineAsync() is { } line) {
                try { var ev = JsonNode.Parse(line)!.AsObject(); var type = ev["type"]?.ToString(); var lane = ev["lane"]?.ToString() ?? "cpu";
                    if (type == "progress") latestProgress[lane] = ev;
                    else {
                        if (type is "started" or "phase" or "finished") latestProgress.TryRemove(lane, out _);
                        await pendingEvents.Writer.WriteAsync(ev);
                    } } catch (JsonException) { }
            } });
            await worker.WaitForExitAsync(); await errorTask;
            while (pendingEvents.Reader.TryPeek(out _)) { DrainEvents(); await Task.Delay(1); }
            DrainEvents();
            if (worker.ExitCode != 0) status.Text = liveSummary.Text = "Encoding engine stopped: " + diagnostics;
        } catch (Exception ex) { status.Text = liveSummary.Text = "Could not encode: " + ex.Message; }
        finally { cpuProgress.IsIndeterminate = false; gpuProgress.IsIndeterminate = false; busy = false; foreach (var control in controls.Values.OfType<Control>()) control.IsEnabled = true; output.IsEnabled = true; stop.IsEnabled = liveStop.IsEnabled = false; worker?.Dispose(); worker = null; Refresh(); }
    }
    void Handle(JsonObject ev) {
        string Get(string key) => ev[key]?.ToString() ?? "—";
        var kind = Get("type"); var lane = Get("lane"); var label = lane == "gpu" ? gpu : cpu;
        if (kind == "phase") {
            if (Get("phase") == "encoding") encodingLanes.Add(lane); else encodingLanes.Remove(lane);
        }
        if (kind == "metadata" && double.TryParse(Get("duration"), out var duration)) durations[lane] = duration;
        if (kind == "started") { status.Text = liveSummary.Text = "Encoding videos…"; var bar = lane == "gpu" ? gpuProgress : cpuProgress; bar.Value = 0; bar.IsIndeterminate = true; encodingLanes.Remove(lane); durations.Remove(lane); label.Text = $"{lane.ToUpper()} · {Path.GetFileName(Get("input"))}\nProbing / quality sampling"; }
        if (kind == "progress") {
            double.TryParse(Get("out_time_us"), out var microseconds); durations.TryGetValue(lane, out var length);
            double.TryParse(Get("speed").TrimEnd('x'), out var speed);
            var progress = lane == "gpu" ? gpuProgress : cpuProgress;
            progress.IsIndeterminate = length <= 0 || !encodingLanes.Contains(lane);
            if (length > 0 && encodingLanes.Contains(lane)) progress.Value = Math.Clamp(microseconds / 10000 / length, 0, 100);
            var percent = encodingLanes.Contains(lane) && length > 0 ? $"{Math.Min(100, microseconds / 10000 / length):F1}%" : "Sample quality analysis";
            var eta = encodingLanes.Contains(lane) && length > 0 && speed > 0 ? $"{Math.Max(0, length - microseconds / 1000000) / speed:F0}s" : "—";
            label.Text = $"{lane.ToUpper()} · {Path.GetFileName(Get("input"))} · {percent}\nFrames {Get("frame")} · FPS {Get("fps")} · Speed {Get("speed")} · ETA {eta}\nBitrate {Get("bitrate")} · Bytes {Get("total_size")} · Elapsed { (double.TryParse(Get("elapsed"), out var elapsed) ? elapsed.ToString("F1") : Get("elapsed")) }s\nDropped {Get("drop_frames")} · Duplicated {Get("dup_frames")}";
        }
        if (kind == "finished") {
            var bar = lane == "gpu" ? gpuProgress : cpuProgress;
            bar.IsIndeterminate = false; bar.Value = Get("returncode") == "0" ? 100 : 0;
        }
        if (kind == "finished") label.Text = $"{lane.ToUpper()} · {Path.GetFileName(Get("input"))} · Exit {Get("returncode")}\nVMAF {Get("vmaf")} · Size ratio {Get("size_ratio")} · {Get("seconds")}s";
        if (kind == "complete") status.Text = liveSummary.Text = $"Finished: {Get("count")} attempts, {Get("failures")} failed. Stopped early: {Get("stopped")}.";
        if (kind == "fatal") status.Text = liveSummary.Text = Get("text");
        if (kind != "progress") { logUpdates.AppendLine(kind is "log" or "command" ? Get("text") : ev.ToJsonString()); }
    }
}
