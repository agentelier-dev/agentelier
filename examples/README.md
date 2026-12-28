# Try the films in a real checkout

[Install Relay](../GUIDE.md#install), then open a fresh clone in Codex. Both bugs are intentional. The examples use local data and standard libraries. Review the [test permissions](../SECURITY.md#before-delegating) first.

```sh
git clone https://github.com/agentelier-dev/agentelier.git
cd agentelier
```

## Payments

Run this from the repository root with Python 3.11 or newer.

```sh
python3 -m unittest discover -s examples -v
```

The same $50 payment arrives twice. The account ends up with $100. Two different $50 payments should still add up to $100.

> Use Relay to discuss `examples/payments.py` with Claude and Antigravity. How can we stop simultaneous retries of the same event from crediting the account twice? Agree on a fix. In separate worktrees, have Claude fix the handler and Antigravity add a concurrent test. Run `python3 -m unittest discover -s examples -v` in each. Review the patches, try both together in a scratch checkout and show me the result. Leave my branch untouched.

The test-only branch should still fail. With both patches together, one event should credit $50 even when delivered concurrently.

## Invoices

Run the same [invoice test](invoice.mjs) in two time zones with Node.js 24.

```sh
TZ=UTC node --test examples/invoice.mjs
TZ=America/Los_Angeles node --test examples/invoice.mjs
```

Start in Codex.

> Run `node --test examples/invoice.mjs` in UTC and America/Los_Angeles. The due date is May 1 everywhere. Use Relay to hand this checkout to Claude Code under the name Invoices. Link this chat, highlight the failure and leave the fix to Claude.

In the new Claude Code chat, continue with this request.

> Fix the date formatter. Keep the API value and test unchanged. Rerun the test in both time zones and show me the diff.

Both runs should pass with the original May 1 assertion.
