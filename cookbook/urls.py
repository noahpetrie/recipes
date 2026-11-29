from pydoc import locate

from django.urls import include, path
from django.views.generic import TemplateView
from drf_spectacular.views import SpectacularAPIView
from rest_framework import routers

from cookbook.version_info import TANDOOR_VERSION
from recipes.settings import PLUGINS
from .views import api, telegram, views, import_export, home_pantry, home_clip, home_cook, home_groceries, home_restock, home_origins, home_equipment, home_cooked, home_portions, home_voice


# extend DRF default router class to allow including additional routers
class DefaultRouter(routers.DefaultRouter):

    def extend(self, r):
        self.registry.extend(r.registry)


router = DefaultRouter()
router.register(r'automation', api.AutomationViewSet)
router.register(r'bookmarklet-import', api.BookmarkletImportViewSet)
router.register(r'cook-log', api.CookLogViewSet)
router.register(r'custom-filter', api.CustomFilterViewSet)
router.register(r'food', api.FoodViewSet)
router.register(r'food-inherit-field', api.FoodInheritFieldViewSet)
router.register(r'import-log', api.ImportLogViewSet)
router.register(r'export-log', api.ExportLogViewSet)
router.register(r'group', api.GroupViewSet)
router.register(r'ingredient', api.IngredientViewSet)
router.register(r'invite-link', api.InviteLinkViewSet)
router.register(r'household', api.HouseholdViewSet)
router.register(r'keyword', api.KeywordViewSet)
router.register(r'meal-plan', api.MealPlanViewSet)
router.register(r'auto-plan', api.AutoPlanViewSet, basename='auto-plan')
router.register(r'meal-type', api.MealTypeViewSet)
router.register(r'recipe', api.RecipeViewSet)
router.register(r'recipe-book', api.RecipeBookViewSet)
router.register(r'recipe-book-entry', api.RecipeBookEntryViewSet)
router.register(r'unit-conversion', api.UnitConversionViewSet)
router.register(r'property-type', api.PropertyTypeViewSet)  # NOTE: if regenerating the legacy API these need renamed to food-property
router.register(r'property', api.PropertyViewSet)
router.register(r'shopping-list', api.ShoppingListViewSet)
router.register(r'shopping-list-entry', api.ShoppingListEntryViewSet)
router.register(r'shopping-list-recipe', api.ShoppingListRecipeViewSet)
router.register(r'space', api.SpaceViewSet)
router.register(r'step', api.StepViewSet)
router.register(r'storage', api.StorageViewSet)
router.register(r'inventory-location', api.InventoryLocationViewSet)
router.register(r'inventory-entry', api.InventoryEntryViewSet)
router.register(r'inventory-log', api.InventoryLogViewSet)
router.register(r'connector-config', api.ConnectorConfigViewSet)
router.register(r'supermarket', api.SupermarketViewSet)
router.register(r'supermarket-category', api.SupermarketCategoryViewSet)
router.register(r'supermarket-category-relation', api.SupermarketCategoryRelationViewSet)
router.register(r'sync', api.SyncViewSet)
router.register(r'sync-log', api.SyncLogViewSet)
router.register(r'recipe-import', api.RecipeImportViewSet)
router.register(r'unit', api.UnitViewSet)
router.register(r'user-file', api.UserFileViewSet)
router.register(r'user', api.UserViewSet)
router.register(r'user-preference', api.UserPreferenceViewSet)
router.register(r'search-fields', api.SearchFieldsViewSet)
router.register(r'search-preference', api.SearchPreferenceViewSet)
router.register(r'user-space', api.UserSpaceViewSet)
router.register(r'view-log', api.ViewLogViewSet)
router.register(r'access-token', api.AccessTokenViewSet)
router.register(r'ai-provider', api.AiProviderViewSet)
router.register(r'ai-log', api.AiLogViewSet)

router.register(r'localization', api.LocalizationViewSet, basename='localization')
router.register(r'server-settings', api.ServerSettingsViewSet, basename='server-settings')
router.register(r'ingredient-parser', api.IngredientParserView, basename='ingredient-parser')

for p in PLUGINS:
    if c := locate(f'{p["module"]}.urls.{p["api_router_name"]}'):
        try:
            router.extend(c)
        except AttributeError:
            pass

urlpatterns = [

    path('setup/', views.setup, name='view_setup'),
    path('no-group/', views.no_groups, name='view_no_group'),

    path('invite/<slug:token>', views.invite_link, name='view_invite'),
    path('invite/<slug:token>/', views.invite_link, name='view_invite'),

    path('system/', views.system, name='view_system'),
    path('plugin/update/', views.plugin_update, name='view_plugin_update'),

    path('abuse/<slug:token>', views.report_share_abuse, name='view_report_share_abuse'),

    path('export-file/<int:pk>/', import_export.export_file, name='view_export_file'),
    # for internal use only
    path('view-recipe-pdf/<int:pk>/', views.recipe_pdf_viewer, name='view_recipe_pdf'),

    # Tandoor v1 redirects
    path('view/recipe/<int:pk>', views.redirect_recipe_view, name='redirect_recipe_view'),
    path('view/recipe/<int:pk>/<slug:share>', views.redirect_recipe_share_view, name='redirect_recipe_share_view'),

    path('api/import/', api.AppImportView.as_view(), name='view_import'),
    path('api/export/', api.AppExportView.as_view(), name='api_export'),
    path('api/get_external_file_link/<int:pk>/', api.get_external_file_link, name='api_get_external_file_link'),
    path('api/get_recipe_file/<int:pk>/', api.get_recipe_file, name='api_get_recipe_file'),
    path('api/sync_all/', api.sync_all, name='api_sync'),
    path('api/recipe-from-source/', api.RecipeUrlImportView.as_view(), name='api_recipe_from_source'),
    path('api/ai-import/', api.AiImportView.as_view(), name='api_ai_import'),
    path('api/ai-step-sort/', api.AiStepSortView.as_view(), name='api_ai_step_sort'),
    path('api/import-open-data/', api.ImportOpenData.as_view(), name='api_import_open_data'),
    #path('api/ingredient-from-string/', api.ingredient_from_string, name='api_ingredient_from_string'),
    path('api/fdc-search/', api.FdcSearchView.as_view(), name='api_fdc_search'),
    path('api/barcode-lookup/', api.barcode_lookup, name='api_barcode_lookup'),  # home fork
    # home fork: "Add to Kitchen" browser extension (cookbook/views/home_clip.py)
    path('api/home/extension-token/', home_clip.extension_token, name='api_home_extension_token'),
    path('api/home/clip/', home_clip.clip, name='api_home_clip'),
    # home fork: "Ready to Cook" (cookbook/views/home_cook.py)
    path('api/home/cookable/', home_cook.cookable, name='api_home_cookable'),
    path('api/home/staples/', home_cook.staples, name='api_home_staples'),
    path('api/home/kitchen/', home_cook.kitchen_state, name='api_home_kitchen'),
    path('api/home/shop-plan/', home_cook.shop_plan, name='api_home_shop_plan'),
    # home fork: "Add groceries" (cookbook/views/home_groceries.py)
    path('api/home/groceries/', home_groceries.groceries, name='api_home_groceries'),
    path('api/home/groceries/match/', home_groceries.match, name='api_home_groceries_match'),
    path('api/home/groceries/receipt/', home_groceries.receipt, name='api_home_groceries_receipt'),
    path('api/home/groceries/review/', home_groceries.review, name='api_home_groceries_review'),
    path('api/home/food-image/', home_groceries.food_image, name='api_home_food_image'),
    # home fork: "Cooked it" takes what was used out of the pantry; expiring feeds the morning notification
    path('api/home/cooked/preview/', home_cooked.preview, name='api_home_cooked_preview'),
    path('api/home/cooked/', home_cooked.cooked, name='api_home_cooked'),
    path('api/home/expiring/', home_cooked.expiring, name='api_home_expiring'),
    path('api/home/split/', home_portions.split, name='api_home_split'),
    path('api/home/leftovers/', home_portions.leftovers, name='api_home_leftovers'),
    path('api/home/portions/', home_portions.portions, name='api_home_portions'),
    path('api/home/voice/session/', home_voice.session, name='api_home_voice_session'),
    path('api/home/voice/tool/', home_voice.tool, name='api_home_voice_tool'),
    # home fork: restock suggestions, store links, "I have it" (cookbook/views/home_restock.py)
    path('api/home/restock/', home_restock.restock, name='api_home_restock'),
    path('api/home/store-links/', home_restock.store_links, name='api_home_store_links'),
    path('api/home/have/', home_restock.have, name='api_home_have'),
    # home fork: recipe origins for the food map (cookbook/views/home_origins.py)
    path('api/home/origins/', home_origins.origins, name='api_home_origins'),
    # home fork: kitchen equipment (cookbook/views/home_equipment.py)
    path('api/home/equipment/', home_equipment.equipment, name='api_home_equipment'),
    path('api/home/equipment/<int:pk>/', home_equipment.equipment_detail, name='api_home_equipment_detail'),
    path('api/home/equipment/recipe/<int:pk>/', home_equipment.recipe_equipment, name='api_home_recipe_equipment'),
    # home fork: pantry stock layer (cookbook/views/home_pantry.py)
    path('api/pantry/lookup/', home_pantry.lookup, name='api_pantry_lookup'),
    path('api/pantry/stock/', home_pantry.stock, name='api_pantry_stock'),
    path('api/pantry/link-barcode/', home_pantry.link_barcode, name='api_pantry_link_barcode'),
    path('api/pantry/group/', home_pantry.group_product, name='api_pantry_group'),
    path('api/pantry/catalog/', home_pantry.catalog, name='api_pantry_catalog'),
    path('api/pantry/suggest/', home_pantry.suggest, name='api_pantry_suggest'),
    path('api/pantry/merge/', home_pantry.merge_food, name='api_pantry_merge'),
    path('api/pantry/adjust/', home_pantry.adjust, name='api_pantry_adjust'),
    path('api/pantry/activity/', home_pantry.activity, name='api_pantry_activity'),
    path('api/pantry/counts/', home_pantry.counts, name='api_pantry_counts'),
    path('api/pantry/counts/<int:pk>/', home_pantry.count_detail, name='api_pantry_count'),
    path('api/pantry/counts/<int:pk>/line/', home_pantry.count_line, name='api_pantry_count_line'),
    path('api/pantry/counts/<int:pk>/apply/', home_pantry.count_apply, name='api_pantry_count_apply'),
    path('api/pantry/counts/<int:pk>/finish/', home_pantry.count_finish, name='api_pantry_count_finish'),
    path('api/share-link/<int:pk>', api.share_link, name='api_share_link'),
    path('api/reset-food-inheritance/', api.reset_food_inheritance, name='api_reset_food_inheritance'),
    path('api/switch-active-space/<int:space_id>/', api.switch_active_space, name='api_switch_active_space'),
    path('api/download-file/<int:file_id>/', api.download_file, name='api_download_file'),
    path('telegram/setup/<int:pk>', telegram.setup_bot, name='telegram_setup'),
    path('telegram/remove/<int:pk>', telegram.remove_bot, name='telegram_remove'),
    path('telegram/hook/<slug:token>/', telegram.hook, name='telegram_hook'),
    path('docs/markdown/', views.markdown_info, name='docs_markdown'),
    path('docs/search/', views.search_info, name='docs_search'),
    path('docs/api/', views.Redoc.as_view(url_name='openapi-schema'), name='docs_api'),
    path('docs/swagger/', views.Swagger.as_view(url_name='openapi-schema'), name='docs_swagger'),
    path('openapi/', SpectacularAPIView.as_view(api_version=TANDOOR_VERSION), name='openapi-schema'),
    path('api/', include((router.urls, 'api'))),
    path('api-auth/', include('rest_framework.urls', namespace='rest_framework')),

    path('offline/', views.offline, name='view_offline'),
    path('service-worker.js', views.service_worker, name='service_worker'),
    path('manifest.json', views.web_manifest, name='web_manifest'),

]

# catchall view for new frontend
urlpatterns += [
    path('', views.index, name='index'),
    path('<path:resource>', views.index, name='tandoor_frontend'),
]
