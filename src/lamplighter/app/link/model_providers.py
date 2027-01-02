"""The models of the providers you have an API key for, and one of them put in use.

The models are those of the lists this product comes with (`model_catalog.py`
and `other_providers.py`), those an account added by its address says it has,
and those you wrote into the settings yourself. A model is used by writing it
into the settings file and giving it its place in the routes, both in one act,
as `model.assign_from_app` does. A model the settings name already keeps its
entry as it is, with the numbers you may have given it.

Expected failures, and what each becomes:
- the models page changed since you read it, a draft that does not load, and
  a provider or a model that is not on the list: `changed_since_shown`;
- a provider the service holds no key for: `no_key`;
- a backup that is the main model already: `bad_request`;
- a model nobody has listed that could not do a small job: `failed_try`.
Any other failure of a store is a fault.
"""

import asyncio
import dataclasses
import functools
from collections.abc import Mapping, Sequence

from lamplighter.app.account_models import PLAN, AccountModels
from lamplighter.app.accounts import Account
from lamplighter.app.app_models import free_name
from lamplighter.app.chosen_routes import assigned_routes
from lamplighter.app.draft_in_use import version_now
from lamplighter.app.link.act_runner import (
    ActHandler,
    ActRow,
    Plan,
    Prepared,
    Unchanged,
)
from lamplighter.app.link.configs import version_stores
from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.model_entry import entry_edit, with_model
from lamplighter.app.link.models import (
    Asked,
    changed,
    entries_of,
    labels_now,
    models_plan,
    models_rev,
    named_plan,
    names_here,
    routes_of,
    use_line,
)
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.model_catalog import (
    CatalogModel,
    CatalogProvider,
    hosted_entry,
    model_catalog,
)
from lamplighter.app.model_settings import LABEL, ModelEntry
from lamplighter.app.other_providers import other_providers
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    ModelAssignFromProviderParams,
    ModelAssignFromProviderReturns,
    ModelOtherProvidersParams,
    ModelOtherProvidersReturns,
    ModelProvider,
    ModelProvidersParams,
    ModelProvidersReturns,
    OtherProvider,
    ProviderModel,
)

# Where OpenAI shows how much of your plan is used.
USAGE_PAGE = "https://chatgpt.com/settings/usage"


async def model_providers(
    context: LinkContext, params: ModelProvidersParams
) -> ModelProvidersReturns | Failure:
    """Give each provider, and what it offers when there is a key for it."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    rev = await models_rev(context)
    if isinstance(rev, Failure):
        return rev
    parts = context.own.get(ModelsParts)
    entries = entries_of(now.active)
    labels = labels_now(now)
    added = await _added(parts.accounts)
    keyless = {
        provider.name
        for provider in added
        if parts.accounts is not None and parts.accounts.is_keyless(provider.name)
    }
    return ModelProvidersReturns(
        providers=(
            *(
                _shown(provider, parts.has_key(provider.name), entries, labels)
                for provider in model_catalog()
            ),
            *(
                dataclasses.replace(
                    _shown(provider, parts.has_key(provider.name), entries, labels),
                    keyless=provider.name in keyless or None,
                )
                for provider in added
            ),
        ),
        rev=rev,
        at_pos=at_pos,
    )


async def model_other_providers(
    context: LinkContext, params: ModelOtherProvidersParams
) -> ModelOtherProvidersReturns | Failure:
    """Give every other provider you can add an account at, by its label."""
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    return ModelOtherProvidersReturns(
        providers=tuple(
            OtherProvider(
                name=provider.name,
                label=provider.label,
                address=provider.address,
                page=provider.page,
            )
            for provider in other_providers().values()
        ),
        at_pos=at_pos,
    )


async def _added(accounts: AccountModels | None) -> list[CatalogProvider]:
    """Give each account you added as a provider, with the models it offers."""
    if accounts is None:
        return []
    listed = accounts.accounts()
    models = await asyncio.gather(*[accounts.models(account) for account in listed])
    return [
        _provider(account, offered)
        for account, offered in zip(listed, models, strict=True)
    ]


def _provider(account: Account, models: tuple[CatalogModel, ...]) -> CatalogProvider:
    if account == PLAN:
        return CatalogProvider(account.name, account.label, None, USAGE_PAGE, models)
    known = other_providers().get(account.name)
    page = None if known is None else known.page
    return CatalogProvider(account.name, account.label, page, None, models)


async def _with_its_model(
    context: LinkContext, params: ModelAssignFromProviderParams, client: str
) -> ActHandler | Refusal | Failure:
    # An account may have to be asked for its models, and a model nobody has
    # listed is tried, so both are done before the lock.
    del client
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    entries = () if isinstance(now.draft, str) else entries_of(now.draft.record)
    if _entry_called(entries, params.provider, params.name) is not None:
        return functools.partial(_assign, None)
    accounts = context.own.get(ModelsParts).accounts
    added = [] if accounts is None else accounts.accounts()
    account = next((a for a in added if a.name == params.provider), None)
    if accounts is None or account is None:
        provider = next((p for p in model_catalog() if p.name == params.provider), None)
        return functools.partial(_assign, provider)
    provider = _provider(account, await accounts.models(account))
    model = provider.model(params.name)
    why = None if model is None else await accounts.tried(account, model)
    if why is not None:
        return refusal("failed_try", why)
    return functools.partial(_assign, provider)


async def _assign(
    provider: CatalogProvider | None,
    context: LinkContext,
    params: ModelAssignFromProviderParams,
    client: str,
) -> Plan | Unchanged | Refusal | Failure:
    """Plan writing the provider's model into the settings and its use."""
    del client
    now = await version_now(version_stores(context))
    if isinstance(now, Failure):
        return now
    if isinstance(now.draft, str):
        return changed(f"Your draft does not load, so nothing changed: {now.draft}")
    draft = now.draft
    entries = entries_of(draft.record)
    entry = _entry_called(entries, params.provider, params.name)
    if entry is not None:
        line = use_line(params.use, entry.name, draft.labels)
        there = ModelAssignFromProviderReturns(model=entry.name, at_pos=0)
        asked = Asked(params.rev, line, there)
        return named_plan(context, now, draft, params.use, entry.name, asked)
    model = None if provider is None else provider.model(params.name)
    if provider is None or model is None:
        return changed("That model is no longer offered.")
    if not context.own.get(ModelsParts).has_key(provider.name):
        return refusal("no_key", f"There is no API key for {provider.label}.")
    name = free_name(model.label, {entry.name for entry in entries})
    line = use_line(params.use, name, {name: model.label})
    result = ModelAssignFromProviderReturns(model=name, at_pos=0)
    asked = Asked(params.rev, line, result, as_offered=(name,))
    fields = hosted_entry(provider.name, model, name)
    chosen = assigned_routes(
        routes_of(draft.record), params.use, name, names_here(entries)
    )
    record = with_model(draft, fields)
    edit = entry_edit({**fields, LABEL: model.label})
    return models_plan(context, now, draft, record, chosen, edit, asked)


def _entry_called(
    entries: Sequence[ModelEntry], provider: str, model_id: str
) -> ModelEntry | None:
    return next((e for e in _entries_at(entries, provider) if _id(e) == model_id), None)


def _entries_at(entries: Sequence[ModelEntry], provider: str) -> list[ModelEntry]:
    return [entry for entry in entries if entry.profile.adapter == provider]


def _id(entry: ModelEntry) -> str:
    return entry.profile.model


def _shown(
    provider: CatalogProvider,
    has_key: bool | None,
    entries: Sequence[ModelEntry],
    labels: Mapping[str, str],
) -> ModelProvider:
    yours = _entries_at(entries, provider.name) if has_key else []
    offered = provider.models if has_key else ()
    named = {_id(entry): entry.name for entry in yours}
    # A model you wrote in yourself, which the list does not have, comes last.
    more = [entry for entry in yours if provider.model(_id(entry)) is None]
    return ModelProvider(
        name=provider.name,
        label=provider.label,
        key_page=provider.key_page,
        credit_page=provider.credit_page,
        key_set=has_key,
        models=(
            *(_offered(model, named.get(model.id)) for model in offered),
            *(_written(entry, labels) for entry in more),
        ),
    )


def _offered(model: CatalogModel, name: str | None) -> ProviderModel:
    prices = model.prices
    return ProviderModel(
        name=model.id,
        label=model.label,
        window=model.window,
        input_price=None if prices is None else prices.input_uncached,
        cached_price=None if prices is None else prices.cache_read,
        output_price=None if prices is None else prices.output,
        model=name,
    )


def _written(entry: ModelEntry, labels: Mapping[str, str]) -> ProviderModel:
    prices = entry.prices
    return ProviderModel(
        name=_id(entry),
        label=labels.get(entry.name, entry.name),
        window=entry.profile.window,
        input_price=None if prices is None else prices.input_uncached,
        cached_price=None if prices is None else prices.cache_read,
        output_price=None if prices is None else prices.output,
        model=entry.name,
    )


READS: Mapping[str, ReadHandler] = {
    "model.providers": model_providers,
    "model.other_providers": model_other_providers,
}

ACTS: Mapping[str, ActRow] = {
    "model.assign_from_provider": ActRow(handler=Prepared(_with_its_model)),
}
