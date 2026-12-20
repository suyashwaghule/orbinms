# OrbiNMS Mobile — Complete Flutter (Dart) Clean-Slate Rebuild Plan

**Decision:** Complete switch to **Flutter (Dart) + Impeller**, removing the old Capacitor + Vanilla JS mobile codebase completely and rebuilding mobile from scratch against the **existing Flask backend & PostgreSQL/SQLite database**.
**Design Bar:** YouTube / Instagram / Google Pay / Linear / UniFi Mobile quality — zero fake telemetry, zero inline clutter, 100% WCAG 2.1 AA contrast, 48dp minimum touch targets, true 60/120fps native rendering, Android + iOS ready from one codebase.
**Execution Rule:** **One phase at a time.** Do not begin Phase N+1 until Phase N passes every item in its Exit Gate.
**Policy:** Zero emojis anywhere in UI, code, docs, logs, or commits (`AGENTS.md` Rule 1).

---

## 1. Environment & Codebase Snapshot (Verified)

| Check | Current Status | Action Required |
|---|---|---|
| Android SDK | **Installed** (`C:\Users\Suyash Waghule\AppData\Local\Android\Sdk`) | Verify build tools + licenses in Phase 0 |
| Java JDK | **Installed** (`C:\Program Files\Android\Android Studio\jbr\bin\java.exe`) | Configure `JAVA_HOME` / Flutter JDK path in Phase 0 |
| Flutter / Dart SDK | **Not installed / not in PATH** | Install Flutter stable SDK & add to `PATH` in Phase 0 |
| ADB | **Not in PATH** | Expose `%LOCALAPPDATA%\Android\Sdk\platform-tools` |
| Backend API (`/api/mobile/*`) | **Ready** (`backend/app/routes/mobile.py`, 59 KB, 23 routes) | **Keep 100%** (small optional additive endpoints in Phase 2) |
| Database (PostgreSQL prod / SQLite dev) | **Ready** (Alembic-managed) | **Keep 100%** (no rewrite needed) |
| Desktop Web Portal (`portals/network/*`) | **0 references** to old mobile JS/CSS | **Keep 100% untouched** |
| External references to old mobile files | `service-worker.js` (18 lines) + `mobile.py` (lines 537, 552) | Clean cleanly in Phase 1 |

### Exact Old Mobile Codebase to Remove (Phase 1)
- `mobile/` (entire Capacitor 7 project, `capacitor.config.json`, `scripts/`, `www/`, `android/`, `package.json`, `package-lock.json`)
- `portals/mobile/` (`index.html`)
- `assets/css/mobile/` (`tokens.css`, `base.css`, `components.css`)
- `assets/js/mobile/` (`app.js`, `capacitor-bridge.js`, `mobile-cards.js`, `pull-to-refresh.js`, `core/*`, `screens/*`)

### Must KEEP (Shared / Desktop / Backend)
- `backend/**` (only minimal additive enhancements in Phase 2)
- `portals/network/**`, `index.html`, `select-portal.html` (desktop web portals)
- `assets/images/orbinms-icon.png`, `favicon_io/**` (brand icons reused for Flutter launcher/splash)
- `assets/js/auth.js`, `assets/js/common.js`, `assets/css/tokens.css`, etc. (desktop web portal)

---

## 2. Target Flutter Architecture & Package Stack

```text
mobile_flutter/
  pubspec.yaml
  analysis_options.yaml          # Very strict lints (zero warnings policy)
  android/                       # Clean Material 3 + Android 12+ Splash + Keystore
  ios/                           # Ready for macOS build later (same Dart code)
  assets/
    branding/                    # Vector SVG logo, adaptive icon layers, monochrome notif icon
    fonts/                       # Local Inter + JetBrains Mono (zero runtime CDN fonts!)
  lib/
    main.dart
    app.dart                     # MaterialApp.router, ThemeMode, Biometric guard wrapper
    core/
      config/                    # AppConfig, build-injected version, env constants
      theme/                     # v4 Tokens: Dark, Light, AMOLED, Sunlight High-Contrast
      network/                   # Dio client, Bearer interceptor, single-flight refresh, retry, offline detector
      storage/                   # SecureStore (Keystore/Keychain) + Drift/Hive LRU cache + Action Queue
      router/                    # go_router StatefulShellRoute (5 independent stacks + deep links)
      utils/                     # Exact optical math, formatters (dBm, °C, Mbps, uptime, relative time)
      errors/                    # Typed AppFailure hierarchy + human-readable error mapper
      widgets/                   # Reusable v4 Design System components (buttons, sheets, chips, bars, empty/error)
      charts/                    # CustomPainter optical bar, gap-aware line/area, stacked bar, lollipop plot
      native/                    # Push (FCM), Biometrics, QR scanner, GPS, Haptics, WakeLock, Share, Clipboard
    features/
      auth/                      # QR activation + manual code + emergency email/password/TOTP fallback
      pulse/                     # Home Triage (incident-first, live/stale dot, pinned watch, optical card)
      network/                   # Unified Devices + OLTs + Leased Lines (dense/card views, filters, search)
      olt/                       # OLT Detail (5 tabs: Summary/ONUs/PONs/Optics/Alarms + MAC/Auto-Find sheets)
      onu/                       # Flagship ONU Detail + Live Splice Mode (3s poll, WakeLock, PON delta)
      device_detail/             # Category-specific screens (UPS, MikroTik, Router, Firewall, Wireless, Switch, Server)
      alerts/                    # Grouped Incident Engine (Mass LOS collapse, swipe-to-ack, bulk ack, downtime)
      map/                       # Clustered GIS Map (Satellite/Dark vector, fiber routes, splice closures, nearby list)
      ipam/                      # IPv4/IPv6 pools, 3-segment capacity bar, 8-col /24 heatmap, Next Free IP
      discovery/                 # Discovered nodes, jobs, scopes, interactive neighbor topology
      services/                  # External HTTP/DNS/TLS probes + latency/uptime drill-down
      notifications/             # Notification policy rules (full detail edit) + delivery logs & retry
      workbench/                 # Traps, Syslog, Maintenance (scoped!), Pollers, MIB Lookup, RW Audit
      assistant/                 # Orbi AI full-screen chat (Markdown, CLI highlight, history, voice-ready)
      settings/                  # Backend-wired push severity, biometrics, themes, diagnostics, paired devices
      search/                    # Universal search (devices, ONUs, alerts, IPAM, circuits, services) + QR trigger
  test/                          # Unit, widget, optical math, and golden screenshot tests
```

### Core Packages (Verified Stable, Offline-Friendly, Zero CDNs)
- **State & DI:** `flutter_riverpod` + `riverpod_annotation`
- **Routing:** `go_router` (`StatefulShellRoute.indexedStack` for 5 independent stacks)
- **Networking:** `dio` + custom single-flight refresh & retry interceptor
- **Models:** `freezed` + `json_serializable` (eliminates `pos.coords`-style mismatches forever!)
- **Secure Storage:** `flutter_secure_storage` (Android EncryptedSharedPreferences/Keystore + iOS Keychain)
- **Offline Cache & Queue:** `hive_ce` / `drift` (SQLite) for typed LRU cache + offline mutation queue
- **Charts & Gauges:** `fl_chart` (standard charts) + custom **`CustomPainter`** (true GPON optical bar, gap-aware optical curve with shaded threshold bands, switch faceplate, horizontal PON lollipop plot)
- **Maps:** `flutter_map` + `flutter_map_marker_cluster` + offline tile cache store
- **Native Hardware:** `firebase_messaging`, `flutter_local_notifications`, `mobile_scanner` (QR + torch), `local_auth`, `geolocator`, `wakelock_plus`, `connectivity_plus`, `share_plus`, `url_launcher`, `package_info_plus`, `device_info_plus`, `flutter_svg`
- **Typography:** Bundled local `Inter` + `JetBrains Mono` `.ttf` assets (zero Google Fonts runtime HTTP calls!)
- **Markdown:** `flutter_markdown` (Orbi AI chat)

---

## 3. Master Phase Overview (16 Focused Phases — One Phase at a Time)

| Phase | Title | Primary Outcome |
|---|---|---|
| **Phase 0** | Toolchain & Android Environment Setup | Flutter stable installed, `flutter doctor` green, JDK + Android SDK wired, baseline APK build verified |
| **Phase 1** | Clean Removal of Old Mobile Codebase | Remove Capacitor/HTML/CSS/JS mobile app cleanly; patch `service-worker.js` & `mobile.py`; verify desktop + CI green |
| **Phase 2** | Additive Backend Contract Hardening | Close the few mobile API gaps (Bearer push auth, real sparkline series, bulk ack, push severity persistence, pagination) |
| **Phase 3** | Flutter Project Scaffold & Core Infrastructure | Create `mobile_flutter/`, strict lints, `Dio` client + single-flight refresh, SecureStore, offline cache, `AppFailure`, `go_router` 5-tab shell |
| **Phase 4** | Design System v4, Tokens & Component Library | AA-verified Dark/Light/AMOLED/Sunlight themes, bundled fonts, 48dp touch primitives, cards, pills, sheets, skeletons, empty/error states |
| **Phase 5** | Native Hardware & Security Layer | AndroidManifest hardening (`allowBackup="false"`), Android 12+ Splash, FCM push channels & deep links, biometric cold+warm lock, QR+torch, GPS |
| **Phase 6** | Auth, QR Activation & Universal Search | Ultra-clean QR activation, manual code, TLS check, emergency login fallback, real device naming, logout cleanup, universal search + QR jump |
| **Phase 7** | Chart & Custom Optical Visualization Engine | Build truthful `CustomPainter` GPON meter, gap-aware Rx chart w/ threshold bands & haptic scrub, stacked severity bars, PON lollipop plot |
| **Phase 8** | Tab 1 — Pulse (Home Triage Dashboard) | Incident-first hero, Mass LOS banner, calm 4-stat strip (zero fake sparklines), attention list, optical summary, pinned watch, 24h bar chart |
| **Phase 9** | Tab 3 — Alerts Feed & Downtime Logs | Grouped Mass LOS collapse, swipe-to-ack/mute with Undo, server bulk ack, real counts, downtime SLA timeline & root-cause breakdown |
| **Phase 10** | Tab 2 — Unified Network Fleet (Devices, OLTs, Circuits) | Unified segmented fleet, card vs compact NOC density toggle, honest `—` offline, cursor infinite scroll, Leased Lines detail + SLA graph |
| **Phase 11** | Flagship OLT Detail & ONU Detail + Splice Mode | 5-tab OLT console (exact PON match, full ONU pagination), ONU Detail with **Live 3s Splice Mode**, PON avg delta, traffic/GB, Prev/Next ONU |
| **Phase 12** | Category-Specific Infrastructure Device Details | Custom heroes for **UPS/Power**, **MikroTik CCR**, **Router**, **Firewall**, **Wireless**, **Switch** (faceplate + PoE), **Server** (byte-weighted disk), biometric RW writes |
| **Phase 13** | Tab 4 — Clustered Offline-Ready GIS Fiber Map | Marker clustering, Satellite/Street/Dark vector tiles + OSM attribution, GPS accuracy dot, Nearby list, interactive fiber routes & splice closures |
| **Phase 14** | Tab 5 — Tools (IPAM, Discovery, Services, Notifications, Workbench, Orbi AI) | 8-col `/24` IPAM heatmap + Next Free IP, Discovery & neighbor topology, Service probes w/ graphs, Policy rules, scoped Maintenance, full-screen Orbi AI chat |
| **Phase 15** | Settings, Diagnostics, Accessibility, QA & Release Pipeline | Backend-wired push/quiet hours, Live Diagnostics, WCAG/TalkBack audit, golden & widget tests, Playwright/backend regression check, signed release APK/AAB + docs sync |

---

## 4. Detailed Phase Specifications & Exit Gates

---

### Phase 0 — Toolchain & Android Environment Setup
**Goal:** Get a verified, healthy Flutter build environment on this Windows machine.

**Tasks:**
1. Install latest stable **Flutter SDK** to `C:\src\flutter` (no spaces in path) and add `C:\src\flutter\bin` to User `PATH`.
2. Add `%LOCALAPPDATA%\Android\Sdk\platform-tools` to `PATH` so `adb` works.
3. Point Flutter to Android Studio's JBR JDK (`flutter config --jdk-dir="C:\Program Files\Android\Android Studio\jbr"`) and existing Android SDK.
4. Accept Android SDK licenses (`flutter doctor --android-licenses`).
5. Run `flutter doctor -v` and resolve any warnings (cmdline-tools, build-tools, NDK if needed).
6. Verify connectivity to an Android emulator or physical USB phone via `adb devices`.

**Exit Gate:**
- `flutter --version` and `dart --version` succeed.
- `flutter doctor` shows green checkmarks for **Flutter**, **Android toolchain**, and **Connected device / emulator**.

---

### Phase 1 — Clean Removal of Old Mobile Codebase
**Goal:** Completely remove the old Capacitor + Vanilla JS mobile code without breaking the desktop web portal or CI.

**Tasks:**
1. Record a safety git tag/branch (or confirm clean commit history in git) before deleting so history stays recoverable.
2. Delete old mobile directories:
   - `mobile/`
   - `portals/mobile/`
   - `assets/css/mobile/`
   - `assets/js/mobile/`
3. Update `service-worker.js`:
   - Remove the 18 precached `/assets/css/mobile/*` and `/assets/js/mobile/*` entries so desktop `cache.addAll()` succeeds cleanly.
   - Bump `CACHE_NAME`.
4. Update `backend/app/routes/mobile.py`:
   - Replace hardcoded fallback `/portals/mobile/index.html` links (lines 537 & 552) with clean APK-download / JSON availability metadata.
5. Search entire repo (`index.html`, `select-portal.html`, `portals/`, `assets/`, `.github/`) to confirm **zero dangling references** to deleted mobile paths.
6. Update `BRAIN.md`, `CHANGELOG.md`, and `DEPLOYMENT_GUIDE.md` (`AGENTS.md` Rule 2) documenting removal of Capacitor SPA and transition to Flutter.
7. Run existing verification commands:
   - Alembic migration check on clean SQLite
   - Full `pytest backend/tests -v`
   - Zero-CDN grep check from CI workflow

**Exit Gate:**
- Zero old Capacitor/mobile JS/CSS/HTML files remain in repo.
- Zero broken links in desktop web portal or `service-worker.js`.
- `pytest` and Alembic smoke test pass 100%.

---

### Phase 2 — Additive Backend Contract Hardening (Small, Focused)
**Goal:** Fix the tiny set of backend gaps that block truthful, flagship mobile UX — **without rewriting the backend or breaking existing desktop routes.**

**Tasks:**
1. **Push Auth & Severity Persistence (`mobile.py`):**
   - Ensure `/api/mobile/push/register` and `/api/mobile/push/unregister` accept `Authorization: Bearer <jwt>` cleanly (no cookie-only requirement).
   - Persist `min_severity` (`CRITICAL` / `WARNING` / `ALL`) and optional quiet hours on the registered device record.
2. **Real Alert Trend Series (`/api/mobile/analytics/home`):**
   - Return real severity-split 24h hourly buckets (`critical[]`, `warning[]`, `info[]`) and real fleet status delta if available so UI never invents sparklines.
3. **Grouped Incidents & Server Bulk Ack:**
   - Add `/api/mobile/alerts/grouped` (collapsing Mass LOS storms by `olt_id + pon_id` window).
   - Add `/api/mobile/alerts/bulk-ack` returning `{ acked_ids, failed: [{id, error}] }` atomically.
   - Ensure `/api/mobile/alerts` returns exact server-side summary counts (`critical`, `warning`, `info`, `unacked`) independent of page size.
4. **Pagination & Filtering Consistency:**
   - Add clean pagination (`page`, `per_page`) + exact `pon_id` filter to `/api/network/olts/<id>/onus`.
   - Ensure `/api/mobile/onus/<id>/summary` includes `pon_avg_rx_dbm`, `rx_class` thresholds, and `parent_olt_name`.
   - Add single-endpoint optical summary counts inside `/api/mobile/olts/<id>/overview` (eliminating multi-MB `/onus` downloads just to count 4 bands!).
5. **Write Audit Hardening:**
   - Verify SNMP RW actions accept optional `reason` note stored in `device_write_audit_logs` (`AGENTS.md` Rule 6).
6. Add pytest coverage in `backend/tests/` for every new/modified mobile endpoint.

**Exit Gate:**
- All new/updated mobile endpoints documented and covered by passing `pytest` tests.
- Zero breaking changes to desktop web portal endpoints.
- Alembic migration (if adding `min_severity`/quiet-hours columns) uses `sa.false()`/`sa.true()` for Booleans and passes fresh SQLite upgrade (`AGENTS.md` Rule 3).

---

### Phase 3 — Flutter Project Scaffold & Core Infrastructure
**Goal:** Build the rock-solid engineering spine inside `mobile_flutter/`.

**Tasks:**
1. Generate clean project: `flutter create --org online.shyamsundarwaghule --project-name orbinms_mobile --platforms android,ios mobile_flutter`.
2. Configure `analysis_options.yaml` with strict Dart lints (`strict-casts`, `strict-raw-types`, `prefer_const_constructors`, zero `print()`).
3. Configure `pubspec.yaml` with core packages, version single-source-of-truth, and local bundled font/branding assets (`Inter` Regular/Medium/SemiBold/Bold + `JetBrains Mono` Regular/Medium/Bold).
4. Build `lib/core/config/app_config.dart` (default server URL `https://orbi.shyamsundarwaghule.online`, build version via `package_info_plus`).
5. Build `lib/core/storage/`:
   - `secure_store.dart`: `flutter_secure_storage` (Keystore / Keychain) for refresh token, biometric flag, server URL. **Never plaintext SharedPreferences.**
   - `cache_store.dart`: Typed LRU cache with per-key TTL (`alerts`: 30s, `fleet`: 60s, `specs`: 1h, offline fallback labeled with exact `syncedAt` timestamp).
   - `mutation_queue.dart`: Offline queue for safe actions (`Ack`, notes) with auto-replay & conflict reporting on reconnect.
6. Build `lib/core/network/`:
   - `api_client.dart` using `Dio`: Bearer token injection, **single-flight 401 token refresh**, transient retry with exponential backoff (`502`/`503`/`504`/`429`), **never logs out on 403/500/network drop**, only on explicit `401 + reauth_required`.
   - Honest connectivity state (`online`, `slow`, `offline`, `server_error`, `captive_portal`).
   - Request correlation ID + abortable `CancelToken` scoped per view.
7. Build `lib/core/errors/app_failure.dart`: typed sealed class mapping HTTP/network/timeout/TLS/auth errors to human-readable copy + expandable technical detail.
8. Build `lib/core/router/app_router.dart`: `go_router` with `StatefulShellRoute.indexedStack` powering **5 independent navigation stacks** (`Pulse`, `Network`, `Alerts`, `Map`, `Tools`), URL deep-link parsing, scroll-preserving return, and tab re-tap pop-to-root/scroll-to-top.
9. Build `lib/core/utils/formatters.dart`: exact unit-tested formatters for `dBm`, `dB`, `°C`/`°F`, `Mbps`/`Gbps`/`Kbps`, `pps`, `GB`/`TB`, `uptime` (`45s`, `1d 2h`, `1y 12d`), `relativeTime` (handles clock skew cleanly), `pluralize()`, and MAC normalization.

**Exit Gate:**
- `flutter analyze` passes with 0 warnings/errors.
- Unit tests pass for `formatters.dart`, `api_client.dart` single-flight refresh, and `cache_store.dart` TTL/LRU eviction.
- App launches to empty 5-tab themed shell on emulator/device.

---

### Phase 4 — Design System v4, Tokens & Component Library
**Goal:** Establish the unmistakable, calm, AA-verified visual identity **before building a single feature screen**.

**Tasks:**
1. Implement `lib/core/theme/app_tokens.dart` & `app_theme.dart`:
   - 4 theme modes: **Dark (Calm Graphite, default)**, **Light (Outdoor Sunlight)**, **AMOLED (Pure Black)**, and **High-Contrast Sunlight**.
   - Unified single Orbital Violet accent (`#7039e5` CTA fill dark / `#6327cf` light, `#b79cff` dark text / `#5b21b6` light text).
   - Separate `-fill` vs `-text-on-soft` semantic pairs for `ok`, `warn`, `err`, `info` — **every pair verified >= 4.5:1 WCAG 2.1 AA**.
   - Neutral category icon tiles (Firewalls no longer look like errors!).
   - Strict 6-step type ramp (`12sp` hard floor, zero `10px` text!), `tabularFigures` on all metrics, 4pt spacing grid, 4-step radius scale (`8/12/16/24`).
   - Respect OS `MediaQuery.textScaler` cleanly up to 200% without clipping!
2. Build reusable **v4 Widgets** (`lib/core/widgets/`):
   - `AppScaffold` (collapsing large title or clean compact bar, scroll-linked divider, optional stale-data ribbon, safe-area aware).
   - `StatusCard` (one single unified card primitive! Quiet neutral when healthy; subtle semantic accent strictly when degraded/critical).
   - `StatusPill` (bordered readable badge with icon + text, never color-only).
   - `MetricStrip` (compact horizontal tabular KPI row with optional divider — zero boxed Russian dolls).
   - `ThresholdBar` (linear progress bar with exact scale ticks & threshold notch, semantic `Semantics` label).
   - `AppBottomSheet` (real spring-physics draggable sheet, grab handle, sticky header/footer, keyboard-safe, stackable!).
   - `AppSearchBar` (embedded clear button, optional QR scan icon, `enterkeyhint`, `autocorrect: false` for technical fields).
   - `AppFilterChips` (48dp touch envelope, `selected` semantic state, optional counts, edge-bleed fade mask).
   - `AppButton` (48dp minimum height, built-in loading spinner preserving width, haptic feedback, Primary / Secondary / Danger / Ghost).
   - `SkeletonShimmer` (theme-aware shimmer matching real card geometry, pauses when backgrounded).
   - `EmptyState` & `ErrorState` (consistent icon container, human explanation, contextual CTA: `Clear Filters`, `Retry`, `Go Back`, expandable technical detail).
   - `AppSnack` (semantic tone toasts positioned above bottom bar/keyboard with optional `Undo` button!).
   - `CopyableValue` (inline tap-to-copy with brief checkmark swap + haptic tick + echoed value snippet).
3. Create internal debug-only **Component Gallery screen** verifying every widget across all 4 themes and `1.0x`/`1.5x`/`2.0x` font scaling.

**Exit Gate:**
- Automated widget contrast check passes (`>= 4.5:1` for every foreground/background token pair).
- All interactive components pass `>= 48x48dp` minimum hit-target check.
- Gallery renders cleanly at `360x740`, `412x915`, `768x1024` in Dark & Light modes with zero overflow warnings.

---

### Phase 5 — Native Hardware & Security Layer
**Goal:** Wire every native Android/iOS capability cleanly from Day 1 — zero broken bridges, zero fail-open security.

**Tasks:**
1. Harden `android/app/src/main/AndroidManifest.xml`:
   - `android:allowBackup="false"`
   - `android:windowSoftInputMode="adjustResize"`
   - `android:enableOnBackInvokedCallback="true"` (Android 14+ predictive back)
   - App Links (`autoVerify="true"`) + clean `orbinms://pair` deep-link scheme
   - Branded Android monochrome notification small icon & Android 12+ SplashScreen matching v4 theme (`DayNight` aware!)
2. Build `lib/core/native/`:
   - `push_service.dart`: FCM channels (`orbi_critical`, `orbi_warning`, `orbi_recovery`, `orbi_maintenance`, `orbi_info`), rationale sheet before OS permission prompt, Bearer-authenticated register/unregister, inline notification actions (`Acknowledge`, `Open`), deep-link router queued safely across cold starts.
   - `biometric_guard.dart`: **fail-closed** `local_auth` protecting BOTH **cold start & warm resume** (honoring Immediate / 1m / 5m grace), device-PIN fallback, and **required biometric re-prompt before SNMP RW writes**.
   - `qr_scanner_sheet.dart`: `mobile_scanner` with torch toggle, framing reticle, format filtering, permission rationale + `"Open App Settings"` deep link, works for **both Activation AND Asset/ONU lookup**.
   - `gps_service.dart`: single canonical `{ lat, lng, accuracy }` model with clear permission/disabled/timeout messages.
   - `haptics.dart`: semantic `selection`, `success`, `warning`, `error`, `impact` gated by user Settings toggle.
   - `wakelock_service.dart`: used by Live Splice Mode.
3. Add **Android dynamic app shortcuts** (long-press icon: `Critical Alerts`, `Scan QR`, `OLT Fleet`, `Map`).
4. Add `FLAG_SECURE` optional toggle for app-switcher privacy.
5. Add global error boundary (`FlutterError.onError` + `PlatformDispatcher.onError`) writing sanitized ring-buffer diagnostics for Settings -> Export Debug Log.

**Exit Gate:**
- Real push notification arrives, displays cleanly, and deep-links to the exact OLT/ONU/Alert inside the app on cold and warm start.
- Biometric lock triggers cleanly on both cold start and warm resume without bypassing.
- QR scanner works in low light with torch toggle.

---

### Phase 6 — Auth, QR Activation & Universal Search
**Goal:** Frictionless 10-second onboarding and instant network-wide lookup.

**Tasks:**
1. **Activation Screen (`features/auth/`):**
   - Clean calm brand header, prominent **Scan QR Code** button (primary), subtle **"Enter code manually"** toggle expanding formatted `ORBI-XXXX-XXXX` input (cursor-preserving formatter + smart link paste parsing).
   - Collapsed **Advanced** section for `Server URL` (HTTPS-validated with live reachability/TLS check) and `Device Name` (populated cleanly via `device_info_plus` — never `"K"`!).
   - Optional **Emergency Operator Sign-In** sheet (Email + Password + TOTP 2FA).
   - Light/Dark toggle available before login + clear `"Where do I find my code?"` illustrated help sheet + app version footer.
   - **Clean Logout:** Unregisters FCM token (with timeout), clears Keystore tokens, wipes Hive/Drift caches & recent searches, returns cleanly to Activation.
2. **Universal Search (`features/search/`):**
   - Embedded search bar right in topbar + **QR scan button** inside the bar.
   - Scope chips (`All | Devices | ONUs | Alerts | IPAM | Circuits | Services`).
   - Query highlighting, recent viewed *entities* (not just typos), instant navigation quick actions (`"map"`, `"ipam"`, `"settings"`).
   - Correct alert deep-link routing (`OLT`, `Switch`, `Router`, `Server`, `ONU`, OR Alert sheet — never `#/olts/undefined`!).
   - Debounced with `CancelToken` — clearing input cancels in-flight requests cleanly.

**Exit Gate:**
- QR pairing and manual code pairing succeed end-to-end against live/local backend.
- Logout revokes push token and clears all previous-user local data.
- Universal search handles empty, 1-char, offline, error+Retry, and deep-link routing for every entity type.

---

### Phase 7 — Chart & Custom Optical Visualization Engine
**Goal:** Build truthful, crisp, sunlight-readable, 60/120fps visualizations that rival top consumer finance & telemetry apps.

**Tasks:**
1. **`GponSignalBar` (`CustomPainter`):**
   - True mathematically linear scale (`-32` to `-4 dBm`, dynamic class thresholds B+/C+/XGS-PON).
   - Exact ticks: `-27` at `17.9%`, `-24` at `28.6%`, `-20` at `42.9%`, `-8` at `85.7%`, `-5` at `96.4%`.
   - Solid distinct zone colors (no muddy brown transitions), `PON Avg` reference marker triangle, explicit `ONU Rx` vs `OLT Rx` label, full `Semantics` readout.
2. **`OpticalTrendChart` (`CustomPainter`):**
   - Focused on `Rx` + `OLT Rx` only (keeps Y-axis zoomed to real 2–8 dB drift!); `Tx` behind an optional pill toggle.
   - Shaded amber (`-24..-27`) and red (`< -27`) threshold bands.
   - **Gap-aware:** breaks line cleanly across missing/outage poll intervals and renders subtle `"No data"` window (zero fake interpolation!).
   - Monotone / linear segments (zero cubic overshoot!).
   - Vertical linear gradient area fade, interactive touch-and-drag crosshair scrubber with haptic ticks, pinned readout header showing exact timestamp + values + units.
3. **`SeverityStackedBarChart`:**
   - Stacked `Critical` / `Warning` / `Info` bars with **integer Y-axis ticks**, top-corner rounding only, peak annotation, tap-bar-to-filter support.
4. **`PonRangeLollipopChart`:**
   - Horizontal layout for readable PON names: shows `[Lowest Rx — Highest Rx]` whisker line + `Avg Rx` dot directly over shaded GPON sensitivity zones, with `Tx` neatly aligned on the right.
5. **`MetricAreaChart` (CPU / RAM / Latency / Throughput / PPS):**
   - Unit-formatted Y-axis (`%`, `ms`, `Mbps`, `pps`), optional `Min-Max` shaded envelope ribbon, fixed `0..100` toggle for `%` metrics, gap-aware `spanGaps: false`, live theme switch support.
6. **`UsageStackedBarChart` (GB Consumption):**
   - Top-rounded stacked Down/Up bars, displays ALL buckets (smooth horizontal scroll if > 14), paired with `Down | Up | Combined Total GB` summary strip and `"Partial"` indicator on active current hour/day/month.
7. **`MetricLinearBar`:**
   - Replaces misleading CPU/Temp/Latency circular mini-gauges (`48°C / 70°C max`, crisp unit text).

**Exit Gate:**
- Unit tests verify exact GPON pixel-fraction math and gap-breaking path logic.
- Golden screenshot tests pass in Dark & Light modes across sparse, dense, all-zero, single-point, and outage-gap datasets.

---

### Phase 8 — Tab 1: Pulse (Home Triage Dashboard)
**Goal:** Answer *"Is anything broken right now?"* in **under 3 seconds**, above the fold.

**Tasks:**
1. Clean minimal topbar: `Pulse` title + `Live / Stale (12m) / Offline` pill + `QR` icon + `Search` icon (no theme toggle, no redundant refresh button, no greeting fluff).
2. **Incident-First Status Hero:**
   - Calm neutral emerald card when all systems healthy (`"All 145 devices healthy — last incident resolved 6h ago"`).
   - High-contrast **Crimson/Amber Action Hero** during active outages or Mass LOS detection with direct `Acknowledge All` + `Open Affected PON/Node` CTAs.
   - Active Maintenance banner ribbon when a window is running.
3. **Single Compact 4-Stat Strip:** `Online | Offline | Degraded | Critical` (zero duplicate cards, **zero fake sparklines**!). Tapping jumps straight into filtered view.
4. **Pinned Watchlist / Favorites:** User-pinned core OLTs, BGP routers, or VIP circuits with live status & duration-down.
5. **Needs Attention Queue:** Vertical compact rows with **real duration-down (`Down 14m`)**, device category icon, alarm reason, and inline `48dp` `Ack` / swipe-to-ack.
6. **Single Optical Fleet Card:** Proportional 4-segment bar (`Optimal | Marginal | Critical | No DDM`) with `%` splits tapping straight into filtered `Critical ONUs`.
7. **24h Alert Activity:** Stacked severity bar chart (collapses neatly into a 1-line `"Quiet 24h"` badge if `0` events!).
8. Empty-fleet onboarding card (`"Run Auto-Discovery or add your first OLT"`) when `total == 0`.
9. Real pull-to-refresh holding spinner until async fetch settles (never lies `"Refreshed"` on failure!).

**Exit Gate:**
- Above-the-fold layout on `360x740` shows Status Hero + 4-stat strip + top outages without scrolling.
- Zero duplicate counts, zero fake sparklines, zero layout shifts between cache and live update.

---

### Phase 9 — Tab 3: Alerts Feed & Downtime Logs
**Goal:** Make mass fiber cuts and alert storms effortlessly triageable with one thumb.

**Tasks:**
1. **NO wasted donut or bar chart above emergencies.**
2. **Server-backed Severity Filter Strip:** `Unacked (N) | Crit (N) | Warn (N) | Info (N) | All` (real server totals, never page-1 counts!).
3. **Grouped Incident Engine:** Collapses correlated Mass LOS storms into expandable parent cards (`"OLT-02 PON 0/4 — 84 ONUs LOS · 14m ago [Ack All (84)] [Expand]"`).
4. **Native Swipe Actions (`Dismissible`):**
   - Swipe Right -> `Acknowledge` (optimistic update + **5s Undo snackbar**!).
   - Swipe Left -> `Mute 1h` / `Snooze`.
5. **Long-Press Multi-Select:** Enters selection mode cleanly, uses server bulk-ack endpoint, reports exact `{ acked, failed }` summary.
6. **Date Section Headers** (`Today`, `Yesterday`, `Dec 18`) using local/NOC configurable timezone + exact `HH:MM:SS` inside detail sheet.
7. **Rich Alert Detail Sheet:** Full device/ONU route link (works for ALL categories!), `Ack` / `Unack`, `Add Note`, `Ask Orbi`, `Copy Message`, `Share Escalation Template` (WhatsApp-ready), `Who acked & when`.
8. **Downtime Logs Screen:** Separate dedicated endpoint (ZERO silent fallback to Alerts!), date range picker (`Today | 7D | 30D`), `OPEN/ONGOING/DOWN` fixed consistently, SLA % readout, accurate MTTR, root-cause filter, tap-to-open detail sheet, CSV/Share export.

**Exit Gate:**
- Acknowledging an alert updates row optimistically with working Undo and never jumps scroll to top.
- Zero silent fallback schema mixing in Downtime Logs.

---

### Phase 10 — Tab 2: Unified Network Fleet (Devices, OLTs & Leased Lines)
**Goal:** One clean, blazing-fast hub for every monitored asset — zero duplication.

**Tasks:**
1. Unified root screen with top segmented bar: `All | OLTs | Switches | Routers | Infra | Circuits`.
2. **Sticky Search + QR Scan + Filter Sheet** (with live active-count pill and removable `×` chips synced to URL/router state).
3. **Density Toggle** (persisted!):
   - *Standard Card* (category avatar, name wrapping 2 lines, IP, site, calm status dot, key metric pair, ONU bar if OLT).
   - *Compact NOC Row* (high-density 2-line scan showing 10+ devices per screen!).
4. **Honest Metrics:** Offline/unpolled devices show **`—`** (never `0 ms` green!). Decimal rounding clean everywhere. CPU/RAM hidden when device lacks SNMP!
5. **Infinite Scroll (`ListView.builder`)** with true cursor/page deduplication, loading footer, and `"End of list"` state — smooth 60/120fps at 1,000+ devices!
6. **Swipe Quick Actions:** Copy IP, Poll Now, Pin to Pulse.
7. **OLT Sub-View:** Built-in fleet summary (`OLTs | Total ONUs | Online | LOS`), sort by `Most Offline / Worst Avg Rx / Alerts / Name`, `GPON/EPON/XGS-PON` filter.
8. **Leased Lines Detail Screen (New!):** Full drill-down with Latency & Packet Loss timeline, SLA % meter, provider support dialer (`tel:` intent), A/B-end sites, Ping Circuit button with live result!

**Exit Gate:**
- 500+ simulated devices scroll at silky 60fps with zero jank.
- Filters survive navigating into a device and pressing Back.

---

### Phase 11 — Flagship OLT Detail & ONU Detail + Live Splice Mode
**Goal:** Deliver the single best mobile FTTH/GPON troubleshooting experience on the market.

**Tasks:**
1. **OLT Detail (`features/olt/`):**
   - Collapsing compact header (`Name`, `Status`, `CPU/RAM/Temp` threshold bars — zero bogus circles!, `Active Alarms` inline alert banner if > 0, `Poll` button w/ spinner & cooldown).
   - **5 Clean Tabs** (`Alarms` always visible, zero off-screen hiding!): `Summary | ONUs | PONs | Optics | Alarms` (with `MACs` & `Auto-Find` accessible directly via action pills inside `Summary`/`ONUs`).
   - **Summary:** Single segmented ONU state bar, single server-counted Optical Health bar, PON Health compact heat-grid, Top 5 Weakest ONUs, Uplinks (tappable!), Per-PON Performance w/ PON dropdown & gap-aware chart.
   - **ONUs:** Full backend pagination (**no 60-item cap!**), **exact PON match** (fixes `0/1` matching `0/10`!), active filter `×` chips, numeric VLAN sort, high-power overload + low-Rx warnings, offline reason badge (`LOS` vs `Dying Gasp`), QR serial search.
   - **PONs:** Sort by LOS / Lowest Rx / Temp; split capacity (`48 / 128`); tap to filter exact PON.
   - **Optics:** Horizontal `PonRangeLollipopChart` + SFP DDM alarm flags & vendor thresholds.
   - **MACs & Auto-Find:** Copy affordance, normalized MAC search (`:`/`-`/`.`), Auto-Find Rx reading + clear provisioning handoff.
2. **ONU Detail + Live Splice Mode (`features/onu/`):**
   - Hero clearly labeled **`ONU Rx`** vs **`OLT Rx`**, calibrated `GponSignalBar`, **delta vs PON avg** (`"-7.2 dB below PON avg"`), `Last Down Reason` (`Dying Gasp` vs `LOS`).
   - **Live Splice Mode Toggle:** Huge full-screen sunlight-readable live Rx readout (high contrast, Wake Lock enabled, auto-polls every 3s, audio/haptic tick on signal improvement!).
   - Focused `OpticalTrendChart` (`Rx` + `OLT Rx`, `+ Tx` toggle, `Drift dB/24h`), optional `Laser Health` chart w/ limits, independent `Traffic` & `Data Usage GB` charts (separate `CancelToken`s!).
   - **LAN / UNI Port status**, **Downtime Timeline** (exact timestamps, real scale), **Identity & Service** (uncollapsed key info), **Customer Call / WhatsApp Escalation Template**, **Prev/Next ONU on PON** stepper, **Ask Orbi**.

**Exit Gate:**
- Field tech can locate a degraded ONU, compare against PON average, enter Splice Mode, step to neighboring ONU on the same PON, and share a formatted WhatsApp ticket in < 20 seconds one-handed.

---

### Phase 12 — Category-Specific Infrastructure Device Details
**Goal:** Kill the one-size-fits-all device detail screen forever.

**Tasks:**
1. Route driven by **`device.device_category`** (never brittle URL parsing!).
2. Specialized hero templates:
   - **UPS / Power:** Battery %, Runtime countdown, Input/Output Voltage, Load %, Grid/Battery badge, Frequency, Temp.
   - **MikroTik CCR / Router:** BGP/OSPF peers, PPPoE sessions, Voltage/Temp, CPU/RAM, Route count.
   - **Firewall:** VPN tunnels, Active sessions, HA state, CPU/RAM, Threat/Drop counters.
   - **Wireless AP / PTP:** Connected clients, RSSI/SNR/CCQ, Channel/Freq, Capacity.
   - **Switch:** **Interactive 24/48-port physical faceplate grid**, PoE total Watts budget (`142W / 370W`), VLAN member sheet, Cycle PoE / Set Admin UP/DOWN.
   - **Server:** Load Avg (1m/5m/15m), **byte-weighted** Storage total bar, Volume rows (`Used/Total/FS`), SMART Drives w/ thermal coloring, Services/Daemons.
3. **Protected SNMP RW Flow:** Requires **biometric verification** + impact warning (`"Carries 180 Mbps live traffic"`) + optional **Change Reason** note persisted to `device_write_audit_logs` (`AGENTS.md` Rule 6).
4. **Ports Tab:** Port Alias/Description, Admin vs Oper state distinction, `1G/10G` formatting, Errors vs Discards split, Utilization %, tap-to-inspect sheet + port trend.
5. **Alarms & Logs Tabs:** Inline `Ack`, exact timestamps, handles `OPEN`/`ONGOING`/`DOWN` consistently, filterable RW Audit tab with full value diff sheet.

**Exit Gate:**
- Opening any category via `/devices/:id` OR search OR alert renders its true specialized hero and tabs.
- Every SNMP SET write enforces role + biometric + audit log reason.

---

### Phase 13 — Tab 4: Clustered Offline-Ready GIS Fiber Map
**Goal:** A genuinely usable outdoor field-tech fiber map with zero z-index or GPS bugs.

**Tasks:**
1. `flutter_map` + `flutter_map_marker_cluster` — smooth clustering of dense POP nodes.
2. **Real Basemap Switcher:** Street, **Satellite** (essential for pole/route tracing!), and genuine **Dark Vector** (no ugly CSS invert hack!). Proper **OSM ODbL attribution** restored.
3. **Offline Tile Caching:** Pre-cache active work area tiles for zero-signal rural fiber work.
4. **Category-Shaped SVG Pins** (48dp tap area!) with subtle fault halo on `OFFLINE` POPs + legend chip.
5. **GPS Locator:** Single reused technician marker + accuracy radius circle + spinner while locking + **Nearby Devices (sorted by km)** toggleable list drawer!
6. **Interactive Fiber Routes & Splice Closures:** Tappable cables & junctions opening rich sheets (cable ID, cores, length, splitter ratio, outage highlighting).
7. **Status/Category Filters + Fit All + Pin Search** (zooms & opens pin sheet cleanly) + Native `geo:` Turn-by-Turn directions with pin label + Copy coordinates.
8. Map state (`center`, `zoom`, active layers) preserved when visiting a device and pressing Back!

**Exit Gate:**
- Zero overlapping untappable markers; bottom sheets always float cleanly above map layers; GPS works accurately on real Android hardware.

---

### Phase 14 — Tab 5: Tools Suite (IPAM, Discovery, Services, Notifications, Workbench, Orbi AI)
**Goal:** Replace every rough stub and read-only dead end with crisp, cohesive tools.

**Tasks:**
1. **Tools Hub:** Profile mini-card at top, live search bar, semantic icon tiles, live status counts (`"2 down"`, `"1 failed"`), RBAC badges, quick version footer.
2. **IPAM & Subnets:** 3-segment bar (`Used | Reserved | Free`), IPv4/IPv6 safe, **`Find Next Free IP`** 1-tap CTA, **8-column `/24` compact heatmap** with colorblind-safe legend, gateway/broadcast locks, full pagination (no silent truncation!), Allocate/Reserve/Release/Ping actions.
3. **Auto-Discovery:** Eliminated duplicate API fetches; full pagination/search; `Adopt to Monitoring` for admins; Job progress + Run Scan; Scope auth toggle; **Visual Neighbor Hierarchy / Hop-by-Hop Explorer** with `local_port <-> remote_port` labels and link state.
4. **External Services:** Drill-down screen with latency/uptime graph, HTTP code, TLS `"Expired"` handling, probe-type filters, honest error state (no silent schema swap!).
5. **Notifications & Policy:** Confirmation sheet before `Test Alert`! Full rule detail sheet (thresholds, targets, quiet hours, escalation), delivery channel health strip, delivery logs with failure reasons + status pill (`SENT` green!) + Retry button.
6. **Ops Workbench:** Clean searchable hub (separates live feeds from MIB dictionary):
   - Traps (honest daemon-disabled banner + varbinds sheet)
   - Syslog (severity pills replacing wasted bar chart, timestamps, live-tail toggle, copy line)
   - Maintenance (**explicit scope picker**, start date/time picker, presets `15m..4h`, RBAC-gated, human readable times, Extend/End Now)
   - Pollers (CPU, RAM, queue depth, cycle time, workers)
   - MIB Lookup (vendor filter, description/syntax/enum, copy icon, clears cleanly)
   - RW Audit (device name, filters, exact clock time, diff sheet)
7. **Orbi AI Assistant (Full-Screen, No Bottom Nav):**
   - Native keyboard-safe flex layout (`resizeToAvoidBottomInset: true`).
   - Persistent local conversation history + `Confirm` before Clear Chat.
   - Real Markdown renderer (`JetBrains Mono` CLI blocks, bold/italic/lists/tables) + `"Verify before running on live gear"` pill.
   - Animated thinking dots, Cancel button, Copy/Share/Feedback, sticky quick prompts, context-aware entry from any Device/ONU/Alert!

**Exit Gate:**
- Every Tool screen supports empty, error+Retry, search clear, pull-to-refresh, RBAC gating, and zero truncated hidden data.

---

### Phase 15 — Settings, Diagnostics, Accessibility, QA & Release Pipeline
**Goal:** Ship a verified, Play-Store/enterprise-grade APK with zero regressions.

**Tasks:**
1. **Settings & Account:**
   - Backend-synced **Push Severity** (`Critical | Warning+ | All`) + **Quiet Hours**.
   - Hardware-verified **Biometric Lock** + Auto-Lock timing (greyed out when Lock OFF) + optional `FLAG_SECURE`.
   - Theme picker (`Dark | Light | AMOLED | Sunlight | System`), **Compact Density**, **Haptics toggle**, **Data Saver mode**, **Temp Unit (°C/°F)**, **Timezone (Local/NOC/UTC)**.
   - **Live Diagnostics Panel:** API latency, Last Sync, FCM registration status, Notification permission status, Cache size (MB) + confirmed Clear Cache, **Export Debug Log**.
   - **Paired Devices:** app version/model/IP/last-active, **Revoke All Others**, safe error handling.
   - **In-App Update Checker:** proper semver diff, release notes, HTTPS-only validated APK download with SHA-256 note.
   - Single build-injected version string (`package_info_plus`).
2. **Full Accessibility Audit:**
   - Android **TalkBack** walkthrough of all 5 tabs + Activation + Splice Mode.
   - `200%` OS Font Scale walkthrough (zero clipped text/overflows).
   - Colorblind simulation check (Deuteranopia / Protanopia).
3. **Automated Quality Gates:**
   - `flutter analyze` (0 issues)
   - `flutter test` (unit + widget + optical math + golden tests across Dark/Light)
   - Add Flutter analyze/test job to `.github/workflows/ci.yml`
   - Zero-emoji check script across `mobile_flutter/`
4. **Release Build & Deployment:**
   - Configure release signing keystore (never committed to git!).
   - Build split-per-ABI APKs + AAB (`flutter build apk --release --split-per-abi`).
   - Upload signed APK to server download path served by `/api/mobile/download`.
   - Update `BRAIN.md`, `CHANGELOG.md`, and `DEPLOYMENT_GUIDE.md` (`AGENTS.md` Rule 2).

**Exit Gate:**
- Signed release APK installed and smoke-tested on a physical Android phone outdoors in sunlight AND on weak mobile data.
- `flutter analyze`, `flutter test`, `pytest backend/tests -v`, and zero-emoji check all pass 100%.

---

## 5. How We Proceed (One Phase at a Time)

When you say **"Start Phase 0"**, we execute **only Phase 0**, verify every item in its Exit Gate, report results concisely, and wait for your confirmation before touching Phase 1. Every phase ends clean, tested, and reviewable—no half-finished giant diffs.
