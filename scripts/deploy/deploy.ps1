# 构建 Consilium 现场取证所用的 ThreshCore 后端 Jar。
# 用法：.\scripts\deploy\deploy.ps1
# DEPLOY_OUT 指定产物目录，SKIP_TESTS=0 执行 Maven 测试。
$ErrorActionPreference = 'Stop'

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Out = if ($env:DEPLOY_OUT) { $env:DEPLOY_OUT } else { Join-Path $Root 'deploy\release' }
$RunTests = $env:SKIP_TESTS -eq '0' -or $env:PROD_BUILD -eq '1' -or $env:KYLIN_PROD_BUILD -eq '1'

if (-not (Get-Command mvn -ErrorAction SilentlyContinue)) {
    throw '未找到 mvn，请先安装并加入 PATH。'
}

Push-Location $Root
try {
    $MavenArgs = if ($RunTests) { @('package') } else { @('-DskipTests', 'package') }
    mvn @MavenArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Maven 构建失败，退出码 $LASTEXITCODE"
    }

    $Jar = Get-ChildItem -LiteralPath (Join-Path $Root 'target') -Filter 'award-log-*.jar' -File |
        Where-Object { $_.Name -notmatch '-(sources|javadoc)\.jar$' } |
        Select-Object -First 1
    if (-not $Jar) {
        throw '未在 target 目录找到 award-log 可执行 Jar。'
    }

    New-Item -ItemType Directory -Path $Out -Force | Out-Null
    Copy-Item -LiteralPath $Jar.FullName -Destination (Join-Path $Out 'award-log.jar') -Force

    @'
ThreshCore 取证后端部署说明

配置 MariaDB 和应用环境变量后运行 java -jar award-log.jar。
默认监听 8088，上下文路径为 /award-log。
在 Consilium 仓库按 competition/aios-multiagent/DEMO_RUNBOOK.md 启动 Python 工作台。
'@ | Set-Content -LiteralPath (Join-Path $Out 'README-DEPLOY.txt') -Encoding UTF8
    Get-ChildItem -LiteralPath $Out | Format-Table Name, Length
} finally {
    Pop-Location
}
