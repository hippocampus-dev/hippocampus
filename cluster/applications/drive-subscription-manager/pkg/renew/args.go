package renew

import (
	"drive-subscription-manager/internal/drive"
	"os"
	"time"
)

type Args struct {
	ReauthorizationGracePeriod time.Duration
	*drive.TokenArgs
	*drive.Args
}

func DefaultArgs() *Args {
	a := &Args{
		ReauthorizationGracePeriod: 30 * 24 * time.Hour,
		TokenArgs:                  drive.DefaultTokenArgs(),
		Args:                       drive.DefaultArgs(),
	}
	if v, ok := os.LookupEnv("REAUTHORIZATION_GRACE_PERIOD"); ok {
		if d, err := time.ParseDuration(v); err == nil {
			a.ReauthorizationGracePeriod = d
		}
	}
	return a
}
