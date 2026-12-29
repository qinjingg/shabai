<#
拾白 一键发版：改版本号 → 打代码包 →（可选）完整安装包 → SHA256 → 提交打 tag → 推送 → GitHub Release

用法（在仓库根目录，PowerShell）：
  .\tools\发布.ps1                       # 日常发版：只出代码包（几百 KB）
  .\tools\发布.ps1 -Version 1.5.1        # 先改版本号，再出代码包
  .\tools\发布.ps1 -Version 1.5.1 -Full  # 模型/运行库也变了：完整安装包 + 代码包
  .\tools\发布.ps1 -NoPush               # 只在本机打包，不提交不推送（先验货）

为什么日常只发代码包：安装目录里 runtime 590 MB + models 1.85 GB，但每次改版真正变的
只有 app.py 等几十 KB 脚本。代码包覆盖白名单文件，秒级完成，客户机不用重装 1.7 GB。
#>
param(
    [string]$Version = '',
    [switch]$Full,
    [switch]$NoPush,
    [string]$Notes = '',
    [string]$Iscc = ''
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $root 'Shibai\runtime\python.exe'
$dist = Join-Path $root 'dist'

function Read-Version {
    $line = Select-String -LiteralPath (Join-Path $root 'Shibai\version.py') `
        -Pattern '__version__\s*=\s*"([^"]+)"' | Select-Object -First 1
    if (-not $line) { throw '读不到 Shibai\version.py 里的 __version__' }
    return $line.Matches[0].Groups[1].Value
}

if (-not (Test-Path -LiteralPath $py)) { throw "找不到 $py（runtime 被移走了？）" }
$bump = Join-Path $root 'tools\bump.py'
$mkcode = Join-Path $root 'tools\mkcode.py'

# --- 1 版本号 ---
if ($Version) {
    Write-Host "[1/6] 改版本号 -> $Version"
    & $py -X utf8 $bump $Version
    if ($LASTEXITCODE -ne 0) { throw 'bump.py 失败' }
}
$ver = Read-Version
Write-Host "      当前版本 $ver"

# --- 2 代码包 ---
Write-Host '[2/6] 打代码包'
& $py -X utf8 $mkcode
if ($LASTEXITCODE -ne 0) { throw 'mkcode.py 失败' }

# --- 3 完整安装包（可选）---
if ($Full) {
    Write-Host '[3/6] 编译完整安装包（1.7 GB，约 10~20 分钟）'
    if (-not $Iscc) {
        $Iscc = @(
            'C:\Users\Administrator\InnoSetup6\ISCC.exe',
            'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
            'C:\Program Files\Inno Setup 6\ISCC.exe'
        ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    }
    if (-not $Iscc -or -not (Test-Path -LiteralPath $Iscc)) {
        throw '找不到 ISCC.exe，用 -Iscc "完整路径" 指定'
    }
    & $Iscc (Join-Path $root '安装包\拾白.iss') | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Inno 编译失败' }
} else {
    Write-Host '[3/6] 跳过完整安装包（加 -Full 才编译）'
}

# --- 4 校验值 ---
Write-Host '[4/6] 生成 SHA256'
$assets = @()
$assets += Get-ChildItem -LiteralPath $dist -File -Filter '*.zip' -ErrorAction SilentlyContinue
if ($Full) {
    $assets += Get-ChildItem -LiteralPath (Join-Path $root '安装包') -File -Filter "拾白-$ver-安装包.exe" -ErrorAction SilentlyContinue
}
if (-not $assets) { throw '没有可发布的文件（dist 里没有代码包）' }
$sums = foreach ($f in $assets) {
    '{0}  {1}' -f (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower(), $f.Name
}
$sumFile = Join-Path $dist 'SHA256SUMS.txt'
$sums | Set-Content -LiteralPath $sumFile -Encoding ascii
$sums | ForEach-Object { Write-Host "      $_" }

# --- 5 提交与打 tag ---
if ($NoPush) {
    Write-Host "[5/6] -NoPush：跳过提交。产物在 $dist"
    return
}

Write-Host '[5/6] 提交并打 tag'
Push-Location $root
try {
    $name = (git config user.name) 2>$null
    if (-not $name) { throw 'git 还没配身份，先跑：git config --global user.name "你的名字"; git config --global user.email "你的邮箱"' }

    git add -A
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit -m "chore(release): $ver"
        if ($LASTEXITCODE -ne 0) { throw 'git commit 失败' }
    } else {
        Write-Host '      没有文件改动，跳过 commit'
    }

    $tag = "v$ver"
    $exists = (git tag -l $tag) 2>$null
    if ($exists) { throw "tag $tag 已经存在。已发布的 tag 不要移动，改新版本号再发。" }
    $msg = if ($Notes) { $Notes } else { "拾白 $ver" }
    git tag -a $tag -m $msg
    if ($LASTEXITCODE -ne 0) { throw 'git tag 失败' }

    $remote = (git remote) 2>$null
    if (-not $remote) {
        Write-Host '      还没有 remote，本地已完成提交和 tag。'
        Write-Host '      接上 GitHub 后再跑：git remote add origin https://github.com/<账号>/shibai.git; git push -u origin master --tags'
        return
    }

    git push
    if ($LASTEXITCODE -ne 0) { throw 'git push 失败' }
    git push --tags
    if ($LASTEXITCODE -ne 0) { throw '推送 tag 失败' }

    # --- 6 GitHub Release ---
    Write-Host '[6/6] 发布 Release'
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
        Write-Host '      没装 gh（winget install GitHub.cli）。请到网页手动新建 Release，并上传：'
        $assets | ForEach-Object { Write-Host "        $($_.FullName)" }
        Write-Host "        $sumFile"
        return
    }
    $files = @($assets | ForEach-Object { $_.FullName }) + $sumFile
    $title = "拾白 $ver"
    & gh release create $tag @files --title $title --notes $msg
    if ($LASTEXITCODE -ne 0) { throw 'gh release create 失败' }
    Write-Host "`n完成：$title"
} finally {
    Pop-Location
}
