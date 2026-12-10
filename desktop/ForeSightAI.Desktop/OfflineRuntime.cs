using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;

namespace ForeSightAI.Desktop;

internal sealed class OfflineRuntime(string root) : IDisposable
{
    private const string Settings = "--settings=foreSightAI.desktop_settings";
    private readonly string profile = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ForeSightAI");
    private readonly ChildProcessGroup children = new();
    private readonly Dictionary<string, string> environment = new();
    private Process? database;
    private bool disposed;
    private string Python => Path.Combine(root, "python", "python.exe");
    private string Manage => Path.Combine(root, "app", "backend", "manage.py");
    private string Pg(string name) => Path.Combine(root, "postgres", "bin", name + ".exe");
    private string PgData => Path.Combine(profile, "postgres");
    public string WebViewFolder => Path.Combine(root, "webview2");
    public string WebProfile => Path.Combine(profile, "webview2");
    public Uri Origin { get; private set; } = null!;
    public string LaunchToken { get; } = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));

    public async Task StartAsync(IProgress<string> status, CancellationToken cancel)
    {
        string model = Path.Combine(root, "models", "qwen3-4b-q4-k-m.gguf");
        string llama = Path.Combine(root, "llama", "llama-server.exe");
        string embedding = Path.Combine(root, "models", "all-MiniLM-L6-v2");
        if (!new[] { Python, Manage, model, llama, Pg("postgres"), Pg("pg_ctl") }.All(File.Exists)
            || !Directory.Exists(WebViewFolder) || !Directory.Exists(embedding))
            throw new InvalidOperationException("The offline installation is missing a bundled component.");

        Directory.CreateDirectory(profile);
        var uploadTemp = Path.Combine(profile, "uploads");
        Directory.CreateDirectory(uploadTemp);
        var ports = NewPorts();
        string dbPort = ports[0].ToString(), modelPort = ports[1].ToString(), uiPort = ports[2].ToString();
        Origin = new Uri($"http://127.0.0.1:{uiPort}/");
        var modelOrigin = new Uri($"http://127.0.0.1:{modelPort}/");
        string password = LoadDatabasePassword();
        environment["FORESIGHT_DESKTOP_DB_PORT"] = dbPort;
        environment["FORESIGHT_DESKTOP_DB_PASSWORD"] = password;
        environment["FORESIGHT_DESKTOP_MODEL_PORT"] = modelPort;
        environment["FORESIGHT_DESKTOP_EMBEDDING_PATH"] = embedding;
        environment["FORESIGHT_DESKTOP_SECRET"] = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
        environment["FORESIGHT_DESKTOP_LAUNCH_TOKEN"] = LaunchToken;
        environment["FORESIGHT_DESKTOP_UPLOAD_TEMP"] = uploadTemp;
        environment["HF_HUB_OFFLINE"] = "1";
        environment["TRANSFORMERS_OFFLINE"] = "1";
        environment["HF_HUB_DISABLE_TELEMETRY"] = "1";
        environment["PYTHONDONTWRITEBYTECODE"] = "1";
        environment["PGPASSWORD"] = password;

        status.Report("Opening the local database...");
        if (!File.Exists(Path.Combine(PgData, "PG_VERSION")))
        {
            var passwordFile = Path.Combine(profile, $"init-{Guid.NewGuid():N}.txt");
            try
            {
                await File.WriteAllTextAsync(passwordFile, password + "\n", Encoding.ASCII, cancel);
                await RunAsync(Pg("initdb"), ["-D", PgData, "-U", "foresight_desktop",
                    "--auth=scram-sha-256", "--no-locale", "--encoding=UTF8", "--pwfile", passwordFile], cancel);
            }
            finally
            {
                File.Delete(passwordFile);
            }
        }
        database = Start(Pg("postgres"), ["-D", PgData, "-h", "127.0.0.1", "-p", dbPort]);
        await WaitForDatabaseAsync(database, dbPort, cancel);
        string[] dbOptions = ["-h", "127.0.0.1", "-p", dbPort, "-U", "foresight_desktop"];
        var existing = await RunAsync(Pg("psql"), [..dbOptions, "-d", "postgres", "-tAc",
            "SELECT 1 FROM pg_database WHERE datname = 'foresight_desktop'"], cancel);
        if (existing.Trim() != "1")
            await RunAsync(Pg("createdb"), [..dbOptions, "foresight_desktop"], cancel);
        await RunAsync(Pg("psql"), [..dbOptions, "-d", "foresight_desktop", "-v", "ON_ERROR_STOP=1",
            "-c", "CREATE EXTENSION IF NOT EXISTS vector"], cancel);
        await RunAsync(Python, [Manage, "migrate", Settings, "--noinput"], cancel);

        status.Report("Loading the bundled model. This can take a moment on a CPU...");
        var modelProcess = Start(llama, ["--model", model, "--alias", "qwen3-4b-q4-k-m",
            "--host", "127.0.0.1", "--port", modelPort, "--ctx-size", "16384",
            "--n-gpu-layers", "0", "--parallel", "1", "--log-disable"]);
        await WaitForHttpAsync(modelProcess, new Uri(modelOrigin, "health"), false, cancel);
        var server = Start(Python, [Manage, "desktop_serve", Settings, "--port", uiPort]);
        await WaitForHttpAsync(server, Origin, true, cancel);
        Start(Python, [Manage, "desktop_worker", Settings]);
    }

    public bool IsLocal(string target) =>
        Uri.TryCreate(target, UriKind.Absolute, out var parsed) && parsed.Scheme == Origin.Scheme
        && parsed.Host == Origin.Host && parsed.Port == Origin.Port;

    private string LoadDatabasePassword()
    {
        string path = Path.Combine(profile, "database-key");
        if (File.Exists(path))
            return Encoding.ASCII.GetString(
                ProtectedData.Unprotect(File.ReadAllBytes(path), null, DataProtectionScope.CurrentUser));
        var random = Encoding.ASCII.GetBytes(Convert.ToHexString(RandomNumberGenerator.GetBytes(32)));
        File.WriteAllBytes(path, ProtectedData.Protect(random, null, DataProtectionScope.CurrentUser));
        return Encoding.ASCII.GetString(random);
    }

    private static int[] NewPorts()
    {
        var listeners = new List<TcpListener>();
        try
        {
            for (var i = 0; i < 3; i++)
            {
                var listener = new TcpListener(IPAddress.Loopback, 0);
                listener.Start();
                listeners.Add(listener);
            }
            return listeners.Select(listener => ((IPEndPoint)listener.LocalEndpoint).Port).ToArray();
        }
        finally
        {
            foreach (var listener in listeners)
                listener.Stop();
        }
    }

    private Process Start(string binary, string[] args, bool capture = false)
    {
        var info = new ProcessStartInfo(binary)
        {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
        };
        foreach (var key in info.Environment.Keys.Where(key =>
                 key.StartsWith("PG", StringComparison.OrdinalIgnoreCase) ||
                 key.StartsWith("PYTHON", StringComparison.OrdinalIgnoreCase) ||
                 key.Equals("DJANGO_SETTINGS_MODULE", StringComparison.OrdinalIgnoreCase) ||
                 key.Equals("GEMINI_API_KEY", StringComparison.OrdinalIgnoreCase)).ToArray())
            info.Environment.Remove(key);
        foreach (var arg in args)
            info.ArgumentList.Add(arg);
        foreach (var (key, value) in environment)
            info.Environment[key] = value;
        var process = Process.Start(info) ?? throw new InvalidOperationException("Could not start a bundled component.");
        try { children.Add(process); }
        catch { if (!process.HasExited) process.Kill(true); process.Dispose(); throw; }
        if (!capture)
        {
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
        }
        return process;
    }

    private async Task<string> RunAsync(string binary, string[] args, CancellationToken cancel)
    {
        using var process = Start(binary, args, capture: true);
        var output = process.StandardOutput.ReadToEndAsync(cancel);
        var errors = process.StandardError.ReadToEndAsync(cancel);
        await process.WaitForExitAsync(cancel);
        await errors;
        if (process.ExitCode != 0)
            throw new InvalidOperationException($"A local setup command failed ({Path.GetFileName(binary)}, exit {process.ExitCode}).");
        return await output;
    }

    private async Task WaitForDatabaseAsync(Process server, string port, CancellationToken cancel)
    {
        for (var i = 0; i < 80 && !server.HasExited; i++)
        {
            using var probe = Start(Pg("pg_isready"), ["-h", "127.0.0.1", "-p", port, "-t", "1"]);
            await probe.WaitForExitAsync(cancel);
            if (probe.ExitCode == 0)
                return;
            await Task.Delay(250, cancel);
        }
        throw new InvalidOperationException("The local database did not start.");
    }

    private static async Task WaitForHttpAsync(Process process, Uri uri, bool allowForbidden, CancellationToken cancel)
    {
        using var client = new HttpClient(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false })
        {
            Timeout = TimeSpan.FromSeconds(2),
        };
        for (var i = 0; i < 180 && !process.HasExited; i++)
        {
            cancel.ThrowIfCancellationRequested();
            try
            {
                using var result = await client.GetAsync(uri, cancel);
                if (result.IsSuccessStatusCode || (allowForbidden && result.StatusCode == HttpStatusCode.Forbidden))
                    return;
            }
            catch (HttpRequestException) { }
            catch (TaskCanceledException) when (!cancel.IsCancellationRequested) { }
            await Task.Delay(500, cancel);
        }
        throw new InvalidOperationException("A local runtime did not become ready.");
    }

    public void Dispose()
    {
        if (disposed)
            return;
        disposed = true;
        try
        {
            if (database is { HasExited: false })
            {
                using var stop = Start(Pg("pg_ctl"), ["stop", "-D", PgData, "-m", "fast", "-t", "5"]);
                stop.WaitForExit(6000);
            }
        }
        catch (Exception error)
        {
            Debug.WriteLine(error.GetType().Name);
        }
        finally
        {
            children.Dispose();
            database?.Dispose();
        }
    }
}
