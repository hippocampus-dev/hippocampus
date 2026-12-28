use tauri::{Emitter, Manager};
use tauri_plugin_store::StoreExt;

const MARGIN: f64 = 16.0;

enum Anchor {
    TopLeft,
    TopRight,
    BottomCenter,
    Cursor,
}

const OVERLAYS: [(&str, &str, Anchor); 4] = [
    ("tmux-monitor", "tmux Monitor#Position", Anchor::TopRight),
    ("spotify", "Spotify#Position", Anchor::TopLeft),
    (
        "translation-overlay",
        "Realtime Translation#Position",
        Anchor::BottomCenter,
    ),
    ("voice-indicator", "Voice Input#Position", Anchor::Cursor),
];

#[tauri::command]
#[ipc::estringify]
pub async fn save_overlay_position(
    app_handle: tauri::AppHandle,
    webview_window: tauri::WebviewWindow,
    position: tauri::PhysicalPosition<i32>,
) -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
    let Some((_, key, _)) = OVERLAYS
        .iter()
        .find(|(label, _, _)| *label == webview_window.label())
    else {
        return Err(format!("{} is not an overlay", webview_window.label()).into());
    };

    let store = app_handle
        .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
        .build();
    store.set(*key, serde_json::to_value(position)?);
    store.save()?;

    Ok(())
}

#[tauri::command]
#[ipc::estringify]
pub async fn reset_overlay_positions(
    app_handle: tauri::AppHandle,
) -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
    let store = app_handle
        .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
        .build();
    for (_, key, _) in &OVERLAYS {
        store.delete(*key);
    }
    store.save()?;

    for (label, _, _) in &OVERLAYS {
        place(&app_handle, label);
    }

    Ok(())
}

pub fn show<R>(app: &tauri::AppHandle<R>, label: &str)
where
    R: tauri::Runtime,
{
    let Some(overlay) = app.get_webview_window(label) else {
        return;
    };
    let position = position(app, &overlay);
    let _ = app.emit_to(label, "overlay-placed", ());

    if let Some(position) = position {
        let _ = overlay.set_position(position);
    }
    let _ = overlay.show();
    // Mapping skips a position equal to the last mapped one, even after the page moved the window (gtk_window_move_resize): https://github.com/GNOME/gtk/blob/gtk-3-24/gtk/gtkwindow.c
    if let Some(position) = position {
        let _ = overlay.set_position(position);
    }
}

pub fn place<R>(app: &tauri::AppHandle<R>, label: &str)
where
    R: tauri::Runtime,
{
    let Some(overlay) = app.get_webview_window(label) else {
        return;
    };
    let position = position(app, &overlay);
    let _ = app.emit_to(label, "overlay-placed", ());

    if let Some(position) = position {
        let _ = overlay.set_position(position);
    }
}

fn position<R>(
    app: &tauri::AppHandle<R>,
    overlay: &tauri::WebviewWindow<R>,
) -> Option<tauri::PhysicalPosition<i32>>
where
    R: tauri::Runtime,
{
    let (label, key, anchor) = OVERLAYS
        .iter()
        .find(|(label, _, _)| *label == overlay.label())?;

    let store = app
        .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
        .build();
    if let Some(position) = store
        .get(*key)
        .and_then(|v| serde_json::from_value::<tauri::PhysicalPosition<i32>>(v).ok())
    {
        return Some(position);
    }

    let cursor = overlay.cursor_position().unwrap_or_default();
    let monitor = match anchor {
        // monitor_from_point takes logical pixels on Linux and physical pixels on Windows: https://github.com/tauri-apps/tao/blob/tao-v0.35.3/src/platform_impl/linux/monitor.rs
        Anchor::Cursor => overlay
            .available_monitors()
            .unwrap_or_default()
            .into_iter()
            .find(|monitor| {
                let x = cursor.x - monitor.position().x as f64;
                let y = cursor.y - monitor.position().y as f64;
                (0.0..monitor.size().width as f64).contains(&x)
                    && (0.0..monitor.size().height as f64).contains(&y)
            }),
        _ => overlay.current_monitor().ok().flatten(),
    }
    .or_else(|| overlay.primary_monitor().ok().flatten());

    // tao seeds outer_size() with the window's origin until GTK first configures it on screen: https://github.com/tauri-apps/tao/blob/tao-v0.32.8/src/platform_impl/linux/window.rs
    let size = app
        .config()
        .app
        .windows
        .iter()
        .find(|window| window.label == *label)
        .map(|window| (window.max_width.unwrap_or(window.width), window.height));

    let (monitor, (width, height)) = (monitor?, size?);
    let scale = monitor.scale_factor();
    let work_area = monitor.work_area();
    let origin = work_area.position.to_logical::<f64>(scale);
    let area = work_area.size.to_logical::<f64>(scale);

    let position = match anchor {
        Anchor::TopLeft => tauri::LogicalPosition::new(origin.x + MARGIN, origin.y + MARGIN),
        Anchor::TopRight => {
            tauri::LogicalPosition::new(origin.x + area.width - width - MARGIN, origin.y + MARGIN)
        }
        Anchor::BottomCenter => tauri::LogicalPosition::new(
            origin.x + (area.width - width) / 2.0,
            origin.y + area.height - height - MARGIN,
        ),
        Anchor::Cursor => {
            let cursor = cursor.to_logical::<f64>(scale);
            let bottom = origin.y + area.height - height - MARGIN;
            let below = cursor.y + 32.0;

            tauri::LogicalPosition::new(
                cursor
                    .x
                    .min(origin.x + area.width - width - MARGIN)
                    .max(origin.x + MARGIN),
                if below > bottom {
                    bottom.min(cursor.y - height - 8.0)
                } else {
                    below
                }
                .max(origin.y + MARGIN),
            )
        }
    };
    // tao converts a logical position with the scale of the monitor the window is still on: https://github.com/tauri-apps/tao/blob/tao-v0.35.3/src/platform_impl/windows/window.rs
    Some(position.to_physical(scale))
}
