package renew

import "drive-subscription-manager/internal/drive"

type Args struct {
	*drive.TokenArgs
	*drive.Args
}

func DefaultArgs() *Args {
	return &Args{
		TokenArgs: drive.DefaultTokenArgs(),
		Args:      drive.DefaultArgs(),
	}
}
