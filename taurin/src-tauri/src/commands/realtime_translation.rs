use tauri::{Emitter, Manager};
use tauri_plugin_store::StoreExt;

const OPENAI_REALTIME_API_SAMPLING_RATE: u32 = 24000;
const OPENAI_REALTIME_API_CHANNELS: u8 = 1;
const OPENAI_REALTIME_API_MODEL: &str = "gpt-realtime-translate";
const OPENAI_REALTIME_API_TRANSCRIPTION_MODEL: &str = "gpt-realtime-whisper";
// https://developers.openai.com/api/reference/resources/realtime/translation-client-events
const OPENAI_REALTIME_API_CHUNK_DURATION: std::time::Duration =
    std::time::Duration::from_millis(200);
const OPENAI_DECISIONS_API_MODEL: &str = "gpt-6-luna";
const OPENAI_CHAT_API_MODEL: &str = "gpt-6-luna";
const ANNOTATION_PROBABILITY_THRESHOLD: f64 = 0.4;
const SILENCE_RMS_THRESHOLD: f64 = 0.003;
// gpt-realtime-translate is priced by audio duration, so a run left on keeps billing through silence: https://developers.openai.com/api/docs/models/gpt-realtime-translate
const SILENCE_TIMEOUT: std::time::Duration = std::time::Duration::from_secs(3 * 60);
const RECONNECT_DELAY: std::time::Duration = std::time::Duration::from_secs(1);
const RECONNECT_MIN_UPTIME: std::time::Duration = std::time::Duration::from_secs(10);
const RECONNECT_DEADLINE: std::time::Duration = std::time::Duration::from_secs(60);

// get_value serializes challenges through the mutex of the Client it is called on, so concurrent annotations share one sign-in
static BAKERY_CLIENT: std::sync::LazyLock<bakery::Client> =
    std::sync::LazyLock::new(|| bakery::Client::new(crate::commands::BAKERY_URL, 0));

#[tauri::command]
pub async fn start_realtime_translation(
    app_handle: tauri::AppHandle,
    state: tauri::State<'_, tokio::sync::Mutex<crate::AppState>>,
) -> Result<(), ipc::CommandError> {
    let mut state = state.lock().await;
    if state
        .realtime_translation
        .volume_toggle
        .load(std::sync::atomic::Ordering::Relaxed)
    {
        return Err("already running".to_string().into());
    }
    // A task from a previous run can outlive its stop, so give this run its own flag rather than resetting the shared one
    state.realtime_translation.volume_toggle =
        std::sync::Arc::new(std::sync::atomic::AtomicBool::new(true));

    let (tx, rx) = tokio::sync::mpsc::channel::<Vec<u8>>(10);

    let _ = app_handle.emit("realtime-translation-started", ());
    let _ = app_handle.emit_to(
        "translation-overlay",
        "realtime-translation-font-size",
        internal::font_size(&app_handle),
    );
    apply_overlay_visibility(&app_handle, internal::overlay_enabled(&app_handle));

    let cancelled = state.realtime_translation.cancellation.begin();
    let cloned_language = state.realtime_translation.language.clone();
    let cloned_volume_toggle = std::sync::Arc::clone(&state.realtime_translation.volume_toggle);
    tokio::spawn(async move {
        if let Err(e) =
            internal::openai_realtime(cancelled, rx, cloned_language, app_handle.clone()).await
        {
            eprintln!("Error occurred while running OpenAI realtime: {}", e);
        }
        cloned_volume_toggle.store(false, std::sync::atomic::Ordering::Relaxed);
        let state = app_handle.state::<tokio::sync::Mutex<crate::AppState>>();
        if std::sync::Arc::ptr_eq(
            &state.lock().await.realtime_translation.volume_toggle,
            &cloned_volume_toggle,
        ) {
            apply_overlay_visibility(&app_handle, false);
            let _ = app_handle.emit("realtime-translation-stopped", ());
        }
    });

    let cloned_volume_toggle = std::sync::Arc::clone(&state.realtime_translation.volume_toggle);
    tokio::spawn(async move {
        if let Err(e) = internal::capture_audio(cloned_volume_toggle, tx).await {
            eprintln!("Error occurred while capturing audio: {}", e);
        }
    });

    Ok(())
}

#[tauri::command]
pub async fn stop_realtime_translation(
    _app_handle: tauri::AppHandle,
    state: tauri::State<'_, tokio::sync::Mutex<crate::AppState>>,
) -> Result<(), ipc::CommandError> {
    let state = state.lock().await;
    state
        .realtime_translation
        .volume_toggle
        .store(false, std::sync::atomic::Ordering::Relaxed);
    state.realtime_translation.cancellation.cancel();
    Ok(())
}

#[tauri::command]
#[ipc::estringify]
pub async fn annotate_translation(
    state: tauri::State<'_, tokio::sync::Mutex<crate::AppState>>,
    sentence: String,
    context: String,
) -> Result<Option<String>, Box<dyn std::error::Error + Send + Sync + 'static>> {
    let language = state.lock().await.realtime_translation.language.clone();

    let token = BAKERY_CLIENT
        .get_value(crate::commands::COOKIE_NAME)
        .await?;

    let mut builder = openai::Client::builder();
    builder.set_openai_api_base(crate::commands::CORTEX_API_URL.parse()?);
    let client = builder.build(format!("{}={}", crate::commands::COOKIE_NAME, token))?;

    let body = openai::types::decisions::RequestBody {
        model: OPENAI_DECISIONS_API_MODEL.to_string(),
        input: format!("Source transcript:\n{context}\n\nTranslated sentence:\n{sentence}"),
        questions: vec![openai::types::decisions::Question::Predicate {
            instructions: format!(
                "Does the translated sentence rely on culture-specific background, such as a joke, an idiom, a pun, or a reference to a regional event, custom or public figure, that a viewer reading it in {language} would need explained to understand it?"
            ),
            name: None,
        }],
    };
    let response: openai::types::decisions::ResponseBody = serde_json::from_slice(
        &client
            .post("/decisions", serde_json::to_vec(&body)?)
            .await?,
    )?;
    match response.answers.first() {
        Some(openai::types::decisions::Answer::Predicate { probability, .. })
            if *probability >= ANNOTATION_PROBABILITY_THRESHOLD => {}
        _ => return Ok(None),
    }

    let body = openai::types::chat::CompletionRequestBody {
        model: OPENAI_CHAT_API_MODEL.to_string(),
        messages: vec![
            openai::types::chat::RequestMessage {
                role: openai::types::chat::Role::System,
                content: openai::types::chat::Content::String(format!(
                    "Explain in {language}, in one or two short sentences of plain text, the culture-specific background a viewer needs to understand the translated sentence. Use the source transcript only as context."
                )),
            },
            openai::types::chat::RequestMessage {
                role: openai::types::chat::Role::User,
                content: openai::types::chat::Content::String(body.input),
            },
        ],
        n: 1,
        ..Default::default()
    };
    let response: openai::types::chat::CompletionResponseBody = serde_json::from_slice(
        &client
            .post("/chat/completions", serde_json::to_vec(&body)?)
            .await?,
    )?;

    Ok(Some(response.choices[0].message.content.to_string()))
}

pub fn apply_overlay_visibility<R>(app: &tauri::AppHandle<R>, visible: bool)
where
    R: tauri::Runtime,
{
    if let Some(overlay) = app.get_webview_window("translation-overlay") {
        if !visible {
            let _ = overlay.hide();
            return;
        }

        crate::commands::overlay::place(app, "translation-overlay");
        let _ = overlay.show();
    }
}

mod internal {
    use super::*;

    pub(super) fn overlay_enabled<R>(app: &tauri::AppHandle<R>) -> bool
    where
        R: tauri::Runtime,
    {
        let store = app
            .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
            .build();

        !matches!(
            store.get("Realtime Translation#Overlay"),
            Some(serde_json::Value::Bool(false))
        )
    }

    pub(super) fn font_size<R>(app: &tauri::AppHandle<R>) -> String
    where
        R: tauri::Runtime,
    {
        let store = app
            .store_builder(crate::commands::settings::SETTINGS_FILE_NAME)
            .build();

        match store.get("Realtime Translation#Font Size") {
            Some(serde_json::Value::String(font_size)) => font_size,
            _ => "16".to_string(),
        }
    }

    use futures_util::{SinkExt, StreamExt};
    use std::io::Write;

    pub(super) async fn capture_audio(
        running: std::sync::Arc<std::sync::atomic::AtomicBool>,
        tx: tokio::sync::mpsc::Sender<Vec<u8>>,
    ) -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
        let device_name = "taurin-loopback";
        audio::prepare_loopback(
            device_name.to_string(),
            OPENAI_REALTIME_API_SAMPLING_RATE,
            OPENAI_REALTIME_API_CHANNELS,
        )?;

        let result = tokio::task::spawn_blocking(move || {
            // Counted in captured audio rather than wall time, since capture blocks on a full channel until the session connects
            let mut silence = std::time::Duration::ZERO;
            audio::capture_device(
                device_name,
                OPENAI_REALTIME_API_SAMPLING_RATE,
                OPENAI_REALTIME_API_CHANNELS,
                OPENAI_REALTIME_API_CHUNK_DURATION,
                move |data| {
                    if !running.load(std::sync::atomic::Ordering::Relaxed) {
                        return audio::CaptureControl::Stop;
                    }

                    let samples: Vec<i16> = data
                        .chunks_exact(2)
                        .map(|bytes| i16::from_le_bytes([bytes[0], bytes[1]]))
                        .collect();
                    if audio::rms(&samples) >= SILENCE_RMS_THRESHOLD * i16::MAX as f64 {
                        silence = std::time::Duration::ZERO;
                    } else {
                        silence += OPENAI_REALTIME_API_CHUNK_DURATION;
                        if silence >= SILENCE_TIMEOUT {
                            return audio::CaptureControl::Stop;
                        }
                    }

                    if let Err(e) = tx.blocking_send(data.to_vec()) {
                        eprintln!("Error occurred while sending audio data: {}", e);
                    }

                    audio::CaptureControl::Continue
                },
            )
        })
        .await?;

        Ok(result?)
    }

    pub(super) async fn openai_realtime(
        mut cancelled: tokio::sync::watch::Receiver<u64>,
        mut rx: tokio::sync::mpsc::Receiver<Vec<u8>>,
        language: String,
        app_handle: tauri::AppHandle,
    ) -> Result<(), Box<dyn std::error::Error + Send + Sync + 'static>> {
        let mut disconnected_at: Option<std::time::Instant> = None;
        loop {
            let token = tokio::select! {
                token = BAKERY_CLIENT.get_value(crate::commands::COOKIE_NAME) => token?,
                Ok(()) = cancelled.changed() => return Ok(()),
            };

            let url = format!(
                "{}/realtime/translations?model={}",
                crate::commands::CORTEX_WEBSOCKET_URL,
                OPENAI_REALTIME_API_MODEL,
            )
            .parse()?;

            let request = tokio_tungstenite::tungstenite::client::ClientRequestBuilder::new(url)
                .with_header(
                    "Cookie",
                    format!("{}={}", crate::commands::COOKIE_NAME, token),
                );

            let connected = tokio::select! {
                connected = tokio_tungstenite::connect_async(request) => connected,
                Ok(()) = cancelled.changed() => return Ok(()),
            };

            let ws_stream = match connected {
                Ok((ws_stream, _)) => ws_stream,
                // A cortex-api restart that closed the session also refuses handshakes until its replacement is ready
                Err(_) if disconnected_at.is_some_and(|t| t.elapsed() < RECONNECT_DEADLINE) => {
                    tokio::select! {
                        _ = tokio::time::sleep(RECONNECT_DELAY) => continue,
                        Ok(()) = cancelled.changed() => return Ok(()),
                    }
                }
                Err(e) => return Err(format!("Failed to connect to WebSocket: {}", e).into()),
            };
            let connected_at = std::time::Instant::now();
            {
                let app_handle = app_handle.clone();
                let (mut ws_tx, mut ws_rx) = ws_stream.split();

                let session_update = openai::types::realtime::Event::SessionUpdate {
                    session: openai::types::realtime::Session {
                        audio: Some(openai::types::realtime::AudioConfiguration {
                            input: Some(openai::types::realtime::AudioInput {
                                transcription: Some(
                                    openai::types::realtime::InputAudioTranscription {
                                        model: Some(
                                            OPENAI_REALTIME_API_TRANSCRIPTION_MODEL.to_string(),
                                        ),
                                        ..Default::default()
                                    },
                                ),
                                ..Default::default()
                            }),
                            output: Some(openai::types::realtime::AudioOutput {
                                // gpt-realtime-translate rejects a region subtag such as ja-JP
                                language: language.split('-').next().map(str::to_string),
                                ..Default::default()
                            }),
                        }),
                        ..Default::default()
                    },
                };
                ws_tx
                    .send(tokio_tungstenite::tungstenite::protocol::Message::text(
                        serde_json::to_string(&session_update)?,
                    ))
                    .await?;

                let mut receiver = tokio::spawn(async move {
                    while let Some(message) = ws_rx.next().await {
                        match message {
                            Ok(message) => {
                                if message.is_text() {
                                    let text = message.into_text().unwrap_or_default().to_string();
                                    let delta = match serde_json::from_str::<
                                        openai::types::realtime::Event,
                                    >(&text)
                                    {
                                        Ok(openai::types::realtime::Event::SessionInputTranscriptDelta {
                                            delta,
                                            elapsed_ms,
                                        }) => ipc::types::RealtimeTranslationDelta::Source {
                                            delta,
                                            elapsed_ms,
                                        },
                                        Ok(openai::types::realtime::Event::SessionOutputTranscriptDelta {
                                            delta,
                                            elapsed_ms,
                                        }) => ipc::types::RealtimeTranslationDelta::Translation {
                                            delta,
                                            elapsed_ms,
                                        },
                                        _ => continue,
                                    };
                                    let _ = app_handle.emit("realtime-translation-delta", delta);
                                } else if message.is_close() {
                                    break;
                                }
                            }
                            Err(e) => {
                                eprintln!("Error receiving message: {}", e);
                                break;
                            }
                        }
                    }
                });

                let closed_by_server = loop {
                    tokio::select! {
                        data = rx.recv() => {
                            match data {
                                Some(data) => {
                                    let mut writer = base64::write::EncoderStringWriter::new(
                                        &base64::engine::general_purpose::STANDARD,
                                    );
                                    writer.write_all(&data)?;

                                    let input_audio_buffer_append =
                                        openai::types::realtime::Event::SessionInputAudioBufferAppend {
                                            audio: writer.into_inner(),
                                        };

                                    let _ = ws_tx
                                        .send(tokio_tungstenite::tungstenite::protocol::Message::text(
                                            serde_json::to_string(&input_audio_buffer_append)?,
                                        ))
                                        .await;
                                }
                                None => break false,
                            }
                        }
                        Ok(()) = cancelled.changed() => break false,
                        _ = &mut receiver => break true,
                    }
                };

                receiver.abort();
                if !closed_by_server {
                    return Ok(());
                }
            }

            if connected_at.elapsed() >= RECONNECT_MIN_UPTIME {
                disconnected_at = Some(std::time::Instant::now());
            } else if disconnected_at.is_none_or(|t| t.elapsed() >= RECONNECT_DEADLINE) {
                // A server that drops every session at once would otherwise be reconnected to forever
                return Err("WebSocket was closed right after connecting".into());
            }
            tokio::select! {
                _ = tokio::time::sleep(RECONNECT_DELAY) => {}
                Ok(()) = cancelled.changed() => return Ok(()),
            }
        }
    }
}
