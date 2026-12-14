type OwnerWorkspace = "boss" | "full"

const storageKey = "comfort-owner-workspace"

export function ownerWorkspace(): OwnerWorkspace {
  try {
    const saved = window.localStorage.getItem(storageKey)
    if (saved === "boss" || saved === "full") return saved
  } catch {
    // Some browsers block storage. Use the screen size for this visit.
  }
  return window.matchMedia("(min-width: 1024px)").matches ? "full" : "boss"
}

export function rememberOwnerWorkspace(workspace: OwnerWorkspace) {
  try {
    window.localStorage.setItem(storageKey, workspace)
  } catch {
    // The link still switches workspaces when storage is unavailable.
  }
}
