# ABOUTME: Exercises host and peer turns through the relay's MCP tool handlers.
# ABOUTME: Uses scripted provider replies to verify agreement, delegation and cancellation.

import asyncio
import json
import unittest
from unittest.mock import patch

import dialogue
import server


def vote(revision, action="agree", proposal="", message="Checked the plan"):
    return dict(revision=revision, action=action, message=message, proposal=proposal)


class DialogueTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.ask = self.enterContext(patch("dialogue.ask"))
        for registry in (server.runs, server.pending, server.errors):
            self.enterContext(patch.dict(registry, clear=True))

    async def test_host_can_counter_and_reject_stale_replies(self):
        self.ask.side_effect = [vote(1, "revise", "B"), vote(3)]
        first = await server.discuss("claude", ["codex"], "Pick one", "A")
        key = first["id"]
        self.assertEqual((first["status"], first["proposal"]), ("your_turn", "B"))
        for turn, revision in [(2, 2), (3, 1)]:
            with self.assertRaises(ValueError):
                await server.reply(key, turn, revision, "agree", "Old reply")
        self.assertEqual(await server.check(key), first)
        second = await server.reply(key, 3, 2, "revise", "Try a third option", "C")
        agent, prompt, _ = self.ask.await_args.args
        context = json.loads(prompt.removeprefix(dialogue.REVIEW))
        self.assertEqual(agent, "codex")
        self.assertEqual(context["proposal"], "C")
        self.assertEqual(context["turns"][-1]["agent"], "claude")
        self.assertEqual(second["approved_by"], ["codex"])
        final = await server.reply(key, 5, 3, "agree", "Accept C")
        self.assertEqual(final["status"], "agreed")
        with self.assertRaises(ValueError):
            await server.reply(key, 5, 3, "agree", "Duplicate")

    async def test_revision_requires_a_fresh_vote_from_every_agent(self):
        self.ask.side_effect = [vote(1), vote(1, "revise", "B"), vote(2), vote(2)]
        state = await server.discuss("codex", ["claude", "agy"], "Pick one", "A", 6)
        self.assertEqual(state["approved_by"], [])
        self.assertEqual(state["next_agent"], "codex")
        final = await server.reply(state["id"], 4, 2, "agree", "Accept B")
        self.assertEqual(final["status"], "agreed")
        self.assertEqual(final["approved_by"], ["codex", "claude", "agy"])
        self.assertEqual(
            [c.args[0] for c in self.ask.await_args_list],
            ["claude", "agy", "claude", "agy"],
        )
        self.assertEqual([t["revision"] for t in final["turns"]], [1, 1, 1, 2, 2, 2])

    async def test_blocked_is_decided_by_action_even_if_message_says_agree(self):
        self.ask.return_value = vote(1, "blocked", message="I agree")
        result = await server.discuss("codex", ["agy", "claude"], "Pick one", "A")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["approved_by"], [])
        self.ask.assert_awaited_once()

    async def test_turn_limit_does_not_force_agreement(self):
        self.ask.return_value = vote(1)
        state = await server.discuss("agy", ["codex"], "Pick one", "A", 3)
        final = await server.reply(state["id"], 3, 1, "revise", "Needs work", "B")
        self.assertEqual(final["status"], "unresolved")
        self.assertNotIn("next_agent", final)
        self.ask.assert_awaited_once()

    async def test_invalid_participants_or_bounds_prevent_launch(self):
        for peers, limit in [
            ([], 3),
            (["codex"], 3),
            (["agy", "agy"], 5),
            (["agy", "claude"], 3),
            (["agy"], 16),
        ]:
            with self.subTest(peers=peers, limit=limit), self.assertRaises(ValueError):
                await server.discuss("codex", peers, "Pick one", "A", limit)
        self.ask.assert_not_awaited()

    async def test_malformed_or_stale_provider_reply_fails_closed(self):
        for invalid in [
            vote("1"),
            vote(2),
            vote(1, "revise"),
            vote(1, "agree", "B"),
            {"message": "I agree"},
            {**vote(1), "agent": "codex"},
        ]:
            with self.subTest(reply=invalid):
                self.ask.return_value = invalid
                result = await server.discuss("codex", ["claude"], "Pick one", "A")
                self.assertEqual(result["status"], "failed")
                self.assertIn("error", result)
                self.assertEqual(len(result["turns"]), 1)

    async def test_delegate_receives_only_assignment_and_final_decision(self):
        self.ask.side_effect = [
            vote(1, "revise", "B"),
            vote(2),
            {"status": "completed", "deliverable": "Draft B"},
        ]
        state = await server.discuss("codex", ["claude"], "Pick one", "A")
        key = state["id"]
        with self.assertRaises(ValueError):
            await server.delegate("agy", "Draft it", key)
        await server.reply(key, 3, 2, "agree", "Accept B")
        work = await server.delegate("agy", "Draft it", key)
        agent, prompt, _ = self.ask.await_args.args
        self.assertEqual(agent, "agy")
        self.assertEqual(
            json.loads(prompt.removeprefix(dialogue.ASSIGN)),
            {"task": "Draft it", "decision": "B"},
        )
        self.assertEqual(
            (work["status"], work["deliverable"]), ("completed", "Draft B")
        )

    async def test_cancellation_releases_waiters_and_stops_pending_work(self):
        started = asyncio.Event()

        async def hold(*args):
            started.set()
            await asyncio.Event().wait()

        self.ask.side_effect = hold
        run = dialogue.Assignment("claude", "Draft it")
        waiter = asyncio.create_task(server.start(run))
        await asyncio.wait_for(started.wait(), 1)
        self.assertEqual((await server.check(run.id, 0))["status"], "running")
        result = await server.cancel(run.id)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(await asyncio.wait_for(waiter, 1), result)
        self.assertNotIn(run.id, server.pending)

    async def test_cancel_before_first_response_stops_the_provider(self):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def hold(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        self.ask.side_effect = hold
        caller = asyncio.create_task(server.delegate("claude", "Write a draft"))
        await asyncio.wait_for(started.wait(), 1)
        caller.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await caller
        self.assertTrue(stopped.is_set())
        self.assertFalse(server.pending)

    async def test_interrupted_reply_keeps_known_discussion_pollable(self):
        self.ask.return_value = vote(1)
        state = await server.discuss("codex", ["claude"], "Pick one", "A")
        started = asyncio.Event()
        release = asyncio.Event()

        async def hold(*args):
            started.set()
            await release.wait()
            return vote(2)

        self.ask.side_effect = hold
        run_id = state["id"]
        task = asyncio.create_task(
            server.reply(run_id, 3, 1, "revise", "New plan", "B")
        )
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual((await server.check(run_id, 0))["status"], "running")
        release.set()
        self.assertEqual((await server.check(run_id, 1))["status"], "your_turn")
