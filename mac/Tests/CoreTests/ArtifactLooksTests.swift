// The "Look" menu: one of the offered looks is asked for on the version the
// owner sees, and "Describe one" starts a message they end.

import LinkRecords
import TestKit
import Testing

@testable import Core

@Suite @MainActor struct ArtifactLooksTests {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])

    @Test(.timeLimit(.minutes(1))) func anOfferedLookIsAskedForOnTheVersionShown() async throws {
        let farEnd = await rig.link.connect()
        let change = LookChange(acts: rig.runner)
        let shown = try shownBoard(version: 6)
        async let given = change.give(.letter, to: shown)
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string("artifact.look"))
        guard case .object(let params) = call["params"] else { return #expect(Bool(false)) }
        #expect(params["version"] == .int(6) && params["look"] == .string("letter"))
        // A second press meanwhile asks for nothing.
        #expect(await !change.give(.report, to: shown))
        await farEnd.write(
            resultLine(callNumber(call), ArtifactLookReturns(version: 7, atPos: 1)))
        #expect(await given)
        #expect(change.problem == nil)
    }

    @Test(.timeLimit(.minutes(1))) func aLookThatIsNotGivenSaysWhy() async throws {
        let farEnd = await rig.link.connect()
        let change = LookChange(acts: rig.runner)
        let shown = try shownBoard(version: 6)
        async let given = change.give(.letter, to: shown)
        let call = await sentCall(farEnd)
        await farEnd.write(
            refusalLine(callNumber(call), madeUpRefusal("changed_since_shown", kind: .conflict)))
        #expect(await !given)
        #expect(change.problem != nil)
        change.startAgain()
        #expect(change.problem == nil)
    }

    @Test func aMessageNamesTheArtifactButNotWithWordsFromOutside() {
        #expect(LookWords.start(for: artifact(outside: false)) == "Give “Moving day” this look: ")
        #expect(LookWords.start(for: artifact(outside: true)) == "Give a-1 this look: ")
    }

    private func artifact(outside: Bool) -> Artifact {
        Artifact(
            id: ArtifactId(rawValue: "a-1"), type: .whiteboard, title: "Moving day",
            private: false, outside: outside, version: 1)
    }
}
