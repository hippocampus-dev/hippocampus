package renew

import (
	"context"
	"errors"
	"log"
	"net/http"
	"slices"
	"strings"
	"time"

	"drive-subscription-manager/internal/drive"

	"github.com/go-playground/validator/v10"
	"golang.org/x/xerrors"
)

func Run(a *Args) error {
	if err := validator.New().Struct(a); err != nil {
		return xerrors.Errorf("invalid arguments: %w", err)
	}

	ctx := context.Background()

	client, err := drive.NewClient(ctx, a.Args)
	if err != nil {
		return xerrors.Errorf("failed to create client: %w", err)
	}

	records, err := client.ListRecords(ctx)
	if err != nil {
		return xerrors.Errorf("failed to list records: %w", err)
	}

	accessTokens := map[string]string{}
	var failed bool
	for _, r := range records {
		accessToken, ok := accessTokens[r.Owner]
		if !ok {
			accessToken, _, err = client.AccessTokenFor(ctx, a.TokenArgs, r.Owner)
			var reauthorization *drive.ReauthorizationRequiredError
			if errors.As(err, &reauthorization) {
				if time.Since(reauthorization.Since) < a.ReauthorizationGracePeriod {
					log.Printf("failed to renew subscriptions of %s: %+v", r.Owner, err)
					continue
				}
				if err := client.DeleteObject(ctx, r.Name+".json"); err != nil {
					log.Printf("failed to forget %s of %s: %+v", r.Name, r.Owner, err)
					failed = true
				}
				continue
			}
			if err != nil {
				log.Printf("failed to renew subscriptions of %s: %+v", r.Owner, err)
				failed = true
				continue
			}
			accessTokens[r.Owner] = accessToken
		}

		var current drive.Subscription
		err := drive.CallGoogle(ctx, accessToken, http.MethodGet, drive.WorkspaceEventsURL+"/"+r.Name, nil, &current)
		var e *drive.APIError
		if errors.As(err, &e) && e.StatusCode == http.StatusNotFound {
			if slices.ContainsFunc(records, func(other drive.Record) bool {
				return other.Name != r.Name && other.Owner == r.Owner && other.FolderID == r.FolderID
			}) {
				if err := client.DeleteObject(ctx, r.Name+".json"); err != nil {
					log.Printf("failed to forget expired %s: %+v", r.Name, err)
					failed = true
				}
				continue
			}

			// https://developers.google.com/workspace/events/guides/events-lifecycle
			created, err := drive.CreateSubscription(ctx, accessToken, r.FolderID, r.EventTypes, r.PubsubTopic)
			if errors.As(err, &e) && e.StatusCode < 500 && e.StatusCode != http.StatusUnauthorized && e.StatusCode != http.StatusTooManyRequests {
				r.State = "EXPIRED"
				if err := client.PutObject(ctx, r.Name+".json", r); err != nil {
					log.Printf("failed to mark %s expired: %+v", r.Name, err)
				}
				continue
			}
			if err != nil {
				log.Printf("failed to recreate expired %s: %+v", r.Name, err)
				failed = true
				continue
			}

			var replaced drive.Record
			found, err := client.GetObject(ctx, r.Name+".json", &replaced)
			if err != nil || !found {
				if err != nil {
					log.Printf("failed to reread %s: %+v", r.Name, err)
					failed = true
				}
				var op drive.Operation
				if err := drive.CallGoogle(ctx, accessToken, http.MethodDelete, drive.WorkspaceEventsURL+"/"+created.Name, nil, &op); err != nil {
					log.Printf("failed to delete unrecorded %s: %+v", created.Name, err)
				}
				continue
			}
			replaced.Name = created.Name
			replaced.State = ""
			if err := client.PutObject(ctx, created.Name+".json", replaced); err != nil {
				log.Printf("failed to record %s replacing %s: %+v", created.Name, r.Name, err)
				failed = true
				var op drive.Operation
				if err := drive.CallGoogle(ctx, accessToken, http.MethodDelete, drive.WorkspaceEventsURL+"/"+created.Name, nil, &op); err != nil {
					log.Printf("failed to delete unrecorded %s: %+v", created.Name, err)
				}
				continue
			}
			if err := client.DeleteObject(ctx, r.Name+".json"); err != nil {
				log.Printf("failed to forget expired %s: %+v", r.Name, err)
				failed = true
			}
			continue
		}
		if err != nil {
			log.Printf("failed to get %s: %+v", r.Name, err)
			failed = true
			continue
		}

		if state := strings.TrimSpace(current.State + " " + current.SuspensionReason); state != r.State || r.PubsubTopic == "" {
			var latest drive.Record
			found, err := client.GetObject(ctx, r.Name+".json", &latest)
			if err != nil {
				log.Printf("failed to reread %s: %+v", r.Name, err)
			}
			if found {
				latest.State = state
				latest.PubsubTopic = current.NotificationEndpoint.PubsubTopic
				if err := client.PutObject(ctx, r.Name+".json", latest); err != nil {
					log.Printf("failed to record state of %s: %+v", r.Name, err)
				}
			}
		}

		// https://developers.google.com/workspace/events/guides/reactivate-subscription
		if current.SuspensionReason == "USER_AUTHORIZATION_FAILURE" {
			continue
		}

		if current.State == "SUSPENDED" {
			var op drive.Operation
			err := drive.CallGoogle(ctx, accessToken, http.MethodPost, drive.WorkspaceEventsURL+"/"+r.Name+":reactivate", struct{}{}, &op)
			if err == nil {
				_, err = drive.WaitOperation(ctx, accessToken, op)
			}
			if err != nil {
				log.Printf("failed to reactivate %s suspended by %s: %+v", r.Name, current.SuspensionReason, err)
				if current.SuspensionReason != "RESOURCE_DELETED" {
					failed = true
				}
				continue
			}
		}

		var op drive.Operation
		if err := drive.CallGoogle(ctx, accessToken, http.MethodPatch, drive.WorkspaceEventsURL+"/"+r.Name+"?updateMask=ttl", drive.Subscription{TTL: "0s"}, &op); err != nil {
			log.Printf("failed to renew %s: %+v", r.Name, err)
			failed = true
			continue
		}
		if _, err := drive.WaitOperation(ctx, accessToken, op); err != nil {
			log.Printf("failed to renew %s: %+v", r.Name, err)
			failed = true
		}
	}

	if failed {
		return xerrors.New("failed to renew some subscriptions")
	}
	return nil
}
