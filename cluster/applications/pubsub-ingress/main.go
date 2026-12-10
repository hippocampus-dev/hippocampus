package main

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	cloudevents "github.com/cloudevents/sdk-go/v2"
	cehttp "github.com/cloudevents/sdk-go/v2/protocol/http"
	"golang.org/x/oauth2/google"
	"golang.org/x/xerrors"
)

var (
	sink          string
	oidcTokenPath string
	subscription  string
	maxMessages   int
	pullInterval  time.Duration
)

type oidcTransport struct {
	base      http.RoundTripper
	tokenPath string
}

func (t *oidcTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	token, err := os.ReadFile(t.tokenPath)
	if err != nil {
		return nil, xerrors.Errorf("failed to read OIDC token from %s: %w", t.tokenPath, err)
	}
	req.Header.Set("Authorization", "Bearer "+strings.TrimSpace(string(token)))
	return t.base.RoundTrip(req)
}

func envOrDefaultValue[T any](key string, defaultValue T) T {
	value, exists := os.LookupEnv(key)
	if !exists {
		return defaultValue
	}

	switch any(defaultValue).(type) {
	case string:
		return any(value).(T)
	case int:
		if intValue, err := strconv.Atoi(value); err == nil {
			return any(intValue).(T)
		}
	case int64:
		if intValue, err := strconv.ParseInt(value, 10, 64); err == nil {
			return any(intValue).(T)
		}
	case uint:
		if uintValue, err := strconv.ParseUint(value, 10, 0); err == nil {
			return any(uint(uintValue)).(T)
		}
	case uint64:
		if uintValue, err := strconv.ParseUint(value, 10, 64); err == nil {
			return any(uintValue).(T)
		}
	case float64:
		if floatValue, err := strconv.ParseFloat(value, 64); err == nil {
			return any(floatValue).(T)
		}
	case bool:
		if boolValue, err := strconv.ParseBool(value); err == nil {
			return any(boolValue).(T)
		}
	case time.Duration:
		if durationValue, err := time.ParseDuration(value); err == nil {
			return any(durationValue).(T)
		}
	}

	return defaultValue
}

type pubsubMessage struct {
	Data       string            `json:"data"`
	Attributes map[string]string `json:"attributes"`
	MessageID  string            `json:"messageId"`
}

type receivedMessage struct {
	AckID   string        `json:"ackId"`
	Message pubsubMessage `json:"message"`
}

type pullResponse struct {
	ReceivedMessages []receivedMessage `json:"receivedMessages"`
}

func (m pubsubMessage) toEvent() (cloudevents.Event, error) {
	event := cloudevents.NewEvent()

	// https://github.com/googleapis/google-cloudevents/blob/main/docs/spec/pubsub.md
	for key, value := range m.Attributes {
		name, ok := strings.CutPrefix(key, "ce-")
		if !ok {
			continue
		}
		switch name {
		case "id":
			event.SetID(value)
		case "source":
			event.SetSource(value)
		case "type":
			event.SetType(value)
		case "subject":
			event.SetSubject(value)
		case "specversion":
			event.SetSpecVersion(value)
		case "datacontenttype":
			event.SetDataContentType(value)
		case "dataschema":
			event.SetDataSchema(value)
		case "time":
			t, err := time.Parse(time.RFC3339Nano, value)
			if err != nil {
				return event, xerrors.Errorf("failed to parse ce-time %s: %w", value, err)
			}
			event.SetTime(t)
		default:
			event.SetExtension(name, value)
		}
	}

	data, err := base64.StdEncoding.DecodeString(m.Data)
	if err != nil {
		return event, xerrors.Errorf("failed to decode message data: %w", err)
	}
	event.DataEncoded = data

	if err := event.Validate(); err != nil {
		return event, xerrors.Errorf("invalid CloudEvent: %w", err)
	}

	return event, nil
}

func main() {
	flag.StringVar(&sink, "sink", envOrDefaultValue("K_SINK", ""), "Sink URL to send CloudEvents to (K_SINK)")
	flag.StringVar(&oidcTokenPath, "oidc-token-path", envOrDefaultValue("K_OIDC_TOKEN_PATH", ""), "Path to OIDC token file for broker authentication (K_OIDC_TOKEN_PATH)")
	flag.StringVar(&subscription, "subscription", envOrDefaultValue("SUBSCRIPTION", ""), "Pub/Sub subscription to pull from, as projects/{project}/subscriptions/{subscription}")
	flag.IntVar(&maxMessages, "max-messages", envOrDefaultValue("MAX_MESSAGES", 100), "Maximum number of messages returned by one pull")
	flag.DurationVar(&pullInterval, "pull-interval", envOrDefaultValue("PULL_INTERVAL", 1*time.Second), "Wait before retrying after a pull returns no messages or fails")
	flag.Parse()

	if sink == "" {
		log.Fatal("--sink or K_SINK is required")
	}
	if subscription == "" {
		log.Fatal("--subscription or SUBSCRIPTION is required")
	}

	http.DefaultTransport.(*http.Transport).MaxIdleConnsPerHost = http.DefaultTransport.(*http.Transport).MaxIdleConns

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM)
	defer stop()

	pubsubClient, err := google.DefaultClient(ctx, "https://www.googleapis.com/auth/pubsub")
	if err != nil {
		log.Fatalf("failed to create Pub/Sub client: %+v", err)
	}

	ceOpts := []cehttp.Option{cehttp.WithTarget(sink)}
	if oidcTokenPath != "" {
		ceOpts = append(ceOpts, cehttp.WithRoundTripper(&oidcTransport{
			base:      http.DefaultTransport,
			tokenPath: oidcTokenPath,
		}))
	}

	sender, err := cloudevents.NewClientHTTP(ceOpts...)
	if err != nil {
		log.Fatalf("failed to create CloudEvents client: %+v", err)
	}

	pullBody, _ := json.Marshal(map[string]int{"maxMessages": maxMessages})

	for ctx.Err() == nil {
		request, err := http.NewRequestWithContext(ctx, http.MethodPost, fmt.Sprintf("https://pubsub.googleapis.com/v1/%s:pull", subscription), bytes.NewReader(pullBody))
		if err != nil {
			log.Fatalf("failed to create pull request: %+v", err)
		}
		request.Header.Set("Content-Type", "application/json")

		response, err := pubsubClient.Do(request)
		if err != nil {
			if ctx.Err() == nil {
				log.Printf("failed to pull: %+v", err)
			}
			time.Sleep(pullInterval)
			continue
		}

		var pulled pullResponse
		if response.StatusCode >= 400 {
			responseBody, _ := io.ReadAll(response.Body)
			log.Printf("pull returned status=%d, body=%s", response.StatusCode, string(responseBody))
		} else if err := json.NewDecoder(response.Body).Decode(&pulled); err != nil {
			log.Printf("failed to decode pull response: %+v", err)
		}
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()

		if len(pulled.ReceivedMessages) == 0 {
			time.Sleep(pullInterval)
			continue
		}

		var ackIDs []string
		for _, m := range pulled.ReceivedMessages {
			event, err := m.Message.toEvent()
			if err != nil {
				log.Printf("discarding message %s: %+v", m.Message.MessageID, err)
				ackIDs = append(ackIDs, m.AckID)
				continue
			}

			if result := sender.Send(ctx, event); !cloudevents.IsACK(result) {
				var httpResult *cehttp.Result
				if !cloudevents.ResultAs(result, &httpResult) || httpResult.StatusCode >= 500 {
					log.Printf("failed to send message %s: %+v", m.Message.MessageID, result)
					continue
				}
				log.Printf("discarding message %s rejected by the sink: %+v", m.Message.MessageID, result)
			}
			ackIDs = append(ackIDs, m.AckID)
		}

		if len(ackIDs) == 0 {
			continue
		}

		ackBody, _ := json.Marshal(map[string][]string{"ackIds": ackIDs})

		request, err = http.NewRequestWithContext(context.WithoutCancel(ctx), http.MethodPost, fmt.Sprintf("https://pubsub.googleapis.com/v1/%s:acknowledge", subscription), bytes.NewReader(ackBody))
		if err != nil {
			log.Fatalf("failed to create acknowledge request: %+v", err)
		}
		request.Header.Set("Content-Type", "application/json")

		response, err = pubsubClient.Do(request)
		if err != nil {
			log.Printf("failed to acknowledge: %+v", err)
			continue
		}
		if response.StatusCode >= 400 {
			responseBody, _ := io.ReadAll(response.Body)
			log.Printf("acknowledge returned status=%d, body=%s", response.StatusCode, string(responseBody))
		}
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}
}
