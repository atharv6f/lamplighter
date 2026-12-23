// GitHub's mark is in the app and opens. Without it the tile would be empty,
// and nothing else would say so.

import AppKit
import Testing

@testable import Design

@MainActor @Test func gitHubsMarkOpens() throws {
    let mark = try #require(GitHubTile.mark)
    #expect(mark.size == NSSize(width: 24, height: 24))
}
