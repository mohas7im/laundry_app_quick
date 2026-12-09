<#
  Independent PR review by ChatGPT (Codex CLI), posted as a PR comment.

  Usage (from the repo root, on a machine where `gh` and `codex` are logged in):
    powershell -ExecutionPolicy Bypass -File tools/ai-review/review.ps1 -Pr 12
    powershell -ExecutionPolicy Bypass -File tools/ai-review/review.ps1 -Pr 12 -NoPost      # print only

  The reviewer gets: the checklist, the standards, the PR description and the diff.
  It runs read-only (cannot change files). Its first line is a verdict:
  VERDICT: APPROVE | CHANGES | BLOCK
#>
param(
  [Parameter(Mandatory = $true)][int]$Pr,
  [string]$Repo = "mohas7im/laundry_app_quick",
  [string]$Effort = "medium",
  [switch]$NoPost
)
$ErrorActionPreference = "Stop"
$root = (git rev-parse --show-toplevel).Trim()
$work = Join-Path $env:TEMP "ai-review-$Pr"
New-Item -ItemType Directory -Force $work | Out-Null

# Check out the PR head so the reviewer can open whole files, not only the diff.
gh pr checkout $Pr -R $Repo --force | Out-Null

$meta = gh pr view $Pr -R $Repo --json title,body,headRefName,baseRefName,additions,deletions,changedFiles | ConvertFrom-Json
$diff = gh pr diff $Pr -R $Repo
$diffText = ($diff -join "`n")
if ($diffText.Length -gt 180000) { $diffText = $diffText.Substring(0, 180000) + "`n[diff truncated; open the files in the checkout]" }

# Full text of changed files (the sandbox may not let the reviewer open files itself).
$files = gh pr view $Pr -R $Repo --json files --jq '.files[].path'
$ctx = ""
foreach ($p in $files) {
  if ($p -match 'package-lock\.json$|/migrations/|\.(png|jpg|svg|ico|lock)$') { continue }
  $full = Join-Path $root $p
  if ((Test-Path $full) -and ((Get-Item $full).Length -lt 60000)) {
    $ctx += "`n----- FILE: $p -----`n" + (Get-Content $full -Raw)
  }
  if ($ctx.Length -gt 200000) { $ctx += "`n[more files omitted]"; break }
}

$checklist = Get-Content (Join-Path $root "docs/engineering/REVIEW-CHECKLIST.md") -Raw
$standards = Get-Content (Join-Path $root "docs/engineering/STANDARDS.md") -Raw

$prompt = @"
You are the REVIEWER on a two-model team. Another model wrote this PR. Review it independently and strictly.
Do not change any file. You may open files in this checkout to understand context.

Follow this checklist exactly:
$checklist

Project standards:
$standards

PR #$Pr: $($meta.title)  ($($meta.headRefName) -> $($meta.baseRefName); +$($meta.additions) -$($meta.deletions), $($meta.changedFiles) files)

PR description (requirements first):
$($meta.body)

Diff:
$diffText

Changed files at the PR head (for context):
$ctx

Output: first line exactly 'VERDICT: APPROVE', 'VERDICT: CHANGES' or 'VERDICT: BLOCK'. Then findings as a short Markdown list. Under 500 words.
"@

$promptFile = Join-Path $work "prompt.md"
$outFile = Join-Path $work "review.md"
Set-Content -Path $promptFile -Value $prompt -Encoding utf8
Get-Content $promptFile -Raw | codex exec -s read-only -c "model_reasoning_effort=$Effort" -o $outFile - *> (Join-Path $work "codex.log")
if (-not (Test-Path $outFile)) { throw "Codex produced no review. See $work\codex.log" }

$review = Get-Content $outFile -Raw
$verdict = ($review -split "`n" | Select-String -Pattern '^VERDICT:\s*(APPROVE|CHANGES|BLOCK)' | Select-Object -First 1)
if (-not $verdict) { $verdict = "VERDICT: CHANGES (no clear verdict returned)" }

$body = "### ChatGPT review`n`n$review`n`n<sub>Independent reviewer (Codex, effort $Effort). Merge needs green CI and VERDICT: APPROVE. See docs/engineering/TEAM-WORKFLOW.md.</sub>"
if ($NoPost) { $body } else {
  $bodyFile = Join-Path $work "comment.md"
  Set-Content -Path $bodyFile -Value $body -Encoding utf8
  gh pr comment $Pr -R $Repo --body-file $bodyFile | Out-Null
  Write-Output "Posted review on PR #$Pr. $verdict"
}
git checkout - 2>$null | Out-Null
