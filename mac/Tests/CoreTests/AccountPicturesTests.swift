// Which accounts are drawn with the icon of an app on the Mac, and the fake
// icons against their port's checks.

import Foundation
import PortChecks
import TestKit
import Testing

@testable import Core

private let png = Data([0x89, 0x50, 0x4E, 0x47])

@MainActor @Test func theIconListPassesTheAppIconsChecks() throws {
    let icons = IconList(["made-up.app": png])
    try checkAppIcons(icons, installed: "made-up.app", missing: "made-up.other")
}

@MainActor @Test func notionAndSlackTakeTheIconOfTheirOwnApp() {
    let notion = png + [1]
    let slack = png + [2]
    let pictures = AccountPictures(
        IconList(["notion.id": notion, "com.tinyspeck.slackmacgap": slack]))
    let found = AccountIcon.allCases.map { pictures.picture(of: $0) }
    #expect(found == [nil, nil, notion, slack, nil, nil])
}

@MainActor @Test func anAccountWhoseAppIsNotOnTheMacHasNoPicture() {
    let pictures = AccountPictures(IconList())
    #expect(AccountIcon.allCases.allSatisfy { pictures.picture(of: $0) == nil })
}
