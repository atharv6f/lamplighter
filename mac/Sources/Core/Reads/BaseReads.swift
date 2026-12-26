// The reads the shell draws on every page, sent as soon as a source links,
// with no screen asking.

import LinkRecords

extension ReadLoader {
    /// Opens the base reads, each only when the service lists its
    /// capability, and holds them while the source is linked: the chats
    /// page by page, the folders, what needs the owner, the work going on,
    /// the owner's settings for the zone, the models, and, on the main source
    /// only, the enrolled keys. The collections among them read again
    /// whenever their told mark moves.
    ///
    /// A source with no stream reads the status first, and counts as caught
    /// up once the base reads are in: nothing else would ever tell it so.
    public func openBaseReads(signsWithTheKey: Bool) async {
        let streams = offers(Calls.watchOpen.row)
        if !streams {
            await openIfOffered(Calls.statusGet, StatusGetParams())
        }
        await withTaskGroup(of: Void.self) { group in
            group.addTask { await self.readEverySession() }
            group.addTask { await self.openIfOffered(Calls.folderList, FolderListParams()) }
            group.addTask { await self.openIfOffered(Calls.attentionList, AttentionListParams()) }
            group.addTask { await self.openIfOffered(Calls.operationList, OperationListParams()) }
            group.addTask { await self.openIfOffered(Calls.settingsGet, SettingsGetParams()) }
            group.addTask { await self.openIfOffered(Calls.modelList, ModelListParams()) }
            if signsWithTheKey {
                group.addTask { await self.openIfOffered(Calls.keyList, KeyListParams()) }
            }
        }
        if !streams {
            store.caughtUp = true
        }
    }

    private func offers(_ call: CallRow) -> Bool {
        store.facts?.offers(call.capability) == true
    }

    private func openIfOffered<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params)
        async
    {
        guard offers(call.row) else { return }
        await open(call, params)
    }

    /// The side menu lists every chat, so the sessions are read to the end.
    private func readEverySession() async {
        guard offers(Calls.sessionList.row) else { return }
        let all = SessionListParams()
        await openList(Calls.sessionList, all)
        while case .loaded(let held) = list(Calls.sessionList, all), held.more == .ready {
            await readMore(Calls.sessionList, all)
        }
    }
}

extension ReadLoader {
    /// The zone every time is drawn in: the owner's, from the settings the
    /// base read holds. Until it is in, or when it is null or a name this
    /// Mac does not know, times are drawn in this Mac's zone.
    public var ownerZone: DrawingZone {
        var owners: String?
        if case .loaded(let answer) = state(Calls.settingsGet, SettingsGetParams()) {
            owners = answer.settings.zone
        }
        return DrawingZone(ownerZone: owners, orThisMacs: clock.zone())
    }
}

extension ReadLoader {
    /// Whether only the model on this Mac does the work, from the models
    /// the base read holds. False until it is in.
    public var onlyThisMac: Bool {
        guard case .loaded(let answer) = state(Calls.modelList, ModelListParams()) else {
            return false
        }
        return answer.choice == .thisMacOnly
    }
}

/// The model on this Mac while it does not answer.
public struct ModelDown: Sendable, Equatable {
    /// Since when it has not answered.
    public let since: Time
    /// Whether it is the only model that works, so nothing runs until it is
    /// back.
    public let onlyModel: Bool
    /// What runs it, when that is an app of the owner's. Nil for the model
    /// Lamplighter runs itself, the only one it can start again.
    public let ownersApp: ModelApp?

    /// The facts.
    public init(since: Time, onlyModel: Bool, ownersApp: ModelApp? = nil) {
        self.since = since
        self.onlyModel = onlyModel
        self.ownersApp = ownersApp
    }
}

extension ReadLoader {
    /// The model on this Mac while it does not answer, from the models the
    /// base read holds. Nil while it answers, when there is none on this Mac,
    /// and until the read is in.
    public var modelDown: ModelDown? {
        guard case .loaded(let answer) = state(Calls.modelList, ModelListParams()),
            let down = answer.models.first(where: { $0.onThisMac && $0.up == false }),
            let since = down.downSince
        else { return nil }
        return ModelDown(
            since: since, onlyModel: answer.choice == .thisMacOnly,
            ownersApp: down.app == .lamplighter ? nil : down.app)
    }
}
