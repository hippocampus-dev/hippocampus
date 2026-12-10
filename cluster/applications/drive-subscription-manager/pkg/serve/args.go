package serve

import (
	"drive-subscription-manager/internal/drive"
	"os"
	"strconv"
	"time"
)

type Args struct {
	BaseURL                string `validate:"required"`
	OAuthBridgePublicURL   string `validate:"required"`
	AllowedDomains         string `validate:"required_without=AllowedEmails"`
	AllowedEmails          string `validate:"required_without=AllowedDomains"`
	PubsubTopic            string `validate:"required"`
	EventTypes             string
	Namespace              string
	Broker                 string
	DispatchService        string
	SyncInterval           time.Duration
	TerminationGracePeriod time.Duration
	Port                   int
	Lameduck               time.Duration
	KeepAlive              bool
	*drive.TokenArgs
	*drive.Args
}

func DefaultArgs() *Args {
	a := &Args{
		BaseURL:                os.Getenv("BASE_URL"),
		OAuthBridgePublicURL:   os.Getenv("OAUTH_BRIDGE_PUBLIC_URL"),
		AllowedDomains:         os.Getenv("ALLOWED_DOMAINS"),
		AllowedEmails:          os.Getenv("ALLOWED_EMAILS"),
		PubsubTopic:            os.Getenv("PUBSUB_TOPIC"),
		EventTypes:             drive.DefaultEventTypes,
		Namespace:              os.Getenv("NAMESPACE"),
		Broker:                 "default",
		DispatchService:        "drive-subscription-manager-dispatch",
		SyncInterval:           1 * time.Minute,
		TerminationGracePeriod: 10 * time.Second,
		Port:                   8080,
		Lameduck:               1 * time.Second,
		KeepAlive:              true,
		TokenArgs:              drive.DefaultTokenArgs(),
		Args:                   drive.DefaultArgs(),
	}
	if v, ok := os.LookupEnv("EVENT_TYPES"); ok {
		a.EventTypes = v
	}
	if v, ok := os.LookupEnv("BROKER"); ok {
		a.Broker = v
	}
	if v, ok := os.LookupEnv("DISPATCH_SERVICE"); ok {
		a.DispatchService = v
	}
	if v, ok := os.LookupEnv("SYNC_INTERVAL"); ok {
		if d, err := time.ParseDuration(v); err == nil {
			a.SyncInterval = d
		}
	}
	if v, ok := os.LookupEnv("TERMINATION_GRACE_PERIOD"); ok {
		if d, err := time.ParseDuration(v); err == nil {
			a.TerminationGracePeriod = d
		}
	}
	if v, ok := os.LookupEnv("PORT"); ok {
		if n, err := strconv.Atoi(v); err == nil {
			a.Port = n
		}
	}
	if v, ok := os.LookupEnv("LAMEDUCK"); ok {
		if d, err := time.ParseDuration(v); err == nil {
			a.Lameduck = d
		}
	}
	if v, ok := os.LookupEnv("HTTP_KEEPALIVE"); ok {
		if b, err := strconv.ParseBool(v); err == nil {
			a.KeepAlive = b
		}
	}
	return a
}
