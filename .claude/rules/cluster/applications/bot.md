---
paths:
  - "cluster/applications/bot/**"
---

* Post a message carrying a block action (button, select) during event handling through `bot.slack.RetryableAsyncWebClient(context.original_client)`, never `context.client` (the price ephemeral in `main.py`, the consent prompt in `bot/slack/google_authorization.py`) - `handle_app_mention` in `main.py` swaps `client` for the one `api_client_factory.construct` returns, and Slack delivers block actions to the app that posted the message, so a button posted through the swapped client never reaches this app's `@bolt.action` handler while the post itself succeeds
