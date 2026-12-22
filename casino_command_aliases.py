"""Explicit Discord spellings for existing casino commands.

No fuzzy matching: a typo must never dispatch to a different casino. All
alternate spellings are registered on the original discord.py Command, so
its callback and checks are identical to the canonical command's.
"""

# Canonical command -> short names and common spelling variants. Discord
# reads a command only up to the first whitespace; hyphens, underscores and
# compact names are supported instead. Keep abbreviations unambiguous.
CASINO_COMMAND_ALIASES = {
    "realprize": ("rp", "real-prize", "real_prize", "realprizecasino"),
    "zula": ("zulacasino", "zula-casino", "zula_casino", "zc"),
    "sportzino": ("sz", "sport-zino", "sport_zino", "sportszino", "sportzinocasino"),
    "nolimitcoins": ("nlc", "nolimit", "no-limit", "no_limit", "no-limit-coins", "no_limit_coins", "nolimitcasino"),
    "funrize": ("fr", "fun-rize", "fun_rize", "funrise", "funrizecasino"),
    "yaycasino": ("yay", "yc", "yay-casino", "yay_casino"),
    "reelzappy": ("rz", "realzappy", "reel-zappy", "reel_zappy", "real-zappy", "real_zappy", "reelzappycasino"),
    "globalpoker": ("gp", "global-poker", "global_poker", "globalpokercasino"),
    "jefebet": ("jefe", "jb", "jefe-bet", "jefe_bet", "jefebetcasino"),
    "smilescasino": ("smiles", "smilecasino", "smiles-casino", "smiles_casino", "smc"),
    "dara": ("daracasino", "dara-casino", "dara_casino", "dc"),
    "jumbo": ("jumbo88", "jumbo-88", "jumbo_88", "j88", "jumbocasino"),
    "spree": ("spreecasino", "spree-casino", "spree_casino"),
    "wildworld": ("ww", "wild-world", "wild_world", "wildworldcasino"),
    "lonestar": ("ls", "lone-star", "lone_star", "lonestarcasino"),
    "gains": ("gainscasino", "gains-casino", "gains_casino"),
    "stormrush": ("sr", "storm-rush", "storm_rush", "stormrushcasino"),
    "scarletsands": ("scarlet", "scs", "scarlet-sands", "scarlet_sands", "scarletsandscasino"),
    "playtana": ("pt", "play-tana", "play_tana", "playtanacasino"),
    "cashoomo": ("cashomo", "cash-oomo", "cash_oomo", "cashoomocasino"),
    "taofortune": ("tao", "tf", "tao-fortune", "tao_fortune", "taofortunecasino"),
    "sweepjungle": ("sj", "sweep-jungle", "sweep_jungle", "sweepjunglecasino"),
    "zumo": ("zumous", "zumo.us", "zumocasino", "zumo-casino", "zumo_casino"),
    "jollysweeps": ("jolly", "js", "jolly-sweeps", "jolly_sweeps", "jollysweepscasino"),
    "sweepico": ("sweep-ico", "sweep_ico", "sweepicocasino", "sweepic"),
    "sweepshark": ("sshark", "sweep-shark", "sweep_shark", "sweepsharkcasino"),
    "chipnwin": ("cnw", "chip-n-win", "chip_n_win", "chipandwin", "chip-nwin", "chipnwincasino"),
    "crowncoins": ("crown", "ccc", "crown-coins", "crown_coins", "crowncoinscasino"),
    "americanluck": ("aluck", "a-luck", "a_luck", "al", "american-luck", "american_luck", "americanluckcasino"),
    "luckparty": ("luckyparty", "lp", "luck-party", "lucky-party", "luck_party", "lucky_party", "luckpartycasino", "luckypartycasino"),
    "winbonanza": ("wb", "win-bonanza", "win_bonanza", "winbonanzacasino"),
    "modo": ("modous", "modo.us", "modocasino", "modo-casino", "modo_casino"),
    "rollingriches": ("rr", "rolling-riches", "rolling_riches", "rollingrichescasino"),
    "luckyland": ("ll", "lucky-land", "lucky_land", "luckylandslots", "lucky-land-slots", "luckylandcasino"),
    "stake": ("stakeus", "stake.us", "stake-us", "stake_us", "stakecasino"),
    "fortunewheelz": ("fzw", "fortune-wheelz", "fortune_wheelz", "fortunewheels", "fortune-wheels", "fortunewheelzcasino"),
    "fortunewins": ("fw", "fc", "fortunecoins", "fortune-wins", "fortune_wins", "fortune-coins", "fortune_coins", "fortunewinscasino", "fortunecoinscasino"),
    "spinquest": ("sq", "spin-quest", "spin_quest", "spinquestcasino"),
    "spinpals": ("spals", "spin-pals", "spin_pals", "spinpal", "spinpalcasino", "spinpalscasino"),
    "chumba": ("chumbacasino", "chumba-casino", "chumba_casino"),
    "chanced": ("chancedcasino", "chanced-casino", "chanced_casino", "chanced.com"),
    "dingdingding": ("ddd", "ding", "ding-ding-ding", "ding_ding_ding", "dingdingdingcasino"),
}

# Legacy multiword registrations are retained in the command registry;
# Discord prefix messages cannot invoke them directly.
LEGACY_SPACE_ALIASES = {'realprize': ('real prize',), 'zula': ('zula casino',), 'nolimitcoins': ('no limit', 'no limit coins'), 'yaycasino': ('yay casino',), 'globalpoker': ('global poker',), 'jefebet': ('jefebet casino', 'jefe bet'), 'smilescasino': ('smiles casino',), 'americanluck': ('american luck',), 'winbonanza': ('win bonanza',), 'rollingriches': ('rolling riches',), 'luckyland': ('lucky land',), 'fortunewheelz': ('fortune wheelz',), 'fortunewins': ('fortune wins', 'fortune coins')}

# The Fortune Wins Discord command intentionally retains the historical
# scheduler/config key; don't rename persisted settings or site identities.
CONFIG_KEY_OVERRIDES = {"fortunewins": "fortunecoins"}


def _normalized(value):
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def _build_alias_maps():
    commands = {}
    config = {}
    for name, aliases in CASINO_COMMAND_ALIASES.items():
        config_key = CONFIG_KEY_OVERRIDES.get(name, name)
        for spelling in (name, *aliases):
            if not spelling or any(ch.isspace() for ch in spelling):
                raise ValueError(f"Invalid Discord casino alias: {spelling!r}")
            token = spelling.casefold()
            if token in commands:
                raise ValueError(f"Duplicate Discord casino alias: {token}")
            commands[token] = name
            # Explicit aliases also work in existing config/debug arguments,
            # including their normalized space/hyphen/underscore spellings.
            for key in (token, _normalized(token)):
                existing = config.get(key)
                if existing is not None and existing != config_key:
                    raise ValueError(f"Ambiguous casino alias: {key}")
                config[key] = config_key
    return commands, config


COMMAND_NAME_BY_ALIAS, CONFIG_KEY_BY_ALIAS = _build_alias_maps()


def aliases_for(command):
    """Return a fresh list for the discord.py decorator."""
    return [*CASINO_COMMAND_ALIASES[command], *LEGACY_SPACE_ALIASES.get(command, ())]


def aliases_help(site="", max_length=1900):
    """Return bounded Discord messages; no site actions or browser access."""
    if site.strip():
        name = COMMAND_NAME_BY_ALIAS.get(site.strip().casefold().lstrip("!"))
        if name is None:
            key = CONFIG_KEY_BY_ALIAS.get(_normalized(site))
            if key is not None:
                name = next((command for command in CASINO_COMMAND_ALIASES
                             if CONFIG_KEY_OVERRIDES.get(command, command) == key), None)
        if name is None:
            return ["Unknown casino command. Use `!aliases` to see the full list."]
        names = (name,)
    else:
        names = sorted(CASINO_COMMAND_ALIASES)
    header = "**Casino command aliases** (all use the original command):"
    messages = []
    page = header
    for name in names:
        line = "\n`!" + name + "`: " + ", ".join(f"`!{a}`" for a in CASINO_COMMAND_ALIASES[name])
        if len(page) + len(line) > max_length:
            messages.append(page)
            page = header
        page += line
    messages.append(page)
    return messages
