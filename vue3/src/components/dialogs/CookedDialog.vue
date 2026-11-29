<template>
    <!-- home fork: "Cooked it": take what was used out of the pantry (cookbook/views/home_cooked.py) -->
    <v-dialog v-model="open" max-width="620" scrollable>
        <v-card>
            <v-card-title class="pt-4 pb-1">Cooked {{ data?.title || title }}?</v-card-title>
            <v-card-subtitle class="pb-2 cooked-sub">Take what you used out of the pantry. Amounts are scaled to {{ data?.servings ? `${data.servings} servings` : 'what you made' }}.</v-card-subtitle>
            <v-card-text class="pt-1">
                <v-progress-linear v-if="loading" indeterminate class="my-4" />
                <v-alert v-else-if="error" type="error" variant="tonal" density="compact">{{ error }}</v-alert>
                <p v-else-if="items.length == 0" class="text-medium-emphasis my-2">Nothing in this is in the pantry.</p>
                <div v-for="(i, n) in items" :key="n" class="cooked-row" :class="{off: !i.on}">
                    <v-checkbox-btn v-model="i.on" density="compact" class="flex-none" :aria-label="i.food.name" />
                    <pantry-product-image small :src="batch(i)?.image || i.food.image" />
                    <div class="flex-grow-1 min-w-0">
                        <div class="font-weight-medium text-truncate">{{ i.food.name }}</div>
                        <div class="text-caption text-medium-emphasis text-truncate">
                            <template v-if="data?.recipe_id">needs {{ i.needed }} · </template>have {{ fmt(batch(i)?.amount) }} {{ unitName(batch(i)?.unit, batch(i)?.amount) }}<template v-if="i.batches.length == 1 && batch(i)?.food != i.food.name"> ({{ batch(i)?.food }})</template>
                            <template v-if="i.staple"> · staple</template>
                        </div>
                        <v-select v-if="i.batches.length > 1 && i.on" v-model="i.entry_id" :items="i.batches" item-value="entry_id" :item-title="batchLabel"
                                  density="compact" hide-details variant="plain" class="cooked-batch" aria-label="Which one" @update:model-value="batchChanged(i)" />
                    </div>
                    <div v-if="i.on" class="cooked-amount">
                        <input v-model.number="i.amount" type="number" min="0" step="any" inputmode="decimal" :placeholder="'how much?'" :aria-label="`How much ${i.food.name}`" />
                        <span class="text-body-2 text-medium-emphasis">{{ unitName(batch(i)?.unit, i.amount) }}</span>
                        <v-btn size="x-small" variant="text" title="Used it all" @click="i.amount = batch(i)?.amount ?? i.amount">All</v-btn>
                    </div>
                </div>
                <!-- home fork: leftovers go in the pantry too (cookbook/views/home_portions.py) -->
                <div v-if="!loading && !error" class="cooked-left">
                    <div class="min-w-0">
                        <div class="font-weight-medium">Leftovers?</div>
                        <div class="text-caption text-medium-emphasis">{{ leftovers ? `Saved as “Leftover ${data?.title || title}”, good until ${niceDay(leftExpiry)}` : 'Save what’s left so it shows up in the pantry' }}</div>
                    </div>
                    <div class="cooked-left-ctl">
                        <v-btn icon="fa-solid fa-minus" size="x-small" variant="tonal" :disabled="leftovers <= 0" aria-label="One fewer serving" @click="leftovers--" />
                        <span class="cooked-left-n" aria-live="polite">{{ leftovers }}</span>
                        <v-btn icon="fa-solid fa-plus" size="x-small" variant="tonal" aria-label="One more serving" @click="leftovers++" />
                        <span class="text-body-2 text-medium-emphasis">{{ leftovers == 1 ? 'serving' : 'servings' }}</span>
                    </div>
                    <v-btn-toggle v-if="leftovers > 0 && places.length > 1" v-model="leftPlace" mandatory density="compact" variant="outlined" divided class="cooked-left-place">
                        <v-btn v-for="l in places" :key="l.id" :value="l.id" size="small">{{ l.name }}</v-btn>
                    </v-btn-toggle>
                </div>
            </v-card-text>
            <v-card-actions class="px-4 pb-4 flex-wrap ga-2">
                <v-btn variant="text" @click="open = false">Cancel</v-btn>
                <v-spacer />
                <v-btn v-if="data?.recipe_id && !leftovers" variant="outlined" :loading="saving == 'made'" :disabled="!!saving" @click="save(true)">Just mark made</v-btn>
                <v-btn color="primary" variant="flat" :loading="saving == 'take'" :disabled="!!saving || (ticked.length == 0 && !leftovers) || ticked.some(i => !(i.amount > 0))" @click="save(false)">
                    {{ mainLabel }}
                </v-btn>
            </v-card-actions>
        </v-card>
    </v-dialog>
</template>

<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import PantryProductImage from '@/components/display/PantryProductImage.vue'
import {useDjangoUrls} from '@/composables/useDjangoUrls'
import {getCookie} from '@/utils/cookie'
import {pantryVersion} from '@/composables/useScan'
import {MessageType, useMessageStore} from '@/stores/MessageStore'
import {addDays, homeApi, niceDay} from '@/utils/homeApi'

type Unit = { id: number, name: string, plural_name: string } | null
type Batch = { entry_id: number, food: string, amount: number, unit: Unit, location: string, expires: string | null, image: string }
type Item = { food: { id: number, name: string, image: string }, needed: string, batches: Batch[], entry_id: number, amount: number | null | any, unit: Unit, on: boolean, staple: boolean }

const open = defineModel<boolean>({default: false})
const props = defineProps<{ planId?: number, recipeId?: number, servings?: number, title?: string }>()
const emit = defineEmits<{ done: [made: boolean] }>()

const data = ref<{ title: string, recipe_id: number | null, servings: number | null, items: Item[] } | null>(null)
const items = ref<Item[]>([])
const loading = ref(false)
const saving = ref<'' | 'take' | 'made'>('')
const error = ref('')
const ticked = computed(() => items.value.filter(i => i.on))
const leftovers = ref(0)
const places = ref<{ id: number, name: string, is_freezer: boolean }[]>([])
const leftPlace = ref<number | null>(null)
const leftExpiry = computed(() => addDays(places.value.find(l => l.id == leftPlace.value)?.is_freezer ? 90 : 4))
const mainLabel = computed(() => {
    const parts = []
    if (ticked.value.length) parts.push(`Take ${ticked.value.length} ${ticked.value.length == 1 ? 'item' : 'items'}`)
    if (leftovers.value) parts.push(parts.length ? 'save leftovers' : 'Save leftovers')
    if (data.value?.recipe_id) parts.push('mark made')
    return parts.length > 1 ? parts.slice(0, -1).join(', ') + ' & ' + parts[parts.length - 1] : parts[0] || 'Take items'
})

async function api(path: string, body: any) {
    const {getDjangoUrl} = useDjangoUrls()
    const r = await fetch(getDjangoUrl(`api/home/${path}`), {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') ?? ''}, body: JSON.stringify(body)})
    const json = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(json.error || `Something went wrong (${r.status}).`)
    return json
}

watch(open, async o => {
    if (!o) return
    loading.value = true
    error.value = ''
    data.value = null
    items.value = []
    leftovers.value = 0
    homeApi('portions/').then(r => {
        places.value = r.locations.filter((l: any) => l.is_freezer || l.id == r.fridge?.id)
        leftPlace.value = r.fridge?.id ?? places.value[0]?.id ?? null
    }).catch(() => { /* leftovers just default to the fridge */ })
    try {
        data.value = await api('cooked/preview/', {plan_id: props.planId, recipe_id: props.recipeId, servings: props.servings})
        items.value = data.value!.items
    } catch (e: any) {
        error.value = e.message
    } finally {
        loading.value = false
    }
})

function batch(i: Item) { return i.batches.find(b => b.entry_id == i.entry_id) }
function fmt(a?: number | null) { return a == null ? '' : Number.isInteger(a) ? a : +a.toFixed(2) }
function unitName(u?: Unit, a?: number | null) { return u ? (a == 1 ? u.name : (u.plural_name || u.name)) : '' }
function batchLabel(b: Batch) {
    return [b.food, `${fmt(b.amount)} ${unitName(b.unit, b.amount)}`, b.location, b.expires ? `best before ${b.expires}` : ''].filter(Boolean).join(' · ')
}
function batchChanged(i: Item) {
    const b = batch(i)
    if (b && i.amount > b.amount) i.amount = b.amount
}

async function save(justMade: boolean) {
    saving.value = justMade ? 'made' : 'take'
    error.value = ''
    try {
        const r = await api('cooked/', {
            request_id: crypto.randomUUID?.() ?? String(Date.now()), recipe_id: data.value?.recipe_id, servings: data.value?.servings,
            title: data.value?.title, plan_id: props.planId, items: justMade ? [] : ticked.value.map(i => ({entry_id: i.entry_id, amount: i.amount})),
            leftovers: leftovers.value > 0 ? {portions: leftovers.value, location_id: leftPlace.value} : null,
        })
        let msg = justMade ? `Marked ${data.value?.title} as made.`
            : r.taken ? `Took ${r.taken} ${r.taken == 1 ? 'item' : 'items'} from the pantry${data.value?.recipe_id ? ' and marked it made' : ''}.` : data.value?.recipe_id ? `Marked ${data.value?.title} as made.` : ''
        if (r.leftovers?.message) msg = `${msg} ${r.leftovers.message}.`.trim()
        useMessageStore().addMessage(MessageType.SUCCESS, msg, 4000)
        pantryVersion.value++
        emit('done', !!data.value?.recipe_id)
        open.value = false
    } catch (e: any) {
        error.value = e.message
    } finally {
        saving.value = ''
    }
}
</script>

<style scoped>
.cooked-sub { white-space: normal; }
.cooked-row { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid rgba(var(--v-theme-on-surface), .07); }
.cooked-row.off { opacity: .6; }
.flex-none { flex: none; }
.min-w-0 { min-width: 0; }
.cooked-batch { max-width: 100%; }
.cooked-batch :deep(.v-field__input) { padding-top: 0; padding-bottom: 0; min-height: 26px; font-size: .8125rem; }
.cooked-amount { display: flex; align-items: center; gap: 6px; flex: none; }
.cooked-amount input { width: 76px; height: 32px; padding: 0 8px; border-radius: 6px; border: 1px solid rgba(var(--v-theme-on-surface), .2);
    background: rgb(var(--v-theme-surface)); color: inherit; font: inherit; }
.cooked-amount input:focus { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: -1px; }
.cooked-left { display: flex; align-items: center; flex-wrap: wrap; gap: 10px 14px; margin-top: 14px; padding: 12px; border-radius: 10px;
    background: rgba(var(--v-theme-on-surface), .04); }
.cooked-left > .min-w-0 { flex: 1 1 200px; }
.cooked-left-ctl { display: flex; align-items: center; gap: 8px; }
.cooked-left-n { min-width: 1.5em; text-align: center; font-weight: 600; }
.cooked-left-place { flex-basis: 100%; }
@media (max-width: 560px) {
    .cooked-row { flex-wrap: wrap; }
    .cooked-amount { width: 100%; padding-left: 82px; }
}
</style>
