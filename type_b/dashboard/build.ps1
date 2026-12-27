# Build with the signed x64 runtime files from Microsoft.Web.WebView2 1.0.4402.50.
param([Parameter(Mandatory)][string]$Sdk)
$ErrorActionPreference='Stop'
$dest=Join-Path $PSScriptRoot 'runtime'
New-Item -ItemType Directory -Path $dest -Force | Out-Null
$files=@{
    'lib\net462\Microsoft.Web.WebView2.Core.dll'='E0D7CE1A7CD11F5BA3CA15986EEF8FEE405B40B72AA69D0FA98030BAA910B9E7'
    'runtimes\win-x64\native\WebView2Loader.dll'='AAB9CEDC175F7C4173A864E4D8B5708CCDE7A2BD5FD07EA7365E85944E6AAFF3'
}
foreach($name in $files.Keys){
    $src=Join-Path $Sdk $name
    if ((Get-FileHash -LiteralPath $src).Hash -ne $files[$name]) {throw 'Unexpected WebView2 dependency'}
    $sig=Get-AuthenticodeSignature -FilePath $src
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notlike 'CN=Microsoft Corporation,*'){throw 'Invalid Microsoft signature'}
    Copy-Item -LiteralPath $src -Destination $dest -Force
}
foreach($name in 'LICENSE.txt','NOTICE.txt'){Copy-Item -LiteralPath (Join-Path $Sdk $name) -Destination $dest -Force}
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 "/out:$dest\UsageHost.exe" /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$dest\Microsoft.Web.WebView2.Core.dll" "$PSScriptRoot\UsageHost.cs"
if ($LASTEXITCODE) {throw 'UsageHost compilation failed'}
