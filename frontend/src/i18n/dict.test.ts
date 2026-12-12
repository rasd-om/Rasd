import { describe, expect, it } from "vitest"
import { ar, en } from "./dict"
import { translate } from "./index"

describe("dictionary", () => {
  it("has an Arabic entry for every English key", () => {
    const missing = Object.keys(en).filter((k) => !(k in ar))
    expect(missing).toEqual([])
  })

  it("has no Arabic-only keys", () => {
    expect(Object.keys(ar).filter((k) => !(k in en))).toEqual([])
  })

  it("keeps placeholders consistent between locales", () => {
    const ph = (s: string) => (s.match(/\{[a-z_]+\}/g) ?? []).sort()
    for (const k of Object.keys(en)) expect(ph(ar[k])).toEqual(ph(en[k]))
  })

  it("substitutes parameters and falls back for unknown keys", () => {
    expect(translate("en", "notif.case_assigned", { reference: "CASE-2026-001000" })).toContain("CASE-2026-001000")
    expect(translate("ar", "notif.case_assigned", { reference: "X" })).toContain("X")
    expect(translate("en", "nope.unknown_thing")).toBe("Unknown thing")
  })

  it("translates every signal, action and status code the engine emits", () => {
    const codes = [
      "sig.behavior.unexplained_deviation", "sig.trade.third_party_payment", "sig.identity.screening_candidate",
      "sig.assets.conflicting_provider_records", "sig.relationship.ownership_conflict",
      "next.request_kyc_refresh", "next.review_trade_documents", "route.human_review", "priority.urgent",
      "status.awaiting_verification", "outcome.referred_for_reporting", "role.compliance_manager", "category.tbml",
    ]
    for (const c of codes) {
      expect(en[c], `en missing ${c}`).toBeTruthy()
      expect(ar[c], `ar missing ${c}`).toBeTruthy()
    }
  })
})
