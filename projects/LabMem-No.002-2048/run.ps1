param([Parameter(ValueFromRemainingArguments = $true)]$Rest)

# Project launcher: activates the venv, fixes the Windows NO_PROXY entry that
# breaks httpx (its "[::1]" form is not a valid URL pattern), and points HF at
# a project-local cache.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONPATH = "$root\src"
$env:NO_PROXY = "localhost,127.0.0.1,::1"
$env:no_proxy = $env:NO_PROXY
$env:HF_HOME = "$root\.hf"
$env:TOKENIZERS_PARALLELISM = "false"
& "$root\.venv\Scripts\python.exe" @Rest
