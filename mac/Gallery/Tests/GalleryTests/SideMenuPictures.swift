// Pictures of the two side menus: the main one with a chat open inside a
// folder, the same while the service is not running, the one that lists what
// needs the owner, the first one before any chat, one naming a new folder, and the settings' menu. Every word is
// made up.

import Design
import SwiftUI
import Testing
import Words

@Test @MainActor func theSideMenu() {
    let view = chatsMenu(line: "Running, $0.40 today", lamp: .running, live: true)
    expectPicture(of: view, named: "Side menu", in: "blocks")
}

@Test @MainActor func theSideMenuWhileNotRunning() {
    let view = chatsMenu(line: "Not running since 14:16", lamp: .notRunning, live: false)
    expectPicture(of: view, named: "Side menu, not running", in: "blocks")
}

@Test @MainActor func theSideMenuWithWhatNeedsTheOwner() {
    let view = SideMenu {
        brand(line: "Running, $0.40 today", lamp: .running)
    } places: {
        SideItem("New chat", icon: .newChat, isHere: false) {}
        SideItem("Jobs", icon: .jobs, isHere: false) {}
    } tabs: {
        lists(showing: 1, waiting: 12)
    } list: {
        SideNeedItem(icon: .talk, isHere: true) {
        } name: {
            Phrase("Kitchen repair", .sideNeedName)
        } need: {
            Phrase("Which of the two dates suits you, Tuesday or Friday?", .sideNeed)
        }
        SideNeedItem(icon: .connections, isHere: false) {
        } name: {
            Phrase("Gmail", .sideNeedName)
        } need: {
            Phrase("Sign in again", .sideNeed)
        }
    } foot: {
        SideItem("Settings", icon: .settings, isHere: false) {}
    }
    .frame(width: 260, height: 480)
    expectPicture(of: view, named: "Side menu, what needs you", in: "blocks")
}

@Test @MainActor func theFirstSideMenu() {
    let view = SideMenu {
        brand(line: "Not set up yet", lamp: .notRunning)
    } places: {
        SideItem("New chat", icon: .newChat, isHere: true) {}
        SideItem("Jobs", icon: .jobs, isHere: false) {}
    } tabs: {
        lists(showing: 0, waiting: 0)
    } list: {
        SideNote("No chats yet")
    } foot: {
        SideItem("Settings", icon: .settings, isHere: false) {}
    }
    .frame(width: 260, height: 520)
    expectPicture(of: view, named: "Side menu, first", in: "blocks")
}

@Test @MainActor func theSideMenuNamingAFolder() {
    let view = SideMenu {
        brand(line: "Running, $0.40 today", lamp: .running)
    } places: {
        SideItem("New chat", icon: .newChat, isHere: false) {}
        SideItem("Jobs", icon: .jobs, isHere: false) {}
    } tabs: {
        lists(showing: 0, waiting: 0)
    } list: {
        NamingField(
            .constant("Trips"), icon: .folder, label: "Name of the new folder",
            hint: "Return to save. Esc to cancel.", onSave: {}, onCancel: {})
        SideItem("Larkspur", icon: .folder, level: .chat, isHere: false) {}
        SideItem("Invoices for 2026", level: .chat, isHere: false) {}
    } foot: {
        SideItem("Settings", icon: .settings, isHere: false) {}
    }
    .frame(width: 260, height: 480)
    expectPicture(of: view, named: "Side menu, naming a folder", in: "blocks")
}

@Test @MainActor func theSettingsMenu() {
    let view = SettingsMenu {
        SideItem("Back", icon: .back, isHere: false) {}
    } pages: {
        SideItem("General", icon: .sliders, isHere: true) {}
        SideItem("Models", icon: .model, isHere: false) {}
        SideItem("Permissions", icon: .hand, isHere: false) {}
    }
    .frame(width: 260, height: 360)
    expectPicture(of: view, named: "Settings menu", in: "blocks")
}

/// The menu with a chat open inside a folder and one that asks something.
@MainActor private func chatsMenu(line: AppWords, lamp: LampLook, live: Bool) -> some View {
    SideMenu {
        brand(line: line, lamp: lamp)
    } places: {
        SideItem("New chat", icon: .newChat, isHere: false) {}
        SideItem("Jobs", icon: .jobs, isHere: false) {}
        SideItem("Memory", icon: .memory, isHere: false) {}
    } tabs: {
        lists(showing: 0, waiting: 2, live: live)
    } list: {
        SideItem("Trips", icon: .folder, level: .chat, isHere: false) {}
        SideItem("Train times", level: .chatInFolder, isHere: true) {}
        SideItem("Tax papers", level: .chat, isHere: false) {}
        SideItem(
            "Invoices for 2026", level: .chat, isHere: false,
            mark: live ? .asking("Needs you") : .wasAsking("Needed you")
        ) {}
    } foot: {
        SideItem("Settings", icon: .settings, isHere: false) {}
    }
    .frame(width: 260, height: 520)
}

@MainActor private func lists(showing shown: Int, waiting: Int, live: Bool = true) -> some View {
    SideTabs(
        "Lists",
        tabs: [SideTab(0, "Chats"), SideTab(1, "Needs you", count: waiting, live: live)],
        shown: shown
    ) { _ in }
}

/// The app's name with the lamp, and the search beside it, as the app draws them.
@MainActor private func brand(line: AppWords, lamp: LampLook) -> some View {
    HStack(spacing: 0) {
        SideBrand("Lamplighter", line: line, lamp: lamp, isHere: false) {}
        IconButton(.search, "Search", tip: "Search ⌘K") {}
    }
}
