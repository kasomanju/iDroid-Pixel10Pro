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
    static int paceMode(Context c) {
        if (!"Pixel 10 Pro".equals(android.os.Build.MODEL)) return 0;
        android.content.SharedPreferences prefs = c.getSharedPreferences("panel", Context.MODE_PRIVATE);
        int mode = prefs.getInt("gpuPaceMode", prefs.getBoolean("gpuPace", false) ? 1 : 0);
        return mode >= 0 && mode <= 2 ? mode : 0;
    }''')
edit(java / "Gpu.java", "cmd.addAll(hostFlags(home));", '''cmd.addAll(hostFlags(home));
                boolean trace = "Pixel 10 Pro".equals(android.os.Build.MODEL)
                        && c.getSharedPreferences("panel", Context.MODE_PRIVATE).getBoolean("gpuTrace", false);
                Collections.addAll(cmd, "--env", "IDROID_GPU_TRACE=" + (trace ? "1" : "0"),
                        "--env", "IDROID_GPU_PACE=" + paceMode(c));''')
row = "g = group(getString(R.string.settings_developer_diagnostics));"
edit(java / "SettingsActivity.java", row, row + '''
        if ("Pixel 10 Pro".equals(android.os.Build.MODEL)) {
            android.content.SharedPreferences prefs = getSharedPreferences("panel", MODE_PRIVATE);
            ui.switchRow(g, getString(R.string.pixel_gpu_trace), getString(R.string.pixel_gpu_detail),
                    prefs.getBoolean("gpuTrace", false),
                    (button, checked) -> prefs.edit().putBoolean("gpuTrace", checked).apply());
            String[] modes = getResources().getStringArray(R.array.pixel_gpu_modes);
            int selectedMode = Gpu.paceMode(this);
            String modeTitle = getString(R.string.pixel_gpu_pace);
            row(g, modeTitle, modes[selectedMode], v ->
                    ui.choose(modeTitle, modes, selectedMode, which -> {
                        prefs.edit().putInt("gpuPaceMode", which).apply();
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
    (app / f"res/values{suffix}/pixel_gpu.xml").write_text(f"""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<resources>
    <string name="pixel_gpu_trace">{title}</string>
    <string name="pixel_gpu_detail">{detail}</string>
    <string-array name="pixel_gpu_modes"><item>OFF</item><item>{standard}</item><item>{stability}</item></string-array>
    <string name="pixel_gpu_pace">{pace}</string>
    <string name="pixel_gpu_pace_detail">{explanation}</string>
</resources>
""")

# Use the existing bounded logcat reader. Capture the trace before collecting other logs.
logs = java / "LogShare.java"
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
