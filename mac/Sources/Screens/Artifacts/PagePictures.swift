// Pictures of artifacts' pages, for their cards. A card shows a picture and
// not the page: the owner didn't open it, so its code doesn't run, and a chat
// with many cards doesn't keep many web views.

import AppKit
import LinkRecords
import WebKit

/// Takes pictures of pages, behind the same walls as a page that is open.
@MainActor final class PagePictures {
    static let shared = PagePictures()

    /// A picture's size on a card.
    static let size = CGSize(width: 364, height: 148)
    /// How wide a page is laid out, before it is made small: as beside a chat,
    /// or a whole slide.
    static func pageWidth(of type: ArtifactType) -> CGFloat { type == .slides ? 1920 : 960 }

    /// The pictures taken last, by the page's text, so a card that comes
    /// back on the screen doesn't have its page drawn again.
    private let taken = NSCache<NSString, NSImage>()
    /// The pages that ran out of time, by the hash of their text. They are
    /// not tried again, since each try would hold up the others as long.
    private var tooSlow: Set<Int> = []
    private let timeLimit: Duration
    /// The turn of the card that asked last.
    private var last: Task<Void, Never>?

    /// A page can take for good to draw, so its picture waits no longer than
    /// the limit.
    init(timeLimit: Duration = .seconds(5)) {
        self.timeLimit = timeLimit
        taken.countLimit = 50
    }

    /// The start of the page as it looks once loaded, or nil when no picture
    /// could be taken. One page is drawn at a time, and none for a card that
    /// is gone when its turn comes.
    func picture(of html: String, pageWidth: CGFloat = 960) async -> NSImage? {
        if let known = taken.object(forKey: html as NSString) { return known }
        let before = last
        let turn = Task {
            await before?.value
            guard !Task.isCancelled, !tooSlow.contains(html.hashValue),
                !has(html)
            else { return }
            if let picture = await take(html, pageWidth) {
                taken.setObject(picture, forKey: html as NSString)
            }
        }
        last = turn
        await withTaskCancellationHandler {
            await turn.value
        } onCancel: {
            turn.cancel()
        }
        return taken.object(forKey: html as NSString)
    }

    /// Whether the page's picture is there already.
    func has(_ html: String) -> Bool { taken.object(forKey: html as NSString) != nil }

    private func take(_ html: String, _ pageWidth: CGFloat) async -> NSImage? {
        let shot = PageShot()
        let limit = timeLimit
        let timer = Task {
            try? await Task.sleep(for: limit)
            guard !Task.isCancelled else { return }
            tooSlow.insert(html.hashValue)
            shot.end(with: nil)
        }
        defer { timer.cancel() }
        let height = pageWidth * Self.size.height / Self.size.width
        return await shot.take(
            html, page: CGSize(width: pageWidth, height: height), width: Self.size.width,
            within: limit)
    }
}

/// One picture being taken. Its page is in no window, so it can't take the
/// keyboard, and it is gone once the picture is there or the time is up.
@MainActor private final class PageShot {
    private var page: WalledPage? = WalledPage(pageRuns: false)
    private var waiting: CheckedContinuation<NSImage?, Never>?

    func take(_ html: String, page size: CGSize, width: CGFloat, within limit: Duration) async
        -> NSImage?
    {
        await page?.open(html)
        page?.view?.frame = CGRect(origin: .zero, size: size)
        // False too when the card is gone, or the time is up.
        guard await page?.opened(within: limit) == true, let view = page?.view else { return nil }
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
        page?.close()
        page = nil
        waiting?.resume(returning: picture)
        waiting = nil
    }
}
