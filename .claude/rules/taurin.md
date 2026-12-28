---
paths:
  - "taurin/**"
---

* Use `LogicalSize` (not `PhysicalSize`) when calling `window.setSize()` with DOM measurements (`offsetWidth`, `offsetHeight`)
* Set `minWidth` and `minHeight` in `tauri.conf.json` as safety net for dynamic window sizing
* Position an overlay window (an `alwaysOnTop` window other than `main`) through `crate::commands::overlay::show`, adding it to `OVERLAYS` in `src-tauri/src/commands/overlay.rs`, never through `set_position` and `show()` in the command that shows it - `show` restores the dragged position and otherwise computes the default inside `monitor.work_area()`, and Reset Window Positions reaches only the windows listed in `OVERLAYS`
* Start an overlay's drag through the function that `useOverlayDrag` in `src/hooks/useOverlayDrag.ts` returns, never through `getCurrentWindow().startDragging()` in the page - the hook saves only a move that follows a drag it started, so the position of any other drag is lost
* Make a page of the `main` window draggable by spreading the handlers `useWindowDrag` in `src/hooks/useWindowDrag.ts` returns on each container whose blank area should drag, never with `data-tauri-drag-region` - on Linux the attribute also maximizes the window on a double click despite `"maximizable": false`, because tao's `is_maximizable` always returns `true` there
* Add every window the application itself shows and positions (declared `"visible": false` in `tauri.conf.json` and reached through `get_webview_window`) to `tauri_plugin_window_state::Builder::with_denylist` in `src-tauri/src/main.rs` - the plugin's default `StateFlags` cover position, size and visibility, so a window left out of the list is moved to wherever it last sat and then given `show()` and `set_focus()` at startup
* Show dialogs through `@tauri-apps/plugin-dialog` (`message`, `confirm`), never the webview's own `alert()` or `confirm()` - wry does not connect WebKitGTK's `script-dialog` signal, so a webview dialog is a GTK modal outside Tauri's control, parented to the window holding the webview and grabbing input until it is dismissed; one opened over a hidden window left the application unreachable until Openbox offered to force-quit it
* Keep a window that hid itself for a command hidden until every dialog reporting that command's result has closed - return the text to `executeItem` in `src/pages/Index.tsx` from an entry, `await` the `message` before `show()` in a caller outside it (`handleCheckForUpdates` in `src/pages/Settings.tsx`), calling `hide()` again right before that `message` since `hot_key_handler` in `src-tauri/src/handlers.rs` toggles the window regardless of a running command, and in a command that opens a `tauri_plugin_dialog` dialog itself, await a `tokio::sync::oneshot` fed from the `show` callback before returning (`update` in `src-tauri/src/commands/auto_update.rs`) - `MessageDialogBuilder::show` returns without waiting for the dialog to close, and the dialog gets a parent only through `.parent()` and no keep-above (rfd's gtk3 backend on Linux), so an `alwaysOnTop` launcher restored while it is open stacks over it
* Cancel a running command through a paired `cancel_*` command backed by `Cancellation` in `src-tauri/src/main.rs`, never through the `AbortController` handed to `invoke` - that signal reaches no Rust code (tauri-apps/tauri#8351), so aborting it detaches the JS promise while the command runs to completion
* Fail a `#[tauri::command]` with `ipc::CommandError`, whether the signature spells it or `#[ipc::estringify]` rewrites it in, reporting a cancellation as its `Cancelled` variant and reading it back through `isCancelled` and `describeCommandError` in `src/ipc/error.ts` - the variant is what lets a caller drop a cancellation without showing it, which a bare string error leaves to matching on the message text
* Declare a type crossing the IPC boundary in `src-tauri/crates/ipc/` under `#[ipc_macro::export("{file}.gen.ts")]` and import its TypeScript counterpart from the generated `src/ipc/types/{file}.gen.ts`, never hand-writing that counterpart - the attribute expands to an `inventory::submit!` that only registers from inside the `ipc` crate, and `build.rs` is what turns the registration into the file
* Leave `#[ipc::estringify]` off a command that reports `Cancelled` and spell `Result<T, ipc::CommandError>` in its signature instead - the macro wraps the body in `ipc::estringify`, whose error type is `Box<dyn std::error::Error + Send + Sync + 'static>`, so `Cancelled` is unreachable from inside while an `Err("cancelled".into())` written there still compiles and reaches the caller as `Failed`
* Carry the cancel signal as the `tokio::sync::watch` generation `Cancellation` holds, never a `tokio::sync::Notify` - `notify_one()` stores a permit when no task is waiting, and both the Ctrl+C branch of `handleKeyDown` in `src/pages/Index.tsx` and a Stop pressed in `src/pages/Translation.tsx` after the Rust side already exited send a stop with nothing running, so the permit cancels whichever run starts next
* Release a global shortcut through `crate::handlers::unregister_shortcut` in `src-tauri/src/handlers.rs`, never `app.global_shortcut().unregister(...)` directly - global-hotkey's X11 backend leaves `XUngrabKey` unflushed until a later request waits on a reply, so a direct call returns `Ok` while the key stays grabbed by taurin and never reaches the focused application
* Add the permission a plugin call needs to the capability file under `src-tauri/capabilities/` that lists the calling window - the files are split per window and a capability listing no window matches none, so a call from a window whose file omits the permission is denied at runtime with nothing failing at build time
* Place desktop-only native dependencies under `[target."cfg(not(any(target_os = \"android\", target_os = \"ios\")))".dependencies]` in `Cargo.toml`, except a crate that touches only one operating system's API, which goes where `.claude/rules/cargo.md` puts it
* Use `Feature#Setting` naming convention for store keys (e.g., `"Voice Input#Shortcut"`, `"Realtime Translation#Language"`)
* Switch the filename on `cfg!(debug_assertions)` (`*.dev.*` in debug) for every state or runtime file `taurin` writes to a shared per-user directory (passing `crate::commands::settings::SETTINGS_FILE_NAME` to every `store_builder` call instead of a literal, and `BRIDGE_ENDPOINT_FILE_NAME` in `src-tauri/src/native_messaging.rs`) - `tauri.conf.json` gives debug and release builds one `identifier` and both share directories such as the app data directory and `XDG_RUNTIME_DIR`, so a fixed filename compiles and behaves in release while `tauri dev` reads and overwrites the installed application's file
* Gate host-wide registrations and self-modifying startup actions (autostart in `src-tauri/src/commands/settings.rs`, Chrome Native Messaging host registration and auto-update in `src-tauri/src/main.rs`) behind `!cfg!(debug_assertions)` - `tauri.conf.json` gives debug and release builds one `productName` and `identifier` so both share the OS registration name and `tauri dev` runs `target/debug/taurin`, which would otherwise overwrite the installed release's registration or let the updater replace the debug binary
* Resolve the Linux executable through `app_handle.env().appimage` before falling back to `std::env::current_exe()` whenever persisting a path to the binary or modifying it on disk (`src-tauri/src/native_messaging.rs`, `src-tauri/src/commands/auto_update.rs`) - Linux releases run as an AppImage where `std::env::current_exe()` points inside the temporary FUSE mount under `/tmp` that vanishes on exit while `app_handle.env().appimage` is `None` in `tauri dev`, so `current_exe()` alone passes development testing and breaks in the installed build
* Filter transcription output only with language-independent character-class guards, never with phrase lists or length heuristics
* Hide a frontend entry that invokes a command `generate_handler!` registers only under `#[cfg(feature = "cuda")]` unless `get_settings` returns that feature's `handler_command` (`setting` on `LineItem` in `src/pages/Index.tsx`, the `voiceInputShortcut === null` branch in `src/pages/Settings.tsx`) - `invoke` names the command as a string, so a build without the feature compiles the page and the call fails only when the entry is used
* Take and explicitly shut down any `AppState` field with exit cleanup inside the `tauri::RunEvent::Exit` branch of `app.run(...)` in `src-tauri/src/main.rs` (wrapping it in `Option<T>` and calling `blocking_lock()` + `take()` + explicit teardown like `bridge.shutdown()` for `Arc`-backed handles) - `tauri::App::run` terminates the process via `std::process::exit` without dropping managed state, and merely setting an `Option<Arc<_>>` to `None` still skips `Drop` whenever another clone is alive, so a `Drop`-only cleanup compiles and passes unit tests while silently skipping cleanup when the application exits

## Window Sizing

| Size Type | Input Unit | Use Case |
|-----------|------------|----------|
| `LogicalSize` | CSS pixels | DOM measurements (`offsetWidth`, `offsetHeight`) |
| `PhysicalSize` | Device pixels | Screen/display APIs |

DOM APIs return CSS pixels (logical), which match `LogicalSize`.
Using `PhysicalSize` with DOM measurements causes incorrect sizing on high-DPI displays.

## Platform-Conditional Dependencies

| Dependency Type | Location in Cargo.toml |
|-----------------|------------------------|
| Cross-platform (tauri, serde, tokio) | `[dependencies]` |
| Desktop-only native (global-shortcut, autostart, updater, window-state) | `[target."cfg(not(any(target_os = \"android\", target_os = \"ios\")))".dependencies]` |

Desktop-only dependencies that use native system APIs (audio capture, keyboard simulation, global shortcuts) fail to compile for Android/iOS targets.
Always gate them with the target configuration.

## Settings Store

| Key Format | Example | Purpose |
|------------|---------|---------|
| `Feature#Setting` | `"Voice Input#Model"` | Feature-scoped setting |
| `Setting` | `"Auto Start"` | Top-level setting |

Match keys across every `store_builder` caller under `src-tauri/src/`, not only `setup()`, `get_settings()` and `handle_*()` - a command that reads a setting straight from the store spells the key itself, and a mismatch there compiles and runs while the setting silently stops reaching it.
Read existing keys from all of those callers rather than `src-tauri/src/commands/settings.rs` alone, since a key that only persists state never appears in `get_settings()`.

## Transcription Filtering

| Stage | Filter |
|-------|--------|
| Before transcription | Peak RMS across fixed-length windows |
| During transcription | whisper's built-in `no_speech_thold` / `logprob_thold` gate |
| After transcription | Language-independent character-class guard |

whisper's built-in gate is an AND of `no_speech_prob` and `avg_logprobs`, so re-deriving its decision downstream only removes the confident segments the gate deliberately kept; confident hallucinations pass it and must be accepted.

Do not enable `suppress_nst`: it masks `「」`, `『』`, `:`, `/` and `@`, breaking dictated quotes, times and URLs.
That also gives up its `♪`-class suppression, so mixed output such as `♪ text ♪` still passes the output-stage guard.
