package main

import (
	"context"
	"errors"
	"flag"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"runtime/debug"
	"strconv"
	"strings"
	"syscall"
	"time"
)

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

func main() {
	var address string
	var cookieExpire time.Duration
	var cookieExpireMargin time.Duration
	var signInURL string
	var terminationGracePeriod time.Duration
	var lameduck time.Duration
	var keepAlive bool
	flag.StringVar(&address, "address", envOrDefaultValue("ADDRESS", "0.0.0.0:8080"), "HTTP server address")
	flag.DurationVar(&cookieExpire, "cookie-expire", envOrDefaultValue("COOKIE_EXPIRE", 24*time.Hour), "The --cookie-expire of oauth2-proxy that issues the relayed cookie")
	flag.DurationVar(&cookieExpireMargin, "cookie-expire-margin", envOrDefaultValue("COOKIE_EXPIRE_MARGIN", time.Minute), "How long before oauth2-proxy rejects the relayed cookie clients are told it expires")
	flag.StringVar(&signInURL, "sign-in-url", envOrDefaultValue("SIGN_IN_URL", "https://oauth2-proxy.kaidotio.dev/oauth2/start"), "The /oauth2/start of oauth2-proxy that issues the relayed cookie")

	flag.DurationVar(&terminationGracePeriod, "termination-grace-period", envOrDefaultValue("TERMINATION_GRACE_PERIOD", 10*time.Second), "The duration the application needs to terminate gracefully")
	flag.DurationVar(&lameduck, "lameduck", envOrDefaultValue("LAMEDUCK", 1*time.Second), "A period that explicitly asks clients to stop sending requests, although the backend task is listening on that port and can provide the service")
	flag.BoolVar(&keepAlive, "http-keepalive", envOrDefaultValue("HTTP_KEEPALIVE", true), "Enable HTTP keep-alive")
	flag.Parse()

	mux := http.NewServeMux()
	mux.HandleFunc("GET /callback", func(w http.ResponseWriter, r *http.Request) {
		redirectURL := r.URL.Query().Get("redirect_url")
		u, err := url.ParseRequestURI(redirectURL)
		if err != nil {
			http.Error(w, "invalid redirect_url parameter", http.StatusBadRequest)
			return
		}

		name := r.URL.Query().Get("cookie_name")
		cookie, err := r.Cookie(name)
		if err != nil {
			http.Error(w, http.StatusText(http.StatusUnauthorized), http.StatusUnauthorized)
			return
		}

		expires := time.Now().Add(time.Hour)
		// https://github.com/oauth2-proxy/oauth2-proxy/blob/v7.4.0/pkg/encryption/utils.go
		if parts := strings.Split(cookie.Value, "|"); len(parts) == 3 {
			if timestamp, err := strconv.ParseInt(parts[1], 10, 64); err == nil {
				expires = time.Unix(timestamp, 0).Add(cookieExpire - cookieExpireMargin)
				// oauth2-proxy never reissues a cookie before it expires unless signed in again: https://github.com/oauth2-proxy/oauth2-proxy/blob/v7.4.0/pkg/middleware/stored_session.go
				if !expires.After(time.Now()) {
					http.Redirect(w, r, signInURL+"?rd="+url.QueryEscape("https://"+r.Host+r.URL.RequestURI()), http.StatusFound)
					return
				}
			}
		}

		queries := u.Query()
		queries.Set("value", cookie.Value)
		queries.Set("expires", expires.Format(time.RFC3339))
		u.RawQuery = queries.Encode()

		http.Redirect(w, r, u.String(), http.StatusFound)
	})

	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(http.StatusText(http.StatusOK)))
	})

	listener, err := net.Listen("tcp", address)
	if err != nil {
		log.Fatalf("failed to listen: %+v", err)
	}

	server := &http.Server{
		Handler: mux,
	}
	server.SetKeepAlivesEnabled(keepAlive)

	go func() {
		defer func() {
			if err := recover(); err != nil {
				log.Printf("panic: %+v\n%s", err, debug.Stack())
			}
		}()
		if err := server.Serve(listener); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatalf("failed to listen: %+v", err)
		}
	}()

	quit := make(chan os.Signal, 1)
	signal.Notify(quit, syscall.SIGTERM)
	<-quit
	time.Sleep(lameduck)

	ctx, cancel := context.WithTimeout(context.Background(), terminationGracePeriod)
	defer cancel()

	if err := server.Shutdown(ctx); err != nil {
		log.Fatalf("failed to shutdown: %+v", err)
	}
}
