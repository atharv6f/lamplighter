// What leaves a page when you copy it or drag it out. A page can add a
// picture's address to it, and the app you paste into may load that picture:
// then the address, with whatever the page wrote in it, is sent. So only the
// words and how they look stay, and every address behind them goes.

import AppKit

/// Cleans what a page put on a clipboard.
@MainActor enum CopiedFromPage {
    /// The forms only a page gives, which can hold an address the reader
    /// doesn't see. The app itself copies in none of them.
    private static let fromAPage: Set<NSPasteboard.PasteboardType> = [
        .html, .URL,
        .init("com.apple.webarchive"), .init("Apple Web Archive pasteboard type"),
        .init("com.apple.WebKit.custom-pasteboard-data"),
    ]

    /// Cleans the clipboard if a page filled it.
    static func cleanIfFromPage(_ board: NSPasteboard) {
        guard let types = board.types, !fromAPage.isDisjoint(with: types) else { return }
        clean(board)
    }

    /// Leaves the words, and how they look where WebKit gave that.
    static func clean(_ board: NSPasteboard) {
        let words = board.string(forType: .string)
        let look = board.data(forType: .rtf).flatMap(withoutAddresses)
        // Also keeps it off the clipboards of the owner's other devices, as
        // the app's own Copy does.
        board.prepareForNewContents(with: .currentHostOnly)
        if let look { board.setData(look, forType: .rtf) }
        if let words { board.setString(words, forType: .string) }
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
/// press. While another app is in front, what comes is that app's and is
/// left alone.
@MainActor final class CopyWatch {
    private let board: NSPasteboard
    private let isInFront: @MainActor () -> Bool
    private var seen = 0
    private var watching: Task<Void, Never>?
    private var leaving: (any NSObjectProtocol)?

    init(
        _ board: NSPasteboard = .general,
        isInFront: @escaping @MainActor () -> Bool = { NSApplication.shared.isActive }
    ) {
        self.board = board
        self.isInFront = isInFront
    }

    /// Starts to look, twenty times a second: well within the time it takes
    /// to get to another app and paste.
    func start() {
        guard watching == nil else { return }
        seen = board.changeCount
        watching = Task { [weak self] in
            while !Task.isCancelled, let self {
                look()
                try? await Task.sleep(for: .milliseconds(50))
            }
        }
        leaving = NotificationCenter.default.addObserver(
            forName: NSApplication.willResignActiveNotification, object: nil, queue: .main
        ) { [weak self] _ in MainActor.assumeIsolated { self?.look() } }
    }

    func stop() {
        guard watching != nil else { return }
        look()
        watching?.cancel()
        watching = nil
        if let leaving { NotificationCenter.default.removeObserver(leaving) }
        leaving = nil
    }

    /// Cleans what came since the last look.
    func look() {
        guard board.changeCount != seen else { return }
        if isInFront() { CopiedFromPage.cleanIfFromPage(board) }
        seen = board.changeCount
    }
}
