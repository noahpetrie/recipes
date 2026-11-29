<template>
    <!-- home fork: split a batch into packages, usually for the freezer (cookbook/views/home_portions.py) -->
    <v-dialog v-model="open" max-width="520" scrollable>
        <v-card>
            <v-card-title class="pt-4 pb-0">Split &amp; freeze</v-card-title>
            <v-card-text class="pt-3">
                <div class="d-flex align-center ga-3 mb-4">
                    <pantry-product-image small :src="entry?.image" />
                    <div class="min-w-0">
                        <div class="font-weight-medium text-truncate">{{ entry?.food }}</div>
                        <div class="text-body-2 text-medium-emphasis">{{ entry?.amountText }} in the {{ entry?.location }}</div>
                    </div>
                </div>

                <template v-if="!done">
                    <div class="sf-row">
                        <label class="sf-label" for="sf-count">How many?</label>
                        <div class="sf-stepper">
                            <v-btn icon="fa-solid fa-minus" size="small" variant="tonal" :disabled="count <= 1" aria-label="One fewer" @click="count--" />
                            <input id="sf-count" v-model.number="count" type="number" min="1" max="60" inputmode="numeric" />
                            <v-btn icon="fa-solid fa-plus" size="small" variant="tonal" :disabled="count >= 60" aria-label="One more" @click="count++" />
                        </div>
                    </div>

                    <div class="sf-row">
                        <label class="sf-label" for="sf-each">Each</label>
                        <div class="sf-each">
                            <input id="sf-each" v-model="each" type="number" min="0" step="any" inputmode="decimal" :placeholder="evenPlaceholder" />
                            <select v-model="eachUnitId" aria-label="Unit">
                                <option v-for="u in units" :key="u.id" :value="u.id">{{ u.name }}</option>
                            </select>
                        </div>
                    </div>
                    <p class="sf-hint">
                        <template v-if="preview">
                            <template v-if="preview.leaves">Packs {{ preview.takes }}; {{ preview.leaves }} stays in the {{ preview.from }}.</template>
                            <template v-else-if="preview.portion && entryMeasured">Shares out all {{ preview.takes }}.</template>
                            <template v-else-if="preview.portion">Packs all of it, {{ preview.portion }} in each.</template>
                            <template v-else>Packs all of it. Add a size to know what’s in each one.</template>
                        </template>&nbsp;
                    </p>

                    <div class="sf-label mb-1">Packed in</div>
                    <v-chip-group v-model="pkg" mandatory selected-class="sf-on" column>
                        <v-chip v-for="p in packages" :key="p" :value="p" size="small" variant="outlined" filter>{{ cap(p) }}</v-chip>
                    </v-chip-group>

                    <div class="sf-label mt-3 mb-1">Goes in</div>
                    <v-chip-group v-model="locationId" mandatory selected-class="sf-on" column>
                        <v-chip v-for="l in locations" :key="l.id" :value="l.id" size="small" variant="outlined" filter>{{ l.name }}</v-chip>
                    </v-chip-group>

                    <div class="sf-row mt-3">
                        <span class="sf-label">Best before</span>
                        <v-menu v-model="calOpen" :close-on-content-click="false" location="bottom end">
                            <template #activator="{props: p}">
                                <v-btn v-bind="p" variant="tonal" size="small" prepend-icon="fa-regular fa-calendar">
                                    <template v-if="shownExpiry">{{ niceDay(shownExpiry) }}<span class="sf-rel">· {{ howLong(shownExpiry) }}</span></template>
                                    <template v-else>No date</template>
                                </v-btn>
                            </template>
                            <v-card elevation="8">
                                <v-date-picker :model-value="shownExpiry ? new Date(shownExpiry + 'T12:00:00') : undefined" hide-header show-adjacent-months color="primary"
                                               @update:model-value="(d: any) => { expires = isoDay(d); calOpen = false }" />
                                <div class="d-flex flex-wrap ga-2 px-3 pb-3">
                                    <v-chip v-for="q in quick" :key="q.label" size="small" variant="outlined" @click="expires = addDays(q.days); calOpen = false">{{ q.label }}</v-chip>
                                    <v-chip v-if="expires" size="small" variant="text" @click="expires = ''; calOpen = false">Kitchen’s guess</v-chip>
                                </div>
                            </v-card>
                        </v-menu>
                    </div>
                    <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mt-3">{{ error }}</v-alert>
                </template>

                <v-alert v-else type="success" variant="tonal" class="mt-1">{{ done.message }}.</v-alert>
            </v-card-text>
            <v-card-actions class="px-4 pb-4">
                <template v-if="!done">
                    <v-btn variant="text" @click="open = false">Cancel</v-btn>
                    <v-spacer />
                    <v-btn color="primary" variant="flat" :loading="saving" :disabled="!preview || !!error" @click="save">Pack {{ preview?.text || `${count}` }}</v-btn>
                </template>
                <template v-else>
                    <v-btn variant="text" :loading="undoing" @click="undo">Undo</v-btn>
                    <v-spacer />
                    <v-btn color="primary" variant="flat" @click="open = false">Done</v-btn>
                </template>
            </v-card-actions>
        </v-card>
    </v-dialog>
</template>

<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import PantryProductImage from '@/components/display/PantryProductImage.vue'
import {pantryApi, pantryVersion} from '@/composables/useScan'
import {addDays, homeApi, howLong, isoDay, niceDay, requestId} from '@/utils/homeApi'

export type SplitEntry = { id: number, food: string, amount: number, unitId: number | null, unitName: string, amountText: string, location: string, image?: string }

const open = defineModel<boolean>({default: false})
const props = defineProps<{ entry: SplitEntry | null }>()
const emit = defineEmits<{ done: [] }>()

const packages = ref<string[]>(['vacuum-sealed bag', 'freezer bag', 'container', 'wrapped'])
const locations = ref<{ id: number, name: string, is_freezer: boolean }[]>([])
const units = ref<{ id: number, name: string }[]>([])
const count = ref(4)
const each = ref<string | number>('')
const eachUnitId = ref<number | null>(null)
const pkg = ref('vacuum-sealed bag')
const locationId = ref<number | null>(null)
const expires = ref('')
const calOpen = ref(false)
const preview = ref<any>(null)
const error = ref('')
const saving = ref(false)
const undoing = ref(false)
const done = ref<any>(null)
const quick = [{label: '3 months', days: 91}, {label: '6 months', days: 182}, {label: '1 year', days: 365}]
const shownExpiry = computed(() => expires.value || preview.value?.expires || '')
const evenPlaceholder = computed(() => preview.value?.portion && !each.value ? preview.value.portion.split(' ')[0] : 'size')

const entryMeasured = computed(() => units.value.some(u => u.id == props.entry?.unitId))
function cap(s: string) { return s[0].toUpperCase() + s.slice(1) }

watch(open, async o => {
    if (!o) return
    done.value = null; error.value = ''; preview.value = null; each.value = ''; expires.value = ''; count.value = 4; pkg.value = 'vacuum-sealed bag'
    try {
        const r = await homeApi('portions/')
        packages.value = r.packages.map((p: any) => p.name).filter((p: string) => p != 'jar')
        locations.value = r.locations
        units.value = r.units
        locationId.value = r.freezer?.id ?? r.locations[0]?.id ?? null
        const own = units.value.find(u => u.id == props.entry?.unitId)
        // a kg pack is easier to portion in grams
        const g = units.value.find(u => u.name.toLowerCase() == 'g')
        eachUnitId.value = own && !['kg', 'l'].includes(own.name.toLowerCase()) ? own.id : (own?.name.toLowerCase() == 'kg' && g ? g.id : (own?.id ?? g?.id ?? null))
    } catch (e: any) {
        error.value = e.message
    }
    refresh()
})

let timer: any = null
watch([count, each, eachUnitId, pkg, locationId, expires], () => { clearTimeout(timer); timer = setTimeout(refresh, 250) })

function body() {
    return {entry_id: props.entry?.id, count: count.value, each: each.value === '' ? null : each.value, each_unit_id: each.value === '' ? null : eachUnitId.value,
        package: pkg.value, location_id: locationId.value, expires: expires.value || null}
}

async function refresh() {
    if (!open.value || !props.entry || done.value) return
    try {
        preview.value = await homeApi('split/', {...body(), preview: true})
        error.value = ''
    } catch (e: any) {
        error.value = e.message
    }
}

async function save() {
    saving.value = true
    try {
        done.value = await homeApi('split/', {...body(), request_id: requestId()})
        pantryVersion.value++
        emit('done')
    } catch (e: any) {
        error.value = e.message
    } finally {
        saving.value = false
    }
}

async function undo() {
    undoing.value = true
    try {
        for (const id of done.value.log_ids) await pantryApi('adjust/', {action: 'undo', log_id: id, request_id: requestId()})
        pantryVersion.value++
        emit('done')
        done.value = null
        refresh()
    } catch (e: any) {
        error.value = e?.body?.error || e.message || 'Couldn’t undo.'
        done.value = null
    } finally {
        undoing.value = false
    }
}
</script>

<style scoped>
.min-w-0 { min-width: 0; }
.sf-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.sf-label { font-size: .875rem; font-weight: 500; }
.sf-stepper { display: flex; align-items: center; gap: 8px; }
.sf-stepper input { width: 56px; text-align: center; }
.sf-each { display: flex; gap: 6px; }
.sf-each input { width: 96px; }
.sf-stepper input, .sf-each input, .sf-each select {
    height: 36px; padding: 0 8px; border-radius: 8px; border: 1px solid rgba(var(--v-theme-on-surface), .2);
    background: rgb(var(--v-theme-surface)); color: inherit; font: inherit;
}
.sf-each select { padding-right: 4px; }
.sf-stepper input:focus, .sf-each input:focus, .sf-each select:focus { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: -1px; }
.sf-hint { font-size: .8125rem; color: rgba(var(--v-theme-on-surface), .64); margin: -4px 0 12px; min-height: 1.2em; }
.sf-rel { margin-left: 6px; opacity: .7; font-weight: 400; }
:deep(.sf-on) { background: rgba(var(--v-theme-primary), .12); color: rgb(var(--v-theme-primary)); border-color: rgb(var(--v-theme-primary)); }
</style>
