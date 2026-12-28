import { h } from "https://cdn.skypack.dev/preact@10.22.1";
import {
  useEffect,
  useRef,
  useState,
} from "https://cdn.skypack.dev/preact@10.22.1/hooks";
import { AudioHandler } from "../api/AudioHandler.js";
import { NGWordFilter } from "../api/ResponseAuditFilter.js";
import { RESPONSE_AUDIT_FILTER_TYPE } from "../constants/auditFilter.js";
import { HOST } from "../constants/host.js";
import useNotification from "../hooks/useNotification.js";
import SessionContinueDialog from "./SessionContinueDialog.js";
import Sidebar from "./Sidebar.js";

const SERVER_SESSION_MAX_MS = 60 * 60 * 1000;
const SESSION_TIMEOUT_MS = 25 * 60 * 1000;
const SESSION_CONTINUE_TIMEOUT_MS = 60 * 1000;
const RECONNECT_DELAY_MS = 1000;
const OPENAI_REALTIME_API_MODEL = "gpt-realtime-mini";

const App = () => {
  const searchParameters = new URLSearchParams(window.location.search);

  const decodeConfiguration = (configurationString) => {
    try {
      const decoded = atob(configurationString);
      const bytes = new Uint8Array(
        decoded.split("").map((c) => c.charCodeAt(0)),
      );
      const parsed = JSON.parse(new TextDecoder().decode(bytes));

      return {
        outputMode: parsed.outputMode ?? parsed.o,
        voice: parsed.voice ?? parsed.v,
        instructions: parsed.instructions ?? parsed.i,
        prefixPaddingMs: parsed.prefixPaddingMs ?? parsed.p,
        silenceDurationMs: parsed.silenceDurationMs ?? parsed.s,
        threshold: parsed.threshold ?? parsed.th,
        transcriptionModel: parsed.transcriptionModel ?? parsed.tm,
        fillerEnabled: parsed.fillerEnabled ?? parsed.fe ?? false,
        auditFilterType:
          parsed.auditFilterType ??
          parsed.af ??
          RESPONSE_AUDIT_FILTER_TYPE.NONE,
        ngWords: parsed.ngWords ?? parsed.nw,
      };
    } catch (error) {
      return null;
    }
  };

  let initialConfiguration = {};
  const compressedConfiguration = searchParameters.get("c");
  if (compressedConfiguration !== null) {
    const decoded = decodeConfiguration(compressedConfiguration);
    if (decoded) {
      initialConfiguration = decoded;
    }
  } else {
    if (searchParameters.get("outputMode")) {
      initialConfiguration.outputMode = searchParameters.get("outputMode");
    }
    if (searchParameters.get("voice")) {
      initialConfiguration.voice = searchParameters.get("voice");
    }
    if (searchParameters.get("instructions")) {
      initialConfiguration.instructions = searchParameters.get("instructions");
    }
    if (searchParameters.get("prefixPaddingMs")) {
      initialConfiguration.prefixPaddingMs = parseInt(
        searchParameters.get("prefixPaddingMs"),
        10,
      );
    }
    if (searchParameters.get("silenceDurationMs")) {
      initialConfiguration.silenceDurationMs = parseInt(
        searchParameters.get("silenceDurationMs"),
        10,
      );
    }
    if (searchParameters.get("threshold")) {
      initialConfiguration.threshold = parseFloat(
        searchParameters.get("threshold"),
      );
    }
    if (searchParameters.get("transcriptionModel")) {
      initialConfiguration.transcriptionModel =
        searchParameters.get("transcriptionModel");
    }
    if (searchParameters.get("fillerEnabled")) {
      initialConfiguration.fillerEnabled =
        searchParameters.get("fillerEnabled") === "true";
    }
    if (searchParameters.get("auditFilterType")) {
      initialConfiguration.auditFilterType =
        searchParameters.get("auditFilterType");
    }
  }

  const [isConnected, setIsConnected] = useState(false);
  const [messages, setMessages] = useState([]);
  const [inputText, setInputText] = useState("");
  const [outputMode, setOutputMode] = useState(
    initialConfiguration.outputMode ?? "audio",
  );
  const [isLoading, setIsLoading] = useState(false);
  const [showSidebar, setShowSidebar] = useState(false);
  const { notifications, showSuccess, showError } = useNotification();
  const audioHandlerRef = useRef(null);

  const currentUserMessageIdRef = useRef(null);
  const currentAssistantMessageIdRef = useRef(null);

  const [voice, setVoice] = useState(initialConfiguration.voice ?? "alloy");
  const [instructions, setInstructions] = useState(
    initialConfiguration.instructions ??
      "You are a helpful assistant. Respond conversationally.",
  );
  const [prefixPaddingMs, setPrefixPaddingMs] = useState(
    initialConfiguration.prefixPaddingMs ?? 300,
  );
  const [silenceDurationMs, setSilenceDurationMs] = useState(
    initialConfiguration.silenceDurationMs ?? 500,
  );
  const [threshold, setThreshold] = useState(
    initialConfiguration.threshold ?? 0.5,
  );
  const [transcriptionModel, setTranscriptionModel] = useState(
    initialConfiguration.transcriptionModel ?? "gpt-4o-transcribe",
  );
  const [playbackRate, setPlaybackRate] = useState(1.0);
  const [fillerEnabled, setFillerEnabled] = useState(
    initialConfiguration.fillerEnabled ?? false,
  );
  const [auditFilterType, setAuditFilterType] = useState(
    initialConfiguration.auditFilterType ?? RESPONSE_AUDIT_FILTER_TYPE.NONE,
  );
  const [ngWords, setNgWords] = useState(initialConfiguration.ngWords ?? []);
  const auditFilterRef = useRef(null);
  const auditRetryCountRef = useRef(0);

  useEffect(() => {
    if (audioHandlerRef.current) {
      audioHandlerRef.current.setPlaybackRate(playbackRate);
    }
  }, [playbackRate]);

  const webSocketRef = useRef(null);
  const localStreamRef = useRef(null);
  const messagesEndRef = useRef(null);
  const conversationRef = useRef(null);
  const settingsButtonRef = useRef(null);
  const isConnectedRef = useRef(false);
  const isReconnectingRef = useRef(false);
  const messagesRef = useRef([]);
  const outputModeRef = useRef(initialConfiguration.outputMode ?? "audio");
  const showSessionContinuePromptRef = useRef(false);
  const fillerEnabledRef = useRef(initialConfiguration.fillerEnabled ?? false);
  const fillerResponseIdsRef = useRef(new Set());
  const pendingAudioBufferRef = useRef([]);
  const currentAudioItemIdRef = useRef(null);

  const sessionTimerRef = useRef(null);
  const sessionStartedAtRef = useRef(0);
  const sessionContinueTimeoutRef = useRef(null);
  const reconnectTimeoutRef = useRef(null);
  const connectionGenerationRef = useRef(0);
  const [isReconnecting, setIsReconnecting] = useState(false);
  const [showSessionContinuePrompt, setShowSessionContinuePrompt] =
    useState(false);
  const [sessionContinueSeconds, setSessionContinueSeconds] = useState(
    SESSION_CONTINUE_TIMEOUT_MS / 1000,
  );

  useEffect(() => {
    isConnectedRef.current = isConnected;
  }, [isConnected]);

  useEffect(() => {
    isReconnectingRef.current = isReconnecting;
  }, [isReconnecting]);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    outputModeRef.current = outputMode;
  }, [outputMode]);

  useEffect(() => {
    showSessionContinuePromptRef.current = showSessionContinuePrompt;
  }, [showSessionContinuePrompt]);

  useEffect(() => {
    fillerEnabledRef.current = fillerEnabled;
  }, [fillerEnabled]);

  const addMessage = (role, content, type = "text") => {
    const newMessage = {
      id: Date.now() + Math.random(),
      role,
      content,
      type,
      isStreaming: false,
    };

    setMessages((previous) => [...previous, newMessage]);
    return newMessage.id;
  };

  const createStreamingMessage = (role, type = "text") => {
    const newMessage = {
      id: Date.now() + Math.random(),
      role,
      content: "",
      type,
      isStreaming: true,
    };

    setMessages((previous) => [...previous, newMessage]);
    return newMessage.id;
  };

  const updateMessage = (messageId, updates) => {
    setMessages((previous) =>
      previous.map((message) =>
        message.id === messageId ? { ...message, ...updates } : message,
      ),
    );
  };

  const appendToMessage = (messageId, delta) => {
    setMessages((previous) =>
      previous.map((message) =>
        message.id === messageId
          ? { ...message, content: message.content + delta }
          : message,
      ),
    );
  };

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const startSessionTimer = () => {
    if (sessionTimerRef.current) {
      clearTimeout(sessionTimerRef.current);
    }

    sessionStartedAtRef.current = Date.now();

    sessionTimerRef.current = setTimeout(() => {
      promptSessionContinue();
    }, SESSION_TIMEOUT_MS);
  };

  const clearSessionTimers = () => {
    if (sessionTimerRef.current) {
      clearTimeout(sessionTimerRef.current);
      sessionTimerRef.current = null;
    }
    if (sessionContinueTimeoutRef.current) {
      clearTimeout(sessionContinueTimeoutRef.current);
      sessionContinueTimeoutRef.current = null;
    }
  };

  const clearReconnectTimer = () => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
  };

  const promptSessionContinue = () => {
    if (!isConnectedRef.current || isReconnectingRef.current) return;
    if (sessionContinueTimeoutRef.current) {
      clearTimeout(sessionContinueTimeoutRef.current);
    }

    const graceMs = Math.min(
      SESSION_CONTINUE_TIMEOUT_MS,
      sessionStartedAtRef.current + SERVER_SESSION_MAX_MS - Date.now(),
    );
    if (graceMs <= 0) {
      disconnectWebSocket();
      showError("Session ended at the server time limit.", 5000);
      return;
    }
    setSessionContinueSeconds(Math.ceil(graceMs / 1000));

    if (
      currentAssistantMessageIdRef.current !== null &&
      webSocketRef.current !== null &&
      webSocketRef.current.readyState === WebSocket.OPEN
    ) {
      webSocketRef.current.send(JSON.stringify({ type: "response.cancel" }));
    }
    if (audioHandlerRef.current) {
      audioHandlerRef.current.onAudioData = null;
      audioHandlerRef.current.stopPlayback();
    }

    setShowSessionContinuePrompt(true);

    sessionContinueTimeoutRef.current = setTimeout(() => {
      disconnectWebSocket();
      showError("Session ended without a response to the prompt.", 5000);
    }, graceMs);
  };

  const continueSession = () => {
    if (isReconnectingRef.current) return;
    if (!isConnectedRef.current) {
      endSession();
      return;
    }

    setShowSessionContinuePrompt(false);
    clearSessionTimers();
    handleSessionReconnect();
  };

  const endSession = () => {
    disconnectWebSocket();
    showSuccess("Session ended.", 3000);
  };

  const handleSessionReconnect = async () => {
    if (!isConnectedRef.current || isReconnectingRef.current) return;

    setIsReconnecting(true);

    showSuccess("Reconnecting session to maintain conversation...", 5000);

    clearSessionTimers();

    const closingWebSocket = webSocketRef.current;
    webSocketRef.current = null;
    if (closingWebSocket !== null) {
      closingWebSocket.close();
    }

    reconnectTimeoutRef.current = setTimeout(async () => {
      reconnectTimeoutRef.current = null;
      await connectWebSocket(true);
    }, RECONNECT_DELAY_MS);
  };

  const releaseAudioResources = () => {
    auditFilterRef.current = null;
    if (audioHandlerRef.current !== null) {
      audioHandlerRef.current.cleanup();
      audioHandlerRef.current = null;
    }
    if (localStreamRef.current !== null) {
      localStreamRef.current.getTracks().forEach((track) => {
        track.stop();
      });
      localStreamRef.current = null;
    }
  };

  const resetConversationState = () => {
    const retained = messagesRef.current
      .filter((message) => !message.isStreaming || message.content)
      .map((message) =>
        message.isStreaming ? { ...message, isStreaming: false } : message,
      );
    messagesRef.current = retained;
    setMessages(retained);
    currentUserMessageIdRef.current = null;
    currentAssistantMessageIdRef.current = null;
    currentAudioItemIdRef.current = null;
    fillerResponseIdsRef.current.clear();
    pendingAudioBufferRef.current = [];
    auditRetryCountRef.current = 0;
  };

  const connectWebSocket = async (isReconnect = false) => {
    const generation = ++connectionGenerationRef.current;

    const supersededWebSocket = webSocketRef.current;
    webSocketRef.current = null;
    if (supersededWebSocket !== null) {
      supersededWebSocket.close();
    }

    setIsLoading(true);
    resetConversationState();

    const webSocketUrl = `wss://${HOST}/v1/realtime?model=${OPENAI_REALTIME_API_MODEL}`;

    try {
      const socket = new WebSocket(webSocketUrl, ["realtime"]);
      webSocketRef.current = socket;

      const isStale = () =>
        generation !== connectionGenerationRef.current ||
        socket !== webSocketRef.current;

      socket.onopen = () => {
        if (isStale()) return;

        setIsConnected(true);
        setIsLoading(false);
        setIsReconnecting(false);

        startSessionTimer();

        let sessionInstructions = instructions;

        if (isReconnect && messagesRef.current.length > 0) {
          const conversationContext = messagesRef.current
            .filter((message) => !message.isStreaming && message.content)
            .map((message) => `${message.role}: ${message.content}`)
            .join("\n");

          if (conversationContext) {
            sessionInstructions = `${instructions}\n\nPrevious conversation context:\n${conversationContext}\n\nPlease continue the conversation naturally, taking into account the previous context.`;
          }
        }

        socket.send(
          JSON.stringify({
            type: "session.update",
            session: {
              type: "realtime",
              output_modalities:
                outputModeRef.current === "audio" ? ["audio"] : ["text"],
              instructions: sessionInstructions,
              audio: {
                input: {
                  format: { type: "audio/pcm", rate: 24000 },
                  transcription: {
                    model: transcriptionModel,
                  },
                  turn_detection: {
                    type: "server_vad",
                    prefix_padding_ms: prefixPaddingMs,
                    silence_duration_ms: silenceDurationMs,
                    threshold: threshold,
                    create_response: !fillerEnabledRef.current,
                  },
                },
                ...(outputModeRef.current === "audio"
                  ? {
                      output: {
                        voice: voice,
                        format: { type: "audio/pcm", rate: 24000 },
                      },
                    }
                  : {}),
              },
            },
          }),
        );

        if (isReconnect && messagesRef.current.length > 0) {
          showSuccess("Session restored with conversation history", 3000);
        }
      };

      socket.onclose = () => {
        if (isStale()) return;

        webSocketRef.current = null;
        setIsConnected(false);
        setIsLoading(false);
        setIsReconnecting(false);
        setShowSessionContinuePrompt(false);
        releaseAudioResources();
        resetConversationState();
        clearSessionTimers();
      };

      socket.onerror = () => {
        if (isStale()) return;

        setIsConnected(false);
        setIsLoading(false);
        setShowSessionContinuePrompt(false);
        releaseAudioResources();
        clearSessionTimers();

        if (!isReconnectingRef.current) {
          showError(
            "Failed to connect to the server. Please check the server configuration and try again.",
          );
        } else {
          showError(
            "Failed to reconnect session. Please try connecting manually.",
          );
        }
      };

      const isFiller = (responseId) =>
        fillerResponseIdsRef.current.has(responseId);

      const sendWebSocket = (message) => {
        if (socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify(message));
        }
      };

      const ensureAssistantMessage = () => {
        if (!currentAssistantMessageIdRef.current) {
          currentAssistantMessageIdRef.current = createStreamingMessage(
            "assistant",
            outputModeRef.current,
          );
        }
      };

      const flushPendingAudio = () => {
        if (pendingAudioBufferRef.current.length === 0) return;

        for (const buffered of pendingAudioBufferRef.current) {
          if (auditFilterRef.current && !auditFilterRef.current.rejected) {
            auditFilterRef.current.bufferAudio(buffered);
          } else if (audioHandlerRef.current) {
            audioHandlerRef.current.playAudioDelta(buffered);
          }
        }
        pendingAudioBufferRef.current = [];
      };

      const routeAudioDelta = (delta) => {
        if (!audioHandlerRef.current) return;

        if (auditFilterRef.current) {
          if (!auditFilterRef.current.rejected) {
            auditFilterRef.current.bufferAudio(delta);
          }
        } else {
          flushPendingAudio();
          audioHandlerRef.current.playAudioDelta(delta);
        }
      };

      const bufferedMessages = [];
      socket.onmessage = (event) => {
        bufferedMessages.push(event);
      };

      try {
        releaseAudioResources();

        const localStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            sampleRate: 24000,
          },
        });

        if (isStale()) {
          localStream.getTracks().forEach((track) => {
            track.stop();
          });
          return;
        }

        const audioHandler = new AudioHandler();
        await audioHandler.initialize(localStream);

        if (isStale()) {
          audioHandler.cleanup();
          localStream.getTracks().forEach((track) => {
            track.stop();
          });
          return;
        }

        audioHandler.setPlaybackRate(playbackRate);

        localStreamRef.current = localStream;
        audioHandlerRef.current = audioHandler;

        const maxAuditRetries = 2;
        const responseAuditFilterCallbacks = {
          onRelease: (buffered, transcript) => {
            auditRetryCountRef.current = 0;
            if (currentAssistantMessageIdRef.current && transcript) {
              updateMessage(currentAssistantMessageIdRef.current, {
                content: transcript,
                isStreaming: false,
              });
              currentAssistantMessageIdRef.current = null;
            }
            if (audioHandlerRef.current) {
              for (const chunk of buffered) {
                audioHandlerRef.current.playAudioDelta(chunk);
              }
            }
          },
          onReject: (_transcript, reason) => {
            sendWebSocket({ type: "response.cancel" });
            if (currentAudioItemIdRef.current) {
              sendWebSocket({
                type: "conversation.item.truncate",
                item_id: currentAudioItemIdRef.current,
                content_index: 0,
                audio_end_ms: 0,
              });
              currentAudioItemIdRef.current = null;
            }
            if (audioHandlerRef.current) {
              audioHandlerRef.current.stopPlayback();
            }

            if (currentAssistantMessageIdRef.current) {
              setMessages((previous) =>
                previous.filter(
                  (m) => m.id !== currentAssistantMessageIdRef.current,
                ),
              );
              currentAssistantMessageIdRef.current = null;
            }

            if (auditRetryCountRef.current < maxAuditRetries) {
              auditRetryCountRef.current++;
              sendWebSocket({
                type: "conversation.item.create",
                item: {
                  type: "message",
                  role: "system",
                  content: [
                    {
                      type: "input_text",
                      text: `Your last answer was blocked. Failed reason: ${reason}. Please respond again following policy. Apologize briefly without mentioning the specific reason and redirect the conversation.`,
                    },
                  ],
                },
              });
              sendWebSocket({
                type: "response.create",
                response: {
                  instructions:
                    instructions +
                    "\n\n<critical>Your previous response was blocked by a content policy. Respond again while strictly avoiding the blocked content. Do NOT acknowledge or reference the policy violation directly.</critical>",
                },
              });
            } else {
              auditRetryCountRef.current = 0;
              showError(`Response blocked by audit: ${reason}`, 5000);
            }
          },
        };

        if (auditFilterType === RESPONSE_AUDIT_FILTER_TYPE.NG_WORD) {
          auditFilterRef.current = new NGWordFilter({
            ...responseAuditFilterCallbacks,
            ngWords: ngWords,
          });
        } else {
          auditFilterRef.current = null;
        }

        audioHandlerRef.current.onAudioData = (base64Audio) => {
          sendWebSocket({
            type: "input_audio_buffer.append",
            audio: base64Audio,
          });
        };
      } catch (error) {
        if (isStale()) return;

        showError("Microphone access is required for this application");
        disconnectWebSocket();
        return;
      }

      const handleMessage = async (event) => {
        if (isStale()) return;

        try {
          const data = JSON.parse(event.data);

          switch (data.type) {
            case "session.created":
            case "session.updated":
              break;

            case "input_audio_buffer.speech_started":
              if (!currentUserMessageIdRef.current) {
                currentUserMessageIdRef.current = createStreamingMessage(
                  "user",
                  "audio",
                );
              }
              if (currentAssistantMessageIdRef.current) {
                sendWebSocket({ type: "response.cancel" });
              }
              if (audioHandlerRef.current) {
                audioHandlerRef.current.stopPlayback();
              }
              break;

            case "input_audio_buffer.speech_stopped":
              break;

            case "input_audio_buffer.committed":
              if (fillerEnabledRef.current) {
                sendWebSocket({
                  type: "response.create",
                  response: {
                    conversation: "none",
                    metadata: { filler: "true" },
                    output_modalities: ["audio"],
                    audio: {
                      output: {
                        voice: voice,
                        format: { type: "audio/pcm", rate: 24000 },
                      },
                    },
                    instructions:
                      "Reply with ONLY a brief acknowledgment (1-3 words like 'うん', 'ええ', 'はい', 'え〜', 'そうですね', 'なるほど', 'I see', 'mm-hmm', 'right'). Do NOT answer the question or repeat what the user said.",
                  },
                });
                sendWebSocket({
                  type: "response.create",
                  response: {
                    instructions:
                      instructions +
                      "\n\n<critical>NEVER start your reply with greetings, acknowledgments, or filler (e.g. かしこまりました, 承知しました, わかりました, もちろん, はい, こんにちは, Sure, Of course, Certainly). Always begin with the actual answer.</critical>",
                  },
                });
              }
              break;

            case "conversation.item.input_audio_transcription.completed":
              if (data.transcript && currentUserMessageIdRef.current) {
                updateMessage(currentUserMessageIdRef.current, {
                  content: data.transcript,
                  isStreaming: false,
                });
                currentUserMessageIdRef.current = null;
              }
              break;

            case "conversation.item.input_audio_transcription.failed":
              if (currentUserMessageIdRef.current) {
                updateMessage(currentUserMessageIdRef.current, {
                  content: "[Transcription failed]",
                  isStreaming: false,
                });
                currentUserMessageIdRef.current = null;
              }
              break;

            case "conversation.item.input_audio_transcription.delta":
              if (data.delta && currentUserMessageIdRef.current) {
                appendToMessage(currentUserMessageIdRef.current, data.delta);
              }
              break;

            case "input_audio_buffer.transcription":
              if (data.transcript && currentUserMessageIdRef.current) {
                updateMessage(currentUserMessageIdRef.current, {
                  content: data.transcript,
                });
              }
              break;

            case "response.created":
              if (data.response?.metadata?.filler) {
                fillerResponseIdsRef.current.add(data.response.id);
              } else {
                ensureAssistantMessage();
                if (auditFilterRef.current) {
                  auditFilterRef.current.startAttempt();
                }
              }
              break;

            case "response.output_item.added":
              if (isFiller(data.response_id)) break;
              if (data.item?.id && data.item?.type === "message") {
                currentAudioItemIdRef.current = data.item.id;
              }
              if (!currentAssistantMessageIdRef.current) {
                ensureAssistantMessage();
                if (auditFilterRef.current) {
                  auditFilterRef.current.startAttempt();
                }
              }
              break;

            case "response.output_text.delta":
              if (isFiller(data.response_id)) break;
              if (data.delta && currentAssistantMessageIdRef.current) {
                appendToMessage(
                  currentAssistantMessageIdRef.current,
                  data.delta,
                );
              }
              break;

            case "response.output_text.done":
              if (isFiller(data.response_id)) break;
              if (data.text && currentAssistantMessageIdRef.current) {
                updateMessage(currentAssistantMessageIdRef.current, {
                  content: data.text,
                  isStreaming: false,
                });
                currentAssistantMessageIdRef.current = null;
              }
              break;

            case "response.output_audio_transcript.delta":
              if (isFiller(data.response_id)) break;
              if (data.delta && currentAssistantMessageIdRef.current) {
                if (auditFilterRef.current) {
                  auditFilterRef.current.bufferTranscript(data.delta);
                  await auditFilterRef.current.checkTranscript();
                  if (isStale()) return;
                } else {
                  appendToMessage(
                    currentAssistantMessageIdRef.current,
                    data.delta,
                  );
                }
              }
              break;

            case "response.output_audio_transcript.done":
              if (isFiller(data.response_id)) break;
              if (data.transcript && currentAssistantMessageIdRef.current) {
                if (auditFilterRef.current) {
                  await auditFilterRef.current.finalize(data.transcript);
                  if (isStale()) return;
                } else {
                  updateMessage(currentAssistantMessageIdRef.current, {
                    content: data.transcript,
                    isStreaming: false,
                  });
                  currentAssistantMessageIdRef.current = null;
                }
              }
              break;

            case "response.output_audio.delta":
              if (!data.delta || outputModeRef.current !== "audio") break;
              if (showSessionContinuePromptRef.current) break;
              if (isFiller(data.response_id)) {
                if (audioHandlerRef.current) {
                  audioHandlerRef.current.playAudioDelta(data.delta);
                }
              } else if (fillerResponseIdsRef.current.size > 0) {
                pendingAudioBufferRef.current.push(data.delta);
              } else {
                routeAudioDelta(data.delta);
              }
              break;

            case "response.done":
              if (isFiller(data.response?.id)) {
                fillerResponseIdsRef.current.delete(data.response.id);
                if (fillerResponseIdsRef.current.size === 0) {
                  flushPendingAudio();
                }
              } else if (currentAssistantMessageIdRef.current) {
                updateMessage(currentAssistantMessageIdRef.current, {
                  isStreaming: false,
                });
                currentAssistantMessageIdRef.current = null;
              }
              break;

            case "error":
              if (data.error) {
                showError(`Error: ${data.error.message ?? "Unknown error"}`);
              }
              break;
          }
        } catch (error) {
          showError(`Failed to process message: ${error.message}`);
        }
      };

      while (bufferedMessages.length > 0) {
        await handleMessage(bufferedMessages.shift());
      }
      socket.onmessage = handleMessage;
    } catch (error) {
      if (generation !== connectionGenerationRef.current) return;

      showError("Failed to establish WebSocket connection: " + error.message);
      releaseAudioResources();
      setIsConnected(false);
      setIsLoading(false);
      setIsReconnecting(false);
      setShowSessionContinuePrompt(false);
    }
  };

  const disconnectWebSocket = () => {
    connectionGenerationRef.current++;

    releaseAudioResources();
    resetConversationState();

    const closingWebSocket = webSocketRef.current;
    webSocketRef.current = null;
    if (closingWebSocket !== null) {
      closingWebSocket.close();
    }

    clearSessionTimers();
    clearReconnectTimer();
    setIsConnected(false);
    setIsLoading(false);
    setIsReconnecting(false);
    setShowSessionContinuePrompt(false);
  };

  const sendTextMessage = () => {
    if (
      !inputText.trim() ||
      !webSocketRef.current ||
      webSocketRef.current.readyState !== WebSocket.OPEN
    )
      return;

    addMessage("user", inputText, "text");

    const message = {
      type: "conversation.item.create",
      item: {
        type: "message",
        role: "user",
        content: [
          {
            type: "input_text",
            text: inputText,
          },
        ],
      },
    };

    webSocketRef.current.send(JSON.stringify(message));

    webSocketRef.current.send(
      JSON.stringify({
        type: "response.create",
      }),
    );

    setInputText("");
  };

  const updateOutputMode = (mode) => {
    setOutputMode(mode);

    if (
      webSocketRef.current &&
      webSocketRef.current.readyState === WebSocket.OPEN
    ) {
      webSocketRef.current.send(
        JSON.stringify({
          type: "session.update",
          session: {
            type: "realtime",
            output_modalities: mode === "audio" ? ["audio"] : ["text"],
            instructions: instructions,
            audio: {
              input: {
                format: { type: "audio/pcm", rate: 24000 },
                transcription: {
                  model: transcriptionModel,
                },
                turn_detection: {
                  type: "server_vad",
                  prefix_padding_ms: prefixPaddingMs,
                  silence_duration_ms: silenceDurationMs,
                  threshold: threshold,
                  create_response: !fillerEnabled,
                },
              },
              ...(mode === "audio"
                ? {
                    output: {
                      voice: voice,
                      format: { type: "audio/pcm", rate: 24000 },
                    },
                  }
                : {}),
            },
          },
        }),
      );
    }
  };

  const shareConfiguration = () => {
    const configuration = {
      outputMode: outputMode,
      voice: voice,
      instructions: instructions,
      prefixPaddingMs: prefixPaddingMs,
      silenceDurationMs: silenceDurationMs,
      threshold: threshold,
      transcriptionModel: transcriptionModel,
      fillerEnabled: fillerEnabled,
      auditFilterType: auditFilterType,
      ngWords: ngWords,
    };

    const compressed = btoa(
      String.fromCharCode(
        ...new TextEncoder().encode(JSON.stringify(configuration)),
      ),
    );

    const shareUrl = `${window.location.origin}${window.location.pathname}?c=${encodeURIComponent(compressed)}`;

    navigator.clipboard
      .writeText(shareUrl)
      .then(() => {
        showSuccess("Settings link copied to clipboard!", 3000);
      })
      .catch((error) => {
        showError("Failed to copy link to clipboard");
      });
  };

  return h("div", { class: "flex h-screen bg-gray-100" }, [
    h(Sidebar, {
      showSidebar,
      setShowSidebar,
      voice,
      setVoice,
      instructions,
      setInstructions,
      prefixPaddingMs,
      setPrefixPaddingMs,
      silenceDurationMs,
      setSilenceDurationMs,
      threshold,
      setThreshold,
      transcriptionModel,
      setTranscriptionModel,
      playbackRate,
      setPlaybackRate,
      fillerEnabled,
      setFillerEnabled,
      auditFilterType,
      setAuditFilterType,
      ngWords,
      setNgWords,
      shareConfiguration,
      isConnected,
      returnFocusRef: settingsButtonRef,
    }),

    // A status region announces only changes made after it is rendered, so it stays mounted while empty
    h(
      "div",
      {
        role: "status",
        class: notifications.success
          ? "fixed top-4 right-4 z-50 bg-green-700 text-white px-4 py-2 rounded-md shadow-lg"
          : "sr-only",
      },
      notifications.success || "",
    ),

    notifications.error &&
      h(
        "div",
        {
          role: "alert",
          class:
            "fixed top-4 right-4 z-50 bg-red-600 text-white px-4 py-2 rounded-md shadow-lg",
        },
        notifications.error,
      ),

    h("div", { class: "flex flex-col flex-1" }, [
      h("div", { class: "bg-orange-700 text-white p-4 shadow-md" }, [
        h("div", { class: "max-w-4xl mx-auto" }, [
          h("div", { class: "flex justify-between items-center" }, [
            h("div", { class: "flex items-center gap-4" }, [
              h(
                "button",
                {
                  ref: settingsButtonRef,
                  onClick: () => setShowSidebar(!showSidebar),
                  "aria-expanded": showSidebar,
                  onPointerDown: (e) => e.stopPropagation(),
                  class: "text-white hover:text-gray-200 transition-colors",
                  title: "Settings",
                },
                h(
                  "svg",
                  {
                    class: "w-6 h-6",
                    fill: "none",
                    stroke: "currentColor",
                    viewBox: "0 0 24 24",
                  },
                  [
                    h("path", {
                      "stroke-linecap": "round",
                      "stroke-linejoin": "round",
                      "stroke-width": "2",
                      d: "M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4",
                    }),
                  ],
                ),
              ),
              h("h1", { class: "text-2xl font-bold" }, "Talk"),
              isConnected &&
                !showSessionContinuePrompt &&
                h(
                  "div",
                  {
                    class: "flex items-center gap-2 ml-4",
                    title: "Microphone is active",
                  },
                  [
                    h("div", {
                      class: "w-3 h-3 bg-green-400 rounded-full animate-pulse",
                    }),
                    h("span", { class: "text-sm text-white" }, "Listening"),
                  ],
                ),
            ]),
            h("div", { class: "flex gap-4 items-center" }, [
              isReconnecting &&
                h("div", { class: "flex items-center gap-2 mr-4" }, [
                  h("div", {
                    class: "w-3 h-3 bg-yellow-400 rounded-full animate-pulse",
                  }),
                  h("span", { class: "text-sm text-white" }, "Reconnecting..."),
                ]),
              h("div", { class: "flex items-center gap-2" }, [
                h(
                  "label",
                  { for: "output-mode-select", class: "text-sm" },
                  "Output:",
                ),
                h(
                  "select",
                  {
                    id: "output-mode-select",
                    value: outputMode,
                    onChange: (event) => updateOutputMode(event.target.value),
                    class:
                      "bg-orange-800 text-white px-3 py-1 rounded-md focus:outline-none focus:ring-2 focus:ring-white",
                  },
                  [
                    h("option", { value: "text" }, "Text"),
                    h("option", { value: "audio" }, "Audio"),
                  ],
                ),
              ]),
              isConnected
                ? h(
                    "button",
                    {
                      onClick: disconnectWebSocket,
                      class:
                        "bg-red-600 hover:bg-red-700 px-4 py-2 rounded-md transition-colors",
                    },
                    "Disconnect",
                  )
                : h(
                    "button",
                    {
                      onClick: () =>
                        connectWebSocket(messagesRef.current.length > 0),
                      disabled: isLoading || isReconnecting,
                      class:
                        isLoading || isReconnecting
                          ? "bg-gray-400 px-4 py-2 rounded-md cursor-not-allowed"
                          : "bg-green-700 hover:bg-green-800 px-4 py-2 rounded-md transition-colors",
                    },
                    isLoading ? "Loading..." : "Connect",
                  ),
            ]),
          ]),
        ]),
      ]),

      h(
        "div",
        {
          ref: conversationRef,
          tabIndex: -1,
          class: "flex-1 overflow-y-auto p-4",
        },
        [
          h("div", { class: "max-w-4xl mx-auto space-y-4" }, [
            ...messages.map((message) => {
              return h(
                "div",
                {
                  key: message.id,
                  class: `flex ${message.role === "user" ? "justify-end" : "justify-start"}`,
                },
                [
                  h(
                    "div",
                    {
                      class: `max-w-2xl p-4 rounded-lg ${
                        message.role === "user"
                          ? message.isStreaming
                            ? "bg-orange-700 text-white italic"
                            : "bg-orange-700 text-white"
                          : message.isStreaming
                            ? "bg-gray-200 text-gray-800"
                            : "bg-white text-gray-800 shadow"
                      }`,
                    },
                    [
                      h(
                        "div",
                        {
                          class: `text-sm mb-1 ${message.role === "user" ? "" : "opacity-75"}`,
                        },
                        message.isStreaming
                          ? message.role === "user"
                            ? "Listening..."
                            : "Assistant is typing..."
                          : `${message.role === "user" ? "You" : "Assistant"} (${message.type})`,
                      ),
                      message.content
                        ? h(
                            "div",
                            { class: "whitespace-pre-wrap" },
                            message.content,
                          )
                        : message.isStreaming &&
                          h("div", { class: "flex items-center gap-2" }, [
                            h("div", {
                              class:
                                "w-2 h-2 bg-current rounded-full animate-bounce",
                            }),
                            h("div", {
                              class:
                                "w-2 h-2 bg-current rounded-full animate-bounce",
                              style: "animation-delay: 0.1s",
                            }),
                            h("div", {
                              class:
                                "w-2 h-2 bg-current rounded-full animate-bounce",
                              style: "animation-delay: 0.2s",
                            }),
                          ]),
                    ],
                  ),
                ],
              );
            }),

            h("div", { ref: messagesEndRef }),
          ]),
        ],
      ),

      h("div", { class: "border-t bg-white p-4" }, [
        h("div", { class: "max-w-4xl mx-auto" }, [
          h("div", { class: "flex gap-2" }, [
            h("textarea", {
              "aria-label": "Message",
              value: inputText,
              onInput: (event) => setInputText(event.target.value),
              onKeyPress: (event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  sendTextMessage();
                }
              },
              placeholder: isConnected
                ? isReconnecting
                  ? "Reconnecting session..."
                  : "Type a message..."
                : "Connect to start chatting",
              disabled: !isConnected || isReconnecting,
              class:
                "flex-1 p-3 border border-gray-500 rounded-md resize-y placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-orange-600",
              rows: 2,
            }),
            h(
              "button",
              {
                onClick: sendTextMessage,
                disabled: !isConnected || !inputText.trim() || isReconnecting,
                class: `px-6 py-2 rounded-md transition-colors ${
                  isConnected && inputText.trim() && !isReconnecting
                    ? "bg-orange-700 hover:bg-orange-800 text-white"
                    : "bg-gray-300 text-gray-500 cursor-not-allowed"
                }`,
              },
              isReconnecting ? "Reconnecting..." : "Send",
            ),
          ]),
        ]),
      ]),
    ]),

    h(SessionContinueDialog, {
      show: showSessionContinuePrompt,
      timeoutSeconds: sessionContinueSeconds,
      returnFocusRef: conversationRef,
      onContinue: continueSession,
      onEnd: endSession,
    }),
  ]);
};

export default App;
