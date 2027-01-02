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
    command: String? = nil, own: String? = nil, paths: String = ""
) -> String {
    let change =
        own.map {
            #", "own_change": {"line": \#(madeUpWords($0)), "was": null, "page": "models"}"#
        } ?? ""
    let ran = command.map { madeUpWords($0) } ?? "null"
    return #"""
        {"effect": \#(effect), "tool": "edit_file", "target": \#(madeUpWords("f\(effect).txt")),
         "command": \#(ran), "heading": "\#(heading)", "reason": null,
         "paths": [\#(paths)], "makes_up": \#(makesUp), "unsure": \#(unsure)\#(change)}
        """#
}

private func plan(_ lines: [String]) throws -> UndoPlanReturns {
    try chatRecord(
        #"{"plan": {"session": "s1", "plan_hash": "h1", "lines": ["#
            + lines.joined(separator: ",") + #"]}, "at_pos": 3}"#)
}

/// The undo of a run, its plan read with these lines.
@MainActor private func opened(_ lines: [String]) async throws -> (RunUndo, PipeFarEnd) {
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

/// A path of a change, with what was there before and after: "file", "dir" or nothing.
private func path(_ path: String, before: String?, after: String?) -> String {
    let states = [before, after].map { kind in
        kind.map { #"{"path_kind": "\#($0)", "hash": null, "body": null, "to": null}"# } ?? "null"
    }
    return #"{"path": "\#(path)", "before": \#(states[0]), "after": \#(states[1])}"#
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewFileIsNotSaidToBeChanged() async throws {
    let inANewFolder =
        path("work", before: nil, after: "dir") + ","
        + path("work/f1.txt", before: nil, after: "file")
    let (undo, _) = try await opened([
        line(1, paths: inANewFolder),
        line(2, paths: path("f2.txt", before: "file", after: "file")),
        line(3, paths: path("f3.txt", before: "file", after: nil)),
    ])
    #expect(undo.lines.map(\.did) == ["New file", "Changed", "Removed"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReminderSaysWhatItRemindsOf() async throws {
    let reminder = #"""
        {"effect": 1, "tool": "set_reminder", "target": \#(madeUpWords("k1")), "command": null,
         "heading": "will_undo", "reason": null, "paths": [], "makes_up": false,
         "unsure": false, "reminder": {"title": \#(madeUpWords("Call the dentist")),
         "day": "2026-12-28", "time": "12:30", "repeats": null}}
        """#
    let (undo, _) = try await opened([reminder])
    #expect(undo.lines.map(\.did) == ["Set a reminder"])
    #expect(undo.lines.map(\.target.text) == ["Call the dentist"])
    #expect(undo.lines.first?.reminder?.time == "12:30")
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aChangeToItsOwnPagesIsSaidInTheServicesSentence() async throws {
    let (undo, _) = try await opened([
        line(1, own: "New chats use the local model."),
        line(2, "cannot_undo", own: "The made-up plans are back."),
    ])
    #expect(undo.lines.map(\.did) == [nil, nil])
    #expect(
        undo.lines.map(\.target.text) == [
            "New chats use the local model.", "The made-up plans are back.",
        ])
    #expect(undo.lines.map(\.page) == [.settings(.models), .settings(.models)])
    // Only its page changes the second one back.
    #expect(undo.lines.map(\.canUndo) == [true, false])
}

@Test(
    arguments: [
        ("2026-12-28", "12:30", nil, "Tomorrow at 12:30 PM, in Reminders"),
        ("2026-12-27", "09:05", nil, "Today at 9:05 AM, in Reminders"),
        ("2027-01-04", nil, nil, "Jan 4, in Reminders"),
        ("2027-01-04", "08:00", ReminderRepeat.week, "Jan 4 at 8:00 AM, every week, in Reminders"),
        (nil, nil, nil, "In Reminders"),
    ] as [(String?, String?, ReminderRepeat?, String)])
func aReminderSaysWhenItComes(
    _ day: String?, _ time: String?, _ repeats: ReminderRepeat?, _ words: String
) {
    let title = MarkedText(text: "Water the plants", source: .model, unseen: [], cut: false)
    let set = ReminderSet(title: title, day: day, time: time, repeats: repeats)
    #expect(reminderWhen(set, today: Day(rawValue: "2026-12-27")).text == words)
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
