local cjson = require("cjson")
local base64 = require("ngx.base64")
local jwt = require("resty.jwt")
local jwk = require("resty.jwt.jwk")
local validators = require("resty.jwt-validators")
local openidc = require("resty.openidc")
local digest = require("resty.openssl.digest")
local resty_redis = require("resty.redis")
local resty_session = require("resty.session")

local _M = {}

local allowed_emails = {}
for email in string.gmatch(os.getenv("ALLOWED_EMAILS") or "", "[^,]+") do
  allowed_emails[email] = true
end

local options = {
  discovery = "https://accounts.google.com/.well-known/openid-configuration",
  client_id = os.getenv("CLIENT_ID"),
  client_secret = os.getenv("CLIENT_SECRET"),
  redirect_uri = os.getenv("REDIRECT_URI"),
  scope = "openid email",
  use_pkce = true,
  session_contents = { id_token = true },
}

local redis_host, redis_port = (os.getenv("REDIS_ADDRESS") or ""):match("^(.+):(%d+)$")
local redis_storage = require("resty.session.redis").new({
  host = redis_host,
  port = tonumber(redis_port),
  connect_timeout = 1000,
  send_timeout = 1000,
  read_timeout = 1000,
})

local DPOP_PROOF_LIFETIME = 300
local AUTHORIZATION_CODE_LIFETIME = 60

-- Answers 503 rather than a rejection when Redis is unreachable, since the applications forget a token rejected with 401
local function unless_unreachable(result, err, ...)
  if not result and err ~= nil then
    ngx.log(ngx.ERR, err)
    return ngx.exit(ngx.HTTP_SERVICE_UNAVAILABLE)
  end
  return result, err, ...
end

-- tauri-plugin-updater keeps no Set-Cookie, so the cookie handed to the application must stay valid without renewal
local session_options = {
  secret = os.getenv("SESSION_SECRET"),
  idling_timeout = 0,
  rolling_timeout = 0,
  absolute_timeout = 0,
  storage = {
    get = function(_, ...)
      return unless_unreachable(redis_storage:get(...))
    end,
    set = function(_, ...)
      local result, err = redis_storage:set(...)
      -- A session saved over an older one is written in a pipeline, whose error reply comes back inside the result: https://github.com/openresty/lua-resty-redis#commit_pipeline
      if type(result) == "table" and type(result[1]) == "table" and result[1][1] == false then
        result, err = nil, result[1][2]
      end
      return unless_unreachable(result, err)
    end,
    delete = function(_, ...)
      return unless_unreachable(redis_storage:delete(...))
    end,
  },
}

function _M.authenticate(unauth_action)
  local response, err, _, session = openidc.authenticate(options, nil, unauth_action, session_options)
  if err then
    ngx.log(ngx.ERR, err)
    return ngx.exit(ngx.HTTP_UNAUTHORIZED)
  end
  if response and (response.id_token.email_verified ~= true or not allowed_emails[response.id_token.email]) then
    return ngx.exit(ngx.HTTP_FORBIDDEN)
  end
  return session
end

local function escape_html(value)
  return (value:gsub("[&<>\"']", { ["&"] = "&amp;", ["<"] = "&lt;", [">"] = "&gt;", ['"'] = "&quot;", ["'"] = "&#39;" }))
end

local function sha256_base64url(value)
  return base64.encode_base64url(digest.new("sha256"):final(value))
end

-- resty.session keeps the saved cookie only in the Set-Cookie it adds, which must not reach the browser
local function save_for_application(session)
  local ok, err = session:save()
  if not ok then
    ngx.log(ngx.ERR, err)
    return ngx.exit(ngx.HTTP_INTERNAL_SERVER_ERROR)
  end
  local value
  local cookies = ngx.header["Set-Cookie"]
  for _, cookie in ipairs(type(cookies) == "table" and cookies or { cookies }) do
    value = cookie:match("^session=([^;]+)") or value
  end
  ngx.header["Set-Cookie"] = nil
  return value
end

local function record_once(key, ttl)
  local redis = resty_redis:new()
  redis:set_timeouts(1000, 1000, 1000)
  unless_unreachable(redis:connect(redis_host, tonumber(redis_port)))
  local recorded = unless_unreachable(redis:set(key, "1", "NX", "EX", ttl))
  redis:set_keepalive(10000, 100)
  return recorded ~= ngx.null
end

-- https://www.rfc-editor.org/rfc/rfc3986#section-6.2.2 and https://www.rfc-editor.org/rfc/rfc3986#section-6.2.3
local function normalize_uri(uri)
  local scheme, authority, path = uri:match("^(%a[%w+.-]*)://([^/?#]*)([^?#]*)")
  if not scheme then
    return nil
  end
  scheme = scheme:lower()
  authority = authority:lower()
  if scheme == "https" then
    authority = authority:gsub(":443$", "")
  end
  path = path:gsub("%%(%x%x)", function(hex)
    local character = string.char(tonumber(hex, 16))
    return character:match("[%w%-%._~]") or "%" .. hex:upper()
  end)
  return scheme .. "://" .. authority .. (path == "" and "/" or path)
end

-- https://www.rfc-editor.org/rfc/rfc9449#section-4.3
local function verify_proof(dpop_jkt, access_token)
  local proof = ngx.req.get_headers()["DPoP"]
  if type(proof) ~= "string" then
    return false
  end
  local header = jwt:load_jwt(proof).header
  local key = type(header) == "table" and header.jwk
  if type(key) ~= "table" or jwk.thumbprint(key) ~= dpop_jkt then
    return false
  end
  local htu = normalize_uri("https://" .. ngx.var.http_host .. ngx.var.request_uri)
  -- jwk.thumbprint reads only these members while verify_with would take a "keys" member as a JWK Set
  local verified = jwt:verify_with({ kty = key.kty, crv = key.crv, x = key.x, y = key.y, d = key.d }, proof, {
    algorithms = { "ES256" },
    typ = "dpop+jwt",
    claim_specs = { {
      htm = validators.equals(ngx.req.get_method()),
      htu = function(value)
        return type(value) == "string" and normalize_uri(value) == htu
      end,
      iat = validators.is_at({ leeway = DPOP_PROOF_LIFETIME }),
      ath = access_token and validators.equals(sha256_base64url(access_token)) or nil,
      jti = function(value)
        return type(value) == "string"
      end,
    } },
  })
  -- https://www.rfc-editor.org/rfc/rfc9449#section-11.1
  return verified.verified and record_once("dpop_jti:" .. sha256_base64url(verified.payload.jti), DPOP_PROOF_LIFETIME * 2)
end

function _M.login()
  local method = ngx.req.get_method()
  local arguments
  if method == "POST" then
    ngx.req.read_body()
    arguments = ngx.req.get_post_args()
  else
    arguments = ngx.req.get_uri_args()
  end
  local redirect_uri = arguments.redirect_uri
  local state = arguments.state
  -- https://www.rfc-editor.org/rfc/rfc9449#section-10
  local dpop_jkt = arguments.dpop_jkt
  if type(redirect_uri) ~= "string" or type(state) ~= "string" or type(dpop_jkt) ~= "string" or not dpop_jkt:match("^[%w_-]+$") then
    return ngx.exit(ngx.HTTP_BAD_REQUEST)
  end
  -- https://www.rfc-editor.org/rfc/rfc8252#section-7.3
  local loopback = redirect_uri:match("^http://127%.0%.0%.1:%d+$") ~= nil
  -- https://www.rfc-editor.org/rfc/rfc8252#section-7.2, verified against /.well-known/assetlinks.json
  if not loopback and redirect_uri ~= "https://" .. ngx.var.http_host .. "/taurim/callback" then
    return ngx.exit(ngx.HTTP_BAD_REQUEST)
  end
  -- Any Android app can listen on 127.0.0.1: https://www.rfc-editor.org/rfc/rfc8252#section-8.1
  -- Chrome's desktop site mode sends a desktop User-Agent: https://developer.chrome.com/blog/desktop-mode
  if loopback and (ngx.var.http_user_agent or ""):find("Android", 1, true) then
    return ngx.exit(ngx.HTTP_FORBIDDEN)
  end

  -- Any local process can open this URL
  if method ~= "POST" then
    _M.authenticate()
    ngx.header["Content-Type"] = "text/html; charset=utf-8"
    ngx.header["Content-Security-Policy"] = "frame-ancestors 'none'"
    ngx.say(string.format(
      [[<!doctype html><meta name="viewport" content="width=device-width"><title>tauri-releases</title><form method="post" action="/login"><p>Sign in the application at %s? Continue only if you started signing in from taurin on a computer or from taurim.</p><input type="hidden" name="redirect_uri" value="%s"><input type="hidden" name="state" value="%s"><input type="hidden" name="dpop_jkt" value="%s"><button type="submit">Sign in</button></form>]],
      escape_html(redirect_uri),
      escape_html(redirect_uri),
      escape_html(state),
      dpop_jkt
    ))
    return ngx.exit(ngx.HTTP_OK)
  end

  if (ngx.var.http_origin or ""):match("^https?://([^/]+)$") ~= ngx.var.http_host then
    return ngx.exit(ngx.HTTP_FORBIDDEN)
  end
  local session = _M.authenticate("deny")
  -- An authorization code or access token sent as the browser's cookie would otherwise mint another bound to any key
  if session:get("dpop_jkt") ~= nil then
    return ngx.exit(ngx.HTTP_FORBIDDEN)
  end
  -- Saving the browser's own session would leave its stored copy valid for only stale_ttl seconds
  local code = resty_session.new(session_options)
  code:set_data(session:get_data())
  code:set("dpop_jkt", dpop_jkt)
  code:set("redirect_uri", redirect_uri)
  code:set("code_expires_at", ngx.time() + AUTHORIZATION_CODE_LIFETIME)
  return ngx.redirect(redirect_uri .. "?" .. ngx.encode_args({ code = save_for_application(code), state = state }), ngx.HTTP_SEE_OTHER)
end

-- https://www.rfc-editor.org/rfc/rfc6749#section-4.1.3 with https://www.rfc-editor.org/rfc/rfc9449#section-5
function _M.token()
  ngx.header["Content-Type"] = "application/json"
  ngx.header["Cache-Control"] = "no-store"
  ngx.header["Pragma"] = "no-cache"
  local function reject(error)
    ngx.status = ngx.HTTP_BAD_REQUEST
    ngx.say(cjson.encode({ error = error }))
    return ngx.exit(ngx.HTTP_BAD_REQUEST)
  end

  ngx.req.read_body()
  local arguments = ngx.req.get_post_args()
  if arguments.grant_type ~= "authorization_code" then
    return reject("unsupported_grant_type")
  end
  if type(arguments.code) ~= "string" then
    return reject("invalid_request")
  end
  ngx.req.set_header("Cookie", "session=" .. arguments.code)
  local session, _, exists = resty_session.open(session_options)
  local code_expires_at = exists and session:get("code_expires_at")
  if not code_expires_at or code_expires_at < ngx.time() or arguments.redirect_uri ~= session:get("redirect_uri") then
    return reject("invalid_grant")
  end
  if not verify_proof(session:get("dpop_jkt")) then
    return reject("invalid_dpop_proof")
  end
  -- https://www.rfc-editor.org/rfc/rfc6749#section-4.1.2, keyed on the session id since resty.session ignores the characters of a cookie past those it reads
  if not record_once("authorization_code:" .. session:get_property("id"), AUTHORIZATION_CODE_LIFETIME) then
    return reject("invalid_grant")
  end

  session:set("code_expires_at", nil)
  session:set("redirect_uri", nil)
  ngx.say(cjson.encode({ access_token = save_for_application(session), token_type = "DPoP" }))
  return ngx.exit(ngx.HTTP_OK)
end

-- https://www.rfc-editor.org/rfc/rfc9449#section-7.1
function _M.verify()
  local function challenge(error)
    ngx.header["WWW-Authenticate"] = 'DPoP algs="ES256"' .. (error and ', error="' .. error .. '"' or "")
    return ngx.exit(ngx.HTTP_UNAUTHORIZED)
  end

  local scheme, token = (ngx.var.http_authorization or ""):match("^(%S+) +([%w%-%._~%+/]+=*)$")
  if not scheme or scheme:lower() ~= "dpop" then
    return challenge()
  end

  ngx.req.set_header("Cookie", "session=" .. token)
  ngx.header["WWW-Authenticate"] = 'DPoP algs="ES256", error="invalid_token"'
  local session = _M.authenticate("deny")
  ngx.header["WWW-Authenticate"] = nil
  local dpop_jkt = session:get("dpop_jkt")
  if dpop_jkt == nil or session:get("code_expires_at") ~= nil then
    return challenge("invalid_token")
  end
  if not verify_proof(dpop_jkt, token) then
    return challenge("invalid_dpop_proof")
  end
end

return _M
