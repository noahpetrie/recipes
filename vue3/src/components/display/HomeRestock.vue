<template>
    <!-- home fork: foods due again by how often they're bought (cookbook/views/home_restock.py) -->
    <v-sheet v-if="due.length || held.length || lapsed.length" rounded="lg" border class="restock mb-4" :class="open ? 'pa-4' : 'px-4 py-2'">
        <div class="d-flex align-center justify-space-between flex-wrap ga-2">
            <!-- home: on phones the panel starts folded so the shopping list itself is on screen -->
            <div class="restock-head" :class="{'cursor-pointer': smAndDown}" @click="smAndDown && (open = !open)" :role="smAndDown ? 'button' : undefined" :aria-expanded="smAndDown ? open : undefined">
                <h2 class="text-subtitle-1 font-weight-bold d-flex align-center">
                    <v-icon icon="fa-solid fa-arrows-rotate" size="small" class="me-2" />Due to restock
                    <span class="restock-count ms-2" v-if="due.length">{{ due.length }}</span>
                    <v-icon v-if="smAndDown" :icon="open ? 'fa-solid fa-chevron-up' : 'fa-solid fa-chevron-down'" size="x-small" class="ms-2 text-medium-emphasis" />
                </h2>
                <p class="text-body-2 text-medium-emphasis" v-if="open">
                    <template v-if="due.length">Things you buy regularly, about due again, that aren’t in the pantry or on the list.</template>
                    <template v-else>Nothing looks due. Receipts you import keep this up to date.</template>
                </p>
            </div>
            <v-btn v-if="due.length > 1 && due.length <= 8 && open" size="small" variant="outlined" prepend-icon="fa-solid fa-cart-plus" :loading="busy == 'all'" @click="addAll">Add all {{ due.length }}</v-btn>
        </div>
        <template v-if="open">
        <v-alert v-if="away && held.length" type="info" variant="tonal" density="compact" class="mt-3" icon="fa-solid fa-suitcase-rolling">
            {{ away.title }} from {{ fmtDate(away.from) }}: fresh things are held back so they don’t spoil while you’re away.
        </v-alert>

        <div class="restock-grid mt-3">
            <div v-for="i in shown" :key="i.food.id" class="restock-item">
                <pantry-product-image small :src="i.product.image || i.food.image" />
                <div class="min-w-0 flex-grow-1">
                    <div class="font-weight-medium name-2">{{ i.food.name }}</div>
                    <div class="text-body-2" :class="i.overdue_days > i.every_days ? 'text-warning' : ''">{{ status(i) }}</div>
                    <div class="text-caption text-medium-emphasis">Usually every {{ span(i.every_days) }} · last bought {{ fmtDate(i.last_bought) }}</div>
                    <a v-if="i.product.url && differs(i)" :href="i.product.url" target="_blank" rel="noopener" class="store-link text-truncate d-block">
                        <v-icon icon="fa-solid fa-store" size="x-small" class="me-1" />{{ i.product.name }}
                    </a>
                </div>
                <div class="d-flex align-center">
                    <v-btn icon="fa-solid fa-cart-plus" size="small" variant="text" color="primary" :loading="busy == i.food.id" :aria-label="`Add ${i.food.name} to the list`" title="Add to the list" @click="add(i)" />
                    <v-menu>
                        <template #activator="{props}"><v-btn v-bind="props" icon="fa-solid fa-ellipsis-vertical" size="small" variant="text" :aria-label="`More for ${i.food.name}`" /></template>
                        <v-list density="compact">
                            <v-list-item prepend-icon="fa-solid fa-box-open" title="I have it" subtitle="Add it to the pantry" @click="have(i)" />
                            <v-list-item prepend-icon="fa-solid fa-clock" title="Not now" subtitle="Hide for 2 weeks" @click="snooze(i)" />
                        </v-list>
                    </v-menu>
                </div>
            </div>
        </div>
        <v-btn v-if="due.length > LIMIT && !showAll" variant="text" size="small" class="mt-2" @click="showAll = true">Show all {{ due.length }}</v-btn>

        <details v-if="held.length" class="mt-3 held">
            <summary class="text-body-2">Held until you’re back ({{ held.length }}): {{ held.map(i => i.food.name).join(', ') }}</summary>
            <div class="restock-grid mt-2">
                <div v-for="i in held" :key="i.food.id" class="restock-item">
                    <pantry-product-image small :src="i.product.image || i.food.image" />
                    <div class="min-w-0 flex-grow-1">
                        <div class="font-weight-medium text-truncate">{{ i.food.name }}</div>
                        <div class="text-caption text-medium-emphasis">Every {{ span(i.every_days) }} · last {{ ago(i.since_days) }}</div>
                    </div>
                    <v-btn icon="fa-solid fa-cart-plus" size="small" variant="text" :loading="busy == i.food.id" :aria-label="`Add ${i.food.name} anyway`" title="Add anyway" @click="add(i)" />
                </div>
            </div>
        </details>

        <details v-if="lapsed.length" class="mt-3 held">
            <summary class="text-body-2">Not bought lately ({{ lapsed.length }}): {{ lapsed.map(i => i.food.name).join(', ') }}</summary>
            <p class="text-caption text-medium-emphasis mt-2">You used to buy these regularly but haven’t for a while (shopping somewhere else now?). They come back on their own once you buy them again.</p>
            <div class="lapsed-list mt-1">
                <div v-for="i in lapsed" :key="i.food.id" class="lapsed-row">
                    <span class="flex-grow-1 min-w-0 text-truncate">{{ i.food.name }}</span>
                    <span class="text-caption text-medium-emphasis text-no-wrap">last {{ fmtDate(i.last_bought) }}</span>
                    <v-btn icon="fa-solid fa-cart-plus" size="x-small" variant="text" color="primary" :loading="busy == i.food.id" :aria-label="`Add ${i.food.name} to the list`" title="Add to the list" @click="add(i)" />
                    <v-btn icon="fa-solid fa-xmark" size="x-small" variant="text" :aria-label="`Stop suggesting ${i.food.name}`" title="Stop suggesting" @click="never(i)" />
                </div>
            </div>
        </details>
        </template>
    </v-sheet>
</template>

<script setup lang="ts">
import {computed, onMounted, ref, watch} from 'vue'
import {useDisplay} from 'vuetify'
import PantryProductImage from '@/components/display/PantryProductImage.vue'
import {haveFood, homeApi, loadStoreLinks, restockDue} from '@/composables/useHomeShop'
import {fmtDate, pantryApi} from '@/composables/useScan'
import {useShoppingStore} from '@/stores/ShoppingStore'
import {MessageType, useMessageStore} from '@/stores/MessageStore'

type Item = { food: { id: number, name: string, image: string, aisle: string | null }, product: { name: string, url: string, image: string },
    every_days: number, since_days: number, overdue_days: number, last_bought: string, times: number, fresh: boolean, hold: boolean }

const {smAndDown: narrow, height} = useDisplay()
// phones and short landscape screens (e.g. an unfolded phone on its side): fold the panel
const smAndDown = computed(() => narrow.value || height.value < 700)
// a few on a phone so the list itself stays in view
const LIMIT = computed(() => smAndDown.value ? 3 : 8)
const SNOOZE_KEY = 'home_restock_snooze'
const NEVER_KEY = 'home_restock_never'
const items = ref<Item[]>([])
const lapsedItems = ref<Item[]>([])
const nevers = ref<number[]>(readNever())
const away = ref<{ title: string, from: string, to: string } | null>(null)
const busy = ref<number | 'all' | null>(null)
const showAll = ref(false)
const open = ref(!smAndDown.value)
const snoozed = ref<Record<number, number>>(readSnoozed())

function readSnoozed(): Record<number, number> {
    try {
        const all = JSON.parse(localStorage.getItem(SNOOZE_KEY) || '{}')
        return Object.fromEntries(Object.entries(all).filter(([, until]) => (until as number) > Date.now())) as any
    } catch { return {} }
}

function readNever(): number[] {
    try { return JSON.parse(localStorage.getItem(NEVER_KEY) || '[]') } catch { return [] }
}

const visible = computed(() => items.value.filter(i => !snoozed.value[i.food.id] && !nevers.value.includes(i.food.id)))
const lapsed = computed(() => lapsedItems.value.filter(i => !nevers.value.includes(i.food.id)))
const due = computed(() => visible.value.filter(i => !i.hold))
const held = computed(() => visible.value.filter(i => i.hold))
const shown = computed(() => showAll.value ? due.value : due.value.slice(0, LIMIT.value))

function span(days: number) {
    if (days < 14) return `${days} days`
    if (days < 60) return `${Math.round(days / 7)} weeks`
    return `${Math.round(days / 30)} months`
}
function status(i: Item) {
    return i.overdue_days < 4 ? 'Due now' : `Overdue ${span(i.overdue_days)}`
}
// the store product line only when it says more than the food's own name
function differs(i: Item) {
    const a = i.product.name.toLowerCase().trim(), b = i.food.name.toLowerCase().trim()
    return !!a && a != b && !a.startsWith(b)
}
function ago(days: number) {
    return days == 0 ? 'today' : days == 1 ? 'yesterday' : `${span(days)} ago`
}

async function load() {
    try {
        const r = await homeApi('restock/')
        items.value = r.items
        lapsedItems.value = r.lapsed ?? []
        away.value = r.away
    } catch {
        items.value = []
    }
}

async function refreshList() {
    await useShoppingStore().refreshFromAPI()
    loadStoreLinks()
}

async function add(i: Item) {
    busy.value = i.food.id
    try {
        await pantryApi('catalog/', {food_id: i.food.id})
        items.value = items.value.filter(x => x.food.id != i.food.id)
        lapsedItems.value = lapsedItems.value.filter(x => x.food.id != i.food.id)
        await refreshList()
    } catch (e: any) {
        useMessageStore().addMessage(MessageType.ERROR, e?.message || `Couldn’t add ${i.food.name}.`, 5000)
    } finally { busy.value = null }
}

async function addAll() {
    busy.value = 'all'
    try {
        for (const i of [...due.value]) {
            await pantryApi('catalog/', {food_id: i.food.id})
            items.value = items.value.filter(x => x.food.id != i.food.id)
        }
        await refreshList()
    } catch (e: any) {
        useMessageStore().addMessage(MessageType.ERROR, e?.message || 'Couldn’t add them all.', 5000)
    } finally { busy.value = null }
}

async function have(i: Item) {
    busy.value = i.food.id
    try {
        useMessageStore().addMessage(MessageType.SUCCESS, await haveFood(i.food.id), 4000)
        items.value = items.value.filter(x => x.food.id != i.food.id)
    } catch (e: any) {
        useMessageStore().addMessage(MessageType.ERROR, e?.message || 'Couldn’t add it to the pantry.', 5000)
    } finally { busy.value = null }
}

function never(i: Item) {
    nevers.value = [...nevers.value, i.food.id]
    try { localStorage.setItem(NEVER_KEY, JSON.stringify(nevers.value)) } catch { /* only this visit */ }
}

watch(due, d => { restockDue.value = d.length }, {immediate: true})

function snooze(i: Item) {
    snoozed.value = {...snoozed.value, [i.food.id]: Date.now() + 14 * 86400000}
    try { localStorage.setItem(SNOOZE_KEY, JSON.stringify(snoozed.value)) } catch { /* only this visit */ }
}

defineExpose({load})
onMounted(load)
</script>

<style scoped>
.restock-count { font-size: 0.75rem; font-weight: 600; padding: 1px 7px; border-radius: 999px; background: rgba(var(--v-theme-primary), 0.12); color: rgb(var(--v-theme-primary)); }
.restock-head { flex: 1 1 auto; min-width: 0; }
.restock-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 8px; }
.restock-item { display: flex; align-items: center; gap: 12px; padding: 8px 4px 8px 8px; border: 1px solid rgba(var(--v-theme-on-surface), .1); border-radius: 12px; min-width: 0; overflow: hidden; }
.store-link { display: block; max-width: 100%; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: .75rem; color: rgba(var(--v-theme-on-surface), .6); text-decoration: none; }
.store-link:hover { color: rgb(var(--v-theme-primary)); text-decoration: underline; }
.held summary { cursor: pointer; color: rgba(var(--v-theme-on-surface), .7); }
.min-w-0 { min-width: 0; }
.name-2 { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; line-height: 1.3; }
.lapsed-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 0 16px; }
.lapsed-row { display: flex; align-items: center; gap: 6px; min-height: 36px; border-bottom: 1px solid rgba(var(--v-theme-on-surface), .06); min-width: 0; }
</style>
