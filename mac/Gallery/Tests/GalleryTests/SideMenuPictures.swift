// Pictures of the two side menus: the main one with a chat open inside a
// folder and two things that need the owner, the same while the service is not running, the first one before
// any chat, one naming a new folder, and the settings' menu. Every word is
// made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func theSideMenu() {
    let view = sideMenu(
        brand: SideBrand(
            "Lamplighter", line: "Running, $0.40 today", lamp: .lamp, isHere: false
        ) {},
        live: true, asking: .asking("Is asking you something"))
    expectPicture(of: view, named: "Side menu", in: "blocks")
}

@Test @MainActor func theSideMenuWhileNotRunning() {
    let view = sideMenu(
        brand: SideBrand(
            "Lamplighter", line: "Not running since 14:16", lamp: .unknown,
            isHere: false
        ) {},
        live: false,
        asking: .wasAsking("Was asking you something when Lamplighter stopped"))
    expectPicture(of: view, named: "Side menu, not running", in: "blocks")
}

@Test @MainActor func theFirstSideMenu() {
    let view = SideMenu {
        SideBrand(
            "Lamplighter", line: "Not set up yet", lamp: .unknown, isHere: false
        ) {}
    } top: {
        SideItem("New chat", icon: .newChat, isHere: true) {}
        SideItem("Search", icon: .search, isHere: false) {}
    } places: {
        SideItem("Jobs", icon: .clock, isHere: false) {}
    } chats: {
        SideHeading("Chats")
        SideNote("No chats yet")
    } foot: {
        SideItem("Settings", icon: .settings, isHere: false) {}
    }
    .frame(width: 260, height: 520)
    expectPicture(of: view, named: "Side menu, first", in: "blocks")
}

@Test @MainActor func theSideMenuNamingAFolder() {
    let view = SideMenu {
        SideBrand(
            "Lamplighter", line: "Running, $0.40 today", lamp: .lamp, isHere: false
        ) {}
    } top: {
        SideItem("New chat", icon: .newChat, isHere: false) {}
    } places: {
        SideItem("Jobs", icon: .clock, isHere: false) {}
    } chats: {
        SideHeading("Chats") {
            IconButton(.folderPlus, "New folder", size: .small) {}
        }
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
    let view = SettingsMenu("Settings") {
        SideItem("Back", icon: .back, isHere: false) {}
    } pages: {
        SideItem("General", level: .chat, isHere: true) {}
        SideItem("Models", level: .chat, isHere: false) {}
        SideItem("Permissions", level: .chat, isHere: false) {}
    }
    .frame(width: 260, height: 360)
    expectPicture(of: view, named: "Settings menu", in: "blocks")
}

@MainActor private func sideMenu(brand: SideBrand, live: Bool, asking: SideMark)
    -> some View
{
    SideMenu {
        brand
    } top: {
        SideItem("New chat", icon: .newChat, isHere: false) {}
        SideItem("Search", icon: .search, isHere: false) {}
    } needs: {
        SideNeeds("Needs you") {
            SideNeedItem(isHere: false, live: live) {
            } name: {
                Phrase("Kitchen repair", .sideNeedName)
            } need: {
                Phrase("Which of the two dates suits you, Tuesday or Friday?", .sideNeed)
            }
            SideNeedItem(isHere: false, live: live) {
            } name: {
                Phrase("Gmail", .sideNeedName)
            } need: {
                Phrase("Sign in again", .sideNeed)
            }
        }
    } places: {
        SideItem("Jobs", icon: .clock, isHere: false) {}
        SideItem("Memory", icon: .memory, isHere: false) {}
    } chats: {
        SideHeading("Chats") {
            IconButton(.folderPlus, "New folder", size: .small) {}
        }
        SideItem("Trips", icon: .folder, level: .chat, isHere: false) {}
        SideItem("Train times", level: .chatInFolder, isHere: true) {}
        SideItem("Tax papers", level: .chat, isHere: false, privateMark: "Private") {}
        SideItem("Invoices for 2026", level: .chat, isHere: false, mark: asking) {}
    } foot: {
        SideItem("Settings", icon: .settings, isHere: false) {}
    }
    .frame(width: 260, height: 620)
}
