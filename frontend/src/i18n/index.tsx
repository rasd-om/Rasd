import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react"
import { ar, en, type Dict } from "./dict"

export type Locale = "ar" | "en"
const DICTS: Record<Locale, Dict> = { ar, en }

function humanise(key: string): string {
  const last = key.split(".").pop() ?? key
  return last.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase())
}

export function translate(locale: Locale, key: string, params?: Record<string, unknown>): string {
  let s = DICTS[locale][key] ?? en[key] ?? humanise(key)
  if (params) for (const [k, v] of Object.entries(params)) s = s.replaceAll(`{${k}}`, String(v ?? ""))
  return s
}

type Ctx = {
  locale: Locale
  dir: "rtl" | "ltr"
  t: (key: string, params?: Record<string, unknown>) => string
  setLocale: (l: Locale) => void
  fmtNum: (n: number | null | undefined, digits?: number) => string
  fmtMoney: (n: number | null | undefined, currency?: string) => string
  fmtDate: (s: string | null | undefined, withTime?: boolean) => string
  fmtPct: (n: number | null | undefined) => string
}

const I18nCtx = createContext<Ctx | null>(null)

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => (localStorage.getItem("rasd.locale") as Locale) || "ar")
  const dir = locale === "ar" ? "rtl" : "ltr"
  useEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = dir
    localStorage.setItem("rasd.locale", locale)
  }, [locale, dir])
  const setLocale = useCallback((l: Locale) => setLocaleState(l), [])
  const value = useMemo<Ctx>(() => {
    // Western digits in both locales keep figures unambiguous across teams; text direction follows the locale.
    const tag = locale === "ar" ? "ar-OM-u-nu-latn" : "en-GB"
    const num = (d: number) => new Intl.NumberFormat(tag, { maximumFractionDigits: d, minimumFractionDigits: 0 })
    return {
      locale,
      dir,
      t: (k, p) => translate(locale, k, p),
      setLocale,
      fmtNum: (n, d = 0) => (n === null || n === undefined || Number.isNaN(n) ? "—" : num(d).format(n)),
      fmtMoney: (n, c = "OMR") =>
        n === null || n === undefined ? "—" : `${new Intl.NumberFormat(tag, { maximumFractionDigits: 3, minimumFractionDigits: 3 }).format(n)} ${c}`,
      fmtDate: (s, withTime = false) => {
        if (!s) return "—"
        const d = new Date(s)
        if (Number.isNaN(d.getTime())) return s
        return new Intl.DateTimeFormat(tag, withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" }).format(d)
      },
      fmtPct: (n) => (n === null || n === undefined ? "—" : `${num(1).format(n * 100)}%`),
    }
  }, [locale, dir, setLocale])
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>
}

export function useI18n(): Ctx {
  const c = useContext(I18nCtx)
  if (!c) throw new Error("I18nProvider missing")
  return c
}
