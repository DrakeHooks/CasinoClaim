"""Test the real prefix parser without signing into Discord or a casino."""
import ast
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

from casino_command_aliases import (
    CASINO_COMMAND_ALIASES, COMMAND_NAME_BY_ALIAS, CONFIG_KEY_BY_ALIAS,
    LEGACY_SPACE_ALIASES, aliases_for, aliases_help,
)

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "main.py"
TREE = ast.parse(MAIN.read_text(encoding="utf-8"))


def command_decorators():
    for node in TREE.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if isinstance(deco, ast.Call) and ast.unparse(deco.func) == "bot.command":
                name = next(ast.literal_eval(k.value) for k in deco.keywords if k.arg == "name")
                yield name, node


def execute_nodes(nodes, scope):
    exec(compile(ast.Module(body=list(nodes), type_ignores=[]), str(MAIN), "exec"), scope)


class DiscordCasinoAliasesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = commands.Bot(command_prefix="!", intents=discord.Intents.none(), case_insensitive=True)
        self.bot.remove_command("help")
        self.bot._connection.user = SimpleNamespace(id=123)
        self.runner = AsyncMock()
        self.scope = {
            "bot": self.bot, "commands": commands, "aliases_for": aliases_for,
            "aliases_help": aliases_help, "CASINO_COMMAND_ALIASES": CASINO_COMMAND_ALIASES,
            "CONFIG_KEY_BY_ALIAS": CONFIG_KEY_BY_ALIAS, "re": re,
            "is_main_loop_running": lambda: True, "_run_manual_casino_command": self.runner,
            "_call_reelzappy": object(), "_manual_fortunecoins_flow": object(),
        }
        # Register the actual production decorators and callbacks. No main.py
        # import, browser, network, credentials, scheduler, or casino actions.
        execute_nodes((node for _, node in command_decorators()), self.scope)
        # The production config group is added separately from @bot.command.
        async def config(ctx):
            pass
        self.bot.add_command(commands.Group(config, name="config"))
        nodes = [n for n in TREE.body if
                 isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                 t.id in {"MANUAL_CASINO_COMMANDS", "CASINO_ALIAS_MAP"} for t in n.targets)
                 or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and
                 n.name in {"prevent_manual_casino_commands", "normalize_config_key"}]
        execute_nodes(nodes, self.scope)

    async def asyncTearDown(self):
        await self.bot.close()

    async def context(self, text):
        message = SimpleNamespace(content=text, author=SimpleNamespace(id=456, bot=False),
                                  _state=self.bot._connection, channel=SimpleNamespace())
        return await self.bot.get_context(message)

    async def test_every_registered_casino_alias_parses_to_original_command(self):
        expected = {name for name, node in command_decorators() if name in CASINO_COMMAND_ALIASES}
        self.assertEqual(expected, set(CASINO_COMMAND_ALIASES))
        # Every original manual check callback is covered, not just a subset.
        manual = {name for name, node in command_decorators() if name not in
                  {"imports", "start", "stop", "cleardatadir", "reset", "ping", "status",
                   "about", "restart", "debug", "auth", "authmodo", "help", "aliases"}}
        self.assertEqual(manual, expected)
        for name, aliases in CASINO_COMMAND_ALIASES.items():
            original = self.bot.get_command(name)
            self.assertIsNotNone(original)
            for alias in (name, *aliases):
                with self.subTest(alias=alias, canonical=name):
                    ctx = await self.context("!" + alias.upper())
                    self.assertIs(ctx.command, original)
                    self.assertEqual(ctx.command.name, name)
            for alias in LEGACY_SPACE_ALIASES.get(name, ()):
                self.assertIs(self.bot.all_commands[alias], original)
        self.assertEqual(len(COMMAND_NAME_BY_ALIAS), len(set(COMMAND_NAME_BY_ALIAS)))
        self.assertIsNone((await self.context("!reelzappytypo")).command)
        self.assertIsNone((await self.context("!nonexistentcasino")).command)
        for admin in ("start", "stop", "restart", "config", "auth", "debug", "help", "aliases"):
            self.assertEqual((await self.context("!" + admin)).command.name, admin)

    async def test_reelzappy_typo_invokes_same_existing_callback(self):
        for alias in ("reelzappy", "realzappy", "reel-zappy", "real_zappy", "rz"):
            ctx = await self.context("!" + alias)
            fixture = SimpleNamespace(send=AsyncMock())
            self.runner.reset_mock()
            await ctx.command.callback(fixture)
            self.runner.assert_awaited_once_with(fixture, "Reel Zappy", self.scope["_call_reelzappy"])
        self.assertIsNot(self.bot.get_command("realprize"), self.bot.get_command("realzappy"))

    async def test_every_alias_keeps_the_existing_manual_loop_guard(self):
        guard = self.scope["prevent_manual_casino_commands"]
        for spelling in COMMAND_NAME_BY_ALIAS:
            ctx = await self.context("!" + spelling)
            fixture = SimpleNamespace(command=ctx.command, send=AsyncMock())
            with self.subTest(spelling=spelling):
                self.assertFalse(await guard(fixture))
                fixture.send.assert_awaited_once()
        # Information-only alias lookup remains usable while the loop runs.
        fixture = SimpleNamespace(command=self.bot.get_command("aliases"), send=AsyncMock())
        self.assertTrue(await guard(fixture))
        fixture.send.assert_not_called()
        self.scope["is_main_loop_running"] = lambda: False
        self.assertTrue(await guard(SimpleNamespace(command=self.bot.get_command("realzappy"), send=AsyncMock())))

    async def test_config_and_debug_alias_map_preserve_internal_keys(self):
        normalize = self.scope["normalize_config_key"]
        for alias, expected in CONFIG_KEY_BY_ALIAS.items():
            self.assertEqual(normalize(alias.upper()), expected)
        for alias in ("fortune wins", "fortunewins", "fc", "fortune-coins"):
            self.assertEqual(normalize(alias), "fortunecoins")
        for alias in ("reelzappy", "real zappy", "real-zappy", "rz"):
            self.assertEqual(normalize(alias), "reelzappy")
        self.assertEqual(normalize("new_unknown_site"), "new_unknown_site")

    async def test_alias_lookup_is_paged_and_read_only(self):
        pages = aliases_help()
        self.assertTrue(pages)
        self.assertTrue(all(len(page) <= 1900 for page in pages))
        contents = "\n".join(pages)
        for spelling in COMMAND_NAME_BY_ALIAS:
            self.assertIn(f"`!{spelling}`", contents)
        for argument in ("reelzappy", "realzappy", "Real Zappy", "!rz"):
            self.assertEqual(aliases_help(argument), aliases_help("reelzappy"))
        self.assertIn("Unknown casino", aliases_help("notarealcasion")[0])
        ctx = SimpleNamespace(send=AsyncMock())
        await self.bot.get_command("aliases").callback(ctx, casino="realzappy")
        ctx.send.assert_awaited_once_with(aliases_help("reelzappy")[0])
        self.runner.assert_not_called()
