# noahpetrie/recipes: home fork of Tandoor

This fork runs the household Tandoor at https://tandoor.madiba.ca. It is the upstream
release plus a few small commits on the `home` branch. Source for this modified version is
public here, as the AGPL requires.

## What's different from upstream

- **Cmd+K / Cmd+S on macOS.** Global search opens with Cmd+K (Ctrl+K still works) and the
  hint chip shows ⌘K on Apple devices; Cmd+S saves in model editors.
- **Modernized look.** System font (SF Pro on Apple), sentence-case buttons and tabs,
  hairline borders instead of heavy shadows, softer corners, a clean surface app bar
  (only when the nav colour is still the stock `#ddbf86`), pill-shaped navigation and
  keyword chips, a command-palette style search dialog, a deeper terracotta accent that
  passes WCAG AA, refined dark palette, and a light wordmark logo for dark mode.

- **Simpler meal plan dialog.** One column (recipe or title, then date, then details),
  readable date label with arrows and a calendar, day/servings steppers, meal type
  preselected, note behind "Add note", narrower dialog; editors get Cancel and solid
  Create/Save.
- **Pages.** Lighter sidebar; page headers as titles (Database, lists, Pantry, Books);
  icon-chip tiles; outlined form fields; rounded tables; rebuilt Books page with a
  working filter and empty state; pill Settings navigation; "Today / Tomorrow" meal
  plan strip on the home page.
- **Cooking view.** Numbered steps with a round done-check, larger instruction text,
  ingredient notes inline, ticked ingredients struck through, one-line provenance;
  cleaner editor header, calendar (today pill) and shopping list.

- **Books: cookbooks and collections.** A book is either a printed **Cookbook** (author and
  cover photo, shown as a shelf of covers) or a **Collection** of your own recipes (shown as
  albums with a collage of their photos). Adds `kind`, `author` and `cover` to RecipeBook
  (migration `0243_home_recipebook_kind_author_cover`) and a `PUT /api/recipe-book/{id}/cover/`
  action. **On upstream updates:** if upstream adds its own 0243, add a merge migration.
  Opening a book shows its recipes as a grid of recipe cards (BookViewPage.vue); upstream's
  two-up pager with each recipe's ingredient table (BookEntryCard.vue) is no longer used.
- **Right-click menus.** Recipe cards and planned meals on the home page open their menu at
  the pointer (Shift+right-click keeps the browser's). New "Add to book" dialog; planned meals
  get Open recipe / Edit / shopping / book / Remove from plan.
- **Plan a meal.** Pick a recipe from photos of the most recent ones; "No recipe?" reveals
  the title field; Cancel discards without the leave-page prompt.
- **shadcn/ui-style controls.** Compact 40px outlined fields with a focus ring, segmented
  tabs, flat buttons, 6px badges, sentence-case labels, shadcn-style menus. Warm palette kept.

- **White label ("Kitchen").** A space's `app_name` (now in the space API and Space Settings
  → App name) replaces "Tandoor" in the toolbar (space icon + name), browser tab titles
  ("Books · Kitchen") and the sign-in page; icons come from the space's logo fields.
- **Account details** live in the account menu, not the top of the sidebar.
- **Meal plan calendar.** Right-click menu on entries, wrapped names, items clear of the
  day number, shadcn-style toolbar (Today, ‹ ›, date button with picker); compact date
  pickers app-wide; quieter dialog header/footer and secondary buttons.

- **Pantry scanning** (cookbook/views/home_pantry.py, PantryScanPanel.vue, StockCountPage.vue).
  A scan *finds* things; stock changes only through an explicit Add / Count / Use / Move / Edit,
  each previewed, logged (who, reason) and undoable. Retail barcodes live on Food (`barcodes`,
  `product_info`; looked up on Open Food Facts → UPCitemDB); pantry label codes identify one
  batch. Modes: Look up (default), Restock (optional quick add), Stock count (draft counts,
  review page, per-line apply with conflict checks; uncounted ≠ zero). Writes take a request id
  (idempotent) and absolute counts an expected value (409 on stale). Handheld scanners work
  anywhere (HardwareScanner.vue); camera via barcode-detector. Migrations 0244–0245.
  Barcodes match with leading zeros ignored (`barcode_q`, home.15): a camera reads UPC-A
  876131001243 as EAN-13 0876131001243.
  The panel is a side drawer (full screen on phones): product overview (on hand, per location,
  earliest expiry) → Add stock / Set quantity / Use / remove / View batches screens; zero stock
  offers Add to shopping; unknown barcodes offer Create product prefilled from the lookup; item
  labels open that one item (Item label mode forces label lookups). A scan arriving during an
  unsaved edit asks to discard or waits ("Finish this first"); a retail barcode scanned into a
  panel field is taken as a scan and the field restored. Scanner status pill in the Pantry header.
- **Voice in the scan panel** (2.7.8-home.14; `cookbook/views/home_voice.py`, `components/inputs/ScanVoice.vue`). The mic
  button next to the camera: scan, then talk ("expires December 13", "two in the fridge", "split it into four bags and
  freeze them", "undo that"). The browser talks to OpenAI's Realtime API (`gpt-realtime-2.1`, voice marin, semantic VAD,
  gpt-transcribe) over WebRTC with a 10-minute client secret from `POST /api/home/voice/session/`; the API key
  (`OPENAI_API_KEY`, home-site docker/.env) never leaves the server. The model's tool calls (add_stock, update_item,
  use_stock, set_amount, move_stock, split_and_freeze, undo_last) run in `POST /api/home/voice/tool/` as the signed-in
  user through the pantry's own bookings and apply right away; each shows in the strip with an Undo. Kitchen sends the
  item on screen (food, batches, places) as a system message whenever the scan changes. OpenAI receives the audio,
  transcript and that item context. The mic stops when the panel closes or after 3 quiet minutes.
  Override with HOME_VOICE_MODEL / HOME_VOICE_VOICE / HOME_VOICE_TRANSCRIBE.
- **Packaging, Split & freeze, leftovers** (2.7.8-home.13; `cookbook/views/home_portions.py`, SplitFreezeDialog.vue,
  LeftoversDialog.vue). Pantry batches have `package`, `portion` and `packed_on` (migration 0251): "5 bags, 468 g each,
  vacuum-sealed bag, packed Nov 29". *Split & freeze* (a batch's actions, pantry page and scan panel;
  `POST /api/home/split/`, `preview` to try) packs part or all of a batch into N packages, shared out evenly when it's
  weighed, in the freezer with a frozen best-before (vacuum sealing ~doubles it); the rest stays put. Undo = the pantry
  undo on both log ids. *Leftovers* (pantry header button, and a step in Cooked it; `POST /api/home/leftovers/`) go in as
  "Leftover <dish>" in servings with the dish's picture, ignore_shopping, fridge 4 days / freezer 3 months. Split and
  leftover add logs are noted "split from" / "leftovers" so Buy again doesn't count them as purchases. Cooked it
  converts a recipe's need into whole packages of a packed batch (900 g → 2 bags of 468 g). Scanning starts at the
  product's usual place (`food_json.usual_place`: where it was last put, else its kind, frozen → Freezer).
- **Receipt import + To check** (2.7.8-home.2; `cookbook/helper/home_receipt.py`, `home_groceries.receipt/review`,
  GroceriesPage.vue tabs *Upload a receipt* and *To check*). Upload a receipt PDF (pypdf; Costco's text PDF runs
  item number, name and price together: `2066220CH CHICKEN 16.99 N`); Costco lines and instant savings
  (`402586 / 55503 5.00-`) are parsed, each item number is looked up on its **public product page**
  `costco.ca/p/-/x/<no>`, then `costcobusinesscentre.ca/p/-/x/<no>` (ld+json name/image; the page must contain the
  number), cached 60 days (misses 1 day). No private search API. Foods are suggested from the product name
  (receipt shorthand expanded: CHKN, GR, 4CHE, MLNS…; "in olive oil" tails ignored; one-word foods must be the
  main noun). Confirmed item numbers are remembered in `Food.product_info.costco_items` (+ `costco[no]` name/url/image),
  so repeat purchases skip the lookup. Not-found taxable lines with no food match are skipped (non-food).
  Saved items are their own batches with note "Costco <date>" and `InventoryEntry.review` ('date', 'amount';
  migration 0250); the To check tab sets amount/unit/place/best-before (quick chips + "Usually …" from
  home_aisles) and clears the flag. Writes go through the pantry's own bookings (count/edit/move logged).
- **Cookbooks from Homebox** (`manage.py sync_homebox_cookbooks`, run every 5 min by launchd in
  home-site): Homebox books tagged "Cookbook" (auto-tagged once from Open Library subjects)
  appear on the Books shelf with cover, author and description.

- **"Add to Kitchen" Chrome extension** (`browser-extension/`, see its README). Saves the recipe
  on the current tab via `POST /api/home/clip/` (cookbook/views/home_clip.py): ChefSteps recipes
  from the page data — members-only ones through ChefSteps' own loader with the browser's
  sign-in — with step photos, °F/°C, equipment, tips and video link; other sites through the
  normal scraper. Access key from `GET /api/home/extension-token/` (session login). Step photos
  shown at card size.

- **Groceries in, shopping out** (home.13):
  - *Add groceries* (`/pantry/groceries`, `cookbook/views/home_groceries.py`): tick what you
    bought or paste a receipt / order email (`POST /api/home/groceries/match/`); each item gets a
    place (Pantry/Fridge/Freezer) and expiry from `cookbook/helper/home_aisles.py`, and the whole
    shop is booked through the pantry's own add (logged, undoable).
  - Staples: one-tap setup on /cook (suggested staples preselected; `POST /api/home/staples/`
    takes `foods: [ids]`).
  - Shopping leaves out staples *and* foods in the pantry: `shopping_helper.get_recipe_ingredients`
    (meal plan auto-add, Shop for the week) and the Add to shopping dialog (`GET /api/home/kitchen/`).
    *Shop for the week* on the meal plan (`POST /api/home/shop-plan/`).
  - Aisles: `manage.py home_shop_setup` removes open data's sample supermarkets, adds one
    "Grocery store" in store-walk order and fills missing food aisles; new foods get one
    automatically (`fill_new_food`). The shopping list picks the store when there is only one.
  - Start page: Use it up / Ready to cook / Almost ready rows (`HomeKitchenRows.vue`); the
    repeating recipe rows only appear in bigger libraries. Times read "7 h 30 min"
    (`utils/home_format.ts`), nutrition is rounded.

- **Simpler screens** (home.16–17):
  - Pantry: one-line rows that load 40 more as you scroll (no pagination), full width.
  - Sidebar: Home, Meal Plan, Ready to Cook (`/cook`, was "What can I make"), Shopping, Pantry,
    Books. Search is the top bar's ⌘K, Import is in the + menu, Database and Settings are in the
    account menu; no version footer. The ☰ button left of the logo collapses it to icons
    (`localStorage` `home-sidebar-rail`). Phones get Pantry in the bottom bar.
  - Meal plan: Auto-Planner, view options and the calendar feed in the calendar toolbar
    (`MealPlanCalendarHeader.vue`) instead of the sidebar.
  - Shopping: page title with items left, labelled Select/Undo, 44px rows with an amount column
    and an empty circle to tick off, light aisle labels.

- **Equipment** (home.30; `cookbook/helper/home_equipment.py`, `cookbook/views/home_equipment.py`,
  `EquipmentPage.vue`, `RecipeEquipmentCard.vue`, migration `0247_home_equipment`). Like Mealie's "tools":
  - `Equipment` (a general kind such as *Stand mixer*, or a product filed under one) and `RecipeEquipment`
    (recipe, equipment, optional, size note). Kinds come from `CATALOG`; basic cookware and supplies start owned.
  - A need is met by the piece, anything under it, another product of the same kind (ChefSteps' Smart Oven
    Air Fryer Pro → your Smart Oven Air), or a kind that does the job (stand mixer covers hand mixer).
  - Each recipe is read once (`Recipe.equipment_checked`): a ChefSteps/website "Equipment" step (website
    imports add one from schema.org `tool`) becomes the list and the step is removed; otherwise the step text
    is scanned ("a blender or food processor" → both optional).
  - `sync_homebox_cookbooks` also brings every Homebox item in the Kitchen location over as owned equipment
    (unknown kinds come over hidden); items that leave the Kitchen stop counting. Homebox decides "owned" for those.
  - Recipe page card (✓ / don't have, "I have this", edit list), `/equipment` page (Recipes need / You have / All),
    Ready to Cook and the start-page rows count missing equipment like missing ingredients.
  - API: `GET/POST /api/home/equipment/`, `PATCH/DELETE /api/home/equipment/<id>/`,
    `GET/PUT /api/home/equipment/recipe/<id>/`; `cookable` returns `equipment_missing`.

- **UI audit pass** (2.7.2-home.2, 2026-11-09). Every screen checked at desktop and at iPhone Duo sizes
  (closed 375 px, open 530 px portrait, 1150×530 landscape):
  - Global (`vuetify.ts`, `home-theme.css` "Round 5"): date inputs and checkboxes use the compact 40 px
    defaults; card actions are a right-aligned flex row instead of a float; hints leave room for the next
    floating label; alerts are hairline cards with body-coloured text; tabs scroll with arrows; `create`/`save`
    are the primary terracotta (no more green); small buttons are all 32 px; steppers show step numbers.
  - Dialog header (`VClosableCardTitle.vue`): icon in a tinted chip, aligned with the content; `.home-form`
    (16 px rhythm, fields share a row ≥480 px) and `.home-segmented` (segmented toggle) for dialogs and pages.
  - Rebuilt: Auto-Planner (preselects the only meal type, this week from today), recipe "Log a cook" form,
    shopping item dialog (one row of quiet actions), pantry product dialog (one main action + menu), book
    header (cover, author, back link), Help (no fixed 70vh box), 404, household, inventory booking, API tokens
    (masked), space usage tiles (no bar when unlimited), language help button, nav colour behind a swatch.
  - Phones: Settings has a section picker instead of the 12-item list; Shopping toolbar wraps and "Due to
    restock" starts folded (also on short landscape screens); Ready to Cook uses compact rows; Add groceries
    folds aisles and pins "Add to pantry" above the bottom bar; meal plan toolbar wraps under the date range;
    pantry scan modes share one "Scan" menu; list pages drop the selection column; tables scroll sideways.
  - Home is a house icon (sidebar, bottom bar, ⌘K); ⌘K lists the sidebar pages first.

Almost all of the styling lives in `vue3/src/home-theme.css` and the palette/defaults in
`vue3/src/vuetify.ts`, so upstream merges rarely conflict.

## Updating to a new upstream release

2.7.2 (2026-11-08) was brought in with a merge instead of a rebase (`git merge 2.7.2` on top of `home`):
one round of conflicts instead of one per home commit. Notes from that update:
- Upstream 2.7.2 changed `CookLog.servings` to a DecimalField without a migration; `0249_home_cooklog_decimal_servings`
  adds it. If upstream later ships its own, fake-apply one of them.
- `0248_home_merge_2_7` joins upstream's 0243 with the home 0243–0247 chain.
- TypeScript 7 breaks `vue-tsc`; type-check with `npm i --no-save typescript@5.9` first.
- Sign-in is now the Vue page `/account/login/`; the signed-out bar shows the space's name/icon from the server's `<title>`/favicon.

```bash
git fetch upstream --tags
git rebase --onto <new-tag> <old-tag> home      # replay the home commits
cd vue3 && npm ci && npm run build && cd ..
docker build -t home/tandoor:<new-tag>-noah1 .
```

Then back up the database, change the image tag in
`~/Developer/home-site/docker/compose.yml`, and `docker compose up -d tandoor`.
