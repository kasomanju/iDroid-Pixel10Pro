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

edit(java / "Gpu.java", "cmd.addAll(hostFlags(home));", '''cmd.addAll(hostFlags(home));
                boolean trace = "Pixel 10 Pro".equals(android.os.Build.MODEL)
                        && c.getSharedPreferences("panel", Context.MODE_PRIVATE).getBoolean("gpuTrace", false);
                boolean pace = "Pixel 10 Pro".equals(android.os.Build.MODEL)
                        && c.getSharedPreferences("panel", Context.MODE_PRIVATE).getBoolean("gpuPace", false);
                Collections.addAll(cmd, "--env", "IDROID_GPU_TRACE=" + (trace ? "1" : "0"),
                        "--env", "IDROID_GPU_PACE=" + (pace ? "1" : "0"));''')
row = "g = group(getString(R.string.settings_developer_diagnostics));"
edit(java / "SettingsActivity.java", row, row + '''
        if ("Pixel 10 Pro".equals(android.os.Build.MODEL)) {
            android.content.SharedPreferences prefs = getSharedPreferences("panel", MODE_PRIVATE);
            ui.switchRow(g, getString(R.string.pixel_gpu_trace), getString(R.string.pixel_gpu_detail),
                    prefs.getBoolean("gpuTrace", false),
                    (button, checked) -> prefs.edit().putBoolean("gpuTrace", checked).apply());
            ui.switchRow(g, getString(R.string.pixel_gpu_pace), getString(R.string.pixel_gpu_pace_detail),
                    prefs.getBoolean("gpuPace", false),
                    (button, checked) -> prefs.edit().putBoolean("gpuPace", checked).apply());
        }''')
for suffix, title, detail in [
    ("", "GPU diagnostics", "Takes effect on the next guest boot. Share logs immediately after a failure. Tracing may slow rendering."),
    ("-ja", "GPU診断", "次回のゲスト起動時に反映されます。障害の直後にログを共有してください。記録中は描画が遅くなる場合があります。"),
]:
    pace, explanation = (
        ("GPU互換モード（試験）", "次回起動から、GPU送信時のメモリ不足後に一時的に送信を抑えます。")
        if suffix == "-ja" else
        ("GPU compatibility (experimental)", "Temporarily pace submissions after a GPU memory error. Takes effect on next boot.")
    )
    (app / f"res/values{suffix}/pixel_gpu.xml").write_text(f"""<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<resources>
    <string name="pixel_gpu_trace">{title}</string>
    <string name="pixel_gpu_detail">{detail}</string>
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
