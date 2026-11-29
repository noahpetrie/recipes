<template>
    <!-- home fork: put leftovers in the pantry as "Leftover <dish>" (cookbook/views/home_portions.py) -->
    <v-dialog v-model="open" max-width="480" scrollable>
        <v-card>
            <v-card-title class="pt-4 pb-0">Save leftovers</v-card-title>
            <v-card-text class="pt-3">
                <v-combobox v-model="title" :items="suggestions" label="What is it?" placeholder="Chili, pad thai, Sunday roast…" density="comfortable"
                            hide-details autofocus class="mb-4" />
                <div class="lo-row">
                    <label class="lo-label" for="lo-n">Servings</label>
                    <div class="lo-stepper">
                        <v-btn icon="fa-solid fa-minus" size="small" variant="tonal" :disabled="portions <= 1" aria-label="One fewer" @click="portions--" />
                        <input id="lo-n" v-model.number="portions" type="number" min="1" inputmode="numeric" />
                        <v-btn icon="fa-solid fa-plus" size="small" variant="tonal" aria-label="One more" @click="portions++" />
                    </div>
                </div>
                <div class="lo-label mb-1">Goes in</div>
                <v-chip-group v-model="locationId" mandatory selected-class="lo-on" column>
                    <v-chip v-for="l in places" :key="l.id" :value="l.id" size="small" variant="outlined" filter>{{ l.name }}</v-chip>
                </v-chip-group>
                <div class="lo-label mt-3 mb-1">Packed in</div>
                <v-chip-group v-model="pkg" mandatory selected-class="lo-on" column>
                    <v-chip v-for="p in packages" :key="p" :value="p" size="small" variant="outlined" filter>{{ p[0].toUpperCase() + p.slice(1) }}</v-chip>
                </v-chip-group>
                <div class="lo-row mt-3">
                    <span class="lo-label">Good until</span>
                    <v-menu v-model="calOpen" :close-on-content-click="false" location="bottom end">
                        <template #activator="{props: p}">
                            <v-btn v-bind="p" variant="tonal" size="small" prepend-icon="fa-regular fa-calendar">{{ niceDay(shownExpiry) }}<span class="lo-rel">· {{ howLong(shownExpiry) }}</span></v-btn>
                        </template>
                        <v-card elevation="8">
                            <v-date-picker :model-value="new Date(shownExpiry + 'T12:00:00')" hide-header show-adjacent-months color="primary"
                                           @update:model-value="(d: any) => { expires = isoDay(d); calOpen = false }" />
                        </v-card>
                    </v-menu>
                </div>
                <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mt-3">{{ error }}</v-alert>
            </v-card-text>
            <v-card-actions class="px-4 pb-4">
                <v-btn variant="text" @click="open = false">Cancel</v-btn>
                <v-spacer />
                <v-btn color="primary" variant="flat" :loading="saving" :disabled="!String(title || '').trim() || !(portions > 0)" @click="save">
                    Save {{ portions }} {{ portions == 1 ? 'serving' : 'servings' }}
                </v-btn>
            </v-card-actions>
        </v-card>
    </v-dialog>
</template>

<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import {pantryVersion} from '@/composables/useScan'
import {MessageType, useMessageStore} from '@/stores/MessageStore'
import {addDays, homeApi, howLong, isoDay, niceDay, requestId} from '@/utils/homeApi'
import {useDjangoUrls} from '@/composables/useDjangoUrls'

const open = defineModel<boolean>({default: false})
const props = defineProps<{ dish?: string }>()
const emit = defineEmits<{ done: [] }>()

const title = ref<string>('')
const suggestions = ref<string[]>([])
const portions = ref(2)
const places = ref<{ id: number, name: string, is_freezer: boolean }[]>([])
const locationId = ref<number | null>(null)
const packages = ['container', 'freezer bag', 'vacuum-sealed bag', 'wrapped']
const pkg = ref('container')
const expires = ref('')
const calOpen = ref(false)
const error = ref('')
const saving = ref(false)

// mirrors home_portions: 4 days in the fridge, 3 months frozen (6 vacuum-sealed)
const isFreezer = computed(() => places.value.find(l => l.id == locationId.value)?.is_freezer ?? false)
const shownExpiry = computed(() => expires.value || addDays(isFreezer.value ? (pkg.value.includes('vacuum') ? 180 : 90) : 4))
watch([locationId, pkg], () => { expires.value = '' })

watch(open, async o => {
    if (!o) return
    title.value = props.dish ?? ''; portions.value = 2; pkg.value = 'container'; expires.value = ''; error.value = ''
    try {
        const r = await homeApi('portions/')
        places.value = r.locations.filter((l: any) => l.is_freezer || l.id == r.fridge?.id)
        locationId.value = r.fridge?.id ?? places.value[0]?.id ?? null
        // this week's meals as suggestions
        const {getDjangoUrl} = useDjangoUrls()
        const from = addDays(-4), to = addDays(1)
        const mp = await fetch(getDjangoUrl(`api/meal-plan/?from_date=${from}&to_date=${to}`), {credentials: 'same-origin'}).then(x => x.json()).catch(() => null)
        const rows = Array.isArray(mp) ? mp : (mp?.results ?? [])
        suggestions.value = [...new Set<string>(rows.map((p: any) => p.title || p.recipe?.name).filter(Boolean))]
    } catch (e: any) {
        error.value = e.message
    }
})

async function save() {
    saving.value = true
    error.value = ''
    try {
        const r = await homeApi('leftovers/', {title: String(title.value).trim(), portions: portions.value, location_id: locationId.value, package: pkg.value,
            expires: expires.value || null, request_id: requestId()})
        useMessageStore().addMessage(MessageType.SUCCESS, r.message, 5000)
        pantryVersion.value++
        emit('done')
        open.value = false
    } catch (e: any) {
        error.value = e.message
    } finally {
        saving.value = false
    }
}
</script>

<style scoped>
.lo-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.lo-label { font-size: .875rem; font-weight: 500; }
.lo-stepper { display: flex; align-items: center; gap: 8px; }
.lo-stepper input { width: 56px; height: 36px; text-align: center; border-radius: 8px; border: 1px solid rgba(var(--v-theme-on-surface), .2);
    background: rgb(var(--v-theme-surface)); color: inherit; font: inherit; }
.lo-stepper input:focus { outline: 2px solid rgb(var(--v-theme-primary)); outline-offset: -1px; }
.lo-rel { margin-left: 6px; opacity: .7; font-weight: 400; }
:deep(.lo-on) { background: rgba(var(--v-theme-primary), .12); color: rgb(var(--v-theme-primary)); border-color: rgb(var(--v-theme-primary)); }
</style>
