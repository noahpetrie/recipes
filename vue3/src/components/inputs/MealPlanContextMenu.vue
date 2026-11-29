<template>
    <!-- home: menu for a planned meal; opens from the ⋮ button or at the pointer on right-click (see openAt) -->
    <!-- the button is optional (hideButton): the calendar opens this menu only by right-click -->
    <v-btn v-if="!hideButton" icon variant="plain" class="d-print-none" @click.stop="openFromButton">
        <v-icon icon="$menu"></v-icon>
    </v-btn>
    <v-menu v-model="menu" :target="point" :location="pointerOpened ? 'bottom start' : 'bottom end'" close-on-content-click>
            <v-list density="compact">
                <div class="home-menu-label">{{ planName }} · {{ shortDate }}</div>
                <v-list-item prepend-icon="fa-solid fa-fire-burner" @click="cookedOpen = true">Cooked it</v-list-item>
                <v-list-item v-if="plan.recipe" prepend-icon="fa-regular fa-file-lines" :to="recipeRoute">
                    {{ $t('HomeOpenRecipe', 'Open recipe') }}
                </v-list-item>
                <v-list-item prepend-icon="fa-regular fa-pen-to-square" link>
                    {{ $t('Edit') }}
                    <model-edit-dialog model="MealPlan" :item="plan"></model-edit-dialog>
                </v-list-item>
                <!-- home: move to another day (phones can't drag) -->
                <v-list-item prepend-icon="fa-regular fa-calendar" append-icon="fa-solid fa-chevron-right" link>
                    Move to…
                    <v-menu activator="parent" location="end" open-on-hover open-on-click :close-on-content-click="true">
                        <v-list density="compact">
                            <v-list-item v-for="d in moveDays" :key="d.toISODate()!" :disabled="d.hasSame(planDay, 'day')" @click="moveTo(d)">{{ capital(dayLabel(d)) }}</v-list-item>
                            <v-divider class="my-1"></v-divider>
                            <v-list-item prepend-icon="fa-regular fa-calendar-days" @click="pickDate = true">Pick a date…</v-list-item>
                        </v-list>
                    </v-menu>
    <v-dialog v-model="pickDate" max-width="340">
        <v-card title="Move to">
            <v-card-text><v-text-field v-model="pickedDate" type="date" label="Date" autofocus @keydown.enter="movePicked" /></v-card-text>
            <v-card-actions><v-spacer /><v-btn variant="text" @click="pickDate = false">Cancel</v-btn><v-btn color="primary" variant="flat" :disabled="!pickedDate" @click="movePicked">Move</v-btn></v-card-actions>
        </v-card>
    </v-dialog>
                </v-list-item>
                <template v-if="plan.recipe">
                    <v-divider class="my-1"></v-divider>
                    <v-list-item prepend-icon="fa-solid fa-cart-shopping" link>
                        {{ $t('HomeAddToShopping', 'Add to shopping list') }}
                        <add-to-shopping-dialog :recipe="plan.recipe" :meal-plan="plan"></add-to-shopping-dialog>
                    </v-list-item>
                    <v-list-item prepend-icon="fa-regular fa-bookmark" link>
                        {{ $t('HomeAddToBook', 'Add to book') }}
                        <add-to-book-dialog :recipe="plan.recipe"></add-to-book-dialog>
                    </v-list-item>
                </template>
                <v-divider class="my-1"></v-divider>
                <v-list-item prepend-icon="fa-regular fa-trash-can" base-color="delete" @click="confirmDelete = true">
                    {{ $t('HomeRemoveFromPlan', 'Remove from plan') }}
                </v-list-item>
            </v-list>
    </v-menu>

    <cooked-dialog v-model="cookedOpen" :plan-id="plan.id" :title="planName"></cooked-dialog>

    <v-dialog v-model="confirmDelete" max-width="420">
        <v-card class="pa-2">
            <v-card-title class="text-h6 pb-1">{{ $t('HomeRemoveMealQ', 'Remove this meal?') }}</v-card-title>
            <v-card-text class="pb-2">
                <div class="d-flex align-center ga-3 mpc-meal">
                    <recipe-thumb v-if="plan.recipe?.image" :size="56" :src="plan.recipe.image" class="mpc-thumb"></recipe-thumb>
                    <v-avatar v-else rounded="lg" size="56" class="mpc-thumb"><v-icon icon="fa-solid fa-pizza-slice" class="opacity-50"></v-icon></v-avatar>
                    <div class="min-w-0">
                        <div class="font-weight-medium">{{ planName }}</div>
                        <div class="text-body-2 text-medium-emphasis">{{ dateLabel }} · {{ plan.mealType.name }}</div>
                    </div>
                </div>
                <p class="text-body-2 text-medium-emphasis mt-3 mb-0">{{ $t('HomeRemoveMealHelp', 'The recipe itself stays in Tandoor.') }}</p>
            </v-card-text>
            <v-card-actions>
                <v-spacer></v-spacer>
                <v-btn variant="text" @click="confirmDelete = false">{{ $t('HomeKeep', 'Keep') }}</v-btn>
                <v-btn color="delete" variant="flat" prepend-icon="$delete" :loading="deleting" @click="remove()">{{ $t('HomeRemove', 'Remove') }}</v-btn>
            </v-card-actions>
        </v-card>
    </v-dialog>
</template>

<script setup lang="ts">
import RecipeThumb from '@/components/display/RecipeThumb.vue'
import {computed, PropType, ref, watch} from 'vue'
import {dayLabel, movePlan} from '@/composables/useMealPlanMove'
import {DateTime} from "luxon";
import {MealPlan} from "@/openapi";
import ModelEditDialog from "@/components/dialogs/ModelEditDialog.vue";
import AddToShoppingDialog from "@/components/dialogs/AddToShoppingDialog.vue";
import AddToBookDialog from "@/components/dialogs/AddToBookDialog.vue";
import {useMealPlanStore} from "@/stores/MealPlanStore";
import {useI18n} from "vue-i18n";
import CookedDialog from "@/components/dialogs/CookedDialog.vue";

const {t} = useI18n()

const props = defineProps({
    plan: {type: Object as PropType<MealPlan>, required: true},
    hideButton: {type: Boolean, default: false},
})

const menu = ref(false)
const point = ref<[number, number] | Element | undefined>(undefined)
const pointerOpened = ref(false)

function openFromButton(e: MouseEvent) {
    point.value = e.currentTarget as Element
    pointerOpened.value = false
    menu.value = true
}
const cookedOpen = ref(false)
const confirmDelete = ref(false)
const deleting = ref(false)

const recipeRoute = computed(() => ({
    name: 'RecipeViewPage',
    params: {id: String(props.plan.recipe?.id)},
    query: {servings: String(props.plan.servings ?? '')},
}))
const planName = computed(() => props.plan.recipe?.name ?? props.plan.title)
const shortDate = computed(() => {
    const d = DateTime.fromJSDate(props.plan.fromDate).startOf('day')
    const days = d.diff(DateTime.now().startOf('day'), 'days').days
    return days == 0 ? t('Today') : days == 1 ? t('Tomorrow', 'Tomorrow') : d.toLocaleString({weekday: 'short', month: 'short', day: 'numeric'})
})
const dateLabel = computed(() => DateTime.fromJSDate(props.plan.fromDate).toLocaleString({weekday: 'long', month: 'short', day: 'numeric'}))

// home: Move to… (composables/useMealPlanMove.ts)
const planDay = computed(() => DateTime.fromJSDate(props.plan.fromDate))
const moveDays = computed(() => Array.from({length: 7}, (_, i) => DateTime.now().startOf('day').plus({days: i})))
const pickDate = ref(false)
const pickedDate = ref('')
watch(pickDate, o => { if (o) pickedDate.value = planDay.value.toISODate()! })
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
function moveTo(d: DateTime) { movePlan(props.plan, d) }
function movePicked() {
    if (!pickedDate.value) return
    movePlan(props.plan, DateTime.fromISO(pickedDate.value))
    pickDate.value = false
}

function openAt(e: MouseEvent) {
    point.value = [e.clientX, e.clientY]
    pointerOpened.value = true
    menu.value = true
}

function remove() {
    deleting.value = true
    useMealPlanStore().deleteObject(props.plan).finally(() => {
        deleting.value = false
        confirmDelete.value = false
    })
}

defineExpose({openAt})
</script>

<style scoped>
.mpc-meal {
    padding: 10px;
    border-radius: 12px;
    background: rgba(var(--v-theme-on-surface), 0.04);
}

.mpc-thumb {
    background: rgba(var(--v-theme-on-surface), 0.06);
}
</style>
