<#
  Independent PR review by ChatGPT (Codex CLI), posted as a PR comment.

  Usage (from the repo root, on a machine where `gh` and `codex` are logged in):
    powershell -ExecutionPolicy Bypass -File tools/ai-review/review.ps1 -Pr 12
    powershell -ExecutionPolicy Bypass -File tools/ai-review/review.ps1 -Pr 12 -NoPost   # print only

  The reviewer gets: the checklist, the standards, the PR description, the diff and the
  changed files at the PR head. It runs read-only and does not touch your working copy.
  Its first line is a verdict: VERDICT: APPROVE | CHANGES | BLOCK
#>
param(
  [Parameter(Mandatory = $true)][int]$Pr,
  [string]$Repo = "mohas7im/laundry_app_quick",
  [string]$Effort = "medium",
  [switch]$NoPost
)
$ErrorActionPreference = "Continue"
$root = (git rev-parse --show-toplevel).Trim()
$work = Join-Path $env:TEMP ("ai-review-$Pr-" + (Get-Date -Format "yyyyMMddHHmmss"))
New-Item -ItemType Directory -Force $work | Out-Null

$meta = gh pr view $Pr -R $Repo --json title,body,headRefName,baseRefName,headRefOid,additions,deletions,changedFiles,files | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or -not $meta) { throw "Cannot read PR #$Pr" }
$sha = $meta.headRefOid
git fetch -q origin $meta.headRefOid 2>$null

$diffText = (gh pr diff $Pr -R $Repo) -join "`n"
if ($LASTEXITCODE -ne 0) { throw "Cannot read the diff of PR #$Pr" }
if ($diffText.Length -gt 180000) { $diffText = $diffText.Substring(0, 180000) + "`n[diff truncated]" }

# Full text of changed files at the PR head, read from git (no checkout).
$ctx = ""
foreach ($f in $meta.files) {
  $p = $f.path
  if ($p -match 'package-lock\.json$|/migrations/|\.(png|jpg|svg|ico|lock)$') { continue }
  $text = (git show "$($meta.headRefOid):$p" 2>$null) -join "`n"
  if ($text -and $text.Length -lt 60000) { $ctx += "`n----- FILE: $p -----`n$text" }
  if ($ctx.Length -gt 200000) { $ctx += "`n[more files omitted]"; break }
}

# Rules come from the base branch so a PR cannot weaken its own review.
$base = $meta.baseRefName
$checklist = (git show "origin/${base}:docs/engineering/REVIEW-CHECKLIST.md" 2>$null) -join "`n"
if (-not $checklist) { $checklist = Get-Content (Join-Path $root "docs/engineering/REVIEW-CHECKLIST.md") -Raw }
$standards = (git show "origin/${base}:docs/engineering/STANDARDS.md" 2>$null) -join "`n"
if (-not $standards) { $standards = Get-Content (Join-Path $root "docs/engineering/STANDARDS.md") -Raw }

$prompt = @"
You are the REVIEWER on a two-model team. Another model wrote this PR. Review it independently and strictly.
Do not change any file.

Follow this checklist exactly:
$checklist

Project standards:
$standards

PR #${Pr}: $($meta.title)  ($($meta.headRefName) -> $base; +$($meta.additions) -$($meta.deletions), $($meta.changedFiles) files)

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

[IO.File]::WriteAllText($promptFile, $prompt, (New-Object System.Text.UTF8Encoding $false))
Get-Content $promptFile -Raw | codex exec --skip-git-repo-check -s read-only -c "model_reasoning_effort=$Effort" -o $outFile - *> (Join-Path $work "codex.log")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $outFile)) { throw "Codex produced no review. See $work\codex.log" }

$review = Get-Content $outFile -Raw
$first = ($review.Trim() -split "`r?`n")[0].Trim()
if ($first -notmatch '^VERDICT: (APPROVE|CHANGES|BLOCK)$') { throw "Reviewer did not start with a valid verdict line. Not posted. See $outFile" }
$verdict = $first
# Do not post a review of an old commit.
$now = (gh pr view $Pr -R $Repo --json headRefOid | ConvertFrom-Json).headRefOid
if ($now -ne $sha) { throw "PR #$Pr moved from $sha to $now during review. Not posted; run again." }

$body = "### ChatGPT review of ``$($sha.Substring(0,7))```n`n$review`n`n<sub>Independent reviewer (Codex, effort $Effort). Valid only for commit $sha. Merge needs green CI and VERDICT: APPROVE on the same commit. See docs/engineering/TEAM-WORKFLOW.md.</sub>"
if ($NoPost) { $body } else {
  $bodyFile = Join-Path $work "comment.md"
  [IO.File]::WriteAllText($bodyFile, $body, (New-Object System.Text.UTF8Encoding $false))
  gh pr comment $Pr -R $Repo --body-file $bodyFile | Out-Null
  Write-Output "Posted review on PR #$Pr. $verdict"
}
