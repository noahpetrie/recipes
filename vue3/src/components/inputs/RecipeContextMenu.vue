<template>
    <v-btn v-bind="props" icon="fa-solid fa-ellipsis-v" variant="plain" :size="props.size" class="d-print-none" @click="point = undefined">
        <v-icon icon="fa-solid fa-ellipsis-v"></v-icon>
        <!-- home: also opens at the pointer on right-click (see openAt) -->
        <v-menu activator="parent" close-on-content-click v-model="menu" :target="point" :location="point ? 'bottom start' : undefined">
            <v-list density="compact">
                <div class="home-menu-label">{{ recipe.name }}</div>
                <v-list-item :to="{ name: 'ModelEditPage', params: {model: 'recipe', id: recipe.id} }" prepend-icon="fa-regular fa-pen-to-square">
                    {{ $t('Edit') }}
                </v-list-item>
                <v-divider></v-divider>
                <v-list-item :prepend-icon="recipe.lastCooked ? 'fa-solid fa-rotate-right' : 'fa-solid fa-check'" @click="cookedOpen = true">
                    {{ recipe.lastCooked ? 'Made it again' : 'I’ve made this' }}
                </v-list-item>
                <v-list-item prepend-icon="fa-regular fa-calendar-plus" @click="mealPlanDialog = true">
                    {{ $t('HomeAddToPlan', 'Add to meal plan') }}
                </v-list-item>
                <v-list-item prepend-icon="fa-solid fa-cart-shopping" link>
                    {{ $t('HomeAddToShopping', 'Add to shopping list') }}
                    <add-to-shopping-dialog :recipe="props.recipe"></add-to-shopping-dialog>
                </v-list-item>
                <v-list-item prepend-icon="fa-regular fa-bookmark" link>
                    {{ $t('HomeAddToBook', 'Add to book') }}
                    <add-to-book-dialog :recipe="props.recipe"></add-to-book-dialog>
                </v-list-item>
                <v-divider></v-divider>
                <v-list-item :to="{ name: 'PropertyEditorPage', query: {recipe: recipe.id} }" prepend-icon="fa-solid fa-table-list" link>
                    {{ $t('Property_Editor') }}
                </v-list-item>
                <v-list-item prepend-icon="$pantry" @click="addToPantry()" :loading="pantryLoading" link>
                    {{ $t('Pantry') }}
                </v-list-item>
                <v-list-item prepend-icon="fa-solid fa-arrow-up-from-bracket" link>
                    {{ $t('Share') }}
                    <recipe-share-dialog :recipe="props.recipe"></recipe-share-dialog>
                </v-list-item>
                <v-list-item @click.stop="duplicateRecipe()" prepend-icon="fa-regular fa-copy" :disabled="duplicateLoading">
                    {{ $t('Duplicate') }}
                    <template #append>
                        <v-progress-circular v-if="duplicateLoading" indeterminate size="small"></v-progress-circular>
                    </template>
                </v-list-item>
                <v-list-item :to="{ name: 'RecipeViewPage', params: { id: recipe.id}, query: {print: 'true', servings: props.servings} }" :active="false" target="_blank"
                             prepend-icon="fa-solid fa-print">
                    {{ $t('Print') }}
                </v-list-item>
            </v-list>
        </v-menu>
    </v-btn>

    <cooked-dialog v-model="cookedOpen" :recipe-id="recipe.id" :servings="servings" :title="recipe.name" @done="(recipe as any).lastCooked = new Date()"></cooked-dialog>
    <model-edit-dialog model="MealPlan" :itemDefaults="{recipe: recipe, servings: recipe.servings}" :close-after-create="false" :close-after-save="false"
                       v-model="mealPlanDialog"></model-edit-dialog>


</template>

<script setup lang="ts">
import {nextTick, PropType, ref} from 'vue'
import {ApiApi, Recipe, RecipeFlat, RecipeOverview} from "@/openapi";
import ModelEditDialog from "@/components/dialogs/ModelEditDialog.vue";
import RecipeShareDialog from "@/components/dialogs/RecipeShareDialog.vue";
import AddToShoppingDialog from "@/components/dialogs/AddToShoppingDialog.vue";
import {ErrorMessageType, useMessageStore} from "@/stores/MessageStore.ts";
import {useRouter} from "vue-router";
import {useFileApi} from "@/composables/useFileApi.ts";
import {useI18n} from "vue-i18n";
import {openScanPanel} from "@/composables/useScan";
import AddToBookDialog from "@/components/dialogs/AddToBookDialog.vue";
import CookedDialog from "@/components/dialogs/CookedDialog.vue";

const router = useRouter()
const {t} = useI18n()
const {updateRecipeImage} = useFileApi()

const props = defineProps({
    recipe: {type: Object as PropType<Recipe | RecipeOverview>, required: true},
    servings: {type: Number, default: undefined},
    size: {type: String, default: 'medium'},
})

const mealPlanDialog = ref(false)
const cookedOpen = ref(false)

// home: right-click on a recipe card opens this menu where the pointer is
const menu = ref(false)
const point = ref<[number, number] | undefined>(undefined)

function openAt(e: MouseEvent) {
    point.value = [e.clientX, e.clientY]
    menu.value = true
}

defineExpose({openAt})
const duplicateLoading = ref(false)
const pantryLoading = ref(false)

/**
 * create a duplicate of the recipe by pulling its current data and creating a new recipe with the same data
 */
function duplicateRecipe() {
    let api = new ApiApi()
    duplicateLoading.value = true
    api.apiRecipeRetrieve({id: props.recipe.id!}).then(originalRecipe => {

        let recipe = {...originalRecipe, ...{id: undefined, name: originalRecipe.name + `(${t('Copy')})`}}
        recipe.steps = recipe.steps.map((step) => {
            return {
                ...step,
                ...{
                    id: undefined,
                    ingredients: step.ingredients.map((ingredient) => {
                        return {...ingredient, ...{id: undefined}}
                    }),
                },
            }
        })

        if (recipe.properties != null) {
            recipe.properties = recipe.properties.map((p) => {
                return {...p, ...{id: undefined}}
            })
        }

        api.apiRecipeCreate({recipe: recipe}).then(newRecipe => {

            if (originalRecipe.image) {
                updateRecipeImage(newRecipe.id!, null, originalRecipe.image).then(r => {
                    router.push({name: 'RecipeViewPage', params: {id: newRecipe.id!}})
                }).catch(err => {
                    useMessageStore().addError(ErrorMessageType.UPDATE_ERROR, err)
                    duplicateLoading.value = false
                })
            } else {
                router.push({name: 'RecipeViewPage', params: {id: newRecipe.id!}})
            }
        }).catch(err => {
            useMessageStore().addError(ErrorMessageType.CREATE_ERROR, err)
            duplicateLoading.value = false
        })
    }).catch(err => {
        useMessageStore().addError(ErrorMessageType.FETCH_ERROR, err)
        duplicateLoading.value = false
    })
}

/**
 * create a food based on the recipe name (or re-use existing one) and open the pantry booking dialog
 */
function addToPantry() {
    // home fork: open the pantry panel on Add for a food named like the recipe (created if needed)
    const api = new ApiApi()
    if (props.recipe) {
        pantryLoading.value = true
        api.apiFoodCreate({food: {name: props.recipe.name}}).then(r => {
            openScanPanel({mode: 'lookup', foodId: r.id, tab: 'add'})
        }).catch(err => {
            useMessageStore().addError(ErrorMessageType.CREATE_ERROR, err)
        }).finally(() => {
            pantryLoading.value = false
        })
    }
}

</script>


<style scoped>

</style>