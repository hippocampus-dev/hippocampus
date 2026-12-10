package provider

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"

	"golang.org/x/xerrors"
)

const (
	googleAuthorizationURL = "https://accounts.google.com/o/oauth2/v2/auth"
	googleTokenURL         = "https://oauth2.googleapis.com/token"
	googleRevocationURL    = "https://oauth2.googleapis.com/revoke"
)

type Google struct{}

func (g *Google) Configure(_ string) error {
	return nil
}

func (g *Google) AuthorizationURL(clientID string, scope string, state string, redirectURI string, _ string) string {
	return fmt.Sprintf(googleAuthorizationURL+"?client_id=%s&response_type=code&scope=%s&state=%s&redirect_uri=%s&access_type=offline&prompt=consent",
		url.QueryEscape(clientID),
		url.QueryEscape(scope),
		url.QueryEscape(state),
		url.QueryEscape(redirectURI),
	)
}

func (g *Google) CallbackCode(r *http.Request) string {
	return r.URL.Query().Get("code")
}

func (g *Google) ExchangeCode(ctx context.Context, clientID string, clientSecret string, code string, redirectURI string, _ string) (map[string]interface{}, error) {
	values := url.Values{
		"client_id":     {clientID},
		"client_secret": {clientSecret},
		"grant_type":    {"authorization_code"},
		"code":          {code},
		"redirect_uri":  {redirectURI},
	}

	request, err := http.NewRequestWithContext(ctx, http.MethodPost, googleTokenURL, strings.NewReader(values.Encode()))
	if err != nil {
		return nil, xerrors.Errorf("failed to create request: %w", err)
	}
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return nil, xerrors.Errorf("failed to do request: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	if response.StatusCode >= 400 {
		body, _ := io.ReadAll(response.Body)
		return nil, xerrors.Errorf("API error: status=%d, body=%s", response.StatusCode, string(body))
	}

	var result map[string]interface{}
	if err := json.NewDecoder(response.Body).Decode(&result); err != nil {
		return nil, xerrors.Errorf("failed to decode response: %w", err)
	}

	return result, nil
}

func (g *Google) RefreshAccessToken(ctx context.Context, clientID string, clientSecret string, refreshToken string) (map[string]interface{}, error) {
	values := url.Values{
		"client_id":     {clientID},
		"client_secret": {clientSecret},
		"grant_type":    {"refresh_token"},
		"refresh_token": {refreshToken},
	}

	request, err := http.NewRequestWithContext(ctx, http.MethodPost, googleTokenURL, strings.NewReader(values.Encode()))
	if err != nil {
		return nil, xerrors.Errorf("failed to create request: %w", err)
	}
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return nil, xerrors.Errorf("failed to do request: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	if response.StatusCode >= 400 {
		body, _ := io.ReadAll(response.Body)
		// https://www.rfc-editor.org/rfc/rfc6749#section-5.2
		if response.StatusCode == http.StatusBadRequest {
			return nil, xerrors.Errorf("API error: status=%d, body=%s: %w", response.StatusCode, string(body), ErrInvalidGrant)
		}
		return nil, xerrors.Errorf("API error: status=%d, body=%s", response.StatusCode, string(body))
	}

	var result map[string]interface{}
	if err := json.NewDecoder(response.Body).Decode(&result); err != nil {
		return nil, xerrors.Errorf("failed to decode response: %w", err)
	}

	return result, nil
}

func (g *Google) RevokeToken(ctx context.Context, clientID string, clientSecret string, token string) error {
	// https://www.rfc-editor.org/rfc/rfc7009#section-2.1
	values := url.Values{
		"client_id":     {clientID},
		"client_secret": {clientSecret},
		"token":         {token},
	}

	request, err := http.NewRequestWithContext(ctx, http.MethodPost, googleRevocationURL, strings.NewReader(values.Encode()))
	if err != nil {
		return xerrors.Errorf("failed to create request: %w", err)
	}
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		return xerrors.Errorf("failed to do request: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	if response.StatusCode >= 400 {
		body, _ := io.ReadAll(response.Body)

		// https://www.rfc-editor.org/rfc/rfc7009#section-2.2
		var result map[string]interface{}
		if err := json.Unmarshal(body, &result); err == nil && result["error"] == "invalid_token" {
			return nil
		}

		return xerrors.Errorf("API error: status=%d, body=%s", response.StatusCode, string(body))
	}

	return nil
}

func (g *Google) NormalizeTokenResponse(googleResponse map[string]interface{}, scope string) (*TokenResponse, error) {
	accessToken, ok := googleResponse["access_token"].(string)
	if !ok || accessToken == "" {
		return nil, xerrors.Errorf("missing access_token in response")
	}

	token := &TokenResponse{
		AccessToken: accessToken,
		TokenType:   "bearer",
		Scope:       scope,
	}

	if responseScope, ok := googleResponse["scope"].(string); ok {
		token.Scope = responseScope
	}
	if expiresIn, ok := googleResponse["expires_in"].(float64); ok && expiresIn > 0 {
		v := int(expiresIn)
		token.ExpiresIn = &v
	}
	if refreshToken, ok := googleResponse["refresh_token"].(string); ok {
		token.RefreshToken = refreshToken
	}

	return token, nil
}
