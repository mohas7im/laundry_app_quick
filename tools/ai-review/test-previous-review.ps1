# Regression checks for Select-PreviousReview. Run: powershell -ExecutionPolicy Bypass -File tools/ai-review/test-previous-review.ps1
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "previous-review.ps1")
$head = "a" * 40; $old = "b" * 40; $older = "c" * 40
function New-Review($sha, $verdict) { "### ChatGPT review of ``x```n`nVERDICT: $verdict`n`n<sub>Independent reviewer (Codex, effort medium). Valid only for commit $sha on main at $("d" * 40). Merge needs green CI.</sub>" }
$fail = 0
function Check($name, $got, $want) {
  if ($got -ne $want) { Write-Host "FAIL $name"; $script:fail++ } else { Write-Host "ok   $name" }
}
# 1. newest older-commit review wins, even if it came from a later page (input order does not matter)
$c = @(
  @{ login = "bot"; at = "2026-12-11T10:00:00Z"; body = (New-Review $older "BLOCK") },
  @{ login = "bot"; at = "2026-12-11T12:00:00Z"; body = (New-Review $old "CHANGES") }
) | ForEach-Object { [pscustomobject]$_ }
Check "newest older review" (Select-PreviousReview ($c[1], $c[0]) "bot" $head) (New-Review $old "CHANGES")
# 2. lookalike from another account is ignored
$fake = [pscustomobject]@{ login = "someone"; at = "2026-12-11T13:00:00Z"; body = (New-Review $old "APPROVE") }
Check "other account ignored" (Select-PreviousReview ($c + $fake) "bot" $head) (New-Review $old "CHANGES")
# 3. same-head rerun: a review of the current head is not "previous"
$same = [pscustomobject]@{ login = "bot"; at = "2026-12-11T14:00:00Z"; body = (New-Review $head "APPROVE") }
Check "same head excluded" (Select-PreviousReview ($c + $same) "bot" $head) (New-Review $old "CHANGES")
# 4. heading without the script footer is ignored
$nofoot = [pscustomobject]@{ login = "bot"; at = "2026-12-11T15:00:00Z"; body = "### ChatGPT review`n`nVERDICT: APPROVE" }
Check "no footer ignored" (Select-PreviousReview ($c + $nofoot) "bot" $head) (New-Review $old "CHANGES")
# 5. current-head review that quotes an older marker in its body is still the current head
$quoting = [pscustomobject]@{ login = "bot"; at = "2026-12-11T16:00:00Z"; body = ("### ChatGPT review`n`nquoted: Valid only for commit $old on main`n`n" + ((New-Review $head "APPROVE") -split "`n")[-1]) }
Check "quoted marker ignored" (Select-PreviousReview ($c + $quoting) "bot" $head) (New-Review $old "CHANGES")
# 6. nothing eligible -> null
Check "none" (Select-PreviousReview @($same) "bot" $head) $null
if ($fail) { Write-Host "$fail failed"; exit 1 } else { Write-Host "all passed" }
