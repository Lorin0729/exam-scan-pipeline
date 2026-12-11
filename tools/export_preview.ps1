param(
  [Parameter(Mandatory = $true)][string]$Pptx,
  [Parameter(Mandatory = $true)][string]$OutDir
)
# 用 PowerPoint COM 把幻灯片导出为 PNG，便于逐页检查文字溢出。
$ErrorActionPreference = "Stop"
$src = (Resolve-Path $Pptx).Path
if (Test-Path $OutDir) { Remove-Item $OutDir -Recurse -Force }
New-Item -ItemType Directory -Path $OutDir | Out-Null

$app = New-Object -ComObject PowerPoint.Application
try {
  $pres = $app.Presentations.Open($src, $true, $false, $false)
  $pres.SaveAs((Resolve-Path $OutDir).Path, 18)
  $pres.Close()
}
finally {
  $app.Quit()
  [System.Runtime.Interopservices.Marshal]::ReleaseComObject($app) | Out-Null
}
Get-ChildItem $OutDir | Select-Object Name
