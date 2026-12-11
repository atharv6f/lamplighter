// Pictures of the blocks for text and rows: the roles, a row of a list in its
// four shapes, a time, the two pairs of a name and a value, a labelled part,
// and the three links. Every word is made up.

import Design
import SwiftUI
import Testing

@Test @MainActor func theRoles() {
    let view = whitePage {
        Phrase("Lamplighter reads your mail each morning and files the invoices.", .lead)
        Phrase("The folder is checked again after each run.", .note)
        Phrase("Folders", .label)
        Phrase("Every day at 07:30", .said)
    }
    expectPicture(of: view, named: "Roles", in: "blocks")
}

@Test @MainActor func theRows() {
    let view = whitePage {
        ListRow { Phrase("Morning mail", .itemTitle) }
        ListRow {
            Phrase("Morning mail", .itemTitle)
        } detail: {
            Phrase("Files each invoice under its year and sender.", .itemDetail)
        }
        ListRow {
            Phrase("Morning mail", .itemTitle)
        } detail: {
            Phrase("Files each invoice under its year and sender.", .itemDetail)
        } trailing: {
            Phrase("Every day at 07:30", .said)
        }
        HStack(spacing: 0) {
            When("07:30")
            Phrase("The run started.", .note)
        }
        HStack(spacing: 14) {
            When("Mon 9 Dec", width: 52)
            Phrase("A narrow column cuts nothing off.", .note)
        }
    }
    expectPicture(of: view, named: "Rows", in: "blocks")
}

@Test @MainActor func thePairsAndAPart() {
    let view = whitePage {
        NameValue("Folder") { Phrase("work/invoices/2026", .pairValue) }
        NameValue("Sender", nameWidth: 80) { Phrase("billing@example.com", .pairValue) }
        LabelledPart("Details") {
            DetailPair("Started") { Phrase("Today at 07:30", .detailValue) }
            DetailPair("Spent") { Phrase("$0.04", .detailValue) }
        }
    }
    expectPicture(of: view, named: "PairsAndAPart", in: "blocks")
}

@Test @MainActor func theLinks() {
    let view = whitePage {
        TextLink("See the run") {}
        OutLink("Open in Finder") {}
        BackLink("Jobs") {}
    }
    expectPicture(of: view, named: "Links", in: "blocks")
}
