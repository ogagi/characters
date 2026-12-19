param(
    [string] $Spec = (Join-Path $PSScriptRoot 'characters/commander.json'),
    [ValidateSet('author', 'assemble', 'all', 'validate')]
    [string] $Stage = 'all',
    [string] $Engine = 'C:/Program Files/Epic Games/UE_5.8'
)

$ErrorActionPreference = 'Stop'
$specPath = (Resolve-Path -LiteralPath $Spec).Path
$scriptPath = Join-Path $PSScriptRoot 'scripts/generate.py'
$python = Join-Path $Engine 'Engine/Binaries/ThirdParty/Python3/Win64/python.exe'
$editor = Join-Path $Engine 'Engine/Binaries/Win64/UnrealEditor-Cmd.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Unreal's bundled Python was not found in $Engine."
}
& $python $scriptPath --validate $specPath
if ($LASTEXITCODE -ne 0) {
    throw 'Invalid character specification.'
}
if ($Stage -eq 'validate') {
    return
}

$coreData = Join-Path $Engine 'Engine/Plugins/MetaHuman/MetaHumanCharacter/Content/Optional'
foreach ($folder in @('Presets', 'TextureSynthesis', 'BodyTextures')) {
    if (!(Test-Path -LiteralPath (Join-Path $coreData $folder) -PathType Container)) {
        throw "MetaHuman Creator Core Data is missing ($folder). Enable it in Epic Games Launcher under Unreal Engine > Library > Unreal 5.8 > Options."
    }
}

$projectPath = Join-Path $PSScriptRoot 'CharacterGenerator.uproject'
$logDirectory = Join-Path $PSScriptRoot 'Saved/Logs'
$null = New-Item -ItemType Directory -Path $logDirectory -Force
$log = Join-Path $logDirectory ('generate-' + [Guid]::NewGuid().ToString('N') + '.log')
$oldSpec = $env:CHARACTER_GENERATOR_SPEC
$oldStage = $env:CHARACTER_GENERATOR_STAGE
try {
    $env:CHARACTER_GENERATOR_SPEC = $specPath
    $env:CHARACTER_GENERATOR_STAGE = $Stage
    & $editor $projectPath "-ExecutePythonScript=$scriptPath" "-AbsLog=$log" -unattended -NoSplash
    $editorExit = $LASTEXITCODE
} finally {
    $env:CHARACTER_GENERATOR_SPEC = $oldSpec
    $env:CHARACTER_GENERATOR_STAGE = $oldStage
}
if ($editorExit -ne 0 -or !(Test-Path -LiteralPath $log) -or
    !(Select-String -LiteralPath $log -SimpleMatch 'CharacterGenerator finished successfully' -Quiet)) {
    throw "Unreal did not complete character generation. Check $log."
}
Write-Output "MetaHuman $Stage completed. Log: $log"
