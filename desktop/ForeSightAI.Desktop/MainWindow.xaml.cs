using System.Diagnostics;
using System.IO;
using System.Windows;
using Microsoft.Web.WebView2.Core;
using Microsoft.Win32;

namespace ForeSightAI.Desktop;

public partial class MainWindow : Window
{
    private readonly CancellationTokenSource closing = new();
    private OfflineRuntime? runtime;
    private Mutex? instance;

    public MainWindow()
    {
        InitializeComponent();
        Loaded += StartAsync;
        Closed += (_, _) =>
        {
            closing.Cancel();
            Portal.Dispose();
            runtime?.Dispose();
            instance?.Dispose();
        };
    }

    private async void StartAsync(object sender, RoutedEventArgs args)
    {
        Loaded -= StartAsync;
        try
        {
            var user = System.Security.Principal.WindowsIdentity.GetCurrent().User
                ?? throw new InvalidOperationException("Could not identify the Windows account.");
            instance = new Mutex(true, $"Global\\ForeSightAI-{user.Value}", out bool first);
            if (!first)
                throw new InvalidOperationException("ForeSightAI is already open for this Windows account.");

            runtime = new OfflineRuntime(AppContext.BaseDirectory);
            await runtime.StartAsync(new Progress<string>(text => StartupStatus.Text = text), closing.Token);
            var options = new CoreWebView2EnvironmentOptions(
                "--disable-background-networking --disable-component-update --no-proxy-server");
            var environment = await CoreWebView2Environment.CreateAsync(
                runtime.WebViewFolder, runtime.WebProfile, options);
            closing.Token.ThrowIfCancellationRequested();
            await Portal.EnsureCoreWebView2Async(environment);
            var browser = Portal.CoreWebView2;
            browser.Settings.AreDevToolsEnabled = false;
            browser.Settings.AreDefaultContextMenusEnabled = false;
            browser.Settings.AreHostObjectsAllowed = false;
            browser.Settings.IsWebMessageEnabled = false;
            browser.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
            browser.WebResourceRequested += (_, eventArgs) =>
            {
                if (!runtime.IsLocal(eventArgs.Request.Uri))
                    eventArgs.Response = environment.CreateWebResourceResponse(null, 403, "Local workspace only", "");
            };
            browser.NavigationStarting += (_, eventArgs) => eventArgs.Cancel = !runtime.IsLocal(eventArgs.Uri);
            browser.NewWindowRequested += (_, eventArgs) => eventArgs.Handled = true;
            browser.DownloadStarting += (_, eventArgs) =>
            {
                if (!runtime.IsLocal(eventArgs.DownloadOperation.Uri) ||
                    new Uri(eventArgs.DownloadOperation.Uri).Query != "?export=html")
                {
                    eventArgs.Cancel = true;
                    return;
                }
                var dialog = new SaveFileDialog
                {
                    Filter = "Printable HTML report (*.html)|*.html",
                    FileName = Path.GetFileName(eventArgs.ResultFilePath),
                    AddExtension = true,
                };
                if (dialog.ShowDialog(this) == true)
                {
                    eventArgs.ResultFilePath = dialog.FileName;
                    eventArgs.Handled = true;
                }
                else
                    eventArgs.Cancel = true;
            };
            browser.NavigationCompleted += (_, eventArgs) =>
            {
                if (eventArgs.IsSuccess)
                {
                    Startup.Visibility = Visibility.Collapsed;
                    Portal.Visibility = Visibility.Visible;
                }
                else
                    StartupStatus.Text = "The local workspace could not be opened. Restart ForeSightAI.";
            };
            var request = environment.CreateWebResourceRequest(
                new Uri(runtime.Origin, "launch/").AbsoluteUri, "GET", null,
                $"X-ForeSight-Launch: {runtime.LaunchToken}");
            browser.NavigateWithWebResourceRequest(request);
        }
        catch (OperationCanceledException) when (closing.IsCancellationRequested)
        {
        }
        catch (Exception error)
        {
            Debug.WriteLine(error.GetType().Name);
            runtime?.Dispose();
            StartupStatus.Text = error is InvalidOperationException
                ? error.Message : "ForeSightAI could not start. Check the offline installation and restart it.";
        }
    }
}
