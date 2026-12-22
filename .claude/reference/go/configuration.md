# Configuration Pattern

How to structure CLI configuration in Go applications.

## Pattern Selection

| CLI Framework | Environment Variable Pattern | Validation |
|---------------|------------------------------|------------|
| `flag` (no Cobra) | `envOrDefaultValue` at flag site | Optional |
| Cobra | `os.Getenv`/`os.LookupEnv` in `DefaultArgs()` | `validator.New().Struct(a)` at `Run()` entry |

## flag-based Applications (envOrDefaultValue)

For applications using `flag` directly without Cobra, use the `envOrDefaultValue` helper inline at flag registration:

```go
func envOrDefaultValue[T any](key string, defaultValue T) T {
    value, exists := os.LookupEnv(key)
    if !exists {
        return defaultValue
    }

    switch any(defaultValue).(type) {
    case string:
        return any(value).(T)
    case int:
        if intValue, err := strconv.Atoi(value); err == nil {
            return any(intValue).(T)
        }
    case int64:
        if intValue, err := strconv.ParseInt(value, 10, 64); err == nil {
            return any(intValue).(T)
        }
    case uint:
        if uintValue, err := strconv.ParseUint(value, 10, 0); err == nil {
            return any(uint(uintValue)).(T)
        }
    case uint64:
        if uintValue, err := strconv.ParseUint(value, 10, 64); err == nil {
            return any(uintValue).(T)
        }
    case float64:
        if floatValue, err := strconv.ParseFloat(value, 64); err == nil {
            return any(floatValue).(T)
        }
    case bool:
        if boolValue, err := strconv.ParseBool(value); err == nil {
            return any(boolValue).(T)
        }
    case time.Duration:
        if durationValue, err := time.ParseDuration(value); err == nil {
            return any(durationValue).(T)
        }
    }

    return defaultValue
}
```

Usage:

```go
flag.StringVar(&address, "address", envOrDefaultValue("ADDRESS", "0.0.0.0:8080"), "HTTP server address")
flag.IntVar(&port, "port", envOrDefaultValue("PORT", 8080), "Server port")
flag.DurationVar(&timeout, "timeout", envOrDefaultValue("TIMEOUT", 10*time.Second), "Request timeout")
```

Mask a flag whose default comes from a secret environment variable as `## Sensitive Flag Masking` shows.

### Required Flag Validation

For required flags with no meaningful default, use `""` as default and validate after `flag.Parse()`.
Include both the flag name and environment variable in the error message:

```go
flag.StringVar(&owner, "owner", envOrDefaultValue("GITHUB_OWNER", ""), "GitHub owner")
flag.Parse()

if owner == "" {
    log.Fatal("--owner or GITHUB_OWNER is required")
}
```

| Scenario | Format |
|----------|--------|
| Single required flag | `"--flag or ENV_VAR is required"` |
| Multiple alternative flags | `"either --flag-a/ENV_A, --flag-b/ENV_B, or ... are required"` |

## Cobra-based Applications (Args struct)

For Cobra applications, use `Args` struct with `DefaultArgs()`.
Environment variables are resolved in `DefaultArgs()`, NOT at flag registration.

### Positional Arguments vs Flags

Use positional arguments for primary inputs (paths, identifiers, URLs, payloads), required or optional.
An optional primary input keeps its positional slot with a default rather than becoming a flag; use flags only for configurable settings.

| Input Type | Pattern | Example |
|------------|---------|---------|
| Required primary input | Positional arg with `ExactArgs(N)` + `PreRun` | directory path, endpoint, URL |
| Optional primary input | Positional arg with `MaximumNArgs`/`RangeArgs`, guarded `if len(args) > N` in `PreRun` | `credentials:show [FILE]` |
| Configurable setting | Flag (`cmd.Flags().StringVar`) | `--grafana-url`, `--output` |
| No input needed | `cobra.NoArgs` | echo, selfupdate |

Assign positional args to the `Args` struct in `PreRun`, not in `RunE`:

```go
cmd := &cobra.Command{
    Use:          "query DIRECTORY",
    SilenceUsage: true,
    Args:         cobra.ExactArgs(1),
    PreRun: func(cmd *cobra.Command, args []string) {
        queryArgs.Directory = args[0]
    },
    RunE: func(cmd *cobra.Command, args []string) error {
        if err := query.Run(queryArgs); err != nil {
            return xerrors.Errorf("failed to run query.Run: %w", err)
        }
        return nil
    },
}
```

Include positional argument names (uppercase) in `Use` field: `"call ADDRESS ENDPOINT BODY"`, `"query DIRECTORY"`.
Wrap an optional positional in brackets: `"credentials:show [FILE]"`.

### Args Struct

Define in `pkg/{command}/args.go` with `validate` tags:

```go
type Args struct {
    Host        string `validate:"required,ip"`
    Port        int    `validate:"required,gt=0,lte=65535"`
    CertDir     string `validate:"required,dir"`
    MetricsAddress string `validate:"required,tcp_addr"`
    EnableHTTP2 bool
    *ParentArgs // Embed parent configuration
}
```

### DefaultArgs Function

Resolve environment variables here using `os.Getenv` (strings without a default) or `os.LookupEnv` (strings with a non-empty default, and non-strings needing parsing):

```go
func DefaultArgs() *Args {
    a := &Args{
        Host:        "0.0.0.0",
        Port:        9443,
        CertDir:     "/var/k8s-webhook-server/serving-certs",
        MetricsAddress: "0.0.0.0:8080",
        EnableHTTP2: false,
        ParentArgs:  parent.DefaultArgs(),
    }
    if v, ok := os.LookupEnv("PORT"); ok {
        if n, err := strconv.Atoi(v); err == nil {
            a.Port = n
        }
    }
    return a
}
```

| Type | Pattern | Example |
|------|---------|---------|
| `string` without a default | `os.Getenv` | `SlackToken: os.Getenv("SLACK_TOKEN")` |
| `string` with a non-empty default | `os.LookupEnv` overriding the literal | `if v, ok := os.LookupEnv("BROKER"); ok { a.Broker = v }` |
| Non-string | `os.LookupEnv` + parse | `if v, ok := os.LookupEnv("PORT"); ok { ... }` |

### Command Definition

Two layouts exist depending on whether a command stands alone or belongs to a group of related subcommands.

**Flat command** — use when the command has no siblings.
Define in `cmd/{command}.go` and register directly on the root command:

```go
func serveCmd() *cobra.Command {
    serveArgs := serve.DefaultArgs()

    cmd := &cobra.Command{
        Use:          "serve",
        Short:        "Start the server",
        SilenceUsage: true,
        Args:         cobra.NoArgs,
        RunE: func(cmd *cobra.Command, args []string) error {
            if err := serve.Run(serveArgs); err != nil {
                return xerrors.Errorf("failed to run serve.Run: %w", err)
            }
            return nil
        },
    }

    cmd.Flags().StringVar(
        &serveArgs.Address,
        "address",
        serveArgs.Address,
        "Address",
    )

    return cmd
}
```

**Subcommand group** — use when multiple related subcommands share a common noun (e.g., `oauth device`, `oauth pkce`).
Create a `cmd/{group}/` package:

`cmd/{group}/root.go` — exports `GetRootCmd` and registers subcommands:

```go
func GetRootCmd(args []string) *cobra.Command {
    cmd := &cobra.Command{
        Use:          "{group}",
        Short:        "{Group} utilities",
        SilenceUsage: true,
    }

    cmd.AddCommand(subCmd())

    return cmd
}
```

`cmd/{group}/{sub}.go` — defines each subcommand function:

```go
func subCmd() *cobra.Command {
    subArgs := sub.DefaultArgs()

    cmd := &cobra.Command{
        Use:          "{sub}",
        Short:        "...",
        SilenceUsage: true,
        Args:         cobra.NoArgs,
        RunE: func(cmd *cobra.Command, args []string) error {
            if err := sub.Run(subArgs); err != nil {
                return xerrors.Errorf("failed to run sub.Run: %w", err)
            }
            return nil
        },
    }

    return cmd
}
```

`pkg/{group}/{sub}/args.go` — `Args` struct lives under the group namespace:

```go
package sub

type Args struct { ... }
func DefaultArgs() *Args { ... }
```

Register the group on the root command via `GetRootCmd`:

```go
cmd.AddCommand(oauth.GetRootCmd(args))
```

| Element | Convention |
|---------|------------|
| Args variable | `{package}Args` (e.g., `serveArgs`, `webhookArgs`) |
| Command variable | `cmd` |
| Flag registration | Multi-line (one argument per line) |
| Default value | `{package}Args.Field` (from `DefaultArgs()`) |

### Composition

Use struct embedding for configuration hierarchy:

```go
type WebhookArgs struct {
    *lock.Args  // Embedded lock configuration
    *http.Args  // Embedded HTTP configuration
}
```

Keep the Args every subcommand shares to the settings all of them need, and put a required setting only some subcommands use in its own struct embedded in those subcommands' Args, with its flags registered on those subcommands rather than as root persistent flags (`cluster/applications/drive-subscription-manager/internal/drive/args.go`'s `TokenArgs`) - a shared required setting makes the other subcommands fail validation unless each one exempts it.

### Validation

Validate at `Run()` entry using `go-playground/validator`:

```go
func Run(a *Args) error {
    if err := validator.New().Struct(a); err != nil {
        return xerrors.Errorf("invalid arguments: %w", err)
    }
    // ...
}
```

## Sensitive Flag Masking

Mask a flag whose default comes from a secret (API keys, tokens, passwords) by overriding `DefValue` after registration and before parsing, looking it up in the flag set it was registered on - help output prints a non-empty default verbatim:

```go
cmd.Flags().StringVar(
    &egosearchArgs.SlackToken,
    "token",
    egosearchArgs.SlackToken,
    "Slack token",
)

if f := cmd.Flags().Lookup("token"); f != nil {
    f.DefValue = "********"
}
```

With `flag`, look it up through `flag.Lookup` before `flag.Parse()` (`cluster/applications/oauth-bridge/main.go`'s `client-secret`).
