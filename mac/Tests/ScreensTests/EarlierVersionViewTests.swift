// An earlier version of a document in the app's whole window: its old words
// are there, and nothing can be typed into them.

import AppKit
import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Screens

/// The document with these words at a version, as its read gives it.
private func document(_ words: String, version: Int) -> Json {
    let parts = """
        [{"id":"p-000000000001","kind":"paragraph","parent":null,"name":"","settings":{},
        "body":{"runs":[{"text":"\(words)"}]}}]
        """
    return .object([
        "artifact": .object([
            "id": .string("a-00000000000a"), "type": .string("document"),
            "title": .string("Boat trip"), "kept_here": .bool(false), "outside": .bool(false),
            "version": .int(2),
        ]),
        "version": .int(version),
        "look": .object([
            "name": .string("Plain"), "page_color": .string("#ffffff"),
            "text_color": .string("#111111"), "quiet_color": .string("#777777"),
            "accent_color": .string("#3355cc"), "heading_font": .string("Avenir Next"),
            "text_font": .string("Georgia"), "heading_size": .int(22), "text_size": .int(12),
            "spacing": .string("normal"), "corners": .int(6),
        ]),
        "tabs": .array([]), "parts": .string(parts), "next_offset": .null, "rev": .string("0"),
        "at_pos": .int(1),
    ])
}

private func version(_ number: Int, _ work: String) -> Json {
    .object([
        "version": .int(number), "at": .string("2026-12-09T14:0\(number):00Z"),
        "by": .string("lamplighter"), "work": .string(work), "line": .null,
        "went_back_to": .null,
    ])
}

/// The reads of the document and its versions, each with its answer.
private func answers() -> [HeldAnswer] {
    let versions: Json = .object([
        "versions": .array([version(2, "changed"), version(1, "made")]),
        "rows_stay": .bool(false), "at_pos": .int(1),
    ])
    return [
        HeldAnswer(
            method: "artifact.get", params: ["version": .int(1)],
            answer: .result(document("Bring a rope.", version: 1))),
        HeldAnswer(
            method: "artifact.get", params: [:],
            answer: .result(document("Bring a map.", version: 2))),
        HeldAnswer(method: "artifact.versions", params: [:], answer: .result(versions)),
    ]
}

/// Whether the page comes to say this: its words, and how many places in it take
/// typing.
@MainActor private func comesToSay(_ said: String, _ local: [String: Json]) async throws -> Bool {
    let window = try artifactWindow(answers(), local: local)
    defer { window.close() }
    let script = """
        const words = document.querySelector('p[data-part]')?.textContent
        return words + ' ' + document.querySelectorAll('[contenteditable]').length
        """
    return try await comesTrue {
        window.contentView?.layoutSubtreeIfNeeded()
        return await asked(artifactPage(in: window.contentView), script) == said
    }
}

@Suite(.serialized) @MainActor struct EarlierVersionViewTests {
    @Test(.timeLimit(.minutes(2))) func anEarlierDocumentTakesNoTyping() async throws {
        #expect(try await comesToSay("Bring a rope. 0", ["artifact.version": .int(1)]))
        // The newest comes to take it, so the page would say if the earlier did.
        #expect(try await comesToSay("Bring a map. 1", [:]))
    }
}
