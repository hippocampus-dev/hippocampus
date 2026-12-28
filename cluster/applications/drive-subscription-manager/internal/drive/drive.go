package drive

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"

	"drive-subscription-manager/internal/encryption"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/s3"
	"github.com/aws/aws-sdk-go-v2/service/s3/types"
	"golang.org/x/xerrors"
)

const (
	WorkspaceEventsURL = "https://workspaceevents.googleapis.com/v1"
	// Drive events arrive without the leading "//" that https://developers.google.com/workspace/events shows for source
	SubscriptionSource  = "workspaceevents.googleapis.com/"
	RefreshTokenInfo    = "drive-subscription-manager:refresh-token"
	UsersPrefix         = "users/"
	subscriptionsPrefix = "subscriptions/"
	IntegrationsPath    = "/integrations/"
	SheetsIntegration   = "sheets"
	SpreadsheetsURL     = "https://sheets.googleapis.com/v4/spreadsheets/"
	SpreadsheetsScope   = "https://www.googleapis.com/auth/spreadsheets"
	SheetName           = "events"
	SheetMaxRows        = 10000
	WebhookIntegration  = "webhook"
	WebhookSecretInfo   = "drive-subscription-manager:webhook-secret"
	DefaultEventTypes   = "google.workspace.drive.file.v3.created,google.workspace.drive.file.v3.moved,google.workspace.drive.file.v3.contentChanged,google.workspace.drive.file.v3.renamed,google.workspace.drive.file.v3.trashed,google.workspace.drive.file.v3.untrashed,google.workspace.drive.file.v3.deleted"
)

type TokenResponse struct {
	AccessToken  string `json:"access_token"`
	RefreshToken string `json:"refresh_token"`
	Scope        string `json:"scope"`
	ExpiresIn    int    `json:"expires_in"`
}

type NotificationEndpoint struct {
	PubsubTopic string `json:"pubsubTopic"`
}

type PayloadOptions struct {
	IncludeResource bool `json:"includeResource"`
}

type DriveOptions struct {
	IncludeDescendants bool `json:"includeDescendants"`
}

type Subscription struct {
	Name                 string                `json:"name,omitempty"`
	TargetResource       string                `json:"targetResource,omitempty"`
	EventTypes           []string              `json:"eventTypes,omitempty"`
	NotificationEndpoint *NotificationEndpoint `json:"notificationEndpoint,omitempty"`
	PayloadOptions       *PayloadOptions       `json:"payloadOptions,omitempty"`
	DriveOptions         *DriveOptions         `json:"driveOptions,omitempty"`
	TTL                  string                `json:"ttl,omitempty"`
	State                string                `json:"state,omitempty"`
	SuspensionReason     string                `json:"suspensionReason,omitempty"`
}

type Operation struct {
	Name     string          `json:"name"`
	Done     bool            `json:"done"`
	Error    json.RawMessage `json:"error"`
	Response Subscription    `json:"response"`
}

type User struct {
	Email                        string    `json:"email"`
	RefreshToken                 []byte    `json:"refreshToken"`
	ReauthorizationRequiredSince time.Time `json:"reauthorizationRequiredSince"`
}

type Integration struct {
	Type   string `json:"type"`
	Target string `json:"target"`
	Secret []byte `json:"secret,omitempty"`
}

type Record struct {
	Name         string        `json:"name"`
	Owner        string        `json:"owner"`
	FolderID     string        `json:"folderId"`
	EventTypes   []string      `json:"eventTypes"`
	PubsubTopic  string        `json:"pubsubTopic"`
	State        string        `json:"state"`
	Integrations []Integration `json:"integrations"`
}

type APIError struct {
	StatusCode int
	Body       string
}

func (e *APIError) Error() string {
	return fmt.Sprintf("status=%d, body=%s", e.StatusCode, e.Body)
}

type ReauthorizationRequiredError struct {
	Since time.Time
	Err   error
}

func (e *ReauthorizationRequiredError) Error() string {
	return fmt.Sprintf("reauthorization required since %s: %v", e.Since.Format(time.RFC3339), e.Err)
}

func Hash(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:8])
}

func (i Integration) Hash() string {
	return Hash(i.Type + " " + i.Target)
}

type Client struct {
	s3Client *s3.Client
	args     *Args
}

func NewClient(ctx context.Context, a *Args) (*Client, error) {
	http.DefaultTransport.(*http.Transport).MaxIdleConnsPerHost = http.DefaultTransport.(*http.Transport).MaxIdleConns

	var optsFunc []func(*config.LoadOptions) error

	s3EndpointUrl, ok := os.LookupEnv("S3_ENDPOINT_URL")
	if ok {
		resolver := aws.EndpointResolverWithOptionsFunc(func(service string, region string, options ...interface{}) (aws.Endpoint, error) {
			return aws.Endpoint{
				URL:               s3EndpointUrl,
				HostnameImmutable: true,
			}, nil
		})
		optsFunc = append(optsFunc, config.WithEndpointResolverWithOptions(resolver))
	}

	c, err := config.LoadDefaultConfig(ctx, optsFunc...)
	if err != nil {
		return nil, xerrors.Errorf("failed to load configuration: %w", err)
	}
	s3Client := s3.NewFromConfig(c, func(o *s3.Options) {
		o.UsePathStyle = true
	})

	return &Client{s3Client: s3Client, args: a}, nil
}

func (c *Client) GetObject(ctx context.Context, key string, v any) (bool, error) {
	output, err := c.s3Client.GetObject(ctx, &s3.GetObjectInput{
		Bucket: aws.String(c.args.Bucket),
		Key:    aws.String(key),
	})
	var noSuchKey *types.NoSuchKey
	if errors.As(err, &noSuchKey) {
		return false, nil
	}
	if err != nil {
		return false, xerrors.Errorf("failed to get %s: %w", key, err)
	}
	defer func() {
		_ = output.Body.Close()
	}()

	if err := json.NewDecoder(output.Body).Decode(v); err != nil {
		return false, xerrors.Errorf("failed to decode %s: %w", key, err)
	}
	return true, nil
}

func (c *Client) PutObject(ctx context.Context, key string, v any) error {
	body, err := json.Marshal(v)
	if err != nil {
		return xerrors.Errorf("failed to marshal %s: %w", key, err)
	}
	if _, err := c.s3Client.PutObject(ctx, &s3.PutObjectInput{
		Bucket:      aws.String(c.args.Bucket),
		Key:         aws.String(key),
		Body:        bytes.NewReader(body),
		ContentType: aws.String("application/json"),
	}); err != nil {
		return xerrors.Errorf("failed to put %s: %w", key, err)
	}
	return nil
}

func (c *Client) DeleteObject(ctx context.Context, key string) error {
	if _, err := c.s3Client.DeleteObject(ctx, &s3.DeleteObjectInput{
		Bucket: aws.String(c.args.Bucket),
		Key:    aws.String(key),
	}); err != nil {
		return xerrors.Errorf("failed to delete %s: %w", key, err)
	}
	return nil
}

func (c *Client) ListRecords(ctx context.Context) ([]Record, error) {
	var records []Record
	paginator := s3.NewListObjectsV2Paginator(c.s3Client, &s3.ListObjectsV2Input{
		Bucket: aws.String(c.args.Bucket),
		Prefix: aws.String(subscriptionsPrefix),
	})
	for paginator.HasMorePages() {
		page, err := paginator.NextPage(ctx)
		if err != nil {
			return nil, xerrors.Errorf("failed to list subscriptions: %w", err)
		}
		for _, object := range page.Contents {
			var r Record
			found, err := c.GetObject(ctx, aws.ToString(object.Key), &r)
			if err != nil {
				return nil, xerrors.Errorf("failed to get subscription: %w", err)
			}
			if found {
				records = append(records, r)
			}
		}
	}
	return records, nil
}

func RequestToken(ctx context.Context, t *TokenArgs, form url.Values) (*TokenResponse, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, t.OAuthBridgeURL+"/token", strings.NewReader(form.Encode()))
	if err != nil {
		return nil, xerrors.Errorf("failed to create token request: %w", err)
	}
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return nil, xerrors.Errorf("failed to request token: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	if response.StatusCode >= 400 {
		body, _ := io.ReadAll(response.Body)
		return nil, xerrors.Errorf("failed to request token: %w", &APIError{StatusCode: response.StatusCode, Body: string(body)})
	}

	var token TokenResponse
	if err := json.NewDecoder(response.Body).Decode(&token); err != nil {
		return nil, xerrors.Errorf("failed to decode token response: %w", err)
	}

	return &token, nil
}

func (c *Client) AccessTokenFor(ctx context.Context, t *TokenArgs, sub string) (string, time.Duration, error) {
	var u User
	found, err := c.GetObject(ctx, UsersPrefix+sub+".json", &u)
	if err != nil {
		return "", 0, xerrors.Errorf("failed to get user: %w", err)
	}
	if !found {
		return "", 0, xerrors.Errorf("user %s is not registered", sub)
	}

	refreshToken, err := encryption.Decrypt(t.EncryptionKey, RefreshTokenInfo, u.RefreshToken)
	if err != nil {
		return "", 0, xerrors.Errorf("failed to decrypt refresh token: %w", err)
	}

	token, err := RequestToken(ctx, t, url.Values{
		"grant_type":    {"refresh_token"},
		"refresh_token": {string(refreshToken)},
	})
	var e *APIError
	var body struct {
		Error string `json:"error"`
	}
	// https://www.rfc-editor.org/rfc/rfc6749#section-5.2
	rejected := errors.As(err, &e) && json.Unmarshal([]byte(e.Body), &body) == nil && body.Error == "invalid_grant"
	since := u.ReauthorizationRequiredSince
	if rejected && since.IsZero() {
		since = time.Now()
	}
	if err == nil {
		since = time.Time{}
	}
	if !since.Equal(u.ReauthorizationRequiredSince) {
		u.ReauthorizationRequiredSince = since
		if err := c.PutObject(ctx, UsersPrefix+sub+".json", u); err != nil {
			log.Printf("failed to record reauthorization required: %+v", err)
		}
	}
	if rejected {
		return "", 0, xerrors.Errorf("failed to refresh access token: %w", &ReauthorizationRequiredError{Since: since, Err: err})
	}
	if err != nil {
		return "", 0, xerrors.Errorf("failed to refresh access token: %w", err)
	}

	return token.AccessToken, time.Duration(token.ExpiresIn) * time.Second, nil
}

func CallGoogle(ctx context.Context, accessToken string, method string, rawURL string, in any, out any) error {
	var body io.Reader
	if in != nil {
		b, err := json.Marshal(in)
		if err != nil {
			return xerrors.Errorf("failed to marshal request: %w", err)
		}
		body = bytes.NewReader(b)
	}

	request, err := http.NewRequestWithContext(ctx, method, rawURL, body)
	if err != nil {
		return xerrors.Errorf("failed to create request: %w", err)
	}
	request.Header.Set("Authorization", "Bearer "+accessToken)
	if in != nil {
		request.Header.Set("Content-Type", "application/json")
	}

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return xerrors.Errorf("failed to call %s %s: %w", method, rawURL, err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	if response.StatusCode >= 400 {
		b, _ := io.ReadAll(response.Body)
		return xerrors.Errorf("failed to call %s %s: %w", method, rawURL, &APIError{StatusCode: response.StatusCode, Body: string(b)})
	}

	if out == nil {
		return nil
	}
	if err := json.NewDecoder(response.Body).Decode(out); err != nil {
		return xerrors.Errorf("failed to decode response of %s %s: %w", method, rawURL, err)
	}

	return nil
}

func WaitOperation(ctx context.Context, accessToken string, op Operation) (*Subscription, error) {
	// https://google.aip.dev/151
	for i := 0; !op.Done; i++ {
		if i >= 30 {
			return nil, xerrors.Errorf("operation %s did not finish", op.Name)
		}
		time.Sleep(time.Second)
		if err := CallGoogle(ctx, accessToken, http.MethodGet, WorkspaceEventsURL+"/"+op.Name, nil, &op); err != nil {
			return nil, xerrors.Errorf("failed to get operation: %w", err)
		}
	}
	if len(op.Error) > 0 {
		return nil, xerrors.Errorf("operation %s failed: %s", op.Name, string(op.Error))
	}
	return &op.Response, nil
}

func CreateSubscription(ctx context.Context, accessToken string, folderID string, eventTypes []string, pubsubTopic string) (*Subscription, error) {
	in := Subscription{
		TargetResource:       "//drive.googleapis.com/files/" + folderID,
		EventTypes:           eventTypes,
		NotificationEndpoint: &NotificationEndpoint{PubsubTopic: pubsubTopic},
		PayloadOptions:       &PayloadOptions{IncludeResource: false},
		DriveOptions:         &DriveOptions{IncludeDescendants: true},
	}

	var op Operation
	if err := CallGoogle(ctx, accessToken, http.MethodPost, WorkspaceEventsURL+"/subscriptions", in, &op); err != nil {
		return nil, xerrors.Errorf("failed to create subscription: %w", err)
	}
	return WaitOperation(ctx, accessToken, op)
}
