"""CasinoClaim dashboard directory, in the order of the README tables.

Lobbies come from the checked-in integration or a verified first-party page.
A site without a verified working lobby remains visible in the directory but
isn't opened by the dashboard. Credential keys are intentionally explicit
rather than inferred from user-entered names or URLs.
"""


def _site(site_id, name, url, key=None, *, mode="auto", note=None, keys=None):
    data = {
        "id": site_id,
        "name": name,
        "url": url,
        "credential_key": key,
        "mode": mode,
    }
    if note:
        data["note"] = note
    if keys:
        # A marker is still provided in credential_key so the form can render.
        # The server writes only the exact split keys below for such entries.
        data["credential_keys"] = list(keys)
    return data


CATALOG = [
    _site("crowncoins", "Crown Coins Casino", "https://crowncoinscasino.com/", "CROWNCOINS", mode="command"),
    _site("spinquest", "SpinQuest", "https://spinquest.com/casino/lobby", "SPINQUEST"),
    _site("modo", "Modo", "https://modo.us/lobby", "MODO", mode="command"),
    _site("sportzino", "Sportzino", "https://sportzino.com/", "SPORTZINO"),
    _site("zula", "Zula Casino", "https://www.zulacasino.com/lobby", "ZULA"),
    _site("globalpoker", "Global Poker", "https://play.globalpoker.com/", "GLOBAL_POKER"),
    _site("winbonanza", "Win Bonanza", "https://winbonanza.com/lobby", "WINBONANZA"),
    _site("americanluck", "American Luck", "https://americanluck.com/lobby", "AMERICANLUCK"),
    _site("fortunecoins", "Fortune Wins", "https://fortunewins.com/public-lobby/lobby", "FORTUNEWINSEMAIL",
          keys=("FORTUNEWINSEMAIL", "FORTUNEWINSPASSWORD")),
    _site("luckparty", "Luck Party", "https://luckparty.com/lobby", "LUCKPARTY_LOGIN"),
    _site("chumba", "Chumba Casino", "https://lobby.chumbacasino.com/", "CHUMBA", mode="command"),
    _site("realprize", "RealPrize", "https://realprize.com/", "REALPRIZE"),
    _site("chanced", "Chanced", "https://chanced.com/", "CHANCED", mode="command"),
    _site("spree", "Spree", "https://spree.com/slots", "SPREE"),
    _site("spinpals", "SpinPals", "https://www.spinpals.com/", "SPINPALS", mode="command"),
    _site("jollysweeps", "Jolly Sweeps", "https://jollysweeps.com/home", "JOLLYSWEEPS"),
    _site("chipnwin", "Chip’n WIN", "https://chipnwin.com/", "CHIPNWIN"),
    _site("dara", "Dara Casino", "https://daracasino.com/", "DARA"),
    _site("reelzappy", "Reel Zappy", "https://reelzappy.com/lobby", "REELZAPPY",
          note="Stops for any human verification; the wallet scan never submits a claim."),
    _site("gains", "Gains", "https://gains.com/", "GAINS"),
    _site("jefebet", "JefeBet", "https://www.jefebet.com/", "JEFEBET"),
    _site("jumbo", "Jumbo88", "https://jumbo88.com/games", "JUMBO"),
    _site("rollingriches", "Rolling Riches", "https://www.rollingriches.com/lobby", "ROLLING_RICHES"),
    _site("smilescasino", "Smiles Casino", "https://smilescasino.com/lobby", "SMILESCASINO", mode="command"),
    _site("wildworld", "Wild World", "https://wildworldcasino.com/", "WILDWORLD"),
    _site("zumo", "Zumo", "https://zumo.us/", "ZUMO"),
    _site("yaycasino", "Yay Casino", "https://www.yaycasino.com/lobby", "YAYCASINO"),
    _site("funrize", "Funrize", "https://funrize.com/", "FUNRIZE"),
    _site("lonestar", "Lone Star Casino", "https://lonestarcasino.com/", "LONESTAR",
          note="Site access blocks have been observed."),
    _site("sweepjungle", "SweepJungle", "https://sweepjungle.com/", "SWEEPJUNGLE"),
    _site("cashoomo", "Cashoomo", "https://cashoomo.com/main", "CASHOOMO"),
    _site("fortunewheelz", "Fortune Wheelz", "https://fortunewheelz.com/lobby", "FORTUNEWHEELZ"),
    _site("nolimitcoins", "NoLimitCoins", "https://nolimitcoins.com/", "NOLIMITCOINS"),
    _site("playtana", "Playtana", "https://playtana.com/lobby", "PLAYTANA"),
    _site("scarletsands", "Scarlet Sands", "https://scarletsands.com/lobby", "SCARLETSANDS"),
    _site("stormrush", "Stormrush", "https://stormrush.com/lobby", "STORMRUSH"),
    _site("sweepico", "Sweepico", "https://sweepico.com/lobby", "SWEEPICO"),
    _site("sweepshark", "Sweepshark", "https://sweepshark.com/lobby", "SWEEPSHARK"),
    _site("taofortune", "TaoFortune", "https://taofortune.com/lobby", "TAOFORTUNE"),
    _site("stake", "Stake.us", "https://stake.us/casino/home", mode="command",
          note="Site prohibits automated claims. No per-site credentials managed here."),
    _site("gleaming", "Gleaming", "https://game.gleamingcasino.com/lobby", mode="tracker",
          note="No active Discord command or schedule."),
    _site("dingdingding", "DingDingDing", None, mode="legacy",
          note="Legacy command; no current first-party lobby verified."),
    _site("luckyland", "LuckyLand Slots", None, mode="legacy",
          note="U.S. operations ended. This is not LuckyLand Casino."),
]
