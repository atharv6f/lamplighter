// What only the owner can finish, such as a payment, as a chat's talk draws
// it: what it is, the page it is done on, and that it is not done. The page
// opens in the owner's browser, and only when they press.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Something handed over, in the talk.
struct HandedRowView: View {
    let handed: HandedItem
    @Environment(\.webPageOpener) private var opener
    /// Whether the last press came back unopened.
    @State private var notOpened = false

    var body: some View {
        let page = handedPage(handed)
        AskCard {
            MarkedTextView(handed.what, role: .askTitle, outsideLabel: ShellWords.fromOutside)
        } exact: {
            if let page {
                ExactBox {
                    if let words = page.search {
                        Phrase(QuestionsChoiceWords.searchFor, .exactName)
                        MarkedTextView(words, role: .exact, outsideLabel: ShellWords.fromOutside)
                    }
                    RecordTextView(RecordText(page.host, look: .host), role: .exactName)
                    if let address = page.wholeAddress {
                        RecordTextView(RecordText(address, look: .mono), role: .exact)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        } why: {
            Phrase(QuestionsChoiceWords.notDone, .askWhy)
        } actions: {
            if notOpened { Phrase(TextWords.notOpened, .note) }
            if let page {
                FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                    Button(page.press.text) { open(page) }
                        .buttonStyle(.canvas(.ink, height: .small))
                }
            } else {
                Phrase(QuestionsChoiceWords.cannotOpen, .note)
            }
        }
    }

    private func open(_ page: HandedPage) {
        // A picture has no opener: there the press does nothing.
        guard let opener else { return }
        Task { notOpened = await !opener.open(page.address) }
    }
}
