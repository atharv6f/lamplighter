// The changes of a chat's newest run, each with an Undo of its own: one press
// reads the plan of that change alone and puts it back, and anything but a plain
// way back does nothing and leaves it to the plan.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let chat = SessionId(rawValue: "s1")
private let first = EffectId(rawValue: 1)

private func line(
    _ effect: Int, _ heading: String = "will_undo", makesUp: Bool = false, unsure: Bool = false,
    command: String? = nil
) -> String {
    let ran = command.map { madeUpWords($0) } ?? "null"
    return #"""
        {"effect": \#(effect), "tool": "edit_file", "target": \#(madeUpWords("f\(effect).txt")),
         "command": \#(ran), "heading": "\#(heading)", "reason": null, "paths": [],
         "makes_up": \#(makesUp), "unsure": \#(unsure)}
        """#
}

private func plan(_ lines: [String]) throws -> UndoPlanReturns {
    try chatRecord(
        #"{"plan": {"session": "s1", "plan_hash": "h1", "lines": ["#
            + lines.joined(separator: ",") + #"]}, "at_pos": 3}"#)
}

/// The undo of a run, its plan read with these lines.
@MainActor private func opened(_ lines: [String]) async throws -> (RunUndo, ScriptedFarEnd) {
    let rig = ActRig(capabilities: ["link", "sessions", "undo"])
    let farEnd = await rig.link.connect()
    let undo = RunUndo(
        session: chat, run: RunId(rawValue: "r1"), loader: rig.link.loader, acts: rig.runner)
    async let read: Void = rig.link.loader.open(Calls.undoPlan, undo.plan)
    let call = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(call), try plan(lines)))
    await read
    return (undo, farEnd)
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachPlainChangeHasALine() async throws {
    let (undo, _) = try await opened([line(1), line(2, command: "sips a.png")])
    #expect(undo.lines.map(\.did) == ["Changed", "Ran"])
    #expect(undo.lines.map(\.target.text) == ["f1.txt", "sips a.png"])
}

@MainActor
@Test(
    .timeLimit(.minutes(1)),
    arguments: [
        [line(1), line(2, "changed_since")], [line(1), line(2, "cannot_undo")],
        [line(1, makesUp: true)], [line(1, unsure: true)], [line(1), line(2), line(3), line(4)],
    ])
func aRunWithMoreToSayHasNoLines(_ lines: [String]) async throws {
    let (undo, _) = try await opened(lines)
    #expect(undo.lines.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onePressPutsOneChangeBack() async throws {
    let (undo, farEnd) = try await opened([line(1), line(2)])
    async let done: Bool = undo.undo(first)
    let read = await sentCall(farEnd)
    guard case .object(let scope)? = read["params"] else { return }
    #expect(scope["effect"] == .int(1) && scope["run"] == nil)
    #expect(!undo.takesPress)
    await farEnd.write(resultLine(callNumber(read), try plan([line(1)])))
    let apply = await sentCall(farEnd)
    #expect(apply["method"] == .string("undo.apply"))
    guard case .object(let yes)? = apply["params"] else { return }
    #expect(yes["plan_hash"] == .string("h1"))
    await farEnd.write(
        resultLine(callNumber(apply), UndoApplyReturns(undone: [first], left: [], atPos: 4)))
    #expect(await done)
    #expect(undo.takesPress)
}

@MainActor
@Test(
    .timeLimit(.minutes(1)),
    arguments: [[line(1, "changed_since")], [line(1), line(2)], [line(1, unsure: true)], []])
func aPressWithNoPlainWayBackDoesNothing(_ lines: [String]) async throws {
    let (undo, farEnd) = try await opened([line(1)])
    async let done: Bool = undo.undo(first)
    let read = await sentCall(farEnd)
    await farEnd.write(resultLine(callNumber(read), try plan(lines)))
    #expect(await !done)
    #expect(undo.pressed == nil && undo.takesPress)
}
