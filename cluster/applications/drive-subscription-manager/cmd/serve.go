package cmd

import (
	"drive-subscription-manager/pkg/serve"

	"github.com/spf13/cobra"
	"golang.org/x/xerrors"
)

func serveCmd() *cobra.Command {
	serveArgs := serve.DefaultArgs()

	cmd := &cobra.Command{
		Use:          "serve",
		Short:        "Start the web UI that manages subscriptions and their integrations",
		SilenceUsage: true,
		Args:         cobra.NoArgs,
		RunE: func(cmd *cobra.Command, args []string) error {
			serveArgs.Args = Args
			if err := serve.Run(serveArgs); err != nil {
				return xerrors.Errorf("failed to run serve.Run: %w", err)
			}
			return nil
		},
	}

	cmd.Flags().StringVar(
		&serveArgs.BaseURL,
		"base-url",
		serveArgs.BaseURL,
		"Public URL of this server, used for the OAuth redirect_uri",
	)

	cmd.Flags().StringVar(
		&serveArgs.OAuthBridgePublicURL,
		"oauth-bridge-public-url",
		serveArgs.OAuthBridgePublicURL,
		"URL of oauth-bridge that browsers are redirected to",
	)

	cmd.Flags().StringVar(
		&serveArgs.AllowedDomains,
		"allowed-domains",
		serveArgs.AllowedDomains,
		"Comma-separated Google Workspace or Cloud organization domains whose users may sign in",
	)

	cmd.Flags().StringVar(
		&serveArgs.AllowedEmails,
		"allowed-emails",
		serveArgs.AllowedEmails,
		"Comma-separated email addresses that may sign in",
	)

	cmd.Flags().StringVar(
		&serveArgs.PubsubTopic,
		"pubsub-topic",
		serveArgs.PubsubTopic,
		"Pub/Sub topic that subscriptions publish to, as projects/{project}/topics/{topic}",
	)

	cmd.Flags().StringVar(
		&serveArgs.EventTypes,
		"event-types",
		serveArgs.EventTypes,
		"Comma-separated event types to subscribe to",
	)

	cmd.Flags().StringVar(
		&serveArgs.Namespace,
		"namespace",
		serveArgs.Namespace,
		"Namespace that Triggers delivering to integrations are kept in; Triggers are not managed when empty",
	)

	cmd.Flags().StringVar(
		&serveArgs.Broker,
		"broker",
		serveArgs.Broker,
		"Broker that Triggers subscribe to",
	)

	cmd.Flags().StringVar(
		&serveArgs.DispatchService,
		"dispatch-service",
		serveArgs.DispatchService,
		"Service that runs the dispatch subcommand",
	)

	cmd.Flags().DurationVar(
		&serveArgs.SyncInterval,
		"sync-interval",
		serveArgs.SyncInterval,
		"Interval at which Triggers are reconciled with the stored subscriptions",
	)

	cmd.Flags().DurationVar(
		&serveArgs.TerminationGracePeriod,
		"termination-grace-period",
		serveArgs.TerminationGracePeriod,
		"The duration the application needs to terminate gracefully",
	)

	cmd.Flags().IntVar(
		&serveArgs.Port,
		"port",
		serveArgs.Port,
		"Server port",
	)

	cmd.Flags().DurationVar(
		&serveArgs.Lameduck,
		"lameduck",
		serveArgs.Lameduck,
		"A period that explicitly asks clients to stop sending requests, although the backend task is listening on that port and can provide the service",
	)

	cmd.Flags().BoolVar(
		&serveArgs.KeepAlive,
		"http-keepalive",
		serveArgs.KeepAlive,
		"Enable HTTP keep-alive",
	)

	cmd.Flags().StringVar(
		&serveArgs.OAuthBridgeURL,
		"oauth-bridge-url",
		serveArgs.OAuthBridgeURL,
		"URL of oauth-bridge used for token requests",
	)

	cmd.Flags().StringVar(
		&serveArgs.EncryptionKey,
		"encryption-key",
		serveArgs.EncryptionKey,
		"Key material that refresh tokens and cookies are encrypted with",
	)

	if f := cmd.Flags().Lookup("encryption-key"); f != nil {
		f.DefValue = "********"
	}

	return cmd
}
