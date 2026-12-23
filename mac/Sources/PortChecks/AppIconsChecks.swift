// The checks every `AppIcons` passes: the Mac's and the list alike.

import Ports
import Testing

/// Runs every check of `AppIcons`, given an app that is there and one that
/// is not.
@MainActor public func checkAppIcons(
    _ icons: any AppIcons, installed: String, missing: String
) throws {
    let png: [UInt8] = [0x89, 0x50, 0x4E, 0x47]
    #expect(Array(try #require(icons.icon(ofApp: installed)).prefix(4)) == png)
    #expect(icons.icon(ofApp: missing) == nil)
}
