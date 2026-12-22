"""Check the packaged loader and bot entry points without making a live claim."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import main


async def verify():
    channel = object()
    ctx = SimpleNamespace(send=AsyncMock(), channel=channel)

    async def manual_action(context, _label, action):
        await action(context, channel)

    async def debug_action(*, coro, **kwargs):
        await coro

    for site in ("americanluck", "reelzappy"):
        module_name = f"{site}API"
        entry_point = f"{site}_uc"
        module = main.API_MODULES.get(module_name)
        assert callable(getattr(module, entry_point, None)), (
            main.API_IMPORT_ERRORS.get(module_name) or f"Missing {module_name}.{entry_point}"
        )

        scheduled = next(entry.runner for entry in main.casino_loop_entries if entry.key == site)
        command = main.bot.get_command(site).callback
        with patch.object(module, entry_point, new_callable=AsyncMock) as run:
            # Verify the actual dispatch routes, not just that the file imports.
            await scheduled(channel)
            run.assert_awaited_once_with(None, channel)
            run.reset_mock()
            with patch.object(main, "_run_manual_casino_command", side_effect=manual_action):
                await command(ctx)
            run.assert_awaited_once_with(ctx, channel)
            run.reset_mock()
            with patch.object(main, "run_with_periodic_screenshots", side_effect=debug_action):
                await main._debug_worker_flow(ctx, channel, site)
            run.assert_awaited_once_with(ctx, channel)

        # Even a stale callable copied into main's globals must not hide
        # an import failure or send the command down the wrong route.
        with patch.dict(main.API_MODULES):
            main.API_MODULES.pop(module_name)
            try:
                await scheduled(channel)
            except RuntimeError as exc:
                assert module_name in str(exc) and "failed to load" in str(exc)
            else:
                raise AssertionError(f"{module_name} should report its import failure.")

    print("Verified packaged imports and scheduled, manual, and debug dispatch for both sites.")


if __name__ == "__main__":
    asyncio.run(verify())
