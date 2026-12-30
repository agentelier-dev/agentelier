# Undo Send

[Install Agentelier](../GUIDE.md#install) in Codex and Claude Code on the same computer. The first example needs no code. For the second, we’ve left a failing test in a small SQLite outbox. It never sends real email.

## Discussion

Start a fresh local Codex chat. The film uses Claude Code with Opus 5.6 selected. Relay uses the model configured in Claude Code.

> Use Relay to discuss a 10-second Undo Send button with Claude. We have a browser, a SQLite backend and a background worker. My first idea is a browser timer. What happens if I close the tab or reload? Go back and forth until you agree on the implementation and tests. No code yet.

In our run, Claude pointed out that closing the tab kills the timer. Codex asked what happens if you refresh four seconds in. They agreed to store the deadline on the server. After a refresh, you still have six seconds to cancel.

## Handover

Open a fresh clone in Codex with Python 3.11 or newer.

```sh
git clone https://github.com/agentelier-dev/agentelier.git
cd agentelier
```

> Run `python3 -m unittest discover -s examples -v`. The worker should be able to claim the message exactly 10 seconds after Send. Show me what fails. Leave the code alone for now.

With one test still failing, ask Codex to switch apps while you have enough usage left to send the request.

> Damn, I’m almost out of Codex usage. Use Handover to continue this task in Claude Code.

Look for a new **Relay** chat in Claude Code. The brief links back to your Codex conversation. Continue there.

> Fix the deadline bug and run the tests again.

All three tests should pass. The sender can cancel before the deadline. At the deadline the worker can claim the message once.
