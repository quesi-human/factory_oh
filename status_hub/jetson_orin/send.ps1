param(
    [Parameter(Mandatory=$true)]
    [ValidatePattern('^[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9][a-zA-Z0-9_.-]*$')]
    [string]$Target,
    [ValidateRange(1,65535)][int]$Port = 22
)
$ErrorActionPreference = "Stop"
$zip = (Resolve-Path "$PSScriptRoot/../../.local_model/SO101_Orin_Super_FP16.zip").Path
$installer = Join-Path $PSScriptRoot "install_orin.py"
if ((Get-FileHash -LiteralPath $zip).Hash -ne "A540DA0B9CAA0CC816A80F8DE9CDE9A491E726B78C6F2AE9B50E2218DEB5CBB4") {
    throw "Unexpected SO101 archive"
}
$folder = "ssafy_ws/so101_" + [guid]::NewGuid().ToString('N').Substring(0,12)
& ssh -p $Port $Target "mkdir -p ssafy_ws && mkdir $folder"
if ($LASTEXITCODE) { throw "SSH directory creation failed" }
& scp -P $Port $installer $zip "${Target}:$folder/"
if ($LASTEXITCODE) { throw "Transfer failed" }
Write-Output "Run on Jetson in jetson_ai:"
Write-Output "cd ~/$folder && python -u install_orin.py"
