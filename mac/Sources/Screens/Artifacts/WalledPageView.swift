// An artifact's page in the app, or the words in its place.

import Core
import Design
import SwiftUI
import Words

/// An artifact's page in the app.
struct WalledPageView: View {
    /// The page's text.
    let html: String
    @State private var page = WalledPage()

    var body: some View {
        content
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .task(id: html) { await page.show(html) }
    }

    @ViewBuilder private var content: some View {
        switch page.state {
        case .opening, .open:
            if let view = page.view {
                // A page shown anew has a new view, which has to take the
                // old one's place.
                WebViewHolder(view: view).id(ObjectIdentifier(view))
            } else {
                Color.clear
            }
        case .stopped: openAgain(after: ArtifactWords.stopped)
        case .couldNotOpen: openAgain(after: ArtifactWords.couldNotOpen)
        case .cannotShow:
            Phrase(ArtifactWords.cannotShow, .chatDetailText)
        }
    }

    private func openAgain(after words: AppWords) -> some View {
        VStack(spacing: Space.related) {
            Phrase(words, .chatDetailText)
            TextLink(ArtifactWords.openAgain, icon: .tryAgain) {
                Task { await page.show(html) }
            }
        }
    }
}

/// Puts the page's web view among SwiftUI's views.
private struct WebViewHolder: NSViewRepresentable {
    let view: WalledWebView

    func makeNSView(context: Context) -> WalledWebView { view }
    func updateNSView(_ nsView: WalledWebView, context: Context) {}
}
