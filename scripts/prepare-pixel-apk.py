#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage a separate launcher in build/ without modifying the official APK sources."""
from pathlib import Path
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET

os.chdir(Path(__file__).resolve().parents[1])
Path("build").mkdir(exist_ok=True)
app = Path(tempfile.mkdtemp(prefix="pixel-", dir="build")) / "app"
shutil.copytree("app", app)
(app.parent / "kernel").symlink_to(Path("kernel").resolve(), target_is_directory=True)
for path in app.rglob("*"):
    if path.suffix in {".java", ".xml", ".c", ".h"}:
        src = path.read_text()
        for sep in "._/":
            src = src.replace(sep.join(("dev", "idroid", "panel")),
                              sep.join(("dev", "idroid", "trace")))
        path.write_text(src)

def edit(path, before, after):
    src = path.read_text()
    if src.count(before) != 1:
        raise ValueError(f"Expected one {before!r} in {path}")
    path.write_text(src.replace(before, after))

manifest = app / "AndroidManifest.xml"
edit(manifest, 'android:label="iDroid"', 'android:label="iDroid GPU Diagnostics"')
java = app / "src/dev/idroid/panel"
# Avoid offering an official package as an update to a personal diagnostic build.
for activity in ("SetupActivity.java", "MainActivity.java"):
    edit(java / activity, "UpdateCheck.onLaunch(this);", "// Diagnostic build.")

edit(java / "Gpu.java", "final class Gpu {", '''final class Gpu {
    static Probe composition(Context c, Device device, Probe detected) {
        if (device == Device.PHONE && "Pixel 10 Pro".equals(android.os.Build.MODEL)
                && (detected == Probe.YES || detected == Probe.EXPERIMENTAL)
                && c.getSharedPreferences("panel", Context.MODE_PRIVATE).getBoolean("pixelCpuCompose", false))
            return Probe.APPS;
        return detected;
    }

    static int experiment(Context c) {
        if (!"Pixel 10 Pro".equals(android.os.Build.MODEL)) return 0;
        int mode = c.getSharedPreferences("panel", Context.MODE_PRIVATE).getInt("pixelSubmitTest", 0);
        return mode >= 0 && mode <= 11 ? mode : 0;
    }

    static int paceMode(Context c) {
        if (!"Pixel 10 Pro".equals(android.os.Build.MODEL)) return 0;
        android.content.SharedPreferences prefs = c.getSharedPreferences("panel", Context.MODE_PRIVATE);
        int mode = prefs.getInt("gpuPaceMode", prefs.getBoolean("gpuPace", false) ? 1 : 0);
        return mode >= 0 && mode <= 2 ? mode : 0;
    }''')
# Use the existing APPS route for wallpaper snapshots and the backboardd exclusion.
# Keep the actual driver attempt and its application rendering flags unchanged.
for prefix in ("Probe probe = ", "return "):
    edit(java / "Gpu.java", prefix + "a.effectiveProbe(device, home, log, from);",
         prefix + "composition(c, device, a.effectiveProbe(device, home, log, from));")
edit(java / "Gpu.java", "                // It listens once it has its device:", """
                if (trace) {
                    try {
                        // Keep the same file across rotations, including a rapid restart.
                        java.io.PrintStream events = new java.io.PrintStream(new java.io.FileOutputStream(log, true), true);
                        events.println("pixel-host launched unix_ms=" + System.currentTimeMillis()
                                + " experiment=" + experiment(c));
                        Thread watcher = new Thread(() -> {
                            try {
                                int status = p.waitFor();
                                events.println("pixel-host exit_observed unix_ms=" + System.currentTimeMillis()
                                        + " status=" + status);
                            } catch (InterruptedException interrupted) {
                                Thread.currentThread().interrupt();
                            } finally {
                                events.close();
                            }
                        }, "pixel-host-watch");
                        watcher.setDaemon(true);
                        watcher.start();
                    } catch (java.io.IOException unavailable) {
                        Log.w(TAG, "GPU event log unavailable");
                    }
                }
                // It listens once it has its device:""")
# Rotate after selection reads the previous failure. An empty start must not replace history.
edit(java / "Gpu.java", "            log.delete();\n            boolean prepDone", """            if ("Pixel 10 Pro".equals(android.os.Build.MODEL) && log.length() > 0) {
                for (int i = 5; i >= 2; --i) {
                    File older = new File(home, "gpu-host.previous." + i + ".log");
                    File newer = new File(home, i == 2 ? "gpu-host.previous.log"
                            : "gpu-host.previous." + (i - 1) + ".log");
                    if (newer.length() > 0 && !newer.renameTo(older)) Log.w(TAG, "GPU history rotation failed");
                }
                for (int i = 5; i >= 1; --i) {
                    File ring = new File(home, i == 1 ? "gpu-flight.log" : "gpu-flight." + (i - 1) + ".log");
                    File older = new File(home, "gpu-flight." + i + ".log");
                    if (ring.exists()) {
                        if (!ring.renameTo(older)) Log.w(TAG, "GPU flight rotation failed");
                    } else if (older.exists() && !older.delete()) {
                        Log.w(TAG, "GPU flight history cleanup failed");
                    }
                }
                File previous = new File(home, "gpu-host.previous.log");
                if (!log.renameTo(previous)) Log.w(TAG, "GPU log rotation failed, appending");
            } else {
                log.delete();
            }
            boolean prepDone""")
edit(java / "Gpu.java", "cmd.addAll(hostFlags(home));", '''cmd.addAll(hostFlags(home));
                boolean trace = "Pixel 10 Pro".equals(android.os.Build.MODEL)
                        && c.getSharedPreferences("panel", Context.MODE_PRIVATE).getBoolean("gpuTrace", false);
                boolean summary = trace && c.getSharedPreferences("panel", Context.MODE_PRIVATE)
                        .getBoolean("gpuSummary", false);
                if (trace && !summary) Collections.addAll(cmd, "--env",
                        "IDROID_GPU_FLIGHT=" + new File(home, "gpu-flight.log").getAbsolutePath());
                Collections.addAll(cmd, "--env", "IDROID_GPU_SUMMARY=" + (summary ? "1" : "0"),
                        "--env", "IDROID_GPU_TRACE=" + (trace ? "1" : "0"),
                        "--env", "IDROID_GPU_PACE=" + paceMode(c),
                        "--env", "IDROID_GPU_EXPERIMENT=" + experiment(c));''')
row = "g = group(getString(R.string.settings_developer_diagnostics));"
edit(java / "SettingsActivity.java", row, row + '''
        if ("Pixel 10 Pro".equals(android.os.Build.MODEL)) {
            android.content.SharedPreferences prefs = getSharedPreferences("panel", MODE_PRIVATE);
            ui.switchRow(g, getString(R.string.pixel_gpu_trace), getString(R.string.pixel_gpu_detail),
                    prefs.getBoolean("gpuTrace", false),
                    (button, checked) -> prefs.edit().putBoolean("gpuTrace", checked).apply());
            ui.switchRow(g, getString(R.string.pixel_summary), getString(R.string.pixel_summary_detail),
                    prefs.getBoolean("gpuSummary", false),
                    (button, checked) -> prefs.edit().putBoolean("gpuSummary", checked).apply());
            String[] modes = getResources().getStringArray(R.array.pixel_gpu_modes);
            int selectedMode = Gpu.paceMode(this);
            String modeTitle = getString(R.string.pixel_gpu_pace);
            row(g, modeTitle, modes[selectedMode], v ->
                    ui.choose(modeTitle, modes, selectedMode, which -> {
                        prefs.edit().putInt("gpuPaceMode", which).apply();
                        render();
                    }));
            ui.switchRow(g, getString(R.string.pixel_compose), getString(R.string.pixel_compose_detail),
                    prefs.getBoolean("pixelCpuCompose", false),
                    (button, checked) -> prefs.edit().putBoolean("pixelCpuCompose", checked).apply());
            String[] tests = getResources().getStringArray(R.array.pixel_tests);
            int selectedTest = Gpu.experiment(this);
            String testTitle = getString(R.string.pixel_test_title);
            row(g, testTitle, tests[selectedTest], v ->
                    ui.choose(testTitle, tests, selectedTest, which -> {
                        prefs.edit().putInt("pixelSubmitTest", which).apply();
                        render();
                    }));
            ui.footer(g, getString(R.string.pixel_gpu_pace_detail));
        }''')
for suffix, title, detail in [
    ("", "GPU diagnostics", "Takes effect on the next guest boot. Share logs immediately after a failure. Tracing may slow rendering."),
    ("-ja", "GPU診断", "次回のゲスト起動時に反映されます。障害の直後にログを共有してください。記録中は描画が遅くなる場合があります。"),
]:
    pace, standard, stability, explanation = (
        ("GPU互換モード（試験）", "標準", "安定性優先", "標準はGPUメモリ不足後のみ、安定性優先は起動時から送信の滞留を抑えます。次回のゲスト起動時に反映されます。")
        if suffix == "-ja" else
        ("GPU compatibility (experimental)", "Standard", "Stability first", "Standard paces after a GPU memory error. Stability first paces from startup. Applies on next guest boot.")
    )
    compose, compose_detail, test_title, pools, stale = (
        ("画面合成をCPUで実行", "iPhoneのbackboarddのみGPU対象から外し、アプリのGPU描画を維持します。次回起動時に反映されます。",
         "Vulkan比較実験", "コマンドプール再利用停止", "古いバッファ参照を消去")
        if suffix == "-ja" else
        ("CPU composition", "Exclude only backboardd on iPhone and retain app GPU rendering. Applies on next boot.",
         "Vulkan experiment", "Fresh command pools", "Clear stale buffer bindings")
    )
    combined = "既知の4組の拒否＋バリア修正＋初回OOMで再送信省略" if suffix == "-ja" else "Reject four pairs, add barrier dependency and skip first device OOM retry"
    trials = ("既知の4組を生成前に拒否（描画欠落の可能性）", "RenderPassのバリア依存関係を追加", "既知の4組の拒否＋バリア修正") if suffix == "-ja" else (
        "Reject four known pairs (may affect visuals)", "Add RenderPass barrier dependency", "Reject four pairs and add barrier dependency")
    hint = "4×MSAAで最適化の無効化を要求" if suffix == "-ja" else "Request no optimization for matching 4x MSAA"
    avoid = "既知の2組を生成前に拒否（描画欠落の可能性）" if suffix == "-ja" else "Reject two known shader pairs (may affect visuals)"
    cache = "失敗したパイプライン生成の反復を抑制" if suffix == "-ja" else "Cache pipeline refusals"
    bypass, summary, summary_detail = (
        ("初回OOMで描画の再送信を省略", "GPU診断を軽量化", "GPU診断時に統計と異常を中心に記録します。詳細な送信履歴は省略します。")
        if suffix == "-ja" else
        ("Skip draw retry on first device OOM", "Compact GPU diagnostics", "Keep statistics and failures and omit per-submit details when tracing.")
    )
    (app / f"res/values{suffix}/pixel_gpu.xml").write_text(f"""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<resources>
    <string name="pixel_compose">{compose}</string>
    <string name="pixel_compose_detail">{compose_detail}</string>
    <string name="pixel_test_title">{test_title}</string>
    <string-array name="pixel_tests"><item>OFF</item><item>vkQueueSubmit</item><item>{pools}</item><item>{stale}</item><item>{bypass}</item><item>{cache}</item><item>{hint}</item><item>{avoid}</item><item>{trials[0]}</item><item>{trials[1]}</item><item>{trials[2]}</item><item>{combined}</item></string-array>
    <string name="pixel_summary">{summary}</string>
    <string name="pixel_summary_detail">{summary_detail}</string>
    <string name="pixel_gpu_trace">{title}</string>
    <string name="pixel_gpu_detail">{detail}</string>
    <string-array name="pixel_gpu_modes"><item>OFF</item><item>{standard}</item><item>{stability}</item></string-array>
    <string name="pixel_gpu_pace">{pace}</string>
    <string name="pixel_gpu_pace_detail">{explanation}</string>
</resources>
""")

# Use the existing bounded logcat reader. Capture the trace before collecting other logs.
logs = java / "LogShare.java"
edit(logs, '"gpu-host.log", "gpu-probe.log"', '"gpu-host.log", "gpu-host.previous.log", "gpu-host.previous.2.log", "gpu-host.previous.3.log", "gpu-host.previous.4.log", "gpu-host.previous.5.log", "gpu-flight.log", "gpu-flight.1.log", "gpu-flight.2.log", "gpu-flight.3.log", "gpu-flight.4.log", "gpu-flight.5.log", "gpu-probe.log"')
edit(logs, "logcat(out);", 'logcat(out, "logcat.txt");')
edit(logs, "File home = Kernel.home(c);\n            text(out,", '''File home = Kernel.home(c);
            logcat(out, "gpu-trace.txt", "iDroidGPU:I", "*:S");
            text(out,''')
edit(logs, "void logcat(ZipOutputStream out)", "void logcat(ZipOutputStream out, String name, String... filters)")
edit(logs, 'p = new ProcessBuilder("logcat", "-d", "-v", "threadtime").redirectErrorStream(true).start();',
     '''ProcessBuilder command = new ProcessBuilder("logcat", "-d", "-v", "threadtime");
            java.util.Collections.addAll(command.command(), filters);
            p = command.redirectErrorStream(true).start();''')
edit(logs, 'text(out, "logcat.txt",', 'text(out, name,')
edit(logs, 'new ZipEntry("logcat.txt")', 'new ZipEntry(name)')

assert ET.parse(manifest).getroot().get("package") == "dev.idroid.trace"
# The generated script is one level below the root, like scripts/build-apk.sh.
script = Path("scripts/build-apk.sh").read_text().replace("app/", f"{app}/")
out = Path("build/pixel-apk.sh")
out.write_text(script)
edit(out, "KS=build/debug.keystore", "KS=build/pixel-debug.keystore")
edit(out, "O=build/apk", "O=build/pixel-apk")
print(app)
edit(out, 'BT="$SDK/build-tools/$(ls "$SDK/build-tools" | sort -V | tail -1)"',
     'BT="$SDK/build-tools/${BUILD_TOOLS:-37.0.0}"')
