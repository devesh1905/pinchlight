"""What a pinch never presses: sending, paying, deleting, approving. English, and Tamil as it is
often typed in Latin letters. In doubt: the mouse."""
import re

WORDS = (
    "send|pay|book|place order|confirm|submit|delete|buy|subscribe|anuppu|anupu|anuppunga|anuppidu|seluthu|seluthunga|kattu|panam kattu|pay pannu|"
    "urudhi|urudhipaduthu|confirm pannu|ok pannu|neekku|neekkunga|azhi|delete pannu|book pannu|order pannu|vaangu|vangu|order|post|publish|share|reply|"
    "call|cancel|remove|uninstall|transfer|recharge|donate|withdraw|purchase|checkout|reset|erase|factory reset|clear data|clear all data|unsubscribe|"
    "unfollow|block|log out|logout|sign out|signout|change password|request|accept|approve|authorize|allow|grant|agree|install|apply now|easy apply|"
    "quick apply|invite|upload|check out|add money|add funds|redeem|renew|upgrade|free trial|reserve|schedule|bid|deactivate|disconnect account|"
    "close account|discard|empty trash|move to trash|move to bin|clear chat|clear history|clear all|leave|exit group|report|empty recycle bin|overwrite|"
    "replace|format disk|format drive|quick format|wipe|run as administrator|don't save|don\u2019t save|shut down|restart|permanently").split("|")
TAMIL = "அனுப்பு", "செலுத்து", "உறுதிப்படுத்து", "நீக்கு"
SOCIAL = ("like|love|react|reaction|follow|connect|comment|repost|retweet|forward|join|add friend|add|poke|wave|story|stories|status update|go live|record|"
          "voice message|answer|decline").split("|")
YES = "yes|yes to all|ok|okay|continue|proceed|finish|aama|seri".split("|")
CONTROL = set("cmd powershell pwsh windowsterminal wt conhost openconsole mintty bash wsl code claude regedit mmc taskmgr msiexec mstsc rustdesk anydesk teamviewer".split())
SETTINGS = {"systemsettings", "sechealthui", "securityhealthhost", "control"}
CHATS = set("whatsapp whatsapp.root telegram unigram signal discord slack teams ms-teams messenger instagram skype zoom beeper texts linkedin phoneexperiencehost yourphone olk outlook hxoutlook thunderbird".split())
JOINTS = re.compile(r"[_.\-]+|(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
LONG = 4                    # words: longer names of links and list items are headlines, in them only the first two tell what a click does


def _whole(words):
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w).replace(r"\ ", r"[\s\-]+") for w in words) + r")(?!\w)", re.I)


RISKY, FRIENDS = _whole(WORDS), _whole(SOCIAL)


def keeps(program, found, rect, window):
    """True: this stays with the mouse. found: (kind, names, password, switch) from desk.what. rect, window: places in pixels."""
    program, (kind, names, secret, switch) = (program or "").lower(), found
    if not program or program in CONTROL or secret or (program in SETTINGS and switch):
        return True
    names = [n for n in (JOINTS.sub(" ", n).strip() for n in names) if n]
    if not names and kind in ("button", "check", "radio", "menu"):          # nobody can tell what it does
        return True
    for n in names:
        if kind in ("link", "item", "picture") and len(n.split()) > LONG:
            n = " ".join(n.split()[:2])
        if RISKY.search(n) or any(w in n for w in TAMIL) or n.lower().rstrip(".!") in YES:
            return True
        if program in CHATS and FRIENDS.search(n):
            return True
        if n.lower() == "close" and window and window[2] - rect[2] < 20 and rect[1] - window[1] < 20:       # the whole window
            return True
    return False
