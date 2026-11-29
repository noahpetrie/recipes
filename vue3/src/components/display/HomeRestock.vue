<template>
    <!-- home fork: foods due again by how often they're bought (cookbook/views/home_restock.py): one tap to add -->
    <section v-if="due.length || held.length || lapsed.length" class="restock mb-4">
        <div class="d-flex align-center ga-2 mb-2">
            <h2 class="text-subtitle-1 font-weight-bold">Buy again?</h2>
            <v-spacer />
            <v-btn v-if="due.length > 1 && due.length <= 8" size="small" variant="text" :loading="busy == 'all'" @click="addAll">Add all</v-btn>
        </div>
        <div class="restock-chips">
            <div v-for="i in shown" :key="i.food.id" class="restock-chip" :title="`${status(i)} · usually every ${span(i.every_days)} · last bought ${fmtDate(i.last_bought)}`">
                <button type="button" class="restock-chip__add" :disabled="busy == i.food.id" :aria-label="`Add ${i.food.name} to the list`" @click="add(i)">
                    <pantry-product-image small :src="i.product.image || i.food.image" class="restock-chip__img" />
                    <span class="restock-chip__name">{{ i.food.name }}</span>
                    <v-progress-circular v-if="busy == i.food.id" indeterminate size="14" width="2" />
                    <v-icon v-else icon="fa-solid fa-plus" size="x-small" color="primary" />
                </button>
                <button type="button" class="restock-chip__x" :aria-label="`Not now: ${i.food.name}`" title="Not now (hide for 2 weeks)" @click="snooze(i)">
                    <v-icon icon="fa-solid fa-xmark" size="x-small" />
                </button>
            </div>
            <button v-if="due.length > LIMIT && !showAll" type="button" class="restock-more" @click="showAll = true">+{{ due.length - LIMIT }} more</button>
        </div>
        <p v-if="away && held.length" class="text-caption text-medium-emphasis mt-2">
            <v-icon icon="fa-solid fa-suitcase-rolling" size="x-small" class="me-1" />Fresh things held back for {{ away.title }} ({{ fmtDate(away.from) }}): {{ held.map(i => i.food.name).join(', ') }}
        </p>
        <details v-if="lapsed.length" class="lapsed mt-2">
            <summary class="text-caption text-medium-emphasis">{{ lapsed.length }} you haven’t bought in a while</summary>
            <div class="restock-chips mt-2">
                <div v-for="i in lapsed" :key="i.food.id" class="restock-chip restock-chip--quiet" :title="`Last bought ${fmtDate(i.last_bought)}`">
                    <button type="button" class="restock-chip__add" :disabled="busy == i.food.id" :aria-label="`Add ${i.food.name} to the list`" @click="add(i)">
                        <span class="restock-chip__name">{{ i.food.name }}</span>
                        <v-icon icon="fa-solid fa-plus" size="x-small" />
                    </button>
                    <button type="button" class="restock-chip__x" :aria-label="`Stop suggesting ${i.food.name}`" title="Stop suggesting" @click="never(i)">
                        <v-icon icon="fa-solid fa-xmark" size="x-small" />
                    </button>
                </div>
            </div>
        </details>
    </section>
</template>

<script setup lang="ts">
import {computed, onMounted, ref, watch} from 'vue'
import {useDisplay} from 'vuetify'
import PantryProductImage from '@/components/display/PantryProductImage.vue'
import {homeApi, loadStoreLinks, restockDue} from '@/composables/useHomeShop'
import {fmtDate, pantryApi} from '@/composables/useScan'
import {useShoppingStore} from '@/stores/ShoppingStore'
import {MessageType, useMessageStore} from '@/stores/MessageStore'

type Item = { food: { id: number, name: string, image: string, aisle: string | null }, product: { name: string, url: string, image: string },
    every_days: number, since_days: number, overdue_days: number, last_bought: string, times: number, fresh: boolean, hold: boolean }

const {smAndDown: narrow, height} = useDisplay()
// phones and short landscape screens (e.g. an unfolded phone on its side): fold the panel
const smAndDown = computed(() => narrow.value || height.value < 700)
// a few on a phone so the list itself stays in view
const LIMIT = computed(() => smAndDown.value ? 6 : 10)
const SNOOZE_KEY = 'home_restock_snooze'
const NEVER_KEY = 'home_restock_never'
const items = ref<Item[]>([])
const lapsedItems = ref<Item[]>([])
const nevers = ref<number[]>(readNever())
const away = ref<{ title: string, from: string, to: string } | null>(null)
const busy = ref<number | 'all' | null>(null)
const showAll = ref(false)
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
.restock-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.restock-chip { display: inline-flex; align-items: center; max-width: 100%; border: 1px solid rgba(var(--v-theme-on-surface), .12); border-radius: 999px;
    background: rgb(var(--v-theme-surface)); overflow: hidden; }
.restock-chip:hover { border-color: rgba(var(--v-theme-primary), .5); }
.restock-chip__add { display: inline-flex; align-items: center; gap: 8px; min-height: 40px; padding: 4px 6px 4px 4px; background: none; border: 0; color: inherit; cursor: pointer; min-width: 0; font-size: .9375rem; }
.restock-chip__add:focus-visible, .restock-chip__x:focus-visible, .restock-more:focus-visible { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: -2px; }
.restock-chip__img { width: 32px; height: 32px; border-radius: 999px; flex: none; }
.restock-chip__name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 220px; }
.restock-chip__x { display: inline-flex; align-items: center; justify-content: center; width: 32px; min-height: 40px; background: none; border: 0;
    border-left: 1px solid rgba(var(--v-theme-on-surface), .08); color: rgba(var(--v-theme-on-surface), .45); cursor: pointer; }
.restock-chip__x:hover { color: rgba(var(--v-theme-on-surface), .8); }
.restock-chip--quiet .restock-chip__add { padding-left: 14px; min-height: 34px; font-size: .875rem; color: rgba(var(--v-theme-on-surface), .75); }
.restock-chip--quiet .restock-chip__x { min-height: 34px; }
.restock-more { min-height: 40px; padding: 0 14px; border-radius: 999px; border: 1px dashed rgba(var(--v-theme-on-surface), .2); background: none; color: rgba(var(--v-theme-on-surface), .7); cursor: pointer; }
.lapsed summary { cursor: pointer; }
</style>
