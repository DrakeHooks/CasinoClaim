"""Master veto and per-site override for live Teach & Learn actions.

This policy never enables captures or grants permission for an action. Legacy
adapter behavior does not consult it.
"""
from teach_capture import SITES


ONLY = "adapter_only"
WITH = "adapter_with_teach"
INHERIT = "inherit"


def initial(data=None):
    data = data or {}
    # Preserve previously granted decisions on upgrade. A new configuration
    # begins adapter-only. The mode alone never creates an approval.
    prior = any(data.get(k) for k in ("popup_rules","close_searches","claim_fallbacks"))
    return {"default": WITH if prior else ONLY, "sites": {}}


def valid(data):
    return (isinstance(data,dict) and set(data)=={"default","sites"} and
            data["default"] in (ONLY,WITH) and isinstance(data["sites"],dict) and
            all(site in SITES and mode in (ONLY,WITH) for site,mode in data["sites"].items()))


def allows(data,site):
    policy=data.get("adapter_policy")
    return (bool(SITES.get(site,(None,()))[1]) and isinstance(policy,dict) and policy.get("default")==WITH and
            isinstance(policy.get("sites"),dict) and policy["sites"].get(site,INHERIT) in (WITH,INHERIT))


def update(data,body):
    policy=data["adapter_policy"]
    scope,mode=body.get("scope"),body.get("mode")
    if scope=="global" and set(body)=={"action","scope","mode"} and mode in (ONLY,WITH):
        policy["default"]=mode
        return
    site=body.get("site")
    if (scope=="site" and set(body)=={"action","scope","site","mode"} and isinstance(site,str)
            and site in SITES and mode in (ONLY,WITH,INHERIT)):
        if mode==INHERIT:
            policy["sites"].pop(site,None)
        else:
            policy["sites"][site]=mode
        return
    raise ValueError("Choose a valid global or site adapter mode.")
