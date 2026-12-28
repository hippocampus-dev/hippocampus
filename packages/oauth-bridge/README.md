# oauth-bridge

<!-- TOC -->
* [oauth-bridge](#oauth-bridge)
  * [Features](#features)
<!-- TOC -->

oauth-bridge is a Rust client library that obtains, stores and refreshes access tokens through the oauth-bridge authorization server, authorizing in the browser with PKCE and a loopback redirect.

## Features

- Stores a token per `name` and `scope` passed to `get_access_token`, so requesting a different `scope` authorizes in the browser again
