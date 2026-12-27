// The one way a page a model wrote can ask the app for something. What comes
// through it is the page's word: it is looked at as a stranger's would be, and
// the answer goes back as a value, never as code.

import Core
import WebKit

/// The door of one page.
@MainActor final class PageDoor: NSObject, WKScriptMessageHandlerWithReply {
    /// Answers what the page's script asks. A view's settings hold on to the
    /// door for as long as the view lives, so this holds the page's keeper
    /// only weakly.
    var heard: @MainActor (String) async -> PageAnswer = { _ in .refused("") }

    /// Puts the door into the settings of a view that isn't made yet.
    func add(to settings: WKWebViewConfiguration) {
        let content = settings.userContentController
        content.addUserScript(
            WKUserScript(
                source: PageScripting.forThePage, injectionTime: .atDocumentStart,
                forMainFrameOnly: true, in: .page))
        content.addScriptMessageHandler(self, contentWorld: .page, name: PageScripting.door)
    }

    func userContentController(
        _ controller: WKUserContentController, didReceive message: WKScriptMessage
    ) async -> (Any?, String?) {
        // A frame in the page is the page's own work, and has no door.
        guard message.frameInfo.isMainFrame, let text = message.body as? String,
            text.utf16.count <= PageScripts.longestSaid
        else { return (nil, "") }
        switch await heard(text) {
        case .done(let json): return (json, nil)
        case .refused(let why): return (nil, why)
        }
    }
}
