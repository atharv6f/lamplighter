// Pictures of the page frames: a place's page with its parts and a panel, a
// place's page titled with a record's text over a box on the side's ground,
// a plain page, a chat's page on both grounds, and the home page. Every word
// is made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func thePlacePage() {
    let view = PlacePage("Jobs") {
        BackLink("Activity") {}
    } action: {
        Button("New job") {}.buttonStyle(.canvas(.ink))
    } lead: {
        Phrase("Jobs run by themselves, at the times you set.", .lead)
    } panel: {
        Rectangle().fill(Palette.side).frame(width: 300)
    } content: {
        RowList {
            ListRow { Phrase("Morning mail", .itemTitle) }
            ListRow { Phrase("Release watch", .itemTitle) }
        }
    }
    .frame(height: 640)
    expectPicture(of: view, width: 1100, named: "Place page", in: "blocks")
}

@Test @MainActor func thePlacePageTitledWithARecordsText() {
    let view = PlacePage {
        Phrase("release-watch", .pageTitle)
    } back: {
        BackLink("Jobs") {}
    } content: {
        SideBox {
            HStack(spacing: 12) {
                Dot(.now, size: .size6)
                Phrase("Reading the release notes", .itemTitle)
            }
            HStack(spacing: 12) {
                Dot(.idle, size: .size6)
                Phrase("Writing the summary", .itemDetail)
            }
        }
    }
    .frame(height: 480)
    expectPicture(of: view, width: 1000, named: "Place page with a record's title", in: "blocks")
}

@Test @MainActor func thePlainPage() {
    let view = PlainPage {
        Phrase("A plain page holds only its parts.", .lead)
        Phrase("Each part stands 48 points under the one before.", .note)
    }
    .frame(height: 360)
    expectPicture(of: view, width: 900, named: "Plain page", in: "blocks")
}

@Test @MainActor func theChatPage() {
    let view = chatPage.frame(height: 640)
    expectPicture(of: view, width: 1000, named: "Chat page", in: "blocks")
}

@Test @MainActor func theChatPageAtNight() {
    let view = chatPage.environment(\.ground, .night).frame(height: 640)
    expectPicture(of: view, width: 1000, named: "Chat page at night", in: "blocks")
}

@Test @MainActor func theWayBackToTheEnd() {
    let view = ToEndButton("Jump to latest") {}.padding(24)
    expectPicture(of: view, width: 80, named: "To the end", in: "blocks")
}

@Test @MainActor func theHomePage() {
    let view = HomeCentre {
        Band(.calm, "Checking the runs that were open when it stopped.")
    } content: {
        Greeting("Good afternoon", lamp: .lamp) {
            Phrase("Two things need you, in Activity.", .lead)
        }
        Composer(
            "Message", prompt: "What should I take care of?", text: .constant(""), onReturn: {}
        ) {
            Button("Auto") {}.buttonStyle(.modeControl)
        } send: {
            SendButton(.send, "Send", tip: "Send the message") {}
        }
        HStack(spacing: 10) {
            Button("Set up a job") {}.buttonStyle(.pill)
            Button("Work on a repository") {}.buttonStyle(.pill)
        }
    }
    .frame(height: 640)
    expectPicture(of: view, width: 1000, named: "Home page", in: "blocks")
}

@MainActor private var chatPage: some View {
    ChatPage(
        rows: [
            TalkRow(
                id: "ask",
                view: OwnerMessage { Text(verbatim: "Add up the invoices for March, please.") }),
            TalkRow(
                id: "reply",
                view: Reply {
                    Text(verbatim: "The March invoices come to 121.00 across four files.")
                }),
        ],
        toEndWords: "Jump to latest"
    ) {
        Text(verbatim: "Invoices for 2026")
    } note: {
        Text(verbatim: "9 files edited")
    } controls: {
        IconButton(.more, "More about this chat") {}
    } composer: {
        Composer("Message", prompt: "Reply to Lamplighter", text: .constant(""), onReturn: {}) {
            Button("Auto") {}.buttonStyle(.modeControl)
        } send: {
            SendButton(.send, "Send", tip: "Send the message") {}
        }
    }
}
