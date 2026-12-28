package drive

import "os"

type Args struct {
	Bucket string `validate:"required"`
}

func DefaultArgs() *Args {
	return &Args{
		Bucket: os.Getenv("S3_BUCKET"),
	}
}

type TokenArgs struct {
	OAuthBridgeURL string `validate:"required"`
	EncryptionKey  string `validate:"required"`
}

func DefaultTokenArgs() *TokenArgs {
	return &TokenArgs{
		OAuthBridgeURL: os.Getenv("OAUTH_BRIDGE_URL"),
		EncryptionKey:  os.Getenv("ENCRYPTION_KEY"),
	}
}
