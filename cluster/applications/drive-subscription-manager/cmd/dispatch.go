package cmd

import (
	"drive-subscription-manager/pkg/dispatch"

	"github.com/spf13/cobra"
	"golang.org/x/xerrors"
)

func dispatchCmd() *cobra.Command {
	dispatchArgs := dispatch.DefaultArgs()

	cmd := &cobra.Command{
		Use:          "dispatch",
		Short:        "Append each CloudEvent from the Triggers to the integration its Trigger names",
		SilenceUsage: true,
		Args:         cobra.NoArgs,
		RunE: func(cmd *cobra.Command, args []string) error {
			dispatchArgs.Args = Args
			if err := dispatch.Run(dispatchArgs); err != nil {
				return xerrors.Errorf("failed to run dispatch.Run: %w", err)
			}
			return nil
		},
	}

	cmd.Flags().IntVar(
		&dispatchArgs.Port,
		"port",
		dispatchArgs.Port,
		"Server port",
	)

	return cmd
}
