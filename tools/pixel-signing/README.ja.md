<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Pixel 10 Pro 診断版の固定署名

Windows 11 の Windows Terminal で PowerShell を開きます。管理者権限は不要です。対象は dev.idroid.trace のみです。公式版のアンインストールやデータ消去は不要です。

## 初回の準備

1. [Eclipse Temurin](https://adoptium.net/temurin/releases/?version=21) から Windows 用 JDK 21 の MSI を導入します。インストール時に JAVA_HOME の設定を選びます。JRE 単体では不足します。
2. [Android Studio](https://developer.android.com/studio) を導入し、SDK Manager → SDK Tools → Show Package Details で Android SDK Build-Tools 37.0.0 をインストールします。署名だけなら Android Studio でプロジェクトを開く必要はありません。
3. 新しい PowerShell を開き、スクリプトを確認したうえで、そのあるフォルダーに移動します。ダウンロード由来でブロックされる場合は、内容を確認したこのファイルだけに Unblock-File を使用します。組織の実行ポリシーには従ってください。

~~~powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
& "$env:JAVA_HOME\bin\java.exe" -version
& "$env:JAVA_HOME\bin\keytool.exe" -help
& "$env:ANDROID_HOME\build-tools\37.0.0\apksigner.bat" version
Get-Command "$env:ANDROID_HOME\build-tools\37.0.0\aapt2.exe"
.\Pixel-Sign.ps1 Init
~~~

SDK の場所が異なる場合は SDK Manager の Android SDK Location に合わせてください。JDK の場所も -Jdk、SDK は -Sdk で指定できます。

Init は初回のみです。keytool のプロンプトで長い固有のパスワードを設定し、確認入力と証明書出力時の再入力を行います。入力は表示されません。録画、トランスクリプト、パイプ、リダイレクトは使わないでください。パスワードをコマンド引数やファイルに書かないでください。

鍵は %LOCALAPPDATA%\iDroidPixelSigning\pixel.p12、照合用の公開証明書は同じ場所の pixel.cer です。このフォルダーを暗号化したオフライン媒体にバックアップし、パスワードは別管理してください。Git、共有フォルダー、Actions、ログには入れません。既存フォルダーがある場合は Init が停止します。証明書出力だけ失敗した場合は鍵を作り直さず、pixel.cer がないことを確認して次を実行します。

~~~powershell
$vault = "$env:LOCALAPPDATA\iDroidPixelSigning"
if (!(Test-Path "$vault\pixel.cer") -and (Test-Path "$vault\pixel.p12")) {
    & "$env:JAVA_HOME\bin\keytool.exe" -exportcert -keystore "$vault\pixel.p12" -storetype PKCS12 -alias pixel-gpu -file "$vault\pixel.cer"
}
~~~

## 初回と更新時の共通手順

同じ Actions 実行の Pixel10Pro-APK と Pixel10Pro-symbols を1日以内に取得し、実行ごとに新しいフォルダーにまとめて展開します。下の例では APK と apk.sha256、スクリプトを同じ場所に置きます。自分の Fork の信頼できるコミットであることを確認してください。

~~~powershell
$apk = '.\iDroid-Pixel10Pro-Diagnostics.apk'
$hash = ((Get-Content .\apk.sha256 -Raw) -split '\s+')[0]
if ((Get-FileHash $apk -Algorithm SHA256).Hash -ne $hash) { throw 'APK mismatch' }
.\Pixel-Sign.ps1 Sign $apk
.\Pixel-Sign.ps1 Verify .\iDroid-Pixel10Pro-Diagnostics.fixed.apk
~~~

Sign は元の署名を検証し、Build Tools の apksigner.jar を Java から起動します。プロンプトで初回のパスワードを入力します。証明書の SHA-256 が保存済みの pixel.cer と一致した場合だけ固定署名版を出力します。Verify は同じ照合を再実行します。元の APK と既存の出力は上書きしません。

初回から **.fixed.apk だけ** を端末にコピーしてインストールします。以後は同じ鍵、同じパッケージ、同じか新しい versionCode が必要です。別署名の診断版を導入済みの場合は、データを保全してから対処してください。署名変更後は APK 自体のハッシュが変わります。対応する symbols と revision.txt は実行ごとに保管します。
