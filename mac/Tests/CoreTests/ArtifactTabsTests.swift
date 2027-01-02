// The tabs of an open artifact: which is shown, what the owner does to them,
// and the files that hold them all.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")

private func tab(_ number: Int, _ name: String, _ type: ArtifactType) -> ArtifactTab {
    ArtifactTab(id: PartId(rawValue: "p-00000000000\(number)"), name: name, type: type)
}

private let plan = tab(1, "Plan", .document)
private let costs = tab(2, "Costs", .sheet)
private let map = tab(3, "Map", .whiteboard)

/// A service that keeps the tabs of one artifact, and does what it is asked.
@MainActor private final class Kept {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    private(set) var tabs: [ArtifactTab]
    private(set) var version = 1
    /// Each act and each file asked for, in words.
    private(set) var asked: [String] = []
    /// The next act is refused for this reason.
    var refuses: String?
    private var before: [ArtifactTab] = []
    private var work: Task<Void, Never>?

    init(_ tabs: [ArtifactTab]) async {
        self.tabs = tabs
        let farEnd = await rig.link.connect()
        work = Task { [weak self] in
            while !Task.isCancelled {
                let call = await sentCall(farEnd)
                guard let self, !call.isEmpty else { return }
                await farEnd.write(self.answer(call))
            }
        }
    }

    deinit { work?.cancel() }

    func open(_ tab: ArtifactTab? = nil, acts: Bool = true) async -> ArtifactTabs {
        let tabs = ArtifactTabs(
            id, tab: tab?.id, loader: rig.link.loader, acts: acts ? rig.runner : nil)
        await reads(tabs)
        return tabs
    }

    /// Somebody else, such as the chat, deletes a tab.
    func loses(_ tab: ArtifactTab) {
        tabs.removeAll { $0 == tab }
        version += 1
    }

    /// What the screen does for the tab that is shown.
    func reads(_ tabs: ArtifactTabs) async {
        let first = tabs.open.read
        await rig.link.loader.open(Calls.artifactGet, first)
        await tabs.open.follow()
        // From then on it holds the read of the tab it was given.
        guard tabs.open.read != first else { return }
        await rig.link.loader.open(Calls.artifactGet, tabs.open.read)
        await tabs.open.follow()
    }

    private func answer(_ call: [String: Json]) -> [UInt8] {
        let number = callNumber(call)
        guard case .object(let params)? = call["params"], case .string(let method)? = call["method"]
        else { return [] }
        if method == "artifact.get" { return resultLine(number, given(params["tab"])) }
        if method == "sheet.values" {
            return resultLine(number, SheetValuesReturns(version: version, tables: "[]", atPos: 1))
        }
        if method == "artifact.file" { return resultLine(number, file(params)) }
        if let refuses {
            self.refuses = nil
            return refusalLine(number, madeUpRefusal(refuses, kind: .conflict))
        }
        if method == "artifact.go_back" {
            asked.append("back to \(words(params["to"])) from \(words(params["version"]))")
            tabs = before
            version += 1
            return resultLine(number, ArtifactGoBackReturns(version: version, atPos: 1))
        }
        guard case .array(let changes)? = params["changes"],
            case .object(let change)? = changes.first
        else { return [] }
        before = tabs
        make(change)
        version += 1
        return resultLine(number, ArtifactChangeReturns(version: version, atPos: 1))
    }

    private func make(_ change: [String: Json]) {
        let kind = words(change["kind"]), name = words(change["name"])
        let at = tabs.firstIndex { $0.id.rawValue == words(change["part"]) } ?? 0
        switch kind {
        case "add_tab":
            tabs.append(tab(8, name, ArtifactType(rawValue: words(change["type"]))))
            asked.append("add \(words(change["type"])) \(name)")
        case "copy_tab":
            tabs.insert(tab(9, tabs[at].name + " copy", tabs[at].type), at: at + 1)
            asked.append("copy \(tabs[at].name)")
        case "name_tab":
            asked.append("name \(tabs[at].name) \(name)")
            tabs[at] = ArtifactTab(id: tabs[at].id, name: name, type: tabs[at].type)
        case "remove": asked.append("remove \(tabs.remove(at: at).name)")
        default:
            asked.append(
                "\(kind) \(words(change["part"])) after \(words(change["after"])) "
                    + "before \(words(change["before"]))")
        }
    }

    private func given(_ asked: Json?) -> ArtifactGetReturns {
        let shown = tabs.first { $0.id.rawValue == words(asked) } ?? tabs.first
        return ArtifactGetReturns(
            artifact: Artifact(
                id: id, type: tabs.first?.type ?? .document, title: "Trip", keptHere: false,
                outside: false, version: version),
            version: version, look: sheetLook, tabs: tabs, tab: shown?.id, parts: "[]",
            rev: Rev(rawValue: "r\(version)"), atPos: 1)
    }

    private func file(_ params: [String: Json]) -> ArtifactFileReturns {
        let kind = words(params["as"])
        asked.append("file \(kind) \(words(params["tab"]))")
        return ArtifactFileReturns(
            version: version, name: "Trip.\(kind)", size: 1,
            base64: Data("x".utf8).base64EncodedString(), atPos: 1)
    }

    private func words(_ value: Json?) -> String {
        switch value {
        case .string(let text): text
        case .int(let number): "\(number)"
        default: "-"
        }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFirstTabIsShownAndAnotherOnceItIsPressed() async {
    let kept = await Kept([plan, costs, map])
    let tabs = await kept.open()
    #expect(tabs.tabs == [plan, costs, map])
    #expect(tabs.chosen == plan.id)
    let first = tabs.open
    tabs.show(map.id)
    // The row stays as it was while the tab is read.
    #expect(tabs.chosen == map.id && tabs.tabs.count == 3)
    await kept.reads(tabs)
    #expect(tabs.newest?.type == .whiteboard)
    // The one before is there at once.
    tabs.show(plan.id)
    #expect(tabs.open === first)
    #expect(tabs.newest?.type == .document)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewTabIsShownWithItsNameToType() async {
    let kept = await Kept([plan, tab(2, "sheet", .sheet)])
    let tabs = await kept.open()
    await tabs.add(.sheet)
    #expect(kept.asked == ["add sheet Sheet 2"])
    #expect(tabs.chosen == tabs.tabs.last?.id && tabs.naming == tabs.chosen)
    await kept.reads(tabs)
    let new = tab(8, "", .sheet).id
    await tabs.name(new, "  Costs ")
    #expect(kept.asked.last == "name Sheet 2 Costs")
    #expect(tabs.naming == nil && tabs.tabs.last?.name == "Costs")
    // Nothing typed, or the same, saves nothing.
    for typed in [" ", "Costs"] {
        tabs.beginNaming(new)
        await tabs.name(new, typed)
        #expect(tabs.naming == nil)
    }
    #expect(kept.asked.count == 2)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameThatIsNotSavedStaysInItsField() async {
    let kept = await Kept([plan, map])
    let tabs = await kept.open()
    tabs.beginNaming(map.id)
    kept.refuses = "changed_since_shown"
    await tabs.name(map.id, "Route")
    #expect(tabs.naming == map.id && tabs.problem != nil)
    tabs.stopNaming()
    #expect(tabs.naming == nil && tabs.problem == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aCopyComesAfterItsTabAndIsShown() async {
    let kept = await Kept([plan, map])
    let tabs = await kept.open()
    await tabs.duplicate(plan.id)
    #expect(tabs.tabs.map(\.name) == ["Plan", "Plan copy", "Map"])
    #expect(tabs.chosen == tab(9, "", .document).id)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTabIsMovedPastTheOneInItsNewPlace() async {
    let kept = await Kept([plan, costs, map])
    let tabs = await kept.open()
    await tabs.move(plan.id, to: 1)
    await tabs.move(map.id, to: 0)
    // Where it is, and where no tab is.
    await tabs.move(plan.id, to: 0)
    await tabs.move(plan.id, to: 3)
    #expect(
        kept.asked == [
            "move \(plan.id.rawValue) after \(costs.id.rawValue) before -",
            "move \(map.id.rawValue) after - before \(plan.id.rawValue)",
        ])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aDeletedTabGivesWayToTheOneBeforeItAndComesBack()
    async
{
    let kept = await Kept([plan, costs, map])
    let tabs = await kept.open(costs)
    await tabs.delete(costs.id)
    #expect(tabs.chosen == plan.id && tabs.deleted?.name == "Costs")
    await kept.reads(tabs)
    #expect(tabs.tabs == [plan, map])
    await tabs.undoDelete()
    #expect(kept.asked == ["remove Costs", "back to 1 from 2"])
    #expect(tabs.tabs == [plan, costs, map] && tabs.chosen == costs.id)
    #expect(tabs.deleted == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aTabThatIsNotDeletedIsShownAgain() async {
    let kept = await Kept([plan, costs])
    let tabs = await kept.open()
    kept.refuses = "tab_in_use"
    await tabs.delete(plan.id)
    #expect(tabs.chosen == plan.id && tabs.deleted == nil && tabs.problem != nil)
    #expect(tabs.tabs == [plan, costs])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anotherTabComesWhenTheOneShownIsGone() async {
    let kept = await Kept([plan, map])
    let tabs = await kept.open(map)
    #expect(tabs.open.otherTabs == 0)
    kept.loses(map)
    await tabs.open.tryAgain()
    #expect(tabs.chosen == plan.id && tabs.newest?.type == .document)
    // Its page is another one, and so it is drawn anew.
    #expect(tabs.open.otherTabs == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSourceThatOnlyReadsChangesNoTab() async {
    let kept = await Kept([plan, map])
    let tabs = await kept.open(acts: false)
    #expect(!tabs.canChange)
    tabs.beginNaming(plan.id)
    #expect(tabs.naming == nil)
    await tabs.add(.sheet)
    #expect(kept.asked.isEmpty && tabs.tabs.count == 2)
}

@MainActor @Test(.timeLimit(.minutes(1))) func tabsOfSeveralKindsAreSavedAsOnePdfOrAFolder()
    async throws
{
    let kept = await Kept([plan, tab(4, "Notes", .document), costs, map])
    let tabs = await kept.open()
    var drawn: [[String]] = []
    let kinds = TabFiles.kinds(tabs, loader: kept.rig.link.loader) { shown in
        drawn.append(shown.compactMap(\.namedTab?.name))
        return Data([1])
    }
    #expect(kinds.map(\.title) == ["PDF", "Word, Excel and PDF files"])
    #expect(await kinds[0].make() == FileToSave(name: "Trip.pdf", data: Data([1])))
    let folder = try #require(await kinds[1].make())
    #expect(folder.name == "Trip")
    guard case .files(let files) = folder.holds else { throw CocoaError(.fileNoSuchFile) }
    // Two documents share a file. A tab that has one alone gives it its name.
    #expect(files.map(\.name) == ["Documents.word", "Costs.excel", "Map.pdf"])
    #expect(drawn == [["Plan", "Notes", "Costs", "Map"], ["Map"]])
    #expect(kept.asked == ["file word -", "file excel -"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func tabsOfOneKindAreSavedAsTheirOwnFile() async {
    let kept = await Kept([plan, tab(4, "Notes", .document)])
    let loader = kept.rig.link.loader
    let pdf: @MainActor ([ShownArtifact]) async -> Data? = { _ in nil }
    let tabs = await kept.open()
    let kinds = TabFiles.kinds(tabs, loader: loader, pdf: pdf)
    #expect(kinds.map(\.title) == ["PDF", "Word"])
    #expect(await kinds[1].make()?.name == "Trip.word")
    #expect(await kinds[0].make() == nil)
    // The open tab's own file is asked for by its tab.
    guard case .shown(let shown) = tabs.open.state else { return }
    _ = await ArtifactFileKind.fromService(shown, loader: loader)[0].make()
    #expect(kept.asked == ["file word -", "file word \(plan.id.rawValue)"])
    let alone = await Kept([plan])
    #expect(
        TabFiles.kinds(await alone.open(), loader: alone.rig.link.loader, pdf: pdf).isEmpty)
}
