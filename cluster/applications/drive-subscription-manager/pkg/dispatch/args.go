package dispatch

import (
	"drive-subscription-manager/internal/drive"
	"os"
	"strconv"
)

type Args struct {
	Port int
	*drive.Args
}

func DefaultArgs() *Args {
	a := &Args{
		Port: 8080,
		Args: drive.DefaultArgs(),
	}
	if v, ok := os.LookupEnv("PORT"); ok {
		if n, err := strconv.Atoi(v); err == nil {
			a.Port = n
		}
	}
	return a
}
