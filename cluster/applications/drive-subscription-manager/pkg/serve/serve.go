package serve

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"html/template"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"regexp"
	"runtime/debug"
	"slices"
	"strings"
	"syscall"
	"time"

	"drive-subscription-manager/internal/drive"
	"drive-subscription-manager/internal/encryption"

	"github.com/go-playground/validator/v10"
	"golang.org/x/xerrors"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"
	"k8s.io/apimachinery/pkg/runtime/schema"
	"k8s.io/client-go/dynamic"
	"k8s.io/client-go/rest"
)

const (
	userinfoURL        = "https://openidconnect.googleapis.com/v1/userinfo"
	driveMetadataScope = "https://www.googleapis.com/auth/drive.metadata"
	scope              = "openid email " + driveMetadataScope + " " + drive.SpreadsheetsScope
	driveFilesURL      = "https://www.googleapis.com/drive/v3/files/"
	spreadsheetType    = "application/vnd.google-apps.spreadsheet"
	sessionInfo        = "drive-subscription-manager:session"
	loginInfo          = "drive-subscription-manager:login"
	sessionCookieName  = "drive-subscription-manager-session"
	loginCookieName    = "drive-subscription-manager-login"
	sessionTTL         = 24 * time.Hour
	loginTTL           = 10 * time.Minute
	managedByLabel     = "app.kubernetes.io/managed-by"
	managedBy          = "drive-subscription-manager"
)

type userinfo struct {
	Sub           string `json:"sub"`
	Email         string `json:"email"`
	EmailVerified bool   `json:"email_verified"`
	HostedDomain  string `json:"hd"`
}

type session struct {
	Sub    string    `json:"sub"`
	Expiry time.Time `json:"expiry"`
}

type login struct {
	State        string    `json:"state"`
	CodeVerifier string    `json:"codeVerifier"`
	Expiry       time.Time `json:"expiry"`
}

var (
	folderURLPattern      = regexp.MustCompile(`^https://drive\.google\.com/drive/(?:u/\d+/)?folders/([A-Za-z0-9_-]+)`)
	spreadsheetURLPattern = regexp.MustCompile(`^https://docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]+)`)
)

func driveID(rawURL string, urlPattern *regexp.Regexp) (string, bool) {
	m := urlPattern.FindStringSubmatch(strings.TrimSpace(rawURL))
	if m == nil {
		return "", false
	}
	return m[1], true
}

var triggerResource = schema.GroupVersionResource{Group: "eventing.knative.dev", Version: "v1", Resource: "triggers"}

func randomString() (string, error) {
	b := make([]byte, 32)
	if _, err := rand.Read(b); err != nil {
		return "", xerrors.Errorf("failed to generate random bytes: %w", err)
	}
	return base64.RawURLEncoding.EncodeToString(b), nil
}

func seal(encryptionKey string, info string, v any) (string, error) {
	plaintext, err := json.Marshal(v)
	if err != nil {
		return "", xerrors.Errorf("failed to marshal: %w", err)
	}
	encrypted, err := encryption.Encrypt(encryptionKey, info, plaintext)
	if err != nil {
		return "", xerrors.Errorf("failed to encrypt: %w", err)
	}
	return base64.RawURLEncoding.EncodeToString(encrypted), nil
}

func unseal(encryptionKey string, info string, sealed string, v any) error {
	encrypted, err := base64.RawURLEncoding.DecodeString(sealed)
	if err != nil {
		return xerrors.Errorf("failed to decode: %w", err)
	}
	plaintext, err := encryption.Decrypt(encryptionKey, info, encrypted)
	if err != nil {
		return xerrors.Errorf("failed to decrypt: %w", err)
	}
	if err := json.Unmarshal(plaintext, v); err != nil {
		return xerrors.Errorf("failed to unmarshal: %w", err)
	}
	return nil
}

var indexTemplate = template.Must(template.New("index").Parse(`<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>drive-subscription-manager</title></head>
<body>
{{if .Email}}
<p>{{.Email}}</p>
{{if .ReauthorizationRequired}}<p>Authorization expired. <a href="/login">Sign in again</a> to keep receiving events.</p>{{end}}
<table>
<tr><th>Folder</th><th>Subscription</th><th>Events</th><th>State</th><th>Integrations</th><th></th></tr>
{{range $i, $subscription := .Subscriptions}}
<tr>
<td>{{$subscription.FolderID}}</td><td>{{$subscription.Name}}</td><td>{{range $subscription.EventTypes}}{{.}}<br>{{end}}</td><td>{{$subscription.State}}</td>
<td>
<table>
{{range $integration := $subscription.Integrations}}<tr><td>{{$integration.Type}}</td><td>{{$integration.Target}}{{with index $.WebhookSecrets $subscription.Name $integration.Hash}}<br>{{.}}{{end}}</td><td><form method="post" action="/subscriptions/integrations/delete"><input type="hidden" name="name" value="{{$subscription.Name}}"><input type="hidden" name="type" value="{{$integration.Type}}"><input type="hidden" name="target" value="{{$integration.Target}}"><button type="submit">Remove</button></form></td></tr>
{{end}}<tr><td><select name="type" form="integration-{{$i}}"><option value="sheets">Google Sheets</option><option value="webhook">Webhook</option></select></td><td><input name="target" form="integration-{{$i}}" placeholder="https://docs.google.com/spreadsheets/d/... or https://..." required></td><td><form id="integration-{{$i}}" method="post" action="/subscriptions/integrations"><input type="hidden" name="name" value="{{$subscription.Name}}"><button type="submit">Add</button></form></td></tr>
</table>
</td>
<td><form method="post" action="/subscriptions/delete"><input type="hidden" name="name" value="{{$subscription.Name}}"><button type="submit">Delete</button></form></td>
</tr>
{{end}}
</table>
<form id="subscribe" method="post" action="/subscriptions"></form>
<table>
<tr><th>Folder</th><td><input name="folder_url" form="subscribe" placeholder="https://drive.google.com/drive/folders/..." required></td></tr>
<tr><th>Events</th><td><label><input type="checkbox" checked onchange="for (const c of document.querySelectorAll('input[form=subscribe][name=event_types]')) c.checked = this.checked">Select all</label><br>
{{range .EventTypes}}<label><input type="checkbox" name="event_types" form="subscribe" value="{{.}}" checked>{{.}}</label><br>{{end}}</td></tr>
<tr><th></th><td><button type="submit" form="subscribe">Subscribe</button></td></tr>
</table>
{{else}}
<p><a href="/login">Sign in with Google</a></p>
{{end}}
</body>
</html>
`))

func Run(a *Args) error {
	if err := validator.New().Struct(a); err != nil {
		return xerrors.Errorf("invalid arguments: %w", err)
	}

	client, err := drive.NewClient(context.Background(), a.Args)
	if err != nil {
		return xerrors.Errorf("failed to create client: %w", err)
	}

	baseURL := strings.TrimRight(a.BaseURL, "/")
	redirectURI := baseURL + "/callback"

	var dynamicClient dynamic.Interface
	if a.Namespace != "" {
		kubeConfig, err := rest.InClusterConfig()
		if err != nil {
			return xerrors.Errorf("failed to load in-cluster configuration: %w", err)
		}
		dynamicClient, err = dynamic.NewForConfig(kubeConfig)
		if err != nil {
			return xerrors.Errorf("failed to create kubernetes dynamic client: %w", err)
		}
	}

	syncNow := func(ctx context.Context) {
		if dynamicClient == nil {
			return
		}
		triggers := dynamicClient.Resource(triggerResource).Namespace(a.Namespace)

		existing, err := triggers.List(ctx, metav1.ListOptions{LabelSelector: managedByLabel + "=" + managedBy})
		if err != nil {
			log.Printf("failed to list triggers: %+v", err)
			return
		}
		records, err := client.ListRecords(ctx)
		if err != nil {
			log.Printf("%+v", err)
			return
		}

		desired := map[string]bool{}
		for _, r := range records {
			for _, integration := range r.Integrations {
				name := "integration-" + drive.Hash(r.Name+" "+integration.Hash())
				desired[name] = true

				trigger := &unstructured.Unstructured{Object: map[string]any{
					"apiVersion": "eventing.knative.dev/v1",
					"kind":       "Trigger",
					"metadata": map[string]any{
						"name":      name,
						"namespace": a.Namespace,
						"labels":    map[string]any{managedByLabel: managedBy},
					},
					"spec": map[string]any{
						"broker": a.Broker,
						"filter": map[string]any{"attributes": map[string]any{"source": drive.SubscriptionSource + r.Name}},
						// Sheets API writes are limited per minute: https://developers.google.com/workspace/sheets/api/limits
						"delivery": map[string]any{"retry": int64(6), "backoffPolicy": "exponential", "backoffDelay": "PT10S"},
						"subscriber": map[string]any{
							"ref": map[string]any{"apiVersion": "v1", "kind": "Service", "name": a.DispatchService},
							"uri": drive.IntegrationsPath + integration.Hash(),
						},
					},
				}}
				if _, err := triggers.Apply(ctx, name, trigger, metav1.ApplyOptions{FieldManager: managedBy, Force: true}); err != nil {
					log.Printf("failed to apply trigger %s: %+v", name, err)
				}
			}
		}

		for _, item := range existing.Items {
			if desired[item.GetName()] {
				continue
			}
			if err := triggers.Delete(ctx, item.GetName(), metav1.DeleteOptions{}); err != nil && !apierrors.IsNotFound(err) {
				log.Printf("failed to delete trigger %s: %+v", item.GetName(), err)
			}
		}
	}

	go func() {
		for {
			syncNow(context.Background())
			time.Sleep(a.SyncInterval)
		}
	}()

	sessionUser := func(r *http.Request) string {
		cookie, err := r.Cookie(sessionCookieName)
		if err != nil {
			return ""
		}
		var s session
		if err := unseal(a.EncryptionKey, sessionInfo, cookie.Value, &s); err != nil || time.Now().After(s.Expiry) {
			return ""
		}
		return s.Sub
	}

	ownedRecord := func(r *http.Request, sub string) (*drive.Record, error) {
		name := r.FormValue("name")
		var stored drive.Record
		found, err := client.GetObject(r.Context(), name+".json", &stored)
		if err != nil {
			return nil, xerrors.Errorf("failed to get subscription: %w", err)
		}
		if !found || stored.Owner != sub {
			return nil, nil
		}
		return &stored, nil
	}

	mux := http.NewServeMux()

	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		data := struct {
			Email                   string
			ReauthorizationRequired bool
			Subscriptions           []drive.Record
			WebhookSecrets          map[string]map[string]string
			EventTypes              []string
		}{WebhookSecrets: map[string]map[string]string{}, EventTypes: strings.Split(a.EventTypes, ",")}

		if sub := sessionUser(r); sub != "" {
			var u drive.User
			if _, err := client.GetObject(r.Context(), drive.UsersPrefix+sub+".json", &u); err != nil {
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
				return
			}
			data.Email = u.Email
			data.ReauthorizationRequired = !u.ReauthorizationRequiredSince.IsZero()

			records, err := client.ListRecords(r.Context())
			if err != nil {
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
				return
			}
			for _, stored := range records {
				if stored.Owner != sub {
					continue
				}
				data.Subscriptions = append(data.Subscriptions, stored)
				data.WebhookSecrets[stored.Name] = map[string]string{}
				for _, integration := range stored.Integrations {
					if integration.Secret == nil {
						continue
					}
					secret, err := encryption.Decrypt(a.EncryptionKey, drive.WebhookSecretInfo, integration.Secret)
					if err != nil {
						log.Printf("%+v", err)
						http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
						return
					}
					// https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md#signature-scheme
					data.WebhookSecrets[stored.Name][integration.Hash()] = "whsec_" + base64.StdEncoding.EncodeToString(secret)
				}
			}
		}

		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		if err := indexTemplate.Execute(w, data); err != nil {
			log.Printf("failed to render index: %+v", err)
		}
	})

	// https://www.rfc-editor.org/rfc/rfc7636
	mux.HandleFunc("GET /login", func(w http.ResponseWriter, r *http.Request) {
		state, err := randomString()
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		codeVerifier, err := randomString()
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}

		sealed, err := seal(a.EncryptionKey, loginInfo, login{State: state, CodeVerifier: codeVerifier, Expiry: time.Now().Add(loginTTL)})
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		http.SetCookie(w, &http.Cookie{
			Name:     loginCookieName,
			Value:    sealed,
			Path:     "/callback",
			MaxAge:   int(loginTTL.Seconds()),
			Secure:   true,
			HttpOnly: true,
			SameSite: http.SameSiteLaxMode,
		})

		challenge := sha256.Sum256([]byte(codeVerifier))
		query := url.Values{
			"response_type":         {"code"},
			"redirect_uri":          {redirectURI},
			"scope":                 {scope},
			"state":                 {state},
			"code_challenge":        {base64.RawURLEncoding.EncodeToString(challenge[:])},
			"code_challenge_method": {"S256"},
		}
		http.Redirect(w, r, a.OAuthBridgePublicURL+"/authorize?"+query.Encode(), http.StatusFound)
	})

	mux.HandleFunc("GET /callback", func(w http.ResponseWriter, r *http.Request) {
		query := r.URL.Query()
		if query.Get("error") != "" {
			http.Error(w, http.StatusText(http.StatusForbidden), http.StatusForbidden)
			return
		}

		cookie, err := r.Cookie(loginCookieName)
		if err != nil {
			http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
			return
		}
		http.SetCookie(w, &http.Cookie{Name: loginCookieName, Path: "/callback", MaxAge: -1, Secure: true, HttpOnly: true, SameSite: http.SameSiteLaxMode})

		var l login
		if err := unseal(a.EncryptionKey, loginInfo, cookie.Value, &l); err != nil || time.Now().After(l.Expiry) || l.State != query.Get("state") {
			http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
			return
		}

		token, err := drive.RequestToken(r.Context(), a.TokenArgs, url.Values{
			"grant_type":    {"authorization_code"},
			"code":          {query.Get("code")},
			"redirect_uri":  {redirectURI},
			"code_verifier": {l.CodeVerifier},
		})
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}

		var info userinfo
		if err := drive.CallGoogle(r.Context(), token.AccessToken, http.MethodGet, userinfoURL, nil, &info); err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}
		// https://developers.google.com/identity/openid-connect/openid-connect#an-id-tokens-payload
		allowed := (info.HostedDomain != "" && slices.Contains(strings.Split(a.AllowedDomains, ","), info.HostedDomain)) || slices.Contains(strings.Split(a.AllowedEmails, ","), info.Email)
		if !info.EmailVerified || !allowed {
			http.Error(w, http.StatusText(http.StatusForbidden), http.StatusForbidden)
			return
		}
		// https://developers.google.com/identity/protocols/oauth2/resources/granular-permissions
		granted := strings.Fields(token.Scope)
		if !slices.Contains(granted, driveMetadataScope) || !slices.Contains(granted, drive.SpreadsheetsScope) {
			http.Error(w, "Allow access to Google Drive metadata and Google Sheets to sign in", http.StatusForbidden)
			return
		}

		if token.RefreshToken != "" {
			encrypted, err := encryption.Encrypt(a.EncryptionKey, drive.RefreshTokenInfo, []byte(token.RefreshToken))
			if err != nil {
				log.Printf("failed to encrypt refresh token: %+v", err)
				http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
				return
			}
			if err := client.PutObject(r.Context(), drive.UsersPrefix+info.Sub+".json", drive.User{Email: info.Email, RefreshToken: encrypted}); err != nil {
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
				return
			}
		}

		sealed, err := seal(a.EncryptionKey, sessionInfo, session{Sub: info.Sub, Expiry: time.Now().Add(sessionTTL)})
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		http.SetCookie(w, &http.Cookie{
			Name:     sessionCookieName,
			Value:    sealed,
			Path:     "/",
			MaxAge:   int(sessionTTL.Seconds()),
			Secure:   true,
			HttpOnly: true,
			SameSite: http.SameSiteLaxMode,
		})
		http.Redirect(w, r, "/", http.StatusFound)
	})

	mux.HandleFunc("POST /subscriptions", func(w http.ResponseWriter, r *http.Request) {
		sub := sessionUser(r)
		if sub == "" {
			http.Error(w, http.StatusText(http.StatusUnauthorized), http.StatusUnauthorized)
			return
		}

		folderID, ok := driveID(r.FormValue("folder_url"), folderURLPattern)
		if !ok {
			http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
			return
		}

		eventTypes := slices.DeleteFunc(strings.Split(a.EventTypes, ","), func(eventType string) bool {
			return !slices.Contains(r.Form["event_types"], eventType)
		})
		if len(eventTypes) == 0 {
			http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
			return
		}

		accessToken, _, err := client.AccessTokenFor(r.Context(), a.TokenArgs, sub)
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}

		ctx := context.WithoutCancel(r.Context())

		recordedEventTypes := eventTypes
		created, err := drive.CreateSubscription(ctx, accessToken, folderID, eventTypes, a.PubsubTopic)
		var e *drive.APIError
		// https://developers.google.com/workspace/events/reference/rest/v1/subscriptions#Subscription.FIELDS.target_resource
		if errors.As(err, &e) && e.StatusCode == http.StatusConflict {
			var existing struct {
				Subscriptions []drive.Subscription `json:"subscriptions"`
			}
			// https://developers.google.com/workspace/events/reference/rest/v1/subscriptions/list
			var conditions []string
			for _, eventType := range strings.Split(a.EventTypes, ",") {
				conditions = append(conditions, fmt.Sprintf(`event_types:"%s"`, eventType))
			}
			filter := url.Values{"filter": {fmt.Sprintf(`(%s) AND target_resource="//drive.googleapis.com/files/%s"`, strings.Join(conditions, " OR "), folderID)}}
			if err := drive.CallGoogle(ctx, accessToken, http.MethodGet, drive.WorkspaceEventsURL+"/subscriptions?"+filter.Encode(), nil, &existing); err != nil {
				log.Printf("failed to find the existing subscription of %s: %+v", folderID, err)
			} else if len(existing.Subscriptions) > 0 {
				created, err = &existing.Subscriptions[0], nil
				recordedEventTypes = created.EventTypes
			}
		}
		if err != nil {
			if errors.As(err, &e) && e.StatusCode < 500 {
				http.Error(w, e.Body, e.StatusCode)
				return
			}
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}

		var stored drive.Record
		found, err := client.GetObject(ctx, created.Name+".json", &stored)
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		// https://developers.google.com/workspace/events/reference/rest/v1/subscriptions#Subscription.FIELDS.event_types
		if found && !slices.Equal(slices.Sorted(slices.Values(recordedEventTypes)), slices.Sorted(slices.Values(eventTypes))) {
			http.Error(w, "The folder is already subscribed to other event types, so delete that subscription first", http.StatusConflict)
			return
		}
		if found {
			http.Redirect(w, r, "/", http.StatusSeeOther)
			return
		}

		if err := client.PutObject(ctx, created.Name+".json", drive.Record{Name: created.Name, Owner: sub, FolderID: folderID, EventTypes: recordedEventTypes, PubsubTopic: created.NotificationEndpoint.PubsubTopic}); err != nil {
			log.Printf("%+v", err)
			var op drive.Operation
			if err := drive.CallGoogle(ctx, accessToken, http.MethodDelete, drive.WorkspaceEventsURL+"/"+created.Name, nil, &op); err != nil {
				log.Printf("failed to delete unrecorded %s: %+v", created.Name, err)
			}
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}

		http.Redirect(w, r, "/", http.StatusSeeOther)
	})

	mux.HandleFunc("POST /subscriptions/delete", func(w http.ResponseWriter, r *http.Request) {
		sub := sessionUser(r)
		if sub == "" {
			http.Error(w, http.StatusText(http.StatusUnauthorized), http.StatusUnauthorized)
			return
		}

		stored, err := ownedRecord(r, sub)
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		if stored == nil {
			http.Error(w, http.StatusText(http.StatusNotFound), http.StatusNotFound)
			return
		}

		accessToken, _, err := client.AccessTokenFor(r.Context(), a.TokenArgs, sub)
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}

		ctx := context.WithoutCancel(r.Context())

		var op drive.Operation
		if err := drive.CallGoogle(ctx, accessToken, http.MethodDelete, drive.WorkspaceEventsURL+"/"+stored.Name+"?allowMissing=true", nil, &op); err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}
		if _, err := drive.WaitOperation(ctx, accessToken, op); err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
			return
		}

		if err := client.DeleteObject(ctx, stored.Name+".json"); err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}

		syncNow(ctx)
		http.Redirect(w, r, "/", http.StatusSeeOther)
	})

	mux.HandleFunc("POST /subscriptions/integrations", func(w http.ResponseWriter, r *http.Request) {
		sub := sessionUser(r)
		if sub == "" {
			http.Error(w, http.StatusText(http.StatusUnauthorized), http.StatusUnauthorized)
			return
		}

		var integration drive.Integration
		switch r.FormValue("type") {
		case drive.SheetsIntegration:
			target, ok := driveID(r.FormValue("target"), spreadsheetURLPattern)
			if !ok {
				http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
				return
			}
			integration = drive.Integration{Type: drive.SheetsIntegration, Target: target}
		case drive.WebhookIntegration:
			target, err := url.Parse(strings.TrimSpace(r.FormValue("target")))
			if err != nil || target.Scheme != "https" || target.Host == "" {
				http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
				return
			}
			integration = drive.Integration{Type: drive.WebhookIntegration, Target: target.String()}
		default:
			http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
			return
		}

		stored, err := ownedRecord(r, sub)
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		if stored == nil {
			http.Error(w, http.StatusText(http.StatusNotFound), http.StatusNotFound)
			return
		}

		if integration.Type == drive.SheetsIntegration {
			accessToken, _, err := client.AccessTokenFor(r.Context(), a.TokenArgs, sub)
			if err != nil {
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
				return
			}

			var file struct {
				MimeType     string `json:"mimeType"`
				Capabilities struct {
					CanEdit bool `json:"canEdit"`
				} `json:"capabilities"`
			}
			err = drive.CallGoogle(r.Context(), accessToken, http.MethodGet, driveFilesURL+integration.Target+"?fields=mimeType,capabilities/canEdit&supportsAllDrives=true", nil, &file)
			var e *drive.APIError
			if errors.As(err, &e) && e.StatusCode == http.StatusNotFound {
				http.Error(w, http.StatusText(http.StatusBadRequest), http.StatusBadRequest)
				return
			}
			if err != nil {
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
				return
			}
			if file.MimeType != spreadsheetType || !file.Capabilities.CanEdit {
				http.Error(w, http.StatusText(http.StatusForbidden), http.StatusForbidden)
				return
			}

			// https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/request#AddSheetRequest
			addSheet := map[string]any{"requests": []any{map[string]any{"addSheet": map[string]any{"properties": map[string]any{"title": drive.SheetName}}}}}
			err = drive.CallGoogle(r.Context(), accessToken, http.MethodPost, drive.SpreadsheetsURL+url.PathEscape(integration.Target)+":batchUpdate", addSheet, nil)
			switch {
			case err == nil:
				// https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/update
				header := map[string]any{"values": [][]string{{"time", "id", "type", "file_id", "event"}}}
				if err := drive.CallGoogle(r.Context(), accessToken, http.MethodPut, drive.SpreadsheetsURL+url.PathEscape(integration.Target)+"/values/"+drive.SheetName+"!A1:E1?valueInputOption=RAW", header, nil); err != nil {
					log.Printf("%+v", err)
					http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
					return
				}
			case !(errors.As(err, &e) && strings.Contains(e.Body, "already exists")):
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusBadGateway), http.StatusBadGateway)
				return
			}
		}

		if !slices.ContainsFunc(stored.Integrations, func(i drive.Integration) bool {
			return i.Type == integration.Type && i.Target == integration.Target
		}) {
			if integration.Type == drive.WebhookIntegration {
				// https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md#signature-scheme
				secret := make([]byte, 32)
				if _, err := rand.Read(secret); err != nil {
					log.Printf("%+v", err)
					http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
					return
				}
				integration.Secret, err = encryption.Encrypt(a.EncryptionKey, drive.WebhookSecretInfo, secret)
				if err != nil {
					log.Printf("%+v", err)
					http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
					return
				}
			}
			stored.Integrations = append(stored.Integrations, integration)
			if err := client.PutObject(r.Context(), stored.Name+".json", stored); err != nil {
				log.Printf("%+v", err)
				http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
				return
			}
		}

		syncNow(context.WithoutCancel(r.Context()))
		http.Redirect(w, r, "/", http.StatusSeeOther)
	})

	mux.HandleFunc("POST /subscriptions/integrations/delete", func(w http.ResponseWriter, r *http.Request) {
		sub := sessionUser(r)
		if sub == "" {
			http.Error(w, http.StatusText(http.StatusUnauthorized), http.StatusUnauthorized)
			return
		}

		stored, err := ownedRecord(r, sub)
		if err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}
		if stored == nil {
			http.Error(w, http.StatusText(http.StatusNotFound), http.StatusNotFound)
			return
		}

		stored.Integrations = slices.DeleteFunc(stored.Integrations, func(integration drive.Integration) bool {
			return integration.Type == r.FormValue("type") && integration.Target == r.FormValue("target")
		})
		if err := client.PutObject(r.Context(), stored.Name+".json", stored); err != nil {
			log.Printf("%+v", err)
			http.Error(w, http.StatusText(http.StatusInternalServerError), http.StatusInternalServerError)
			return
		}

		syncNow(context.WithoutCancel(r.Context()))
		http.Redirect(w, r, "/", http.StatusSeeOther)
	})

	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(http.StatusText(http.StatusOK)))
	})

	listener, err := net.Listen("tcp", fmt.Sprintf("0.0.0.0:%d", a.Port))
	if err != nil {
		return xerrors.Errorf("failed to listen: %w", err)
	}

	server := &http.Server{Handler: mux}
	server.SetKeepAlivesEnabled(a.KeepAlive)

	go func() {
		defer func() {
			if err := recover(); err != nil {
				log.Printf("panic: %+v\n%s", err, debug.Stack())
			}
		}()
		if err := server.Serve(listener); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatalf("failed to listen: %+v", err)
		}
	}()

	quit := make(chan os.Signal, 1)
	signal.Notify(quit, syscall.SIGTERM)
	<-quit
	time.Sleep(a.Lameduck)

	ctx, cancel := context.WithTimeout(context.Background(), a.TerminationGracePeriod)
	defer cancel()

	if err := server.Shutdown(ctx); err != nil {
		return xerrors.Errorf("failed to shutdown: %w", err)
	}
	return nil
}
