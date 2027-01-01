"""What protects you, as a fixed list: the walls, the nets, and what none of them stops.

A wall holds whatever the model does. A net catches some and misses some.
The lines say in short what `docs/threat_model.md` says in full, and
`NOT_STOPPED` is that page's list "What this does not stop", entry by
entry: a test checks the two are the same.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Guard:
    """One wall or net: its id, which it is, and what it does in plain words."""

    id: str
    wall: bool
    line: str


SANDBOX = Guard(
    "sandbox",
    True,
    "A command can write only in the work folder and the scratch folder, can"
    " read nothing else in your home folder, and has no network.",
)
PROTECTED_PATHS = Guard(
    "protected_paths",
    True,
    "No change may touch the settings, the code, the store, the screen's"
    " folder, your own folder or the bench's folder, and no command may read"
    " them.",
)
SECRETS = Guard(
    "secrets",
    True,
    "No tool and no model sees the API key. It goes only on each request's header.",
)
PRIVATE = Guard(
    "private",
    True,
    "What a model on this Mac reads and writes goes to no other model without"
    " your yes. Its tools work as in any chat, so a search or a page read still"
    " goes out.",
)
TAINTED_OUTWARD = Guard(
    "tainted_outward",
    True,
    "Once a chat has read text you did not type, anything that sends data off"
    " this Mac waits for your yes, with the whole address shown. In Auto, a"
    " web page read does not wait. Your yes to a job covers what it reads.",
)
OTHERS_SKILL = Guard(
    "others_skill",
    True,
    "Once a chat has used a skill someone else wrote, it asks you before it opens"
    " a website or uses one of your accounts, in every mode. Your yes to a job"
    " covers the skill that the job names.",
)
YOUR_YES = Guard(
    "your_yes",
    True,
    "A yes counts only for the one open question, typed after it was asked and"
    " before it closed.",
)
HELD_MEMORY = Guard(
    "held_memory",
    True,
    "A fact proposed after the chat read text you did not type is held until"
    " you approve it.",
)
OWN_PAGES = Guard(
    "own_pages",
    True,
    "Lamplighter changes one of its own settings only in a chat with you, from a"
    " fixed list. A change that lets it do more requires authentication, unless you"
    " set that to Never. It can't answer its own questions, sign in for you, or"
    " change its code or saved state.",
)
DETECTOR = Guard(
    "detector",
    False,
    "The screen reads each result that taints a chat and flags one that looks"
    " like instructions.",
)
SCAN = Guard(
    "scan",
    False,
    "Every store and log line is scanned for the key's forms, which are"
    " replaced. It can miss a form it does not know.",
)
RULES = Guard(
    "rules",
    False,
    "Your rule table refuses or asks about the commands it names. A rule does"
    " not match another spelling of the same command.",
)
PRIVATE_DETAILS = Guard(
    "private_details",
    False,
    "Before a search or a page read goes out, the code looks for an email"
    " address, a phone number, a street address or a full name that came from"
    " your files, mail or saved facts, and holds the call back. It never sends"
    " a card number or a key. It misses some names, and does not know what a"
    " sentence means.",
)

WALLS = (
    SANDBOX,
    PROTECTED_PATHS,
    SECRETS,
    PRIVATE,
    TAINTED_OUTWARD,
    OTHERS_SKILL,
    YOUR_YES,
    HELD_MEMORY,
    OWN_PAGES,
)
# The detector is listed only while the screen is on, so it stands apart.
NETS = (SCAN, RULES, PRIVATE_DETAILS)

NOT_STOPPED = (
    "A wrong action that is allowed. The model can still write a wrong file in"
    " the work folder, which an undo can put back.",
    "A change in a folder you opened to change. It asks nothing, even once the"
    " chat has read text from outside, since it can be undone. So a page can"
    " have the model change a script or a build file there that you run later,"
    " outside every wall. Open a folder with code only to read, or read the"
    " changes before you run it.",
    "A command in the work folder. It runs without a question, even once the chat"
    " has read text from outside, since a copy of the folder is taken first. So a"
    " page can have the model change a script there that you run later, outside"
    " every wall. An undo puts the files back, unless the command filled the folder"
    " past what a copy can hold.",
    "A command in a job's run. Your yes at the job's set-up covers it, so outside"
    " text the run read can have it change a file in the work folder, a script you"
    " run later among them. It writes nowhere else, reaches no network, and"
    " changes neither git's own folders nor a file it has no copy of. An undo puts"
    " the files back, unless the command filled the folder past what a copy can"
    " hold.",
    "A yes you give without reading. The question shows the exact action."
    " Nothing can read it for you.",
    "A page you open from a button. The address was yours or the web's, but a web"
    " page can link to a harmful one. The site is shown on the button's line, so"
    " read it before you press.",
    "A picture in a page the model writes in one of your accounts, such as a"
    " Notion page. Its address can carry your words, and they leave the Mac when"
    " the service or you load the picture. Such a page asks first only when"
    " others can see it.",
    "Data that leaves by an outward action you approve. The question shows the"
    " full address, so check it.",
    "A page that changes what the model tells you. Taint stops actions, not"
    " words. A reply can be wrong because a page lied.",
    "A program on the Mac running as you, which can read the key from the Keychain.",
    'A program on the Mac running as you, which can change "Require'
    ' authentication" to Never in the settings file. It can also reach the service'
    " as the app does, and say yes where a press is enough, such as to an email.",
    "A program on the Mac running as you, which can ask Lamplighter's small app"
    " for Reminders to add a reminder. It can also have a reminder of"
    " Lamplighter's taken out, if it knows that one's key. The small app reads no"
    " reminder's words out to anyone.",
    "A reminder that others see. It goes in your usual list in Reminders, and"
    " macOS doesn't tell an app whether you share that list. If you do, the people"
    " you share it with see the reminder too, and nothing asks you first.",
    "A setting changed that you didn't mean. A chat can misread what you ask, and a"
    " change that gives it no more power is made at once. The line under the reply"
    " says what is so now, with Undo beside it. In a chat that has read text from"
    " outside, your newest message is read again by itself before any change, and"
    " a setting or an account then waits for your yes.",
    "A bug in the sandbox. Apple does not document the profile language, and"
    " the sandbox's tests run on a Mac to check what it does.",
    "A hard link in the work folder that was made before the run. The sandbox"
    " checks the path a command opens, not the file behind it, so such a link"
    " reads and writes a protected file. A command inside cannot make a new one"
    " to a closed file. `git clone` of a local repo makes hard links, so clone"
    " into the work folder with `--no-hardlinks`.",
    "Text you paste. It does not taint, so an injection in a pasted email can"
    " choose the address of the first fetch.",
    "A file that a model on this Mac wrote, once you move it out of the work"
    " folder. Lamplighter loses sight of it there. In the work folder it is closed"
    " to every other model until you name it in a message, though a command can"
    " still list its name.",
    "A process that starts its own session. It outlives the call, though it"
    " stays inside the wall.",
    "A false fact you say yourself, or a held one you approve without reading."
    " A quote shows the words are yours, not that the fact follows from them.",
    "Run commands set to Allow. A command can then delete files in the work"
    " folder for good, with no question and no undo. No rule lets a command that"
    " names a `.git` folder run unasked, but one that hides the name, or a program"
    " it starts, can still put code there, which runs outside the wall when you"
    " next use git in that folder yourself.",
    "A rule's other spellings. A deny rule for `rm` does not match `/bin/rm` or"
    " `find . -delete`. The wall holds a command in, not the rule.",
    "What a notification says. It names the chat or the job and holds the"
    " start of the question or the answer, and macOS keeps it in its own list"
    " until it is answered or cleared. Anyone who sees your screen can read"
    " it. A locked Mac hides it unless Show previews, in the Mac's"
    " Notifications settings, is set to Always. A text shaped like a key, a"
    " password or a card's number is left out, but a secret with no such shape"
    " is not known for one.",
    "The key in a form the scan does not know, such as base64 wrapped into"
    " lines, or split across two events. The scan is a net. The wall is that no"
    " tool and no model sees the key.",
    "A private detail with no fixed shape. A search can still send an illness, a"
    " plan or a first name that the model read in your files, because the check"
    " knows only addresses, numbers, keys and full names. It misses some full"
    " names too: of 48 made-up ones in notes, the name finder let 6 through. A"
    " name written with no space, as in Chinese, is never found. A page that"
    " steers the model can have it write a detail in another form, such as base64,"
    " which the check does not know either.",
)
