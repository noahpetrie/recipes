// home fork: calls to the fork's own endpoints under /api/home/
import {useDjangoUrls} from '@/composables/useDjangoUrls'
import {getCookie} from '@/utils/cookie'

export async function homeApi(path: string, body?: any): Promise<any> {
    const {getDjangoUrl} = useDjangoUrls()
    const r = await fetch(getDjangoUrl(`api/home/${path}`), {
        method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') ?? ''},
        body: body === undefined ? undefined : JSON.stringify(body),
    })
    const json = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(json.error || `Something went wrong (${r.status}).`)
    return json
}

export function requestId(): string {
    return crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`
}

export function isoDay(d: Date): string {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function addDays(n: number): string {
    const d = new Date()
    d.setDate(d.getDate() + n)
    return isoDay(d)
}

export function niceDay(iso: string | null | undefined): string {
    if (!iso) return ''
    const d = new Date(iso + 'T12:00:00')
    return d.toLocaleDateString(undefined, {month: 'short', day: 'numeric', ...(d.getFullYear() != new Date().getFullYear() ? {year: 'numeric'} : {})})
}

export function howLong(iso: string | null | undefined): string {
    if (!iso) return ''
    const days = Math.round((new Date(iso + 'T12:00:00').getTime() - Date.now()) / 86400000)
    if (days < 0) return 'past'
    if (days < 14) return days == 1 ? '1 day' : `${days} days`
    if (days < 60) return `${Math.round(days / 7)} weeks`
    const m = Math.round(days / 30.4)
    return m >= 12 && m % 12 == 0 ? (m == 12 ? '1 year' : `${m / 12} years`) : `${m} months`
}

// "5 bags · 468 g each · vacuum-sealed bag · packed Nov 29"
export function packageText(e: { package?: string | null, portion?: string | null, packed_on?: string | null, packedOn?: Date | string | null }, frozen = false): string {
    const packed = e.packed_on ?? (e.packedOn instanceof Date ? isoDay(e.packedOn) : e.packedOn)
    return [e.portion ? `${e.portion} each` : '', e.package || '', packed ? `${frozen ? 'frozen' : 'packed'} ${niceDay(String(packed).slice(0, 10))}` : ''].filter(Boolean).join(' · ')
}
