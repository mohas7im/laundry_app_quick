import type { CustomerRequest } from "../types"

/** One comparable text per value; a preference left empty counts the same as one not set. */
function fingerprint(value: CustomerRequest[keyof CustomerRequest]): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value)
  return JSON.stringify(Object.entries(value).filter(([, chosen]) => chosen).sort())
}

/**
 * The fields of the customer form that differ from what the form opened with.
 * An edit sends only these, so saving one field never puts back an old value of another
 * field (discount, price list, type…) that someone else changed in the meantime.
 */
export function changedFields(before: CustomerRequest, after: CustomerRequest): Partial<CustomerRequest> {
  const changed: Partial<CustomerRequest> = {}
  for (const key of Object.keys(after) as (keyof CustomerRequest)[]) {
    if (fingerprint(after[key]) !== fingerprint(before[key])) Object.assign(changed, { [key]: after[key] })
  }
  return changed
}
