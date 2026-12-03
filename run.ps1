param([Parameter(ValueFromRemainingArguments=$true)][string[]]$AppArguments)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$ollama = Join-Path $projectRoot 'runtime\ollama\ollama.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Project .venv is missing; see README.md.' }
$env:OLLAMA_MODELS = Join-Path $projectRoot 'models\ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:AERODOCTOR_MODEL = 'aerodoctor-qwen'
$env:AERODOCTOR_RETRIEVAL = 'dense'
Set-Location -LiteralPath $projectRoot
try { $tags = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3 }
catch {
    if (-not (Test-Path -LiteralPath $ollama)) { throw 'Local Ollama installation is missing; see README.md.' }
    Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $projectRoot 'runtime\ollama-stdout.log') `
        -RedirectStandardError (Join-Path $projectRoot 'runtime\ollama-stderr.log') | Out-Null
    $tags = $null
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Milliseconds 500
        try { $tags = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; break } catch {}
    }
    if ($null -eq $tags) { throw 'Ollama did not become ready; inspect runtime logs.' }
}
if (@($tags.models.name) -notcontains 'aerodoctor-qwen:latest') {
    & $ollama create aerodoctor-qwen -f (Join-Path $projectRoot 'config\Modelfile')
    if ($LASTEXITCODE -ne 0) { throw 'Qwen import failed.' }
}
if (-not $AppArguments) { $AppArguments = @('demo') }
& $python -X utf8 (Join-Path $projectRoot 'app.py') @AppArguments
exit $LASTEXITCODE
