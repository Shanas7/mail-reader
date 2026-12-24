"""Follows the applications you sent: which ones there are, and what came back.

Rules read the clear cases. The AI on this computer reads the others and names the company, because an
answer often comes from another address than the one you applied to. Nothing the AI says is used unless
the sentence, the company and the role it names are really in the email.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import parseaddr

from .clean import sentences

STAGES = {"applied": "Applied", "reply": "Replied", "next": "Next round", "accepted": "Accepted", "rejected": "Rejected"}
NEWS = ("accepted", "rejected", "next", "reply")   # what you are told about


@dataclass
class Reading:
    stage: str = ""       # one of STAGES, or "" when it isn't about an application of yours
    sure: bool = False
    quote: str = ""
    company: str = ""
    role: str = ""
    ask_ai: bool = False  # worth a look by the AI


ABOUT = re.compile(
    r"\byour (?:recent |job |internship |online )?(?:application|candidature|candidacy)\b(?! form| number| id\b)|\byour (?:registration|form) for the (?:post|position|role|job)\b|\byou(?:'ve| have)? (?:recently |successfully )?applied (?:for|to|at)\b"
    r"|\b(?:thank you|thanks) for (?:applying|submitting|your interest in (?:the|our|joining|working|a career|an?|[A-Z]))|\b(?:received|have) your (?:cv|resume)\b", re.I)
LOOSE = re.compile(
    ABOUT.pattern + r"|\bregret to\b|\bunfortunately\b|\bshortlisted\b|\boffer letter\b|\boffer of employment\b|\b(?:join|joining) (?:us|our team)\b|\bnot (?:been )?selected\b"
    r"|\byou(?:'ve| have| are| were)?(?: been)? (?:selected|hired|accepted|admitted|cleared)\b|\byour (?:interview|admission)\b|\binterview (?:invitation|scheduled)\b|\bnext round\b"
    r"|\bhiring process\b|\b(?:the|this) (?:role|position)\b", re.I)
_THING = r"(?:loans?|(?:credit|debit|gold|sim|ration) cards?|cards?|leave|visas?|passport|insurance|policy|refund|kyc|mortgage|connection|licen[cs]e|account)"
# Enough to ask the AI about an email from a mailing list, not enough to decide.
YOURS = re.compile(r"\byour (?:form|registration|(?:test |exam |interview )?(?:score|result)s?|interview|test|candidature|performance|selection|admission|offer)\b|\byou (?:did not|didn't|have not|haven't|have|were|are) (?:qualif\w+|clear\w*|been (?:awarded|allotted))\b", re.I)
ELSE = re.compile(rf"\b{_THING} applications?\b|\bappl(?:ications?|ying|ied) (?:for|to)\b[^.\n]{{0,60}}\b{_THING}\b", re.I)
ADVERT = re.compile(r"\b(?:\d+% (?:off|scholarship|discount)|enrol\w* now|register now|offer ends|seats? left|masterclass|webinar|discount|voucher|cashback|reward|prize|free (?:upgrade|trial|course)"
                    r"|apply now|new (?:jobs|openings)|jobs? for you|similar jobs)\b", re.I)
EVERYONE = re.compile(r"^(?:dear|hello|hi|attention)?\s*(?:all|students|candidates|applicants|friends|everyone|team|participants)\b[ ,:!-]*$|\b(?:list of|following) (?:\w+ )?(?:students|candidates|applicants)\b", re.I | re.M)
MAYBE = re.compile(r"\b(?:if|whether|in case|only|unless|until|should you)\b", re.I)

REJECTED = re.compile(
    r"\bregret to (?:inform|say|tell|let|advise)\b|\b(?:not|n't) (?:be )?(?:moving|move|going|go|proceeding|proceed|progressing|progress|taking|take|considering|able to)\b[^.]{0,50}"
    r"\b(?:forward|ahead|further|your application|you)\b|\b(?:move|moving|moved|proceed\w*|go|going|gone)(?: forward| ahead)? with (?:other|another|different) (?:candidates?|applicants?)\b"
    r"|\b(?:not|n't) (?:been )?(?:selected|shortlisted|successful|chosen)\b|\bapplication\b[^.]{0,40}\bunsuccessful\b|\bno longer (?:under consideration|being considered|in consideration)\b"
    r"|\bunable to offer you\b|\b(?:chose|chosen|selected) (?:someone else|another candidate|other candidates)\b", re.I)
ACCEPTED = re.compile(
    r"\b(?:pleased|delighted|happy|glad|excited|thrilled) to (?:offer you|extend (?:you )?an? offer|extend (?:you )?the offer|confirm your (?:selection|appointment))\b"
    r"|\b(?:like to )?offer you (?:the|a|an) (?:position|role|post|job|internship|place|seat)\b|\byour offer letter is\b|\bapplication\b[^.]{0,50}\b(?:has been|was|is) (?:accepted|successful)\b"
    r"|\byou(?:'ve| have| are| were)(?: been)? (?:selected|accepted|hired|admitted|chosen) (?:for|as|to|into) (?:the|our|an?) [^.]{0,70}"
    r"\b(?:position|role|job|internship|intern|programme|program|post|fellowship|trainee|engineer|analyst|developer)\b", re.I)
NEXT = re.compile(
    r"\byou(?:'ve| have| are| were)(?: been)? shortlisted\b|\b(?:invite|inviting|invited) you (?:to|for) (?:an?|the|our|your)?\s?(?:[\w-]+ ){0,3}(?:interview|assessment|test|round|discussion)\b"
    r"|\b(?:moved?|advanced?|progress(?:ed)?|through|qualified) to the (?:next|second|final|interview) (?:round|stage|step)\b|\bcleared the (?:\w+ ){1,3}(?:round|test|stage)\b"
    r"|\byour interview (?:is|has been) (?:scheduled|confirmed)\b", re.I)
APPLIED = re.compile(
    r"\b(?:thank you|thanks) for (?:applying|submitting your application|your application)\b|\byour application\b[^.\n]{0,90}\b(?:was|has been|is) (?:successfully )?(?:sent|submitted|received)\b"
    r"|\b(?:received|got) your (?:job |internship )?(?:application|cv|resume|documents)\b|\byour (?:registration|form) for the (?:post|position|role|job)\b[^.\n]{0,90}\b(?:complete|completed|submitted|received|successful)\b|\bsuccessfully (?:applied|submitted your application)\b|\bapplication (?:submitted|received|confirmation|successful)\b", re.I)
SOMEBODY = re.compile(r"\bI (?:got|was|am|have been|'ve been|have (?:joined|accepted|received))\b(?! (?:sorry|happy|glad|pleased|delighted|writing|afraid))|\b(?:he|she|they|my \w+) (?:got|was|were|has been|have been)\b"
                      r"|\bmy (?:interview|offer|application|new job|test|exam)\b|\bthe candidate\b", re.I)   # news of a friend or a colleague
JOBLIKE = re.compile(r"\b(?:applications?|applied|join|salary|notice period|jobs?|roles?|positions?|posts?|vacanc(?:y|ies)|openings?|careers?|interview\w*|intern\w*|hiring|recruit\w*|candidat\w*|candidature|resume|cv|offer letter|appoint\w*|joining|employment|admissions?"
                     r"|scholarships?|fellowships?|degree|course|programme|assessment|shortlist\w*|portfolio|seat)\b", re.I)
SELECTION = re.compile(r"\b(?:applications?|applied|applying|candidat\w*|interview\w*|shortlist\w*|hiring|recruit\w*|careers?|roles?|positions?|jobs?|internships?|vacanc\w*|selection|joining|offer|scholarship|fellowship|admissions?)\b", re.I)
NOT_A_ROLE = re.compile(r"\b(?:tests?|assessments?|exams?|interviews?|rounds?|applications?|not (?:specified|mentioned))\b", re.I)
YOUR_PAPERS = re.compile(r"\byour (?:\w+ )?(?:application|resume|cv|profile|candidature|interview|portfolio)\b", re.I)
AGENCY = re.compile(r"\b(?:our client|a client|behalf of|recruit for|hiring (?:for|partner)|consultan(?:ts|cy)|staffing)\b", re.I)
HAS_WORD = {  # the AI's answer must rest on a sentence that can mean this
    "applied": re.compile(r"\b(?:received|got|submitted|sent|applied|registered|thank you|thanks|confirm\w*|registration|complete\w*|forwarded|passed|pass)\b", re.I),
    "next": re.compile(r"\b(?:interview\w*|tests?|assessments?|exams?|rounds?|stages?|steps?|shortlisted|qualified|cleared|invit\w*|discussion|call|meet\w*|group|selected|link|chat|talk|visit|come|attend|slot|schedul\w*)\b", re.I),
    "rejected": re.compile(r"\b(?:not|no|unfortunately|regret|sorry|unable|unsuccessful|other|another|others|someone else|somebody else|filled|no longer|cannot|picked|chose|chosen|different|closed|declined|rejected|apply again|below)\b|n[’']t\b", re.I),
    "accepted": re.compile(r"\b(?:offer\w*|selected|congratulations|welcome|accept\w*|hired|join\w*|admitted|admission|appoint\w*|successful|pleased|delighted|happy|glad|awarded|granted|allotted|yours|contract|chosen|start)\b", re.I),
}


def read_application(subject: str, text: str, *, group: str, bulk: bool, has_id: bool = False) -> Reading:
    """What the rules can tell. "Congratulations" and "selected" alone prove nothing: most of those emails are adverts,
    or lists for everybody. One that contains your own ID is about you."""
    whole = f"{subject}\n{text}"
    about = has_id or bool(ABOUT.search(whole))
    yours = bool(YOURS.search(whole)) and group in ("job", "test", "meeting", "other")
    if bulk and not yours and not LOOSE.search(whole) and not APPLIED.search(whole):
        return Reading()
    if ELSE.search(whole) or EVERYONE.search(whole) and not has_id:  # a loan, a card, a day off; or a notice to a whole class
        return Reading()
    advert = ADVERT.search(whole)
    if group == "newsletter" and bulk and not about:
        return Reading()
    lines = [subject, *sentences(text)]
    for stage, pattern in (("rejected", REJECTED), ("accepted", ACCEPTED), ("next", NEXT), ("applied", APPLIED)):
        for line in lines:
            m = pattern.search(line)
            if not m or MAYBE.search(line[:m.start()]):
                continue
            # A list can send all of these as bait, so there the email must also speak of your application.
            sure = not advert and bool(about or not bulk and group in ("job", "test", "meeting"))
            if stage == "applied":
                sure = bool(about) and group != "newsletter" and not re.search(ADVERT.pattern.replace("|similar jobs", ""), whole, re.I)
            return Reading(stage, sure, line[:300], *find_names(subject, text), True)
    # People write in their own words, so the AI reads what a person sent, unless the topic is clearly something else.
    return Reading("", False, "", *find_names(subject, text), about or yours and not advert or not bulk and not advert and group != "bill")


def combine(rules: Reading, ai, sender: str, text: str) -> Reading:
    """The rules keep the last word on the stage where they were sure. The AI fills in the rest."""
    company = ai.company or rules.company
    other = re.escape(rules.company)
    if other and same_company(company, sender) and re.search(rf"\b(?:to|at|by) {other}|{other}[^.\n]{{0,20}} (?:has|have)\b", text):
        company = rules.company   # the AI named the website that passed the application on
    return Reading(rules.stage if rules.sure else ai.stage, rules.sure or bool(ai.stage), rules.quote if rules.sure else ai.quote, company, ai.role or rules.role)


# -- names --------------------------------------------------------------------
_WORD = r"[A-Z0-9][\w&'’-]*(?:\.\w[\w&'’-]*)*"
_NAME = rf"{_WORD}(?: (?:{_WORD}|&|(?:of|and|for)(?= [A-Z])))*"
COMPANY = [re.compile(p, re.M) for p in (
    rf"({_NAME}) (?:has|have) (?:invited you|received your|reviewed your|shortlisted you|closed your|declined your|viewed your)",
    rf"(?:sent to|[Aa]pplying to|[Aa]pplied to|application to|application with|interest in joining|interest in working (?:at|with)|interest in) (?:the )?({_NAME})",
    rf"(?:[Pp]osition|[Rr]ole|[Ii]nternship|[Oo]pening|[Pp]ost|[Jj]ob|[Pp]rogramme|[Cc]ourse|{_NAME}) (?:at|with) (?!the\b)({_NAME})",
    rf"(?:[Pp]osition|[Rr]ole|[Oo]pening|[Pp]ost|[Jj]ob) in (?!the\b)({_NAME})")]
ROLE = [re.compile(p) for p in (
    rf"(?:position|post|role|job) of (?:an? |the )?({_NAME}(?: in {_NAME})?)",
    rf"(?:for|as) (?:the |an? |our )?({_NAME}(?: in {_NAME})?)(?= (?:role|position|post|job|opening|internship|vacancy)\b)",
    rf"(?:[Aa]pplication|[Aa]pplying|[Aa]pplied) (?:for|to) (?:the |an? )?({_NAME}(?: in {_NAME})?)")]
NAMED_ROLE = re.compile(rf"(?:[Tt]he|[Yy]our|[Oo]ur|[Aa]n?|^) ?({_NAME}) (?:role|position|post|job|vacancy|opening)\b", re.M)
ROLE_WORD = re.compile(r"\b(?:engineer|developer|analyst|intern\w*|trainee|manager|designer|associate|consultant|assistant|executive|officer|clerk|writer|researcher|scientist|programme|program|course|scholarship|"
                       r"fellowship|msc|mba|mca|btech|mtech|phd|lead|specialist|administrator|architect|tester|teacher|lecturer|apprentice)\b", re.I)
PORTALS = re.compile(r"linkedin|naukri|indeed|glassdoor|internshala|unstop|foundit|monster|shine|wellfound|instahyre|cutshort|hirist|apna|workday|greenhouse|lever|ashby|smartrecruiters|"
                     r"workable|bamboohr|icims|taleo|successfactors|zohorecruit|freshteam|hackerrank|hackerearth|mettl|codility|google|microsoft forms|handshake|superset", re.I)
PUBLIC = re.compile(r"^(?:gmail|googlemail|yahoo|ymail|outlook|hotmail|live|icloud|me|rediffmail|proton|protonmail|zoho|aol|msn)\.", re.I)
STAFF = re.compile(r"\b(?:careers?|hiring|recruit(?:ment|ing|er|ers)?|talent(?: acquisition)?|hr|human resources|jobs?|people|team|no-?reply|notifications?|campus|admissions?|desk|office|support|via .*|department)\b|[|()<>\"]", re.I)
LEGAL = {"pvt", "private", "ltd", "limited", "inc", "llc", "llp", "corp", "corporation", "co", "company", "the", "gmbh", "plc", "and", "of", "india"}
COMMON = {"technologies", "technology", "tech", "solutions", "services", "systems", "labs", "lab", "software", "global", "international", "group", "studio", "consulting", "infotech", "institute",
          "university", "college", "bank", "foods", "health", "motors", "digital", "ventures"}


COURSE = re.compile(r"\b(?:programme|program|course|scholarship|fellowship|degree|diploma|msc|mba|mca|btech|mtech|phd|intern|internship)\b", re.I)


def find_names(subject: str, text: str) -> tuple[str, str]:
    """The company and the role. "Clerk in Port Trust" names a company, "MSc in Statistics" doesn't."""
    role = find_role(subject, text)
    if " in " in role and not COURSE.search(role):
        role = role.partition(" in ")[0]
    return find_company(subject, text, role), role


def find_company(subject: str, text: str, role: str = "") -> str:
    for pattern in COMPANY:
        for part in (subject, text):
            for m in pattern.finditer(part):
                name = tidy_company(m[1])
                if name and not ROLE_WORD.search(name) and len(name) > 2 and name.lower() not in ("we", "they", "you", "our", "the", "your") and name.lower() not in role.lower():
                    return name
    return ""


def find_role(subject: str, text: str) -> str:
    """The job title or course, when the email writes it the usual way. Otherwise a short line of its own that is a title."""
    for pattern in ROLE:
        for part in (text, subject):
            for m in pattern.finditer(part):
                if ROLE_WORD.search(m[1]):
                    return m[1].strip(" .,-")[:80]
    for part in (text, subject):
        if (m := NAMED_ROLE.search(part)) and m[1].lower() not in ("the", "this", "your", "our", "new", "a", "an"):
            return m[1].strip(" .,-")[:80]
    for line in text.split("\n")[:12]:
        if len(line) < 60 and re.fullmatch(rf"{_NAME}(?: in {_NAME})?", line.strip()) and re.search(ROLE_WORD.pattern + "$", line.strip(), re.I):
            return line.strip()
    return ""


def tidy_company(name: str) -> str:
    name = re.sub(r"\s+", " ", name.split("\n")[0]).strip(" .,-!:'’")
    return re.sub(r"(?:,? (?:Pvt|Private|Ltd|Limited|Inc|LLC|LLP|GmbH|Plc)\.?)+$", "", name, flags=re.I)[:80]


def company_of_sender(name: str, addr: str) -> str:
    """The sender's own name without "Careers" and the like, or the name in the web address when a person writes."""
    if PORTALS.search(addr.partition("@")[2]) or PORTALS.search(name):
        return ""
    if m := re.search(r"\b(?:from|at|@) (.+)$", name):
        return tidy_company(m[1])
    rest = " ".join(STAFF.sub(" ", name).split()).strip(" .,-&")
    if rest and (rest != " ".join(name.split()) or _word(rest) in _word(addr.partition("@")[2])):
        return tidy_company(rest)
    host = addr.partition("@")[2]
    return "" if not host or PUBLIC.match(host) else domain(addr).partition(".")[0].replace("-", " ").title()


def domain(addr: str) -> str:
    """The organisation's own part of an address: "hr@mail.nimbus.co.in" gives "nimbus.co.in"."""
    parts = parseaddr(addr)[1].lower().partition("@")[2].split(".")
    keep = 3 if len(parts) > 2 and parts[-2] in ("co", "com", "ac", "edu", "org", "gov", "net") and len(parts[-1]) == 2 else 2
    host = ".".join(parts[-keep:])
    return "" if len(parts) < 2 or PUBLIC.match(host) or PORTALS.search(host) else host


def _word(text: str) -> str:
    return re.sub(r"[\W_]", "", text).lower()


def _core(company: str) -> list[str]:
    words = [w for w in re.findall(r"[^\W_]+", company.lower()) if w not in LEGAL]
    return [w for w in words if w not in COMMON] or words


def same_company(a: str, b: str) -> bool:
    one, two = _core(a), _core(b)
    if not one or not two:
        return False
    short, long = sorted((one, two), key=len)
    if long[:len(short)] == short and len("".join(short)) >= 3 or "".join(one) == "".join(two) or _word(a) == _word(b):
        return True
    letters = "".join(short)  # "TVCS" for "Tata Vistara Consulting Services"
    full = [w for w in re.findall(r"[^\W_]+", (b if short is one else a).lower()) if w not in LEGAL]
    return len(short) == 1 and len(letters) >= 3 and len(full) >= 3 and letters == "".join(w[0] for w in full)


def same_role(a: str, b: str) -> bool:
    one, two = sorted((_role_words(a), _role_words(b)), key=len)
    return bool(one) and len(one & two) / len(one) >= 0.6


def _role_words(text: str) -> set[str]:
    """The words that count, without their endings: "analytics internship" and "Analyst Intern" have the same ones."""
    return {w[:5] for w in re.findall(r"[^\W_]+", text.lower()) if w not in ("the", "a", "an", "of", "in", "and", "for", "at", "role", "position", "job", "post")}


def role_in(role: str, text: str) -> bool:
    """Whether a stretch of the text has every word of the role."""
    wanted, words = _role_words(role), [w[:5] for w in re.findall(r"[^\W_]+", text.lower())]
    return bool(wanted) and any(wanted <= set(words[i:i + len(wanted) + 3]) for i, w in enumerate(words) if w in wanted)


def named_in(company: str, *fields: str) -> bool:
    core = _core(company)
    return len("".join(core)) >= 3 and any(re.search(r"(?<!\w)" + r"\W+(?:(?:and|of|the)\W+)?".join(map(re.escape, core)) + r"(?!\w)", f, re.I) for f in fields)


# -- which application is it about? -------------------------------------------
def match(apps: list[dict], *, sender: str, addr: str, subject: str, text: str, company: str = "", role: str = "") -> tuple[dict | None, list[dict]]:
    """The application an email is about, or None with the ones it could be. `apps` has the latest first."""
    host, whole = domain(addr), f"{subject}\n{text}"
    found = [a for a in apps if company and same_company(a["company"], company)]
    found = found or [a for a in apps if host and host in a["domains"].split()]
    if not found and not company and (own := company_of_sender(sender, addr)):
        found = [a for a in apps if same_company(a["company"], own)]
    found = found or [a for a in apps if a["company"] and named_in(a["company"], sender, subject, host.partition(".")[0].replace("-", " "))]
    if not found and not company:
        found = [a for a in apps if a["company"] and named_in(a["company"], text)]
    if found:
        same = [a for a in found if a["role"] and (role and same_role(a["role"], role) or role_in(a["role"], whole))]
        if same:
            return same[0], []
        open_ones = [a for a in found if not role or not a["role"]]
        if len({(_word(a["company"]), _word(a["role"])) for a in open_ones}) == 1:
            return open_ones[0], []
        return None, open_ones   # several jobs at this company, or a job there that isn't in the list yet
    # Another name altogether, but the same job: worth asking the AI about, unless the email names another company itself.
    if company and not AGENCY.search(whole):
        return None, []
    return None, [a for a in apps if a["role"] and (same_role(a["role"], role) if role else role_in(a["role"], whole))]


# -- applications you sent by email -------------------------------------------
RESUME = re.compile(r"(?<![a-z])(?:resume|cv|curriculum|cover[ _-]?letter|bio-?data)(?![a-z])", re.I)
APPLYING = re.compile(r"\b(?:job|internship) application\b|\bapplication for (?:the |an? )?[\w ]{2,60}\b(?:position|role|post|job|internship|intern|trainee|engineer|developer|analyst)\b"
                      r"|\b(?:applying|apply|interested in applying) (?:for|to) (?:the|an?|your|this)\b|\b(?:attached|attaching|enclosed)\b[^.\n]{0,40}\b(?:resume|cv)\b", re.I)


def sent_application(subject: str, text: str, attachments: list[str], to: str) -> dict | None:
    """An application you emailed yourself. Only the company, the role and the date are kept, never the email."""
    if re.match(r"\s*(?:re|fwd?|aw)\s*:", subject, re.I) or ELSE.search(subject):
        return None
    if not (any(RESUME.search(a) for a in attachments) or APPLYING.search(f"{subject}\n{text}")):
        return None
    name, addr = parseaddr(to)
    company = find_company(subject, text) or company_of_sender(name or addr, addr) or name or addr
    return {"company": company, "role": find_role(subject, text) or find_role("", f"Application for {subject}"), "domains": domain(addr)}
