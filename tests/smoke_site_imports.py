"""Exercise the Docker-packaged loader and American Luck scheduler without a live claim."""

import asyncio
from unittest.mock import AsyncMock, patch

import main


async def verify():
    for module_name, entry_point in (
        ("americanluckAPI", "americanluck_uc"),
        ("reelzappyAPI", "reelzappy_uc"),
    ):
        module = main.API_MODULES.get(module_name)
        assert callable(getattr(module, entry_point, None)), (
            main.API_IMPORT_ERRORS.get(module_name) or f"Missing {module_name}.{entry_point}"
        )

    # Use the same scheduled callback as the deployed bot, but replace the
    # site runner before calling it so there is no login or external traffic.
    channel = object()
    module = main.API_MODULES["americanluckAPI"]
    with patch.object(module, "americanluck_uc", new_callable=AsyncMock) as mock_run:
        await main._run_americanluck(channel)
        mock_run.assert_awaited_once_with(None, channel)

    with patch.dict(main.API_MODULES, {}):
        main.API_MODULES.pop("americanluckAPI")
        try:
            await main._run_americanluck(channel)
        except RuntimeError as exc:
            assert "failed to load" in str(exc)
        else:
            raise AssertionError("A failed import should produce a useful startup error.")

    print("Verified packaged American Luck and Reel Zappy imports and American Luck dispatch.")


if __name__ == "__main__":
    asyncio.run(verify())
