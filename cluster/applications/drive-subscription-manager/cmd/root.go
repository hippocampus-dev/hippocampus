package cmd

import (
	"drive-subscription-manager/internal/drive"

	"github.com/spf13/cobra"
)

var Args = drive.DefaultArgs()

func GetRootCmd(args []string) *cobra.Command {
	cmd := &cobra.Command{
		Use:          "drive-subscription-manager",
		SilenceUsage: true,
	}

	cmd.SetArgs(args)

	cmd.AddCommand(serveCmd())
	cmd.AddCommand(dispatchCmd())
	cmd.AddCommand(renewCmd())

	cmd.PersistentFlags().StringVar(
		&Args.Bucket,
		"bucket",
		Args.Bucket,
		"S3 bucket that users and subscriptions are stored in",
	)

	return cmd
}
