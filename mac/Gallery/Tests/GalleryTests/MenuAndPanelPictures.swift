// Pictures of the menu drawn in the window, the panel beside a chat, the
// drawer over a page, and the lines under the home page's greeting. Every
// word is made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func theMenus() {
    let view = whitePage {
        HStack(alignment: .top, spacing: 24) {
            PageMenu(close: {}) {
                MenuHeading("Replies go to")
                MenuEntry("This Mac", mark: .chosen) {}
                MenuEntry("Your phone") {}
                MenuRule()
                MenuEntry("Rename") {}
                MenuEntry("Move to folder", mark: .opens) {}
                MenuEntry("Delete this chat") {}
            }
            PageMenu(close: {}) {
                MenuBack("Move to folder") {}
                MenuEntry("Trips", icon: .folder) {}
                MenuEntry("Home", icon: .folder) {}
                MenuRule()
                MenuEntry("New folder", icon: .folderPlus) {}
            }
        }
    }
    expectPicture(of: view, named: "Menus", in: "blocks")
}

@Test @MainActor func theSidePanel() {
    let view = SidePanel("Details", closeWords: "Close", closeTip: "Close this panel", close: {}) {
        DetailPair("Mode") { Phrase("Auto", .detailValue) }
        DetailPair("Replies") { Phrase("On this Mac", .detailValue) }
    }
    .frame(height: 360)
    expectPicture(of: view, named: "Side panel", in: "blocks")
}

@Test @MainActor func theDrawer() {
    let view = HStack(spacing: 0) {
        Rectangle().fill(Palette.side).frame(width: 240)
        Drawer(closeWords: "Close", closeTip: "Close this card", close: {}) {
            Text(verbatim: "release-watch")
        } content: {
            Outcome(.idle, "Up next, at 15:00")
            HStack(spacing: 10) {
                Button("Run now") {}.buttonStyle(.canvas(.ink))
                Button("Pause") {}.buttonStyle(.canvas(.line))
            }
        }
    }
    .frame(height: 360)
    .background(Palette.bg)
    expectPicture(of: view, named: "Drawer", in: "blocks")
}

@Test @MainActor func theHomeLines() {
    let view = VStack(spacing: 6) {
        NeedsYouLine([
            .words("Eight things need you: six in "),
            .place("Activity", open: {}),
            .words(", and one each in "),
            .place("Memory", open: {}),
            .words(" and "),
            .place("Connections", open: {}),
            .words("."),
        ])
        QuietLine(open: {}) {
            Text(verbatim: "One run is worth a second look, and release-watch skipped two times.")
        }
    }
    .frame(width: 560)
    .padding(24)
    .background(Palette.bg)
    expectPicture(of: view, named: "Home lines", in: "blocks")
}
