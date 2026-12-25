// A chat whose messages the owner changed: which items each version of it
// holds, the numbers under a changed message, and which messages can be
// changed.

import LinkRecords
import TestKit
import Testing

@testable import Core

/// One exchange: a message, in place of another when it names one, and its
/// answer.
private struct Ask {
    let id: String
    var replaces: String? = nil
    var trigger = "message"
}

private func items(_ asks: [Ask]) throws -> [Item] {
    try asks.flatMap { ask in
        [
            messageJSON(ask.id, "ask \(ask.id)", run: "run-" + ask.id, replaces: ask.replaces),
            replyJSON("to-" + ask.id, run: "run-" + ask.id),
        ]
    }.map { try chatRecord($0) }
}

private func runs(_ asks: [Ask]) throws -> [RunId: Run] {
    var runs: [RunId: Run] = [:]
    for ask in asks {
        let json = runJSON("run-" + ask.id, fields: endedDone)
            .replacingOccurrences(
                of: #""trigger": "message""#, with: #""trigger": "\#(ask.trigger)""#)
        runs[RunId(rawValue: "run-" + ask.id)] = try chatRecord(json)
    }
    return runs
}

private func ids(_ shown: ShownVersion) -> [String] {
    shown.items.compactMap(\.idText).filter { !$0.hasPrefix("to-") }
}

private func id(_ message: String) -> ItemId { ItemId(rawValue: message) }

/// "b" was changed twice, then "a" before it, and the chat went on.
private let changed = [
    Ask(id: "a"), Ask(id: "b"), Ask(id: "c", replaces: "b"), Ask(id: "d", replaces: "c"),
    Ask(id: "e", replaces: "a"), Ask(id: "f"),
]

@Test func aChatWithNoChangeIsAllOfItsItems() throws {
    let all = try items([Ask(id: "a"), Ask(id: "b")])
    let versions = ChatVersions(all)
    #expect(versions.newest() == ShownVersion(items: all, isEarlier: false, missesReplaced: false))
    #expect(versions.versions(of: id("a")) == nil)
    #expect(!versions.isEarlier(id("a")))
}

@Test func theNewestVersionGoesOnFromEachChangedMessage() throws {
    let two = try items([Ask(id: "a"), Ask(id: "b"), Ask(id: "c", replaces: "b"), Ask(id: "d")])
    let newest = ChatVersions(two).newest()
    #expect(newest.items.compactMap(\.idText) == ["a", "to-a", "c", "to-c", "d", "to-d"])
    #expect(ids(ChatVersions(Array(try items(changed).prefix(8))).newest()) == ["a", "d"])
    #expect(ids(ChatVersions(try items(changed)).newest()) == ["e", "f"])
}

@Test(arguments: [
    ("a", ["a", "d"]), ("b", ["a", "b"]), ("c", ["a", "c"]), ("d", ["a", "d"]),
    ("to-b", ["a", "b"]),
])
func anEarlierVersionIsTheChatAsItWasBeforeTheChange(item: String, holds: [String]) throws {
    let versions = ChatVersions(try items(changed))
    let shown = versions.version(holding: id(item))
    #expect(ids(shown) == holds)
    #expect(shown.isEarlier && versions.isEarlier(id(item)))
}

@Test(arguments: ["e", "f", "to-f", "never held"])
func theVersionOfAMessageThatStandsIsTheNewest(item: String) throws {
    let versions = ChatVersions(try items(changed))
    #expect(versions.version(holding: id(item)) == versions.newest())
    #expect(!versions.isEarlier(id(item)))
}

@Test func eachVersionOfAMessageHasItsNumberAndItsNeighbours() throws {
    let versions = ChatVersions(try items(changed))
    let first = MessageVersions(number: 1, count: 3, earlier: nil, later: id("c"))
    let second = MessageVersions(number: 2, count: 3, earlier: id("b"), later: id("d"))
    let third = MessageVersions(number: 3, count: 3, earlier: id("c"), later: nil)
    #expect(["b", "c", "d"].map { versions.versions(of: id($0)) } == [first, second, third])
    #expect(versions.versions(of: id("f")) == nil)
}

@Test func whileTheReplacedMessageIsNotHeldNothingBeforeTheChangeIsShown() throws {
    let held = Array(try items(changed).dropFirst(4))
    let versions = ChatVersions(held)
    let newest = versions.newest()
    #expect(ids(newest) == ["e", "f"] && newest.missesReplaced)
    // "d" was there once, in the version that "e" ended.
    #expect(ids(versions.version(holding: id("d"))) == ["d"])
    #expect(versions.versions(of: id("e")) == nil)
    #expect(!ChatVersions(try items(changed)).newest().missesReplaced)
}

@Test func aChangedMessageOnItsWayEndsTheChatBeforeTheOneItStandsInFor() throws {
    let versions = ChatVersions(try items([Ask(id: "a"), Ask(id: "b"), Ask(id: "c")]))
    #expect(ids(versions.newest(onTheirWay: [id("b")])) == ["a"])
    #expect(ids(versions.newest(onTheirWay: [id("never held")])) == [])
    // Changed once more: its first version goes too.
    let again = ChatVersions(Array(try items(changed).prefix(6)))
    #expect(ids(again.newest(onTheirWay: [id("c")])) == ["a"])
}

@Test func aChangedMessageTakenBackChangesNothing() throws {
    let taken: Item = try chatRecord(
        messageJSON("c", "ask c", run: nil, takenBack: true, replaces: "a"))
    let versions = ChatVersions(try items([Ask(id: "a"), Ask(id: "b")]) + [taken])
    #expect(ids(versions.newest()) == ["a", "b", "c"])
    #expect(versions.versions(of: id("a")) == nil)
}

@Test func theOwnerCanChangeTheMessagesThatStartedARun() throws {
    let asks = [Ask(id: "a"), Ask(id: "b")]
    var all = try items(asks)
    // One added while the first run worked, one from outside, one waiting.
    all.insert(try chatRecord(messageJSON("added", "and this", run: "run-a")), at: 1)
    let outside = messageJSON("forwarded", "made-up", run: "run-x")
        .replacingOccurrences(of: #""source": "you""#, with: #""source": "outside""#)
    all += [try chatRecord(outside), try chatRecord(messageJSON("waits", "made-up", run: nil))]
    let held = try runs(asks + [Ask(id: "x")])
    #expect(changeableMessages(all, runs: held) == [id("a"), id("b")])
}

@Test func noMessageBeforeAJobsRunCanBeChanged() throws {
    let asks = [Ask(id: "a"), Ask(id: "b", trigger: "job"), Ask(id: "c")]
    let all = try items(asks)
    #expect(changeableMessages(all, runs: try runs(asks)) == [id("c")])
    // A run whose record is not held may be a job's.
    #expect(changeableMessages(all, runs: try runs([Ask(id: "c")])) == [id("c")])
}
