// Each change a run made, as its panel shows it: the action's target or its
// command line from the ledger, a word when it did not plainly happen, each
// path with what happened to it, and a file's contents read when asked.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let run = RunId(rawValue: "r1")

private func json(_ text: String) throws -> Json {
    try JSONDecoder().decode(Json.self, from: Data(text.utf8))
}

/// One row of the ledger.
private func action(
    _ effect: Int, state: String = "done", command: String? = nil, own: String? = nil
) -> String {
    let target = madeUpWords("f\(effect).txt", source: "model")
    let line = command.map { madeUpWords($0, source: "model") } ?? "null"
    let change = own.map { #"{"line": \#(madeUpWords($0)), "page": "usage"}"# } ?? "null"
    return #"""
        {"effect": \#(effect), "step": "st1", "tool": "edit_file",
         "action_class": "reversible_write", "target": \#(target), "command": \#(line),
         "state": "\#(state)", "outward": false, "seen_by_others": false, "paths": 1,
         "own_change": \#(change)}
        """#
}

private let fileBefore = #"{"path_kind": "file", "hash": "a", "body": {"id": "b1", "bytes": 20}}"#
private let fileAfter = #"{"path_kind": "file", "hash": "b", "body": {"id": "b2", "bytes": 24}}"#

/// The changes page with the ledger and these actions' paths held.
@MainActor private func page(ledger: [String], paths: [Int: String]) throws -> ChatChangesPage {
    let rig = LoaderRig()
    var answers = [
        HeldAnswer(
            method: "run.changes", params: ["run": .string("r1")],
            answer: .result(
                try json(#"{"changes": ["# + ledger.joined(separator: ",") + #"], "at_pos": 1}"#)))
    ]
    for (effect, result) in paths {
        answers.append(
            HeldAnswer(
                method: "run.change", params: ["effect": .int(effect)],
                answer: .result(try json(result))))
    }
    rig.loader.holdAnswers(answers)
    return chatChangesPage(run: run, loader: rig.loader)
}

@MainActor @Test func eachChangeIsItsTargetAndAWordWhenItDidNotPlainlyHappen() throws {
    guard
        case .shown(let rows) = try page(
            ledger: [
                action(1), action(2, state: "failed"),
                action(3, state: "unknown", command: "mv a b"), action(4, own: "Made-up limit."),
            ],
            paths: [:])
    else {
        Issue.record("no changes")
        return
    }
    #expect(rows.map(\.target.text) == ["f1.txt", "f2.txt", "mv a b", "Made-up limit."])
    #expect(
        rows.map(\.state) == [
            nil, .words("Didn't happen"), .words("May not have happened"), nil,
        ])
    // An action's paths not yet read are reading.
    #expect(rows.map(\.paths) == [.reading, .reading, .reading, .reading])
}

@MainActor @Test func eachPathSaysWhatHappenedToItAndWhereItsContentsAre() throws {
    let paths = #"""
        {"paths": [
          {"path": "work/a.txt", "before": \#(fileBefore), "after": \#(fileAfter)},
          {"path": "work/new.txt", "before": null, "after": \#(fileAfter)},
          {"path": "work/old", "before": {"path_kind": "dir"}, "after": null}],
         "why_not": null, "at_pos": 1}
        """#
    guard case .shown(let rows) = try page(ledger: [action(1)], paths: [1: paths]),
        case .shown(let changes, let whyNot) = rows.first?.paths
    else {
        Issue.record("no paths")
        return
    }
    #expect(changes.map(\.what) == ["Changed", "New file", "Removed"])
    #expect(
        changes.map(\.path)
            == ["work/a.txt", "work/new.txt", "work/old"].map { Optional(RecordText($0)) })
    #expect(changes.map(\.before?.id) == ["b1", nil, nil])
    #expect(changes.map(\.after?.id) == ["b2", "b2", nil])
    #expect(whyNot == nil)
}

@MainActor @Test func aFileTheActionsTargetNamesIsNotNamedAgain() throws {
    func onePath(_ path: String) -> String {
        #"""
        {"paths": [{"path": "\#(path)", "before": \#(fileBefore), "after": \#(fileAfter)}],
         "why_not": null, "at_pos": 1}
        """#
    }
    let ledger = [action(1), action(2), action(3), action(4, command: "mv a b")]
    let answers = [
        1: onePath("work/f1.txt"), 2: onePath("f2.txt"), 3: onePath("work/of3.txt"),
        4: onePath("b"),
    ]
    guard case .shown(let rows) = try page(ledger: ledger, paths: answers) else {
        Issue.record("no changes")
        return
    }
    let names = rows.map { row -> RecordText?? in
        guard case .shown(let changes, _) = row.paths else { return .none }
        return .some(changes.first?.path ?? nil)
    }
    // The same file, from a folder further up or not: said only as "Changed".
    #expect(names[0] == .some(nil))
    #expect(names[1] == .some(nil))
    // Another file whose name merely ends the same way, and a command's file.
    #expect(names[2] == .some(RecordText("work/of3.txt")))
    #expect(names[3] == .some(RecordText("b")))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFilesContentsAreReadWholeWithTheirSource()
    async throws
{
    let rig = LoaderRig(capabilities: ["link", "sessions", "run_record"])
    let farEnd = await rig.connect()
    let blob = BlobRef(id: "b1", bytes: 30)
    async let read = chatFileContents(blob, client: rig.client)
    // The first piece says the contents' source; there is more, so the
    // whole is read from the start.
    let first = await sentCall(farEnd)
    #expect(first["method"] == .string("record.blob"))
    let start = try chatRecord(madeUpWords(#"Line one\n"#, source: "outside")) as MarkedText
    await farEnd.write(
        resultLine(
            callNumber(first),
            RecordBlobReturns(text: start, base64: nil, nextOffset: 9, atPos: 1)))
    let again = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(again),
            RecordBlobReturns(text: start, base64: nil, nextOffset: 9, atPos: 1)))
    let rest = await sentCall(farEnd)
    let end = try chatRecord(madeUpWords("Line two", source: "outside")) as MarkedText
    await farEnd.write(
        resultLine(
            callNumber(rest),
            RecordBlobReturns(text: end, base64: nil, nextOffset: nil, atPos: 1)))
    let whole = await read
    #expect(whole?.text == "Line one\nLine two")
    #expect(whole?.source == .outside)
}

@MainActor @Test(.timeLimit(.minutes(1))) func contentsThatAreNotTextAreNotShown() async throws {
    let rig = LoaderRig(capabilities: ["link", "sessions", "run_record"])
    let farEnd = await rig.connect()
    let blob = BlobRef(id: "b1", bytes: 3)
    async let read = chatFileContents(blob, client: rig.client)
    let first = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(first),
            RecordBlobReturns(text: nil, base64: "AAEC", nextOffset: nil, atPos: 1)))
    #expect(await read == nil)
}
