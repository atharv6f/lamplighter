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

/// A model on this Mac that does not answer while chats or jobs would use it.
public struct ModelDown: Sendable, Equatable {
    /// Since when it has not answered.
    public let since: Time
    /// What that means for the work.
    public let work: WorkWithoutIt
    /// What runs it, when that is an app of the owner's. Nil for the model
    /// Lamplighter runs itself, the only one it can start again.
    public let ownersApp: ModelApp?

    /// The facts.
    public init(since: Time, work: WorkWithoutIt, ownersApp: ModelApp? = nil) {
        self.since = since
        self.work = work
        self.ownersApp = ownersApp
    }
}

/// What becomes of the work while a model does not answer.
public enum WorkWithoutIt: Sendable, Equatable {
    /// No other model may do it, so nothing runs until the model is back.
    case stops
    /// Private chats and private jobs run on a second model on this Mac.
    /// The rest stops.
    case onlyPrivateRuns
    /// Private chats and private jobs wait. The rest runs on another model.
    case privateWaits(restOn: OtherModel)
    /// Another model does what the main model would.
    case goesTo(OtherModel)
}

/// The model that works while another does not answer.
public enum OtherModel: Sendable, Equatable {
    /// The paid one.
    case paid
    /// A second one on this Mac.
    case onThisMac
}

extension ReadLoader {
    /// The model on this Mac that chats or jobs miss now, from the models the
    /// base read holds. Nil while the ones they start on answer, and until
    /// the read is in. A backup that is away holds nothing up, so it is not
    /// given: the status page lists it. Nor is the model the owner chose for
    /// one chat or one job, whose own page says what it meets.
    public var modelDown: ModelDown? {
        guard case .loaded(let answer) = state(Calls.modelList, ModelListParams()) else {
            return nil
        }
        // While all work is kept on this Mac, it runs as private work does.
        let keptHere = store.status?.keepHere == true
        let startsOn = keptHere ? answer.private : answer.main
        let missed = answer.away(startsOn)
        let missedByPrivate = answer.away(answer.private)
        guard let working = answer.listed(keptHere ? answer.privateNow : answer.answersNow) else {
            return answer.privateNow == nil
                ? (missed ?? missedByPrivate)?.down(.stops) : missed?.down(.onlyPrivateRuns)
        }
        let other: OtherModel = working.onThisMac ? .onThisMac : .paid
        if answer.privateNow == nil, let missedByPrivate {
            return missedByPrivate.down(.privateWaits(restOn: other))
        }
        return working.name == startsOn ? nil : missed?.down(.goesTo(other))
    }
}

/// A model on this Mac that has not answered for a while, and since when.
private struct AwayModel {
    let model: Model
    let since: Time

    func down(_ work: WorkWithoutIt) -> ModelDown {
        ModelDown(
            since: since, work: work, ownersApp: model.app == .lamplighter ? nil : model.app)
    }
}

extension Model {
    /// Whether it is on this Mac and has not answered for a while.
    var isAway: Bool { onThisMac && up == false && downSince != nil }
}

extension ModelListReturns {
    func listed(_ name: String?) -> Model? {
        models.first { $0.name == name }
    }

    /// The model of that name, when it is on this Mac and does not answer.
    fileprivate func away(_ name: String?) -> AwayModel? {
        guard let model = listed(name), model.isAway, let since = model.downSince else {
            return nil
        }
        return AwayModel(model: model, since: since)
    }
}
