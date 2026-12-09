# Button audit — Soft Peach website refresh

Scope is the Flask website (`templates.py`, `app.py`, guide SVGs). `mobile/` and `ios/` were not changed.

Shared rules applied on every page that loads `_FONT` or `_NAVBAR_CSS` (the screens in the table below):

- One `:root` token block (`peach-design-tokens`): background `#f8f5f2`, surface white, text `#1f2430`, primary `#bf4a69` (hover `#a33d59`, pressed `#8e3450`, white label), decoration `#d9748f` for logo and ornaments only.
- The separate page palettes (Pick, hire onboarding, employee file, CS Hub, API keys, Warehouse Control) no longer set their own colors. Theme swatches (Taupe, Sage, Slate) still override `--primary`; Slate’s button fill was darkened from `#c2607d` to `#9a3d5c` so white text stays at or above 4.5:1.
- Self-hosted Inter (400/500/600/700, `font-display: swap`) replaces the Google Fonts DM Sans link. `fonts.googleapis.com` and `fonts.gstatic.com` are gone from the CSP.
- Hit area at least 44×44 CSS px. Pick and Pack (`html.floor`) are at least 56×56. Adjacent buttons get at least 8px (`button + button` margin).
- Visible `:focus-visible` ring, `:active` press, and `prefers-reduced-motion` cuts animation.
- Inline `font-size` below 12px was raised to 12px. Tables and the page use tabular numbers.
- Status chips (`.st`, `.status-pill`, `.role`) draw an icon before their text label. The CS Hub risk dot, which was color alone, is now the words OK / Watch / High risk.
- Success `#0d6e3f`, warning `#8a4b08`, and danger `#b42318` are the text colors (each clears 4.5:1 on white and on its tint). Destructive controls use the danger fill and sit apart from the primary button.

## Counts

| | |
|---|---|
| Screens in the table | 78 routes, plus the pack screen at `/` for a signed-in worker |
| Icon-only controls given a visible verb | 21 (Menu, Home, Edit, Rename, Delete, Remove, Clear, Skip, Refresh, Photo, Pause, Translate, and the quantity steppers) |
| Unlabeled `<button>` / `.btn` after the change | 0 (enforced by `tests/test_design_standards.py`) |
| Destructive actions that already asked to confirm | left as they were (document delete, task delete, announcement delete, show delete, key revoke, return actions, role delete, channel remove) |
| Destructive actions given a confirm in this pass | 4: remove a sticker mapping, remove a pay tier, remove a package, remove a box |
| Primary action moved | Pick already pins “done” to the bottom. Shipments (TikTok Orders), Inventory (New product), Team (Add user), Returns (Save return, with Discard on the left), and CS Hub (New ticket / Create) now sit in a sticky `.primary-bar`, bottom-right on a wide iPad. |
| Dark mode | Pick only, and only when the iPad has no saved choice and the system asks for dark. Pack was left on the light floor. |

## Left on purpose

- **One primary at the bottom of every admin view.** The main list screens (shipments, inventory, team, returns, CS Hub) now keep that one primary in `.primary-bar`. Login and the remaining admin forms still keep theirs in the card. Pick is the floor screen that already docks its primary action on the bottom edge. Putting a return back on the shelf stays the shelf scan, not a second Restock button.
- **Pack dark mode.** Pack colors are still many hardcoded light values. `prefers-color-scheme` there would invert the shell and leave cards unreadable. The existing Pick light/dark toggle is the low-risk path, and it now follows the system the first time.
- **Tenant `brand_color`.** It still tints `--decor` (the logo mark). It no longer replaces `--primary`, so a light pink cannot become button text or a button fill.
- **Platform chips.** TikTok and Whatnot keep their own yellow and purple. Those name the marketplace, not the app theme.
- **Theme switcher.** Classic is Soft Peach. Taupe, Sage, and Slate remain optional and set a `--primary` that still clears 4.5:1 with white text.

## Per screen

“Fixed” means the shared tokens, Inter, 44px targets (56px on Pick and Pack), focus/press/motion, and the type-size floor. “Left” is only the items in the section above.

| Route | Template | What changed |
|---|---|---|
| `/` (worker) | Pack `WORKER_HTML` | Fixed. 56px targets. Dark mode left. |
| `/login` | `LOGIN_HTML` | Fixed. Single primary stays in the card. |
| `/badge-login` | `BADGE_LOGIN_HTML` | Fixed. |
| `/home` | `HOME_HTML` | Fixed. |
| `/now` | `NOW_HTML` | New work queue. Read-only cards. |
| `/dashboard` | redirect 301 | Search Recordings now opens `/admin/videos`. |
| `/admin/inventory` | `INVENTORY_HTML` | Fixed. Products table uses tabular numbers. |
| `/pick` | `PICK_HTML` | Fixed. 56px. Done bar already at the bottom. System dark mode when no saved theme. |
| `/admin/returns` | `RETURNS_HTML` | Fixed. Receive action stays under the form. |
| `/admin/cs` | `CS_HUB_HTML` | Fixed. Private `:root` removed. Risk dot is now icon + text. Refresh is labeled. |
| `/admin/api-keys` | `API_KEYS_HTML` | Fixed. Private `:root` removed. Revoke already confirms. |
| `/admin/control` | `CONTROL_HTML` | Fixed. Private `:root` removed. Hold stays danger-colored. Refresh is labeled. |
| `/users` | `USERS_HTML` | Fixed. Edit name is a labeled button. |
| `/analytics` | `ANALYTICS_HTML` | Fixed. |
| `/me` | `ME_HTML` | Fixed. |
| `/leaderboard` | `LEADERBOARD_HTML` | Fixed. |
| `/documents` | `DOCUMENTS_HTML` | Fixed. Delete already confirms; trash control now says Delete. |
| `/onboarding` | `ONBOARDING_HTML` | Fixed. Delete task already confirms and now says Delete. |
| `/announcements` | `ANNOUNCEMENTS_HTML` | Fixed. Delete already confirms. |
| `/admin/track` | `TRACK_HTML` | Fixed. |
| `/customers` | `CUSTOMERS_HTML` | Fixed. Clear search is labeled. |
| `/admin/issues` | `ISSUES_HTML` | Fixed. |
| `/admin/shows` | `SHOWS_HTML` | Fixed. Rename and Delete are labeled. Delete already confirms. |
| `/admin/show` | `SHOW_HEALTH_HTML` | Fixed. |
| `/admin/permissions` | `PERMISSIONS_HTML` | Fixed. |
| `/admin/access` | `ACCESS_HTML` | Fixed. |
| `/admin/product-cleanup` | `PRODUCT_CLEANUP_HTML` | Fixed. |
| `/admin/preshow` | `PRESHOW_HTML` | Fixed. Removing a sticker mapping now confirms. Photo button says Photo. |
| `/admin/purchasing` | `PURCHASING_HTML` | Fixed. |
| `/admin/stocktake` | `STOCKTAKE_HTML` | Fixed. |
| `/admin/profit` | `PROFIT_HTML` | Fixed. |
| `/admin/hosts` | `HOSTS_HTML` | Fixed. Removing a pay tier now confirms. |
| `/admin/packer-analytics` | `PACKER_HTML` | Fixed. |
| `/admin/picker-analytics` | redirect 301 | Picker analytics opens Warehouse Analytics. `/api/picker-analytics` stays. |
| `/operations` | redirect 301 | Operations hub now opens `/now`. |
| `/admin/settings` | `SETTINGS_HTML` | Fixed. Removing a package now confirms. |
| `/admin/equipment` | `EQUIPMENT_HTML` | Fixed. |
| `/admin/live` | `LIVE_HTML` | Fixed. |
| `/admin/match-live` | redirect 301 | Live Match now opens `/admin/live`. `/api/live/match` stays. |
| `/admin/match-log` | `MATCH_LOG_HTML` | Fixed. |
| `/admin/geo-analytics` | `GEO_HTML` | Fixed. |
| `/admin/repeat-customers` | `REPEAT_HTML` | Fixed. |
| `/admin/shipments` | `SHIPMENTS_ADMIN_HTML` | Fixed. |
| `/admin/sku-lookup` | `SKU_LOOKUP_HTML` | Fixed. |
| `/admin/reprint` | `REPRINT_HTML` | Fixed. |
| `/admin/hires` | `HIRES_ADMIN_HTML` | Fixed. |
| `/admin/hires/<id>` | `HIRE_DETAIL_HTML` | Fixed. |
| `/hire/<token>` | `HIRE_ONBOARDING_HTML` | Fixed. Stays light-only so a dark phone cannot wash out the signature. |
| `/admin/cleanup` | `CLEANUP_HTML` | Fixed. |
| `/admin/audit` | `AUDIT_HTML` | Fixed. |
| `/admin/roster` | `ROSTER_HTML` | Fixed. Channel remove already confirms. Row remove says Remove. |
| `/my-schedule` | `MYSCHEDULE_HTML` | Fixed. |
| `/my-availability` | `MYAVAIL_HTML` | Fixed. |
| `/users/badges` | `USERS_BADGES_HTML` | Fixed. |
| `/billing` | `BILLING_HTML` | Fixed. |
| `/demo` | `DEMO_HTML` | Fixed. |
| `/apply` | `APPLY_HTML` | Fixed. |
| `/admin/organizations` | `ORGANIZATIONS_HTML` | Fixed. |
| `/support` | `SUPPORT_HTML` | Fixed. |
| `/admin/support` | `PLATFORM_SUPPORT_HTML` | Fixed. |
| `/guides` | `GUIDES_HTML` | Fixed. |
| `/admin/guides` | `GUIDES_ADMIN_HTML` | Fixed. |
| `/giveaway` | `GIVEAWAY_DASH_HTML` | Fixed. Quantity steppers say Remove one / Add one. |
| `/giveaway/<id>` | `GIVEAWAY_DETAIL_HTML` | Fixed. |
| `/setup` | `SETUP_HTML` | Fixed. |
| `/shipping-status` | `SHIPPING_STATUS_HTML` | Fixed. |
| `/admin/inbound` | `INBOUND_HTML` | Fixed. Removing a box now confirms. |
| `/scanit` | `SCANIT_HTML` | Fixed. |
| `/admin/combine` | `COMBINE_HTML` | Fixed. |
| `/welcome` | `WELCOME_HTML` | Fixed. |
| `/admin/videos` | `VIDEOS_HTML` | Fixed. |
| `/admin/data-check` | `DATACHECK_HTML` | Fixed. |
| Guide illustrations | `guide_content.py` | Indigo fills became `#bf4a69`. Not a button surface. |
