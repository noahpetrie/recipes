// home fork: how many pantry items from a receipt still need a best-before date or amount (Add groceries → To check)
import {ref} from 'vue'
import {useDjangoUrls} from '@/composables/useDjangoUrls'

export const toCheck = ref(0)

export async function loadToCheck() {
    try {
        const {getDjangoUrl} = useDjangoUrls()
        const r = await fetch(getDjangoUrl('api/home/groceries/review/?count=1'), {credentials: 'same-origin'})
        if (r.ok) toCheck.value = (await r.json()).count ?? 0
    } catch {
        // a reminder only; never in the way
    }
}
