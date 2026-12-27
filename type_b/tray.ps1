param([int]$PetPid, [string]$StopName)
if (-not $PetPid) {
    & (Join-Path $PSScriptRoot '..\start-type-b.cmd')
    return
}
& (Join-Path $PSScriptRoot '..\quota\tray.ps1') -PetPid $PetPid -StopName $StopName -TypeB
