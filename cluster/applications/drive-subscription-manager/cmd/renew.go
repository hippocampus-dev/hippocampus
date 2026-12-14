package cmd

import (
	"drive-subscription-manager/pkg/renew"

	"github.com/spf13/cobra"
	"golang.org/x/xerrors"
)

func renewCmd() *cobra.Command {
	renewArgs := renew.DefaultArgs()

	cmd := &cobra.Command{
		Use:          "renew",
		Short:        "Extend every subscription to its maximum lifetime",
		SilenceUsage: true,
		Args:         cobra.NoArgs,
		RunE: func(cmd *cobra.Command, args []string) error {
			renewArgs.Args = Args
			if err := renew.Run(renewArgs); err != nil {
				return xerrors.Errorf("failed to run renew.Run: %w", err)
			}
			return nil
		},
	}

	cmd.Flags().StringVar(
		&renewArgs.OAuthBridgeURL,
		"oauth-bridge-url",
		renewArgs.OAuthBridgeURL,
		"URL of oauth-bridge used for token requests",
	)

	cmd.Flags().StringVar(
		&renewArgs.EncryptionKey,
		"encryption-key",
		renewArgs.EncryptionKey,
		"Key material that refresh tokens are encrypted with",
	)

	if f := cmd.Flags().Lookup("encryption-key"); f != nil {
		f.DefValue = "********"
	}

	return cmd
}
