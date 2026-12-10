# support_bot_offline

Stand-ins for `openai`, `anthropic` and `requests`, so the `support_bot` sample can be recorded
without a key and without the network. The sample itself is not changed.

Record the imported `samples/support_bot` with this command (it runs in the project folder):

    python ../support_bot_offline/run.py Where is my order 1234?

This folder sits next to the project, not inside it, so pipelens neither maps nor records it.
The stand-ins answer with fixed text: a ticket that mentions an "order" is classified as
"shipping", one that mentions a "bill", "invoice", "charge" or "refund" as "billing", anything else as "other".
