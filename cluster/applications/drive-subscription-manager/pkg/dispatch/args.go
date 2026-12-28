package dispatch

import (
	"drive-subscription-manager/internal/drive"
	"os"
	"strconv"
)

type Args struct {
	SheetsWritesPerMinute int `validate:"gt=0"`
	Port                  int
	*drive.TokenArgs
	*drive.Args
}

func DefaultArgs() *Args {
	a := &Args{
		SheetsWritesPerMinute: 100,
		Port:                  8080,
		TokenArgs:             drive.DefaultTokenArgs(),
		Args:                  drive.DefaultArgs(),
	}
	if v, ok := os.LookupEnv("SHEETS_WRITES_PER_MINUTE"); ok {
		if n, err := strconv.Atoi(v); err == nil {
			a.SheetsWritesPerMinute = n
		}
	}
	if v, ok := os.LookupEnv("PORT"); ok {
		if n, err := strconv.Atoi(v); err == nil {
			a.Port = n
		}
	}
	return a
}
