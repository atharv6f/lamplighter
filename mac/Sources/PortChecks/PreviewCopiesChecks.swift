// The checks every `PreviewCopies` passes: the disk's and the list alike.

import Foundation
import Ports
import Testing

/// Runs every check of `PreviewCopies`. `held` gives the bytes at a path, or
/// nil when nothing is there.
public func checkPreviewCopies(
    _ copies: any PreviewCopies, held: (String) async -> Data?
) async throws {
    let first = Data("made up".utf8), second = Data("made up too".utf8)
    let one = try #require(await copies.save(first, named: "notes.txt"))
    let two = try #require(await copies.save(second, named: "notes.txt"))
    // Two files of one name stand side by side.
    #expect(one != two)
    #expect(one.hasSuffix("/notes.txt") && two.hasSuffix("/notes.txt"))
    #expect(await held(one) == first)
    await copies.remove(one)
    #expect(await held(one) == nil)
    #expect(await held(two) == second)
    // A copy that is gone, or never was one, is let be.
    await copies.remove(one)
    await copies.remove("/made-up/other.txt")
    #expect(await held(two) == second)
    await copies.remove(two)
    #expect(await held(two) == nil)
}
