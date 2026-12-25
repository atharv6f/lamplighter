// The page of versions: each version's row and what stands at its right,
// the one going back puts in use, the owner's draft, and what differs
// between the two compared.

import LinkRecords
import Testing
import Words

@testable import Core

private func config(
    _ id: String, inUse: Bool = false, since: String? = nil, by: String? = nil,
    candidate: Bool = false, outOfUse: Bool = false
) -> StoredConfig {
    StoredConfig(
        id: ConfigId(rawValue: id), inUse: inUse, since: since.map { Time(skillsAt($0)) },
        putInUseBy: by.map { WhoApproved(by: $0) }, candidate: candidate, notMeasured: false,
        outOfUse: outOfUse)
}

/// Newest use first: one on trial, the one in use, one gone back from, and
/// the one before.
private let configs = [
    config("cfg-trial", candidate: true),
    config("cfg-now", inUse: true, since: "2026-11-23T09:00:00Z", by: "you", candidate: true),
    config("cfg-gone", since: "2026-11-10T09:00:00Z", candidate: true, outOfUse: true),
    // An earlier change that was promoted.
    config("cfg-before", since: "2026-11-01T09:00:00Z", candidate: true),
]

/// The loop as `improvement.get` answers it, naming the way back.
private func loop(goBackTo: String?) -> ImprovementGetReturns {
    ImprovementGetReturns(
        active: ConfigId(rawValue: "cfg-now"), goBackTo: goBackTo.map { ConfigId(rawValue: $0) },
        limits: LoopLimits(
            monthCost: 20_000_000, monthSpent: 0, heldOutUses: 4, heldOutUsed: 0,
            onlyIdleOnPower: false),
        wait: WaitRule(on: false, afterPromotions: 10, hours: 48, streak: 3), moves: [],
        rev: Rev(rawValue: "i"), atPos: 2)
}

private func shown(
    _ list: ConfigListReturns, goBackTo: String? = "cfg-before",
    pair: (from: String, to: String)? = nil,
    diff: @escaping (String, String) -> ReadState<ConfigDiffReturns> = { _, _ in .loading }
) throws -> ConfigsShown {
    let state = configsState(
        .loaded(list), improvement: .loaded(loop(goBackTo: goBackTo)), pair: pair, diff: diff,
        zone: skillsLondon)
    guard case .shown(let shown) = state.page else {
        Issue.record("the page is not shown: \(state)")
        throw CancellationError()
    }
    return shown
}

@Test func goingBackIsOfferedOnTheVersionTheServiceNamesOnly() throws {
    // Two earlier versions: the service names the older one.
    let earlier = [
        config("cfg-now", inUse: true, since: "2026-11-23T09:00:00Z"),
        config("cfg-mid", since: "2026-11-10T09:00:00Z"),
        config("cfg-before", since: "2026-11-01T09:00:00Z"),
    ]
    let list = ConfigListReturns(configs: earlier, draftDiffers: false, atPos: 2)
    let named = try shown(list, goBackTo: "cfg-before")
    #expect(named.rows.map(\.control) == [.inUse, .none, .goBack])
    let none = try shown(list, goBackTo: nil)
    #expect(none.rows.map(\.control) == [.inUse, .none, .none])
}

@Test func thePageWaitsForTheLoopAndShowsItsFailure() {
    let list = ReadState<ConfigListReturns>.loaded(
        ConfigListReturns(configs: configs, draftDiffers: false, atPos: 2))
    let waiting = configsState(
        list, improvement: .loading, pair: nil, diff: { _, _ in .loading }, zone: skillsLondon)
    #expect(waiting.page == .loading)
    let failed = configsState(
        list, improvement: .failed(.notReadable), pair: nil, diff: { _, _ in .loading },
        zone: skillsLondon)
    #expect(failed.page == .failed(.notReadable))
}

@Test func eachRowSaysWhereItStandsAndWhatStandsAtItsRight() throws {
    let page = try shown(ConfigListReturns(configs: configs, draftDiffers: false, atPos: 2))
    #expect(page.rows.map(\.control) == [.look, .inUse, .none, .goBack])
    // With the time: versions put in use on one evening must differ.
    #expect(page.rows[1].detail == "In use since November 23 at 9:00 AM. Promoted by you.")
    #expect(page.rows[3].detail == "Last put in use on November 1 at 9:00 AM.")
    #expect(page.draft == nil)
}

@Test func theFirstPairIsTheWayBackAgainstTheVersionInUse() throws {
    var asked: [String] = []
    let page = try shown(
        ConfigListReturns(
            configs: configs, draftDiffers: true, draftHash: Hash(rawValue: "h1"), atPos: 2),
        diff: { from, to in
            asked = [from, to]
            return .loaded(
                ConfigDiffReturns(
                    parts: [
                        ConfigPart(
                            surface: .skill, target: "invoice-names",
                            before: modelText("Keep.\nOld."), after: modelText("Keep.\nNew."),
                            loosens: true)
                    ], atPos: 2))
        })
    #expect(asked == ["cfg-before", "cfg-now"])
    #expect(page.compare?.choices == ["cfg-trial", "cfg-now", "cfg-gone", "cfg-before", "draft"])
    #expect(page.draft == ConfigsDraft(problem: nil, hash: Hash(rawValue: "h1")))
    guard case .shown(let parts) = page.compare?.parts else {
        Issue.record("the parts are not shown")
        return
    }
    // Only the lines that differ.
    #expect(parts[0].lines.map(\.mark) == [.removed, .added])
    #expect(parts[0].loosens)
    #expect(parts[0].surface == .words("A skill"))
}

@Test func theOwnersPickIsComparedInsteadOfTheFirstPair() throws {
    var asked: [String] = []
    _ = try shown(
        ConfigListReturns(configs: configs, draftDiffers: true, atPos: 2),
        pair: (from: "cfg-now", to: "draft"),
        diff: { from, to in
            asked = [from, to]
            return .loading
        })
    #expect(asked == ["cfg-now", "draft"])
}

@Test func aToolInAVersionIsNamedInPlainWordsAndASettingsFileByItsPath() throws {
    let page = try shown(
        ConfigListReturns(configs: configs, draftDiffers: false, atPos: 2),
        diff: { _, _ in
            .loaded(
                ConfigDiffReturns(
                    parts: [
                        ConfigPart(
                            surface: .toolDescription, target: "read_file",
                            before: modelText("Old."), after: modelText("New."), loosens: false),
                        ConfigPart(
                            surface: .settings, target: "settings/run.json",
                            before: modelText("Old."), after: modelText("New."), loosens: false),
                    ], atPos: 2))
        })
    guard case .shown(let parts) = page.compare?.parts else {
        Issue.record("the parts are not shown")
        return
    }
    #expect(
        parts.map(\.target) == [.words("Read a file"), .named(RecordText("settings/run.json"))])
}

@Test func aVersionsRowNamesItByItsShortId() {
    let id = String(repeating: "3f9a2c1d", count: 8)
    let row = ConfigsRow(id: ConfigId(rawValue: id), detail: "In use.", control: .inUse)
    #expect(row.shortId == "3f9a2c1d3f9a")
}
