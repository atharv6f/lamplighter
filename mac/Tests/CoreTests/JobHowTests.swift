// "How it works": what the page says a job was told, reads, sends and runs on, and
// taking back one line with its Undo.

import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let job = JobId(rawValue: "post")
private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

private func how(_ fields: [String: Json] = [:]) -> JobHow {
    jobHow(JobsMadeUp.job("post", fields), accounts: [], models: [], zone: london)
}

private func said(_ rows: [JobHowRow]) -> [String] {
    rows.map { row in
        jobsLineText(row.title) + (row.detail.map { ": " + jobsLineText($0) } ?? "")
    }
}

private func told(_ lines: String...) -> Json {
    .array(lines.map { .object(["text": jobsMarked($0)]) })
}

@Test func whatItWasToldSinceStandsApartFromWhatItDoes() {
    let page = how(["told": told("Sum up my mail.", "Leave out recruiters.", "Be brief.")])
    #expect(page.does.text == "Sum up my mail.")
    #expect(page.toldSince.map(\.text.text) == ["Leave out recruiters.", "Be brief."])
    // The act names a line by its place among all of them.
    #expect(page.toldSince.map(\.id) == [1, 2])
    #expect(how().toldSince.isEmpty)
}

@Test func thePageSaysWhatTheJobReadsSendsAndRunsOn() {
    let reader = how(["connector_tools": .array([.string("gmail__get_message")])])
    #expect(said(reader.reads) == ["Gmail", "Files on this Mac", "The web"])
    #expect(reader.sends.isEmpty)
    #expect(said(reader.runs) == ["Runs: Every day at 2:15 PM", "Model: The main model"])
    let sender = how([
        "connector_tools": .array([.string("gmail__send_message")]),
        "sends": .array([
            .object([
                "tool": .string("gmail__send_message"), "to": .string("sam@larkspur.example"),
                "name": .string("Sam"), "most": .int(1),
            ])
        ]),
    ])
    #expect(said(sender.sends) == ["Sam: By itself", "Anything else: Asks first"])
    let asks = how(["connector_tools": .array([.string("gmail__send_message")])])
    #expect(said(asks.sends) == ["Anything: Asks first"])
    let coder = how(["repo": .string("site-tools")])
    #expect(said(coder.reads).first == "site-tools: Works in a copy")
    #expect(said(coder.sends) == ["Pushes: Asks first"])
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private let line = JobToldSince(
    id: 2, text: MarkedText(text: "Be brief.", source: .you, unseen: [], cut: false))

/// A line taken back, with the page's new read come.
@MainActor private func taken(_ rig: ActRig, _ farEnd: PipeFarEnd) async -> JobUntelling {
    let untelling = JobUntelling(job: job, acts: rig.runner)
    async let took: Void = untelling.take(line, shown: Hash(rawValue: "before"))
    let call = await sentCall(farEnd)
    #expect(call["method"] == .string("job.untell"))
    #expect(params(call)["line"] == .int(2) && params(call)["job_hash"] == .string("before"))
    await farEnd.write(resultLine(callNumber(call), JobUntellReturns(atPos: 2)))
    await took
    #expect(!untelling.mayUndo)
    untelling.jobIs(Hash(rawValue: "after"))
    #expect(untelling.mayUndo)
    return untelling
}

@MainActor @Test(.timeLimit(.minutes(1))) func undoTellsTheLineAgainWithOnePress() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let untelling = await taken(rig, farEnd)
    async let undone: Void = untelling.undo()
    let asked = await sentCall(farEnd)
    #expect(asked["method"] == .string("job.put_back"))
    #expect(params(asked)["job_hash"] == .string("after"))
    await farEnd.write(
        refusalLine(
            callNumber(asked),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.press))))
    // The press that undid it is the yes to what comes back.
    let confirmed = await sentCall(farEnd)
    #expect(confirmed["method"] == .string("job.put_back"))
    #expect(params(confirmed)["confirm"] != nil)
    await farEnd.write(resultLine(callNumber(confirmed), JobPutBackReturns(atPos: 3)))
    await undone
    #expect(untelling.telling?.state == .done && !untelling.mayUndo)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUndoThatGivesMorePowerAsksOnItsCard() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let untelling = await taken(rig, farEnd)
    async let undone: Void = untelling.undo()
    let asked = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(
            callNumber(asked),
            madeUpRefusal(
                "confirmation_needed", kind: .needsUser, challenge: madeUpChallenge(.strong))))
    await undone
    #expect(untelling.telling?.card != nil && untelling.telling?.state != .done)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anotherChangeOfTheJobTakesTheUndoAwayOrItWouldUndoThat() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let untelling = await taken(rig, farEnd)
    untelling.jobIs(Hash(rawValue: "changed-again"))
    #expect(!untelling.mayUndo)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLineThatWasNotTakenBackHasNoUndo() async {
    let rig = ActRig(capabilities: ["link", "jobs"])
    let farEnd = await rig.link.connect()
    let untelling = JobUntelling(job: job, acts: rig.runner)
    async let took: Void = untelling.take(line, shown: Hash(rawValue: "before"))
    let call = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(call), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await took
    untelling.jobIs(Hash(rawValue: "after"))
    #expect(!untelling.mayUndo)
}
