// A run's undo beside its chat: the plan in its three groups, the yes that
// carries the hash of the plan shown, and a plan that changed since, which
// the service refuses and the panel reads again and shows.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let chat = SessionId(rawValue: "s1")

/// One line of a plan.
private func line(_ effect: Int, _ heading: String, makesUp: Bool = false) -> String {
    let target = madeUpWords("f\(effect).txt")
    return #"""
        {"effect": \#(effect), "tool": "edit_file", "target": \#(target),
         "heading": "\#(heading)", "reason": null, "paths": [], "makes_up": \#(makesUp),
         "unsure": false}
        """#
}

/// `undo.plan`'s answer.
private func plan(_ hash: String, _ lines: [String]) throws -> UndoPlanReturns {
    try chatRecord(
        #"{"plan": {"session": "s1", "plan_hash": "\#(hash)", "lines": ["#
            + lines.joined(separator: ",") + #"]}, "at_pos": 3}"#)
}

/// The params of a line the client sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

@MainActor private func shownPlan(_ undo: ChatUndo) -> ChatUndoPlan? {
    guard case .plan(let plan) = undo.page else { return nil }
    return plan
}

@MainActor @Test(.timeLimit(.minutes(1)))
func anUndoYesCarriesThePlansHashAndAChangedPlanIsShownAnew()
    async throws
{
    let rig = ActRig(capabilities: ["link", "sessions", "undo"])
    let farEnd = await rig.link.connect()
    let undo = ChatUndo(
        session: chat, run: RunId(rawValue: "r1"), loader: rig.link.loader, acts: rig.runner)
    async let opened: Void = rig.link.loader.open(Calls.undoPlan, undo.plan)
    let read = await sentCall(farEnd)
    #expect(read["method"] == .string("undo.plan"))
    #expect(params(read)["run"] == .string("r1"))
    let first = try plan(
        "h1",
        [
            line(1, "will_undo"), line(2, "will_undo", makesUp: true), line(3, "changed_since"),
            line(4, "made_up_heading"),
        ])
    await farEnd.write(resultLine(callNumber(read), first))
    await opened
    let shown = try #require(shownPlan(undo))
    #expect(shown.groups.map(\.heading) == ["Will be undone", "Left alone", "Cannot be undone"])
    // A heading this app does not know is never counted as undone.
    #expect(shown.groups.map(\.lines.count) == [2, 1, 1])
    #expect(shown.groups[0].lines[1].notes.count == 1)
    #expect(shown.yes == "Undo 2 changes")

    // The yes carries the hash of the plan shown. The service finds the
    // scope changed since, undoes nothing, and the plan is read again.
    async let agreed: Void = undo.agree(to: shown)
    let apply = await sentCall(farEnd)
    #expect(apply["method"] == .string("undo.apply"))
    #expect(params(apply)["plan_hash"] == .string("h1"))
    await farEnd.write(
        refusalLine(
            callNumber(apply), madeUpRefusal("changed_since_shown", kind: .conflict)))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("undo.plan"))
    await farEnd.write(resultLine(callNumber(again), try plan("h2", [line(1, "will_undo")])))
    await agreed
    let newer = try #require(shownPlan(undo))
    #expect(newer.hash == Hash(rawValue: "h2"))
    #expect(newer.yes == "Undo 1 change")

    // The second yes carries the new plan's hash, and the panel says what
    // was put back.
    async let agreedAgain: Void = undo.agree(to: newer)
    let second = await sentCall(farEnd)
    #expect(params(second)["plan_hash"] == .string("h2"))
    await farEnd.write(
        resultLine(
            callNumber(second),
            UndoApplyReturns(undone: [EffectId(rawValue: 1)], left: [], atPos: 9)))
    await agreedAgain
    #expect(undo.page == .done("Undid 1 change", left: []))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPlanWithNothingToUndoHasNoYes() async throws {
    let rig = ActRig(capabilities: ["link", "sessions", "undo"])
    let farEnd = await rig.link.connect()
    let undo = ChatUndo(
        session: chat, run: RunId(rawValue: "r1"), loader: rig.link.loader, acts: rig.runner)
    async let opened: Void = rig.link.loader.open(Calls.undoPlan, undo.plan)
    let read = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(read), try plan("h1", [line(3, "cannot_undo")])))
    await opened
    #expect(shownPlan(undo)?.yes == nil)
}
