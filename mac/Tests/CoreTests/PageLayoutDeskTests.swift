// Pages laid out for the service: each wait is read, laid out at the version
// it names and answered once, also when it can't be laid out.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")

private func wanted(_ ids: String..., rev: String) -> PageLayoutWantedReturns {
    PageLayoutWantedReturns(
        wanted: ids.map {
            PageLayoutWanted(id: PageLayoutId(rawValue: $0), artifact: id, version: 3)
        },
        rev: Rev(rawValue: rev), atPos: 1)
}

private let deck = ArtifactGetReturns(
    artifact: Artifact(
        id: id, type: .slides, title: "Picnic", keptHere: false, outside: false, version: 3),
    version: 3,
    look: ArtifactLook(
        name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
        accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia", headingSize: 22,
        textSize: 12, spacing: .normal, corners: 6),
    tabs: [], parts: "[]", nextOffset: nil, rev: Rev(rawValue: "r1"), atPos: 1)

/// A desk at work, with a service the test plays.
@MainActor private final class Desk {
    let rig = ActRig(capabilities: ["link", "watch", "sessions", "artifacts", "page_layouts"])
    let farEnd: PipeFarEnd
    let work: Task<Void, Never>

    init(_ measure: @escaping @MainActor (ShownArtifact) async -> String?) async {
        farEnd = await rig.link.connect()
        let desk = PageLayoutDesk(loader: rig.link.loader, acts: rig.runner, measure: measure)
        work = Task { await desk.run() }
    }

    /// Answers the next call, which must be of this method, and gives its
    /// params.
    func answer(_ method: String, _ line: (Int) -> [UInt8]) async -> [String: Json] {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string(method))
        await farEnd.write(line(callNumber(call)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }

    /// The service says that its list changed. A list that is on the screen
    /// is read again after a second at the most.
    func listChanged(_ rev: String) async {
        let loader = rig.link.loader
        rig.link.store.applyRead(
            StatusGetReturns(
                status: MadeUp.status(), revs: ["page_layouts": Rev(rawValue: rev)], atPos: 1))
        Task { await loader.arrived([]) }
        await rig.link.loaderWaits()
        rig.link.loaderClock.advance(by: 1)
    }
}

private let saved = PageLayoutAnswerReturns(atPos: 1)

@MainActor @Test(.timeLimit(.minutes(1))) func eachWaitIsAnsweredOnceWithWhatWasMeasured() async {
    let desk = await Desk { shown in "\(shown.artifact.title) \(shown.version)" }
    defer { desk.work.cancel() }
    _ = await desk.answer("page_layout.wanted") { resultLine($0, wanted("one", "two", rev: "r1")) }
    for wait in ["one", "two"] {
        let read = await desk.answer("artifact.get") { resultLine($0, deck) }
        #expect(read["artifact"] == .string(id.rawValue))
        #expect(read["version"] == .int(3))
        let answer = await desk.answer("page_layout.answer") { resultLine($0, saved) }
        #expect(answer["layout"] == .string(wait))
        #expect(answer["found"] == .string("Picnic 3"))
    }
    // The first two are still in the list, and are not laid out again.
    await desk.listChanged("r2")
    _ = await desk.answer("page_layout.wanted") {
        resultLine($0, wanted("one", "two", "three", rev: "r2"))
    }
    _ = await desk.answer("artifact.get") { resultLine($0, deck) }
    let answer = await desk.answer("page_layout.answer") { resultLine($0, saved) }
    #expect(answer["layout"] == .string("three"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPageThatCannotBeLaidOutIsAnsweredToo() async {
    let desk = await Desk { _ in nil }
    defer { desk.work.cancel() }
    _ = await desk.answer("page_layout.wanted") { resultLine($0, wanted("one", "two", rev: "r1")) }
    _ = await desk.answer("artifact.get") { refusalLine($0, kind: "not_found", reason: "no_such") }
    let gone = await desk.answer("page_layout.answer") { resultLine($0, saved) }
    #expect(gone["layout"] == .string("one"))
    #expect(gone["found"] ?? .null == .null)
    _ = await desk.answer("artifact.get") { resultLine($0, deck) }
    let unmeasured = await desk.answer("page_layout.answer") { resultLine($0, saved) }
    #expect(unmeasured["layout"] == .string("two"))
    #expect(unmeasured["found"] ?? .null == .null)
}

/// A longer line would end the app's connection to the service.
@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerTooLongForOneLineIsNotSent() async {
    // Each quote takes two bytes in the line.
    let long = String(repeating: "\"", count: 500_000)
    let desk = await Desk { _ in long }
    defer { desk.work.cancel() }
    _ = await desk.answer("page_layout.wanted") { resultLine($0, wanted("one", rev: "r1")) }
    _ = await desk.answer("artifact.get") { resultLine($0, deck) }
    let answer = await desk.answer("page_layout.answer") { resultLine($0, saved) }
    #expect(answer["layout"] == .string("one"))
    #expect(answer["found"] ?? .null == .null)
}
