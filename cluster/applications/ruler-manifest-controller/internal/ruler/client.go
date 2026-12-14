package ruler

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"golang.org/x/xerrors"
	"sigs.k8s.io/yaml"
)

var pathPrefixes = map[string]string{
	"mimir": "/prometheus/config/v1/rules",
	"loki":  "/loki/api/v1/rules",
}

type Client struct {
	baseURL    string
	httpClient *http.Client
}

func NewClient(baseURL string, rulerType string) (*Client, error) {
	prefix, ok := pathPrefixes[rulerType]
	if !ok {
		return nil, xerrors.Errorf("unsupported ruler type: %s", rulerType)
	}
	return &Client{
		baseURL: baseURL + prefix,
		httpClient: &http.Client{
			Timeout: 30 * time.Second,
		},
	}, nil
}

type RuleGroup map[string]interface{}

func (c *Client) GetRuleGroups(ctx context.Context, namespace string) ([]RuleGroup, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, c.baseURL+"/"+url.PathEscape(namespace), nil)
	if err != nil {
		return nil, xerrors.Errorf("failed to create request: %w", err)
	}

	response, err := c.httpClient.Do(request)
	if err != nil {
		return nil, xerrors.Errorf("failed to send request: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	body, err := io.ReadAll(response.Body)
	if err != nil {
		return nil, xerrors.Errorf("failed to read response: %w", err)
	}

	// https://github.com/grafana/loki/blob/v3.5.12/pkg/ruler/base/api.go
	if response.StatusCode == http.StatusNotFound && strings.Contains(string(body), "no rule groups found") {
		return nil, nil
	}

	if response.StatusCode >= 400 {
		return nil, xerrors.Errorf("API error: status=%d, body=%s", response.StatusCode, string(body))
	}

	var namespaces map[string][]RuleGroup
	if err := yaml.Unmarshal(body, &namespaces); err != nil {
		return nil, xerrors.Errorf("failed to decode response: %w", err)
	}

	return namespaces[namespace], nil
}

func (c *Client) SetRuleGroup(ctx context.Context, namespace string, group RuleGroup) error {
	body, err := yaml.Marshal(group)
	if err != nil {
		return xerrors.Errorf("failed to marshal rule group: %w", err)
	}

	request, err := http.NewRequestWithContext(ctx, http.MethodPost, c.baseURL+"/"+url.PathEscape(namespace), bytes.NewReader(body))
	if err != nil {
		return xerrors.Errorf("failed to create request: %w", err)
	}

	request.Header.Set("Content-Type", "application/yaml")

	response, err := c.httpClient.Do(request)
	if err != nil {
		return xerrors.Errorf("failed to send request: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	if response.StatusCode >= 400 {
		body, _ := io.ReadAll(response.Body)
		return xerrors.Errorf("API error: status=%d, body=%s", response.StatusCode, string(body))
	}

	return nil
}

func (c *Client) DeleteRuleGroup(ctx context.Context, namespace string, name string) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodDelete, c.baseURL+"/"+url.PathEscape(namespace)+"/"+url.PathEscape(name), nil)
	if err != nil {
		return xerrors.Errorf("failed to create request: %w", err)
	}

	response, err := c.httpClient.Do(request)
	if err != nil {
		return xerrors.Errorf("failed to send request: %w", err)
	}
	defer func() {
		_, _ = io.Copy(io.Discard, response.Body)
		_ = response.Body.Close()
	}()

	// 404 is acceptable (rule group already deleted)
	if response.StatusCode >= 400 && response.StatusCode != http.StatusNotFound {
		body, _ := io.ReadAll(response.Body)
		return xerrors.Errorf("API error: status=%d, body=%s", response.StatusCode, string(body))
	}

	return nil
}
