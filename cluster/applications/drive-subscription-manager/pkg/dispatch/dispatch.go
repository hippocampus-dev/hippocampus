package dispatch

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"os/signal"
	"slices"
	"strings"
	"syscall"
	"time"

	"drive-subscription-manager/internal/drive"

	cloudevents "github.com/cloudevents/sdk-go/v2"
	cehttp "github.com/cloudevents/sdk-go/v2/protocol/http"
	"github.com/go-playground/validator/v10"
	"golang.org/x/oauth2/google"
	"golang.org/x/xerrors"
)

const (
	spreadsheetsURL   = "https://sheets.googleapis.com/v4/spreadsheets/"
	spreadsheetsScope = "https://www.googleapis.com/auth/spreadsheets"
	sheetName         = "events"
)

var sheetHeader = []string{"time", "id", "type", "file_id", "event"}

func Run(a *Args) error {
	if err := validator.New().Struct(a); err != nil {
		return xerrors.Errorf("invalid arguments: %w", err)
	}

	client, err := drive.NewClient(context.Background(), a.Args)
	if err != nil {
		return xerrors.Errorf("failed to create client: %w", err)
	}

	sheetsClient, err := google.DefaultClient(context.Background(), spreadsheetsScope)
	if err != nil {
		return xerrors.Errorf("failed to create Google Sheets client: %w", err)
	}

	post := func(ctx context.Context, rawURL string, body []byte) (int, string, error) {
		request, err := http.NewRequestWithContext(ctx, http.MethodPost, rawURL, bytes.NewReader(body))
		if err != nil {
			return 0, "", xerrors.Errorf("failed to create request: %w", err)
		}
		request.Header.Set("Content-Type", "application/json")

		response, err := sheetsClient.Do(request)
		if err != nil {
			return 0, "", xerrors.Errorf("failed to call %s: %w", rawURL, err)
		}
		defer func() {
			_, _ = io.Copy(io.Discard, response.Body)
			_ = response.Body.Close()
		}()

		responseBody, _ := io.ReadAll(io.LimitReader(response.Body, 4096))
		return response.StatusCode, string(responseBody), nil
	}

	receiver, err := cloudevents.NewClientHTTP(cloudevents.WithPort(a.Port), cehttp.WithRequestDataAtContextMiddleware())
	if err != nil {
		return xerrors.Errorf("failed to create receiver: %w", err)
	}

	handle := func(ctx context.Context, event cloudevents.Event) cloudevents.Result {
		name, ok := strings.CutPrefix(event.Source(), drive.SubscriptionSource)
		if !ok {
			return cloudevents.ResultACK
		}
		hash, ok := strings.CutPrefix(cehttp.RequestDataFromContext(ctx).URL.Path, drive.IntegrationsPath)
		if !ok {
			return cloudevents.ResultACK
		}

		var r drive.Record
		found, err := client.GetObject(ctx, name+".json", &r)
		if err != nil {
			return fmt.Errorf("failed to get %s: %w", name, err)
		}
		index := slices.IndexFunc(r.Integrations, func(integration drive.Integration) bool {
			return integration.Hash() == hash
		})
		if !found || index < 0 {
			return cloudevents.ResultACK
		}
		integration := r.Integrations[index]

		eventJSON, err := json.Marshal(event)
		if err != nil {
			log.Printf("failed to marshal %s: %+v", event.ID(), err)
			return cloudevents.ResultACK
		}
		// https://developers.google.com/workspace/events/guides/events-drive
		var data struct {
			File struct {
				ID string `json:"id"`
			} `json:"file"`
		}
		_ = event.DataAs(&data)
		row := []string{event.Time().Format(time.RFC3339), event.ID(), event.Type(), data.File.ID, string(eventJSON)}
		body, _ := json.Marshal(map[string]any{"values": [][]string{row}})

		// https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/append
		appendURL := spreadsheetsURL + url.PathEscape(integration.Target) + "/values/" + sheetName + ":append?valueInputOption=RAW&insertDataOption=INSERT_ROWS"
		statusCode, responseBody, err := post(ctx, appendURL, body)
		// Sheets answers an append to a sheet the spreadsheet lacks with 400 "Unable to parse range"
		if err == nil && statusCode == http.StatusBadRequest && strings.Contains(responseBody, "Unable to parse range") {
			// https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/request#AddSheetRequest
			addSheet, _ := json.Marshal(map[string]any{"requests": []any{map[string]any{"addSheet": map[string]any{"properties": map[string]any{"title": sheetName}}}}})
			addSheetStatusCode, addSheetResponseBody, err := post(ctx, spreadsheetsURL+url.PathEscape(integration.Target)+":batchUpdate", addSheet)
			if err != nil {
				return fmt.Errorf("failed to add sheet %s to %s: %w", sheetName, integration.Target, err)
			}
			switch {
			case addSheetStatusCode < 400:
				withHeader, _ := json.Marshal(map[string]any{"values": [][]string{sheetHeader, row}})
				statusCode, responseBody, err = post(ctx, appendURL, withHeader)
			case strings.Contains(addSheetResponseBody, "already exists"):
				statusCode, responseBody, err = post(ctx, appendURL, body)
			default:
				statusCode, responseBody = addSheetStatusCode, addSheetResponseBody
			}
		}
		if err != nil {
			return fmt.Errorf("failed to append to %s: %w", integration.Target, err)
		}

		if statusCode >= 400 {
			// https://github.com/knative/specs/blob/main/specs/eventing/data-plane.md
			if statusCode >= 500 || statusCode == http.StatusRequestTimeout || statusCode == http.StatusTooManyRequests {
				return fmt.Errorf("spreadsheet %s returned status %d, body=%s", integration.Target, statusCode, responseBody)
			}
			log.Printf("spreadsheet %s returned status %d, body=%s", integration.Target, statusCode, responseBody)
		}

		return cloudevents.ResultACK
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM)
	defer stop()
	if err := receiver.StartReceiver(ctx, handle); err != nil {
		return xerrors.Errorf("failed to start receiver: %w", err)
	}
	return nil
}
