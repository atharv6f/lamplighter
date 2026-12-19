// A reply's link, pressed. The press opens nothing by itself: it shows a
// card with the host and the whole address, as the browser would get it,
// and the owner chooses there. "Copy address" copies it. "Open in browser"
// hands it to the opener, and only outside a private chat: a private chat
// sends nothing off this Mac, and an address can carry words out.

import AppKit
import Core
import Design
import SwiftUI
import Words

/// The address a reply's link words carry, as the parser checked it.
final class ReplyLink: NSObject {
    let address: String

    init(_ address: String) {
        self.address = address
    }

    /// Two links are the same when they carry the same address, so a reply
    /// drawn again keeps the owner's selection.
    override func isEqual(_ object: Any?) -> Bool {
        (object as? ReplyLink)?.address == address
    }

    override var hash: Int { address.hashValue }
}

extension EnvironmentValues {
    /// What opens a reply's web address in the owner's browser, or nil
    /// where nothing may open one, as in a saved picture.
    @Entry var webPageOpener: WebPageOpener? = nil
}

/// The card a pressed link shows.
struct LinkCard: View {
    /// The host the address names.
    let host: String
    /// The whole address.
    let address: String
    /// What opens the address, or nil when the card offers only its copy.
    let opener: WebPageOpener?
    /// Whether the link is in a private chat, which opens nothing.
    let isPrivate: Bool
    /// Closes the card.
    let close: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            RecordTextView(RecordText(host, look: .host), role: .itemTitle)
            RecordTextView(RecordText(address, look: .mono), role: .itemDetail)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: Space.related) {
                CopyButton(text: { address }, words: TextWords.copyAddress) { words in
                    Text(verbatim: words.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                if let opener, !isPrivate {
                    Button {
                        Task { _ = await opener.open(address) }
                        close()
                    } label: {
                        Text(verbatim: TextWords.openInBrowser.text)
                    }
                    .buttonStyle(.canvas(.ink, height: .small))
                }
            }
            if isPrivate {
                Phrase(TextWords.privateOpensNothing, .note)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(Space.inCard)
        .frame(width: Self.width, alignment: .leading)
    }

    /// The card's width, which a long address wraps within.
    static let width: CGFloat = 360
}

extension SelectableTextView {
    /// Shows the card of the pressed link under its words. A link whose
    /// address no longer passes the check shows nothing.
    func showCard(of link: ReplyLink, at charIndex: Int) {
        guard let checked = checkedWebAddress(link.address), let storage = textStorage,
            let layout = layoutManager, let container = textContainer
        else { return }
        var words = NSRange(location: charIndex, length: 1)
        _ = storage.attribute(.link, at: charIndex, effectiveRange: &words)
        let glyphs = layout.glyphRange(forCharacterRange: words, actualCharacterRange: nil)
        let place = layout.boundingRect(forGlyphRange: glyphs, in: container)
            .offsetBy(dx: textContainerOrigin.x, dy: textContainerOrigin.y)
        let popover = NSPopover()
        popover.behavior = .transient
        popover.contentViewController = NSHostingController(
            rootView: LinkCard(
                host: checked.host, address: checked.text, opener: webPageOpener,
                isPrivate: inPrivateChat
            ) { [weak popover] in popover?.close() })
        popover.show(relativeTo: place, of: self, preferredEdge: .maxY)
    }
}
