<template>
    <v-container class="groceries-page">
        <header class="page-header">
            <div class="d-flex align-center ga-4">
                <v-avatar rounded color="primary" variant="tonal" size="48"><v-icon icon="fa-solid fa-basket-shopping" /></v-avatar>
                <div>
                    <h1 class="text-h4 font-weight-bold">Add groceries</h1>
                    <p class="text-body-2 text-medium-emphasis mt-1">Put a whole shop away at once. Where things go and when they expire are filled in for you.</p>
                </div>
            </div>
        </header>

        <v-alert v-if="error" type="error" variant="tonal" class="mb-4" closable @click:close="error = ''">{{ error }}</v-alert>
        <v-alert v-if="done" type="success" variant="tonal" class="mb-4" closable @click:close="done = 0">
            Added {{ done }} {{ done == 1 ? 'item' : 'items' }} to the pantry.
            <template #append>
                <div class="d-flex ga-2 flex-wrap">
                    <v-btn v-if="checks.length" variant="text" size="small" @click="mode = 'check'">To check ({{ checks.length }})</v-btn>
                    <v-btn variant="text" size="small" :to="{name: 'PantryPage'}">See pantry</v-btn>
                    <v-btn variant="text" size="small" :to="{name: 'CookNowPage'}">Ready to Cook</v-btn>
                </div>
            </template>
        </v-alert>

        <v-row>
            <v-col cols="12" :md="mode == 'receipt' || mode == 'check' ? 12 : 7" :lg="mode == 'receipt' ? 9 : mode == 'check' ? 12 : 7" :xl="mode == 'check' ? 10 : undefined">
                <v-btn-toggle v-model="mode" mandatory class="home-segmented groceries-tabs mb-4">
                    <v-btn value="pick" prepend-icon="fa-solid fa-list-check">Pick items</v-btn>
                    <v-btn value="receipt" prepend-icon="fa-solid fa-file-invoice">Upload a receipt</v-btn>
                    <v-btn value="paste" prepend-icon="fa-solid fa-receipt">Paste</v-btn>
                    <v-btn value="check" prepend-icon="fa-solid fa-clipboard-check">To check<span v-if="checks.length" class="badge ms-2">{{ checks.length }}</span></v-btn>
                </v-btn-toggle>

                <template v-if="mode == 'pick'">
                    <v-text-field v-model="search" prepend-inner-icon="$search" label="Search, or type something new" hide-details clearable density="compact" class="mb-3"
                                  @keydown.enter="addNewFromSearch" />
                    <v-progress-linear v-if="!data" indeterminate />
                    <div v-else>
                        <div v-if="q && !exact" class="pick-row new-row" role="button" tabindex="0" @click="addNewFromSearch" @keydown.enter="addNewFromSearch">
                            <v-icon icon="$create" size="small" color="primary" />
                            <span class="flex-grow-1">Add “{{ search.trim() }}” as a new item</span>
                        </div>
                        <template v-for="group in groups" :key="group.aisle">
                            <!-- home: on phones aisles start folded (tap to open); searching opens them all -->
                            <h3 class="aisle" :class="{'aisle--toggle': foldAisles}" @click="foldAisles && toggleAisle(group.aisle)"
                                :role="foldAisles ? 'button' : undefined" :aria-expanded="foldAisles ? aisleOpen(group.aisle) : undefined">
                                <span class="flex-grow-1">{{ group.aisle }}</span>
                                <span v-if="foldAisles" class="aisle-count">
                                    <span v-if="pickedIn(group)" class="text-primary me-1">{{ pickedIn(group) }} picked ·</span>{{ group.foods.length }}
                                    <v-icon :icon="aisleOpen(group.aisle) ? 'fa-solid fa-chevron-up' : 'fa-solid fa-chevron-down'" size="x-small" class="ms-2" />
                                </span>
                            </h3>
                            <template v-if="aisleOpen(group.aisle)">
                            <div v-for="f in group.foods" :key="f.id" class="pick-row" :class="{picked: inCart(f.id)}" role="checkbox" :aria-checked="inCart(f.id)" tabindex="0"
                                 @click="toggle(f)" @keydown.enter.prevent="toggle(f)" @keydown.space.prevent="toggle(f)">
                                <v-checkbox-btn :model-value="inCart(f.id)" tabindex="-1" density="compact" class="flex-none" :aria-label="f.name" @click.stop="toggle(f)" />
                                <span class="flex-grow-1 name">{{ f.name }}</span>
                                <span v-if="f.in_stock" class="badge good">In pantry</span>
                                <span v-else-if="f.staple" class="badge">Staple</span>
                                <span v-if="f.recipes" class="text-caption text-medium-emphasis">{{ f.recipes }} {{ f.recipes == 1 ? 'recipe' : 'recipes' }}</span>
                            </div>
                            </template>
                        </template>
                        <p v-if="groups.length == 0 && !q" class="text-medium-emphasis">Nothing to pick yet. Import a recipe first.</p>
                    </div>
                </template>

                <template v-else-if="mode == 'receipt'">
                    <p class="text-body-2 text-medium-emphasis mb-3">Upload the receipt PDF (Costco: Orders &amp; Purchases → Warehouse → View receipt → download).
                        Each item is looked up by its item number; ones you’ve bought before are recognised straight away.</p>
                    <div class="d-flex ga-2 align-center flex-wrap">
                        <v-file-input v-model="receiptFile" accept=".pdf,application/pdf,text/plain" label="Receipt PDF" density="compact" hide-details
                                      prepend-icon="" prepend-inner-icon="fa-solid fa-paperclip" class="flex-grow-1" style="min-width: 220px" />
                        <v-btn color="primary" variant="flat" prepend-icon="fa-solid fa-wand-magic-sparkles" :loading="reading" :disabled="!receiptFile" @click="readReceipt">Read receipt</v-btn>
                    </div>
                    <div v-if="rcpt" class="mt-4">
                        <p class="text-body-2 mb-2">
                            <b>{{ rcpt.store }}</b> · {{ rcpt.date }} · {{ rcpt.items.length }} lines.
                            <span class="text-medium-emphasis">{{ rcpt.items.filter(r => r.product).length }} found on costco.ca, {{ rcpt.items.filter(r => r.remembered).length }} remembered.
                            Best-before dates (and anything ticked “check”) go on the To check list for when you put things away.</span>
                        </p>
                        <div v-for="(r, i) in rcpt.items" :key="i" class="rcpt-row" :class="{off: !r.on}">
                            <v-checkbox-btn v-model="r.on" density="compact" class="flex-none mt-1" :aria-label="r.name" />
                            <pantry-product-image small :src="r.product?.image" class="mt-1" />
                            <div class="flex-grow-1 min-w-0">
                                <div class="text-caption text-medium-emphasis line">
                                    {{ r.item_no }} {{ r.name }} · ${{ (r.price - r.discount).toFixed(2) }}<span v-if="r.discount"> (−${{ r.discount.toFixed(2) }})</span>
                                    <span v-if="r.remembered" class="badge good ms-1">Bought before</span>
                                    <span v-else-if="!r.product" class="badge ms-1">Not on costco.ca</span>
                                </div>
                                <div v-if="r.product" class="font-weight-medium">
                                    <a v-if="r.product.url" :href="r.product.url" target="_blank" rel="noopener" class="text-decoration-none" style="color: inherit">{{ r.product.name }}</a>
                                    <span v-else>{{ r.product.name }}</span>
                                </div>
                                <template v-if="r.on">
                                    <v-combobox v-model="r.pick" :items="foodChoices(r)" item-title="name" item-value="id" return-object density="compact" hide-details
                                                label="Pantry food (or type a new name)" class="mt-2" @update:model-value="pickChanged(r)" />
                                    <div class="rcpt-fields mt-2">
                                        <v-text-field v-model.number="r.amount" type="number" min="0" step="any" label="Amount" density="compact" hide-details />
                                        <v-select v-model="r.unit_id" :items="rcpt.units" item-title="name" item-value="id" label="Unit" density="compact" hide-details />
                                        <v-select v-model="r.location_id" :items="rcpt.locations" item-title="name" item-value="id" label="Goes in" density="compact" hide-details />
                                        <v-checkbox v-model="r.check_amount" label="Check amount later" density="compact" hide-details />
                                    </div>
                                </template>
                                <div v-else-if="r.skip" class="text-caption text-medium-emphasis">Skipped — not found and nothing like it in the kitchen (probably not food). Tick it to add anyway.</div>
                            </div>
                        </div>
                        <v-btn class="mt-3" color="primary" variant="flat" :loading="saving" :disabled="!rcpt.items.some(r => r.on)" @click="saveReceipt">
                            Add {{ rcpt.items.filter(r => r.on).length }} items to pantry
                        </v-btn>
                    </div>
                </template>

                <template v-else-if="mode == 'check'">
                    <p class="text-body-2 text-medium-emphasis mb-3">Check the date on each package: tap <b>Done</b> if Kitchen’s guess (dashed) is right, or tap the date to change it.</p>
                    <p v-if="checks.length == 0" class="text-medium-emphasis">Nothing to check. 🎉</p>
                    <section v-for="g in checkGroups" :key="g.id" class="mb-5">
                        <h3 class="aisle chk-group">
                            <span class="flex-grow-1">{{ g.name }} <span class="text-medium-emphasis">· {{ g.items.length }}</span></span>
                            <v-btn v-if="g.items.length > 1 && g.items.every(c => !c.review.includes('amount'))" size="x-small" variant="text" :loading="g.busy" @click="noDateAll(g)">No dates for these</v-btn>
                        </h3>
                        <div v-for="c in g.items" :key="c.id" class="chk">
                            <pantry-product-image small :src="c.product?.image || c.food.image" />
                            <div class="chk-main">
                                <div class="font-weight-medium chk-name">{{ c.product?.name || c.food.name }}</div>
                                <div class="text-caption text-medium-emphasis">
                                    <template v-if="!c.review.includes('amount')">{{ c.product?.size || qtyText(c) }} · </template>{{ fromWhere(c) }}<template v-if="c.expires"> · best before {{ fmtDay(c.expires) }}</template>
                                </div>
                                <div v-if="c.review.includes('amount')" class="chk-amount">
                                    <span class="text-body-2">{{ c.weighed ? 'Weight' : 'How many' }}</span>
                                    <input v-model.number="c.amount" type="number" min="0" step="any" class="chk-amount__input" :placeholder="c.weighed ? 'e.g. 2.4' : ''" inputmode="decimal" :aria-label="c.weighed ? 'Weight' : 'How many'" />
                                    <v-select v-model="c.unit_id" :items="checkUnits" item-title="name" item-value="id" density="compact" hide-details variant="plain" class="chk-amount__unit" aria-label="Unit" />
                                </div>
                            </div>
                            <div class="chk-actions">
                                <v-menu location="bottom end">
                                    <template #activator="{props}">
                                        <v-btn v-bind="props" variant="text" size="small" append-icon="fa-solid fa-chevron-down" class="chk-place" :aria-label="`Kept in ${placeName(c)}`">{{ placeName(c) }}</v-btn>
                                    </template>
                                    <v-list density="compact">
                                        <v-list-item v-for="l in checkLocations" :key="l.id" :title="l.name" :active="l.id == c.location_id" @click="movePlace(c, l.id)" />
                                    </v-list>
                                </v-menu>
                                <v-menu v-model="c.calOpen" :close-on-content-click="false" location="bottom end">
                                    <template #activator="{props}">
                                        <v-btn v-bind="props" variant="outlined" class="chk-date" :class="{'chk-date--guess': c.guess && c.pick}" :disabled="c.saving"
                                               prepend-icon="fa-regular fa-calendar" :title="c.guess && c.pick ? 'Kitchen’s guess; tap to pick the date on the package' : 'Best before'">
                                            <template v-if="c.pick">{{ fmtDay(c.pick) }}<span class="chk-rel">· {{ rel(c.pick) }}</span></template>
                                            <template v-else>Add date</template>
                                        </v-btn>
                                    </template>
                                    <v-card class="chk-cal-card" elevation="8">
                                        <v-date-picker :min="today" :model-value="c.pick ? new Date(c.pick + 'T12:00:00') : undefined" hide-header show-adjacent-months color="primary"
                                                       @update:model-value="(d: any) => pickDate(c, isoDay(d))" />
                                        <div class="chk-presets">
                                            <v-chip v-for="q in quickDates" :key="q.label" size="small" variant="outlined" @click="pickDate(c, fromToday(q.days))">{{ q.label }}</v-chip>
                                            <v-chip size="small" variant="text" @click="pickDate(c, null)">No date</v-chip>
                                        </div>
                                    </v-card>
                                </v-menu>
                                <v-btn color="primary" :variant="c.pick ? 'flat' : 'outlined'" class="chk-done" :loading="c.saving" @click="saveCheck(c, c.pick ?? null)">{{ c.pick ? 'Done' : 'No date' }}</v-btn>
                            </div>
                        </div>
                    </section>
                    <details v-if="checkedNow.length" class="mt-2 done-list" open>
                        <summary class="text-body-2">Done ({{ checkedNow.length }})</summary>
                        <div v-for="d in checkedNow" :key="d.id" class="done-row">
                            <v-icon icon="fa-solid fa-check" size="x-small" color="success" />
                            <span class="flex-grow-1 min-w-0 text-truncate">{{ d.food.name }}</span>
                            <span class="text-caption text-medium-emphasis text-no-wrap">{{ d.expires ? 'best before ' + fmtDay(d.expires) : 'no date' }}</span>
                            <v-btn size="x-small" variant="text" @click="undoCheck(d)">Undo</v-btn>
                        </div>
                    </details>
                </template>

                <template v-else>
                    <v-textarea v-model="receipt" label="Receipt or online order" rows="8" auto-grow
                                placeholder="Paste the lines from a receipt or an order email, one item per line" hide-details class="mb-3" />
                    <v-btn color="primary" variant="flat" prepend-icon="fa-solid fa-wand-magic-sparkles" :loading="matching" :disabled="!receipt.trim()" @click="matchReceipt">Match items</v-btn>
                    <div v-if="matched" class="mt-4">
                        <p class="text-body-2 text-medium-emphasis mb-2">{{ matched.filter(m => m.food).length }} of {{ matched.length }} lines matched. Tick the ones to add.</p>
                        <div v-for="(m, i) in matched" :key="i" class="match-row">
                            <v-checkbox-btn v-model="m.on" density="compact" class="flex-none" :aria-label="m.line" />
                            <div class="flex-grow-1 min-w-0">
                                <div class="text-caption text-medium-emphasis line">{{ m.line }}</div>
                                <div v-if="m.food" class="font-weight-medium">{{ m.food.name }} <span class="text-medium-emphasis">× {{ m.amount }}</span></div>
                                <v-text-field v-else v-model="m.name" density="compact" hide-details label="New item name" class="mt-1" />
                            </div>
                        </div>
                        <v-btn class="mt-3" variant="outlined" prepend-icon="fa-solid fa-arrow-right" :disabled="!matched.some(m => m.on)" @click="addMatched">Add ticked lines to your shop</v-btn>
                    </div>
                </template>
            </v-col>

            <v-col v-if="mode != 'receipt' && mode != 'check'" cols="12" md="5">
                <v-card border flat class="cart" ref="cartEl">
                    <v-card-title class="d-flex align-center justify-space-between pt-4">
                        <span>Your shop</span>
                        <span class="text-body-2 text-medium-emphasis">{{ cart.length }} {{ cart.length == 1 ? 'item' : 'items' }}</span>
                    </v-card-title>
                    <v-card-text>
                        <p v-if="cart.length == 0" class="text-medium-emphasis">Pick what you bought, or paste a receipt.</p>
                        <div v-for="(c, i) in cart" :key="c.key" class="cart-item">
                            <div class="d-flex align-center ga-2">
                                <span class="font-weight-medium flex-grow-1">{{ c.name }}<span v-if="!c.food_id" class="badge ms-2">New</span></span>
                                <v-btn icon="$close" size="x-small" variant="text" :aria-label="`Remove ${c.name}`" @click="cart.splice(i, 1)" />
                            </div>
                            <div class="cart-fields">
                                <v-text-field v-model.number="c.amount" type="number" min="0" step="any" label="Amount" density="compact" hide-details />
                                <v-select v-model="c.unit_id" :items="data?.units ?? []" item-title="name" item-value="id" label="Unit" density="compact" hide-details />
                                <v-select v-model="c.location_id" :items="data?.locations ?? []" item-title="name" item-value="id" label="Goes in" density="compact" hide-details />
                                <v-text-field v-model="c.expires" type="date" label="Expires" density="compact" hide-details clearable />
                            </div>
                            <div v-if="c.days" class="text-caption text-medium-emphasis mt-1">Usually keeps about {{ keeps(c.days) }}</div>
                        </div>
                    </v-card-text>
                    <v-card-actions class="px-4 pb-4">
                        <v-btn v-if="cart.length" variant="text" @click="cart = []">Clear</v-btn>
                        <v-spacer />
                        <v-btn color="primary" variant="flat" :disabled="cart.length == 0" :loading="saving" @click="save">
                            Add {{ cart.length || '' }} {{ cart.length == 1 ? 'item' : 'items' }} to pantry
                        </v-btn>
                    </v-card-actions>
                </v-card>
            </v-col>
        </v-row>

        <!-- home: phones get the shop total and the add button pinned above the bottom bar -->
        <div v-if="foldAisles && cart.length && mode != 'receipt' && mode != 'check'" class="cart-bar">
            <button class="cart-bar__count" type="button" @click="scrollToCart">
                <b>{{ cart.length }}</b> {{ cart.length == 1 ? 'item' : 'items' }}<span class="text-medium-emphasis ms-1">· Review</span>
            </button>
            <v-btn color="primary" variant="flat" :loading="saving" @click="save">Add to pantry</v-btn>
        </div>
    </v-container>
</template>

<script setup lang="ts">
// home fork: put a whole shop into the pantry at once (cookbook/views/home_groceries.py)
import {computed, onMounted, reactive, ref, watch} from 'vue'
import {useRoute} from 'vue-router'
import {loadToCheck} from '@/composables/useToCheck'
import PantryProductImage from '@/components/display/PantryProductImage.vue'
import {useDisplay} from 'vuetify'
import {useDjangoUrls} from '@/composables/useDjangoUrls'
import {getCookie} from '@/utils/cookie'
import {pantryVersion} from '@/composables/useScan'

type Unit = { id: number, name: string, plural_name: string }
type GroceryFood = { id: number, name: string, aisle: string | null, recipes: number, bought: number, staple: boolean, in_stock: boolean, location_id: number | null, days: number | null, unit: Unit | null }
type CartItem = { key: string, food_id: number | null, name: string, amount: number, unit_id: number | null, location_id: number | null, expires: string | null, days: number | null }
type Match = { line: string, amount: number, name: string, food?: GroceryFood, on: boolean }

type Place = { id: number, name: string }
type ReceiptRow = { line: string, item_no: string, name: string, price: number, discount: number, taxable: boolean,
    product: { name: string, image: string, url: string, source: string, count: number, size: string } | null, remembered: boolean,
    food: GroceryFood | null, alternatives: { id: number, name: string }[], new_name: string, amount: number, unit_id: number | null,
    location_id: number | null, days: number | null, skip: boolean, check_amount: boolean, on: boolean, pick: any }
type CheckRow = { id: number, food: { id: number, name: string, image: string }, amount: number, unit_id: number | null, location_id: number,
    expires: string | null, review: string[], note: string, days: number | null, added: string, saving?: boolean,
    orig?: { amount: number, unit_id: number | null }, calOpen?: boolean, pick?: string | null, guess?: boolean,
    product?: { name: string, size: string, image: string } | null, weighed?: boolean, base?: { place: string, days: number | null } }

const data = ref<{ foods: GroceryFood[], locations: { id: number, name: string }[], units: Unit[], today: string } | null>(null)
const route = useRoute()
const mode = ref<'pick' | 'paste' | 'receipt' | 'check'>(route.query.tab == 'check' ? 'check' : 'pick')
watch(() => route.query.tab, t => { if (t == 'check') mode.value = 'check' })
const receiptFile = ref<File | File[] | null>(null)
const reading = ref(false)
const rcpt = ref<{ store: string, date: string, note: string, items: ReceiptRow[], locations: Place[], units: Unit[] } | null>(null)
const checks = ref<CheckRow[]>([])
const checkUnits = ref<Unit[]>([])
const checkLocations = ref<Place[]>([])
const quickDates = [{label: '3 days', days: 3}, {label: '1 week', days: 7}, {label: '2 weeks', days: 14}, {label: '1 month', days: 30},
    {label: '3 months', days: 91}, {label: '6 months', days: 182}, {label: '1 year', days: 365}]
const checkedNow = ref<(CheckRow & { before: { amount: number, unit_id: number | null, location_id: number, review: string[] } })[]>([])
const today = new Date().toISOString().slice(0, 10)
const PLACE_ORDER = ['fridge', 'freezer', 'pantry']
const checkGroups = computed(() => {
    const groups: { id: number, name: string, items: CheckRow[], busy?: boolean }[] = []
    for (const c of checks.value) {
        const name = checkLocations.value.find(l => l.id == c.location_id)?.name ?? 'Other'
        let g = groups.find(x => x.id == c.location_id)
        if (!g) groups.push(g = reactive({id: c.location_id, name, items: []}))
        g.items.push(c)
    }
    const rank = (n: string) => { const i = PLACE_ORDER.indexOf(n.toLowerCase()); return i < 0 ? 9 : i }
    return groups.sort((a, b) => rank(a.name) - rank(b.name))
})
function placeName(c: CheckRow) {
    return checkLocations.value.find(l => l.id == c.location_id)?.name ?? 'Place'
}
function rel(iso: string) {
    const days = Math.round((new Date(iso + 'T12:00:00').getTime() - new Date(today + 'T12:00:00').getTime()) / 86400000)
    if (days <= 0) return 'today'
    if (days == 1) return 'tomorrow'
    if (days < 14) return `in ${days} days`
    if (days < 60) return `in ${Math.round(days / 7)} weeks`
    if (days < 365) return `in ${Math.round(days / 30)} months`
    return `in ${Math.round(days / 365 * 10) / 10} years`.replace('.0 ', ' ')
}
// moving it (e.g. into the freezer after vacuum-sealing) changes how long it keeps, so the guess follows
function movePlace(c: CheckRow, id: number) {
    c.location_id = id
    const here = placeName(c).toLowerCase(), base = c.base
    if (!base) return
    c.days = here == 'freezer' && base.place != 'Freezer' ? 180 : here != 'freezer' && base.place == 'Freezer' ? null : base.days
    if (c.guess || !c.pick) { c.pick = c.days ? fromToday(c.days) : null; c.guess = !!c.days }
}
// picking a date (calendar or a preset) saves it straight away
function pickDate(c: CheckRow, iso: string | null) {
    c.calOpen = false
    c.pick = iso
    c.guess = false
    saveCheck(c, iso)
}
function isoDay(d: Date) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
function fmtDay(iso: string) {
    return new Date(iso + 'T12:00:00').toLocaleDateString(undefined, {month: 'short', day: 'numeric', year: iso.slice(0, 4) == today.slice(0, 4) ? undefined : 'numeric'})
}
// "Costco 2026-11-27" -> "Costco · Nov 27"
function fromWhere(c: CheckRow) {
    const m = (c.note || '').match(/^(.*?)\s*(\d{4}-\d{2}-\d{2})$/)
    return m ? [m[1], fmtDay(m[2])].filter(Boolean).join(' · ') : (c.note || `Added ${fmtDay(c.added)}`)
}
function qtyText(c: CheckRow) {
    const u = checkUnits.value.find(x => x.id == c.unit_id)
    const a = Number.isInteger(c.amount) ? c.amount : +c.amount.toFixed(2)
    return u ? `${a} ${a == 1 ? u.name : (u.plural_name || u.name)}` : `${a}`
}
const search = ref('')
const cart = ref<CartItem[]>([])
const receipt = ref('')
const matched = ref<Match[] | null>(null)
const matching = ref(false)
const saving = ref(false)
const error = ref('')
const done = ref(0)

async function api(path: string, body?: any) {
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

async function load() {
    try {
        data.value = await api('groceries/')
    } catch (e: any) {
        error.value = `Couldn’t load your foods. ${e.message}`
    }
    loadChecks()
}

async function loadChecks() {
    try {
        const r = await api('groceries/review/')
        // the date starts as Kitchen's guess (how long it usually keeps); Done accepts it, tapping it picks the real one
        const kg = r.units.find((u: Unit) => u.name == 'kg')?.id ?? null
        checks.value = r.items.map((c: CheckRow) => {
            const row: CheckRow = {...c, orig: {amount: c.amount, unit_id: c.unit_id},
                pick: c.expires || (c.days ? fromToday(c.days) : null), guess: !c.expires && !!c.days}
            // a weight still to enter starts empty, in kg (the receipt only knew "1 package")
            if (c.review.includes('amount') && c.weighed) { row.amount = null as any; if (kg) row.unit_id = kg }
            return row
        })
        loadToCheck()
        checkUnits.value = r.units
        checkLocations.value = r.locations
    } catch (e: any) {
        // the To check list is a convenience; the page works without it
    }
}

function fromToday(days: number) {
    const d = new Date()
    d.setDate(d.getDate() + days)
    return d.toISOString().slice(0, 10)
}

async function readReceipt() {
    const file = Array.isArray(receiptFile.value) ? receiptFile.value[0] : receiptFile.value
    if (!file) return
    reading.value = true
    error.value = ''
    try {
        const {getDjangoUrl} = useDjangoUrls()
        const form = new FormData()
        form.append('file', file)
        const res = await fetch(getDjangoUrl('api/home/groceries/receipt/'), {method: 'POST', credentials: 'same-origin',
            headers: {'X-CSRFToken': getCookie('csrftoken') ?? ''}, body: form})
        const json = await res.json().catch(() => ({}))
        if (!res.ok) throw new Error(json.error || `Something went wrong (${res.status}).`)
        json.items.forEach((r: ReceiptRow) => {
            r.on = !r.skip
            r.pick = r.food ? {id: r.food.id, name: r.food.name} : r.new_name
        })
        rcpt.value = json
    } catch (e: any) {
        error.value = e.message
    } finally {
        reading.value = false
    }
}

function foodChoices(r: ReceiptRow) {
    const seen = new Set<number>()
    const out: { id: number, name: string }[] = []
    for (const f of [...(r.food ? [r.food] : []), ...r.alternatives, ...(data.value?.foods ?? [])]) {
        if (!seen.has(f.id)) { seen.add(f.id); out.push({id: f.id, name: f.name}) }
    }
    return out
}

function pickChanged(r: ReceiptRow) {
    // picking another existing food takes its usual place; a typed name is a new food
    const f = typeof r.pick == 'object' && r.pick ? data.value?.foods.find(x => x.id == r.pick.id) : null
    if (f?.location_id) r.location_id = f.location_id
}

async function saveReceipt() {
    if (!rcpt.value) return
    saving.value = true
    error.value = ''
    try {
        const items = rcpt.value.items.filter(r => r.on).map(r => {
            const existing = typeof r.pick == 'object' && r.pick ? r.pick.id : null
            const name = typeof r.pick == 'string' ? r.pick.trim() : (existing ? null : r.new_name)
            return {food_id: existing, food_name: name, amount: r.amount || 1, unit_id: r.unit_id, location_id: r.location_id, expires: null,
                costco_item: r.item_no, product: r.product ?? {}, note: rcpt.value!.note, review: ['date', ...(r.check_amount ? ['amount'] : [])]}
        })
        const res = await api('groceries/', {request_id: crypto.randomUUID?.() ?? String(Date.now()), items})
        done.value = res.added
        rcpt.value = null
        receiptFile.value = null
        pantryVersion.value++
        await load()
        mode.value = 'check'
        window.scrollTo({top: 0, behavior: 'smooth'})
    } catch (e: any) {
        error.value = e.message
    } finally {
        saving.value = false
    }
}

async function saveCheck(c: CheckRow, expires: string | null) {
    c.saving = true
    error.value = ''
    const before = {amount: c.amount, unit_id: c.unit_id, location_id: c.location_id, review: c.review}
    try {
        const amount = amountEdited(c) ? c.amount : null
        await api('groceries/review/', {entry_id: c.id, amount, unit_id: amount == null ? undefined : c.unit_id, location_id: c.location_id, expires})
        if (c.review.includes('amount') && !amountEdited(c)) {
            // the date is saved, but the weight/count is still to check: it stays on the list for that
            c.review = ['amount']
            c.expires = expires
        } else {
            checks.value = checks.value.filter(x => x.id != c.id)
            checkedNow.value.unshift({...c, expires, before})
        }
        loadToCheck()
        pantryVersion.value++
    } catch (e: any) {
        error.value = `${c.food.name}: ${e.message}`
    } finally {
        c.saving = false
    }
}

function amountEdited(c: CheckRow) {
    if (c.amount == null || (c.amount as any) === '') return false
    return c.orig != undefined && (c.amount != c.orig.amount || c.unit_id != c.orig.unit_id)
}

async function noDateAll(g: { items: CheckRow[], busy?: boolean }) {
    g.busy = true
    for (const c of [...g.items]) await saveCheck(c, null)
    g.busy = false
}

async function undoCheck(d: CheckRow & { before: { amount: number, unit_id: number | null, location_id: number, review: string[] } }) {
    try {
        await api('groceries/review/', {entry_id: d.id, reopen: d.before.review, expires: null, location_id: d.before.location_id})
        checkedNow.value = checkedNow.value.filter(x => x.id != d.id)
        await loadChecks()
        pantryVersion.value++
    } catch (e: any) {
        error.value = `${d.food.name}: ${e.message}`
    }
}

const q = computed(() => (search.value || '').trim().toLowerCase())
const exact = computed(() => (data.value?.foods ?? []).some(f => f.name.toLowerCase() == q.value))

const groups = computed(() => {
    const out: { aisle: string, foods: GroceryFood[] }[] = []
    for (const f of data.value?.foods ?? []) {
        if (q.value && !f.name.toLowerCase().includes(q.value)) continue
        // staples you always keep and what's already in stock go last in their aisle
        const aisle = f.aisle || 'Other'
        let g = out.find(x => x.aisle == aisle)
        if (!g) out.push(g = {aisle, foods: []})
        g.foods.push(f)
    }
    out.forEach(g => g.foods.sort((a, b) => Number(a.staple || a.in_stock) - Number(b.staple || b.in_stock) || b.recipes - a.recipes || a.name.localeCompare(b.name)))
    return out
})

// phones: aisles fold so the list isn't hundreds of rows long
const {smAndDown} = useDisplay()
const foldAisles = computed(() => smAndDown.value)
const openAisles = reactive(new Set<string>())
function aisleOpen(aisle: string) { return !foldAisles.value || !!q.value || openAisles.has(aisle) }
function toggleAisle(aisle: string) { openAisles.has(aisle) ? openAisles.delete(aisle) : openAisles.add(aisle) }
function pickedIn(group: { foods: GroceryFood[] }) { return group.foods.filter(f => inCart(f.id)).length }
const cartEl = ref<any>(null)
function scrollToCart() { (cartEl.value?.$el ?? cartEl.value)?.scrollIntoView({behavior: 'smooth', block: 'start'}) }

function addDays(days: number | null) {
    if (!days || !data.value) return null
    const d = new Date(data.value.today + 'T12:00:00')
    d.setDate(d.getDate() + days)
    return d.toISOString().slice(0, 10)
}

function keeps(days: number) {
    if (days >= 60) return `${Math.round(days / 30)} months`
    if (days >= 14) return `${Math.round(days / 7)} weeks`
    return `${days} ${days == 1 ? 'day' : 'days'}`
}

function inCart(id: number) {
    return cart.value.some(c => c.food_id == id)
}

function itemFor(f: GroceryFood, amount = 1): CartItem {
    return {key: `f${f.id}`, food_id: f.id, name: f.name, amount, unit_id: f.unit?.id ?? null, location_id: f.location_id, expires: addDays(f.days), days: f.days}
}

function newItem(name: string, amount = 1): CartItem {
    const units = data.value?.units ?? []
    return {key: `n${name.toLowerCase()}`, food_id: null, name: name.charAt(0).toUpperCase() + name.slice(1), amount,
        unit_id: units.find(u => u.name == 'package')?.id ?? null, location_id: data.value?.locations[0]?.id ?? null, expires: null, days: null}
}

function toggle(f: GroceryFood) {
    const i = cart.value.findIndex(c => c.food_id == f.id)
    if (i >= 0) cart.value.splice(i, 1)
    else cart.value.push(itemFor(f))
}

function addNewFromSearch() {
    const name = search.value.trim()
    if (!name || exact.value) return
    if (!cart.value.some(c => c.name.toLowerCase() == name.toLowerCase())) cart.value.push(newItem(name))
    search.value = ''
}

async function matchReceipt() {
    matching.value = true
    error.value = ''
    try {
        const r = await api('groceries/match/', {text: receipt.value})
        matched.value = r.lines.map((l: any) => ({...l, on: !!l.food}))
    } catch (e: any) {
        error.value = e.message
    } finally {
        matching.value = false
    }
}

function addMatched() {
    for (const m of matched.value ?? []) {
        if (!m.on) continue
        if (m.food) {
            const existing = cart.value.find(c => c.food_id == m.food!.id)
            if (existing) existing.amount += m.amount
            else cart.value.push(itemFor(m.food, m.amount))
        } else if (m.name.trim()) {
            cart.value.push(newItem(m.name.trim(), m.amount))
        }
    }
    matched.value = null
    receipt.value = ''
    mode.value = 'pick'
}

async function save() {
    saving.value = true
    error.value = ''
    try {
        const r = await api('groceries/', {
            request_id: crypto.randomUUID?.() ?? String(Date.now()),
            items: cart.value.map(c => ({food_id: c.food_id, food_name: c.food_id ? undefined : c.name, amount: c.amount || 1,
                unit_id: c.unit_id, location_id: c.location_id, expires: c.expires || null})),
        })
        done.value = r.added
        cart.value = []
        pantryVersion.value++
        await load()
        window.scrollTo({top: 0, behavior: 'smooth'})
    } catch (e: any) {
        error.value = e.message
    } finally {
        saving.value = false
    }
}

onMounted(load)
</script>

<style scoped>
.page-header { margin: 16px 0 28px; }
.aisle { font-size: .75rem; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: rgba(var(--v-theme-on-surface), .6); margin: 18px 0 4px; }
.pick-row { display: flex; align-items: center; gap: 8px; min-height: 42px; padding: 0 8px; border-radius: 8px; cursor: pointer; text-align: start; }
.pick-row:hover { background: rgba(var(--v-theme-on-surface), .04); }
.pick-row:focus-visible { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: -2px; }
.pick-row.picked { background: rgba(var(--v-theme-primary), .08); }
.new-row { color: rgb(var(--v-theme-primary)); font-weight: 500; }
.flex-none { flex: none; }
.min-w-0 { min-width: 0; }
.badge { font-size: .72rem; padding: 1px 8px; border-radius: 6px; background: rgba(var(--v-theme-on-surface), .07); color: rgba(var(--v-theme-on-surface), .7); white-space: nowrap; }
.badge.good { background: rgba(var(--v-theme-success), .12); color: rgb(var(--v-theme-success)); }
.match-row { display: flex; align-items: flex-start; gap: 8px; padding: 8px 0; border-top: 1px solid rgba(var(--v-theme-on-surface), .08); }
.match-row .line { overflow-wrap: anywhere; font-family: ui-monospace, Menlo, monospace; }
.cart { position: sticky; top: 80px; }
.aisle { display: flex; align-items: center; }
.aisle--toggle { cursor: pointer; min-height: 44px; border-bottom: 1px solid var(--home-hairline); margin: 0 !important; }
.aisle-count { text-transform: none; letter-spacing: 0; font-size: .8125rem; font-weight: 500; color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity)); display: inline-flex; align-items: center; }
.cart-bar {
    position: fixed; left: 12px; right: 12px; z-index: 5;
    bottom: calc(56px + env(safe-area-inset-bottom, 0px) + 12px);
    display: flex; align-items: center; gap: 12px; padding: 8px 8px 8px 16px;
    background: rgb(var(--v-theme-surface)); border-radius: 12px;
    box-shadow: 0 0 0 1px var(--home-hairline), 0 6px 20px rgba(0, 0, 0, 0.12);
}
.cart-bar__count { flex: 1 1 auto; text-align: start; font-size: .9375rem; background: none; border: 0; color: inherit; }
@media (max-width: 959.98px) {
    .cart { position: static; }
    .groceries-page { padding-bottom: 96px; }
}
.rcpt-row { display: flex; gap: 10px; padding: 12px 0; border-top: 1px solid rgba(var(--v-theme-on-surface), .08); align-items: flex-start; }
.rcpt-row.off { opacity: .55; }
.rcpt-row .line { overflow-wrap: anywhere; font-family: ui-monospace, Menlo, monospace; }
.rcpt-fields { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; align-items: center; }
@media (max-width: 700px) { .rcpt-fields { grid-template-columns: 1fr 1fr; } }
.chk-group { display: flex; align-items: center; }
/* four tabs don't fit a phone in one row: let them wrap instead of running off the edge */
.v-btn-group.home-segmented.groceries-tabs { height: auto !important; flex-wrap: wrap; max-width: 100%; overflow: visible; }
.chk { display: flex; align-items: center; gap: 12px; padding: 10px 0; border-bottom: 1px solid rgba(var(--v-theme-on-surface), .07); }
.chk-main { flex: 1 1 240px; min-width: 200px; }
.chk-name { line-height: 1.25; }
.chk-amount { display: inline-flex; align-items: center; gap: 8px; margin-top: 4px; padding: 2px 4px 2px 10px; border-radius: 8px; background: rgba(var(--v-theme-warning), .1); }
.chk-amount__input { width: 92px; height: 30px; padding: 0 8px; border-radius: 6px; border: 1px solid rgba(var(--v-theme-on-surface), .2); background: rgb(var(--v-theme-surface)); color: inherit; font: inherit; }
.chk-amount__input:focus { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: -1px; }
.chk-amount__unit { width: 92px; flex: none; }
.chk-amount__unit :deep(.v-field__input) { padding-top: 0; padding-bottom: 0; min-height: 30px; }
.chk-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex: 0 0 auto; }
.chk-place { text-transform: none; letter-spacing: 0; color: rgba(var(--v-theme-on-surface), .75); }
.chk-date { text-transform: none; letter-spacing: 0; min-width: 190px; justify-content: flex-start; }
.chk-date--guess { border-style: dashed; color: rgba(var(--v-theme-on-surface), .7); }
.chk-rel { margin-left: 6px; color: rgba(var(--v-theme-on-surface), .55); font-weight: 400; }
.chk-done { min-width: 92px; }
.chk-presets { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 16px 14px; max-width: 328px; }
.chk-cal-card { border-radius: 12px; overflow: hidden; }
.done-list summary { cursor: pointer; color: rgba(var(--v-theme-on-surface), .7); }
.done-row { display: flex; align-items: center; gap: 8px; min-height: 36px; border-bottom: 1px solid rgba(var(--v-theme-on-surface), .06); }
@media (max-width: 700px) {
    .chk { flex-wrap: wrap; align-items: flex-start; }
    .chk-main { flex-basis: calc(100% - 56px); }
    .chk-actions { width: 100%; justify-content: flex-start; gap: 6px; flex-wrap: nowrap; }
    .chk-date { min-width: 0; flex: 1 1 auto; padding: 0 10px; }
    .chk-done { min-width: 0; padding: 0 14px; }
    .chk-place { padding: 0 4px; min-width: 0; }
}
.needs :deep(.v-field) { background: rgba(var(--v-theme-warning), .08); }
.cart-item { padding: 12px 0; border-top: 1px solid rgba(var(--v-theme-on-surface), .08); }
.cart-item:first-of-type { border-top: 0; }
.cart-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; }
@media (max-width: 600px) {
    .page-header { margin-top: 8px; }
    .page-header h1 { font-size: 1.75rem !important; }
    .cart { position: static; }
}
</style>
