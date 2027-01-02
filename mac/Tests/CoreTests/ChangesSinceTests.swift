// What was changed since a message the owner is changing: what its box
// lists, and that the changes are undone before the message goes, or it
// does not go.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let session = SessionId(rawValue: "s1")

/// One line of an undo plan.
private func line(
    _ effect: Int, _ tool: String, _ heading: String = "will_undo", target: String,
    paths: [String] = [], makesUp: Bool = false, by call: String? = nil, unsure: Bool = false,
    command: String? = nil, own: String? = nil
) -> String {
    let changed = paths.map { #"{"path": "\#($0)", "before": null, "after": null}"# }
    return #"""
        {"effect": \#(effect), "tool": "\#(tool)", "target": \#(madeUpWords(target)),
         "command": \#(command.map { madeUpWords($0) } ?? "null"),
         "heading": "\#(heading)", "reason": null, "paths": [\#(changed.joined(separator: ","))],
         "own_change": \#(own.map(ownChange) ?? "null"),
         "makes_up": \#(makesUp), "unsure": \#(unsure),
         "makes_up_by": \#(call.map { madeUpWords($0, source: "outside") } ?? "null"),
         "makes_up_note": \#(call.map { _ in madeUpWords("made-up note", source: "you") } ?? "null")}
        """#
}

/// What is so after a change to the limits.
private func ownChange(_ said: String) -> String {
    #"{"line": \#(madeUpWords(said, source: "harness")), "page": "usage"}"#
}

private let twoFiles = [
    line(1, "edit_file", target: "work/a.txt", paths: ["a.txt"]),
    line(2, "edit_file", target: "work/a.txt", paths: ["a.txt"]),
    line(3, "shell", target: ".", paths: ["a.txt", "b.txt"], command: "made-up command"),
    // It ran and changed nothing, so it is not listed.
    line(4, "shell", target: ".", command: "ls"),
]

private func plan(_ hash: String, _ lines: [String]) throws -> UndoPlanReturns {
    try chatRecord(
        #"{"plan": {"session": "s1", "plan_hash": "\#(hash)", "lines": ["#
            + lines.joined(separator: ",") + #"]}, "at_pos": 3}"#)
}

private func fact(_ id: String, at time: String, in session: String = "s1") -> String {
    #"""
    {"id": "\#(id)", "memory_type": "preference", "status": "active",
     "text": \#(madeUpWords("made-up fact " + id)), "said_by": "agent", "read_outside": false,
     "kept_here": false, "session": "\#(session)", "created_at": "2026-12-09T\#(time)Z",
     "confirmed_at": "2026-12-09T\#(time)Z", "fact_rev": "f"}
    """#
}

/// A chat of one exchange that changed things, on a service that answers each
/// call as the test says.
@MainActor private final class SinceRig {
    let rig: ActRig
    var plan: UndoPlanReturns
    var facts: [String] = []
    var applied: ((EffectId) -> Bool)? = { _ in true }
    /// The facts the service does not forget.
    var keptFacts: Set<String> = []
    /// The reads the service refuses.
    var unreadable: Set<String> = []
    var isRunOpen = false
    /// The acts that came, in order, with what each was on.
    var acts: [String] = []
    private var farEnd: PipeFarEnd?

    init(
        _ lines: [String], capabilities: [String] = ["link", "sessions", "undo", "memory"]
    ) throws {
        rig = ActRig(capabilities: capabilities)
        plan = try CoreTests.plan("h1", lines)
    }

    func connect() async {
        let farEnd = await rig.link.connect()
        self.farEnd = farEnd
        Task {
            while !Task.isCancelled {
                let call = await sentCall(farEnd)
                guard !call.isEmpty else { return }
                await farEnd.write(self.answer(call))
            }
        }
    }

    private func answer(_ call: [String: Json]) -> [UInt8] {
        let id = callNumber(call)
        guard case .object(let params) = call["params"], case .string(let method) = call["method"]
        else { return [] }
        if unreadable.contains(method) {
            return refusalLine(id, madeUpRefusal("no_such", kind: .conflict))
        }
        switch method {
        case "undo.plan":
            return isRunOpen
                ? refusalLine(id, madeUpRefusal("run_open", kind: .conflict))
                : resultLine(id, plan)
        case "memory.list":
            let list =
                #"{"facts": [\#(facts.joined(separator: ","))], "look_again": [],"#
                + #""looked_up": [], "unreadable": [], "rev": "m", "at_pos": 3}"#
            return (try? chatRecord(list) as MemoryListReturns).map { resultLine(id, $0) } ?? []
        case "undo.apply":
            acts.append("undo \(text(params["plan_hash"]))")
            guard let applied else {
                return refusalLine(id, madeUpRefusal("run_open", kind: .conflict))
            }
            // What stays by the plan is given back as left too.
            let undone = plan.plan.lines.filter { $0.heading == .willUndo && applied($0.effect) }
                .map(\.effect)
            let left = plan.plan.lines.filter { !undone.contains($0.effect) }
            return resultLine(id, UndoApplyReturns(undone: undone, left: left, atPos: 9))
        default:
            let fact = text(params["memory"])
            acts.append("forget \(fact)")
            if keptFacts.contains(fact) {
                return refusalLine(id, madeUpRefusal("no_such", kind: .conflict))
            }
            return resultLine(id, MemoryForgetReturns(forgotten: [], atPos: 9))
        }
    }

    private func text(_ value: Json?) -> String {
        guard case .string(let text) = value else { return "?" }
        return text
    }

    /// The changes since the chat's first message, with these steps after it.
    func since(_ steps: [String]) throws -> ChangesSince? {
        let store = rig.link.store
        store.applyRead(SessionGetReturns(session: try chatRecord(sessionJSON()), atPos: 1))
        _ = store.openTimeline(of: session)
        try holds(steps, at: 1)
        return ChangesSince(
            try chatRecord(message), in: session, loader: rig.link.loader, acts: rig.runner)
    }

    private let message = messageJSON("m1", "Tidy the notes")

    /// The chat holds these steps after its first message.
    func holds(_ steps: [String], at pos: Int) throws {
        let before = stepJSON("s0", step: 1, label: "wrote_file", actionClass: "reversible_write")
        rig.link.store.applyNewestPage(
            SessionTimelineReturns(
                items: try ([before, message] + steps).map { try chatRecord($0) }, runs: [],
                earlier: nil, atPos: Pos(pos)),
            of: session)
    }

    /// Holds the reads of its box, as the box does while it is open.
    func open(_ since: ChangesSince) async {
        await rig.link.loader.open(Calls.undoPlan, since.undo.plan)
        if let facts = since.facts { await rig.link.loader.openList(Calls.memoryList, facts) }
    }

    /// The same, with its reads held as its box holds them.
    func opened(_ steps: [String]) async throws -> ChangesSince {
        await connect()
        let since = try #require(try since(steps))
        await open(since)
        return since
    }
}

private let edit = stepJSON(
    "s1", step: 1, label: "edited_file", actionClass: "reversible_write", tool: "edit_file")
private let addEvent = stepJSON(
    "s2", step: 2, label: "added_event", actionClass: "compensable", tool: "calendar_add",
    asked: "Team lunch")
private let sendMail = stepJSON(
    "s3", step: 3, label: "sent_slack_message", actionClass: "external_message", tool: "slack_send")
private let remember = stepJSON(
    "s4", step: 4, label: "remembered_fact", actionClass: "irreversible", tool: "remember")

@MainActor @Test func aMessageWhoseRunsChangedNothingHasNothingToUndo() async throws {
    let rig = try SinceRig([])
    await rig.connect()
    let read = stepJSON("s1", step: 1, label: "read_file")
    let nothing = try #require(try rig.since([read]))
    #expect(nothing.steps.isEmpty && nothing.changes == nil && !nothing.couldNotBeRead)
    // Nothing holds the message, and nothing is asked.
    #expect(await nothing.undone())
    #expect(rig.acts.isEmpty && nothing.problem == nil)
    let since = try #require(try rig.since([edit]))
    #expect(since.steps.count == 1 && since.facts == nil && since.undo.plan.andLater == true)
    #expect(since.undo.plan.run == RunId(rawValue: "r1"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theBoxListsWhatWillBeUndoneAndWhatStays()
    async throws
{
    let rig = try SinceRig(
        twoFiles + [
            line(5, "calendar_add", target: "calendar_add", makesUp: true, by: "made-up call"),
            line(6, "slack_send", "cannot_undo", target: "C123"),
            line(7, "edit_file", "changed_since", target: "budget.md"),
            line(8, "edit_file", "changed_since", target: "budget.md"),
            line(9, "shell", "cannot_undo", target: ".", command: "git commit"),
            line(10, "remember", "cannot_undo", target: "made-up"),
        ])
    rig.facts = [
        fact("new", at: "22:15:30"), fact("old", at: "22:00:00"),
        fact("elsewhere", at: "22:15:30", in: "s2"),
    ]
    let since = try await rig.opened([edit, addEvent, sendMail, remember])
    let changes = try #require(since.changes)
    #expect(changes.words == "2 files, 1 event added, 1 fact")
    #expect(
        changes.rows == [
            ChangeToUndo(.file(RecordText("a.txt"))), ChangeToUndo(.file(RecordText("b.txt"))),
            ChangeToUndo(
                .act(
                    "Added 1 event",
                    of: try chatRecord(madeUpWords("Team lunch", source: "model"))),
                call: try chatRecord(madeUpWords("made-up call", source: "outside")),
                callNote: try chatRecord(madeUpWords("made-up note", source: "you")),
                notes: ["Reversed with a new action"]),
            ChangeToUndo(.target(try chatRecord(madeUpWords("made-up fact new")))),
        ])
    #expect(
        since.staying.map(\.why.text).sorted() == [
            "Can't be undone:", "Can't be undone:", "Stays as it is:",
        ])
    #expect(since.staying[0].thing == .act("Sent 1 Slack message", of: nil))
    #expect(since.staying[2].thing == .target(try chatRecord(madeUpWords("git commit"))))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangedSettingIsUndoneTooAndNamedByWhatIsSo()
    async throws
{
    let said = "Work may cost up to $5.00 in a day."
    let since = try await SinceRig([
        line(1, "change_lamplighter", target: "day_spend_limit", own: said),
        line(2, "change_lamplighter", "changed_since", target: "time_zone", own: "Made-up."),
    ]).opened([edit])
    let changes = try #require(since.changes)
    #expect(changes.words == "1 change")
    #expect(
        changes.rows == [
            ChangeToUndo(.target(try chatRecord(madeUpWords(said, source: "harness"))))
        ])
    #expect(
        since.staying.map(\.thing)
            == [.target(try chatRecord(madeUpWords("Made-up.", source: "harness")))])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theChangesShownAreUndoneAndTheFactsForgotten()
    async throws
{
    let rig = try SinceRig(twoFiles + [line(7, "edit_file", "changed_since", target: "budget.md")])
    rig.facts = [fact("new", at: "22:15:30")]
    let since = try await rig.opened([edit, remember])
    #expect(await since.undone())
    #expect(rig.acts == ["undo h1", "forget new"] && since.problem == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUntickedBoxUndoesNothing() async throws {
    let rig = try SinceRig(twoFiles)
    let since = try await rig.opened([edit])
    since.isTicked = false
    #expect(await since.undone())
    #expect(rig.acts.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func changesTheOwnerHasNotSeenAreNotUndone()
    async throws
{
    let rig = try SinceRig(twoFiles)
    let since = try await rig.opened([edit])
    rig.plan = try plan("h2", [line(1, "edit_file", target: "c.txt", paths: ["c.txt"])])
    #expect(await !since.undone())
    #expect(rig.acts.isEmpty && since.problem == ChatWords.checkTheChanges)
    // The new list is shown now, so the next press undoes it.
    #expect(since.changes?.rows == [ChangeToUndo(.file(RecordText("c.txt")))])
    #expect(await since.undone())
    #expect(rig.acts == ["undo h2"] && since.problem == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func nothingLeftToUndoHoldsNoMessageBack()
    async throws
{
    let rig = try SinceRig(twoFiles)
    let since = try await rig.opened([edit])
    rig.plan = try plan("h2", [])
    #expect(await since.undone())
    #expect(rig.acts.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFileThatCannotBePutBackHoldsTheMessage()
    async throws
{
    let rig = try SinceRig(twoFiles)
    rig.applied = { $0.rawValue != 2 }
    let since = try await rig.opened([edit])
    #expect(await !since.undone())
    #expect(
        since.problem?.text == "3 of 4 changes were undone. Your message wasn't sent.")
    // What is left has an undo of its own.
    rig.plan = try plan("h2", [line(2, "edit_file", target: "a.txt", paths: ["a.txt"])])
    rig.applied = { _ in true }
    await since.readAgain()
    #expect(await since.undone())
    #expect(rig.acts == ["undo h1", "undo h2"])
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func anUndoTheServiceRefusesHoldsTheMessage(ofFiles: Bool) async throws {
    let rig = try SinceRig(ofFiles ? twoFiles : [])
    if ofFiles { rig.applied = nil }
    rig.keptFacts = ["new"]
    rig.facts = [fact("new", at: "22:15:30")]
    let since = try await rig.opened([edit, remember])
    #expect(await !since.undone())
    #expect(since.problem == ChatWords.changesNotUndone)
    #expect(rig.acts == [ofFiles ? "undo h1" : "forget new"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func whileAnAnswerIsWrittenNothingCanBeUndone()
    async throws
{
    let rig = try SinceRig(twoFiles)
    rig.isRunOpen = true
    let since = try await rig.opened([edit])
    #expect(since.waitsForTheAnswer && since.changes == nil && !since.couldNotBeRead)
    #expect(await !since.undone())
    #expect(since.problem == ChatWords.changesNotUndone)
    // The owner may keep the changes and send it all the same.
    since.isTicked = false
    #expect(await since.undone())
    #expect(rig.acts.isEmpty)
    rig.isRunOpen = false
    await since.readAgain()
    #expect(!since.waitsForTheAnswer && since.changes != nil)
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: ["undo.plan", "memory.list"])
func changesThatCannotBeReadHoldTheMessage(_ method: String) async throws {
    let rig = try SinceRig(twoFiles)
    rig.facts = [fact("new", at: "22:15:30")]
    rig.unreadable = [method]
    let since = try await rig.opened([edit, remember])
    #expect(since.couldNotBeRead)
    // A second press changes nothing while they still can't be read.
    for _ in 1...2 {
        #expect(await !since.undone())
        #expect(since.problem == ChatWords.changesNotUndone && rig.acts.isEmpty)
    }
    // Once they can be, the owner sees them before they are undone.
    rig.unreadable = []
    #expect(await !since.undone())
    #expect(since.problem == ChatWords.checkTheChanges && !since.couldNotBeRead)
    #expect(await since.undone())
    #expect(rig.acts == ["undo h1", "forget new"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func changesNotYetReadHoldTheMessage() async throws {
    let rig = try SinceRig(twoFiles)
    await rig.connect()
    // Its box is not on screen, so nothing holds its reads.
    let since = try #require(try rig.since([edit]))
    #expect(await !since.undone())
    #expect(since.problem == ChatWords.checkTheChanges && !since.couldNotBeRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func anUndoThatIsNotPlainSaysSo() async throws {
    let rig = try SinceRig([
        line(1, "edit_file", target: "a.txt", paths: ["a.txt"], unsure: true),
        line(2, "edit_file", target: "a.txt", paths: ["a.txt"], unsure: true),
        line(3, "edit_file", target: "b.txt", paths: ["b.txt"]),
        line(4, "calendar_add", target: "calendar_add", makesUp: true, unsure: true),
    ])
    let since = try await rig.opened([edit, addEvent])
    let rows = try #require(since.changes).rows
    #expect(
        rows.map(\.notes) == [
            ["May not go back exactly as it was"], [],
            ["Reversed with a new action", "An earlier undo may have done this already"],
        ])
    #expect(rows.map(\.needsALook) == [true, false, true])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aHeldFactIsForgottenLikeAnyOther() async throws {
    let held = stepJSON(
        "s4", step: 4, label: "held_fact", actionClass: "irreversible", tool: "remember")
    let rig = try SinceRig(
        twoFiles + [line(10, "remember", "cannot_undo", target: "made-up")])
    rig.facts = [fact("new", at: "22:15:30")]
    let since = try await rig.opened([edit, held])
    #expect(since.staying.isEmpty)
    #expect(await since.undone())
    #expect(rig.acts == ["undo h1", "forget new"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFactStaysWhereNoFactsAreRead() async throws {
    let rig = try SinceRig(
        twoFiles + [line(10, "remember", "cannot_undo", target: "made-up")],
        capabilities: ["link", "sessions", "undo"])
    let since = try await rig.opened([edit, remember])
    #expect(since.facts == nil && since.staying.map(\.why.text) == ["Can't be undone:"])
}

@MainActor @Test(.timeLimit(.minutes(1)), arguments: [true, false])
func whatTheAnswerChangesWhileTheBoxIsOpenIsUndoneToo(boxFollows: Bool) async throws {
    let rig = try SinceRig(twoFiles)
    rig.facts = [fact("new", at: "22:15:30")]
    await rig.connect()
    let since = try #require(try rig.since([]))
    #expect(since.steps.isEmpty)
    try rig.holds([edit, remember], at: 2)
    if boxFollows {
        #expect(since.stepsHeld.count == 2)
        since.follow()
        #expect(since.facts != nil)
        await rig.open(since)
        #expect(since.changes?.words == "2 files, 1 fact")
    } else {
        // "Send" came first: the owner sees the changes before they go.
        #expect(await !since.undone())
        #expect(since.problem == ChatWords.checkTheChanges && rig.acts.isEmpty)
        await rig.open(since)
    }
    #expect(await since.undone())
    #expect(rig.acts == ["undo h1", "forget new"])
}

@MainActor
@Test(arguments: [
    ("done", 1), ("failed", 1), ("running", 1), ("unknown", 1),
    ("asking", 0), ("refused", 0), ("skipped", 0), ("undone", 0),
])
func aStepThatMayHaveChangedSomethingCounts(state: String, count: Int) async throws {
    let rig = try SinceRig([])
    await rig.connect()
    let step = stepJSON(
        "s1", step: 1, label: "edited_file", state: state, actionClass: "reversible_write")
    let since = try #require(try rig.since([step]))
    #expect(since.steps.count == count)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFactThatStaysAfterTheFilesAreUndoneIsSaid()
    async throws
{
    let rig = try SinceRig(twoFiles)
    rig.keptFacts = ["new"]
    rig.facts = [fact("first", at: "22:15:30"), fact("new", at: "22:15:31")]
    let since = try await rig.opened([edit, remember])
    #expect(await !since.undone())
    #expect(since.problem?.text == "5 of 6 changes were undone. Your message wasn't sent.")
    #expect(rig.acts == ["undo h1", "forget first", "forget new"])
}
