package dispatch

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"math/rand"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"os/signal"
	"slices"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"drive-subscription-manager/internal/drive"
	"drive-subscription-manager/internal/encryption"
	"drive-subscription-manager/internal/retry"

	cloudevents "github.com/cloudevents/sdk-go/v2"
	cehttp "github.com/cloudevents/sdk-go/v2/protocol/http"
	"github.com/go-playground/validator/v10"
	"golang.org/x/xerrors"
)

func Run(a *Args) error {
	if err := validator.New().Struct(a); err != nil {
		return xerrors.Errorf("invalid arguments: %w", err)
	}

	client, err := drive.NewClient(context.Background(), a.Args)
	if err != nil {
		return xerrors.Errorf("failed to create client: %w", err)
	}

	retryOn, _ := retry.NewRetryOnFromString("429")
	// https://developers.google.com/workspace/sheets/api/limits
	sheetsClient := &http.Client{Transport: &retry.Transport{
		Base: http.DefaultTransport,
		RetryStrategy: retry.NewExponentialBackOff(1*time.Second, 8*time.Second, 3, func(delay int64) int64 {
			return delay + rand.Int63n(int64(time.Second))
		}),
		RetryOn: retryOn,
	}}

	dialer := &net.Dialer{Control: func(network string, address string, _ syscall.RawConn) error {
		addrPort, err := netip.ParseAddrPort(address)
		if err != nil {
			return xerrors.Errorf("failed to parse %s: %w", address, err)
		}
		if addr := addrPort.Addr().Unmap(); !addr.IsGlobalUnicast() || addr.IsPrivate() {
			return xerrors.Errorf("refused to connect to non-public address %s", address)
		}
		return nil
	}}
	webhookTransport := http.DefaultTransport.(*http.Transport).Clone()
	webhookTransport.DialContext = dialer.DialContext
	// https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md#request-timeouts
	// https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md#delivery-success-and-failure
	webhookClient := &http.Client{
		Timeout:   30 * time.Second,
		Transport: webhookTransport,
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}

	post := func(ctx context.Context, httpClient *http.Client, rawURL string, header http.Header, body []byte) (int, string, error) {
		request, err := http.NewRequestWithContext(ctx, http.MethodPost, rawURL, bytes.NewReader(body))
		if err != nil {
			return 0, "", xerrors.Errorf("failed to create request: %w", err)
		}
		request.Header = header

		response, err := httpClient.Do(request)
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

	type appendResult struct {
		statusCode   int
		responseBody string
		err          error
	}
	type pendingRow struct {
		row    []string
		result chan appendResult
	}
	type spreadsheetQueue struct {
		rows     []pendingRow
		inFlight bool
	}
	type ownerQueue struct {
		spreadsheets map[string]*spreadsheetQueue
		order        []string
		lastAppend   time.Time
	}
	type cachedToken struct {
		accessToken string
		expiry      time.Time
	}
	var pendingMutex sync.Mutex
	owners := map[string]*ownerQueue{}
	var ownerOrder []string
	var tokensMutex sync.Mutex
	tokens := map[string]cachedToken{}

	appendRows := func(owner string, spreadsheetID string, batch []pendingRow) (int, string, error) {
		// https://developers.google.com/workspace/sheets/api/limits
		ctx, cancel := context.WithTimeout(context.Background(), 180*time.Second)
		defer cancel()

		tokensMutex.Lock()
		token, ok := tokens[owner]
		tokensMutex.Unlock()
		if !ok || time.Now().After(token.expiry) {
			accessToken, expiresIn, err := client.AccessTokenFor(ctx, a.TokenArgs, owner)
			if err != nil {
				return 0, "", xerrors.Errorf("failed to get access token of %s: %w", owner, err)
			}
			token = cachedToken{accessToken: accessToken, expiry: time.Now().Add(expiresIn - time.Minute)}
			tokensMutex.Lock()
			tokens[owner] = token
			tokensMutex.Unlock()
		}

		values := make([][]string, 0, len(batch))
		for _, p := range batch {
			values = append(values, p.row)
		}
		body, _ := json.Marshal(map[string]any{"values": values})
		header := http.Header{}
		header.Set("Content-Type", "application/json")
		header.Set("Authorization", "Bearer "+token.accessToken)
		// https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/append
		statusCode, responseBody, err := post(ctx, sheetsClient, drive.SpreadsheetsURL+url.PathEscape(spreadsheetID)+"/values/"+drive.SheetName+":append?valueInputOption=RAW&insertDataOption=INSERT_ROWS", header, body)
		if err == nil && statusCode == http.StatusUnauthorized {
			tokensMutex.Lock()
			delete(tokens, owner)
			tokensMutex.Unlock()
			return 0, "", xerrors.Errorf("access token of %s was rejected: %s", owner, responseBody)
		}
		return statusCode, responseBody, err
	}

	go func() {
		ticker := time.NewTicker(time.Minute / time.Duration(a.SheetsWritesPerMinute))
		defer ticker.Stop()
		for now := range ticker.C {
			pendingMutex.Lock()
			ownerOrder = slices.DeleteFunc(ownerOrder, func(owner string) bool {
				o := owners[owner]
				if len(o.order) > 0 || now.Sub(o.lastAppend) < time.Second {
					return false
				}
				delete(owners, owner)
				return true
			})
			for i, owner := range ownerOrder {
				o := owners[owner]
				// https://developers.google.com/workspace/sheets/api/limits
				if now.Sub(o.lastAppend) < time.Second {
					continue
				}
				j := slices.IndexFunc(o.order, func(spreadsheetID string) bool {
					s := o.spreadsheets[spreadsheetID]
					return len(s.rows) > 0 && !s.inFlight
				})
				if j < 0 {
					continue
				}
				spreadsheetID := o.order[j]
				s := o.spreadsheets[spreadsheetID]
				batch := s.rows
				s.rows = nil
				s.inFlight = true
				o.lastAppend = now
				o.order = append(slices.Delete(o.order, j, j+1), spreadsheetID)
				ownerOrder = append(slices.Delete(ownerOrder, i, i+1), owner)
				go func() {
					statusCode, responseBody, err := appendRows(owner, spreadsheetID, batch)
					pendingMutex.Lock()
					s.inFlight = false
					if len(s.rows) == 0 {
						delete(o.spreadsheets, spreadsheetID)
						o.order = slices.DeleteFunc(o.order, func(id string) bool { return id == spreadsheetID })
					}
					pendingMutex.Unlock()
					for _, p := range batch {
						p.result <- appendResult{statusCode: statusCode, responseBody: responseBody, err: err}
					}
				}()
				break
			}
			pendingMutex.Unlock()
		}
	}()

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

		var statusCode int
		var responseBody string
		switch integration.Type {
		case drive.WebhookIntegration:
			secret, err := encryption.Decrypt(a.EncryptionKey, drive.WebhookSecretInfo, integration.Secret)
			if err != nil {
				log.Printf("failed to decrypt the secret of %s: %+v", integration.Target, err)
				return cloudevents.ResultACK
			}
			// https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md#signature-scheme
			timestamp := strconv.FormatInt(time.Now().Unix(), 10)
			mac := hmac.New(sha256.New, secret)
			_, _ = mac.Write([]byte(event.ID() + "." + timestamp + "."))
			_, _ = mac.Write(eventJSON)
			header := http.Header{}
			header.Set("Content-Type", cloudevents.ApplicationCloudEventsJSON)
			header.Set("webhook-id", event.ID())
			header.Set("webhook-timestamp", timestamp)
			header.Set("webhook-signature", "v1,"+base64.StdEncoding.EncodeToString(mac.Sum(nil)))
			statusCode, responseBody, err = post(ctx, webhookClient, integration.Target, header, eventJSON)
			if err != nil {
				return fmt.Errorf("failed to post to %s: %w", integration.Target, err)
			}
		case drive.SheetsIntegration:
			// https://developers.google.com/workspace/events/guides/events-drive
			var data struct {
				File struct {
					ID string `json:"id"`
				} `json:"file"`
			}
			_ = event.DataAs(&data)
			row := []string{event.Time().Format(time.RFC3339), event.ID(), event.Type(), data.File.ID, string(eventJSON)}

			result := make(chan appendResult, 1)
			pendingMutex.Lock()
			o, ok := owners[r.Owner]
			if !ok {
				o = &ownerQueue{spreadsheets: map[string]*spreadsheetQueue{}}
				owners[r.Owner] = o
				ownerOrder = append(ownerOrder, r.Owner)
			}
			s, ok := o.spreadsheets[integration.Target]
			if !ok {
				s = &spreadsheetQueue{}
				o.spreadsheets[integration.Target] = s
				o.order = append(o.order, integration.Target)
			}
			s.rows = append(s.rows, pendingRow{row: row, result: result})
			pendingMutex.Unlock()

			appended := <-result
			statusCode, responseBody = appended.statusCode, appended.responseBody
			if appended.err != nil {
				return fmt.Errorf("failed to append to %s: %w", integration.Target, appended.err)
			}
		}

		if statusCode >= 300 {
			// https://github.com/knative/specs/blob/main/specs/eventing/data-plane.md
			if statusCode >= 500 || statusCode == http.StatusRequestTimeout || statusCode == http.StatusTooManyRequests {
				return fmt.Errorf("%s %s returned status %d, body=%s", integration.Type, integration.Target, statusCode, responseBody)
			}
			log.Printf("%s %s returned status %d, body=%s", integration.Type, integration.Target, statusCode, responseBody)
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
