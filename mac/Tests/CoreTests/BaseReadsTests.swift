// The base reads: each one the service lists, sent with no screen asking,
// every chat read to the end, the keys only where they sign, and a source
// with no stream reading the status first and counting as caught up.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let everything = [
    "link", "watch", "sessions", "folders", "operations", "settings", "models",
    "signed_confirmation",
]

/// Plays a service that answers each base read at once, and gives the
/// reads it was sent, in order, once the base reads are in.
@MainActor private func baseReads(_ rig: LoaderRig, signsWithTheKey: Bool = true) async
    -> [String]
{
    let farEnd = await rig.connect()
    let played = Played()
    let service = Task { @MainActor in
        while true {
            let call = await sentCall(farEnd)
            guard case .string(let method) = call["method"] else { return }
            played.methods.append(method)
            await farEnd.write(answer(to: call))
        }
    }
    await rig.loader.openBaseReads(signsWithTheKey: signsWithTheKey)
    rig.caughtUpOnceRead = rig.store.caughtUp
    // Closing the service's end ends its loop, and the connection.
    await farEnd.close()
    await service.value
    return played.methods
}

/// The reads a played service was sent.
@MainActor private final class Played {
    var methods: [String] = []
}

/// An answer for each base read. The settings are refused: what matters
/// here is that they were asked for.
private func answer(to call: [String: Json]) -> [UInt8] {
    let id = callNumber(call)
    let mark = Rev(rawValue: "r1")
    switch call["method"] {
    case .string("status.get"):
        return resultLine(id, StatusGetReturns(status: MadeUp.status(), revs: [:], atPos: 1))
    case .string("session.list"):
        let first = call["params"] == .object(["limit": .int(200)])
        return resultLine(
            id,
            SessionListReturns(
                sessions: [MadeUp.session(first ? "s1" : "s2")],
                next: first ? Cursor(rawValue: "c1") : nil, atPos: 1))
    case .string("folder.list"):
        return resultLine(id, FolderListReturns(folders: [], rev: mark, atPos: 1))
    case .string("attention.list"):
        return resultLine(id, AttentionListReturns(entries: [], rev: mark, atPos: 1))
    case .string("operation.list"):
        return resultLine(id, OperationListReturns(operations: [], rev: mark, atPos: 1))
    case .string("model.list"):
        return resultLine(
            id, ModelListReturns(models: [], routes: [:], movedUp: 0, rev: mark, atPos: 1))
    case .string("key.list"):
        return resultLine(id, KeyListReturns(keys: [], anchors: [], proofs: [], atPos: 1))
    default:
        return refusalLine(id, kind: "invalid_input", reason: "no_such")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func everyBaseReadTheServiceListsIsSent() async {
    let rig = LoaderRig(capabilities: everything)
    let methods = await baseReads(rig)
    #expect(
        methods.sorted() == [
            "attention.list", "folder.list", "key.list", "model.list", "operation.list",
            "session.list", "session.list", "settings.get",
        ])
    // Every chat was read, across both pages.
    #expect(Set(rig.store.sessions.keys.map(\.rawValue)) == ["s1", "s2"])
    #expect(rig.store.enrolledKeys == [])
    #expect(!rig.caughtUpOnceRead)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aReadTheServiceDoesNotListIsNotSent() async {
    let rig = LoaderRig(capabilities: ["link", "watch", "folders"])
    #expect(await baseReads(rig).sorted() == ["attention.list", "folder.list"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theKeysAreReadOnlyWhereTheySign() async {
    let rig = LoaderRig(capabilities: everything)
    let methods = await baseReads(rig, signsWithTheKey: false)
    #expect(!methods.contains("key.list"))
    #expect(methods.contains("folder.list"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSourceWithNoStreamReadsTheStatusFirst() async {
    let rig = LoaderRig(capabilities: ["link", "folders"])
    let methods = await baseReads(rig)
    #expect(methods == ["status.get", "folder.list"])
    #expect(rig.store.status != nil)
    #expect(rig.caughtUpOnceRead)
}
