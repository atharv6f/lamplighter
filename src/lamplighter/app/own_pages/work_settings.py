"""Which model answers, and what each kind of work may do without asking you.

Both are written into your settings file, and putting them in use puts in use all
that the file holds. So where it holds something else that waits, a chat changes
nothing and you do it on the page, which shows you all of it.
"""

from collections.abc import Mapping, Sequence
from functools import partial

from lamplighter.app.config_parts import parts_between
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.session_now import session_now
from lamplighter.app.own_pages.page import NO_REQUEST_YET, Asking, Change
from lamplighter.app.own_pages.setting import ANY, NONE, Setting, cant_be, one_of
from lamplighter.ports import Failure, PageChange, PageStep, PageYes
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    Decision,
    Model,
    ModelAssignParams,
    ModelListParams,
    ModelListReturns,
    ModelUse,
    PermissionKind,
    PermissionSetParams,
    RuleListParams,
    RuleListReturns,
    Session,
    SessionSetModelParams,
)

SET_CHAT_MODEL = "set_chat_model"
OTHER_CHANGES_WAIT = (
    "The person's settings file holds other changes that are not in use yet, and this"
    " would put them in use too. Nothing was changed. They can do it on the page"
    " {page}, which shows them all."
)
NO_CHAT = "This chat can't have a model of its own."
_MAIN = "the main model"
_A_MODEL = "a model from the list of models, by its name"
_MIXED = "mixed"
# What is so with a model for each use of it, and with none.
_MAIN_LINES = {ANY: "New chats use {to}.", NONE: "No main model is set."}
_BACKUP_LINES = {
    ANY: "When the main model can't finish, work goes to {to}.",
    NONE: "No model takes over when the main one can't finish.",
}
_CHAT_LINES = {
    ANY: "From your next message, this chat uses {to}.",
    _MAIN: "From your next message, this chat uses the main model.",
}
_DECISIONS: Mapping[str, Decision] = {"allow": "allow", "ask": "ask", "never": "deny"}
_KINDS: Mapping[PermissionKind, tuple[str, str]] = {
    "read_files": (
        "reading files in the folders the person opened",
        "read files in the folders you opened",
    ),
    "change_files": (
        "changing files in the folders the person opened",
        "change files in the folders you opened",
    ),
    "read_websites": ("reading websites", "read websites"),
    "save_drafts": (
        "saving drafts and private events",
        "save drafts and private events",
    ),
    "run_commands": ("running commands", "run commands"),
}


async def _models(asking: Asking) -> ModelListReturns | Refusal | Failure:
    return await asking.acts.read("model.list", ModelListParams(), ModelListReturns)


def model_lines(models: Sequence[Model]) -> str:
    """Give the models there are, each with where it runs, for a look at Settings."""
    return "\n".join(f"- {_shown(each)}: {_where(each)}" for each in models)


async def models_there(asking: Asking) -> tuple[Model, ...] | Refusal | Failure:
    """Give every model the settings name."""
    found = await _models(asking)
    return found.models if isinstance(found, ModelListReturns) else found


async def _model_now(use: ModelUse, asking: Asking) -> str | Refusal | Failure:
    found = await _models(asking)
    if not isinstance(found, ModelListReturns):
        return found
    return _named(found, found.main if use == "main" else found.backup)


async def _model_change(
    use: ModelUse, asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    found = await _models(asking)
    if not isinstance(found, ModelListReturns):
        return found
    none = use == "backup" and (to or "").strip().casefold() == NONE
    model = None if none else _meant(to, found.models)
    if model is None and not none:
        return cant_be(name, to, _can_be(found.models, use == "backup"))
    waits = await _others_wait(asking, "models")
    if waits is not None:
        return waits
    was = found.main if use == "main" else found.backup
    made = None if model is None else model.name
    line = _use_line(use, found, made)
    if use == "main" and made is not None and made == found.backup:
        # One model is never both, so the act takes it out of the other place.
        line = f"{line} There is no backup model now."
    return Change(
        call="model.assign",
        params=ModelAssignParams(
            use=use, model=made, rev=found.rev, request_id=NO_REQUEST_YET
        ),
        shown=PageChange(line=line, page="models", was=_use_line(use, found, was)),
        # The name in the settings, which no new name in the app moves.
        step=PageStep("set", name, made or NONE),
        now=was or NONE,
        made=made or NONE,
        back=None
        if was is None and use == "main"
        else PageStep("set", name, was or NONE),
        asks_after_outside=True,
    )


async def _chat_model_now(asking: Asking) -> str | Refusal | Failure:
    found = await _models(asking)
    if not isinstance(found, ModelListReturns):
        return found
    session = await _chat(asking, asking.chat)
    if not isinstance(session, Session):
        return session
    return _MAIN if session.model is None else _named(found, session.model)


async def _chat_model_change(
    asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    # The chat's id is in the step, since an undo is asked for outside every chat.
    del name
    return await set_chat_model(asking, asking.chat, to)


async def set_chat_model(
    asking: Asking, what: str, to: str | None
) -> Change | str | Refusal | Failure:
    """Give the chat `what` a model of its own, or your main one again."""
    found = await _models(asking)
    if not isinstance(found, ModelListReturns):
        return found
    session = await _chat(asking, what)
    if not isinstance(session, Session):
        return session
    follows = to is None or to.strip().casefold() in (_MAIN, "main model", "main")
    model = None if follows else _meant(to, found.models)
    if model is None and not follows:
        return cant_be(
            "this_chat_model", to, f"{_can_be(found.models, False)}, {_MAIN}"
        )
    made = None if model is None else model.name
    params = SessionSetModelParams(
        session=session.id, model=made, request_id=NO_REQUEST_YET
    )
    goes_out = await _goes_out(asking, params)
    if isinstance(goes_out, Failure):
        return goes_out
    if goes_out:
        params = SessionSetModelParams(
            session=session.id, model=made, send_out=True, request_id=NO_REQUEST_YET
        )
    takes: PageYes = "press" if goes_out else "none"
    line = _chat_line(found, made)
    if goes_out:
        line = f"{line} All of this chat goes to it."
    return Change(
        call="session.set_model",
        params=params,
        shown=PageChange(
            line=line, page="chat", was=_chat_line(found, session.model), id=session.id
        ),
        step=PageStep(SET_CHAT_MODEL, session.id, made),
        now=session.model or "",
        made=made or "",
        back=PageStep(SET_CHAT_MODEL, session.id, session.model),
        asks_after_outside=True,
        takes=takes,
    )


async def _goes_out(asking: Asking, params: SessionSetModelParams) -> bool | Failure:
    # A chat kept on this Mac goes whole to a model elsewhere, so that takes a yes.
    looked = await asking.acts.look("session.set_model", params)
    if isinstance(looked, Refusal):
        return looked.reason == "goes_out"
    return looked if isinstance(looked, Failure) else False


async def _chat(asking: Asking, chat: str) -> Session | Refusal | Failure:
    context = asking.acts.context
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, chat, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        raise ValueError("a chat's own run is of a chat that is there")
    return found.session


async def _kind_now(kind: PermissionKind, asking: Asking) -> str | Refusal | Failure:
    found = await asking.acts.read("rule.list", RuleListParams(), RuleListReturns)
    if not isinstance(found, RuleListReturns):
        return found
    return _decided(kind, found)


async def _kind_change(
    kind: PermissionKind, asking: Asking, name: str, to: str | None
) -> Change | str | Refusal | Failure:
    made = one_of(to, _DECISIONS)
    if made is None:
        return cant_be(name, to, ", ".join(_DECISIONS))
    found = await asking.acts.read("rule.list", RuleListParams(), RuleListReturns)
    if not isinstance(found, RuleListReturns):
        return found
    waits = await _others_wait(asking, "permissions")
    if waits is not None:
        return waits
    now = _decided(kind, found)
    mixed = now == _MIXED
    return Change(
        call="permission.set",
        params=PermissionSetParams(
            kind=kind,
            decision=_DECISIONS[made],
            draft_hash=found.draft_hash,
            request_id=NO_REQUEST_YET,
        ),
        shown=PageChange(
            line=_kind_lines(kind)[made],
            page="permissions",
            was=None if mixed else _kind_lines(kind)[now],
        ),
        step=PageStep("set", name, made),
        now=now,
        made=made,
        # Rules that differ for parts of a kind are no one value to go back to.
        back=None if mixed else PageStep("set", name, now),
        asks_after_outside=True,
    )


async def _others_wait(asking: Asking, page: str) -> str | Failure | None:
    now = await version_now(version_stores(asking.acts.context))
    if isinstance(now, Failure):
        return now
    # A file that does not load is told by the act itself.
    if isinstance(now.draft, str) or not parts_between(now.active, now.draft.record):
        return None
    return OTHER_CHANGES_WAIT.format(page=page)


def _decided(kind: PermissionKind, found: RuleListReturns) -> str:
    decision = next(each.decision for each in found.permissions if each.kind == kind)
    words = {decided: word for word, decided in _DECISIONS.items()}
    return _MIXED if decision is None else words[decision]


def _kind_lines(kind: PermissionKind) -> Mapping[str, str]:
    does = _KINDS[kind][1]
    return {
        "allow": f"Lamplighter may {does} without asking you.",
        "ask": f"Lamplighter asks you before it may {does}.",
        "never": f"Lamplighter may never {does}.",
    }


def _shown(model: Model) -> str:
    return model.shown_as or model.label or model.name


def _where(model: Model) -> str:
    if model.on_this_mac:
        return "on this Mac" if model.here is not False else "not downloaded"
    return "paid" if model.key_set else "paid, with no key yet"


def _named(found: ModelListReturns, name: str | None) -> str:
    model = next((each for each in found.models if each.name == name), None)
    return (name or NONE) if model is None else _shown(model)


def _meant(to: str | None, models: Sequence[Model]) -> Model | None:
    said = (to or "").strip().casefold()
    for names in (
        {each.name.casefold(): each for each in models},
        {_shown(each).casefold(): each for each in models},
        {(each.label or each.name).casefold(): each for each in models},
    ):
        if said in names:
            return names[said]
    return None


def _can_be(models: Sequence[Model], or_none: bool) -> str:
    names = [_shown(each) for each in models]
    return ", ".join([*names, NONE] if or_none else names)


def _with_place(found: ModelListReturns, name: str) -> str:
    model = next((each for each in found.models if each.name == name), None)
    here = model is not None and model.on_this_mac
    return f"{_named(found, name)}, on this Mac" if here else _named(found, name)


def _use_line(use: ModelUse, found: ModelListReturns, name: str | None) -> str:
    lines = _MAIN_LINES if use == "main" else _BACKUP_LINES
    if name is None:
        return lines[NONE]
    return lines[ANY].format(to=_with_place(found, name))


def _chat_line(found: ModelListReturns, name: str | None) -> str:
    if name is None:
        return _CHAT_LINES[_MAIN]
    return _CHAT_LINES[ANY].format(to=_with_place(found, name))


WORK_SETTINGS: Mapping[str, Setting] = {
    "this_chat_model": Setting(
        "models",
        "answers this chat only",
        f"{_A_MODEL}, or {_MAIN}",
        _chat_model_now,
        _chat_model_change,
        _CHAT_LINES,
    ),
    "main_model": Setting(
        "models",
        "answers new chats and jobs",
        _A_MODEL,
        partial(_model_now, "main"),
        partial(_model_change, "main"),
        {ANY: _MAIN_LINES[ANY]},
    ),
    "backup_model": Setting(
        "models",
        "takes over when the main model can't finish",
        f"{_A_MODEL}, or none",
        partial(_model_now, "backup"),
        partial(_model_change, "backup"),
        _BACKUP_LINES,
    ),
    **{
        kind: Setting(
            "permissions",
            words[0],
            ", ".join(_DECISIONS),
            partial(_kind_now, kind),
            partial(_kind_change, kind),
            _kind_lines(kind),
        )
        for kind, words in _KINDS.items()
    },
}
