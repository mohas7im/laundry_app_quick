# Picks the reviewer's own previous review of a PR (used by review.ps1; tested by test-previous-review.ps1).
# A comment counts only if: posted by $Me, starts with the review heading, carries the script's footer with a
# full 40-character commit SHA, and that SHA is not the commit being reviewed now. Newest by time wins.
function Select-PreviousReview {
  param([object[]]$Comments, [string]$Me, [string]$Sha)
  # The footer is the script's last line; take the SHA from there only, not from quoted text above it.
  $rx = '<sub>Independent reviewer[^\n]*Valid only for commit ([0-9a-f]{40}) on main at [0-9a-f]{40}\.[^\n]*</sub>\s*$'
  $ok = @($Comments | Where-Object {
      $_.login -eq $Me -and $_.body -match '^### ChatGPT review' -and $_.body -match $rx -and $Matches[1] -ne $Sha
    } | Sort-Object { [datetime]$_.at })
  if ($ok.Count -eq 0) { return $null }
  return $ok[-1].body
}
