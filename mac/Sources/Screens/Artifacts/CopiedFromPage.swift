// What leaves a page when you copy it or drag it out. A page can add a
// picture's address to it, and the app you paste into may load that picture:
// then the address, with whatever the page wrote in it, is sent. So only the
// words and how they look stay, and every address behind them goes.

import AppKit

/// Cleans what a page put on a clipboard, or on the board of a drag.
@MainActor enum CopiedFromPage {
    /// WebKit's own form, with where the page came from. In a copy it is
    /// written last.
    static let webKit = NSPasteboard.PasteboardType("com.apple.WebKit.custom-pasteboard-data")
    /// WebKit's empty form, for a drag that has nothing else.
    static let nothing = NSPasteboard.PasteboardType("Apple WebKit dummy pasteboard type")
    /// The words of a dragged link.
    static let linkWords = NSPasteboard.PasteboardType("public.url-name")

    /// The forms only a page gives, which can hold an address the reader
    /// doesn't see. The app itself copies in none of them.
    private static let fromAPage: Set<NSPasteboard.PasteboardType> = [
        webKit, .html, .URL,
        .init("com.apple.webarchive"), .init("Apple Web Archive pasteboard type"),
    ]

    /// Whether the board has a form only a page gives.
    static func isFromAPage(_ board: NSPasteboard) -> Bool {
        !fromAPage.isDisjoint(with: board.types ?? [])
    }

    /// Whether the copy came from a page with no address of its own, as every
    /// page the app shows. WebKit writes `null:` where a website's address
    /// would stand.
    static func isFromAPageWithNoAddress(_ board: NSPasteboard) -> Bool {
        guard let form = board.data(forType: webKit) else { return false }
        return form.prefix(64).range(of: Data("null:".utf8)) != nil
    }

    /// Leaves the words of a copy, and how they look where WebKit gave that.
    static func clean(_ board: NSPasteboard) {
        let words = board.string(forType: .string)
        let look = board.data(forType: .rtf).flatMap(withoutAddresses)
        // Also keeps it off the clipboards of the owner's other devices, as
        // the app's own Copy does.
        board.prepareForNewContents(with: .currentHostOnly)
        if let look { board.setData(look, forType: .rtf) }
        if let words { board.setString(words, forType: .string) }
    }

    /// The same for a drag. Of a link or a picture, WebKit gives the address
    /// as the words, so there only the words the link shows stay. Data of
    /// the page's own goes too, so a page that lets you drag its parts about
    /// has to set them as text.
    static func cleanDrag(_ board: NSPasteboard) {
        if let address = board.string(forType: .URL) {
            // For a link with no words, WebKit makes some of its address.
            let shown = board.string(forType: linkWords).flatMap {
                address.contains($0) || $0.contains("://") ? nil : $0
            }
            board.prepareForNewContents(with: .currentHostOnly)
            if let shown { board.setString(shown, forType: .string) }
        } else {
            clean(board)
        }
        // AppKit wants something on the board for each picture it drags.
        board.setString("", forType: nothing)
    }

    /// The same formatted text with no link and no picture in it. RTF is
    /// read on this Mac alone, unlike HTML, whose reader loads addresses.
    private static func withoutAddresses(_ rtf: Data) -> Data? {
        guard let text = NSMutableAttributedString(rtf: rtf, documentAttributes: nil) else {
            return nil
        }
        let all = NSRange(location: 0, length: text.length)
        text.removeAttribute(.link, range: all)
        text.removeAttribute(.attachment, range: all)
        return text.rtf(from: all)
    }
}

/// Watches the clipboard while a page is on the screen. WebKit doesn't tell
/// the app when a page fills it, which a page may also do by itself after a
/// press.
@MainActor final class CopyWatch {
    private let board: NSPasteboard
    private let news: NotificationCenter
    private let isInFront: @MainActor () -> Bool
    /// The board's count of changes when it was last found in order.
    private var seen = 0
    /// The count after the last cleaning.
    private var cleaned: Int?
    /// How many looks found a copy WebKit was still writing.
    private var waited = 0
    private var watching: Task<Void, Never>?
    private var comingBack: (any NSObjectProtocol)?

    /// A second's worth: a copy is written in far less.
    private static let longestWait = 20

    init(
        _ board: NSPasteboard = .general, news: NotificationCenter = .default,
        isInFront: @escaping @MainActor () -> Bool = { NSApplication.shared.isActive }
    ) {
        self.board = board
        self.news = news
        self.isInFront = isInFront
    }

    /// Whether it is looking.
    var isRunning: Bool { watching != nil }

    /// Starts to look, twenty times a second: less than it takes to get to
    /// another app and paste.
    func start() {
        guard watching == nil else { return }
        seen = board.changeCount
        watching = Task { [weak self] in
            while !Task.isCancelled, let self {
                look()
                try? await Task.sleep(for: .milliseconds(50))
            }
        }
        // The Mac slows an app that is behind, so what another app copied
        // may not have been looked at yet. Once this app is in front, it
        // would be taken for the page's.
        comingBack = news.addObserver(
            forName: NSApplication.willBecomeActiveNotification, object: nil, queue: nil
        ) { [weak self] _ in MainActor.assumeIsolated { self?.look() } }
    }

    func stop() {
        guard isRunning else { return }
        // The page is going, so there is nothing more to wait for.
        waited = Self.longestWait
        look()
        watching?.cancel()
        watching = nil
        if let comingBack { news.removeObserver(comingBack) }
        comingBack = nil
    }

    /// Cleans what a page of the app's copied since the last look.
    ///
    /// WebKit first names the forms of a copy and then fills them one by one,
    /// and a look can come in between. So it waits for the last one. A form
    /// filled after the cleaning doesn't raise the count, so a cleaned board
    /// is looked at again.
    func look() {
        let count = board.changeCount
        guard count != seen || count == cleaned else { return }
        guard CopiedFromPage.isFromAPage(board) else {
            seen = count
            return
        }
        let isWritten = board.data(forType: CopiedFromPage.webKit) != nil
        if !isWritten, waited < Self.longestWait {
            waited += 1
            return
        }
        waited = 0
        // While another app is in front, the copy is that app's, unless a
        // page here was slow to make it.
        if count == cleaned || isInFront() || CopiedFromPage.isFromAPageWithNoAddress(board) {
            CopiedFromPage.clean(board)
            cleaned = board.changeCount
        }
        seen = board.changeCount
    }
}
