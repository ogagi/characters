param(
    [ValidateSet('build', 'pilot', 'final')]
    [string] $Phase = 'build',
    [string] $Engine = 'C:/Program Files/Epic Games/UE_5.8'
)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$editor = Join-Path $Engine 'Engine/Binaries/Win64/UnrealEditor-Cmd.exe'
$logDirectory = Join-Path $project 'Saved/CommanderDemo'
$null = New-Item -ItemType Directory -Path $logDirectory -Force
$log = Join-Path $logDirectory "$Phase.log"
$script = Join-Path $PSScriptRoot 'commander_demo.py'
$previous = $env:COMMANDER_DEMO_PHASE
try {
    $env:COMMANDER_DEMO_PHASE = $Phase
    & $editor (Join-Path $project 'CharacterGenerator.uproject') "-ExecutePythonScript=$script" "-AbsLog=$log" -unattended -NoSplash -RenderOffscreen '-ExecCmds=Slate.bAllowThrottling 0'
    $result = $LASTEXITCODE
} finally {
    $env:COMMANDER_DEMO_PHASE = $previous
}
$marker = if ($Phase -eq 'build') { 'COMMANDER_SCENE_OK' } else { "COMMANDER_RENDER_DONE $Phase success=True" }
if ($result -ne 0 -or !(Select-String -LiteralPath $log -SimpleMatch $marker -Quiet)) {
    throw "Unreal demo $Phase failed. Inspect $log."
}
Write-Output "Unreal demo $Phase completed. Log: $log"
