param(
  [string]$Repo = "exam-scan-pipeline",
  [ValidateSet("public", "private")][string]$Visibility = "public"
)
# 首次发布：安装 gh → 登录 → 创建仓库 → 推送
$ErrorActionPreference = "Stop"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
  Write-Host "安装 GitHub CLI ..."
  winget install --id GitHub.cli -e --accept-source-agreements --accept-package-agreements
  $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [System.Environment]::GetEnvironmentVariable("Path", "User")
}

gh auth status 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "请在浏览器中完成 GitHub 登录 ..."
  gh auth login --web --git-protocol https
}

gh repo create $Repo --$Visibility --source . --remote origin --push
gh repo view $Repo --web
