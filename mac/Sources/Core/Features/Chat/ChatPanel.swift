// The chat's side panel: which one the route opens, and what it shows from
// the store and the reads it holds.

import LinkRecords

/// Which side panel a route opens beside its chat.
public enum ChatPanelPlace: Sendable, Equatable {
    /// The whole chat's details.
    case chat
    /// One answer's details.
    case details(RunId)
    /// One step of a run in full.
    case step(RunId, ItemId)
    /// The plan to undo a run, and the yes.
    case undo(RunId)
    /// Each change a run made, before and after.
    case changes(RunId)

    /// The panel of a route, when the route opens one.
    public init?(_ route: Route) {
        switch route {
        case .chatDetails: self = .chat
        case .runDetails(_, let run): self = .details(run)
        case .runStep(_, let run, let item): self = .step(run, item)
        case .undoPlan(_, let run): self = .undo(run)
        case .runChanges(_, let run): self = .changes(run)
        default: return nil
        }
    }

    /// The run the panel is about. Nil for the whole chat's.
    public var run: RunId? {
        switch self {
        case .chat: nil
        case .details(let run), .step(let run, _), .undo(let run), .changes(let run): run
        }
    }
}

/// The chat a route shows: the chat itself, or the chat beside one of its
/// panels.
public func chatSession(of route: Route) -> SessionId? {
    switch route {
    case .chat(let session), .chatAround(let session, _, _), .chatDetails(let session),
        .runDetails(let session, _),
        .runStep(let session, _, _), .undoPlan(let session, _), .runChanges(let session, _),
        .artifact(let session, _):
        session
    default: nil
    }
}

/// The artifact a route shows beside its chat, when it shows one.
public func artifactShown(by route: Route) -> ArtifactId? {
    if case .artifact(_, let artifact) = route { artifact } else { nil }
}

/// What a side panel shows.
public enum ChatPanel: Sendable, Equatable {
    /// What it needs is being read.
    case reading
    /// What it needs could not be read.
    case failed(ReadFailure)
    /// What the whole chat read from and took.
    case chat(ChatUse)
    /// One answer's details.
    case details(ChatDetails)
    /// One step in full.
    case step(ChatStepPanel)
    /// The undo's plan, which `ChatUndo` holds with its yes.
    case undo
    /// Each change the run made.
    case changes(ChatChangesPage)
}

/// The panel at its place, from the store and the loader's reads.
@MainActor public func chatPanel(
    _ place: ChatPanelPlace, session: SessionId, loader: ReadLoader
) -> ChatPanel {
    switch place {
    // The undo's plan and the ledger name their actions themselves, and
    // need no run.
    case .undo: return .undo
    case .chat: return chatUsePanel(session, loader: loader)
    case .changes(let run): return .changes(chatChangesPage(run: run, loader: loader))
    case .details(let run):
        return withRun(run, loader: loader) { run in
            detailsPanel(run, session: session, loader: loader)
        }
    case .step(let run, let item):
        return withRun(run, loader: loader) { run in
            stepPanel(run, item: item, session: session, loader: loader)
        }
    }
}

/// The panel of a run, once the run is in: the store's while the chat's
/// timeline holds it, which the stream keeps current, and otherwise
/// `run.get`'s answer.
@MainActor private func withRun(
    _ id: RunId, loader: ReadLoader, panel: (Run) -> ChatPanel
) -> ChatPanel {
    let runRead = loader.state(Calls.runGet, RunGetParams(run: id))
    guard let run = loader.store.runs[id] ?? runRead.loaded?.run else {
        if case .failed(let failure) = runRead { return .failed(failure) }
        return .reading
    }
    return panel(run)
}

@MainActor private func chatUsePanel(_ session: SessionId, loader: ReadLoader) -> ChatPanel {
    let models = loader.state(Calls.modelList, ModelListParams()).loaded?.models
    switch loader.state(Calls.usageChat, UsageChatParams(session: session)) {
    case .notAsked, .loading: return .reading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer): return .chat(chatUse(answer, models: models))
    }
}

/// What one answer read from and took. Nil when the service does not count it.
@MainActor private func answerUse(_ run: Run, loader: ReadLoader) -> ChatUsePart? {
    guard loader.store.facts?.offers("usage") == true else { return nil }
    let models = loader.state(Calls.modelList, ModelListParams()).loaded?.models
    switch loader.state(Calls.usageAnswer, UsageAnswerParams(run: run.id)) {
    case .notAsked, .loading: return .reading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        return .shown(chatUse(answer, thinking: run.thinking, models: models))
    }
}

@MainActor private func detailsPanel(_ run: Run, session: SessionId, loader: ReadLoader)
    -> ChatPanel
{
    let store = loader.store
    let input = ChatDetailsInput(
        items: store.timelines[session]?.items ?? [],
        ledger: store.facts?.offers("run_record") == true
            ? loader.state(Calls.runChanges, RunChangesParams(run: run.id)) : nil,
        use: answerUse(run, loader: loader),
        tracePort: tracePort(loader))
    return .details(chatDetails(run, input: input))
}

/// Phoenix's port, or nil when the service keeps no traces to open.
@MainActor public func tracePort(_ loader: ReadLoader) -> Int? {
    guard loader.store.facts?.offers("developer") == true else { return nil }
    return loader.state(Calls.settingsGet, SettingsGetParams()).loaded?.settings.tracePort
}

@MainActor private func stepPanel(
    _ run: Run, item: ItemId, session: SessionId, loader: ReadLoader
) -> ChatPanel {
    switch loader.state(Calls.runStep, RunStepParams(session: session, step: item)) {
    case .notAsked, .loading: return .reading
    case .failed(let failure): return .failed(failure)
    case .loaded(let answer):
        let items = loader.store.timelines[session]?.items ?? []
        let steps = items.compactMap { item -> StepItem? in
            guard case .step(let step) = item, step.run == run.id else { return nil }
            return step
        }
        let input = ChatStepInput(
            steps: steps, modelCalls: run.totals?.steps, zone: loader.ownerZone)
        return .step(chatStepPanel(answer, input: input))
    }
}

extension ReadState {
    /// The answer, once it is in.
    fileprivate var loaded: Answer? {
        guard case .loaded(let answer) = self else { return nil }
        return answer
    }
}

extension Navigation {
    /// Opens a panel beside the chat in place of the panel open now, so
    /// moving from step to step leaves one page to go back from.
    public func openChatPanel(_ route: Route) {
        dropChatPanels()
        open(route)
    }

    /// Closes the chat's panel and shows the chat. A panel opened from
    /// another page, such as a run on the board, leaves its chat in its
    /// place, so "Back" still leads to that page.
    public func closeChatPanel(of session: SessionId) {
        dropChatPanels()
        if chatSession(of: current) != session { open(.chat(session)) }
    }

    private func dropChatPanels() {
        while ChatPanelPlace(current) != nil || artifactShown(by: current) != nil, canGoBack {
            back()
        }
    }
}

/// The whole of a step's cut result, read through `record.blob`. Nil when
/// it cannot be read, and the panel keeps its start.
@MainActor public func chatWholeText(_ cut: MarkedText, client: LinkClient) async -> MarkedText? {
    await readWhole(cut, client: client)
}
