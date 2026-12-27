// Pictures of artifacts' pages, for their cards. A card shows a picture and
// not the page: a chat may have many cards, and each open page is a program
// of its own that keeps running.

import AppKit
import WebKit

/// Takes pictures of pages, behind the same walls as a page that is open.
@MainActor final class PagePictures {
    static let shared = PagePictures()

    /// A picture's size on a card.
    static let size = CGSize(width: 364, height: 148)
    /// How wide the page is laid out: as beside a chat, and then made small.
    private static let pageWidth: CGFloat = 960

    /// The pictures taken last, by the page's text, so a card that comes
    /// back on the screen doesn't run its page again.
    private let taken = NSCache<NSString, NSImage>()
    private let timeLimit: Duration
    private var last: Task<NSImage?, Never>?

    /// A page can be busy for good, so its picture waits no longer than the
    /// limit.
    init(timeLimit: Duration = .seconds(5)) {
        self.timeLimit = timeLimit
        taken.countLimit = 50
    }

    /// The start of the page as it looks once loaded, or nil when no picture
    /// could be taken. One page is open at a time: a chat with twenty cards
    /// doesn't start twenty programs at once.
    func picture(of html: String) async -> NSImage? {
        if let known = taken.object(forKey: html as NSString) { return known }
        let before = last
        let mine = Task { () -> NSImage? in
            _ = await before?.value
            // The one before may have been of the same page.
            if let known = taken.object(forKey: html as NSString) { return known }
            let picture = await take(html)
            if let picture { taken.setObject(picture, forKey: html as NSString) }
            return picture
        }
        last = mine
        return await mine.value
    }

    private func take(_ html: String) async -> NSImage? {
        let shot = PageShot()
        let limit = timeLimit
        let timer = Task {
            try? await Task.sleep(for: limit)
            shot.end(with: nil)
        }
        defer { timer.cancel() }
        let height = Self.pageWidth * Self.size.height / Self.size.width
        return await shot.take(
            html, page: CGSize(width: Self.pageWidth, height: height), width: Self.size.width)
    }
}

/// One picture being taken. Its page is in no window, so it can't take the
/// keyboard, and it is gone once the picture is there or the time is up.
@MainActor private final class PageShot {
    private var page: WalledPage? = WalledPage()
    private var waiting: CheckedContinuation<NSImage?, Never>?

    func take(_ html: String, page size: CGSize, width: CGFloat) async -> NSImage? {
        await page?.open(html)
        page?.view?.frame = CGRect(origin: .zero, size: size)
        while page?.state == .opening {
            try? await Task.sleep(for: .milliseconds(20))
        }
        guard let view = page?.view else { return nil }
        let settings = WKSnapshotConfiguration()
        settings.snapshotWidth = NSNumber(value: Double(width))
        return await withCheckedContinuation { continuation in
            waiting = continuation
            view.takeSnapshot(with: settings) { [weak self] picture, _ in
                self?.end(with: picture)
            }
        }
    }

    /// Ends with the picture. A later end finds nobody waiting.
    func end(with picture: NSImage?) {
        page = nil
        waiting?.resume(returning: picture)
        waiting = nil
    }
}
